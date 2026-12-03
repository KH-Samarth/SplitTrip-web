# SplitTrip merged backend

This is one Flask application using **MySQL**. It combines the user/trip/member/itinerary API with expense recording, custom equal splits, balances, and settlement tracking. The teammate's SQLite database (`trip_v2.db`) is not used by this merged version.

## Project structure

```text
splittrip_backend/
├── splittrip/
│   ├── __init__.py
│   ├── app.py
│   └── db.py
├── schema.sql
├── migration_add_expense_splits.sql
├── migration_add_profile_v2.sql
├── migration_user_identity_uniqueness.sql
├── migration_add_trip_invitations.sql
├── requirements.txt
└── README.md
```

## Setup

1. Start your local MySQL server.
2. Inspect your existing database before changing it:

   ```sql
   USE trip_planner;
   DESCRIBE users;
   DESCRIBE trips;
   DESCRIBE trip_members;
   DESCRIBE itinerary;
   DESCRIBE expenses;
   ```

   The current app expects `users.username`, `users.email`, `users.password_hash`; `trips.title`, `trips.description`, `trips.created_by`; and `itinerary.activity_time`, `itinerary.notes`, `itinerary.duration_minutes`, and `itinerary.sort_order`. Do not blindly rerun schema creation to change existing tables.

3. If the existing `expenses` table does not have `expense_date`, run `migration_add_expense_date.sql` in MySQL Workbench. It backfills existing rows from `created_at`. If `expense_splits` is also missing, run `migration_add_expense_splits.sql`. For a brand-new database, run `schema.sql` instead.
   For an existing `itinerary` table, also run `migration_add_itinerary_customization.sql`; it adds nullable duration and ordering fields without rewriting existing itinerary rows.
   For an existing `users` table, run `migration_add_profile_v2.sql` first if it has not already been applied. It adds nullable full names and an INR-default currency preference without rewriting account or trip data.
   Then run `migration_user_identity_uniqueness.sql` to add case-insensitive unique username and email indexes. It lists existing normalized collisions and aborts before changing columns or indexes if any are found. Resolve any collisions explicitly; the migration never renames or deletes accounts.
   To enable trip invitations on an existing database, manually review and run `migration_add_trip_invitations.sql`. It adds the invitation table and pending-invitation uniqueness constraint; it does not modify existing memberships or trip data. The application does not apply migrations automatically.
4. In this folder, activate your virtual environment and install dependencies:

   ```bash
   source ../.venv/bin/activate   # if your .venv is in the project root
   pip install -r requirements.txt
   ```

5. Set your MySQL connection variables in the terminal (use your own password; do not commit it):

   ```bash
   export SECRET_KEY='A_LONG_RANDOM_SECRET_VALUE'
   export DB_HOST=localhost
   export DB_PORT=3306
   export DB_USER=root
   export DB_PASSWORD='YOUR_MYSQL_PASSWORD'
   export DB_NAME=trip_planner
   ```

6. Start from the `splittrip_backend` directory:

   ```bash
   python -m splittrip.app
   ```

Health check: `GET http://127.0.0.1:5000/health`

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Check Flask and MySQL |
| POST | `/api/users` | Register a user and start a session |
| POST | `/api/users/login` | Verify login and start a session |
| GET | `/api/users/username-availability?username=<name>` | Return only whether a username is available |
| GET | `/api/users/me` | Get the current signed-in user's profile |
| PATCH | `/api/users/me` | Update the current signed-in user's username, optional full name, and default currency (`INR`, `USD`, `EUR`, or `GBP`) |
| POST | `/api/users/me/password` | Change the current signed-in user's password after verifying the current password |
| POST | `/api/users/logout` | End the current session |
| GET | `/api/users/<id>` | Get the signed-in user's own profile |
| POST | `/api/trips` | Create trip; creator is added as member |
| GET | `/api/trips` | List trips for the signed-in user |
| GET/PATCH/DELETE | `/api/trips/<id>` | Read, update, delete trip |
| GET | `/api/trips/<id>/members` | List current members without email addresses |
| POST | `/api/trips/<id>/invitations` | Owner invites an existing user by username |
| GET | `/api/trips/<id>/invitations` | Owner lists pending invitations sent |
| DELETE | `/api/trips/<trip_id>/invitations/<invitation_id>` | Owner cancels a pending invitation |
| DELETE | `/api/trips/<trip_id>/members/<user_id>` | Remove member |
| GET | `/api/invitations/received` | List pending invitations for the signed-in user |
| POST | `/api/invitations/<invitation_id>/accept` | Accept an invitation and join its trip |
| POST | `/api/invitations/<invitation_id>/reject` | Reject an invitation |
| GET/POST | `/api/trips/<id>/itinerary` | List/add itinerary item |
| PATCH/DELETE | `/api/itinerary/<item_id>` | Update/delete itinerary item |
| PATCH | `/api/trips/<id>/itinerary/schedule` | Atomically reorder activities and recalculate the day's times; accepts `day_number`, all non-meal `activity_ids` in desired order, and optional `duration_updates` |
| POST/GET | `/api/trips/<id>/expenses` | Add/list expenses |
| PATCH/DELETE | `/api/expenses/<expense_id>` | Update/delete an expense |
| GET | `/api/expenses/<expense_id>/splits` | List the calculated shares for an expense |
| GET | `/api/trips/<id>/balances` | Calculate member balances from expense splits and settlements |
| GET/POST | `/api/trips/<id>/settlements` | List/record settlements |
| DELETE | `/api/settlements/<settlement_id>` | Delete a settlement |

## Expense request example

`POST http://127.0.0.1:5000/api/trips/1/expenses`

Body → raw → JSON:

```json
{
  "amount": 100.00,
  "description": "Dinner",
  "expense_date": "2026-12-01",
  "participant_ids": [1, 3]
}
```

`expense_date` and `participant_ids` are optional; when participants are omitted, all current trip members share the expense. Dates must use `YYYY-MM-DD`. The authenticated user is always the payer; a request cannot select another payer. Shares are split equally among the selected trip members in cents, with any remainder distributed one paise at a time so the shares add up exactly to the expense total.

Then inspect the shares with:

`GET http://127.0.0.1:5000/api/expenses/1/splits`

For invitations, `trips.traveller_count` is the trip's existing member capacity. Active members and pending invitations both reserve capacity; an invitation or acceptance that would exceed it is rejected.

## Important integration notes

- Both modules now use the same MySQL database and the same `users`, `trips`, and `trip_members` records.
- The teammate's SQLite `trip_v2.db` is deliberately not connected. Its data is not automatically copied into MySQL.
- Expense shares are persisted in `expense_splits`; balances use those stored shares. Settlement senders are always the authenticated user, while recipients must be trip members.
- Authenticated API requests use Flask's signed, HttpOnly, SameSite=Lax session cookie. The cookie is Secure in production by default; local HTTP development keeps it non-Secure. Set a unique, unpredictable `SECRET_KEY` before starting the backend; production startup fails if it is missing.
- The default currency is an account preference only; changing it does not rewrite existing trip or expense amounts. Password changes retain the current session.
- Trip, itinerary, expense, balance, and settlement data is available only to the trip owner or a trip member. Only the trip owner can edit trip details or manage membership. Browser requests include credentials, and credentialed CORS is limited to the configured frontend origins.
- Active membership is created only when the intended invitee accepts an invitation. The legacy `POST /api/trips/<id>/members` endpoint no longer adds users and returns `410 Gone`; apply the invitation migration manually before using invitation endpoints.
- Never commit database passwords or real user credentials.
