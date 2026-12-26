"""EcoTrack audit round-2 suite: deeper auth/leaderboard/goal-math/PDF edges.

Runs against localhost:8000 with its own users (independent of other suites).
Note: POST /api/footprint pins saves to the server's current month, so
multi-month data is seeded directly through SQLite (real em.calculate totals).
Stdlib only.
"""

import http.cookiejar
import json
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path

import emission as em  # real calculator for consistent seeded totals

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

    def req(self, method, path, body=None, extra_headers=None):
        data = json.dumps(body).encode() if body is not None else None
        headers = dict(extra_headers or {})
        if data:
            headers["Content-Type"] = "application/json"
        r = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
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


def reg(username, password="secret1", display=None):
    c = Client()
    s, p = c.req("POST", "/api/auth/register",
                 {"username": username, "password": password, "display_name": display})
    assert s == 200, f"register {username} failed: {s} {p}"
    return c


def save(c, elec=0, diet="moderate", rec=0):
    """API save (server pins it to the current month)."""
    body = {
        "region": "IN",
        "transport": {"car_petrol_km": 0, "bus_km": 0, "flight_km": 0},
        "electricity_kwh": elec,
        "household": {"lpg_kg": 0, "gas_m3": 0, "firewood_kg": 0},
        "food": {"diet": diet, "food_waste_kg": 0},
        "waste": {"kg_week": 0, "recycling_pct": rec},
    }
    return c.req("POST", "/api/footprint", body)


def seed_months(username, rows):
    """Insert historical snapshots directly (API only saves the current month).
    rows: list of (month, inputs-dict). Totals come from the real calculator."""
    conn = sqlite3.connect(DB)
    try:
        uid = conn.execute("SELECT id FROM users WHERE username=?", (username,)).fetchone()[0]
        for month, inputs in rows:
            calc = em.calculate(inputs)
            conn.execute(
                "INSERT INTO snapshots (user_id, month, created_at, region, inputs_json,"
                " total, breakdown_json) VALUES (?,?,?,?,?,?,?)",
                (uid, month, month + "-01T00:00:00+00:00", inputs.get("region", "IN"),
                 json.dumps(inputs), calc["total"],
                 json.dumps({"categories": calc["categories"], "items": calc["items"]})),
            )
        conn.commit()
    finally:
        conn.close()


def db_exec(sql, args=()):
    conn = sqlite3.connect(DB)
    try:
        cur = conn.execute(sql, args)
        conn.commit()
        return cur.fetchall()
    finally:
        conn.close()


def elec_inputs(kwh):
    return {"region": "IN", "transport": {}, "electricity_kwh": kwh,
            "household": {}, "food": {"diet": "moderate", "food_waste_kg": 0},
            "waste": {"kg_week": 0, "recycling_pct": 0}}


# ================================================================= 1. auth edges
print("== auth edges ==")

# no user enumeration: wrong password and unknown user must return identical errors
c1 = reg("r2_sam")
s_a, p_a = c1.req("POST", "/api/auth/login", {"username": "r2_sam", "password": "WRONGPASS"})
c_nouser = Client()
s_b, p_b = c_nouser.req("POST", "/api/auth/login",
                        {"username": "r2_ghost_user", "password": "WRONGPASS"})
check("wrong-password and unknown-user return same status",
      s_a == 400 and s_b == 400, f"{s_a} {s_b}")
check("wrong-password and identical detail (no user enumeration)",
      detail_of(p_a) == detail_of(p_b) and "Invalid" in detail_of(p_a),
      f"{detail_of(p_a)!r} vs {detail_of(p_b)!r}")

# register auto-logs in via cookie
s, p = c1.req("GET", "/api/auth/me")
check("register sets session cookie (auto-login)", s == 200 and p.get("username") == "r2_sam",
      f"{s} {p}")

# forged/unknown cookie rejected
s, p = Client().req("GET", "/api/auth/me", extra_headers={"Cookie": "ecotrack_session=forged-token"})
check("forged session cookie rejected", s == 401, f"{s} {p}")

# expired session rejected, re-login issues a fresh one
rows = db_exec("SELECT token FROM sessions WHERE user_id = (SELECT id FROM users WHERE username='r2_sam')")
check("r2_sam session exists in db", len(rows) >= 1, f"{rows}")
db_exec("UPDATE sessions SET expires_at = '2000-01-01T00:00:00+00:00' "
        "WHERE user_id = (SELECT id FROM users WHERE username='r2_sam')")
s, p = c1.req("GET", "/api/auth/me")
check("expired session rejected with 401", s == 401, f"{s} {p}")
s, p = c1.req("POST", "/api/auth/login", {"username": "r2_sam", "password": "secret1"})
check("re-login after expiry works", s == 200, f"{s} {p}")

# ================================================================= 2. leaderboard ordering
print("== leaderboard ordering ==")

# tie on reduction% -> lower current total ranks first (deterministic ties)
reg("r2_tieA")
reg("r2_tieB")
seed_months("r2_tieA", [("2026-10", elec_inputs(1160)), ("2026-11", elec_inputs(1040))])
seed_months("r2_tieB", [("2026-10", elec_inputs(500)), ("2026-11", elec_inputs(450))])
# force EXACT 10% for both so the tie-break is exercised
db_exec("UPDATE snapshots SET total = 1000 WHERE user_id = (SELECT id FROM users WHERE username='r2_tieA') AND month='2026-10'")
db_exec("UPDATE snapshots SET total = 900  WHERE user_id = (SELECT id FROM users WHERE username='r2_tieA') AND month='2026-11'")
db_exec("UPDATE snapshots SET total = 500  WHERE user_id = (SELECT id FROM users WHERE username='r2_tieB') AND month='2026-10'")
db_exec("UPDATE snapshots SET total = 450  WHERE user_id = (SELECT id FROM users WHERE username='r2_tieB') AND month='2026-11'")

c_viewer = reg("r2_viewer")
s, board = c_viewer.req("GET", "/api/leaderboard")
entries = board["entries"]
by_name = {e["username"]: e for e in entries}
check("tie users both ranked", "r2_tieA" in by_name and "r2_tieB" in by_name, str(list(by_name)))
if "r2_tieA" in by_name and "r2_tieB" in by_name:
    check("tie reduction equal (both 10%)",
          by_name["r2_tieA"]["reduction"] == 10.0 and by_name["r2_tieB"]["reduction"] == 10.0,
          f"{by_name['r2_tieA']['reduction']} / {by_name['r2_tieB']['reduction']}")
    check("tie broken by lower total first (r2_tieB 450kg above r2_tieA 900kg)",
          by_name["r2_tieB"]["rank"] < by_name["r2_tieA"]["rank"],
          f"B rank {by_name['r2_tieB']['rank']} vs A rank {by_name['r2_tieA']['rank']}")

# 100% reduction (latest total forced to 0 via direct db) must rank first overall
reg("r2_pct100")
seed_months("r2_pct100", [("2026-10", elec_inputs(800)), ("2026-11", elec_inputs(400))])
db_exec("UPDATE snapshots SET total = 0 WHERE user_id = (SELECT id FROM users WHERE username='r2_pct100') AND month='2026-11'")
s, board = c_viewer.req("GET", "/api/leaderboard")
entries = board["entries"]
check("100% reducer is rank #1 overall",
      entries and entries[0]["username"] == "r2_pct100" and entries[0]["reduction"] == 100.0,
      f"first={entries[0] if entries else None}")

# single-month user shows baseline pill data (reduction null), listed after reducers
c1m = reg("r2_onemonth")
s, p = save(c1m, elec=600)
check("one-month API save ok", s == 200, f"{s} {p}")
s, board = c_viewer.req("GET", "/api/leaderboard")
by_name = {e["username"]: e for e in board["entries"]}
check("one-month user listed with reduction null",
      "r2_onemonth" in by_name and by_name["r2_onemonth"]["reduction"] is None,
      str(by_name.get("r2_onemonth")))
if "r2_onemonth" in by_name and "r2_pct100" in by_name:
    check("reducers rank above baseline-only users",
          by_name["r2_pct100"]["rank"] < by_name["r2_onemonth"]["rank"],
          f"{by_name['r2_pct100']['rank']} vs {by_name['r2_onemonth']['rank']}")

# ================================================================= 3. goal pace math
print("== goal pace math ==")

# 3 snapshots Sep->Nov 2026 (real calculator totals); now is Dec 2026,
# deadline 2027-02 -> expected fraction = (now-start)/(end-start+1) = 3/6 = 0.5
reg("r2_pace")
seed_months("r2_pace", [
    ("2026-09", elec_inputs(1159)),
    ("2026-10", elec_inputs(1088)),
    ("2026-11", elec_inputs(1018)),
])
cPace = Client()
s, p = cPace.req("POST", "/api/auth/login", {"username": "r2_pace", "password": "secret1"})
check("r2_pace login", s == 200, f"{s} {p}")

s, hist = cPace.req("GET", "/api/footprint/history")
months = [h["month"] for h in hist]
check("history ascending with 3 months", months == sorted(months) and len(months) == 3, str(months))
t1, t3 = hist[0]["total"], hist[-1]["total"]
red = (t1 - t3) / t1 * 100
check("pace seed produces ~10% reduction", 8.0 <= red <= 12.0, f"t1={t1} t3={t3} red={red:.2f}%")

s, g50 = cPace.req("POST", "/api/goals",
                    {"gtype": "reduction", "target": 50, "deadline": "2027-02"})
s, g20 = cPace.req("POST", "/api/goals",
                    {"gtype": "reduction", "target": 20, "deadline": "2027-02"})
s, gtot = cPace.req("POST", "/api/goals",
                    {"gtype": "total", "target": 950, "deadline": "2027-02"})
check("goals created", s == 200 and g50 and g20 and gtot, f"{g50} {g20} {gtot}")

# reduction ~10%: goal50 progress ~0.20 (< 0.35 -> behind)
#                goal20 progress ~0.50 (>= 0.35 -> on_track)
check("lagging goal (20% of 50% target done) marked behind",
      g50["status"] == "behind" and abs(g50["progress"] - red / 50) < 0.02,
      f"status={g50['status']} progress={g50['progress']} red={red:.2f}")
check("on-pace goal marked on_track",
      g20["status"] == "on_track" and abs(g20["progress"] - red / 20) < 0.02,
      f"status={g20['status']} progress={g20['progress']} red={red:.2f}")
check("total goal already met marked achieved",
      gtot["status"] == "achieved" and gtot["progress"] == 1.0,
      f"status={gtot['status']} progress={gtot['progress']}")

# minimum legal reduction goal accepted with sane status
s, gmin = cPace.req("POST", "/api/goals", {"gtype": "reduction", "target": 1})
check("1% reduction goal accepted",
      s == 200 and gmin["status"] in ("on_track", "behind", "achieved"), f"{s} {gmin}")

# ================================================================= 4. badges rounding
print("== badges rounding ==")

cR = reg("r2_recy")
s, p = save(cR, elec=300, rec=69)
check("69% recycling save ok", s == 200, f"{s} {p}")
s, b = cR.req("GET", "/api/badges")
hero = next(x for x in b["badges"] if x["id"] == "recycling_hero")
check("69% recycling: hero locked", not hero["earned"], f"{hero}")
check("69% recycling: progress shows 69 (floor, not rounded 70)",
      hero["current"] == 69, f"current={hero['current']}")
check("69% recycling: bar not full (69 < 70)",
      hero["progress"] is not None and hero["progress"] < 1.0, f"{hero['progress']}")

# ================================================================= 5. unicode display name + PDF
print("== unicode display name / PDF ==")

cU = reg("r2_uni", display="<b>Ünï</b>火 name")
s, p = save(cU, diet="vegan")
check("unicode/xss display-name user can save", s == 200, f"{s} {p}")
s, rep = cU.req("GET", "/api/report")
check("report renders with unicode display name",
      s == 200 and rep["user"]["display_name"] == "<b>Ünï</b>火 name",
      f"{s} {rep.get('user') if isinstance(rep, dict) else rep}")
s, pdf = cU.req("GET", "/api/report/pdf")
check("pdf generates for unicode display name",
      s == 200 and isinstance(pdf, bytes) and pdf[:4] == b"%PDF" and len(pdf) > 1500,
      f"{s} len={len(pdf) if isinstance(pdf, bytes) else 'n/a'}")

# PDF carries a page number on page 1 (footer now on every page).
# Content streams are deflate-compressed, so decompress before searching.
if s == 200 and isinstance(pdf, bytes):
    import re as _re
    import zlib as _zlib
    text_parts = []
    for m in _re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf, _re.S):
        try:
            text_parts.append(_zlib.decompress(m.group(1)))
        except Exception:
            pass
    joined = b" ".join(text_parts)
    check("pdf contains page-number footer", b"page 1" in joined, "footer text missing")

# ================================================================= 6. recommendations sanity
print("== recommendations ==")

s, recs = cPace.req("GET", "/api/recommendations")
check("recommendations returned for heavy-electricity user", s == 200 and len(recs) >= 3,
      f"{s} n={len(recs) if isinstance(recs, list) else recs}")
if isinstance(recs, list) and recs:
    check("all savings non-negative and capped at 7",
          all(r["saving_kg"] >= 0 for r in recs) and len(recs) <= 7,
          str([(r["title"][:30], r["saving_kg"]) for r in recs]))
    check("every recommendation has title+detail+icon",
          all(r.get("title") and r.get("detail") and r.get("icon") for r in recs), "")

# ================================================================= summary
print()
if FAIL:
    print(f"ROUND2: {PASS} passed, {len(FAIL)} FAILED")
    for f in FAIL:
        print("  FAIL:", f)
    sys.exit(1)
print(f"ROUND2: all {PASS} checks passed")
