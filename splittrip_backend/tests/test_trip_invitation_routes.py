import unittest
from unittest.mock import patch

from mysql.connector import IntegrityError

from splittrip.app import app


class InvitationCursor:
    def __init__(self, invitation, existing_member=None, traveller_count=3, member_count=1):
        self.invitation = invitation
        self.existing_member = existing_member
        self.traveller_count = traveller_count
        self.member_count = member_count
        self.calls = []
        self.rowcount = 0
        self.lastrowid = 32
        self._result = None

    def execute(self, statement, params=()):
        self.calls.append((statement, params))
        if "FROM trip_invitations WHERE id=%s FOR UPDATE" in statement:
            self._result = self.invitation
        elif "SELECT traveller_count FROM trips" in statement:
            self._result = {"traveller_count": self.traveller_count}
        elif "SELECT COUNT(*) AS member_count FROM trip_members" in statement:
            self._result = {"member_count": self.member_count}
        elif "SELECT COUNT(*) AS pending_count FROM trip_invitations" in statement:
            self._result = {"pending_count": 0}
        elif "SELECT user_id FROM trip_members" in statement:
            self._result = self.existing_member
        elif statement.startswith("UPDATE trip_invitations"):
            self.rowcount = 1
            self._result = None
        else:
            self._result = None

    def fetchone(self):
        result = self._result
        self._result = None
        return result

    def close(self):
        pass


class InvitationConnection:
    def __init__(self, invitation, existing_member=None, **cursor_options):
        self.recording_cursor = InvitationCursor(
            invitation, existing_member, **cursor_options
        )
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self, dictionary=False):
        return self.recording_cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class CreateInvitationCursor:
    def __init__(
        self, traveller_count=3, member_count=1, pending_count=0, fail_insert=False
    ):
        self.traveller_count = traveller_count
        self.member_count = member_count
        self.pending_count = pending_count
        self.fail_insert = fail_insert
        self.calls = []
        self.lastrowid = 31
        self._result = None

    def execute(self, statement, params=()):
        self.calls.append((statement, params))
        if statement.startswith("INSERT INTO trip_invitations") and self.fail_insert:
            raise IntegrityError("duplicate pending invitation")
        if "SELECT traveller_count FROM trips" in statement:
            self._result = {"traveller_count": self.traveller_count}
        elif "SELECT COUNT(*) AS member_count FROM trip_members" in statement:
            self._result = {"member_count": self.member_count}
        elif "SELECT COUNT(*) AS pending_count FROM trip_invitations" in statement:
            self._result = {"pending_count": self.pending_count}
        else:
            self._result = None

    def fetchone(self):
        result = self._result
        self._result = None
        return result

    def close(self):
        pass


class CreateInvitationConnection:
    def __init__(self, **cursor_options):
        self.recording_cursor = CreateInvitationCursor(**cursor_options)
        self.commits = 0
        self.rollbacks = 0

    def cursor(self, dictionary=False):
        return self.recording_cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


class TripInvitationRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def sign_in_as(self, user_id):
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = user_id

    def test_owner_can_invite_existing_username_without_exposing_email(self):
        self.sign_in_as(7)
        invitee = {"id": 12, "username": "Traveler"}
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 7},
                invitee,
                None,
                None,
            ],
        ), patch(
            "splittrip.app.get_connection",
            return_value=CreateInvitationConnection(),
        ) as get_connection:
            response = self.client.post(
                "/api/trips/4/invitations",
                json={"username": "  Traveler  "},
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json(), {
            "id": 31,
            "invited_username": "Traveler",
            "status": "pending",
        })
        create_connection = get_connection.return_value
        insert = next(
            call for call in create_connection.recording_cursor.calls
            if call[0].startswith("INSERT INTO trip_invitations")
        )
        self.assertEqual(insert[1], (4, 12, 7))
        self.assertNotIn("email", response.get_json())

    def test_pending_invitations_reserve_trip_capacity(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 7},
                {"id": 12, "username": "Traveler"},
                None,
                None,
            ],
        ), patch(
            "splittrip.app.get_connection",
            return_value=CreateInvitationConnection(
                traveller_count=3,
                member_count=2,
                pending_count=1,
            ),
        ) as get_connection:
            response = self.client.post(
                "/api/trips/4/invitations",
                json={"username": "Traveler"},
            )
        self.assertEqual(response.status_code, 409)
        self.assertIn("Trip is full", response.get_json()["error"])
        connection = get_connection.return_value
        self.assertFalse(any(
            call[0].startswith("INSERT INTO trip_invitations")
            for call in connection.recording_cursor.calls
        ))
        self.assertEqual(connection.rollbacks, 1)

    def test_unknown_username_is_handled_without_account_details(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            side_effect=[{"id": 4, "created_by": 7}, None],
        ):
            response = self.client.post(
                "/api/trips/4/invitations",
                json={"username": "unknown"},
            )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"], "Invitation could not be created")

    def test_invalid_username_is_rejected(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            return_value={"id": 4, "created_by": 7},
        ) as query, patch("splittrip.app.execute") as insert:
            response = self.client.post(
                "/api/trips/4/invitations",
                json={"username": "\n"},
            )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(query.call_count, 1)
        insert.assert_not_called()

    def test_owner_and_existing_members_cannot_be_invited(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 7},
                {"id": 7, "username": "Owner"},
            ],
        ), patch("splittrip.app.execute") as insert:
            owner_response = self.client.post(
                "/api/trips/4/invitations",
                json={"username": "Owner"},
            )
        self.assertEqual(owner_response.status_code, 409)
        insert.assert_not_called()

        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 7},
                {"id": 12, "username": "Member"},
                {"is_member": 1},
            ],
        ), patch("splittrip.app.execute") as insert:
            member_response = self.client.post(
                "/api/trips/4/invitations",
                json={"username": "Member"},
            )
        self.assertEqual(member_response.status_code, 409)
        insert.assert_not_called()

    def test_duplicate_pending_invitation_is_rejected(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 7},
                {"id": 12, "username": "Traveler"},
                None,
                {"is_pending": 1},
            ],
        ), patch("splittrip.app.execute") as insert:
            response = self.client.post(
                "/api/trips/4/invitations",
                json={"username": "Traveler"},
            )
        self.assertEqual(response.status_code, 409)
        insert.assert_not_called()

    def test_concurrent_duplicate_insert_is_rejected_by_unique_constraint(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 7},
                {"id": 12, "username": "Traveler"},
                None,
                None,
            ],
        ), patch(
            "splittrip.app.get_connection",
            return_value=CreateInvitationConnection(fail_insert=True),
        ):
            response = self.client.post(
                "/api/trips/4/invitations",
                json={"username": "Traveler"},
            )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["error"], "Invitation could not be created")

    def test_non_owner_cannot_invite_or_remove_members(self):
        self.sign_in_as(12)
        with patch(
            "splittrip.app.query_one",
            side_effect=[
                {"id": 4, "created_by": 7},
                {"id": 4, "created_by": 7},
                {"id": 4, "created_by": 7},
                {"id": 4, "created_by": 7},
            ],
        ), patch("splittrip.app.execute") as execute:
            invite_response = self.client.post(
                "/api/trips/4/invitations",
                json={"username": "Someone"},
            )
            remove_response = self.client.delete("/api/trips/4/members/13")
            list_response = self.client.get("/api/trips/4/invitations")
            cancel_response = self.client.delete("/api/trips/4/invitations/31")
        self.assertEqual(invite_response.status_code, 403)
        self.assertEqual(remove_response.status_code, 403)
        self.assertEqual(list_response.status_code, 403)
        self.assertEqual(cancel_response.status_code, 403)
        execute.assert_not_called()

    def test_owner_cannot_remove_themselves(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            return_value={"id": 4, "created_by": 7},
        ), patch("splittrip.app.execute") as execute:
            response = self.client.delete("/api/trips/4/members/7")
        self.assertEqual(response.status_code, 400)
        execute.assert_not_called()

    def test_owner_can_cancel_pending_invitation_without_creating_membership(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            return_value={"id": 4, "created_by": 7},
        ), patch("splittrip.app.execute", return_value=(None, 1)) as execute:
            response = self.client.delete("/api/trips/4/invitations/31")
        self.assertEqual(response.status_code, 200)
        self.assertIn("DELETE FROM trip_invitations", execute.call_args.args[0])
        self.assertEqual(execute.call_args.args[1], (31, 4))
        self.assertNotIn("trip_members", execute.call_args.args[0])

    def test_sent_invitation_list_does_not_select_or_return_emails(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            return_value={"id": 4, "created_by": 7},
        ), patch(
            "splittrip.app.query_all",
            return_value=[{"id": 31, "invited_username": "Traveler", "status": "pending"}],
        ) as query:
            response = self.client.get("/api/trips/4/invitations")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("email", query.call_args.args[0].lower())
        self.assertNotIn("email", response.get_json()[0])

    def test_received_invitations_are_scoped_to_the_session_user(self):
        self.sign_in_as(12)
        invitation = {
            "id": 31,
            "trip_id": 4,
            "trip_title": "Coastal weekend",
            "inviter_username": "Owner",
        }
        with patch("splittrip.app.query_all", return_value=[invitation]) as query:
            response = self.client.get("/api/invitations/received")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(query.call_args.args[1], (12,))
        self.assertIn("i.invited_user_id=%s", query.call_args.args[0])
        self.assertNotIn("email", response.get_json()[0])

    def test_only_intended_invitee_can_accept_or_reject(self):
        self.sign_in_as(13)
        invitation = {
            "id": 31,
            "trip_id": 4,
            "invited_user_id": 12,
            "status": "pending",
        }
        connection = InvitationConnection(invitation)
        with patch("splittrip.app.get_connection", return_value=connection):
            accept_response = self.client.post("/api/invitations/31/accept")
        self.assertEqual(accept_response.status_code, 404)
        self.assertEqual(connection.rollbacks, 1)
        self.assertEqual(len(connection.recording_cursor.calls), 1)

        connection = InvitationConnection(invitation)
        with patch("splittrip.app.get_connection", return_value=connection):
            reject_response = self.client.post("/api/invitations/31/reject")
        self.assertEqual(reject_response.status_code, 404)
        self.assertEqual(connection.rollbacks, 1)
        self.assertEqual(len(connection.recording_cursor.calls), 1)

    def test_acceptance_creates_exactly_one_membership_transactionally(self):
        self.sign_in_as(12)
        invitation = {
            "id": 31,
            "trip_id": 4,
            "invited_user_id": 12,
            "status": "pending",
        }
        connection = InvitationConnection(invitation)
        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.post("/api/invitations/31/accept")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "accepted")
        membership_inserts = [
            call for call in connection.recording_cursor.calls
            if call[0].startswith("INSERT INTO trip_members")
        ]
        self.assertEqual(len(membership_inserts), 1)
        self.assertEqual(membership_inserts[0][1], (4, 12))
        self.assertEqual(connection.commits, 1)
        self.assertTrue(connection.closed)

    def test_invitation_acceptance_rejects_a_trip_that_is_already_at_capacity(self):
        self.sign_in_as(12)
        invitation = {
            "id": 31,
            "trip_id": 4,
            "invited_user_id": 12,
            "status": "pending",
        }
        connection = InvitationConnection(
            invitation,
            traveller_count=1,
            member_count=1,
        )
        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.post("/api/invitations/31/accept")
        self.assertEqual(response.status_code, 409)
        self.assertIn("Trip is full", response.get_json()["error"])
        self.assertFalse(any(
            call[0].startswith("INSERT INTO trip_members")
            for call in connection.recording_cursor.calls
        ))
        self.assertEqual(connection.rollbacks, 1)

    def test_rejection_does_not_create_membership(self):
        self.sign_in_as(12)
        invitation = {
            "id": 31,
            "trip_id": 4,
            "invited_user_id": 12,
            "status": "pending",
        }
        connection = InvitationConnection(invitation)
        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.post("/api/invitations/31/reject")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "rejected")
        self.assertFalse(any(
            call[0].startswith("INSERT INTO trip_members")
            for call in connection.recording_cursor.calls
        ))
        self.assertEqual(connection.commits, 1)

    def test_pending_invitee_cannot_read_trip_resources(self):
        self.sign_in_as(12)
        with patch(
            "splittrip.app.query_one",
            side_effect=[{"id": 4, "created_by": 7}, None],
        ):
            response = self.client.get("/api/trips/4")
        self.assertEqual(response.status_code, 403)

    def test_removing_member_does_not_delete_financial_history(self):
        self.sign_in_as(7)
        with patch(
            "splittrip.app.query_one",
            return_value={"id": 4, "created_by": 7},
        ), patch("splittrip.app.execute", return_value=(None, 1)) as execute:
            response = self.client.delete("/api/trips/4/members/12")
        self.assertEqual(response.status_code, 200)
        statement = execute.call_args.args[0].lower()
        self.assertEqual(statement, "delete from trip_members where trip_id=%s and user_id=%s")
        self.assertNotIn("expense", statement)
        self.assertNotIn("settlement", statement)

        self.sign_in_as(12)
        with patch(
            "splittrip.app.query_one",
            side_effect=[{"id": 4, "created_by": 7}, None],
        ):
            access_response = self.client.get("/api/trips/4")
        self.assertEqual(access_response.status_code, 403)

    def test_invitation_endpoints_reject_unauthenticated_requests(self):
        requests = (
            ("get", "/api/invitations/received"),
            ("post", "/api/trips/4/invitations"),
            ("get", "/api/trips/4/invitations"),
            ("delete", "/api/trips/4/invitations/31"),
            ("post", "/api/invitations/31/accept"),
            ("post", "/api/invitations/31/reject"),
        )
        for method, path in requests:
            with self.subTest(method=method, path=path):
                response = getattr(self.client, method)(path, json={})
                self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
