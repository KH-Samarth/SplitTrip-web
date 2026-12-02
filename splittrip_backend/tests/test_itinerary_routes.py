import unittest
from pathlib import Path
from unittest.mock import patch

from splittrip.app import app


class ItineraryRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = 5
        self.access_patcher = patch("splittrip.app.trip_access_error", return_value=None)
        self.access_patcher.start()
        self.resource_access_patcher = patch(
            "splittrip.app.resource_access_error", return_value=None
        )
        self.resource_access_patcher.start()

    def tearDown(self):
        self.access_patcher.stop()
        self.resource_access_patcher.stop()

    def test_get_returns_legacy_rows_and_uses_sort_order_with_legacy_fallback(self):
        legacy_rows = [
            {
                "id": 11,
                "trip_id": 3,
                "day_number": 1,
                "activity": "Lunch break",
                "activity_time": "12:30",
                "duration_minutes": None,
                "sort_order": None,
                "notes": "Meal break",
            }
        ]
        with patch("splittrip.app.query_all", return_value=legacy_rows) as query:
            response = self.client.get("/api/trips/3/itinerary")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), legacy_rows)
        sql = query.call_args.args[0]
        self.assertIn("CASE WHEN sort_order IS NULL THEN activity_time END", sql)
        self.assertIn("CASE WHEN sort_order IS NULL THEN id END", sql)
        self.assertIn("sort_order,id", sql)

    def test_post_adds_duration_and_assigns_next_order_when_omitted(self):
        inserted = {
            "id": 27,
            "trip_id": 3,
            "day_number": 1,
            "activity": "Local museum",
            "activity_time": "14:00",
            "duration_minutes": 75,
            "sort_order": 4,
            "notes": "Manual stop",
        }
        with patch(
            "splittrip.app.query_one",
            side_effect=[{"next_order": 4}, inserted],
        ) as query, patch("splittrip.app.execute", return_value=(27, 1)) as execute:
            response = self.client.post(
                "/api/trips/3/itinerary",
                json={
                    "day_number": 1,
                    "activity": "Local museum",
                    "activity_time": "14:00",
                    "duration_minutes": 75,
                    "notes": "Manual stop",
                },
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json(), inserted)
        self.assertIn("duration_minutes,sort_order,notes", execute.call_args.args[0])
        self.assertEqual(execute.call_args.args[1][-3:], (75, 4, "Manual stop"))
        self.assertEqual(query.call_count, 2)

    def test_post_accepts_explicit_sort_order(self):
        inserted = {"id": 28, "duration_minutes": None, "sort_order": 0}
        with patch("splittrip.app.query_one", return_value=inserted) as query, patch(
            "splittrip.app.execute", return_value=(28, 1)
        ) as execute:
            response = self.client.post(
                "/api/trips/3/itinerary",
                json={
                    "day_number": 1,
                    "activity": "First stop",
                    "duration_minutes": None,
                    "sort_order": 0,
                },
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(query.call_count, 1)
        self.assertEqual(execute.call_args.args[1][-3:-1], (None, 0))

    def test_post_can_add_the_first_activity_to_an_empty_day(self):
        inserted = {"id": 29, "day_number": 2, "activity": "First stop", "sort_order": 0}
        with patch(
            "splittrip.app.query_one",
            side_effect=[{"next_order": 0}, inserted],
        ), patch("splittrip.app.execute", return_value=(29, 1)) as execute:
            response = self.client.post(
                "/api/trips/3/itinerary",
                json={
                    "day_number": 2,
                    "activity": "First stop",
                    "activity_time": "09:00",
                    "duration_minutes": 90,
                },
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(execute.call_args.args[1][5], 0)

    def test_post_rejects_invalid_duration_and_order(self):
        for field, value in (
            ("duration_minutes", 0),
            ("duration_minutes", 1441),
            ("duration_minutes", True),
            ("sort_order", -1),
            ("sort_order", 1.5),
            ("sort_order", True),
        ):
            with self.subTest(field=field, value=value), patch(
                "splittrip.app.execute"
            ) as execute:
                response = self.client.post(
                    "/api/trips/3/itinerary",
                    json={"day_number": 1, "activity": "Stop", field: value},
                )
                self.assertEqual(response.status_code, 400)
                execute.assert_not_called()

    def test_patch_updates_duration_and_order_without_dropping_existing_fields(self):
        old = {
            "id": 11,
            "trip_id": 3,
            "day_number": 1,
            "activity": "Museum",
            "activity_time": "10:00",
            "duration_minutes": 90,
            "sort_order": 1,
            "notes": "Existing note",
        }
        updated = {**old, "duration_minutes": 45, "sort_order": 0}
        with patch(
            "splittrip.app.query_one",
            side_effect=[old, updated],
        ), patch("splittrip.app.execute", return_value=(None, 1)) as execute:
            response = self.client.patch(
                "/api/itinerary/11",
                json={"duration_minutes": 45, "sort_order": 0},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), updated)
        self.assertIn("duration_minutes=%s,sort_order=%s", execute.call_args.args[0])
        self.assertEqual(execute.call_args.args[1], (
            1, "Museum", "10:00", 45, 0, "Existing note", 11
        ))

    def test_patch_rejects_invalid_duration_or_order(self):
        old = {
            "id": 11,
            "day_number": 1,
            "activity": "Museum",
            "activity_time": "10:00",
            "duration_minutes": None,
            "sort_order": None,
            "notes": None,
        }
        for field, value in (
            ("duration_minutes", "90"),
            ("duration_minutes", -10),
            ("sort_order", -1),
        ):
            with self.subTest(field=field, value=value), patch(
                "splittrip.app.query_one", return_value=old
            ), patch("splittrip.app.execute") as execute:
                response = self.client.patch(
                    "/api/itinerary/11",
                    json={field: value},
                )
                self.assertEqual(response.status_code, 400)
                execute.assert_not_called()

    def test_delete_keeps_existing_response_behavior(self):
        with patch("splittrip.app.execute", return_value=(None, 1)) as execute:
            response = self.client.delete("/api/itinerary/11")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"message": "Itinerary item deleted"})
        self.assertIn("DELETE FROM itinerary WHERE id=%s", execute.call_args.args[0])

    def test_migration_adds_nullable_fields_without_rewriting_existing_rows(self):
        migration_path = Path(__file__).resolve().parents[1] / "migration_add_itinerary_customization.sql"
        migration = migration_path.read_text(encoding="utf-8")

        self.assertIn("INFORMATION_SCHEMA.COLUMNS", migration)
        self.assertIn("ALTER TABLE itinerary ADD COLUMN duration_minutes INT NULL", migration)
        self.assertIn("ALTER TABLE itinerary ADD COLUMN sort_order INT NULL", migration)
        self.assertNotIn("UPDATE itinerary", migration)
        self.assertNotIn("DELETE FROM itinerary", migration)

    def test_trip_generation_persists_structured_duration_and_day_order(self):
        class RecordingCursor:
            def __init__(self):
                self.calls = []
                self.lastrowid = 0

            def execute(self, statement, params=()):
                self.calls.append((statement, params))
                if "INSERT INTO trips" in statement:
                    self.lastrowid = 73

            def close(self):
                pass

        class RecordingConnection:
            def __init__(self):
                self.recording_cursor = RecordingCursor()

            def cursor(self):
                return self.recording_cursor

            def commit(self):
                pass

            def rollback(self):
                pass

            def close(self):
                pass

        connection = RecordingConnection()
        plan = {
            "title": "Sample trip",
            "summary": "Sample summary",
            "days": [{
                "day_number": 1,
                "theme": "Day 1: Culture",
                "activities": [
                    {
                        "time": "09:00",
                        "activity": "Museum",
                        "duration_minutes": 90,
                        "sort_order": 0,
                        "notes": "Visit.",
                    },
                    {
                        "time": "12:30",
                        "activity": "Lunch break",
                        "duration_minutes": 60,
                        "sort_order": 1,
                        "notes": "Reserved meal break.",
                    },
                ],
            }],
            "planner_stats": {
                "estimated_attraction_cost_inr": 0,
            },
        }

        with patch("splittrip.app.ensure_trip_planning_columns"), patch(
            "splittrip.app.query_one", return_value={"id": 5}
        ), patch(
            "splittrip.app.generate_place_candidates",
            return_value={"title": "Sample trip", "summary": "Sample summary", "places": []},
        ), patch(
            "splittrip.app.optimize_itinerary", return_value=plan
        ), patch(
            "splittrip.app.get_connection", return_value=connection
        ):
            response = self.client.post(
                "/api/ai/generate",
                json={
                    "destination": "Sample",
                    "days": 1,
                    "created_by": 5,
                    "start_date": "2099-01-01",
                },
            )

        self.assertEqual(response.status_code, 201)
        itinerary_inserts = [
            params
            for statement, params in connection.recording_cursor.calls
            if "INSERT INTO itinerary" in statement
        ]
        self.assertEqual(
            [(params[4], params[5]) for params in itinerary_inserts],
            [(90, 0), (60, 1)],
        )


if __name__ == "__main__":
    unittest.main()
