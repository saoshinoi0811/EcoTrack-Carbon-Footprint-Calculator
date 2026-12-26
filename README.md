# 🌿 EcoTrack — Carbon Footprint Calculator

EcoTrack is a local-first carbon footprint calculator. Enter your travel,
electricity, household energy, food, and waste habits to estimate your monthly
CO₂e footprint, understand the biggest contributors, and find practical ways to
reduce it.

The application uses **FastAPI + SQLite** on the backend and **vanilla
HTML/CSS/JavaScript** on the frontend. It runs locally on your PC and is released
under the **MIT License** (see `LICENSE`). The source can be kept in a public
GitHub repository; no online application deployment is required.

## Features

- Comprehensive calculator for transport, electricity, household energy, food,
  and waste.
- Dashboard with KPIs, category distribution, monthly trends, and goal progress.
- Personalized sustainability recommendations.
- What-if scenarios with before/after calculations and per-category differences.
- Goals with deadlines, progress tracking, and **12 achievement badges**.
- Personalized six-section report with browser Print/Save as PDF and a
  server-generated PDF download.
- Local username/password accounts with PBKDF2-hashed passwords and HttpOnly
  session cookies.
- A generated single-file browser build with the same local backend API.

The community leaderboard and leaderboard ranking have been removed. EcoTrack
now focuses on your own local tracking and reports.

## Run locally on Windows

Extract or clone the project, then open **Command Prompt or PowerShell** in the
folder containing `server.py`.

```bat
py -m pip install -r requirements.txt
py -m uvicorn server:app --host 0.0.0.0 --port 8000
```

If `py` is not installed, use `python` instead. Keep the terminal open and press
**Ctrl+C** to stop the server.

Open one of these addresses in your browser:

- `http://localhost:8000/`
- `http://localhost:8000/ecotrack.html`

The single-file HTML embeds the current CSS and JavaScript, but it still needs
the FastAPI server for authentication, SQLite data, calculations, and PDF
downloads. Opening it as a `file://` URL does not provide those APIs.

## Run locally on Linux or macOS

```bash
cd ecotrack
python3 -m pip install -r requirements.txt
python3 -m uvicorn server:app --host 0.0.0.0 --port 8000
```

Then open `http://localhost:8000/` or `http://localhost:8000/ecotrack.html`.

The Windows helper `ecotrack_commands_windows.txt` contains the same commands,
including database reset instructions.

## Local database and privacy

- SQLite creates `ecotrack.db` automatically on first startup.
- Accounts, sessions, monthly snapshots, and goals are stored locally on your PC.
- The database is excluded from Git and should not be uploaded to a public
  repository.
- Set `ECOTRACK_DB_PATH` if you want to use a different local database path.
- SQLite WAL mode and a busy timeout are enabled for concurrent local writes.
- Back up `ecotrack.db` before deleting or resetting it. Resetting deletes all
  local accounts and saved data.

No online hosting, public application URL, or shared online leaderboard is part
of this setup.

## Rebuild the single-file HTML

After changing any file in `static/`, regenerate the canonical single-file build:

```bash
python3 build_single_html.py
```

The builder inlines `static/index.html`, `styles.css`, `charts.js`, and `app.js`
into `ecotrack.html`. The FastAPI route `/ecotrack.html` serves that exact file.

## Tests

Run the server on port 8000 first. For a clean test run, stop the server, back up
or move the local `ecotrack.db`, start with a fresh database, and run the suites
in order. Restore your original database afterward.

```bash
python3 test_backend_edge.py
python3 test_audit_round2.py
python3 test_frontend_edge.py
python3 test_e2e.py
python3 test_html_single.py
```

The suites cover:

- Authentication, validation, sessions, input sanitization, goals, badges,
  calculations, reports, and PDF generation.
- Goal pace math, badge rounding, Unicode display names, and recommendations.
- Frontend empty states, region switching, what-if scenarios, XSS escaping,
  mobile layout, and session recovery.
- The complete register → calculate → save → dashboard → what-if → goals →
  report → PDF → logout journey.
- Exact single-file asset inlining, served bytes, DOM/style parity, and browser
  interactions.
- Removal of the leaderboard API, navigation, report ranking, and badge.

Screenshots from browser tests are written to `shots/` and are ignored by Git.

## Project layout

```text
ecotrack/
├── server.py              # FastAPI app and same-origin routes
├── emission.py            # emission factors, calculations, recommendations
├── database.py            # SQLite schema and local data access
├── ecotrack.html          # generated single-file browser build
├── build_single_html.py   # reproducible asset inliner
├── requirements.txt
├── test_backend_edge.py
├── test_audit_round2.py
├── test_frontend_edge.py
├── test_html_single.py
├── test_e2e.py
├── ecotrack.db            # local data; never publish
├── ecotrack_commands_windows.txt
└── static/
    ├── index.html
    ├── styles.css
    ├── charts.js
    └── app.js
```

## API summary

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login`, `/api/auth/logout` | Local session authentication |
| GET | `/api/auth/me`, `/api/regions` | Session and emission-factor metadata |
| POST | `/api/calculate` | Stateless calculation and what-if preview |
| POST | `/api/footprint` | Calculate and save this month's snapshot |
| GET | `/api/footprint/latest`, `/api/footprint/history` | Saved inputs and monthly trends |
| GET | `/api/recommendations` | Suggestions for the latest log |
| GET/POST/DELETE | `/api/goals`, `/api/goals/{id}` | Goals and computed progress |
| GET | `/api/badges` | 12 badges with earned state and progress |
| GET | `/api/report`, `/api/report/pdf` | Report JSON and generated PDF |

The former `/api/leaderboard` endpoint is intentionally removed.

## Emission factors used (kg CO₂e)

Electricity by region: India **0.71/kWh**, USA **0.37**, EU **0.25**, Global
**0.48**.

| Transport (per km) | Household (per unit) | Food (per day) | Waste (per kg) |
|---|---|---|---|
| Petrol car 0.171 | LPG 3.0/kg | Vegan 3.0 | Landfill 0.58 |
| Diesel car 0.168 | Natural gas 2.0/m³ | Vegetarian 3.8 | Recycled 0.15 |
| Motorcycle 0.088 | Firewood 1.6/kg | Pescatarian 4.6 | Food waste 0.6 |
| Bus 0.089 | | Moderate meat 5.8 | |
| Train 0.021 | | High meat 7.5 | |
| Taxi/Auto 0.171/0.113 | | | |
| Flight 0.25/km | | | |

Weekly inputs are converted at 4.345 weeks/month; diets at 30.44 days/month.
These are documented approximations for guidance, not certified measurements.

## Design notes

- One snapshot is stored per user per month; saving again updates that month.
- Units are metric in all regions.
- Goals can be an absolute monthly target or a percentage reduction from your
  own baseline, with an optional deadline.
- Passwords use PBKDF2-HMAC-SHA256 with 200,000 iterations and a per-user salt.
- Blank saves are rejected so the default moderate diet does not create a
  misleading footprint by itself.
- What-if scenarios start from the latest saved log; shifted car/taxi kilometres
  are reallocated to lower-carbon transport.
