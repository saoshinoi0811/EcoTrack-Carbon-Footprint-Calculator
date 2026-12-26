"""EcoTrack — Carbon Footprint Calculator. FastAPI backend."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import database as db
import emission as em

app = FastAPI(title="EcoTrack API", version="1.0.0")
db.init_db()

COOKIE = "ecotrack_session"
BASE_DIR = Path(__file__).resolve().parent

# =================================================================== helpers


def current_user(request: Request):
    return db.get_user_by_session(request.cookies.get(COOKIE))


def require_user(request: Request):
    user = current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not signed in")
    return user


def public_user(user):
    return {
        "username": user["username"],
        "display_name": user["display_name"],
        "member_since": user["created_at"][:10],
    }


def month_index(month: str):
    year, mon = month.split("-")
    return int(year) * 12 + int(mon)


def current_month():
    return datetime.now(timezone.utc).strftime("%Y-%m")


def goal_progress(goal, snapshots):
    """Compute live progress + status for one goal given ordered snapshots."""
    out = {
        "id": goal["id"],
        "gtype": goal["gtype"],
        "target": goal["target"],
        "deadline": goal.get("deadline"),
        "created_at": goal["created_at"],
        "progress": 0.0,
        "status": "on_track",
        "detail": "Waiting for your first footprint entry",
        "current_value": None,
        "target_text": "",
    }
    if goal["gtype"] == "total":
        out["target_text"] = f"{goal['target']:.0f} kg CO2e / month"
    else:
        out["target_text"] = f"−{goal['target']:.0f}% vs baseline"

    if not snapshots:
        return out

    base = snapshots[0]["total"]
    cur = snapshots[-1]["total"]

    if goal["gtype"] == "total":
        target = goal["target"]
        denom = base - target
        progress = 1.0 if cur <= target else (max(0.0, (base - cur) / denom) if denom > 0 else 0.0)
        achieved = cur <= target
        out["current_value"] = round(cur, 1)
        out["detail"] = f"Now {cur:.0f} kg/month → target {target:.0f} kg/month"
    else:
        target = max(1.0, goal["target"])
        reduction = (base - cur) / base * 100 if base > 0 else 0.0
        progress = max(0.0, min(1.0, reduction / target))
        achieved = reduction >= target
        out["current_value"] = round(reduction, 1)
        out["detail"] = f"Achieved −{reduction:.1f}% vs baseline (target −{target:.0f}%)"

    out["progress"] = round(progress, 4)

    expected = None
    if goal.get("deadline") and snapshots:
        try:
            start = month_index(snapshots[0]["month"])
            end = month_index(goal["deadline"])
            now = month_index(current_month())
            if end < now:
                # deadline month is over — full progress was expected by now
                expected = 1.0
            else:
                # include the deadline month itself as the final interval,
                # so the goal only flips to "behind" after the month passes
                span = max(1, end - start + 1)
                expected = min(1.0, max(0.0, (now - start) / span))
        except (ValueError, IndexError):
            expected = None

    if achieved:
        out["status"] = "achieved"
    elif expected is not None and progress < expected - 0.15:
        out["status"] = "behind"
    elif progress <= 0 and cur > base:
        out["status"] = "behind"
    else:
        out["status"] = "on_track"
    return out


BADGES = [
    {"id": "first_steps",     "name": "First Steps",        "desc": "Log your first carbon footprint",                      "icon": "🌱"},
    {"id": "monthly_monitor", "name": "Monthly Monitor",    "desc": "Track your footprint for 3 months",                    "icon": "📅"},
    {"id": "half_year",       "name": "Half-Year Hero",     "desc": "Track your footprint for 6 months",                    "icon": "🗓️"},
    {"id": "green_starter",   "name": "Green Starter",      "desc": "Cut your footprint by 5%",                             "icon": "🌿"},
    {"id": "eco_warrior",     "name": "Eco Warrior",        "desc": "Cut your footprint by 15%",                            "icon": "⚔️"},
    {"id": "climate_champion","name": "Climate Champion",   "desc": "Cut your footprint by 25%",                            "icon": "🏆"},
    {"id": "goal_setter",     "name": "Goal Setter",        "desc": "Set your first sustainability goal",                   "icon": "🎯"},
    {"id": "goal_achiever",   "name": "Goal Getter",        "desc": "Achieve a sustainability goal",                        "icon": "✅"},
    {"id": "recycling_hero",  "name": "Recycling Hero",     "desc": "Recycle 70%+ of your household waste",                 "icon": "♻️"},
    {"id": "transit_pro",     "name": "Transit Pro",        "desc": "Make 60%+ of your weekly travel low-carbon",           "icon": "🚌"},
    {"id": "plant_power",     "name": "Plant Power",        "desc": "Follow a vegan or vegetarian diet",                    "icon": "🥗"},
    {"id": "light_footer",    "name": "Light Footer",       "desc": "Keep your footprint under 500 kg CO2e / month",        "icon": "🪶"},
    {"id": "top_ten",         "name": "Leaderboard Regular","desc": "Reach the community top 10",                           "icon": "🏅"},
]


def compute_badges(snapshots, goals, rank=None, board_size=0):
    n = len(snapshots)
    base = snapshots[0]["total"] if n else 0.0
    cur = snapshots[-1]["total"] if n else 0.0
    reduction = (base - cur) / base * 100 if n >= 2 and base > 0 else 0.0
    latest_inputs = json.loads(snapshots[-1]["inputs_json"]) if n else {}

    goals_with_progress = [goal_progress(g, snapshots) for g in goals]
    any_goal_achieved = any(g["status"] == "achieved" for g in goals_with_progress)

    tr = latest_inputs.get("transport") or {}
    def num(v):
        try:
            return max(0.0, float(v or 0))
        except (TypeError, ValueError):
            return 0.0
    low_km = num(tr.get("bus_km")) + num(tr.get("train_km")) + num(tr.get("cycling_km"))
    total_km = low_km + num(tr.get("car_petrol_km")) + num(tr.get("car_diesel_km")) + \
        num(tr.get("motorcycle_km")) + num(tr.get("taxi_km")) + num(tr.get("auto_km"))
    diet = (latest_inputs.get("food") or {}).get("diet", "moderate")
    recycling = num((latest_inputs.get("waste") or {}).get("recycling_pct"))

    def badge(bid, earned, current=None, target=None):
        template = next(b for b in BADGES if b["id"] == bid)
        progress = None
        if current is not None and target:
            progress = round(min(1.0, current / target), 3)
        return {**template, "earned": bool(earned), "progress": progress,
                "current": current, "target": target}

    return [
        badge("first_steps", n >= 1),
        badge("monthly_monitor", n >= 3, n, 3),
        badge("half_year", n >= 6, n, 6),
        badge("green_starter", reduction >= 5, round(reduction, 1), 5),
        badge("eco_warrior", reduction >= 15, round(reduction, 1), 15),
        badge("climate_champion", reduction >= 25, round(reduction, 1), 25),
        badge("goal_setter", len(goals) >= 1, len(goals), 1),
        badge("goal_achiever", any_goal_achieved),
        # floor (not round): a 69.6% rate must not render a full 70/70 bar while locked
        badge("recycling_hero", recycling >= 70, int(recycling), 70),
        badge("transit_pro", total_km >= 20 and low_km / total_km >= 0.6,
              round(low_km / total_km * 100) if total_km else 0, 60),
        badge("plant_power", diet in ("vegan", "vegetarian")),
        # "keep under X" badge: only show a progress bar once it's actually earned
        badge("light_footer", 0 < cur < 500,
              round(cur) if 0 < cur < 500 else None,
              500 if 0 < cur < 500 else None),
        badge("top_ten", rank is not None and rank <= 10 and board_size >= 10),
    ]


def leaderboard_data():
    rows = db.leaderboard_rows()
    entries = []
    for r in rows:
        snaps = db.get_snapshots(r["user_id"])
        if not snaps:
            continue
        base, cur = r["base_total"], r["current_total"]
        # a reduction needs two points to compare; single-month members show
        # "baseline" in the UI (matches the community/report copy)
        reduction = (base - cur) / base * 100 \
            if r["months"] >= 2 and base and base > 0 else None
        goals = db.get_goals(r["user_id"])
        badges = compute_badges(snaps, goals)
        entries.append({
            "user_id": r["user_id"],
            "username": r["username"],
            "display_name": r["display_name"],
            "total": round(cur, 1),
            "reduction": round(reduction, 1) if reduction is not None else None,
            "months": r["months"],
            "badges": sum(1 for b in badges if b["earned"]),
        })
    # rank by reduction desc, then by lower current total first for deterministic ties
    with_red = sorted([e for e in entries if e["reduction"] is not None],
                      key=lambda e: (-e["reduction"], e["total"]))
    without = sorted([e for e in entries if e["reduction"] is None],
                     key=lambda e: e["total"])
    ordered = with_red + without
    for i, e in enumerate(ordered, start=1):
        e["rank"] = i
    return ordered


def build_report_data(user):
    snapshots = db.get_snapshots(user["id"])
    if not snapshots:
        raise HTTPException(status_code=400, detail="Log a footprint first — then your report will be ready")
    latest = snapshots[-1]
    baseline = snapshots[0]
    inputs = json.loads(latest["inputs_json"])
    calc = em.calculate(inputs)
    recs = em.recommend(inputs, calc)

    total = calc["total"] or 1.0
    categories = sorted(
        [{"key": k, "label": em.CATEGORY_LABELS[k], "kg": v, "pct": round(v / total * 100, 1)}
         for k, v in calc["categories"].items()],
        key=lambda c: -c["kg"],
    )
    change = round((baseline["total"] - latest["total"]) / baseline["total"] * 100, 1) \
        if baseline["total"] > 0 else 0.0

    goals = [goal_progress(g, snapshots) for g in db.get_goals(user["id"])]
    board = leaderboard_data()
    rank = next((e["rank"] for e in board if e["user_id"] == user["id"]), None)
    badges = compute_badges(snapshots, db.get_goals(user["id"]), rank, len(board))

    return {
        "user": public_user(user),
        "generated_at": datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC"),
        "region": {"key": calc["region"], "label": em.REGIONS[calc["region"]]["label"]},
        "summary": {
            "total": calc["total"],
            "baseline": baseline["total"],
            "change_pct": change,
            "top_category": categories[0]["label"],
            "top_category_pct": categories[0]["pct"],
            "months_tracked": len(snapshots),
            "latest_month": latest["month"],
        },
        "categories": categories,
        "items": calc["items"][:6],
        "recommendations": recs,
        "potential_reduction": round(sum(r["saving_kg"] for r in recs), 1),
        "goals": goals,
        "badges": {
            "earned": sum(1 for b in badges if b["earned"]),
            "total": len(badges),
            "list": [b for b in badges if b["earned"]],
        },
        "trend": [{"month": s["month"], "total": s["total"]} for s in snapshots],
        "rank": rank,
        "board_size": len(board),
    }


# =================================================================== models

class RegisterIn(BaseModel):
    username: str
    password: str
    display_name: str | None = None


class LoginIn(BaseModel):
    username: str
    password: str


class FootprintIn(BaseModel):
    region: str = "IN"
    transport: dict = {}
    electricity_kwh: float = 0
    household: dict = {}
    food: dict = {}
    waste: dict = {}


class GoalIn(BaseModel):
    gtype: str
    target: float
    deadline: str | None = None


# =================================================================== auth

@app.post("/api/auth/register")
def register(body: RegisterIn, response: Response):
    username = body.username.strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", username):
        raise HTTPException(400, "Username must be 3–20 characters (letters, numbers, underscore)")
    if len(body.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    if db.get_user_by_username(username):
        raise HTTPException(400, "That username is already taken")
    display = (body.display_name or username).strip()[:40] or username
    user_id = db.create_user(username, display, body.password)
    token = db.create_session(user_id)
    response.set_cookie(COOKIE, token, max_age=30 * 86400, httponly=True, samesite="lax")
    return public_user(db.get_user_by_id(user_id))


@app.post("/api/auth/login")
def login(body: LoginIn, response: Response):
    user = db.get_user_by_username(body.username.strip())
    if not user or not db.verify_password(body.password, user["salt"], user["password_hash"]):
        raise HTTPException(400, "Invalid username or password")
    token = db.create_session(user["id"])
    response.set_cookie(COOKIE, token, max_age=30 * 86400, httponly=True, samesite="lax")
    return public_user(user)


@app.post("/api/auth/logout")
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token:
        db.delete_session(token)  # invalidate server-side, not just the cookie
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    user = require_user(request)
    return public_user(user)


# =================================================================== meta

@app.get("/api/regions")
def regions():
    return [{"key": k, "label": v["label"], "flag": v["flag"], "electricity": v["electricity"]}
            for k, v in em.REGIONS.items()]


# =================================================================== footprint

@app.post("/api/calculate")
def calculate(body: FootprintIn, request: Request):
    """Stateless calculation — powers the live preview and what-if scenarios."""
    require_user(request)
    inputs = em.sanitize(body.model_dump())
    calc = em.calculate(inputs)
    return {**calc, "recommendations": em.recommend(inputs, calc)}


@app.post("/api/footprint")
def save_footprint(body: FootprintIn, request: Request):
    """Calculate + persist this month's snapshot (one entry per month, upserted)."""
    user = require_user(request)
    inputs = em.sanitize(body.model_dump())
    calc = em.calculate(inputs)
    if calc["total"] <= 0:
        raise HTTPException(400, "Enter at least some activities before saving")
    # A fully blank form (only the default "moderate" diet) is not a real log —
    # require at least one explicit habit OR an explicitly chosen diet type.
    activity = (
        sum(inputs["transport"].values())
        + inputs["electricity_kwh"]
        + sum(inputs["household"].values())
        + inputs["food"]["food_waste_kg"]
        + inputs["waste"]["kg_week"]
    )
    if activity <= 0 and inputs["food"]["diet"] == "moderate":
        raise HTTPException(
            400,
            "Enter your habits first — log at least one activity, or choose your diet type",
        )
    month = current_month()
    db.upsert_snapshot(
        user["id"], month, inputs["region"],
        json.dumps(inputs), calc["total"], json.dumps({"categories": calc["categories"], "items": calc["items"]}),
    )
    return {
        "ok": True, "month": month, "total": calc["total"],
        "categories": calc["categories"], "items": calc["items"],
        "recommendations": em.recommend(inputs, calc),
    }


@app.get("/api/footprint/latest")
def latest_footprint(request: Request):
    user = require_user(request)
    snap = db.get_latest_snapshot(user["id"])
    if not snap:
        return None
    return {
        "month": snap["month"], "region": snap["region"],
        "inputs": json.loads(snap["inputs_json"]), "total": snap["total"],
        "breakdown": json.loads(snap["breakdown_json"]),
    }


@app.get("/api/footprint/history")
def footprint_history(request: Request):
    user = require_user(request)
    snaps = db.get_snapshots(user["id"])
    out = []
    for s in snaps:
        breakdown = json.loads(s["breakdown_json"])
        out.append({"month": s["month"], "total": s["total"], "categories": breakdown["categories"]})
    return out


@app.get("/api/recommendations")
def recommendations(request: Request):
    user = require_user(request)
    snap = db.get_latest_snapshot(user["id"])
    if not snap:
        return []
    inputs = json.loads(snap["inputs_json"])
    calc = em.calculate(inputs)
    return em.recommend(inputs, calc)


# =================================================================== goals

@app.get("/api/goals")
def list_goals(request: Request):
    user = require_user(request)
    snapshots = db.get_snapshots(user["id"])
    return [goal_progress(g, snapshots) for g in db.get_goals(user["id"])]


@app.post("/api/goals")
def create_goal(body: GoalIn, request: Request):
    user = require_user(request)
    if body.gtype not in ("total", "reduction"):
        raise HTTPException(400, "Goal type must be 'total' or 'reduction'")
    if body.gtype == "total" and body.target < 1:
        raise HTTPException(400, "Monthly target must be at least 1 kg CO2e")
    if body.gtype == "reduction" and not (1 <= body.target <= 99):
        raise HTTPException(400, "Reduction target must be between 1% and 99%")
    if body.deadline:
        try:
            year, mon = body.deadline.split("-")
            if not (1 <= int(mon) <= 12):
                raise ValueError
            month_index(body.deadline)
        except (ValueError, IndexError):
            raise HTTPException(400, "Deadline must be a valid month like 2026-06")
    goal_id = db.insert_goal(user["id"], body.gtype, body.target, body.deadline)
    snapshots = db.get_snapshots(user["id"])
    goal = next(g for g in db.get_goals(user["id"]) if g["id"] == goal_id)
    return goal_progress(goal, snapshots)


@app.delete("/api/goals/{goal_id}")
def remove_goal(goal_id: int, request: Request):
    user = require_user(request)
    if not db.delete_goal(user["id"], goal_id):
        raise HTTPException(404, "Goal not found")
    return {"ok": True}


# =================================================================== badges / leaderboard

@app.get("/api/badges")
def badges(request: Request):
    user = require_user(request)
    snapshots = db.get_snapshots(user["id"])
    goals = db.get_goals(user["id"])
    board = leaderboard_data()
    rank = next((e["rank"] for e in board if e["user_id"] == user["id"]), None)
    badges = compute_badges(snapshots, goals, rank, len(board))
    return {"badges": badges, "earned": sum(1 for b in badges if b["earned"]), "total": len(badges)}


@app.get("/api/leaderboard")
def leaderboard(request: Request):
    user = require_user(request)
    entries = leaderboard_data()
    my_rank = next((e["rank"] for e in entries if e["user_id"] == user["id"]), None)
    return {"entries": entries, "my_rank": my_rank, "me": user["username"]}


# =================================================================== report

@app.get("/api/report")
def report(request: Request):
    user = require_user(request)
    return build_report_data(user)


# ---------------------------------------------------------------- PDF export

def _latin(text):
    """Sanitize text for fpdf core fonts (latin-1)."""
    repl = {
        "₂": "2", "₃": "3", "−": "-", "–": "-", "—": "-", "→": "->",
        "’": "'", "‘": "'", "“": '"', "”": '"', "·": "-", "°": " deg",
        "…": "...", "×": "x", "≥": ">=", "≤": "<=",
    }
    for k, v in repl.items():
        text = text.replace(k, v)
    return text.encode("latin-1", "replace").decode("latin-1")


@app.get("/api/report/pdf")
def report_pdf(request: Request):
    from fpdf import FPDF

    class ReportPDF(FPDF):
        """FPDF with a footer on EVERY page (page numbers used to appear only on the last)."""
        footer_label = ""

        def footer(self):
            self.set_y(-12)
            self.set_text_color(148, 163, 184)
            self.set_font("Helvetica", "", 8)
            self.cell(0, 8, _latin(f"{self.footer_label} — page {self.page_no()}"),
                      align="C")

    user = require_user(request)
    data = build_report_data(user)

    pdf = ReportPDF(format="A4")
    pdf.footer_label = f"EcoTrack — ecotrack report for {user['username']}"
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    # ---- header band
    pdf.set_fill_color(13, 148, 116)
    pdf.rect(0, 0, 210, 26, style="F")
    pdf.set_text_color(255, 255, 255)
    pdf.set_xy(14, 6)
    pdf.set_font("Helvetica", "B", 19)
    pdf.cell(0, 9, _latin("EcoTrack  |  Sustainability Report"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_xy(14, 15)
    pdf.set_font("Helvetica", "", 9.5)
    pdf.cell(0, 6, _latin(
        f"Prepared for {data['user']['display_name']} ({data['user']['username']})   |   "
        f"{data['generated_at']}   |   Region: {data['region']['label']}"),
        new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    def section(title):
        pdf.set_fill_color(236, 253, 245)
        pdf.set_text_color(13, 148, 116)
        pdf.set_font("Helvetica", "B", 12.5)
        pdf.cell(0, 8, _latin(title), fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        pdf.set_text_color(30, 41, 59)

    s = data["summary"]

    # ---- at a glance
    section("Your footprint at a glance")
    pdf.set_font("Helvetica", "B", 22)
    pdf.set_text_color(15, 118, 90)
    pdf.cell(0, 11, _latin(f"{s['total']:,.0f} kg CO2e per month"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(71, 85, 105)
    pdf.set_font("Helvetica", "", 10)
    change = s["change_pct"]
    if abs(change) < 0.05:
        change_txt = "unchanged (baseline month)"
    else:
        change_txt = f"{abs(change):.1f}% {'down' if change > 0 else 'up'}"
    pdf.cell(0, 6, _latin(
        f"Baseline: {s['baseline']:,.0f} kg/month   |   Change vs baseline: "
        f"{change_txt}   |   Months tracked: {s['months_tracked']}"),
        new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, _latin(
        f"Largest category: {s['top_category']} ({s['top_category_pct']:.0f}% of your footprint)"),
        new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # ---- category breakdown with bars
    section("Category-wise emissions")
    max_kg = max(c["kg"] for c in data["categories"]) or 1
    pdf.set_font("Helvetica", "", 9.5)
    for c in data["categories"]:
        pdf.set_text_color(30, 41, 59)
        pdf.cell(52, 6.5, _latin(c["label"]), new_x="END")
        bar_w = 80 * (c["kg"] / max_kg)
        pdf.set_fill_color(16, 185, 129)
        pdf.rect(pdf.get_x() + 1, pdf.get_y() + 1.6, max(1.5, bar_w), 3.4, style="F")
        pdf.set_x(14 + 52 + 82)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.cell(30, 6.5, _latin(f"{c['kg']:,.0f} kg  ({c['pct']:.0f}%)"),
                 new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9.5)
    pdf.ln(3)

    # ---- top activities
    section("Highest-emitting activities")
    pdf.set_font("Helvetica", "", 9.5)
    for i, item in enumerate(data["items"], 1):
        pdf.cell(0, 6, _latin(f"{i}. {item['label']}  —  {item['kg']:,.0f} kg CO2e / month"),
                 new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # ---- recommendations
    section("Personalized recommendations")
    pdf.set_font("Helvetica", "", 9.5)
    for r in data["recommendations"]:
        icon = "" if r["saving_kg"] > 0 else "  (keep it up)"
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.multi_cell(0, 5.2, _latin(
            f"* {r['title']}"
            + (f"  —  potential saving {r['saving_kg']:,.0f} kg CO2e/month" if r["saving_kg"] > 0 else icon)),
            new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(71, 85, 105)
        pdf.multi_cell(0, 4.6, _latin("   " + r["detail"]), new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(30, 41, 59)
        pdf.ln(1)
    pdf.set_font("Helvetica", "B", 10)
    pdf.set_text_color(13, 148, 116)
    pdf.cell(0, 6, _latin(
        f"Combined potential reduction: {data['potential_reduction']:,.0f} kg CO2e per month "
        f"({data['potential_reduction'] / (s['total'] or 1) * 100:.0f}% of your footprint)"),
        new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(30, 41, 59)
    pdf.ln(3)

    # ---- goals
    section("Progress towards your sustainability goals")
    if data["goals"]:
        pdf.set_font("Helvetica", "", 9.5)
        for g in data["goals"]:
            status = {"achieved": "ACHIEVED", "on_track": "ON TRACK",
                      "behind": "BEHIND"}.get(g["status"], "ON TRACK")
            label = "Monthly target" if g["gtype"] == "total" else "Reduction target"
            pdf.multi_cell(0, 5.5, _latin(
                f"[{status}]  {label}: {g['target_text']}  —  {g['detail']}  "
                f"(progress {g['progress'] * 100:.0f}%)"),
                new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_font("Helvetica", "I", 9.5)
        pdf.cell(0, 6, _latin("No goals set yet — create one from the Goals tab."),
                 new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    # ---- badges + leaderboard
    section("Achievements")
    pdf.set_font("Helvetica", "", 9.5)
    earned_names = ", ".join(b["name"] for b in data["badges"]["list"]) or "None yet"
    pdf.multi_cell(0, 5.5, _latin(
        f"Badges earned: {data['badges']['earned']} of {data['badges']['total']} — {earned_names}"),
        new_x="LMARGIN", new_y="NEXT")
    if data["rank"]:
        pdf.multi_cell(0, 5.5, _latin(
            f"Community leaderboard: rank #{data['rank']} of {data['board_size']}"),
            new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)

    # ---- methodology
    pdf.set_fill_color(248, 250, 252)
    pdf.set_text_color(100, 116, 139)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(0, 4.2, _latin(
        "Methodology: estimates are based on published lifecycle emission factors and vary by "
        "region, fuel mix and individual circumstances. Electricity factors follow the selected "
        "region's grid. This report is an estimate for guidance, not a certified measurement."),
        fill=True, new_x="LMARGIN", new_y="NEXT")

    payload = bytes(pdf.output())
    return Response(
        content=payload,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="ecotrack_report_{user["username"]}.pdf"'},
    )


# =================================================================== single-file frontend

@app.get("/ecotrack.html", include_in_schema=False)
def single_file_frontend():
    """Serve the canonical single-file build with the same same-origin API."""
    return FileResponse(str(BASE_DIR / "ecotrack.html"), media_type="text/html")


# =================================================================== static frontend (mounted last)

app.mount("/", StaticFiles(directory=str(BASE_DIR / "static"), html=True), name="static")
