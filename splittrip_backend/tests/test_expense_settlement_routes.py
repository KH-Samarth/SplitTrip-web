import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from splittrip.app import app


class FinanceCursor:
    def __init__(self, members=None, existing_participants=None, old_expense=None):
        self.members = members or [7, 12, 13]
        self.existing_participants = existing_participants or [7, 12, 13]
        self.old_expense = old_expense or (
            41, 3, 12, Decimal("10.00"), "Dinner", date(2026, 1, 2)
        )
        self.calls = []
        self.rows = []
        self.lastrowid = 41
        self.inserts = []
        self.split_rows = []

    def execute(self, statement, params=()):
        self.calls.append((statement, params))
        if statement.startswith("SELECT user_id FROM trip_members"):
            self.rows = [(user_id,) for user_id in self.members]
        elif statement.startswith("SELECT id,trip_id,paid_by,amount,description,expense_date"):
            self.rows = [self.old_expense]
        elif statement.startswith("SELECT user_id FROM expense_splits"):
            self.rows = [(user_id,) for user_id in self.existing_participants]
        elif statement.startswith("INSERT INTO expenses"):
            self.inserts.append((statement, params))
        elif statement.startswith("INSERT INTO settlements"):
            self.inserts.append((statement, params))

    def fetchall(self):
        rows, self.rows = self.rows, []
        return rows

    def fetchone(self):
        rows, self.rows = self.rows, []
        return rows[0] if rows else None

    def executemany(self, statement, rows):
        self.calls.append((statement, rows))
        self.split_rows = rows

    def close(self):
        pass


class FinanceConnection:
    def __init__(self, **cursor_options):
        self.recording_cursor = FinanceCursor(**cursor_options)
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


class ExpenseSettlementRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        with self.client.session_transaction() as browser_session:
            browser_session["user_id"] = 7
        self.trip_access_patcher = patch(
            "splittrip.app.trip_access_error", return_value=None
        )
        self.resource_access_patcher = patch(
            "splittrip.app.resource_access_error", return_value=None
        )
        self.trip_access_patcher.start()
        self.resource_access_patcher.start()

    def tearDown(self):
        self.trip_access_patcher.stop()
        self.resource_access_patcher.stop()

    def test_expense_payer_is_authenticated_user_and_selected_members_split_in_cents(self):
        connection = FinanceConnection()
        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.post(
                "/api/trips/3/expenses",
                json={
                    "description": "Dinner",
                    "amount": "10.01",
                    "participant_ids": [13, 7, 12],
                },
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["paid_by"], 7)
        self.assertEqual(response.get_json()["participant_ids"], [7, 12, 13])
        self.assertEqual(connection.recording_cursor.inserts[0][1][1], 7)
        self.assertEqual(
            [row[2] for row in connection.recording_cursor.split_rows],
            [Decimal("3.34"), Decimal("3.34"), Decimal("3.33")],
        )
        self.assertEqual(
            sum(row[2] for row in connection.recording_cursor.split_rows),
            Decimal("10.01"),
        )
        self.assertEqual(connection.commits, 1)

    def test_expense_defaults_to_all_members_and_rejects_nonmember_or_empty_selection(self):
        connection = FinanceConnection()
        with patch("splittrip.app.get_connection", return_value=connection):
            default_response = self.client.post(
                "/api/trips/3/expenses",
                json={"amount": "12.00", "description": "Taxi"},
            )
        self.assertEqual(default_response.status_code, 201)
        self.assertEqual(default_response.get_json()["participant_ids"], [7, 12, 13])

        for participant_ids in ([], [7, 99], [7, True], [7, 7]):
            with self.subTest(participant_ids=participant_ids), patch(
                "splittrip.app.get_connection"
            ) as get_connection:
                response = self.client.post(
                    "/api/trips/3/expenses",
                    json={
                        "amount": "12.00",
                        "description": "Taxi",
                        "participant_ids": participant_ids,
                    },
                )
            self.assertEqual(response.status_code, 400)
            insert_calls = [
                call for call in get_connection.return_value.cursor.return_value.execute.call_args_list
                if call.args[0].startswith("INSERT INTO expenses")
            ]
            self.assertFalse(insert_calls)

    def test_expense_request_cannot_choose_another_payer_or_invalid_amount(self):
        for body in (
            {"amount": "4.00", "paid_by": 12},
            {"amount": "0", "description": "No amount"},
            {"amount": "1.001", "description": "Too precise"},
        ):
            with self.subTest(body=body), patch("splittrip.app.get_connection") as get_connection:
                response = self.client.post("/api/trips/3/expenses", json=body)
            self.assertEqual(response.status_code, 400)
            get_connection.assert_not_called()

    def test_expense_update_keeps_historical_payer_and_updates_selected_shares(self):
        connection = FinanceConnection()
        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.patch(
                "/api/expenses/41",
                json={"amount": "10.01", "participant_ids": [7, 13]},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["paid_by"], 12)
        self.assertEqual(
            [row[1] for row in connection.recording_cursor.split_rows],
            [7, 13],
        )
        self.assertEqual(
            [row[2] for row in connection.recording_cursor.split_rows],
            [Decimal("5.01"), Decimal("5.00")],
        )
        update = next(
            call for call in connection.recording_cursor.calls
            if call[0].startswith("UPDATE expenses")
        )
        self.assertEqual(update[1][0], 12)

    def test_settlement_sender_is_authenticated_user_and_recipient_is_trip_member(self):
        connection = FinanceConnection()
        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.post(
                "/api/trips/3/settlements",
                json={"paid_to": 12, "amount": "5.25", "note": "Dinner"},
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["paid_by"], 7)
        self.assertEqual(connection.recording_cursor.inserts[0][1][:4], (3, 7, 12, Decimal("5.25")))

    def test_settlement_cannot_choose_another_sender_or_nonmember_recipient(self):
        with patch("splittrip.app.get_connection") as get_connection:
            response = self.client.post(
                "/api/trips/3/settlements",
                json={"paid_by": 12, "paid_to": 7, "amount": "5.00"},
            )
        self.assertEqual(response.status_code, 400)
        get_connection.assert_not_called()

        connection = FinanceConnection(members=[7, 12])
        with patch("splittrip.app.get_connection", return_value=connection):
            response = self.client.post(
                "/api/trips/3/settlements",
                json={"paid_to": 99, "amount": "5.00"},
            )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(connection.recording_cursor.inserts)

    def test_balances_use_persisted_custom_split_amounts(self):
        members = [
            {"user_id": 7, "username": "Owner"},
            {"user_id": 12, "username": "Member"},
        ]
        expenses = [{"id": 41, "paid_by": 7, "amount": Decimal("10.00")}]
        splits = [
            {"user_id": 7, "owed_amount": Decimal("2.50")},
            {"user_id": 12, "owed_amount": Decimal("7.50")},
        ]
        with patch(
            "splittrip.app.query_one", return_value={"id": 3}
        ), patch(
            "splittrip.app.query_all",
            side_effect=[members, expenses, splits, []],
        ):
            response = self.client.get("/api/trips/3/balances")

        self.assertEqual(response.status_code, 200)
        balances = {item["user_id"]: item for item in response.get_json()["balances"]}
        self.assertEqual(balances[7]["total_owed"], "2.50")
        self.assertEqual(balances[12]["total_owed"], "7.50")
        self.assertEqual(balances[7]["net_balance"], "7.50")
        self.assertEqual(balances[12]["net_balance"], "-7.50")


if __name__ == "__main__":
    unittest.main()
