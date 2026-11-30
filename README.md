# SplitTrip

SplitTrip is a group travel-planning application designed to help people organize trips, build itineraries, and manage shared travel expenses in one place.

The project is built as a college software project and is intended to be understandable, extensible, and straightforward to run locally.

## Project overview

SplitTrip currently contains:

- **Web application:** React and Vite.
- **Backend API:** Python, Flask, and MySQL.
- **AI itinerary generation:** Groq API through the official Python SDK.
- **Expense management:** APIs for trip expenses and equal expense splitting.
- **Android integration:** The Flask API is designed to be shared by the website and Android client.

## Main capabilities

- Register and log in to a SplitTrip account.
- Create and view trips.
- Generate a day-by-day travel itinerary using an AI model.
- Save generated trips and itinerary activities in MySQL.
- Manage trip members through the backend API.
- Create expenses and calculate equal shares among trip members.
- Access trip, itinerary, expense, balance, and settlement-related backend endpoints.

Features and screens may evolve as development continues. Check the source code and API routes for the exact functionality available in the current version.

## Technology stack

| Layer | Technology |
|---|---|
| Web frontend | React, Vite, JavaScript, CSS |
| Backend | Python, Flask |
| Database | MySQL |
| AI integration | Groq Python SDK |
| API communication | HTTP/JSON |
| Android client | Java/XML (where included in the project) |

## Repository structure

```text
Split_Trip/
├── splittrip_backend/
│   ├── splittrip/
│   │   ├── app.py
│   │   ├── db.py
│   │   └── ai_service.py
│   ├── schema.sql
│   ├── requirements.txt
│   ├── .env.example
│   └── README.md
├── website/
│   ├── src/
│   ├── public/
│   ├── package.json
│   ├── package-lock.json
│   ├── vite.config.js
│   └── .env.example
├── Backend/
└── README.md
```

Some folders may be absent or change as the project is developed further.

## Getting started

You will need:

- Python 3.10 or newer.
- Node.js compatible with the installed Vite version (use a current supported LTS release).
- MySQL Server.
- A Groq API key for AI itinerary generation.

### 1. Get the project

Clone the repository:

```bash
git clone <REPOSITORY_URL>
cd Split_Trip
```

Or download the repository as a ZIP and extract it.

### 2. Set up MySQL

1. Start MySQL Server.
2. Create the database and tables using `splittrip_backend/schema.sql` for a new installation.
3. If you already have a database, back it up and inspect its existing schema before applying SQL scripts. Do not treat the schema file as a database reset.

### 3. Configure and start the backend

```bash
cd splittrip_backend
python -m venv .venv
```

Activate the virtual environment.

macOS/Linux:

```bash
source .venv/bin/activate
```

Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Create the backend environment file by copying the example:

macOS/Linux:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Edit `splittrip_backend/.env` with your own database credentials and AI settings. See **ENVIRONMENT_SETUP.md** for the variable-by-variable guide.

Start the backend from the `splittrip_backend` directory:

```bash
python -m splittrip.app
```

The local API normally runs at `http://127.0.0.1:5000`.

Health check:

```text
http://127.0.0.1:5000/health
```

### 4. Configure and start the website

Open a second terminal:

```bash
cd website
npm install
```

Create the website environment file:

macOS/Linux:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

The default local setting is:

```env
VITE_API_BASE_URL=http://127.0.0.1:5000
```

Start the development server:

```bash
npm run dev
```

Vite prints the local website address, usually `http://localhost:5173`.

## Running both parts

Keep the backend and frontend running in separate terminal windows:

- Terminal 1: Flask backend.
- Terminal 2: Vite website.

The website sends API requests to the backend URL configured by `VITE_API_BASE_URL`.

## Useful development commands

Website:

```bash
npm run dev
npm run build
npm run lint
```

Backend:

```bash
python -m pip install -r requirements.txt
python -m splittrip.app
```

## Security and configuration

- Never commit `.env` files, API keys, database passwords, or personal credentials.
- Commit `.env.example` files with placeholder values only.
- Keep the Groq API key in `splittrip_backend/.env`. Do not put it in the React website or any variable prefixed with `VITE_`; frontend variables are exposed to the browser.
- If a secret is accidentally published, revoke or rotate it with the provider.
- Do not commit virtual environments, `node_modules`, build output, Python cache files, or operating-system metadata.

## Project status and limitations

SplitTrip is a development/academic project, not a production travel or financial service.

- AI-generated suggestions, costs, travel times, and opening-hour information may be incomplete or inaccurate. Verify important details independently.
- Authentication and authorization should be reviewed and strengthened before any public deployment.
- Do not use real payment credentials or sensitive personal data in a demonstration environment.
- Availability of AI models depends on the provider account and model access.

## Contributing

1. Create a branch for your change.
2. Keep secrets and local environment files out of commits.
3. Test the affected frontend or backend functionality.
4. Describe the change clearly in your pull request.

## License

Add the project's chosen license here before distributing or reusing the code publicly.

## Enhanced trip planning

The planner collects:

- Start date and trip duration (the end date is calculated automatically)
- Number of travellers
- Budget per person
- Accommodation preference
- Schedule pace: relaxed, balanced, or packed
- Attraction grouping: nearby places, by activity category, or balanced geographic grouping
- Optional transport and dietary preferences

Trip status is calculated from the start date: Planned (more than seven days away), Upcoming (within the seven days before departure, highlighted in red), In progress (during the trip), or Completed (after the trip). Existing trips are preserved when the additive metadata columns are added.

The schedule pace changes the optimizer's daily time allowance. The attraction optimizer currently applies the per-person budget to estimated attraction/activity costs. Accommodation preference is saved and supplied to AI discovery, but accommodation is not booked or priced by the application yet.

For environment setup, see [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md). The additive database migration is at `splittrip_backend/migration_trip_planning_fields.sql`; the backend also checks for and adds missing planner metadata columns automatically when trip listing or generation is used.
