"""EcoTrack backend edge-case test suite (stdlib only, runs against localhost:8000)."""

import http.cookiejar
import json
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://localhost:8000"
DB = str(Path(__file__).resolve().parent / "ecotrack.db")
PASS, FAIL = 0, []


def check(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(f"{name} :: {detail}")


class Client:
    def __init__(self):
        self.cj = http.cookiejar.CookieJar()
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cj))

    def req(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(
            BASE + path, data=data, method=method,
            headers={"Content-Type": "application/json"} if data else {},
        )
        try:
            resp = self.op.open(r, timeout=15)
            raw = resp.read()
        except urllib.error.HTTPError as e:
            raw = e.read()
            return e.code, self._decode(raw)
        return resp.status, self._decode(raw)

    @staticmethod
    def _decode(raw):
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return raw  # HTML, PDF, etc.


def detail_of(payload):
    if isinstance(payload, dict):
        d = payload.get("detail")
        if isinstance(d, list):
            return "; ".join(str(x) for x in d)
        return str(d)
    return str(payload)


c = Client()

# ---------------------------------------------------------------- auth
s, p = c.req("POST", "/api/auth/register", {"username": "ab", "password": "secret1"})
check("register short username rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/auth/register",
             {"username": "has space", "password": "secret1"})
check("register username with space rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/auth/register",
             {"username": "héllo123", "password": "secret1"})
check("register unicode username rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/auth/register", {"username": "edgeuser", "password": "12345"})
check("register 5-char password rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/auth/register", {"username": "edgeuser", "password": "secret1"})
check("register valid user", s == 200, f"{s} {p}")
s, p = c.req("POST", "/api/auth/register", {"username": "edgeuser", "password": "secret1"})
check("duplicate register rejected", s == 400, f"{s} {p}")

s, p = c.req("POST", "/api/auth/login", {"username": "EDGEUSER", "password": "secret1"})
check("case-insensitive login", s == 200, f"{s} {p}")
s, p = c.req("POST", "/api/auth/login", {"username": "edgeuser", "password": "wrong!!"})
check("wrong password rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/auth/login", {"username": "ghost99", "password": "secret1"})
check("unknown user rejected", s == 400, f"{s} {p}")
s, p = c.req("GET", "/api/auth/me")
check("me with session", s == 200 and p["username"] == "edgeuser", f"{s} {p}")

anon = Client()
s, p = anon.req("GET", "/api/leaderboard")
check("leaderboard requires auth", s == 401, f"{s}")
s, p = anon.req("POST", "/api/calculate", {"region": "IN"})
check("calculate requires auth", s == 401, f"{s}")
s, p = anon.req("GET", "/api/report")
check("report requires auth", s == 401, f"{s}")
s, p = anon.req("POST", "/api/footprint", {})
check("save requires auth", s == 401, f"{s}")
s, p = anon.req("GET", "/api/badges")
check("badges requires auth", s == 401, f"{s}")

# ---------------------------------------------------------------- pre-data state
s, p = c.req("GET", "/api/footprint/latest")
check("latest null before save", p is None, f"{p}")
s, p = c.req("GET", "/api/footprint/history")
check("history empty before save", p == [], f"{p}")
s, p = c.req("GET", "/api/recommendations")
check("recommendations empty before save", p == [], f"{p}")
s, p = c.req("GET", "/api/goals")
check("goals empty before save", p == [], f"{p}")
s, p = c.req("GET", "/api/report")
check("report 400 before save", s == 400 and "footprint" in detail_of(p).lower(), f"{s} {p}")
s, p = c.req("GET", "/api/report/pdf")
check("pdf 400 before save", s == 400, f"{s}")
s, p = c.req("GET", "/api/badges")
check("13 badges exist", p["total"] == 13 and p["earned"] == 0, f"{p}")
s, p = c.req("GET", "/api/leaderboard")
check("leaderboard empty before any save", p["entries"] == [], f"{p}")

# ---------------------------------------------------------------- calculation edge cases
base_body = {
    "region": "IN",
    "transport": {"car_petrol_km": 100, "bus_km": 20, "flight_km": 500},
    "electricity_kwh": 500,
    "household": {"lpg_kg": 10},
    "food": {"diet": "moderate", "food_waste_kg": 2},
    "waste": {"kg_week": 15, "recycling_pct": 40},
}
s, p = c.req("POST", "/api/calculate", base_body)
check("baseline calculate ok", s == 200 and p["total"] > 0, f"{s} {p}")
base_total = p["total"]

s, p = c.req("POST", "/api/calculate", {**base_body, "region": "MARS"})
check("unknown region falls back to IN", s == 200 and p["region"] == "IN"
      and abs(p["total"] - base_total) < 0.01, f"{s} {p['region'] if isinstance(p, dict) else p}")

s, p = c.req("POST", "/api/calculate", {**base_body, "region": "US"})
check("US region changes electricity factor",
      s == 200 and abs(p["categories"]["electricity"] - 500 * 0.37) < 0.5, f"{p}")

neg = {
    **base_body,
    "transport": {"car_petrol_km": -50, "bus_km": -10},
    "electricity_kwh": -300,
    "household": {"lpg_kg": -5},
    "waste": {"kg_week": 15, "recycling_pct": 150},
}
s, p = c.req("POST", "/api/calculate", neg)
check("negative inputs clamped to 0",
      s == 200 and p["categories"]["transport"] == 0
      and p["categories"]["electricity"] == 0 and p["categories"]["household"] == 0,
      f"{p}")
check("recycling clamped to 100", s == 200 and abs(p["categories"]["waste"] - 15 * 4.345 * 0.15) < 0.5,
      f"{p['categories']['waste'] if isinstance(p, dict) else p}")

s, p = c.req("POST", "/api/calculate",
             {**base_body, "food": {"diet": "carnivore_diet", "food_waste_kg": 1}})
check("invalid diet falls back to moderate",
      s == 200 and abs(p["categories"]["food"] - 5.8 * 30.44 - 1 * 4.345 * 0.6) < 0.5, f"{p}")

s, p = c.req("POST", "/api/calculate",
             {**base_body, "transport": {"car_petrol_km": "abc", "bus_km": None}})
check("garbage transport values tolerated",
      s == 200 and isinstance(p, dict) and p["total"] > 0, f"{s} {p}")

s, p = c.req("POST", "/api/calculate",
             {**base_body, "transport": {"nonsense_km": 999}})
check("unknown transport keys dropped safely", s == 200 and p["total"] > 0, f"{s} {p}")

# ---------------------------------------------------------------- save rules
blank = {"region": "IN", "transport": {}, "electricity_kwh": 0,
         "household": {}, "food": {"diet": "moderate", "food_waste_kg": 0},
         "waste": {"kg_week": 0, "recycling_pct": 0}}
s, p = c.req("POST", "/api/footprint", blank)
check("blank-form save rejected", s == 400, f"{s} {p}")

diet_only = {**blank, "food": {"diet": "vegan", "food_waste_kg": 0}}
s, p = c.req("POST", "/api/footprint", diet_only)
check("explicit diet-only save allowed", s == 200 and abs(p["total"] - 3.0 * 30.44) < 0.5,
      f"{s} {p}")

s, p = c.req("POST", "/api/footprint", base_body)
check("normal save ok", s == 200 and p["month"].count("-") == 1, f"{s} {p}")
s, p = c.req("POST", "/api/footprint", {**base_body, "electricity_kwh": 400})
check("same-month re-save upserts", s == 200, f"{s} {p}")
s, p = c.req("GET", "/api/footprint/history")
check("history still one month after upsert", len(p) == 1 and p[0]["total"] != base_total,
      f"{p}")
s, p = c.req("GET", "/api/footprint/latest")
check("latest reflects update", abs(p["inputs"]["electricity_kwh"] - 400) < 0.01, f"{p}")
check("stored inputs sanitized (no negative keys possible)",
      p["inputs"]["waste"]["recycling_pct"] <= 100, f"{p['inputs']['waste']}")

# XSS payload in display name (backend stores raw; frontend must escape)
xss = Client()
s, p = xss.req("POST", "/api/auth/register",
               {"username": "xssuser", "password": "secret1",
                "display_name": "<img src=x onerror=alert(1)>"})
check("XSS display name accepted (raw) & truncated", s == 200 and len(p["display_name"]) <= 40,
      f"{s} {p}")

# ---------------------------------------------------------------- goals
s, p = c.req("POST", "/api/goals", {"gtype": "bogus", "target": 10})
check("invalid goal type rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/goals", {"gtype": "total", "target": 0})
check("zero total goal rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/goals", {"gtype": "total", "target": -100})
check("negative total goal rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/goals", {"gtype": "reduction", "target": 150})
check("reduction >99 rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/goals", {"gtype": "reduction", "target": 99.5})
check("reduction 99.5 rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/goals", {"gtype": "reduction", "target": 99})
check("reduction 99 accepted", s == 200, f"{s} {p}")
s, p = c.req("POST", "/api/goals", {"gtype": "total", "target": 800, "deadline": "not-a-date"})
check("malformed deadline rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/goals", {"gtype": "total", "target": 800, "deadline": "2026-13"})
check("month 13 deadline rejected", s == 400, f"{s} {p}")
s, p = c.req("POST", "/api/goals", {"gtype": "total", "target": 800, "deadline": "2027-06"})
check("valid deadline accepted", s == 200 and p["deadline"] == "2027-06", f"{s} {p}")
goal_id = p["id"]
s, p2 = c.req("POST", "/api/goals", {"gtype": "reduction", "target": 20, "deadline": "2026-11"})
check("past-deadline goal created", s == 200, f"{s} {p2}")
# deadline already passed & progress 0 -> behind (expected 100%, actual 0%)
check("past-deadline lagging goal marked behind", p2["status"] == "behind", f"{p2}")

other = Client()
other.req("POST", "/api/auth/register", {"username": "otherguy", "password": "secret1"})
s, p = other.req("DELETE", f"/api/goals/{goal_id}")
check("cannot delete another user's goal", s == 404, f"{s} {p}")
s, p = c.req("DELETE", f"/api/goals/{goal_id}")
check("own goal deleted", s == 200, f"{s} {p}")

# ---------------------------------------------------------------- logout invalidates session
s, p = c.req("POST", "/api/auth/logout")
check("logout ok", s == 200, f"{s}")
s, p = c.req("GET", "/api/auth/me")
check("session dead after logout", s == 401, f"{s} {p}")
s, p = c.req("POST", "/api/auth/login", {"username": "edgeuser", "password": "secret1"})
check("re-login works", s == 200, f"{s} {p}")

# ---------------------------------------------------------------- static files
s, p = c.req("GET", "/")
check("index served", s == 200 and b"EcoTrack" in (p if isinstance(p, bytes) else b""), f"{s}")
for f in ("app.js", "charts.js", "styles.css"):
    s, _ = c.req("GET", f"/{f}")
    check(f"{f} served", s == 200, f"{s}")
s, _ = c.req("GET", "/does-not-exist.html")
check("missing static 404", s == 404, f"{s}")
s, _ = c.req("GET", "/api/does-not-exist")
check("unknown api 404", s == 404, f"{s}")
s, _ = c.req("GET", "/api/regions")
check("regions list", s == 200, f"{s}")

# ================================================================ SEED multi-month data
conn = sqlite3.connect(DB)
cur = conn.cursor()
uid = cur.execute("SELECT id FROM users WHERE username='edgeuser'").fetchone()[0]
cur.execute("DELETE FROM snapshots WHERE user_id=?", (uid,))
cur.execute("DELETE FROM goals WHERE user_id=?", (uid,))
rows = [
    ("2026-10", "IN", {"region": "IN", "transport": {"car_petrol_km": 100}, "electricity_kwh": 700,
                       "household": {"lpg_kg": 12}, "food": {"diet": "high_meat", "food_waste_kg": 3},
                       "waste": {"kg_week": 25, "recycling_pct": 10}}),
    ("2026-11", "IN", {"region": "IN", "transport": {"car_petrol_km": 80}, "electricity_kwh": 600,
                       "household": {"lpg_kg": 11}, "food": {"diet": "moderate", "food_waste_kg": 2},
                       "waste": {"kg_week": 22, "recycling_pct": 30}}),
    ("2026-12", "IN", {"region": "IN", "transport": {"car_petrol_km": 90, "bus_km": 60},
                       "electricity_kwh": 650, "household": {"lpg_kg": 11},
                       "food": {"diet": "moderate", "food_waste_kg": 2},
                       "waste": {"kg_week": 24, "recycling_pct": 70}}),
]
import emission as em  # noqa: E402  (reuse real calculator for breakdowns)
totals = []
for month, region, inputs in rows:
    calc = em.calculate(inputs)
    # totals MUST equal the real calculation, otherwise what-if (stored total vs
    # fresh recalc) reports phantom diffs even with no changes applied
    totals.append(calc["total"])
    cur.execute(
        "INSERT INTO snapshots (user_id, month, created_at, region, inputs_json, total, breakdown_json)"
        " VALUES (?,?,?,?,?,?,?)",
        (uid, month, month + "-01T00:00:00+00:00", region, json.dumps(inputs), calc["total"],
         json.dumps({"categories": calc["categories"], "items": calc["items"]})),
    )
conn.commit()
conn.close()
t0, t1, t2 = totals
red = round((t0 - t2) / t0 * 100, 1)
check("seed reduction lands in [5,15)", 5 <= red < 15, f"red={red} totals={totals}")

# ---------------------------------------------------------------- post-seed API checks
s, p = c.req("GET", "/api/footprint/history")
check("history has 3 ordered months", [h["month"] for h in p] == ["2026-10", "2026-11", "2026-12"], f"{p}")
s, p = c.req("GET", "/api/footprint/latest")
check("latest is 2026-12 with real total", p["month"] == "2026-12" and p["total"] == t2, f"{p}")
# stored total must match a fresh recalculation of stored inputs (what-if consistency)
s, p = c.req("GET", "/api/footprint/latest")
fresh = c.req("POST", "/api/calculate", p["inputs"])[1]
check("stored total == fresh recalc (what-if consistency)",
      abs(fresh["total"] - p["total"]) < 0.1, f"{fresh['total']} vs {p['total']}")

s, p = c.req("GET", "/api/badges")
earned = {b["id"] for b in p["badges"] if b["earned"]}
check("monthly_monitor earned (3 months)", "monthly_monitor" in earned, f"{earned}")
check("green_starter earned (>=5% cut)", "green_starter" in earned, f"{earned}")
check("eco_warrior NOT earned (<15%)", "eco_warrior" not in earned, f"{earned} red={red}")
check("climate_champion NOT earned (<25%)", "climate_champion" not in earned, f"{earned}")
check("recycling_hero earned (70%)", "recycling_hero" in earned, f"{earned}")
check("plant_power NOT earned (moderate diet)", "plant_power" not in earned, f"{earned}")
check("light_footer NOT earned (>500)", "light_footer" not in earned, f"{earned}")
mm = next(b for b in p["badges"] if b["id"] == "monthly_monitor")
check("monthly_monitor progress 3/3", mm["progress"] == 1.0, f"{mm}")

behind_target = int(red) + 6
s, p = c.req("POST", "/api/goals", {"gtype": "reduction", "target": behind_target, "deadline": "2026-11"})
check("goal: actual vs higher target + past deadline -> behind",
      s == 200 and p["status"] == "behind" and abs(p["current_value"] - red) < 0.1, f"{p}")
achieved_target = max(1, int(red) - 3)
s, p = c.req("POST", "/api/goals", {"gtype": "reduction", "target": achieved_target})
check("goal: actual vs lower target -> achieved",
      s == 200 and p["status"] == "achieved" and p["progress"] == 1.0, f"{p}")
s, p = c.req("POST", "/api/goals", {"gtype": "total", "target": round(t2) + 30, "deadline": "2027-06"})
check("goal: total target above current -> achieved", s == 200 and p["status"] == "achieved", f"{p}")

s, p = c.req("GET", "/api/leaderboard")
me = next(e for e in p["entries"] if e["username"] == "edgeuser")
check("leaderboard shows dynamic reduction, 3 months",
      me["reduction"] == red and me["months"] == 3 and me["rank"] >= 1, f"{me}")

s, p = c.req("GET", "/api/report")
check("report: 3-month trend", [t["month"] for t in p["trend"]] == ["2026-10", "2026-11", "2026-12"], f"{p['trend']}")
check("report: change matches reduction", p["summary"]["change_pct"] == red, f"{p['summary']} red={red}")
check("report: top category present", p["summary"]["top_category"] in
      ("Electricity", "Food", "Transport", "Household energy", "Waste"), f"{p['summary']}")
check("report: recommendations present", len(p["recommendations"]) > 0, f"{len(p.get('recommendations', []))}")
check("report: potential reduction > 0", p["potential_reduction"] > 0, f"{p['potential_reduction']}")
check("report: goals included", len(p["goals"]) >= 3, f"{len(p['goals'])}")

# diet-only user: recommendations may be sparse but report must still render
veg = Client()
veg.req("POST", "/api/auth/register", {"username": "dietonly", "password": "secret1"})
s, p = veg.req("POST", "/api/footprint",
               {"region": "IN", "food": {"diet": "vegan"}})
check("diet-only vegan save works", s == 200, f"{s} {p}")
s, p = veg.req("GET", "/api/report")
check("diet-only report renders", s == 200 and len(p["recommendations"]) >= 1, f"{s} {p}")
s, p = veg.req("GET", "/api/report/pdf")
check("diet-only pdf generates", s == 200 and isinstance(p, bytes) and p[:4] == b"%PDF",
      f"{s} {type(p)} {p[:30] if isinstance(p, bytes) else p}")

# ---------------------------------------------------------------- verdict
print(f"\n{PASS} passed, {len(FAIL)} failed")
for f in FAIL:
    print("  FAIL:", f)
sys.exit(1 if FAIL else 0)
