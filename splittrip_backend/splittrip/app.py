import os
import secrets
import unicodedata
from datetime import date, datetime, timedelta
from functools import wraps
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation
from flask import Flask, g, jsonify, request, session
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from mysql.connector import IntegrityError, Error
from .db import get_connection
from .ai_service import generate_place_candidates, AIConfigurationError, AIProviderError
from .planner import optimize_itinerary
from .itinerary_schedule import is_meal_break, schedule_itinerary_day
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
production = (os.getenv("APP_ENV") or os.getenv("FLASK_ENV", "")).lower() == "production"
secret_key = os.getenv("SECRET_KEY")
if not secret_key:
    if production:
        raise RuntimeError("SECRET_KEY must be configured in production")
    secret_key = secrets.token_urlsafe(32)
app.config.update(
    SECRET_KEY=secret_key,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=(
        production or os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
    ),
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=7),
)
SUPPORTED_CURRENCIES = {"INR", "USD", "EUR", "GBP"}

CORS(
    app,
    resources={
        r"/api/*": {
            "origins": [
                origin.strip()
                for origin in os.getenv(
                    "CORS_ORIGINS",
                    "http://localhost:5173,http://127.0.0.1:5173",
                ).split(",")
            ],
            "supports_credentials": True,
        }
    },
)

def data():
    return request.get_json(silent=True) or {}

def valid_itinerary_duration(value):
    return value is None or (
        isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 1440
    )

def valid_itinerary_sort_order(value):
    return value is None or (
        isinstance(value, int) and not isinstance(value, bool) and value >= 0
    )

def fail(message, status=400):
    return jsonify({"error": message}), status

def query_one(sql, params=()):
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        return cur.fetchone()
    finally:
        cur.close()
        conn.close()

def query_all(sql, params=()):
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute(sql, params)
        return cur.fetchall()
    finally:
        cur.close()
        conn.close()

def execute(sql, params=()):
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        conn.commit()
        return cur.lastrowid, cur.rowcount
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()
        conn.close()


def require_auth(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user_id = session.get("user_id")
        if not isinstance(user_id, int) or isinstance(user_id, bool) or user_id < 1:
            return fail("Authentication required", 401)
        g.user_id = user_id
        return view(*args, **kwargs)

    return wrapped


def trip_access_error(trip_id, owner_only=False):
    trip = query_one("SELECT id,created_by FROM trips WHERE id=%s", (trip_id,))
    if not trip:
        return fail("Trip not found", 404)
    if owner_only:
        if trip["created_by"] != g.user_id:
            return fail("Trip owner access required", 403)
        return None
    if (
        trip["created_by"] != g.user_id
        and not query_one(
            "SELECT 1 AS is_member FROM trip_members WHERE trip_id=%s AND user_id=%s",
            (trip_id, g.user_id),
        )
    ):
        return fail("Trip membership required", 403)
    return None


def require_trip_access(owner_only=False):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            error = trip_access_error(kwargs["trip_id"], owner_only=owner_only)
            if error:
                return error
            return view(*args, **kwargs)

        return wrapped

    return decorate


def resource_access_error(table, resource_id):
    resource = query_one(
        f"SELECT trip_id FROM {table} WHERE id=%s", (resource_id,)
    )
    if not resource:
        return fail("Resource not found", 404)
    return trip_access_error(resource["trip_id"])


def require_resource_access(table, resource_arg):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            error = resource_access_error(table, kwargs[resource_arg])
            if error:
                return error
            return view(*args, **kwargs)

        return wrapped

    return decorate


@app.get("/health")
def health():
    try:
        return jsonify({"status": "ok", **query_one("SELECT 1 AS database_connected")})
    except Error as exc:
        return fail(f"Database connection failed: {exc}", 503)


def ensure_trip_planning_columns():
    """Add planner metadata columns to existing databases without deleting data."""
    columns = {
        "start_date": "DATE NULL",
        "duration_days": "INT NULL",
        "traveller_count": "INT NOT NULL DEFAULT 1",
        "budget_per_person": "DECIMAL(10,2) NULL",
        "accommodation_type": "VARCHAR(40) NULL",
        "schedule_type": "VARCHAR(30) NOT NULL DEFAULT 'balanced'",
        "grouping_preference": "VARCHAR(30) NOT NULL DEFAULT 'proximity'",
        "transport_preference": "VARCHAR(40) NULL",
        "dietary_preferences": "VARCHAR(255) NULL",
    }
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='trips'")
        existing = {row[0] for row in cur.fetchall()}
        for name, definition in columns.items():
            if name not in existing:
                cur.execute(f"ALTER TABLE trips ADD COLUMN {name} {definition}")
    finally:
        cur.close()
        conn.close()


def trip_status(start_date_value, duration_days):
    """Derive a trip's display status from its start date (no stale stored status)."""
    if not start_date_value:
        return "Planned"
    if isinstance(start_date_value, str):
        start_date_value = date.fromisoformat(start_date_value[:10])
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    duration = max(1, int(duration_days or 1))
    end_date = start_date_value + timedelta(days=duration - 1)
    if end_date < today:
        return "Completed"
    if start_date_value <= today <= end_date:
        return "In progress"
    if 0 <= (start_date_value - today).days <= 7:
        return "Upcoming"
    return "Planned"


def serialize_trip(row):
    item = dict(row)
    start = item.get("start_date")
    if isinstance(start, date):
        item["start_date"] = start.isoformat()
    item["status"] = trip_status(item.get("start_date"), item.get("duration_days"))
    return item


def parse_expense_date(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def serialize_expense_date(expense_date):
    if isinstance(expense_date, datetime):
        expense_date = expense_date.date()
    if isinstance(expense_date, date):
        return expense_date.isoformat()
    return expense_date


def serialize_expense(row):
    item = dict(row)
    item["expense_date"] = serialize_expense_date(item.get("expense_date"))
    return item


def normalize_username(value):
    return unicodedata.normalize("NFC", value.strip())


def valid_username(value):
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 100
        and any(character.isalnum() for character in value)
        and not any(unicodedata.category(character).startswith("C") for character in value)
    )


def valid_email(value):
    if not isinstance(value, str) or len(value) > 255 or any(character.isspace() for character in value):
        return False
    local, separator, domain = value.partition("@")
    if not separator or "@" in domain or not local or len(local) > 64:
        return False
    if local.startswith(".") or local.endswith(".") or ".." in local:
        return False
    if not all(
        character.isalnum() or character in "!#$%&'*+-/=?^_`{|}~."
        for character in local
    ):
        return False
    labels = domain.split(".")
    return (
        len(domain) <= 253
        and len(labels) >= 2
        and all(
            label
            and len(label) <= 63
            and label[0].isalnum()
            and label[-1].isalnum()
            and all(character.isalnum() or character == "-" for character in label)
            for label in labels
        )
    )


# HYBRID AI + ALGORITHM TRIP GENERATION
@app.post("/api/ai/generate")
@require_auth
def generate_ai_trip():
    d = data()
    destination = str(d.get("destination", "")).strip()
    days = d.get("days")
    created_by = g.user_id
    budget = d.get("budget")
    preferences = str(d.get("preferences", "")).strip()
    start_date_text = str(d.get("start_date", "")).strip()
    traveller_count = d.get("traveller_count", 1)
    accommodation_type = str(d.get("accommodation_type", "undecided")).strip().lower()
    schedule_type = str(d.get("schedule_type", "balanced")).strip().lower()
    grouping_preference = str(d.get("grouping_preference", "proximity")).strip().lower()
    transport_preference = str(d.get("transport_preference", "flexible")).strip().lower()
    dietary_preferences = str(d.get("dietary_preferences", "")).strip()[:255]

    if not destination or len(destination) > 120:
        return fail("destination is required and must be 120 characters or fewer")
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 14:
        return fail("days must be an integer between 1 and 14")
    if not isinstance(traveller_count, int) or isinstance(traveller_count, bool) or not 1 <= traveller_count <= 30:
        return fail("traveller_count must be between 1 and 30")
    try:
        start_date_value = date.fromisoformat(start_date_text)
    except ValueError:
        return fail("Please provide a valid start date in YYYY-MM-DD format")
    if start_date_value < datetime.now(ZoneInfo("Asia/Kolkata")).date():
        return fail("Start date cannot be in the past")
    if accommodation_type not in {"hotel", "hostel", "resort", "homestay", "vacation_rental", "friends_family", "undecided"}:
        return fail("Please choose a valid accommodation type")
    if transport_preference not in {"flexible", "walking_public", "rental_two_wheeler", "rental_car", "taxi", "private_vehicle"}:
        return fail("Please choose a valid transport preference")
    if schedule_type not in {"relaxed", "balanced", "packed"}:
        return fail("schedule_type must be relaxed, balanced or packed")
    if grouping_preference not in {"proximity", "interests", "balanced"}:
        return fail("grouping_preference must be proximity, interests or balanced")
    if budget not in (None, ""):
        try:
            budget_value = Decimal(str(budget))
            if not budget_value.is_finite() or budget_value <= 0:
                return fail("budget must be a positive number")
            budget = int(budget_value)
        except (InvalidOperation, ValueError):
            return fail("budget must be a valid number")

    stay_text = f"Accommodation preference: {accommodation_type}."
    pace_text = f"Schedule pace: {schedule_type}."
    grouping_text = f"Group attractions by: {grouping_preference}."
    transport_text = f"Transport preference: {transport_preference}."
    dietary_text = f"Dietary preferences: {dietary_preferences}." if dietary_preferences else ""
    enriched_preferences = " ".join(x for x in [preferences, stay_text, pace_text, grouping_text, transport_text, dietary_text] if x)

    try:
        ensure_trip_planning_columns()
        user = query_one("SELECT id FROM users WHERE id=%s", (created_by,))
        if not user:
            return fail("User account not found. Please sign in again.", 404)

        discovery = generate_place_candidates(destination, days, budget, enriched_preferences)
        plan = optimize_itinerary(destination, days, discovery["places"], budget,
                                  schedule_type=schedule_type,
                                  grouping_preference=grouping_preference)
        plan["title"] = discovery["title"]
        # Keep the customer-facing trip description concise; technical metrics stay in planner_stats.
        plan["summary"] = str(discovery.get("summary") or "Your itinerary is ready.")[:1600]
        end_date_value = start_date_value + timedelta(days=days - 1)

        conn = get_connection()
        cur = conn.cursor()
        try:
            cur.execute(
                """INSERT INTO trips
                   (title,description,created_by,start_date,duration_days,traveller_count,
                    budget_per_person,accommodation_type,schedule_type,grouping_preference,
                    transport_preference,dietary_preferences)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (plan["title"], plan["summary"], created_by, start_date_value, days,
                 traveller_count, budget, accommodation_type, schedule_type,
                 grouping_preference, transport_preference, dietary_preferences or None))
            trip_id = cur.lastrowid
            cur.execute("INSERT INTO trip_members (trip_id,user_id) VALUES (%s,%s)", (trip_id, created_by))
            for day in plan["days"]:
                for activity_index, activity in enumerate(day["activities"]):
                    notes = activity["notes"]
                    if day["theme"]:
                        notes = f"{day['theme']}\n{notes}".strip()
                    cur.execute(
                        """INSERT INTO itinerary
                           (trip_id,day_number,activity,activity_time,duration_minutes,sort_order,notes)
                           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                        (trip_id, day["day_number"], activity["activity"], activity["time"],
                         activity.get("duration_minutes"),
                         activity.get("sort_order", activity_index),
                         notes))
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
            conn.close()

        return jsonify({
            "trip_id": trip_id, "destination": destination, **plan,
            "start_date": start_date_value.isoformat(), "end_date": end_date_value.isoformat(),
            "duration_days": days, "traveller_count": traveller_count,
            "budget_per_person": budget, "estimated_group_attraction_cost_inr":
                plan["planner_stats"]["estimated_attraction_cost_inr"] * traveller_count,
            "accommodation_type": accommodation_type, "schedule_type": schedule_type,
            "grouping_preference": grouping_preference, "transport_preference": transport_preference,
            "status": trip_status(start_date_value, days),
        }), 201
    except AIConfigurationError as exc:
        return fail(str(exc), 503)
    except AIProviderError as exc:
        return fail(str(exc), 502)
    except ValueError as exc:
        return fail(str(exc), 422)
    except Error as exc:
        return fail(f"Database error while saving the generated trip: {exc}", 500)


# USER MANAGEMENT
@app.get("/api/users/username-availability")
def username_availability():
    username = request.args.get("username")
    if username is None:
        return fail("username is required")
    username = normalize_username(username)
    if not valid_username(username):
        return fail("username must be 1 to 100 characters and include a letter or number")

    user_id = session.get("user_id")
    has_authenticated_user = (
        isinstance(user_id, int) and not isinstance(user_id, bool) and user_id > 0
    )
    try:
        if has_authenticated_user:
            existing = query_one(
                "SELECT id FROM users WHERE username=%s AND id<>%s LIMIT 1",
                (username, user_id),
            )
        else:
            existing = query_one(
                "SELECT id FROM users WHERE username=%s LIMIT 1",
                (username,),
            )
        return jsonify({"available": existing is None})
    except Error as exc:
        return fail(str(exc), 500)


@app.post("/api/users")
def register_user():
    d = data()
    if not isinstance(d, dict):
        return fail("Request body must be a JSON object")
    username = d.get("username")
    full_name = d.get("full_name")
    email = d.get("email")
    password = d.get("password")
    confirm_password = d.get("confirm_password")
    if not all(isinstance(value, str) for value in (username, full_name, email, password, confirm_password)):
        return fail("full_name, username, email, password and confirmation are required")
    username = normalize_username(username)
    full_name = full_name.strip()
    email = email.strip().lower()
    if (
        not full_name
        or len(full_name) > 150
        or any(unicodedata.category(character).startswith("C") for character in full_name)
    ):
        return fail("full_name must contain between 1 and 150 characters")
    if not valid_username(username):
        return fail("username must be 1 to 100 characters and include a letter or number")
    if not valid_email(email):
        return fail("email must be a valid email address")
    if not password or not confirm_password:
        return fail("password and confirmation are required")
    if len(password) < 8:
        return fail("password must be at least 8 characters")
    if password != confirm_password:
        return fail("Password confirmation does not match")
    try:
        if query_one(
            "SELECT id FROM users WHERE username=%s LIMIT 1",
            (username,),
        ):
            return fail("That username is already in use", 409)
        if query_one(
            "SELECT id FROM users WHERE email=%s LIMIT 1",
            (email,),
        ):
            return fail("That email is already registered", 409)
        user_id, _ = execute(
            """INSERT INTO users (username,full_name,email,password_hash)
               VALUES (%s,%s,%s,%s)""",
            (username, full_name, email, generate_password_hash(password)),
        )
        session.clear()
        session["user_id"] = user_id
        session.permanent = True
        return jsonify(
            {"id": user_id, "username": username, "full_name": full_name, "email": email}
        ), 201
    except IntegrityError:
        return fail("That username or email is already in use", 409)
    except Error as exc:
        return fail(str(exc), 500)

@app.post("/api/users/login")
def login():
    d = data()
    email, password = str(d.get("email", "")).strip().lower(), str(d.get("password", ""))
    if not email or not password:
        return fail("email and password are required")
    try:
        user = query_one(
            "SELECT id,username,email,password_hash FROM users WHERE LOWER(email)=%s",
            (email,),
        )
        if not user or not check_password_hash(user["password_hash"], password):
            return fail("Invalid email or password", 401)
        session.clear()
        session["user_id"] = user["id"]
        session.permanent = True
        return jsonify({"id": user["id"], "username": user["username"], "email": user["email"]})
    except Error as exc:
        return fail(str(exc), 500)

@app.get("/api/users/me")
@require_auth
def current_user():
    try:
        user = query_one(
            """SELECT id,username,email,full_name,preferred_currency
               FROM users WHERE id=%s""",
            (g.user_id,),
        )
        if not user:
            session.clear()
            return fail("Authentication required", 401)
        return jsonify(user)
    except Error as exc:
        return fail(str(exc), 500)

@app.patch("/api/users/me")
@require_auth
def update_current_user():
    profile_data = data()
    if not isinstance(profile_data, dict):
        return fail("Request body must be a JSON object")
    username = profile_data.get("username")
    if "username" in profile_data:
        if not isinstance(username, str):
            return fail("username must be text")
        username = normalize_username(username)

    full_name = profile_data.get("full_name")
    if "full_name" in profile_data:
        if full_name is not None and not isinstance(full_name, str):
            return fail("full_name must be text or null")
        full_name = (full_name.strip() or None) if full_name is not None else None
        if full_name is not None and len(full_name) > 150:
            return fail("full_name must be 150 characters or fewer")

    preferred_currency = profile_data.get("preferred_currency")
    if "preferred_currency" in profile_data:
        if not isinstance(preferred_currency, str):
            return fail("preferred_currency must be a supported currency code")
        preferred_currency = preferred_currency.strip().upper()
        if preferred_currency not in SUPPORTED_CURRENCIES:
            return fail("preferred_currency must be INR, USD, EUR or GBP")

    try:
        current = query_one(
            """SELECT id,username,email,full_name,preferred_currency
               FROM users WHERE id=%s""",
            (g.user_id,),
        )
        if not current:
            session.clear()
            return fail("Authentication required", 401)

        username = username if "username" in profile_data else current["username"]
        username_changed = username != current["username"]
        if username_changed and not valid_username(username):
            return fail("username must be 1 to 100 characters and include a letter or number")
        full_name = full_name if "full_name" in profile_data else current.get("full_name")
        preferred_currency = (
            preferred_currency
            if "preferred_currency" in profile_data
            else current.get("preferred_currency") or "INR"
        )
        if username_changed:
            duplicate = query_one(
                "SELECT id FROM users WHERE username=%s AND id<>%s LIMIT 1",
                (username, g.user_id),
            )
            if duplicate:
                return fail("That username is already in use", 409)
        execute(
            """UPDATE users
               SET username=%s,full_name=%s,preferred_currency=%s
               WHERE id=%s""",
            (username, full_name, preferred_currency, g.user_id),
        )
        user = query_one(
            """SELECT id,username,email,full_name,preferred_currency
               FROM users WHERE id=%s""",
            (g.user_id,),
        )
        if not user:
            session.clear()
            return fail("Authentication required", 401)
        return jsonify(user)
    except IntegrityError:
        return fail("That username is already in use", 409)
    except Error as exc:
        return fail(str(exc), 500)

@app.post("/api/users/me/password")
@require_auth
def change_current_user_password():
    password_data = data()
    if not isinstance(password_data, dict):
        return fail("Request body must be a JSON object")
    current_password = password_data.get("current_password")
    new_password = password_data.get("new_password")
    confirm_password = password_data.get("confirm_password")
    if not all(
        isinstance(value, str) and value
        for value in (current_password, new_password, confirm_password)
    ):
        return fail("Current password, new password and confirmation are required")
    if len(new_password) < 8:
        return fail("new_password must be at least 8 characters")
    if new_password != confirm_password:
        return fail("New password confirmation does not match")
    try:
        user = query_one(
            "SELECT password_hash FROM users WHERE id=%s", (g.user_id,)
        )
        if not user:
            session.clear()
            return fail("Authentication required", 401)
        if not check_password_hash(user["password_hash"], current_password):
            return fail("Current password is incorrect", 400)
        execute(
            "UPDATE users SET password_hash=%s WHERE id=%s",
            (generate_password_hash(new_password), g.user_id),
        )
        return jsonify({"message": "Password changed successfully"})
    except Error as exc:
        return fail(str(exc), 500)

@app.post("/api/users/logout")
def logout():
    session.clear()
    return jsonify({"message": "Signed out"})

@app.get("/api/users/<int:user_id>")
@require_auth
def get_user(user_id):
    if user_id != g.user_id:
        return fail("User not found", 404)
    try:
        user = query_one("SELECT id,username,email,created_at FROM users WHERE id=%s", (user_id,))
        return (jsonify(user), 200) if user else fail("User not found", 404)
    except Error as exc:
        return fail(str(exc), 500)

# TRIP MANAGEMENT
@app.post("/api/trips")
@require_auth
def create_trip():
    d = data()
    title, creator = str(d.get("title", "")).strip(), g.user_id
    description = d.get("description")
    if not title:
        return fail("title is required")
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("INSERT INTO trips (title,description,created_by) VALUES (%s,%s,%s)",
                    (title, description, creator))
        trip_id = cur.lastrowid
        cur.execute("INSERT INTO trip_members (trip_id,user_id) VALUES (%s,%s)", (trip_id, creator))
        conn.commit()
        return jsonify({"id": trip_id, "title": title, "description": description, "created_by": creator}), 201
    except IntegrityError as exc:
        conn.rollback()
        return fail(f"Invalid creator or relationship: {exc}", 400)
    except Error as exc:
        conn.rollback()
        return fail(str(exc), 500)
    finally:
        cur.close()
        conn.close()

@app.get("/api/trips")
@require_auth
def list_trips():
    try:
        ensure_trip_planning_columns()
        rows = query_all(
            """SELECT DISTINCT t.*,
                      (SELECT COUNT(*) FROM trip_members members
                       WHERE members.trip_id=t.id) AS member_count
               FROM trips t
               LEFT JOIN trip_members m ON m.trip_id=t.id
               WHERE t.created_by=%s OR m.user_id=%s
               ORDER BY t.created_at DESC""",
            (g.user_id, g.user_id),
        )
        return jsonify([serialize_trip(row) for row in rows])
    except Error as exc:
        return fail(str(exc), 500)

@app.get("/api/trips/<int:trip_id>")
@require_auth
@require_trip_access()
def get_trip(trip_id):
    try:
        ensure_trip_planning_columns()
        trip = query_one(
            """SELECT t.*,
                      (SELECT COUNT(*) FROM trip_members members
                       WHERE members.trip_id=t.id) AS member_count
               FROM trips t WHERE t.id=%s""",
            (trip_id,),
        )
        return (jsonify(serialize_trip(trip)), 200) if trip else fail("Trip not found", 404)
    except Error as exc:
        return fail(str(exc), 500)

@app.patch("/api/trips/<int:trip_id>")
@require_auth
@require_trip_access(owner_only=True)
def update_trip(trip_id):
    d = data()
    try:
        old = query_one("SELECT * FROM trips WHERE id=%s", (trip_id,))
        if not old:
            return fail("Trip not found", 404)
        title = str(d.get("title", old["title"])).strip()
        description = d.get("description", old["description"])
        if not title:
            return fail("title cannot be empty")
        execute("UPDATE trips SET title=%s,description=%s WHERE id=%s", (title, description, trip_id))
        return jsonify(query_one("SELECT * FROM trips WHERE id=%s", (trip_id,)))
    except Error as exc:
        return fail(str(exc), 500)

@app.delete("/api/trips/<int:trip_id>")
@require_auth
@require_trip_access(owner_only=True)
def delete_trip(trip_id):
    try:
        _, count = execute("DELETE FROM trips WHERE id=%s", (trip_id,))
        return (jsonify({"message": "Trip deleted"}), 200) if count else fail("Trip not found", 404)
    except Error as exc:
        return fail(str(exc), 500)

# TRIP PARTICIPANTS
@app.get("/api/trips/<int:trip_id>/members")
@require_auth
@require_trip_access()
def list_members(trip_id):
    try:
        return jsonify(query_all(
            """SELECT u.id,u.username,m.joined_at
               FROM trip_members m JOIN users u ON u.id=m.user_id
               WHERE m.trip_id=%s ORDER BY m.joined_at""", (trip_id,)))
    except Error as exc:
        return fail(str(exc), 500)

@app.post("/api/trips/<int:trip_id>/members")
@require_auth
@require_trip_access(owner_only=True)
def add_member(trip_id):
    return fail("Invite the user and wait for them to accept", 410)

@app.post("/api/trips/<int:trip_id>/invitations")
@require_auth
@require_trip_access(owner_only=True)
def invite_trip_member(trip_id):
    invitation_data = data()
    if not isinstance(invitation_data, dict):
        return fail("Request body must be a JSON object")
    username = invitation_data.get("username")
    if not isinstance(username, str):
        return fail("username is required")
    username = normalize_username(username)
    if not valid_username(username):
        return fail("Enter a valid username")

    try:
        invitee = query_one(
            "SELECT id,username FROM users WHERE username=%s LIMIT 1",
            (username,),
        )
        if not invitee or invitee["id"] == g.user_id:
            return fail("Invitation could not be created", 409)
        if query_one(
            "SELECT 1 AS is_member FROM trip_members WHERE trip_id=%s AND user_id=%s",
            (trip_id, invitee["id"]),
        ):
            return fail("Invitation could not be created", 409)
        if query_one(
            """SELECT 1 AS is_pending FROM trip_invitations
               WHERE trip_id=%s AND invited_user_id=%s AND status='pending'""",
            (trip_id, invitee["id"]),
        ):
            return fail("Invitation could not be created", 409)
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        try:
            cursor.execute(
                "SELECT traveller_count FROM trips WHERE id=%s FOR UPDATE",
                (trip_id,),
            )
            trip = cursor.fetchone()
            if not trip:
                connection.rollback()
                return fail("Trip not found", 404)
            cursor.execute(
                "SELECT COUNT(*) AS member_count FROM trip_members WHERE trip_id=%s",
                (trip_id,),
            )
            member_count = cursor.fetchone()["member_count"]
            cursor.execute(
                """SELECT COUNT(*) AS pending_count FROM trip_invitations
                   WHERE trip_id=%s AND status='pending'""",
                (trip_id,),
            )
            pending_count = cursor.fetchone()["pending_count"]
            if member_count + pending_count >= trip["traveller_count"]:
                connection.rollback()
                return fail("Trip is full; its member capacity has been reached", 409)

            cursor.execute(
                """INSERT INTO trip_invitations
                   (trip_id,invited_user_id,invited_by,status)
                   VALUES (%s,%s,%s,'pending')""",
                (trip_id, invitee["id"], g.user_id),
            )
            invitation_id = cursor.lastrowid
            connection.commit()
        except Error:
            connection.rollback()
            raise
        finally:
            cursor.close()
            connection.close()
        return jsonify({
            "id": invitation_id,
            "invited_username": invitee["username"],
            "status": "pending",
        }), 201
    except IntegrityError:
        return fail("Invitation could not be created", 409)
    except Error as exc:
        return fail(str(exc), 500)

@app.get("/api/trips/<int:trip_id>/invitations")
@require_auth
@require_trip_access(owner_only=True)
def list_trip_invitations(trip_id):
    try:
        return jsonify(query_all(
            """SELECT i.id,u.username AS invited_username,i.status,
                      i.created_at,i.responded_at
               FROM trip_invitations i
               JOIN users u ON u.id=i.invited_user_id
               WHERE i.trip_id=%s AND i.status='pending'
               ORDER BY i.created_at DESC,i.id DESC""",
            (trip_id,),
        ))
    except Error as exc:
        return fail(str(exc), 500)

@app.delete("/api/trips/<int:trip_id>/invitations/<int:invitation_id>")
@require_auth
@require_trip_access(owner_only=True)
def cancel_trip_invitation(trip_id, invitation_id):
    try:
        _, count = execute(
            """DELETE FROM trip_invitations
               WHERE id=%s AND trip_id=%s AND status='pending'""",
            (invitation_id, trip_id),
        )
        if not count:
            return fail("Pending invitation not found", 404)
        return jsonify({"message": "Invitation cancelled"}), 200
    except Error as exc:
        return fail(str(exc), 500)

@app.delete("/api/trips/<int:trip_id>/members/<int:user_id>")
@require_auth
@require_trip_access(owner_only=True)
def remove_member(trip_id, user_id):
    if user_id == g.user_id:
        return fail("The trip owner cannot remove themselves", 400)
    try:
        _, count = execute("DELETE FROM trip_members WHERE trip_id=%s AND user_id=%s", (trip_id, user_id))
        return (jsonify({"message": "Member removed"}), 200) if count else fail("Membership not found", 404)
    except Error as exc:
        return fail(str(exc), 500)

@app.get("/api/invitations/received")
@require_auth
def list_received_invitations():
    try:
        return jsonify(query_all(
            """SELECT i.id,t.id AS trip_id,t.title AS trip_title,
                      u.username AS inviter_username,i.created_at
               FROM trip_invitations i
               JOIN trips t ON t.id=i.trip_id
               JOIN users u ON u.id=i.invited_by
               WHERE i.invited_user_id=%s AND i.status='pending'
               ORDER BY i.created_at DESC,i.id DESC""",
            (g.user_id,),
        ))
    except Error as exc:
        return fail(str(exc), 500)

def respond_to_trip_invitation(invitation_id, new_status):
    connection = None
    cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """SELECT id,trip_id,invited_user_id,status
               FROM trip_invitations WHERE id=%s FOR UPDATE""",
            (invitation_id,),
        )
        invitation = cursor.fetchone()
        if not invitation or invitation["invited_user_id"] != g.user_id:
            connection.rollback()
            return fail("Invitation not found", 404)
        if invitation["status"] != "pending":
            connection.rollback()
            return fail("Invitation is no longer pending", 409)

        if new_status == "accepted":
            cursor.execute(
                "SELECT traveller_count FROM trips WHERE id=%s FOR UPDATE",
                (invitation["trip_id"],),
            )
            trip = cursor.fetchone()
            if not trip:
                connection.rollback()
                return fail("Trip not found", 404)
            cursor.execute(
                "SELECT user_id FROM trip_members WHERE trip_id=%s AND user_id=%s FOR UPDATE",
                (invitation["trip_id"], g.user_id),
            )
            if not cursor.fetchone():
                cursor.execute(
                    "SELECT COUNT(*) AS member_count FROM trip_members WHERE trip_id=%s",
                    (invitation["trip_id"],),
                )
                member_count = cursor.fetchone()["member_count"]
                if member_count >= trip["traveller_count"]:
                    connection.rollback()
                    return fail("Trip is full; its member capacity has been reached", 409)
                cursor.execute(
                    "INSERT INTO trip_members (trip_id,user_id) VALUES (%s,%s)",
                    (invitation["trip_id"], g.user_id),
                )

        cursor.execute(
            """UPDATE trip_invitations
               SET status=%s,responded_at=CURRENT_TIMESTAMP
               WHERE id=%s AND invited_user_id=%s AND status='pending'""",
            (new_status, invitation_id, g.user_id),
        )
        if cursor.rowcount != 1:
            connection.rollback()
            return fail("Invitation is no longer pending", 409)
        connection.commit()
        return jsonify({
            "message": f"Invitation {new_status}",
            "trip_id": invitation["trip_id"],
            "status": new_status,
        }), 200
    except IntegrityError:
        if connection is not None:
            connection.rollback()
        return fail("Invitation response could not be saved", 409)
    except Error:
        if connection is not None:
            connection.rollback()
        return fail("Invitation response could not be saved", 500)
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()

@app.post("/api/invitations/<int:invitation_id>/accept")
@require_auth
def accept_trip_invitation(invitation_id):
    return respond_to_trip_invitation(invitation_id, "accepted")

@app.post("/api/invitations/<int:invitation_id>/reject")
@require_auth
def reject_trip_invitation(invitation_id):
    return respond_to_trip_invitation(invitation_id, "rejected")

# ITINERARY MANAGEMENT
@app.get("/api/trips/<int:trip_id>/itinerary")
@require_auth
@require_trip_access()
def list_itinerary(trip_id):
    try:
        items = query_all(
            """SELECT * FROM itinerary WHERE trip_id=%s
               ORDER BY day_number,
                        CASE WHEN sort_order IS NULL THEN 0 ELSE 1 END,
                        CASE WHEN sort_order IS NULL THEN activity_time END,
                        CASE WHEN sort_order IS NULL THEN id END,
                        sort_order,id""",
            (trip_id,))
        by_day = {}
        for item in items:
            by_day.setdefault(item["day_number"], []).append(item)
        for day_items in by_day.values():
            warnings = schedule_itinerary_day(day_items)["warnings"]
            for item in day_items:
                item["schedule_warnings"] = warnings
        return jsonify(items)
    except Error as exc:
        return fail(str(exc), 500)

@app.patch("/api/trips/<int:trip_id>/itinerary/schedule")
@require_auth
@require_trip_access()
def update_itinerary_schedule(trip_id):
    d = data()
    day = d.get("day_number")
    activity_ids = d.get("activity_ids")
    duration_updates = d.get("duration_updates", [])
    if not isinstance(day, int) or isinstance(day, bool) or day < 1:
        return fail("day_number must be a positive integer")
    if not isinstance(activity_ids, list) or any(
        not isinstance(item_id, int) or isinstance(item_id, bool) or item_id < 1
        for item_id in activity_ids
    ):
        return fail("activity_ids must be a list of positive integer IDs")
    if len(set(activity_ids)) != len(activity_ids):
        return fail("activity_ids cannot contain duplicates")
    if not isinstance(duration_updates, list):
        return fail("duration_updates must be a list")
    updates_by_id = {}
    for update in duration_updates:
        if not isinstance(update, dict):
            return fail("Each duration update must include an activity ID and duration")
        item_id = update.get("id")
        duration = update.get("duration_minutes")
        if (
            not isinstance(item_id, int)
            or isinstance(item_id, bool)
            or item_id < 1
            or not valid_itinerary_duration(duration)
            or duration is None
        ):
            return fail("Duration updates require an activity ID and duration from 1 to 1440")
        if item_id in updates_by_id:
            return fail("duration_updates cannot contain duplicate activity IDs")
        if "notes" in update and update["notes"] is not None and not isinstance(update["notes"], str):
            return fail("Duration update notes must be null or text")
        updates_by_id[item_id] = {"duration_minutes": duration}
        if "notes" in update:
            updates_by_id[item_id]["notes"] = update["notes"]

    connection = None
    cursor = None
    try:
        connection = get_connection()
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """SELECT * FROM itinerary
               WHERE trip_id=%s AND day_number=%s
               ORDER BY CASE WHEN sort_order IS NULL THEN 0 ELSE 1 END,
                        CASE WHEN sort_order IS NULL THEN activity_time END,
                        CASE WHEN sort_order IS NULL THEN id END,
                        sort_order,id
               FOR UPDATE""",
            (trip_id, day),
        )
        rows = cursor.fetchall()
        if not rows:
            connection.rollback()
            return fail("No itinerary entries exist for this day", 404)

        activities_by_id = {
            item["id"]: item for item in rows if not is_meal_break(item)
        }
        if set(activity_ids) != set(activities_by_id):
            connection.rollback()
            return fail("activity_ids must include every activity for this day exactly once")
        if not set(updates_by_id).issubset(activities_by_id):
            connection.rollback()
            return fail("Meal breaks cannot be edited as activities")

        scheduled_rows = [dict(item) for item in rows]
        for item in scheduled_rows:
            if item["id"] in updates_by_id:
                item.update(updates_by_id[item["id"]])
        result = schedule_itinerary_day(scheduled_rows, activity_ids)
        for item in result["items"]:
            cursor.execute(
                """UPDATE itinerary
                   SET activity_time=%s,sort_order=%s,duration_minutes=%s,notes=%s
                   WHERE id=%s AND trip_id=%s AND day_number=%s""",
                (
                    item["activity_time"],
                    item["sort_order"],
                    item.get("duration_minutes"),
                    item.get("notes"),
                    item["id"],
                    trip_id,
                    day,
                ),
            )
        connection.commit()
        return jsonify(result)
    except Error:
        if connection is not None:
            connection.rollback()
        return fail("Could not save the itinerary schedule", 500)
    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None:
            connection.close()

@app.post("/api/trips/<int:trip_id>/itinerary")
@require_auth
@require_trip_access()
def add_itinerary_item(trip_id):
    d = data()
    day, activity = d.get("day_number"), str(d.get("activity", "")).strip()
    duration = d.get("duration_minutes")
    sort_order = d.get("sort_order")
    activity_time = d.get("activity_time")
    notes = d.get("notes")
    if not isinstance(day, int) or isinstance(day, bool) or day < 1 or not activity:
        return fail("positive integer day_number and activity are required")
    if len(activity) > 255:
        return fail("activity must be 255 characters or fewer")
    if not valid_itinerary_duration(duration):
        return fail("duration_minutes must be null or an integer between 1 and 1440")
    if "sort_order" in d and not valid_itinerary_sort_order(sort_order):
        return fail("sort_order must be a non-negative integer or null")
    if activity_time is not None and (
        not isinstance(activity_time, str) or len(activity_time) > 50
    ):
        return fail("activity_time must be null or text of at most 50 characters")
    if notes is not None and not isinstance(notes, str):
        return fail("notes must be null or text")
    try:
        if sort_order is None:
            next_order = query_one(
                """SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order
                   FROM itinerary WHERE trip_id=%s AND day_number=%s""",
                (trip_id, day),
            )
            sort_order = next_order["next_order"] if next_order else 0
        item_id, _ = execute(
            """INSERT INTO itinerary
               (trip_id,day_number,activity,activity_time,duration_minutes,sort_order,notes)
               VALUES (%s,%s,%s,%s,%s,%s,%s)""",
            (trip_id, day, activity, activity_time, duration, sort_order, notes))
        return jsonify(query_one("SELECT * FROM itinerary WHERE id=%s", (item_id,))), 201
    except IntegrityError:
        return fail("Trip does not exist", 404)
    except Error as exc:
        return fail(str(exc), 500)

@app.patch("/api/itinerary/<int:item_id>")
@require_auth
@require_resource_access("itinerary", "item_id")
def update_itinerary_item(item_id):
    d = data()
    try:
        old = query_one("SELECT * FROM itinerary WHERE id=%s", (item_id,))
        if not old:
            return fail("Itinerary item not found", 404)
        day = d.get("day_number", old["day_number"])
        activity = str(d.get("activity", old["activity"])).strip()
        duration = d.get("duration_minutes", old.get("duration_minutes"))
        sort_order = d.get("sort_order", old.get("sort_order"))
        activity_time = d.get("activity_time", old["activity_time"])
        notes = d.get("notes", old["notes"])
        if not isinstance(day, int) or isinstance(day, bool) or day < 1 or not activity:
            return fail("day_number must be positive and activity cannot be empty")
        if len(activity) > 255:
            return fail("activity must be 255 characters or fewer")
        if "duration_minutes" in d and not valid_itinerary_duration(duration):
            return fail("duration_minutes must be null or an integer between 1 and 1440")
        if "sort_order" in d and not valid_itinerary_sort_order(sort_order):
            return fail("sort_order must be a non-negative integer or null")
        if "activity_time" in d and activity_time is not None and (
            not isinstance(activity_time, str) or len(activity_time) > 50
        ):
            return fail("activity_time must be null or text of at most 50 characters")
        if "notes" in d and notes is not None and not isinstance(notes, str):
            return fail("notes must be null or text")
        execute(
            """UPDATE itinerary
               SET day_number=%s,activity=%s,activity_time=%s,
                   duration_minutes=%s,sort_order=%s,notes=%s
               WHERE id=%s""",
            (day, activity, activity_time, duration, sort_order, notes, item_id))
        return jsonify(query_one("SELECT * FROM itinerary WHERE id=%s", (item_id,)))
    except Error as exc:
        return fail(str(exc), 500)

@app.delete("/api/itinerary/<int:item_id>")
@require_auth
@require_resource_access("itinerary", "item_id")
def delete_itinerary_item(item_id):
    try:
        _, count = execute("DELETE FROM itinerary WHERE id=%s", (item_id,))
        return (jsonify({"message": "Itinerary item deleted"}), 200) if count else fail("Item not found", 404)
    except Error as exc:
        return fail(str(exc), 500)


# EXPENSE MANAGEMENT + EQUAL SPLITTING


def expense_split_rows(expense_id, participant_ids, total_cents):
    base_share, remainder = divmod(total_cents, len(participant_ids))
    return [
        (
            expense_id,
            user_id,
            Decimal(base_share + (1 if index < remainder else 0)) / Decimal(100),
            0,
        )
        for index, user_id in enumerate(participant_ids)
    ]


def validated_expense_participants(value, member_ids):
    if not isinstance(value, list):
        return None
    if not value or any(
        not isinstance(user_id, int) or isinstance(user_id, bool)
        for user_id in value
    ) or len(set(value)) != len(value):
        return None
    participant_ids = sorted(value)

    if not participant_ids or any(user_id not in member_ids for user_id in participant_ids):
        return None
    return participant_ids

@app.post("/api/trips/<int:trip_id>/expenses")
@require_auth
@require_trip_access()
def add_expense(trip_id):
    d = data()
    if not isinstance(d, dict):
        return fail("Request body must be a JSON object")
    if "paid_by" in d and (
        not isinstance(d["paid_by"], int)
        or isinstance(d["paid_by"], bool)
        or d["paid_by"] != g.user_id
    ):
        return fail("The authenticated user must be the expense payer", 400)
    paid_by = g.user_id
    description = str(d.get("description", "Trip Expense")).strip()
    if "expense_date" in d:
        expense_date = parse_expense_date(d["expense_date"])
        if expense_date is None:
            return fail("expense_date must use YYYY-MM-DD format")
    else:
        expense_date = datetime.now(ZoneInfo("Asia/Kolkata")).date()

    if not description:
        return fail("description cannot be empty")
    if len(description) > 255:
        return fail("description must be 255 characters or fewer")

    try:
        amount = Decimal(str(d.get("amount", "")))
        if not amount.is_finite() or amount <= 0:
            return fail("amount must be a positive number")
        if amount.as_tuple().exponent < -2:
            return fail("amount can have at most 2 decimal places")
        total_cents = int(amount * 100)
        if total_cents > 9_999_999_999:
            return fail("amount exceeds the supported limit")
    except (InvalidOperation, ValueError):
        return fail("a valid amount is required")

    conn = get_connection()
    cur = conn.cursor()
    try:
        # Equal shares are calculated in cents so the total always matches.
        cur.execute("SELECT user_id FROM trip_members WHERE trip_id=%s ORDER BY user_id", (trip_id,))
        member_ids = [row[0] for row in cur.fetchall()]
        if not member_ids:
            return fail("No members found in this trip to split with", 400)
        if paid_by not in member_ids:
            return fail("The authenticated user must be a member of this trip", 400)
        participant_ids = validated_expense_participants(
            d.get("participant_ids", member_ids), set(member_ids)
        )
        if participant_ids is None:
            return fail("participant_ids must contain distinct trip members", 400)

        cur.execute(
            "INSERT INTO expenses (trip_id, paid_by, amount, description, expense_date) VALUES (%s,%s,%s,%s,%s)",
            (trip_id, paid_by, amount, description, expense_date),
        )
        expense_id = cur.lastrowid

        split_rows = expense_split_rows(expense_id, participant_ids, total_cents)
        cur.executemany(
            "INSERT INTO expense_splits (expense_id,user_id,owed_amount,is_settled) VALUES (%s,%s,%s,%s)",
            split_rows,
        )
        conn.commit()
        return jsonify({
            "status": "success",
            "expense_id": expense_id,
            "trip_id": trip_id,
            "paid_by": paid_by,
            "amount": format(amount, ".2f"),
            "description": description,
            "expense_date": expense_date.isoformat(),
            "split_count": len(split_rows),
            "participant_ids": participant_ids,
            "message": "Expense added and split equally among selected trip members",
        }), 201
    except Error as exc:
        conn.rollback()
        return fail(f"Database error: {exc}", 500)
    finally:
        cur.close()
        conn.close()

@app.get("/api/trips/<int:trip_id>/expenses")
@require_auth
@require_trip_access()
def get_trip_expenses(trip_id):
    try:
        expenses = query_all(
            "SELECT id,trip_id,paid_by,amount,description,expense_date,created_at "
            "FROM expenses WHERE trip_id=%s ORDER BY id DESC",
            (trip_id,),
        )
        return jsonify([serialize_expense(expense) for expense in expenses]), 200
    except Error as exc:
        return fail(str(exc), 500)

@app.get("/api/expenses/<int:expense_id>/splits")
@require_auth
@require_resource_access("expenses", "expense_id")
def get_expense_splits(expense_id):
    try:
        expense = query_one("SELECT id FROM expenses WHERE id=%s", (expense_id,))
        if not expense:
            return fail("Expense not found", 404)
        return jsonify(query_all(
            "SELECT es.id,es.expense_id,es.user_id,u.username,es.owed_amount,es.is_settled "
            "FROM expense_splits es JOIN users u ON u.id=es.user_id "
            "WHERE es.expense_id=%s ORDER BY es.user_id",
            (expense_id,),
        )), 200
    except Error as exc:
        return fail(str(exc), 500)


# BALANCES
@app.get("/api/trips/<int:trip_id>/balances")
@require_auth
@require_trip_access()
def get_trip_balances(trip_id):
    """Return each member's net position: positive = should receive, negative = owes."""
    try:
        trip = query_one("SELECT id FROM trips WHERE id=%s", (trip_id,))
        if not trip:
            return fail("Trip not found", 404)

        members = query_all(
            """SELECT u.id AS user_id, u.username
               FROM trip_members tm JOIN users u ON u.id=tm.user_id
               WHERE tm.trip_id=%s ORDER BY u.id""", (trip_id,))
        balances = {
            m["user_id"]: {
                "user_id": m["user_id"],
                "username": m["username"],
                "total_paid": Decimal("0.00"),
                "total_owed": Decimal("0.00"),
                "net_balance": Decimal("0.00"),
            } for m in members
        }

        expenses = query_all(
            "SELECT id,paid_by,amount FROM expenses WHERE trip_id=%s", (trip_id,))
        for expense in expenses:
            if expense["paid_by"] in balances:
                balances[expense["paid_by"]]["total_paid"] += Decimal(str(expense["amount"]))
            splits = query_all(
                "SELECT user_id,owed_amount FROM expense_splits WHERE expense_id=%s",
                (expense["id"],))
            for split in splits:
                if split["user_id"] in balances:
                    balances[split["user_id"]]["total_owed"] += Decimal(str(split["owed_amount"]))

        settlements = query_all(
            """SELECT paid_by,paid_to,amount FROM settlements
               WHERE trip_id=%s""", (trip_id,))
        for settlement in settlements:
            amount = Decimal(str(settlement["amount"]))
            # A settlement reduces the debtor's outstanding amount and the
            # creditor's amount still waiting to be received.
            if settlement["paid_by"] in balances:
                balances[settlement["paid_by"]]["total_paid"] += amount
            if settlement["paid_to"] in balances:
                balances[settlement["paid_to"]]["total_paid"] -= amount

        result = []
        for item in balances.values():
            item["net_balance"] = item["total_paid"] - item["total_owed"]
            result.append({
                "user_id": item["user_id"],
                "username": item["username"],
                "total_paid": format(item["total_paid"], ".2f"),
                "total_owed": format(item["total_owed"], ".2f"),
                "net_balance": format(item["net_balance"], ".2f"),
                "status": "gets_back" if item["net_balance"] > 0 else
                          "owes" if item["net_balance"] < 0 else "settled",
            })
        return jsonify({"trip_id": trip_id, "balances": result}), 200
    except Error as exc:
        return fail(str(exc), 500)


# EDIT AND DELETE EXPENSES
@app.patch("/api/expenses/<int:expense_id>")
@require_auth
@require_resource_access("expenses", "expense_id")
def update_expense(expense_id):
    d = data()
    if not isinstance(d, dict):
        return fail("Request body must be a JSON object")
    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT id,trip_id,paid_by,amount,description,expense_date FROM expenses WHERE id=%s",
            (expense_id,))
        old = cur.fetchone()
        if not old:
            return fail("Expense not found", 404)

        old_id, trip_id, old_paid_by, old_amount, old_description, old_expense_date = old

        cur.execute(
            "SELECT user_id FROM expense_splits WHERE expense_id=%s ORDER BY user_id",
            (expense_id,))
        existing_participant_ids = [row[0] for row in cur.fetchall()]
        if not existing_participant_ids:
            return fail("Expense has no existing split records", 409)

        if "paid_by" in d and (
            not isinstance(d["paid_by"], int)
            or isinstance(d["paid_by"], bool)
            or d["paid_by"] != g.user_id
        ):
            return fail("The authenticated user must be the expense payer", 400)
        paid_by = old_paid_by

        description = str(d.get("description", old_description)).strip()
        if not description or len(description) > 255:
            return fail("description must contain 1 to 255 characters", 400)

        if "expense_date" in d:
            expense_date = parse_expense_date(d["expense_date"])
            if expense_date is None:
                return fail("expense_date must use YYYY-MM-DD format", 400)
        else:
            expense_date = old_expense_date

        try:
            amount = Decimal(str(d.get("amount", old_amount)))
            if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -2:
                return fail("amount must be positive with at most 2 decimal places", 400)
            total_cents = int(amount * 100)
            if total_cents > 9_999_999_999:
                return fail("amount exceeds the supported limit", 400)
        except (InvalidOperation, ValueError):
            return fail("a valid amount is required", 400)

        cur.execute(
            "SELECT user_id FROM trip_members WHERE trip_id=%s ORDER BY user_id",
            (trip_id,),
        )
        current_member_ids = {row[0] for row in cur.fetchall()}
        participant_ids = validated_expense_participants(
            d.get("participant_ids", existing_participant_ids),
            current_member_ids,
        )
        if participant_ids is None:
            return fail("participant_ids must contain distinct trip members", 400)
        split_rows = expense_split_rows(expense_id, participant_ids, total_cents)

        cur.execute(
            "UPDATE expenses SET paid_by=%s,amount=%s,description=%s,expense_date=%s WHERE id=%s",
            (paid_by, amount, description, expense_date, expense_id))
        cur.execute("DELETE FROM expense_splits WHERE expense_id=%s", (expense_id,))
        cur.executemany(
            """INSERT INTO expense_splits
               (expense_id,user_id,owed_amount,is_settled) VALUES (%s,%s,%s,%s)""",
            split_rows)
        conn.commit()
        return jsonify({
            "message": "Expense updated and splits recalculated",
            "expense_id": expense_id,
            "trip_id": trip_id,
            "paid_by": paid_by,
            "amount": format(amount, ".2f"),
            "description": description,
            "expense_date": serialize_expense_date(expense_date),
            "split_count": len(split_rows),
            "participant_ids": participant_ids,
        }), 200
    except Error as exc:
        conn.rollback()
        return fail(str(exc), 500)
    finally:
        cur.close()
        conn.close()


@app.delete("/api/expenses/<int:expense_id>")
@require_auth
@require_resource_access("expenses", "expense_id")
def delete_expense(expense_id):
    try:
        _, count = execute("DELETE FROM expenses WHERE id=%s", (expense_id,))
        if not count:
            return fail("Expense not found", 404)
        return jsonify({"message": "Expense and its split records deleted"}), 200
    except Error as exc:
        return fail(str(exc), 500)


# SETTLEMENTS
@app.post("/api/trips/<int:trip_id>/settlements")
@require_auth
@require_trip_access()
def add_settlement(trip_id):
    d = data()
    if not isinstance(d, dict):
        return fail("Request body must be a JSON object")
    if "paid_by" in d and (
        not isinstance(d["paid_by"], int)
        or isinstance(d["paid_by"], bool)
        or d["paid_by"] != g.user_id
    ):
        return fail("The authenticated user must be the settlement sender", 400)
    paid_by, paid_to = g.user_id, d.get("paid_to")
    note = str(d.get("note", "")).strip() or None
    if not isinstance(paid_to, int) or isinstance(paid_to, bool):
        return fail("integer paid_to is required")
    if paid_by == paid_to:
        return fail("A member cannot settle with themselves")
    if note and len(note) > 255:
        return fail("note must be 255 characters or fewer")
    try:
        amount = Decimal(str(d.get("amount", "")))
        if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -2:
            return fail("amount must be positive with at most 2 decimal places")
        if int(amount * 100) > 9_999_999_999:
            return fail("amount exceeds the supported limit")
    except (InvalidOperation, ValueError):
        return fail("a valid amount is required")

    conn = get_connection()
    cur = conn.cursor()
    try:
        cur.execute("SELECT user_id FROM trip_members WHERE trip_id=%s", (trip_id,))
        member_ids = {row[0] for row in cur.fetchall()}
        if paid_by not in member_ids or paid_to not in member_ids:
            return fail("Both users must be members of this trip", 400)
        cur.execute(
            """INSERT INTO settlements (trip_id,paid_by,paid_to,amount,note)
               VALUES (%s,%s,%s,%s,%s)""",
            (trip_id, paid_by, paid_to, amount, note))
        settlement_id = cur.lastrowid
        conn.commit()
        return jsonify({
            "id": settlement_id, "trip_id": trip_id,
            "paid_by": paid_by, "paid_to": paid_to,
            "amount": format(amount, ".2f"), "note": note,
            "message": "Settlement recorded",
        }), 201
    except Error as exc:
        conn.rollback()
        return fail(str(exc), 500)
    finally:
        cur.close()
        conn.close()


@app.get("/api/trips/<int:trip_id>/settlements")
@require_auth
@require_trip_access()
def get_trip_settlements(trip_id):
    try:
        trip = query_one("SELECT id FROM trips WHERE id=%s", (trip_id,))
        if not trip:
            return fail("Trip not found", 404)
        return jsonify(query_all(
            """SELECT s.id,s.trip_id,s.paid_by,p.username AS paid_by_username,
                      s.paid_to,r.username AS paid_to_username,
                      s.amount,s.note,s.created_at
               FROM settlements s
               JOIN users p ON p.id=s.paid_by
               JOIN users r ON r.id=s.paid_to
               WHERE s.trip_id=%s ORDER BY s.created_at DESC,s.id DESC""",
            (trip_id,))), 200
    except Error as exc:
        return fail(str(exc), 500)


@app.delete("/api/settlements/<int:settlement_id>")
@require_auth
@require_resource_access("settlements", "settlement_id")
def delete_settlement(settlement_id):
    try:
        _, count = execute("DELETE FROM settlements WHERE id=%s", (settlement_id,))
        if not count:
            return fail("Settlement not found", 404)
        return jsonify({"message": "Settlement record deleted"}), 200
    except Error as exc:
        return fail(str(exc), 500)


if __name__ == "__main__":
    app.run(host=os.getenv("FLASK_HOST", "127.0.0.1"),
            port=int(os.getenv("FLASK_PORT", "5000")),
            debug=os.getenv("FLASK_DEBUG", "false").lower() == "true")
