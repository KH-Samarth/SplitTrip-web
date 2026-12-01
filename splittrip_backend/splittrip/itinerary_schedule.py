"""Time placement for manually reordered itinerary entries."""

import re


DAY_START_MINUTES = 9 * 60
DAY_END_MINUTES = 21 * 60
TRANSITION_BUFFER_MINUTES = 15
DEFAULT_DURATION_MINUTES = 90
MEAL_WINDOWS = {
    "lunch break": (12 * 60 + 30, 13 * 60 + 30),
    "dinner break": (19 * 60, 20 * 60),
}
LEGACY_DURATION_PATTERN = re.compile(
    r"Estimated visit duration:\s*(\d+)\s*minutes\.", re.IGNORECASE
)


def is_meal_break(item):
    activity = str(item.get("activity") or "").strip().casefold()
    return activity in MEAL_WINDOWS


def _duration(item):
    value = item.get("duration_minutes")
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 1440:
        return value, False

    notes = item.get("notes")
    match = LEGACY_DURATION_PATTERN.search(notes if isinstance(notes, str) else "")
    if match:
        legacy_value = int(match.group(1))
        if 1 <= legacy_value <= 1440:
            return legacy_value, False

    return DEFAULT_DURATION_MINUTES, True


def _time_text(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def schedule_itinerary_day(items, ordered_activity_ids=None):
    """Return all entries in schedule order without dropping activities."""
    rows_by_id = {item["id"]: dict(item) for item in items}
    activities = [item for item in items if not is_meal_break(item)]
    meals = [item for item in items if is_meal_break(item)]

    if ordered_activity_ids is None:
        ordered_activities = [rows_by_id[item["id"]] for item in activities]
    else:
        ordered_activities = [
            rows_by_id[item_id] for item_id in ordered_activity_ids
        ]

    scheduled = []
    clock = DAY_START_MINUTES
    missing_duration = False
    over_capacity = False

    for index, item in enumerate(ordered_activities):
        duration, estimated = _duration(item)
        missing_duration = missing_duration or estimated
        transition = TRANSITION_BUFFER_MINUTES if index else 0

        transit_start = clock
        transit_end = transit_start + transition
        for meal_start, meal_end in MEAL_WINDOWS.values():
            if transit_start < meal_end and transit_end > meal_start:
                transit_start = meal_end
                transit_end = transit_start + transition

        start = transit_start + transition
        while True:
            conflicting_window = next(
                (
                    (meal_start, meal_end)
                    for meal_start, meal_end in MEAL_WINDOWS.values()
                    if start < meal_end and start + duration > meal_start
                ),
                None,
            )
            if conflicting_window is None:
                break
            start = conflicting_window[1]

        end = start + duration
        if end > DAY_END_MINUTES:
            over_capacity = True
        scheduled.append({
            **item,
            "activity_time": _time_text(start),
            "_start": start,
        })
        clock = end

    for meal in meals:
        meal_name = str(meal.get("activity") or "").strip().casefold()
        start = MEAL_WINDOWS[meal_name][0]
        scheduled.append({
            **rows_by_id[meal["id"]],
            "activity_time": _time_text(start),
            "_start": start,
        })

    scheduled.sort(key=lambda item: (item["_start"], item["id"]))
    for sort_order, item in enumerate(scheduled):
        item["sort_order"] = sort_order
        del item["_start"]

    warnings = []
    if missing_duration:
        warnings.append(
            "Some activities have no usable duration; 90-minute estimates were used."
        )
    if over_capacity:
        warnings.append(
            "This day exceeds the 09:00–21:00 schedule window. All activities were kept."
        )

    return {"items": scheduled, "warnings": warnings}
