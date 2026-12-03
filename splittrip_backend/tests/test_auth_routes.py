import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

from splittrip.app import app


class AuthenticationRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def sign_in_as(self, user_id):
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = user_id

    def test_protected_trip_and_nested_routes_reject_unauthenticated_requests(self):
        requests = (
            ("post", "/api/trips"),
            ("get", "/api/trips"),
            ("get", "/api/trips/4"),
            ("patch", "/api/trips/4"),
            ("delete", "/api/trips/4"),
            ("get", "/api/trips/4/members"),
            ("post", "/api/trips/4/members"),
            ("delete", "/api/trips/4/members/12"),
            ("get", "/api/trips/4/itinerary"),
            ("patch", "/api/trips/4/itinerary/schedule"),
            ("post", "/api/trips/4/itinerary"),
            ("post", "/api/trips/4/expenses"),
            ("get", "/api/trips/4/expenses"),
            ("get", "/api/trips/4/balances"),
            ("get", "/api/trips/4/settlements"),
            ("post", "/api/trips/4/settlements"),
            ("patch", "/api/itinerary/12"),
            ("delete", "/api/itinerary/12"),
            ("get", "/api/expenses/7/splits"),
            ("patch", "/api/expenses/7"),
            ("delete", "/api/expenses/7"),
            ("delete", "/api/settlements/9"),
            ("post", "/api/ai/generate"),
        )
        for method, path in requests:
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, json={})
                self.assertEqual(response.status_code, 401)

    def test_login_establishes_a_cookie_session_restored_by_current_user(self):
        user = {
            "id": 12,
            "username": "Sam",
            "email": "sam@example.com",
            "password_hash": generate_password_hash("password123"),
        }
        with patch("splittrip.app.query_one", return_value=user):
            response = self.client.post(
                "/api/users/login",
                json={"email": "SAM@example.com", "password": "password123"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["id"], 12)
        cookie = response.headers["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

        with patch("splittrip.app.query_one", return_value={key: user[key] for key in ("id", "username", "email")}):
            restored = self.client.get("/api/users/me")
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.get_json()["id"], 12)

    def test_invalid_login_does_not_create_authenticated_session(self):
        user = {
            "id": 12,
            "username": "Sam",
            "email": "sam@example.com",
            "password_hash": generate_password_hash("password123"),
        }
        with patch("splittrip.app.query_one", return_value=user):
            response = self.client.post(
                "/api/users/login",
                json={"email": "sam@example.com", "password": "wrongpass"},
            )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.client.get("/api/trips").status_code, 401)

    def test_registration_starts_a_session(self):
        with patch("splittrip.app.query_one", return_value=None), patch(
            "splittrip.app.execute", return_value=(12, 1)
        ):
            response = self.client.post(
                "/api/users",
                json={
                    "full_name": "Sam Traveler",
                    "username": "Sam",
                    "email": "sam@example.com",
                    "password": "password123",
                    "confirm_password": "password123",
                },
            )
        self.assertEqual(response.status_code, 201)
        with patch(
            "splittrip.app.query_one",
            return_value={
                "id": 12,
                "username": "Sam",
                "full_name": None,
                "email": "sam@example.com",
                "preferred_currency": "INR",
            },
        ):
            restored = self.client.get("/api/users/me")
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.get_json()["id"], 12)

    def test_trip_listing_uses_session_identity_not_query_user_id(self):
        self.sign_in_as(12)
        with patch("splittrip.app.ensure_trip_planning_columns"), patch(
            "splittrip.app.query_all", return_value=[]
        ) as query:
            response = self.client.get("/api/trips?user_id=99")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(query.call_args.args[1], (12, 12))
        self.assertIn("AS member_count", query.call_args.args[0])

    def test_trip_detail_includes_actual_member_count(self):
        self.sign_in_as(12)
        trip = {
            "id": 4,
            "created_by": 12,
            "title": "Shared trip",
            "traveller_count": 8,
            "member_count": 3,
        }
        with patch("splittrip.app.ensure_trip_planning_columns"), patch(
            "splittrip.app.trip_access_error", return_value=None
        ), patch("splittrip.app.query_one", return_value=trip) as query:
            response = self.client.get("/api/trips/4")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["member_count"], 3)
        self.assertIn("AS member_count", query.call_args.args[0])

    def test_non_member_cannot_read_trip_or_nested_itinerary(self):
        self.sign_in_as(12)
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 21},
                None,
                {"trip_id": 4},
                {"id": 4, "created_by": 21},
                None,
            ],
        ):
            trip_response = self.client.get("/api/trips/4")
            item_response = self.client.patch("/api/itinerary/8", json={"activity": "Changed"})
        self.assertEqual(trip_response.status_code, 403)
        self.assertEqual(item_response.status_code, 403)

    def test_non_member_cannot_access_expense_or_settlement_records(self):
        requests = (
            ("get", "/api/expenses/7/splits"),
            ("patch", "/api/expenses/7"),
            ("delete", "/api/settlements/9"),
        )
        for method, path in requests:
            with self.subTest(method=method, path=path):
                self.sign_in_as(12)
                with patch(
                    "splittrip.app.query_one",
                    side_effect=[
                        {"trip_id": 4},
                        {"id": 4, "created_by": 21},
                        None,
                    ],
                ):
                    response = getattr(self.client, method)(path, json={})
                self.assertEqual(response.status_code, 403)

    def test_trip_owner_and_member_can_read_authorized_resources(self):
        owner_client = app.test_client()
        with owner_client.session_transaction() as browser_session:
            browser_session["user_id"] = 21
        trip = {
            "id": 4,
            "created_by": 21,
            "title": "Shared trip",
            "description": "Original description",
        }
        with patch("splittrip.app.ensure_trip_planning_columns"), patch(
            "splittrip.app.query_one", return_value=trip
        ):
            owner_response = owner_client.get("/api/trips/4")
        self.assertEqual(owner_response.status_code, 200)

        with patch(
            "splittrip.app.query_one",
            side_effect=[trip, trip, {**trip, "title": "Updated trip"}],
        ), patch("splittrip.app.execute", return_value=(None, 1)):
            owner_update = owner_client.patch("/api/trips/4", json={"title": "Updated trip"})
        self.assertEqual(owner_update.status_code, 200)

        self.sign_in_as(12)
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 21},
                {"is_member": 1},
            ],
        ), patch("splittrip.app.query_all", return_value=[]):
            member_response = self.client.get("/api/trips/4/members")
        self.assertEqual(member_response.status_code, 200)

        inserted_item = {"id": 13, "trip_id": 4, "activity": "Museum"}
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 21},
                {"is_member": 1},
                {"next_order": 0},
                inserted_item,
            ],
        ), patch("splittrip.app.execute", return_value=(13, 1)):
            member_update = self.client.post(
                "/api/trips/4/itinerary",
                json={"day_number": 1, "activity": "Museum"},
            )
        self.assertEqual(member_update.status_code, 201)

        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 21},
                {"is_member": 1},
            ],
        ), patch("splittrip.app.query_all", return_value=[]):
            member_expenses = self.client.get("/api/trips/4/expenses")
        self.assertEqual(member_expenses.status_code, 200)

    def test_member_cannot_change_trip_details_or_manage_membership(self):
        self.sign_in_as(12)
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 21},
                {"id": 4, "created_by": 21},
            ],
        ):
            update_response = self.client.patch("/api/trips/4", json={"title": "Changed"})
            member_response = self.client.post("/api/trips/4/members", json={"user_id": 30})
        self.assertEqual(update_response.status_code, 403)
        self.assertEqual(member_response.status_code, 403)

    def test_owner_identity_is_used_when_creating_a_trip(self):
        class Cursor:
            def __init__(self):
                self.calls = []
                self.lastrowid = 31

            def execute(self, statement, params=()):
                self.calls.append((statement, params))

            def close(self):
                pass

        class Connection:
            def __init__(self):
                self.recording_cursor = Cursor()

            def cursor(self):
                return self.recording_cursor

            def commit(self):
                pass

            def rollback(self):
                pass

            def close(self):
                pass

        self.sign_in_as(12)
        connection = Connection()
        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.post(
                "/api/trips", json={"title": "Shared trip", "created_by": 99}
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(connection.recording_cursor.calls[0][1][2], 12)
        self.assertEqual(connection.recording_cursor.calls[1][1], (31, 12))


if __name__ == "__main__":
    unittest.main()
