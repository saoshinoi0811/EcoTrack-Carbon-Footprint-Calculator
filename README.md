# 🌿 EcoTrack — Carbon Footprint Calculator

**One-liner:** Users enter their travel, electricity and lifestyle habits — EcoTrack estimates
their carbon footprint, shows which category contributes most, and suggests ways to reduce it.

A full-stack Python application: **FastAPI + SQLite backend**, **vanilla HTML/CSS/JS frontend**
(no build step, no CDN dependencies), served by one process.

## Open source and shared data

EcoTrack is released under the **MIT License** (see `LICENSE`). When deployed as
one public service, every registered user uses the **same server-side SQLite
database**: accounts, footprints, goals, badges, and leaderboard data are shared
and updated through the API. Browser storage is used only for the selected
region preference, never as a replacement for the shared database. SQLite WAL
mode and a busy timeout are enabled for concurrent multi-user writes.

---

## Feature → spec mapping

| Spec requirement | Where it lives |
|---|---|
| Comprehensive calculator (transport, electricity, household energy, food, waste) | `Calculator` view + `emission.py::calculate()` |
| Show which category contributes most | Dashboard "Biggest contributor" KPI + donut chart + live preview banner |
| Personalized sustainability recommendations | `emission.py::recommend()` — rule engine that reads the user's own inputs and ranks actions by estimated kg saved/month |
| Interactive analytics dashboard (total, category distribution, monthly trends, highest activities, goal progress) | `Dashboard` view — KPI cards, SVG donut, SVG line chart with target line, horizontal activity bars, goal ring |
| What-if scenarios with computed difference | `What-if` view — sliders/select recompute the saved footprint server-side (`POST /api/calculate`), show before/after totals, per-category delta table, and a one-click "make this my goal" |
| Goal setting + progress tracker + badges | `Goals & Badges` view — monthly-target or %-reduction goals with deadline, live progress/status (on track / behind / achieved), 13 achievement badges with partial-progress bars |
| Community + leaderboard (multi-user registration) | Real username/password accounts (PBKDF2-hashed, HttpOnly session cookies). `Community` view ranks members by **reduction against their own baseline** |
| Sustainability report generator | `Report` view — 6-section styled report **+** browser Print/Save-as-PDF **+** server-generated `.pdf` download (`fpdf2`) |

## Running

```bash
cd ecotrack
pip install -r requirements.txt
uvicorn server:app --host 0.0.0.0 --port 8000
```

### Windows Command Prompt

Extract the ZIP first, then open a terminal inside the extracted `ecotrack`
folder. On Windows, use the Python launcher (`py`) or `python` instead of
`python3` or a standalone `pip` command:

```bat
py -m pip install -r requirements.txt
py -m uvicorn server:app --host 0.0.0.0 --port 8000
```

If `py` is not installed, replace `py` with `python`. Keep the terminal open;
press **Ctrl+C** to stop the server.

Open `http://localhost:8000`, create an account, and log your first footprint.
The single-file browser build is available at `http://localhost:8000/ecotrack.html`.
It embeds the exact current CSS and JavaScript and uses the same same-origin API,
so authentication, SQLite data, the shared leaderboard, and PDF downloads behave
identically to the original app. Serve it through FastAPI; opening it as a
`file://` URL does not provide the backend API.

After changing any file in `static/`, regenerate the canonical single-file build:

```bash
python3 build_single_html.py
```

The SQLite database (`ecotrack.db`) is created automatically on first start.
Set `ECOTRACK_DB_PATH` to use a different database location (for example, a
Railway persistent volume). See `RAILWAY_DEPLOY.md` for the GitHub + Railway
public-deployment steps and the included Dockerfile.

## Testing — five suites, 227 automated checks

```bash
python3 test_backend_edge.py    # 87 checks: auth validation, input sanitization
                                # (negatives/overflows/unknown keys), save rules,
                                # goal validation, logout invalidation, 401 guards,
                                # static 404s, then seeds 3 months of data and
                                # verifies trends, badges, goals, leaderboard, report

python3 test_audit_round2.py    # 33 checks: no user enumeration (identical
                                # wrong-user/wrong-password errors), register
                                # auto-login cookie, forged + expired sessions,
                                # leaderboard tie-breaks & 100% reduction,
                                # goal pace math (mid-deadline expected progress),
                                # badge rounding, unicode display name → report +
                                # PDF, PDF per-page footer, recommendation sanity

python3 test_frontend_edge.py   # 58 checks: login errors, blank-save guard,
                                # empty states, region switching + persistence,
                                # what-if neutral/cut/reset, XSS display names
                                # (escaped, no dialogs), goal validation toasts,
                                # badge progress bars, print/PDF controls,
                                # mid-session 401 recovery, unknown routes,
                                # mobile 390px layout — zero console errors

python3 test_html_single.py     # 49 checks: exact asset inlining, served bytes,
                                # original-vs-single-file DOM/style parity,
                                # shared-account browser journey, initialization
                                # input preservation, async route guards, and PDF

python3 test_e2e.py             # full journey: register → calculate → save →
                                # dashboard → what-if → goals → 2-user leaderboard
                                # → report → PDF → logout, with zero console errors
```

Screenshots of every view are written to `shots/`. Run the suites in order on a
fresh database (stop the server, delete `ecotrack.db`, restart).

## Audit fixes applied (full code + behaviour review)

1. **Goal deadline math** — a deadline that passed *before* the user's first entry
   computed `expected = 0`, so a 0-progress goal showed "on track"; now a passed
   deadline expects full progress → correctly "behind".
2. **Input sanitization at the API boundary** — negatives, recycling >100%, unknown
   keys and bad enums are now clamped/dropped before storage (not just at calc time),
   so stored snapshots can't poison what-if scenarios.
3. **Blank-form save guard** — a fully empty form used to silently save a
   "moderate diet" footprint (~177 kg); now it's rejected unless at least one
   activity is entered or a non-default diet is explicitly chosen.
4. **Goal validation aligned** client ↔ server (total ≥ 1 kg, reduction 1–99%,
   deadline must be a real month incl. 01–12).
5. **Logout invalidates the session server-side**, not just the cookie.
6. **Async race guards** — rapid slider/typing no longer lets a stale
   `/api/calculate` response overwrite a newer one.
7. **PDF wording** — "0.0% down" at baseline now reads "unchanged (baseline month)".
8. **What-if clarity** — the scenario panel now states which region's emission
   factors the saved log uses.

### Round-2 audit fixes (deeper pass)

9. **Leaderboard correctness** — single-month members now report `reduction: null`
   (shown as "baseline"), matching the UI copy that promised "baseline until two
   monthly entries"; ties on reduction % now break deterministically toward the
   lower current total.
10. **Badge rounding** — Recycling Hero progress uses floor, so 69.6% can no
    longer render a full 70/70 bar while still locked.
11. **PDF page numbers on every page** — the footer previously appeared only on
    the last page; it is now an FPDF `footer()` override, plus a defensive
    mapping for goal status labels.
12. **Region-neutral copy** — the AC-saving tip no longer says "Indian homes"
    when the user has selected the US/EU/Global region.

### Round-2 verifications (no bug found)

- Wrong password vs unknown username return byte-identical errors (no account
  enumeration); forged cookies → 401; expired sessions → 401 with clean re-login.
- Goal pace math at mid-deadline: 3 months into a 6-month window expects 50% of
  the target — behind/on-track/achieved all assert correctly.
- PDF generates for unicode/XSS display names (`_latin` replaces unmappables);
  footer text confirmed inside the compressed content stream.
- Charts tolerate flat series and zero totals; HTML has no duplicate element ids.

### Single-file HTML and async verification fixes

13. **Canonical single-file build** — `ecotrack.html` is generated directly from
    `static/index.html`, `styles.css`, `charts.js`, and `app.js`; only the asset
    inclusion tags change. The FastAPI route `/ecotrack.html` serves the same
    file and same-origin API, preserving every backend feature.
14. **Initialization race fixed** — the app previously became visible before its
    initial data and async route finished rendering, allowing a quick edit to be
    reset by that render. Login now waits for the initial route before revealing
    the app; an 8-attempt immediate-save regression reproduced and then cleared
    the issue.
15. **Stale async renders fixed** — route-version guards prevent late dashboard,
    goals, community, report, calculator-preview, and what-if responses from
    overwriting a newer page. Direct goal rerenders retain the current route
    version so creating and deleting goals still refresh correctly.
16. **Windows-compatible paths** — the server now uses `pathlib.Path` instead of
    splitting `__file__` on `/`, so static assets and `ecotrack.html` resolve
    correctly on Windows as well as Linux/macOS. Test database paths are
    project-relative too.
17. **Dark cold theme** — navy/slate surfaces, cool chart accents and green
    highlights now apply to both frontend builds. SVG charts and inline icons
    were updated too; printed reports retain a light, readable paper style.

## Project layout

```
ecotrack/
├── server.py              # FastAPI app + same-origin single-file route
├── emission.py            # emission factors, calculation engine, recommendations
├── database.py            # SQLite schema + queries (users, sessions, snapshots, goals)
├── ecotrack.html          # generated single-file browser build
├── build_single_html.py   # reproducible inliner for the canonical static assets
├── requirements.txt
├── test_backend_edge.py   # backend/API edge checks
├── test_audit_round2.py   # round-2 audit checks
├── test_frontend_edge.py  # Playwright frontend edge checks
├── test_html_single.py    # single-file parity and browser journey checks
├── test_e2e.py            # Playwright end-to-end test
├── ecotrack.db            # SQLite database (clean at handoff)
├── shots/                 # screenshots from the verification runs
└── static/
    ├── index.html         # auth screen + app shell
    ├── styles.css         # design system (eco-green theme, print styles, responsive)
    ├── charts.js          # dependency-free SVG charts: donut, line, progress ring
    └── app.js             # SPA router, views, live preview, what-if engine
```

## API summary

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/auth/register` `/login` `/logout` | session auth (HttpOnly cookie) |
| GET | `/api/auth/me`, `/api/regions` | session + region/factor metadata |
| POST | `/api/calculate` | stateless calculation (preview + what-if) |
| POST | `/api/footprint` | calculate **and** save this month's snapshot (upsert per month) |
| GET | `/api/footprint/latest` `/history` | saved inputs, monthly trend series |
| GET | `/api/recommendations` | ranked suggestions for the latest log |
| GET/POST/DELETE | `/api/goals[/{id}]` | goals with computed progress & status |
| GET | `/api/badges` | 13 badges with earned state + progress |
| GET | `/api/leaderboard` | ranked community standings |
| GET | `/api/report` · `/api/report/pdf` | report JSON · generated PDF file |

## Emission factors used (kg CO₂e)

**Electricity by region (user-selectable in the header):** India **0.71**/kWh · USA 0.37 · EU 0.25 · Global 0.48

| Transport (per km) | | Household (per unit) | | Food (per day) | | Waste (per kg) | |
|---|---|---|---|---|---|---|---|
| Petrol car | 0.171 | LPG | 3.0/kg | Vegan | 3.0 | Landfill | 0.58 |
| Diesel car | 0.168 | Nat. gas | 2.0/m³ | Vegetarian | 3.8 | Recycled | 0.15 |
| Motorcycle | 0.088 | Firewood | 1.6/kg | Pescatarian | 4.6 | Food waste | 0.6 |
| Bus | 0.089 | | | Moderate meat | 5.8 | | |
| Train | 0.021 | | | High meat | 7.5 | | |
| Taxi/Auto | 0.171/0.113 | | | | | | |
| Flight | 0.25/km | | | | | | |

Weekly inputs are converted at 4.345 weeks/month; diets at 30.44 days/month.
Factors are documented approximations from commonly published lifecycle figures — guidance, not certified measurement.

## Design decisions (not specified in the brief)

1. **Leaderboard ranking** = % reduction vs *your own first logged month*, so members who
   started at different footprints compete fairly. Members with one month show "baseline".
2. **One snapshot per month** — saving again in the same month updates it (keeps trends clean).
3. **Units are metric** (km, kg, kWh, m³) in all regions.
4. **Goals**: two types — absolute monthly target (kg CO₂e/mo) or %-reduction vs baseline,
   optional deadline; status is computed from progress vs. time remaining.
5. **What-if** starts from your latest saved log; shifted car/taxi km are reallocated to bus.
6. Passwords are hashed with PBKDF2-HMAC-SHA256 (200k iterations) + per-user salt.
7. **Blank saves are rejected**: the default "moderate" diet alone would otherwise
   create a misleading ~177 kg data point — log an activity or pick your diet type.
8. The **goal button on the what-if page** stays available whenever the scenario is
   below your *baseline* (not merely below current), since goals measure vs baseline.
