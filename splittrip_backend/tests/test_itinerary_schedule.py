import unittest
from copy import deepcopy
from unittest.mock import patch

from mysql.connector import Error
from splittrip.app import app
from splittrip.itinerary_schedule import schedule_itinerary_day


def activity(item_id, name, duration):
    return {
        "id": item_id,
        "day_number": 1,
        "activity": name,
        "activity_time": None,
        "duration_minutes": duration,
        "sort_order": item_id,
        "notes": None,
    }


class ItineraryScheduleTests(unittest.TestCase):
    def test_reordered_activities_are_scheduled_around_preserved_meals(self):
        rows = [
            activity(1, "Museum", 180),
            activity(2, "Garden", 60),
            activity(3, "Market", 60),
            activity(4, "Lunch break", 60),
            activity(5, "Dinner break", 60),
        ]
        result = schedule_itinerary_day(rows, [3, 1, 2])
        items = result["items"]

        self.assertEqual(
            [(item["id"], item["activity_time"]) for item in items],
            [
                (3, "09:00"),
                (4, "12:30"),
                (1, "13:30"),
                (2, "16:45"),
                (5, "19:00"),
            ],
        )
        self.assertEqual([item["id"] for item in items if item["id"] in {1, 2, 3}], [3, 1, 2])
        self.assertEqual(items[1]["activity"], "Lunch break")
        self.assertEqual(items[-1]["activity"], "Dinner break")
        self.assertEqual(result["warnings"], [])

    def test_missing_duration_uses_safe_estimate_and_warns(self):
        result = schedule_itinerary_day([activity(1, "Legacy stop", None)])

        self.assertEqual(result["items"][0]["activity_time"], "09:00")
        self.assertEqual(result["warnings"], [
            "Some activities have no usable duration; 90-minute estimates were used."
        ])

    def test_legacy_duration_note_is_used_without_warning(self):
        item = activity(1, "Legacy stop", None)
        item["notes"] = "Estimated visit duration: 120 minutes."

        result = schedule_itinerary_day([item])

        self.assertEqual(result["warnings"], [])
        self.assertEqual(result["items"][0]["activity_time"], "09:00")

    def test_over_capacity_keeps_all_entries_and_warns(self):
        rows = [activity(item_id, f"Stop {item_id}", 180) for item_id in range(1, 8)]

        result = schedule_itinerary_day(rows)

        self.assertEqual(len(result["items"]), len(rows))
        self.assertTrue(any("exceeds the 09:00" in warning for warning in result["warnings"]))
        self.assertGreater(result["items"][-1]["activity_time"], "21:00")

    def test_empty_day_schedule_is_valid_and_empty(self):
        self.assertEqual(schedule_itinerary_day([], []), {"items": [], "warnings": []})


class ItineraryScheduleRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = 5
        self.access_patcher = patch("splittrip.app.trip_access_error", return_value=None)
        self.access_patcher.start()

    def tearDown(self):
        self.access_patcher.stop()

    def make_connection(self, rows, fail_on_update=None):
        class FakeCursor:
            def __init__(self):
                self.calls = []
                self.updates = 0

            def execute(self, statement, params=()):
                self.calls.append((statement, params))
                if statement.lstrip().startswith("UPDATE itinerary"):
                    self.updates += 1
                    if fail_on_update == self.updates:
                        raise Error("simulated update failure")
                    activity_time, sort_order, duration, notes, item_id = params[:5]
                    row = next(item for item in rows if item["id"] == item_id)
                    row.update({
                        "activity_time": activity_time,
                        "sort_order": sort_order,
                        "duration_minutes": duration,
                        "notes": notes,
                    })

            def fetchall(self):
                return deepcopy(rows)

            def close(self):
                pass

        class FakeConnection:
            def __init__(self):
                self.fake_cursor = FakeCursor()
                self.commits = 0
                self.rollbacks = 0

            def cursor(self, dictionary=False):
                return self.fake_cursor

            def commit(self):
                self.commits += 1

            def rollback(self):
                self.rollbacks += 1

            def close(self):
                pass

        return FakeConnection()

    def test_schedule_route_reorders_and_updates_duration_in_one_transaction(self):
        rows = [
            activity(10, "Museum", 60),
            activity(11, "Garden", 60),
            activity(12, "Lunch break", 60),
        ]
        connection = self.make_connection(rows)

        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.patch(
                "/api/trips/4/itinerary/schedule",
                json={
                    "day_number": 1,
                    "activity_ids": [11, 10],
                    "duration_updates": [{
                        "id": 11,
                        "duration_minutes": 120,
                        "notes": "Estimated visit duration: 120 minutes.",
                    }],
                },
            )

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(connection.commits, 1)
        self.assertEqual(connection.rollbacks, 0)
        self.assertEqual(connection.fake_cursor.updates, 3)
        self.assertEqual(
            [(item["id"], item["activity_time"]) for item in payload["items"]],
            [(11, "09:00"), (10, "11:15"), (12, "12:30")],
        )
        self.assertEqual(
            next(item for item in payload["items"] if item["id"] == 11)["duration_minutes"],
            120,
        )
        self.assertEqual(
            next(item for item in payload["items"] if item["id"] == 11)["notes"],
            "Estimated visit duration: 120 minutes.",
        )

    def test_invalid_order_rolls_back_without_updates(self):
        rows = [activity(10, "Museum", 60), activity(11, "Garden", 60)]
        connection = self.make_connection(rows)

        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.patch(
                "/api/trips/4/itinerary/schedule",
                json={"day_number": 1, "activity_ids": [10]},
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(connection.commits, 0)
        self.assertEqual(connection.rollbacks, 1)
        self.assertEqual(connection.fake_cursor.updates, 0)

    def test_update_failure_rolls_back_the_whole_schedule(self):
        rows = [activity(10, "Museum", 60), activity(11, "Garden", 60)]
        connection = self.make_connection(rows, fail_on_update=2)

        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.patch(
                "/api/trips/4/itinerary/schedule",
                json={"day_number": 1, "activity_ids": [11, 10]},
            )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(connection.commits, 0)
        self.assertEqual(connection.rollbacks, 1)

    def test_schedule_route_does_not_allow_meal_duration_updates(self):
        rows = [activity(10, "Museum", 60), activity(11, "Lunch break", 60)]
        connection = self.make_connection(rows)

        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.patch(
                "/api/trips/4/itinerary/schedule",
                json={
                    "day_number": 1,
                    "activity_ids": [10],
                    "duration_updates": [{"id": 11, "duration_minutes": 30}],
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(connection.fake_cursor.updates, 0)
        self.assertEqual(connection.rollbacks, 1)

    def test_get_reports_over_capacity_after_refresh(self):
        rows = [activity(item_id, f"Stop {item_id}", 180) for item_id in range(1, 8)]

        with patch("splittrip.app.query_all", return_value=rows):
            response = self.client.get("/api/trips/4/itinerary")

        payload = response.get_json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(payload), len(rows))
        self.assertTrue(any("exceeds the 09:00" in warning
                            for warning in payload[0]["schedule_warnings"]))


if __name__ == "__main__":
    unittest.main()
