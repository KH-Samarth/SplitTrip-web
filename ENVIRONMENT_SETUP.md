# SplitTrip environment setup

This guide explains how to create the local `.env` files required by SplitTrip.

There are **two separate environment files**:

1. `splittrip_backend/.env` — database credentials and AI provider configuration.
2. `website/.env` — the backend API address used by the React website.

Do not combine these files. In particular, never place the Groq API key in the website environment file.

## 1. Create the backend `.env`

Open a terminal at the project root.

macOS/Linux:

```bash
cp splittrip_backend/.env.example splittrip_backend/.env
```

Windows PowerShell:

```powershell
Copy-Item splittrip_backend/.env.example splittrip_backend/.env
```

Open `splittrip_backend/.env` in a text editor and fill in the values.

### Backend `.env` template

```env
# MySQL database connection
DB_HOST=localhost
DB_PORT=3306
DB_USER=root
DB_PASSWORD=YOUR_MYSQL_PASSWORD
DB_NAME=trip_planner

# Flask server
FLASK_HOST=127.0.0.1
FLASK_PORT=5000
FLASK_DEBUG=true
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

# Groq AI configuration
AI_API_URL=
AI_API_KEY=YOUR_GROQ_API_KEY
AI_MODEL=openai/gpt-oss-120b
AI_TIMEOUT_SECONDS=60
```

### What each backend variable means

| Variable | What to enter |
|---|---|
| `DB_HOST` | MySQL server address. Use `localhost` when MySQL runs on the same computer. |
| `DB_PORT` | MySQL port. Usually `3306`. |
| `DB_USER` | Your MySQL username, often `root` for a local development installation. |
| `DB_PASSWORD` | The password for that MySQL user. Replace the placeholder with your own password. |
| `DB_NAME` | Database name. The project setup uses `trip_planner`. |
| `FLASK_HOST` | Local server bind address. `127.0.0.1` keeps it local to your computer. |
| `FLASK_PORT` | Port for the Flask API. The project default is `5000`. |
| `FLASK_DEBUG` | `true` for local development; use `false` outside development. |
| `CORS_ORIGINS` | Comma-separated frontend origins allowed to call the API. The defaults cover the local Vite development URLs. |
| `AI_API_URL` | Reserved in the example configuration. The current `ai_service.py` uses the Groq SDK's default endpoint and does not read this variable. Leave it blank unless the implementation is changed to use a configurable endpoint. |
| `AI_API_KEY` | Your private Groq API key. Create it in your Groq account. Never share it or commit it to GitHub. |
| `AI_MODEL` | Model identifier enabled for your Groq API key. The example uses `openai/gpt-oss-120b`; model access and availability can change. |
| `AI_TIMEOUT_SECONDS` | Maximum time, in seconds, to wait for the AI request. The default is `60`. |

### Important notes about Groq

The current backend imports and uses the official `groq` Python SDK. It reads `AI_API_KEY`, `AI_MODEL`, and `AI_TIMEOUT_SECONDS`.

For the current implementation:

- `AI_API_KEY` must contain a valid Groq key.
- `AI_MODEL` must be a model your Groq account can access.
- `AI_API_URL` is currently unused and can remain blank.
- The API key must stay in the backend `.env` file.

If the configured model is unavailable to your account, choose a currently supported model in your Groq account and update `AI_MODEL`.

## 2. Create the website `.env`

macOS/Linux:

```bash
cp website/.env.example website/.env
```

Windows PowerShell:

```powershell
Copy-Item website/.env.example website/.env
```

The website `.env` should contain:

```env
VITE_API_BASE_URL=http://127.0.0.1:5000
```

### What the website variable means

| Variable | What to enter |
|---|---|
| `VITE_API_BASE_URL` | Base URL of the Flask backend. For local development, use `http://127.0.0.1:5000`. |

If the backend runs on another computer or a different port, change this URL to the address reachable by the browser.

**Never add `AI_API_KEY`, `DB_PASSWORD`, or other secrets to `website/.env`.** Vite exposes variables prefixed with `VITE_` to frontend code delivered to the browser. The website should call your Flask backend; the backend calls Groq.

## 3. Start the application

Start MySQL first.

Backend terminal:

```bash
cd splittrip_backend
source .venv/bin/activate
python -m splittrip.app
```

On Windows, activate the virtual environment with:

```powershell
.venv\Scripts\Activate.ps1
```

Website terminal:

```bash
cd website
npm run dev
```

If dependencies have not been installed yet, run `npm install` in the `website` directory first.

## 4. If you change `.env`

Stop and restart the Flask backend after changing backend environment values. Restart the Vite development server after changing website environment values.

## 5. Troubleshooting checklist

- **Database connection error:** Check that MySQL is running and that `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASSWORD`, and `DB_NAME` are correct.
- **Unknown database:** Create the `trip_planner` database using the project's SQL setup instructions.
- **AI configuration error:** Check that `AI_API_KEY` and `AI_MODEL` are filled in.
- **AI authentication/model error:** Confirm the key is valid and the model is available to your Groq account.
- **Website cannot reach the backend:** Confirm Flask is running and `VITE_API_BASE_URL` points to the correct address.
- **CORS error:** Add the exact website origin to `CORS_ORIGINS`, separated by commas, then restart Flask.

## 6. Keep secrets out of GitHub

The repository `.gitignore` should include:

```gitignore
.env
.env.*
!.env.example
```

Commit the `.env.example` files with placeholders. Do not commit your real `.env` files.

If an API key or password has already been pushed to a public repository, deleting the file is not enough. Revoke or rotate the exposed credential immediately.
