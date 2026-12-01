"""Deterministic itinerary optimizer used after AI place discovery.

AI supplies candidate places and approximate metadata. This module selects and
schedules them under budget and daily workload constraints using geographic
grouping and nearest-neighbour route ordering. Coordinates and costs remain estimates.
"""
import math
import re
import unicodedata

MAX_CROSS_CLUSTER_DISTANCE_KM = 25.0
# Estimated travel between attractions when either location is incomplete.
UNKNOWN_LOCATION_TRAVEL_MINUTES = 30
SEMANTIC_DUPLICATE_RADIUS_KM = 1.0

_REGIONAL_DESTINATION_SCOPES = ({
    "required_terms": frozenset({"east", "west", "godavari"}),
    "excluded_name_terms": ("tirupati", "tirumala"),
    # Approximate local catchments, including Vijayawada as explicitly requested.
    "centers": (
        (17.0005, 81.8040, 55),  # Rajamahendravaram
        (16.9891, 82.2475, 55),  # Kakinada
        (16.5787, 82.0061, 45),  # Amalapuram
        (16.7107, 81.0952, 50),  # Eluru
        (16.5449, 81.5212, 45),  # Bhimavaram
        (16.4333, 81.7000, 40),  # Narsapur
        (16.8140, 81.5260, 40),  # Tadepalligudem
        (16.5062, 80.6480, 40),  # Vijayawada
    ),
},)

_DUPLICATE_ACTIVITY_SUFFIXES = (
    "sunset walk",
    "sunrise walk",
    "sunset stroll",
    "sunrise stroll",
)
_GENERIC_CATEGORIES = {"", "other", "sightseeing", "attraction"}
_DESCRIPTION_STOP_WORDS = {
    "a", "an", "and", "at", "for", "from", "in", "is", "its", "of",
    "the", "to", "with", "visit", "known",
}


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


def _has_coordinates(place):
    return place.get("latitude") is not None and place.get("longitude") is not None


def _normalized_words(value):
    normalized = unicodedata.normalize("NFKD", str(value).casefold())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def _destination_scope(destination):
    destination_terms = set(_normalized_words(destination).split())
    for scope in _REGIONAL_DESTINATION_SCOPES:
        if scope["required_terms"].issubset(destination_terms):
            return scope
    return None


def _candidate_in_scope(place, scope):
    if scope is None:
        return True

    name = _normalized_words(place["name"])
    if any(term in name.split() for term in scope["excluded_name_terms"]):
        return False

    if not _has_coordinates(place):
        return True

    return any(
        _haversine_km(
            place,
            {"latitude": latitude, "longitude": longitude},
        ) <= radius_km
        for latitude, longitude, radius_km in scope["centers"]
    )


def _name_signatures(name):
    normalized = _normalized_words(name)
    signatures = {normalized} if normalized else set()

    parenthetical = re.search(r"\(([^()]*)\)\s*$", str(name))
    if parenthetical:
        base = _normalized_words(str(name)[:parenthetical.start()])
        alias = _normalized_words(parenthetical.group(1))
        base_tokens = set(base.split())
        alias_tokens = set(alias.split())
        shared_tokens = base_tokens & alias_tokens
        if len(shared_tokens) >= 2 and len(shared_tokens) / max(
            len(base_tokens), len(alias_tokens), 1
        ) >= 0.5:
            signatures.add(base)

    for signature in tuple(signatures):
        for suffix in _DUPLICATE_ACTIVITY_SUFFIXES:
            if signature.endswith(" " + suffix):
                signatures.add(signature[:-len(suffix)].strip())
    return {signature for signature in signatures if signature}


def _candidate_names_match(first, second):
    first_signatures = _name_signatures(first["name"])
    second_signatures = _name_signatures(second["name"])
    if first_signatures & second_signatures:
        return True, True

    for first_name in first_signatures:
        first_tokens = set(first_name.split())
        for second_name in second_signatures:
            second_tokens = set(second_name.split())
            overlap = first_tokens & second_tokens
            union = first_tokens | second_tokens
            if len(overlap) >= 2 and len(overlap) / len(union) >= 0.85:
                return True, False
    return False, False


def _descriptions_match(first, second):
    first_tokens = {
        token for token in _normalized_words(first["description"]).split()
        if token not in _DESCRIPTION_STOP_WORDS
    }
    second_tokens = {
        token for token in _normalized_words(second["description"]).split()
        if token not in _DESCRIPTION_STOP_WORDS
    }
    overlap = first_tokens & second_tokens
    union = first_tokens | second_tokens
    return len(overlap) >= 3 and bool(union) and len(overlap) / len(union) >= 0.5


def _categories_compatible(first, second):
    first_category = _normalized_words(first["category"])
    second_category = _normalized_words(second["category"])
    return (
        first_category == second_category
        or first_category in _GENERIC_CATEGORIES
        or second_category in _GENERIC_CATEGORIES
    )


def _are_duplicate_candidates(first, second):
    names_match, exact_variant_match = _candidate_names_match(first, second)
    if not names_match or not _categories_compatible(first, second):
        return False

    if _has_coordinates(first) and _has_coordinates(second):
        distance = _haversine_km(first, second)
        return distance is not None and distance <= SEMANTIC_DUPLICATE_RADIUS_KM

    if exact_variant_match:
        first_name = _normalized_words(first["name"])
        second_name = _normalized_words(second["name"])
        if first_name == second_name:
            return True
        return _descriptions_match(first, second)
    return _descriptions_match(first, second)


def _cluster_spread(places):
    located = [place for place in places if _has_coordinates(place)]
    if len(located) < 2:
        return 0.0
    center_lat = sum(place["latitude"] for place in located) / len(located)
    center_lon = sum(place["longitude"] for place in located) / len(located)
    return sum(
        (place["latitude"] - center_lat) ** 2 + (place["longitude"] - center_lon) ** 2
        for place in located
    )


def _repair_empty_clusters(clusters):
    """Split the least-cohesive candidate from a populated cluster into each empty one."""
    for target_index, target in enumerate(clusters):
        if target:
            continue
        moves = []
        for source_index, source in enumerate(clusters):
            if source_index == target_index or len(source) < 2:
                continue
            current_spread = _cluster_spread(source)
            for place in source:
                remaining = [item for item in source if item is not place]
                spread_change = _cluster_spread(remaining) - current_spread
                score = place["preference_score"] * 0.7 + place["quality_score"] * 0.3
                moves.append((
                    spread_change,
                    -len(source),
                    score,
                    place["_index"],
                    source_index,
                    place,
                ))
        if moves:
            _, _, _, _, source_index, place = min(moves)
            clusters[source_index].remove(place)
            target.append(place)


def _near_existing_route(candidate, route_places):
    if not route_places or not _has_coordinates(candidate):
        return False
    if any(not _has_coordinates(place) for place in route_places):
        return False
    distances = [_haversine_km(candidate, place) for place in route_places]
    return min(distances) <= MAX_CROSS_CLUSTER_DISTANCE_KM


def _clean_candidates(candidates, destination=None):
    clean = []
    scope = _destination_scope(destination)
    for index, item in enumerate(candidates):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "")).strip()[:255]
        if not name:
            continue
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
        candidate = {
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
        }
        if not _candidate_in_scope(candidate, scope):
            continue
        if any(_are_duplicate_candidates(candidate, previous) for previous in clean):
            continue
        clean.append(candidate)
    return clean


def _kmeans_days(places, day_count, grouping_preference="proximity"):
    """Small deterministic K-means implementation over available coordinates."""
    clusters = [[] for _ in range(day_count)]
    located = [p for p in places if _has_coordinates(p)]
    unlocated = [p for p in places if not _has_coordinates(p)]
    if not located and grouping_preference == "interests":
        # Keep similar categories together, assigning each category group to the lightest day.
        categories = {}
        for place in places:
            categories.setdefault(place["category"].casefold(), []).append(place)
        for category_places in sorted(categories.values(), key=len, reverse=True):
            target = min(range(day_count), key=lambda c: sum(x["duration_minutes"] for x in clusters[c]))
            clusters[target].extend(category_places)
        _repair_empty_clusters(clusters)
        return clusters
    if not located:
        ordered = sorted(places, key=lambda p: p["preference_score"], reverse=True)
        for i, place in enumerate(ordered):
            clusters[i % day_count].append(place)
        _repair_empty_clusters(clusters)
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

    _repair_empty_clusters(clusters)

    # Keep unlocated candidates separate whenever an empty day cluster is available.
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
            next_place = max(
                remaining,
                key=lambda p: (p["preference_score"], -p["_index"]),
            )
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


def _schedule_day(places, workload_limit_minutes):
    """Build a feasible timeline; meal windows do not count as workload."""
    day_start = 9 * 60
    day_end = 21 * 60
    lunch = (12 * 60 + 30, 13 * 60 + 30)
    dinner = (19 * 60, 20 * 60)
    ordered = _nearest_neighbour_order(places)
    entries = []
    workload = 0
    clock = day_start
    previous = None

    for place in ordered:
        distance = _haversine_km(previous, place) if previous else None
        if previous is None:
            travel_minutes = 0
        elif distance is None:
            travel_minutes = UNKNOWN_LOCATION_TRAVEL_MINUTES
        else:
            travel_minutes = int(distance / 25 * 60) + 15
        transition_minutes = 15 if previous else 0
        workload += transition_minutes + travel_minutes + place["duration_minutes"]
        if workload > workload_limit_minutes:
            return None

        transit_start = clock
        transit_duration = transition_minutes + travel_minutes
        for meal_start, meal_end in (lunch, dinner):
            transit_end = transit_start + transit_duration
            if transit_start < meal_end and transit_end > meal_start:
                transit_start = meal_end
        start = transit_start + transit_duration
        end = start + place["duration_minutes"]
        for meal_start, meal_end in (lunch, dinner):
            if start < meal_end and end > meal_start:
                start = meal_end
                end = start + place["duration_minutes"]
        if end > day_end:
            return None

        time_text = f"{start // 60:02d}:{start % 60:02d}"
        details = place["description"]
        cost_text = f"Estimated entry/activity cost: ₹{place['estimated_cost_inr']:,} per person."
        notes = " ".join(part for part in [
            details,
            cost_text,
            place["source_note"],
            f"Estimated visit duration: {place['duration_minutes']} minutes.",
        ] if part)
        if distance is not None:
            notes += f" Approx. {distance:.1f} km from the previous stop; travel time is a rough estimate."
        entries.append({
            "_start": start,
            "_end": end,
            "time": time_text,
            "activity": place["name"],
            "duration_minutes": place["duration_minutes"],
            "notes": notes[:2000],
        })
        clock = end
        previous = place

    if entries:
        first_start = min(entry["_start"] for entry in entries)
        last_end = max(entry["_end"] for entry in entries)
        if first_start < lunch[1] and last_end >= lunch[0]:
            entries.append({
                "_start": lunch[0],
                "_end": lunch[1],
                "time": "12:30",
                "activity": "Lunch break",
                "duration_minutes": lunch[1] - lunch[0],
                "notes": "Reserved meal break; meal costs are not included in attraction estimates.",
            })
        if first_start < dinner[1] and last_end >= dinner[0]:
            entries.append({
                "_start": dinner[0],
                "_end": dinner[1],
                "time": "19:00",
                "activity": "Dinner break",
                "duration_minutes": dinner[1] - dinner[0],
                "notes": "Reserved meal break; meal costs are not included in attraction estimates.",
            })

    entries.sort(key=lambda entry: (entry["_start"], entry["_end"]))
    for sort_order, entry in enumerate(entries):
        entry["sort_order"] = sort_order
        del entry["_start"]
        del entry["_end"]
    return {
        "ordered": ordered,
        "activities": entries,
        "workload_minutes": workload,
    }


def optimize_itinerary(destination, days, candidates, budget_inr=None, schedule_type="balanced", grouping_preference="proximity"):
    places = _clean_candidates(candidates, destination=destination)
    if not places:
        raise ValueError("The planner could not find usable attraction candidates. Try another destination or preferences.")

    schedule_hours = {"relaxed": 6, "balanced": 8, "packed": 10}.get(schedule_type, 8)
    workload_limit_minutes = schedule_hours * 60
    budget_limit = math.inf if budget_inr is None else max(0, int(budget_inr))
    clusters = _kmeans_days(places, days, grouping_preference)
    preferred_by_day = [
        {place["_index"] for place in cluster}
        for cluster in clusters
    ]
    selected_by_day = [[] for _ in range(days)]
    schedules = [None for _ in range(days)]
    remaining = {place["_index"]: place for place in places}
    selected_cost = 0

    def candidate_schedule(day_index, place):
        if selected_cost + place["estimated_cost_inr"] > budget_limit:
            return None
        current = selected_by_day[day_index]
        if current and (
            not _has_coordinates(place)
            or any(not _has_coordinates(item) for item in current)
        ):
            return None
        return _schedule_day(current + [place], workload_limit_minutes)

    def candidate_score(day_index, place):
        day_categories = {
            item["category"].casefold()
            for item in selected_by_day[day_index]
        }
        category_mismatch = (
            grouping_preference == "interests"
            and bool(day_categories)
            and place["category"].casefold() not in day_categories
        )
        return (
            -(place["preference_score"] * 0.7 + place["quality_score"] * 0.3),
            category_mismatch,
            place["duration_minutes"],
            place["_index"],
        )

    while remaining:
        made_progress = False
        for day_index in range(days):
            preferred = sorted(
                (
                    place for place in remaining.values()
                    if place["_index"] in preferred_by_day[day_index]
                ),
                key=lambda place: candidate_score(day_index, place),
            )
            chosen = None
            for place in preferred:
                schedule = candidate_schedule(day_index, place)
                if schedule is not None:
                    chosen = (place, schedule)
                    break

            if chosen is None and selected_by_day[day_index]:
                fallback = sorted(
                    (
                        place for place in remaining.values()
                        if place["_index"] not in preferred_by_day[day_index]
                        and _near_existing_route(place, selected_by_day[day_index])
                    ),
                    key=lambda place: candidate_score(day_index, place),
                )
                for place in fallback:
                    schedule = candidate_schedule(day_index, place)
                    if schedule is not None:
                        chosen = (place, schedule)
                        break

            if chosen is not None:
                place, schedule = chosen
                selected_by_day[day_index].append(place)
                schedules[day_index] = schedule
                selected_cost += place["estimated_cost_inr"]
                del remaining[place["_index"]]
                made_progress = True

        if not made_progress:
            break

    selected = [place for day_places in selected_by_day for place in day_places]
    if not selected:
        raise ValueError("No attractions fit the selected budget and trip duration. Increase the budget or duration.")

    output_days = []
    for day_number, schedule in enumerate(schedules, start=1):
        activities = schedule["activities"] if schedule else []
        output_days.append({
            "day_number": day_number,
            "theme": (
                f"Day {day_number}: {schedule['ordered'][0]['category'].title()}"
                if schedule else f"Day {day_number}: Explore"
            ),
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
            "algorithms": [
                "Score-ranked daily workload allocation",
                "Geographic K-Means clustering" if any(_has_coordinates(place) for place in places)
                else "Category-based grouping" if grouping_preference == "interests"
                else "Score-balanced grouping",
                "Nearest Neighbour + 2-opt route improvement",
            ],
            "schedule_type": schedule_type, "grouping_preference": grouping_preference,
        },
    }
