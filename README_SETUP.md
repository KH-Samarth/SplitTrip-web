# SplitTrip: local setup

This project uses a React + Vite website, a Flask API, and MySQL. The website and Android app can use the same Flask API.

## 1. Database

1. Start MySQL Server.
2. Open MySQL Workbench and run `splittrip_backend/schema.sql` for a new database.
3. If you already have a `trip_planner` database, back it up first. Do not rerun the schema as a reset or delete existing data. The schema creates missing tables, but it does not repair every older table layout.

## 2. Backend

Open Terminal:

```bash
cd ~/Desktop/Split_Trip/splittrip_backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `splittrip_backend/.env` with your MySQL credentials. Add the AI provider settings described below. Then run:

```bash
python -m splittrip.app
```

Check `http://127.0.0.1:5000/health`. A healthy response includes `"database_connected": 1`.

## 3. AI provider configuration

The backend supports an OpenAI-compatible Chat Completions endpoint. Set these values in `splittrip_backend/.env`:

- `AI_API_URL`: the provider's chat-completions endpoint URL
- `AI_API_KEY`: your secret API key
- `AI_MODEL`: a model name enabled for that key

The key belongs only in the backend `.env`, never in the React website. The app intentionally returns a clear configuration error until these values are set; it does not fabricate AI output.

## 4. Website

Open a second Terminal window:

```bash
cd ~/Desktop/Split_Trip/website
npm install
cp .env.example .env
npm run dev
```

Open the local URL printed by Vite, usually `http://localhost:5173`.

## 5. What currently works

- Account registration and login through the Flask API.
- Hybrid itinerary generation: Groq discovers candidate attractions from natural-language preferences.
- A deterministic optimizer selects attractions with a two-constraint 0/1 Knapsack (budget + available visit time), groups places by geography with K-Means, and orders stops using Nearest Neighbour routing.
- Generated trips are saved to MySQL using the existing trip and itinerary tables.
- Generated trip and day-by-day activities are saved to MySQL.
- Dashboard loads trips belonging to the signed-in user.
- Trip cards open a full-page workspace at `/trips/<trip_id>`. The Dashboard is available at `/dashboard`.
- The workspace includes Overview, Itinerary, Expenses and Members sections. Existing itinerary, expense, balance and settlement API requests are used without changing the backend contract.

## Important limitations

- Login currently returns a user record but does not issue a session token or enforce authorization on API routes. This is a college-project prototype, not production authentication.
- When deploying the built website, configure the static host to serve `index.html` for `/dashboard` and `/trips/*` so direct navigation and refresh work.
- AI-discovered place details, coordinates and prices are approximate and may be wrong. The optimizer is deterministic, but its output is only as reliable as its candidate data. Verify locations, local conditions, prices, transport and opening hours independently.
- The current planner uses AI for place discovery and preference scoring; budget/time selection, day grouping and stop ordering are algorithmic. It is not a live map-routing engine.
- Do not commit `.env` files or real API keys. If a key has been committed or shared outside a private environment, rotate it.


## Trip planner metadata update

The enhanced planner adds trip dates, traveller count, accommodation, schedule pace, grouping preference, transport and dietary preferences. The backend applies these additive columns automatically when it first reads or creates trips. The SQL migration is also included at `splittrip_backend/migration_trip_planning_fields.sql` for manual database administration. Existing trips are preserved; their new metadata fields remain empty/default until new trips are created.


## Enhanced trip-planning fields

The planner now collects a start date, duration, number of travellers, per-person budget, accommodation preference, schedule pace, grouping preference, and optional transport/dietary preferences. The end date is calculated from the start date and duration. A trip is shown as **Upcoming** during the seven days before its start date (in red), **In progress** during its dates, **Completed** after its end date, and **Planned** when it is more than seven days away.

The schedule pace adjusts the optimizer's daily time allowance: relaxed (6 hours), balanced (8 hours), and packed (10 hours). Attractions can be grouped by geographic proximity or by activity category.

The budget is currently applied to estimated attraction/activity costs per person. Accommodation preference is stored and supplied to AI discovery, but SplitTrip does not book accommodation or calculate hotel prices.
