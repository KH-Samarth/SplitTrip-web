"""Deterministic itinerary optimizer used after AI place discovery.

AI supplies candidate places and approximate metadata. This module selects and
schedules them under budget/time constraints using 0/1 knapsack, K-means and
nearest-neighbour route ordering. Coordinates and costs remain estimates.
"""
import math


def _haversine_km(a, b):
    if a.get("latitude") is None or a.get("longitude") is None:
        return None
    if b.get("latitude") is None or b.get("longitude") is None:
        return None
    radius = 6371.0
    lat1, lon1 = math.radians(a["latitude"]), math.radians(a["longitude"])
    lat2, lon2 = math.radians(b["latitude"]), math.radians(b["longitude"])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(h)))


def _clean_candidates(candidates):
    clean = []
    seen = set()
    for index, item in enumerate(candidates):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()[:255]
        key = name.casefold()
        if not name or key in seen:
            continue
        seen.add(key)
        try:
            cost = max(0, int(float(item.get("estimated_cost_inr", 500))))
            duration = max(30, min(360, int(float(item.get("duration_minutes", 90)))))
            score = max(1, min(10, float(item.get("preference_score", 5))))
            rating = max(1, min(10, float(item.get("quality_score", 5))))
            lat = float(item["latitude"]) if item.get("latitude") is not None else None
            lon = float(item["longitude"]) if item.get("longitude") is not None else None
            if lat is not None and (not math.isfinite(lat) or not -90 <= lat <= 90):
                lat = None
            if lon is not None and (not math.isfinite(lon) or not -180 <= lon <= 180):
                lon = None
        except (TypeError, ValueError, OverflowError):
            continue
        clean.append({
            "name": name,
            "category": str(item.get("category", "sightseeing"))[:80],
            "description": str(item.get("description", "")).strip()[:700],
            "estimated_cost_inr": cost,
            "duration_minutes": duration,
            "preference_score": score,
            "quality_score": rating,
            "latitude": lat,
            "longitude": lon,
            "source_note": str(item.get("source_note", "")).strip()[:300],
            "_index": index,
        })
    return clean


def _knapsack_select(places, budget_inr, total_minutes):
    """2-constraint 0/1 knapsack; ₹500 budget buckets and 30-min time slots."""
    if not places:
        return []
    max_cost = sum(p["estimated_cost_inr"] for p in places)
    budget_limit = max_cost if budget_inr is None else max(0, int(budget_inr))
    if budget_limit <= 0:
        # A zero budget means only explicitly free places can be selected.
        budget_limit = 0
    bucket_rupees = max(1, math.ceil(max(1, budget_limit) / 400))
    budget_slots = min(400, budget_limit // bucket_rupees) if budget_limit else 0
    time_slots = max(1, min(448, int(total_minutes) // 30))
    width = time_slots + 1
    dp = [[0.0] * width for _ in range(budget_slots + 1)]
    decisions = []

    for place in places:
        cost_slots = math.ceil(place["estimated_cost_inr"] / bucket_rupees) if place["estimated_cost_inr"] else 0
        time_cost = max(1, math.ceil(place["duration_minutes"] / 30))
        score = place["preference_score"] * 0.7 + place["quality_score"] * 0.3
        take = bytearray((budget_slots + 1) * width)
        if cost_slots <= budget_slots and time_cost <= time_slots:
            for b in range(budget_slots, cost_slots - 1, -1):
                row, previous = dp[b], dp[b - cost_slots]
                for t in range(time_slots, time_cost - 1, -1):
                    candidate = previous[t - time_cost] + score
                    if candidate > row[t] + 1e-9:
                        row[t] = candidate
                        take[b * width + t] = 1
        decisions.append((take, cost_slots, time_cost))

    b, t = budget_slots, time_slots
    chosen = []
    for index in range(len(places) - 1, -1, -1):
        take, cost_slots, time_cost = decisions[index]
        if take[b * width + t]:
            chosen.append(places[index])
            b -= cost_slots
            t -= time_cost
    chosen.reverse()
    return chosen


def _kmeans_days(places, day_count, grouping_preference="proximity"):
    """Small deterministic K-means implementation over available coordinates."""
    clusters = [[] for _ in range(day_count)]
    if grouping_preference == "interests":
        # Keep similar categories together, assigning each category group to the lightest day.
        categories = {}
        for place in places:
            categories.setdefault(place["category"].casefold(), []).append(place)
        for category_places in sorted(categories.values(), key=len, reverse=True):
            target = min(range(day_count), key=lambda c: sum(x["duration_minutes"] for x in clusters[c]))
            clusters[target].extend(category_places)
        return clusters
    located = [p for p in places if p["latitude"] is not None and p["longitude"] is not None]
    unlocated = [p for p in places if p not in located]
    if not located:
        ordered = sorted(places, key=lambda p: p["preference_score"], reverse=True)
        for i, place in enumerate(ordered):
            clusters[i % day_count].append(place)
        return clusters

    # Farthest-first initial centroids avoids random output between requests.
    centroids = [[located[0]["latitude"], located[0]["longitude"]]]
    while len(centroids) < min(day_count, len(located)):
        candidate = max(
            located,
            key=lambda p: min(
                (p["latitude"] - c[0]) ** 2 + (p["longitude"] - c[1]) ** 2
                for c in centroids
            ),
        )
        centroids.append([candidate["latitude"], candidate["longitude"]])
    while len(centroids) < day_count:
        centroids.append(centroids[len(centroids) % len(centroids)])

    assignments = [0] * len(located)
    for _ in range(15):
        for i, place in enumerate(located):
            assignments[i] = min(
                range(day_count),
                key=lambda c: (place["latitude"] - centroids[c][0]) ** 2
                + (place["longitude"] - centroids[c][1]) ** 2,
            )
        new_centroids = []
        for c in range(day_count):
            members = [located[i] for i, label in enumerate(assignments) if label == c]
            if members:
                new_centroids.append([
                    sum(p["latitude"] for p in members) / len(members),
                    sum(p["longitude"] for p in members) / len(members),
                ])
            else:
                new_centroids.append(centroids[c])
        if all(abs(new_centroids[i][0] - centroids[i][0]) < 1e-7 and
               abs(new_centroids[i][1] - centroids[i][1]) < 1e-7 for i in range(day_count)):
            centroids = new_centroids
            break
        centroids = new_centroids

    for place, label in zip(located, assignments):
        clusters[label].append(place)

    # Assign places without coordinates to the currently lightest day.
    for place in sorted(unlocated, key=lambda p: p["preference_score"], reverse=True):
        target = min(range(day_count), key=lambda c: sum(x["duration_minutes"] for x in clusters[c]))
        clusters[target].append(place)

    # Balance overfull/empty days while preserving geographic grouping where possible.
    for _ in range(len(places)):
        loads = [sum(p["duration_minutes"] for p in cluster) for cluster in clusters]
        source = max(range(day_count), key=lambda c: loads[c])
        target = min(range(day_count), key=lambda c: loads[c])
        if loads[source] <= 480 or loads[source] - loads[target] < 90 or len(clusters[source]) <= 1:
            break
        moved = min(clusters[source], key=lambda p: p["duration_minutes"])
        clusters[source].remove(moved)
        clusters[target].append(moved)
    return clusters


def _nearest_neighbour_order(places):
    if len(places) < 2:
        return places
    remaining = places[:]
    # Start with the highest-scoring attraction; then visit the nearest next stop.
    current = max(remaining, key=lambda p: p["preference_score"] * 0.7 + p["quality_score"] * 0.3)
    ordered = [current]
    remaining.remove(current)
    while remaining:
        distances = [(_haversine_km(current, p), p) for p in remaining]
        known = [(distance, place) for distance, place in distances if distance is not None]
        if known:
            next_place = min(known, key=lambda pair: pair[0])[1]
        else:
            next_place = max(remaining, key=lambda p: p["preference_score"])
        ordered.append(next_place)
        remaining.remove(next_place)
        current = next_place

    # 2-opt removes avoidable crossings from the nearest-neighbour route.
    if all(p["latitude"] is not None and p["longitude"] is not None for p in ordered):
        def route_length(route):
            return sum(_haversine_km(route[i], route[i + 1]) for i in range(len(route) - 1))

        improved = True
        passes = 0
        while improved and passes < 20:
            improved = False
            passes += 1
            for i in range(1, len(ordered) - 1):
                for j in range(i + 1, len(ordered)):
                    candidate = ordered[:i] + list(reversed(ordered[i:j + 1])) + ordered[j + 1:]
                    if route_length(candidate) + 1e-6 < route_length(ordered):
                        ordered = candidate
                        improved = True
        return ordered
    return ordered


def optimize_itinerary(destination, days, candidates, budget_inr=None, schedule_type="balanced", grouping_preference="proximity"):
    places = _clean_candidates(candidates)
    if not places:
        raise ValueError("The planner could not find usable attraction candidates. Try another destination or preferences.")

    schedule_hours = {"relaxed": 6, "balanced": 8, "packed": 10}.get(schedule_type, 8)
    total_minutes = days * schedule_hours * 60
    selected = _knapsack_select(places, budget_inr, total_minutes)
    if not selected:
        raise ValueError("No attractions fit the selected budget and trip duration. Increase the budget or duration.")

    clusters = _kmeans_days(selected, days, grouping_preference)
    output_days = []
    for day_number, cluster in enumerate(clusters, start=1):
        ordered = _nearest_neighbour_order(cluster)
        activities = []
        clock_minutes = 9 * 60
        day_end_minutes = 9 * 60 + schedule_hours * 60
        previous = None
        for place in ordered:
            distance = _haversine_km(previous, place) if previous else None
            travel_minutes = int(distance / 25 * 60) + 15 if distance is not None else 0
            if distance is not None:
                clock_minutes += travel_minutes
            start = clock_minutes
            end = start + place["duration_minutes"]
            if end > day_end_minutes:
                # Keep the day within the intended 9 AM–6 PM window.
                continue
            time_text = f"{start // 60:02d}:{start % 60:02d}"
            details = place["description"]
            cost_text = f"Estimated entry/activity cost: ₹{place['estimated_cost_inr']:,} per person."
            notes = " ".join(part for part in [details, cost_text, place["source_note"],
                                               f"Estimated visit duration: {place['duration_minutes']} minutes."] if part)
            if distance is not None:
                notes += f" Approx. {distance:.1f} km from the previous stop; travel time is a rough estimate."
            activities.append({
                "time": time_text,
                "activity": place["name"],
                "notes": notes[:2000],
            })
            clock_minutes = end + 15
            previous = place
        output_days.append({
            "day_number": day_number,
            "theme": f"Day {day_number}: {ordered[0]['category'].title() if ordered else 'Explore'}",
            "activities": activities or [{
                "time": "09:00",
                "activity": "Flexible exploration and rest",
                "notes": "The optimizer kept this day open rather than over-scheduling it."
            }],
        })

    selected_cost = sum(p["estimated_cost_inr"] for p in selected)
    return {
        "title": f"{destination} {days}-Day Trip",
        "summary": (
            f"Hybrid itinerary: AI identified {len(places)} candidate places; "
            f"the optimization engine selected {len(selected)} within the estimated budget "
            f"and scheduled them across {days} days. Estimated attraction cost: ₹{selected_cost:,} per person. "
            "Prices, coordinates and travel times are estimates and should be checked before travel."
        ),
        "days": output_days,
        "planner_stats": {
            "candidate_count": len(places),
            "selected_count": len(selected),
            "estimated_attraction_cost_inr": selected_cost,
            "algorithms": ["0/1 Knapsack", "K-Means clustering" if grouping_preference != "interests" else "Category-based grouping", "Nearest Neighbour + 2-opt route improvement"],
            "schedule_type": schedule_type, "grouping_preference": grouping_preference,
        },
    }
