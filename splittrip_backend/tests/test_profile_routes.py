import unittest
from unittest.mock import patch

from splittrip.app import app


class ProfileRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def sign_in_as(self, user_id=12):
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = user_id

    def test_profile_endpoints_require_authentication(self):
        self.assertEqual(self.client.get("/api/users/me").status_code, 401)
        self.assertEqual(
            self.client.patch("/api/users/me", json={"username": "New name"}).status_code,
            401,
        )

    def test_profile_retrieval_uses_session_identity(self):
        self.sign_in_as()
        profile = {"id": 12, "username": "Sam", "email": "sam@example.com"}
        with patch("splittrip.app.query_one", return_value=profile) as query:
            response = self.client.get("/api/users/me")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), profile)
        self.assertEqual(query.call_args.args[1], (12,))

    def test_update_ignores_client_user_id_and_updates_signed_in_profile(self):
        self.sign_in_as()
        existing = {
            "id": 12,
            "username": "Sam",
            "email": "sam@example.com",
            "full_name": None,
            "preferred_currency": "INR",
        }
        profile = {
            **existing,
            "username": "New name",
        }
        with patch(
            "splittrip.app.query_one", side_effect=[existing, None, profile]
        ), patch("splittrip.app.execute", return_value=(None, 1)) as execute:
            response = self.client.patch(
                "/api/users/me",
                json={"user_id": 99, "username": "New name"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), profile)
        self.assertEqual(
            execute.call_args.args[1], ("New name", None, "INR", 12)
        )

    def test_duplicate_username_is_rejected(self):
        self.sign_in_as()
        existing = {
            "id": 12,
            "username": "Sam",
            "email": "sam@example.com",
            "full_name": None,
            "preferred_currency": "INR",
        }
        with patch(
            "splittrip.app.query_one", side_effect=[existing, {"id": 99}]
        ), patch(
            "splittrip.app.execute"
        ) as execute:
            response = self.client.patch(
                "/api/users/me", json={"username": "Already used"}
            )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"], "That username is already in use")
        execute.assert_not_called()

    def test_invalid_usernames_are_rejected(self):
        self.sign_in_as()
        for username in ("", "   ", "x" * 101, 42, None):
            with self.subTest(username=username), patch(
                "splittrip.app.query_one",
                return_value={
                    "id": 12,
                    "username": "Sam",
                    "email": "sam@example.com",
                    "full_name": None,
                    "preferred_currency": "INR",
                },
            ) as query, patch("splittrip.app.execute") as execute:
                response = self.client.patch(
                    "/api/users/me", json={"username": username}
                )
                self.assertEqual(response.status_code, 400)
                if isinstance(username, str):
                    query.assert_called_once()
                else:
                    query.assert_not_called()
                execute.assert_not_called()

    def test_non_object_profile_body_is_rejected(self):
        self.sign_in_as()
        with patch("splittrip.app.query_one") as query, patch(
            "splittrip.app.execute"
        ) as execute:
            response = self.client.patch("/api/users/me", json=["Not", "an object"])
        self.assertEqual(response.status_code, 400)
        query.assert_not_called()
        execute.assert_not_called()

    def test_profile_route_cannot_target_another_users_id(self):
        self.sign_in_as()
        response = self.client.get("/api/users/99")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
