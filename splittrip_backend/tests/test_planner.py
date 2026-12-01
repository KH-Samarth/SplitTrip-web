import unittest
from unittest.mock import patch

from splittrip.planner import (
    _clean_candidates,
    _haversine_km,
    _nearest_neighbour_order,
    _schedule_day,
    optimize_itinerary,
)


def _place(
    name,
    duration=90,
    cost=0,
    latitude=35.0,
    longitude=135.0,
    preference_score=8,
    quality_score=8,
):
    return {
        "name": name,
        "category": "culture",
        "description": f"Visit {name}.",
        "estimated_cost_inr": cost,
        "duration_minutes": duration,
        "preference_score": preference_score,
        "quality_score": quality_score,
        "latitude": latitude,
        "longitude": longitude,
    }


def _attractions(result):
    return [
        activity
        for day in result["days"]
        for activity in day["activities"]
        if activity["activity"] not in {
            "Lunch break",
            "Dinner break",
            "Flexible exploration and rest",
        }
    ]


class OptimizeItineraryTests(unittest.TestCase):
    def test_pace_settings_enforce_daily_workload_limits(self):
        places = [_place(f"Place {index}", duration=75) for index in range(10)]
        expected_counts = {"relaxed": 3, "balanced": 4, "packed": 5}

        for pace, expected_count in expected_counts.items():
            with self.subTest(pace=pace):
                result = optimize_itinerary("Kyoto", 1, places, schedule_type=pace)
                self.assertEqual(len(_attractions(result)), expected_count)

    def test_lunch_is_scheduled_and_attractions_do_not_cross_it(self):
        places = [_place(f"Place {index}") for index in range(5)]
        result = optimize_itinerary(
            "Kyoto",
            1,
            places,
            schedule_type="balanced",
        )
        entries = result["days"][0]["activities"]
        lunch = next(entry for entry in entries if entry["activity"] == "Lunch break")
        durations = {place["name"]: place["duration_minutes"] for place in places}

        self.assertEqual(lunch["time"], "12:30")
        for activity in _attractions(result):
            start = int(activity["time"][:2]) * 60 + int(activity["time"][3:])
            end = start + durations[activity["activity"]]
            self.assertTrue(end <= 12 * 60 + 30 or start >= 13 * 60 + 30)
        self.assertTrue(any(activity["time"] >= "13:30" for activity in _attractions(result)))

    def test_afternoon_activities_are_scheduled_when_workload_allows(self):
        result = optimize_itinerary(
            "Kyoto",
            1,
            [_place(f"Place {index}") for index in range(4)],
            schedule_type="balanced",
        )

        self.assertTrue(any(activity["time"] >= "13:30" for activity in _attractions(result)))

    def test_evening_activity_and_dinner_are_scheduled_when_appropriate(self):
        places = [_place(f"Place {index}", duration=45) for index in range(10)]
        result = optimize_itinerary(
            "Kyoto",
            1,
            places,
            schedule_type="packed",
        )
        entries = result["days"][0]["activities"]
        dinner = next(entry for entry in entries if entry["activity"] == "Dinner break")
        durations = {place["name"]: place["duration_minutes"] for place in places}

        self.assertEqual(dinner["time"], "19:00")
        for activity in _attractions(result):
            start = int(activity["time"][:2]) * 60 + int(activity["time"][3:])
            end = start + durations[activity["activity"]]
            self.assertTrue(end <= 19 * 60 or start >= 20 * 60)
        self.assertTrue(any(activity["time"] >= "20:00" for activity in _attractions(result)))

    def test_dinner_is_omitted_when_schedule_does_not_extend_to_evening(self):
        result = optimize_itinerary(
            "Kyoto",
            1,
            [_place("Morning visit", duration=60)],
            schedule_type="balanced",
        )

        self.assertNotIn(
            "Dinner break",
            [activity["activity"] for activity in result["days"][0]["activities"]],
        )

    def test_travel_time_counts_toward_daily_workload(self):
        places = [
            _place("West site", duration=120, latitude=0, longitude=0),
            _place("East site", duration=120, latitude=0, longitude=0.9),
        ]
        result = optimize_itinerary("Kyoto", 1, places, schedule_type="balanced")

        self.assertEqual(len(_attractions(result)), 1)

    def test_candidates_are_distributed_across_days(self):
        result = optimize_itinerary(
            "Kyoto",
            3,
            [_place(f"Place {index}") for index in range(6)],
            schedule_type="balanced",
        )

        self.assertEqual(
            [len([item for item in day["activities"] if item["activity"].startswith("Place ")])
             for day in result["days"]],
            [2, 2, 2],
        )

    def test_days_remain_open_when_there_are_not_enough_candidates(self):
        result = optimize_itinerary(
            "Kyoto",
            4,
            [_place("First visit"), _place("Second visit")],
            schedule_type="balanced",
        )

        self.assertEqual(len(_attractions(result)), 2)
        self.assertEqual(
            sum(
                item["activity"] == "Flexible exploration and rest"
                for day in result["days"]
                for item in day["activities"]
            ),
            2,
        )

    def test_budget_is_respected(self):
        result = optimize_itinerary(
            "Kyoto",
            1,
            [_place(f"Paid place {index}", cost=100) for index in range(3)],
            budget_inr=150,
        )

        self.assertLessEqual(result["planner_stats"]["estimated_attraction_cost_inr"], 150)
        self.assertEqual(result["planner_stats"]["estimated_attraction_cost_inr"], 100)

    def test_every_selected_attraction_is_in_output_and_shape_is_compatible(self):
        result = optimize_itinerary(
            "Kyoto",
            2,
            [_place(f"Place {index}") for index in range(5)],
            schedule_type="balanced",
        )
        activities = _attractions(result)

        self.assertEqual(len(activities), result["planner_stats"]["selected_count"])
        self.assertEqual(
            set(result),
            {"title", "summary", "days", "planner_stats"},
        )
        for day in result["days"]:
            self.assertEqual(set(day), {"day_number", "theme", "activities"})
            for activity in day["activities"]:
                self.assertEqual(
                    set(activity),
                    {"time", "activity", "duration_minutes", "sort_order", "notes"},
                )
                self.assertIsInstance(activity["duration_minutes"], int)
        for day in result["days"]:
            self.assertEqual(
                [activity["sort_order"] for activity in day["activities"]],
                list(range(len(day["activities"]))),
            )
            for activity in day["activities"]:
                if activity["activity"] in {"Lunch break", "Dinner break"}:
                    self.assertEqual(activity["duration_minutes"], 60)

    def test_separated_geographic_clusters_stay_on_separate_days(self):
        kyoto = [_place("Kyoto A", latitude=35, longitude=135),
                 _place("Kyoto B", latitude=35.01, longitude=135.01)]
        paris = [_place("Paris A", latitude=48.85, longitude=2.35),
                 _place("Paris B", latitude=48.86, longitude=2.36)]

        result = optimize_itinerary("Kyoto", 2, kyoto + paris)

        day_places = [
            {item["activity"] for item in day["activities"]
             if item["activity"] not in {"Lunch break", "Dinner break"}}
            for day in result["days"]
        ]
        self.assertTrue(all(names <= {"Kyoto A", "Kyoto B"} or
                            names <= {"Paris A", "Paris B"} for names in day_places))
        self.assertEqual(sum(bool(names) for names in day_places), 2)

    def test_nearby_cross_cluster_candidate_is_allowed_after_own_cluster_fails(self):
        places = [
            _place("Route anchor", duration=90, latitude=0, longitude=0, preference_score=9),
            _place("Own cluster long visit", duration=360, latitude=0, longitude=0.2,
                   preference_score=8),
            _place("Remote route", duration=180, latitude=2, longitude=2, preference_score=10),
            _place("Nearby fallback", duration=60, latitude=0, longitude=0.05,
                   preference_score=7),
        ]
        clusters = [
            ["Route anchor", "Own cluster long visit"],
            ["Remote route", "Nearby fallback"],
        ]

        def assigned_clusters(candidates, day_count, grouping_preference):
            by_name = {place["name"]: place for place in candidates}
            return [[by_name[name] for name in cluster] for cluster in clusters]

        with patch("splittrip.planner._kmeans_days", side_effect=assigned_clusters):
            result = optimize_itinerary("Kyoto", 2, places)

        first_day = [item["activity"] for item in result["days"][0]["activities"]]
        self.assertIn("Nearby fallback", first_day)
        self.assertNotIn("Own cluster long visit", first_day)

    def test_distant_cross_cluster_candidate_is_not_added_to_fill_a_day(self):
        places = [
            _place("Route anchor", duration=90, latitude=0, longitude=0, preference_score=9),
            _place("Own cluster long visit", duration=360, latitude=0, longitude=0.2,
                   preference_score=8),
            _place("Remote A", duration=180, latitude=50, longitude=50, preference_score=10),
            _place("Remote B", duration=180, latitude=50, longitude=50.01, preference_score=10),
            _place("Distant fallback", duration=60, latitude=20, longitude=20,
                   preference_score=1),
        ]
        clusters = [
            ["Route anchor", "Own cluster long visit"],
            ["Remote A", "Remote B", "Distant fallback"],
        ]

        def assigned_clusters(candidates, day_count, grouping_preference):
            by_name = {place["name"]: place for place in candidates}
            return [[by_name[name] for name in cluster] for cluster in clusters]

        with patch("splittrip.planner._kmeans_days", side_effect=assigned_clusters):
            result = optimize_itinerary("Kyoto", 2, places)

        activities = {
            item["activity"]
            for day in result["days"]
            for item in day["activities"]
        }
        self.assertNotIn("Distant fallback", activities)

    def test_empty_geographic_cluster_is_repaired_when_candidates_allow(self):
        places = [
            _place("Same point A"),
            _place("Same point B"),
            _place("Separate point", latitude=35.2, longitude=135.2),
        ]

        result = optimize_itinerary("Kyoto", 3, places)

        self.assertEqual(
            [sum(item["activity"].startswith(("Same point", "Separate point"))
                 for item in day["activities"]) for day in result["days"]],
            [1, 1, 1],
        )

    def test_unlocated_and_partial_coordinate_candidates_are_not_assumed_nearby(self):
        all_unlocated = [
            _place("Unknown A", latitude=None, longitude=None),
            _place("Unknown B", latitude=None, longitude=None),
        ]
        result = optimize_itinerary("Kyoto", 2, all_unlocated)
        self.assertEqual(len(_attractions(result)), 2)
        self.assertTrue(all(
            len([item for item in day["activities"]
                 if item["activity"].startswith("Unknown ")]) <= 1
            for day in result["days"]
        ))

        partial = [
            _place("Partial location", latitude=35, longitude=None),
            _place("Known location", latitude=35, longitude=135),
        ]
        result = optimize_itinerary("Kyoto", 1, partial)
        self.assertEqual(len(_attractions(result)), 1)

    def test_day_stays_light_when_neither_own_nor_nearby_candidates_fit(self):
        places = [
            _place("Route anchor", duration=90, latitude=0, longitude=0),
            _place("Unusable own candidate", duration=360, latitude=0, longitude=0.2),
            _place("Distant candidate", duration=360, latitude=1, longitude=1),
        ]
        clusters = [
            ["Route anchor", "Unusable own candidate"],
            ["Distant candidate"],
        ]

        def assigned_clusters(candidates, day_count, grouping_preference):
            by_name = {place["name"]: place for place in candidates}
            return [[by_name[name] for name in cluster] for cluster in clusters]

        with patch("splittrip.planner._kmeans_days", side_effect=assigned_clusters):
            result = optimize_itinerary("Kyoto", 2, places)

        self.assertEqual(len(_attractions(result)), 1)
        self.assertIn(
            "Flexible exploration and rest",
            [item["activity"] for item in result["days"][1]["activities"]],
        )

    def test_known_coordinate_travel_keeps_existing_estimate(self):
        places = _clean_candidates([
            _place("West", duration=60, latitude=0, longitude=0),
            _place("East", duration=60, latitude=0, longitude=0.01),
        ])
        distance = _haversine_km(places[0], places[1])

        schedule = _schedule_day(places, 240)

        expected_travel = int(distance / 25 * 60) + 15
        self.assertEqual(schedule["workload_minutes"], 120 + expected_travel + 15)

    def test_two_missing_locations_use_fallback_and_separate_transition_buffer(self):
        places = _clean_candidates([
            _place("Unknown A", duration=60, latitude=None, longitude=None),
            _place("Unknown B", duration=60, latitude=None, longitude=None),
        ])

        schedule = _schedule_day(places, 165)

        self.assertEqual(schedule["workload_minutes"], 60 + 30 + 15 + 60)

    def test_known_and_unknown_locations_use_fallback_travel(self):
        places = _clean_candidates([
            _place("Known", duration=60, latitude=0, longitude=0),
            _place("Unknown", duration=60, latitude=None, longitude=None),
        ])

        schedule = _schedule_day(places, 165)

        self.assertEqual(schedule["workload_minutes"], 165)

    def test_partial_coordinates_use_fallback_travel_safely(self):
        places = _clean_candidates([
            _place("Partial", duration=60, latitude=0, longitude=None),
            _place("Located", duration=60, latitude=0, longitude=0.01),
        ])

        schedule = _schedule_day(places, 165)

        self.assertEqual(schedule["workload_minutes"], 165)

    def test_first_attraction_has_no_inter_attraction_travel_charge(self):
        places = _clean_candidates([
            _place("First", duration=90, latitude=None, longitude=None),
        ])

        schedule = _schedule_day(places, 90)

        self.assertEqual(schedule["workload_minutes"], 90)
        self.assertEqual(schedule["activities"][0]["time"], "09:00")

    def test_unknown_travel_estimate_affects_daily_feasibility(self):
        places = _clean_candidates([
            _place("Unknown A", duration=150, latitude=None, longitude=None),
            _place("Unknown B", duration=150, latitude=None, longitude=None),
        ])

        self.assertIsNone(_schedule_day(places, 344))
        schedule = _schedule_day(places, 345)
        self.assertEqual(schedule["workload_minutes"], 345)

    def test_route_order_prefers_comparable_distance_over_unknown_distance(self):
        places = _clean_candidates([
            _place("Anchor", preference_score=10, latitude=0, longitude=0),
            _place("Unknown", preference_score=9, latitude=None, longitude=None),
            _place("Nearby", preference_score=8, latitude=0, longitude=0.01),
        ])

        ordered = _nearest_neighbour_order(places)

        self.assertEqual([place["name"] for place in ordered], ["Anchor", "Nearby", "Unknown"])

    def test_godavari_region_filter_keeps_intended_areas_and_rejects_tirupati(self):
        destination = "East and West Godavari region"
        candidates = [
            _place("Rajamahendravaram temple", latitude=17.0005, longitude=81.8040),
            _place("Kakinada Beach", latitude=16.9891, longitude=82.2475),
            _place("Eluru church", latitude=16.7107, longitude=81.0952),
            _place("Vijayawada temple", latitude=16.5062, longitude=80.6480),
            _place("Tirupati temple", latitude=13.6288, longitude=79.4192),
            _place("Tirumala Venkateswara Temple", latitude=None, longitude=None),
        ]

        cleaned = _clean_candidates(candidates, destination=destination)

        self.assertEqual(
            {place["name"] for place in cleaned},
            {
                "Rajamahendravaram temple",
                "Kakinada Beach",
                "Eluru church",
                "Vijayawada temple",
            },
        )
        result = optimize_itinerary(destination, 3, candidates, schedule_type="packed")
        self.assertEqual(result["planner_stats"]["candidate_count"], 4)
        self.assertNotIn("Tirupati temple", {
            activity["activity"] for activity in _attractions(result)
        })

    def test_semantic_duplicates_are_removed_but_distinct_nearby_places_remain(self):
        candidates = [
            _place(
                "Tirumala Venkateswara Temple",
                latitude=13.6833,
                longitude=79.3470,
            ),
            _place(
                "Tirumala Venkateswara Temple (Venkateswara Temple, Tirupati)",
                latitude=13.6834,
                longitude=79.3471,
            ),
            _place(
                "Kakinada Beach",
                latitude=16.9891,
                longitude=82.2475,
            ),
            _place(
                "Kakinada Beach Sunset Walk",
                latitude=16.9892,
                longitude=82.2476,
            ),
            _place(
                "Kakinada Beach Park",
                latitude=16.9891,
                longitude=82.2475,
            ),
        ]

        cleaned = _clean_candidates(candidates)

        self.assertEqual(
            [place["name"] for place in cleaned],
            [
                "Tirumala Venkateswara Temple",
                "Kakinada Beach",
                "Kakinada Beach Park",
            ],
        )

    def test_missing_coordinates_use_name_description_and_category_evidence(self):
        temple_description = "A major Hindu temple in Tirumala visited by pilgrims."
        first = _place("Tirumala Venkateswara Temple", latitude=None, longitude=None)
        first["description"] = temple_description
        alias = _place(
            "Tirumala Venkateswara Temple (Venkateswara Temple, Tirupati)",
            latitude=None,
            longitude=None,
        )
        alias["description"] = temple_description
        conflicting_category = _place(
            "Tirumala Venkateswara Temple",
            latitude=None,
            longitude=None,
        )
        conflicting_category["category"] = "food"
        conflicting_category["description"] = temple_description

        cleaned = _clean_candidates([
            first,
            alias,
            conflicting_category,
            _place("Museum", latitude=None, longitude=None),
            _place("Museum", latitude=None, longitude=None),
        ])

        self.assertEqual(
            [place["name"] for place in cleaned],
            [
                "Tirumala Venkateswara Temple",
                "Tirumala Venkateswara Temple",
                "Museum",
            ],
        )

    def test_unrelated_destination_keeps_candidates_outside_godavari_scope(self):
        candidates = [
            _place("Kakinada Beach", latitude=16.9891, longitude=82.2475),
            _place("Tirupati temple", latitude=13.6288, longitude=79.4192),
        ]

        cleaned = _clean_candidates(candidates, destination="Kyoto")

        self.assertEqual(
            {place["name"] for place in cleaned},
            {"Kakinada Beach", "Tirupati temple"},
        )


if __name__ == "__main__":
    unittest.main()
