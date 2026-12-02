import unittest
from pathlib import Path
from unittest.mock import patch

from werkzeug.security import check_password_hash, generate_password_hash

from splittrip.app import app


class ProfileV2RouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def sign_in(self):
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = 12

    def test_existing_account_without_full_name_returns_inr_default(self):
        self.sign_in()
        profile = {
            "id": 12,
            "username": "Sam",
            "email": "sam@example.com",
            "full_name": None,
            "preferred_currency": "INR",
        }
        with patch("splittrip.app.query_one", return_value=profile) as query:
            response = self.client.get("/api/users/me")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), profile)
        self.assertNotIn("password_hash", response.get_json())
        self.assertEqual(query.call_args.args[1], (12,))

    def test_profile_update_persists_full_name_and_currency_on_refresh(self):
        self.sign_in()
        profile = {
            "id": 12,
            "username": "Sam",
            "email": "sam@example.com",
            "full_name": None,
            "preferred_currency": "INR",
        }

        def find_user(sql, params):
            return dict(profile)

        def save_user(sql, params):
            profile.update(
                username=params[0],
                full_name=params[1],
                preferred_currency=params[2],
            )
            return None, 1

        with patch("splittrip.app.query_one", side_effect=find_user), patch(
            "splittrip.app.execute", side_effect=save_user
        ):
            updated = self.client.patch(
                "/api/users/me",
                json={
                    "full_name": "Sam Traveler",
                    "preferred_currency": "USD",
                },
            )
            refreshed = self.client.get("/api/users/me")

        self.assertEqual(updated.status_code, 200)
        self.assertEqual(refreshed.status_code, 200)
        self.assertEqual(refreshed.get_json()["full_name"], "Sam Traveler")
        self.assertEqual(refreshed.get_json()["preferred_currency"], "USD")

    def test_invalid_full_name_and_currency_are_rejected(self):
        self.sign_in()
        invalid_updates = (
            {"full_name": "x" * 151},
            {"full_name": 5},
            {"preferred_currency": "ZZZ"},
            {"preferred_currency": 12},
        )
        for updates in invalid_updates:
            with self.subTest(updates=updates), patch(
                "splittrip.app.query_one"
            ) as query, patch("splittrip.app.execute") as execute:
                response = self.client.patch("/api/users/me", json=updates)
                self.assertEqual(response.status_code, 400)
                query.assert_not_called()
                execute.assert_not_called()

    def test_password_change_requires_authentication(self):
        response = self.client.post(
            "/api/users/me/password",
            json={
                "current_password": "current-pass",
                "new_password": "new-password",
                "confirm_password": "new-password",
            },
        )
        self.assertEqual(response.status_code, 401)

    def test_password_change_verifies_current_hash_and_preserves_session(self):
        self.sign_in()
        old_hash = generate_password_hash("current-password")
        profile = {
            "id": 12,
            "username": "Sam",
            "email": "sam@example.com",
            "full_name": None,
            "preferred_currency": "INR",
        }
        with patch(
            "splittrip.app.query_one", side_effect=[{"password_hash": old_hash}, profile]
        ), patch("splittrip.app.execute") as execute:
            response = self.client.post(
                "/api/users/me/password",
                json={
                    "current_password": "current-password",
                    "new_password": "new-password",
                    "confirm_password": "new-password",
                },
            )
            profile_response = self.client.get("/api/users/me")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"message": "Password changed successfully"})
        self.assertNotIn("password_hash", response.get_json())
        new_hash, user_id = execute.call_args.args[1]
        self.assertEqual(user_id, 12)
        self.assertTrue(check_password_hash(new_hash, "new-password"))
        self.assertEqual(profile_response.status_code, 200)

    def test_incorrect_current_password_is_rejected_without_update(self):
        self.sign_in()
        with patch(
            "splittrip.app.query_one",
            return_value={"password_hash": generate_password_hash("actual-password")},
        ), patch("splittrip.app.execute") as execute:
            response = self.client.post(
                "/api/users/me/password",
                json={
                    "current_password": "wrong-password",
                    "new_password": "new-password",
                    "confirm_password": "new-password",
                },
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()["error"], "Current password is incorrect"
        )
        execute.assert_not_called()

    def test_password_confirmation_and_minimum_length_are_validated(self):
        self.sign_in()
        invalid_requests = (
            {
                "current_password": "current-password",
                "new_password": "new-password",
                "confirm_password": "different-password",
            },
            {
                "current_password": "current-password",
                "new_password": "short",
                "confirm_password": "short",
            },
        )
        for password_data in invalid_requests:
            with self.subTest(password_data=password_data), patch(
                "splittrip.app.query_one"
            ) as query, patch("splittrip.app.execute") as execute:
                response = self.client.post(
                    "/api/users/me/password", json=password_data
                )
                self.assertEqual(response.status_code, 400)
                query.assert_not_called()
                execute.assert_not_called()

    def test_profile_migration_is_additive_and_schema_defaults_currency(self):
        backend = Path(__file__).resolve().parents[1]
        migration = (backend / "migration_add_profile_v2.sql").read_text(
            encoding="utf-8"
        )
        schema = (backend / "schema.sql").read_text(encoding="utf-8")

        self.assertIn("ADD COLUMN IF NOT EXISTS full_name VARCHAR(150) NULL", migration)
        self.assertIn(
            "ADD COLUMN IF NOT EXISTS preferred_currency CHAR(3) NOT NULL DEFAULT 'INR'",
            migration,
        )
        self.assertIn("full_name VARCHAR(150) NULL", schema)
        self.assertIn("preferred_currency CHAR(3) NOT NULL DEFAULT 'INR'", schema)
        self.assertNotIn("DELETE FROM users", migration)
        self.assertNotIn("UPDATE users", migration)


if __name__ == "__main__":
    unittest.main()
