import unittest
from pathlib import Path
from unittest.mock import patch

from mysql.connector import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from splittrip.app import app


class RegistrationV3RouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    @staticmethod
    def registration_data(**updates):
        data = {
            "full_name": "Sam Traveler",
            "username": "Samarth",
            "email": "sam@example.com",
            "password": "secure-password",
            "confirm_password": "secure-password",
        }
        data.update(updates)
        return data

    def test_registration_saves_required_fields_hashes_password_and_starts_session(self):
        with patch("splittrip.app.query_one", return_value=None), patch(
            "splittrip.app.execute", return_value=(12, 1)
        ) as execute:
            response = self.client.post(
                "/api/users", json=self.registration_data(username="  Samarth  ")
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.get_json(),
            {
                "id": 12,
                "username": "Samarth",
                "full_name": "Sam Traveler",
                "email": "sam@example.com",
            },
        )
        self.assertNotIn("password_hash", response.get_json())
        sql, params = execute.call_args.args
        self.assertIn("INSERT INTO users (username,full_name,email,password_hash)", sql)
        self.assertEqual(params[0:3], ("Samarth", "Sam Traveler", "sam@example.com"))
        self.assertTrue(check_password_hash(params[3], "secure-password"))
        with self.client.session_transaction() as browser_session:
            self.assertEqual(browser_session["user_id"], 12)

    def test_registration_requires_nonempty_full_name(self):
        for full_name in (None, "", "   "):
            with self.subTest(full_name=full_name), patch(
                "splittrip.app.query_one"
            ) as query, patch("splittrip.app.execute") as execute:
                response = self.client.post(
                    "/api/users", json=self.registration_data(full_name=full_name)
                )
                self.assertEqual(response.status_code, 400)
                query.assert_not_called()
                execute.assert_not_called()

    def test_registration_rejects_invalid_username_and_confirmation(self):
        invalid_payloads = (
            self.registration_data(username="!!!"),
            self.registration_data(username="x" * 101),
            self.registration_data(confirm_password="different-password"),
            self.registration_data(email="not-an-email"),
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload), patch(
                "splittrip.app.query_one"
            ) as query, patch("splittrip.app.execute") as execute:
                response = self.client.post("/api/users", json=payload)
                self.assertEqual(response.status_code, 400)
                query.assert_not_called()
                execute.assert_not_called()

    def test_duplicate_username_and_case_insensitive_collision_are_rejected(self):
        def find_username(sql, params):
            return {"id": 41} if params[0].casefold() == "samarth".casefold() else None

        for requested_username in ("Samarth", "samarth"):
            with self.subTest(username=requested_username), patch(
                "splittrip.app.query_one", side_effect=find_username
            ) as query, patch("splittrip.app.execute") as execute:
                response = self.client.post(
                    "/api/users",
                    json=self.registration_data(username=requested_username),
                )
                self.assertEqual(response.status_code, 409)
                self.assertEqual(
                    response.get_json()["error"], "That username is already in use"
                )
                self.assertIn("WHERE username=%s", query.call_args.args[0])
                self.assertEqual(query.call_args.args[1], (requested_username,))
                execute.assert_not_called()

    def test_duplicate_email_is_rejected(self):
        with patch(
            "splittrip.app.query_one", side_effect=[None, {"id": 41}]
        ) as query, patch("splittrip.app.execute") as execute:
            response = self.client.post("/api/users", json=self.registration_data())

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"], "That email is already registered")
        self.assertIn("WHERE email=%s", query.call_args.args[0])
        self.assertEqual(query.call_args.args[1], ("sam@example.com",))
        execute.assert_not_called()

    def test_duplicate_registration_race_returns_conflict(self):
        with patch("splittrip.app.query_one", return_value=None), patch(
            "splittrip.app.execute",
            side_effect=IntegrityError(msg="duplicate key", errno=1062),
        ):
            response = self.client.post("/api/users", json=self.registration_data())

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.get_json()["error"],
            "That username or email is already in use",
        )
        with self.client.session_transaction() as browser_session:
            self.assertNotIn("user_id", browser_session)

    def test_public_availability_endpoint_returns_only_boolean(self):
        with patch("splittrip.app.query_one", return_value=None) as query:
            available = self.client.get(
                "/api/users/username-availability?username=%20Samarth%20"
            )
        self.assertEqual(available.status_code, 200)
        self.assertEqual(available.get_json(), {"available": True})
        self.assertEqual(query.call_args.args[1], ("Samarth",))

        with patch("splittrip.app.query_one", return_value={"id": 12}):
            unavailable = self.client.get(
                "/api/users/username-availability?username=samarth"
            )
        self.assertEqual(unavailable.status_code, 200)
        self.assertEqual(unavailable.get_json(), {"available": False})

    def test_availability_rejects_invalid_username_without_database_lookup(self):
        with patch("splittrip.app.query_one") as query:
            response = self.client.get(
                "/api/users/username-availability?username=%21%21%21"
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.get_json())
        query.assert_not_called()

    def test_availability_excludes_the_authenticated_user_using_session_identity(self):
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = 12
        with patch("splittrip.app.query_one", return_value=None) as query:
            response = self.client.get(
                "/api/users/username-availability?username=samarth&user_id=99"
            )
        self.assertEqual(response.get_json(), {"available": True})
        self.assertEqual(query.call_args.args[1], ("samarth", 12))

    def test_existing_account_without_full_name_can_still_log_in(self):
        account = {
            "id": 12,
            "username": "Legacy User",
            "email": "legacy@example.com",
            "password_hash": generate_password_hash("secure-password"),
        }
        profile = {
            "id": 12,
            "username": "Legacy User",
            "full_name": None,
            "email": "legacy@example.com",
            "preferred_currency": "INR",
        }
        with patch("splittrip.app.query_one", side_effect=[account, profile]):
            response = self.client.post(
                "/api/users/login",
                json={"email": "legacy@example.com", "password": "secure-password"},
            )
            current_user = self.client.get("/api/users/me")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(current_user.status_code, 200)
        self.assertIsNone(current_user.get_json()["full_name"])

    def test_profile_username_change_updates_only_the_session_user_row(self):
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = 12
        profile = {
            "id": 12,
            "username": "Sam",
            "full_name": None,
            "email": "sam@example.com",
            "preferred_currency": "INR",
        }
        relationships = {
            "trip_created_by": 12,
            "trip_member_user_id": 12,
            "expense_paid_by": 12,
            "expense_split_user_id": 12,
            "settlement_user_id": 12,
        }

        def find_user(sql, params):
            if "username=%s AND id<>%s" in sql:
                return None
            return dict(profile)

        def update_user(sql, params):
            self.assertIn("UPDATE users", sql)
            self.assertIn("WHERE id=%s", sql)
            self.assertNotIn("trip_members", sql)
            self.assertNotIn("expenses", sql)
            self.assertNotIn("expense_splits", sql)
            profile["username"] = params[0]
            return None, 1

        with patch("splittrip.app.query_one", side_effect=find_user), patch(
            "splittrip.app.execute", side_effect=update_user
        ) as execute:
            response = self.client.patch(
                "/api/users/me", json={"username": "Samarth"}
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["username"], "Samarth")
        self.assertEqual(execute.call_args.args[1][-1], 12)
        self.assertEqual(
            relationships,
            {
                "trip_created_by": 12,
                "trip_member_user_id": 12,
                "expense_paid_by": 12,
                "expense_split_user_id": 12,
                "settlement_user_id": 12,
            },
        )

    def test_username_migration_checks_collisions_before_adding_unique_indexes(self):
        backend = Path(__file__).resolve().parents[1]
        migration = (backend / "migration_user_identity_uniqueness.sql").read_text(
            encoding="utf-8"
        )
        schema = (backend / "schema.sql").read_text(encoding="utf-8")

        self.assertIn("Username collisions exist", migration)
        self.assertIn("Email collisions exist", migration)
        self.assertIn("utf8mb4_0900_ai_ci", migration)
        self.assertIn("UNIQUE KEY uq_users_username (username)", schema)
        self.assertIn("UNIQUE KEY uq_users_email (email)", schema)
        self.assertLess(
            migration.index("Username collisions exist"),
            migration.index("ALTER TABLE users"),
        )
        self.assertNotIn("UPDATE users", migration)
        self.assertNotIn("DELETE FROM users", migration)


if __name__ == "__main__":
    unittest.main()
