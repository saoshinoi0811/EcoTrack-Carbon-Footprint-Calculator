"""EcoTrack E2E smoke test with Playwright."""
import sys
import time
from playwright.sync_api import sync_playwright

BASE = "http://localhost:8000"
errors = []


def auth_register(page, username, display=None, pw="hunter22"):
    page.click('.auth-tab[data-tab="register"]')
    page.fill('#register-form input[name="username"]', username)
    if display:
        page.fill('#register-form input[name="display_name"]', display)
    page.fill('#register-form input[name="password"]', pw)
    page.fill('#register-form input[name="password2"]', pw)
    page.click('#register-form button[type="submit"]')
    try:
        page.wait_for_selector("#app:not(.hidden)", timeout=5000)
        return
    except Exception:
        err = page.inner_text("#auth-error")
        if "already taken" not in err:
            raise AssertionError(f"register failed: {err}")
        page.click('.auth-tab[data-tab="login"]')
        page.fill('#login-form input[name="username"]', username)
        page.fill('#login-form input[name="password"]', pw)
        page.click('#login-form button[type="submit"]')
        page.wait_for_selector("#app:not(.hidden)", timeout=5000)


def run():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 950})
        # 401 = expected pre-login /api/auth/me; 400 = expected "username taken"
        # during the register-or-login flow of this test.
        page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error" and "status of 40" not in m.text else None)
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))

        # 1. auth screen
        page.goto(BASE, wait_until="networkidle")
        assert page.is_visible("#auth-screen"), "auth screen not visible"
        page.screenshot(path="shots/01_auth.png")

        # 2. register (or login if this user already exists from a prior run)
        auth_register(page, "playtest", "Play Tester")
        time.sleep(0.6)
        assert page.is_visible(".empty") or page.is_visible(".kpi-grid"), "dashboard rendered nothing"
        page.screenshot(path="shots/02_dashboard_empty.png")

        # 3. calculator: fill fields and check live preview
        page.click('a[href="#/calculator"]')
        page.wait_for_selector("#calc-form", timeout=5000)
        page.fill("#t_car_petrol_km", "70")
        page.fill("#t_bus_km", "40")
        page.fill("#t_flight_km", "300")
        page.fill("#elec_kwh", "480")
        page.fill("#hh_lpg", "10")
        page.fill("#food_waste", "2")
        page.fill("#waste_kg", "15")
        page.eval_on_selector("#waste_rec", "el => { el.value = 40; el.dispatchEvent(new Event('input', {bubbles:true})); }")
        page.select_option("#food_diet", "moderate")
        time.sleep(1.2)  # debounce + request
        preview = page.inner_text("#preview-card").lower()
        assert "kg co2e per month" in preview, f"preview broken: {preview[:200]}"
        recs = page.inner_text("#rec-list")
        assert len(recs) > 40, "recommendations empty"
        page.screenshot(path="shots/03_calculator.png")

        # 4. save -> dashboard with data
        page.click("#save-btn")
        page.wait_for_selector(".kpi-grid", timeout=8000)
        time.sleep(1.0)
        kpis = page.inner_text(".kpi-grid").lower()
        assert "total footprint" in kpis and "biggest contributor" in kpis, f"KPIs broken: {kpis[:200]}"
        assert page.is_visible(".donut-box svg"), "donut missing"
        assert page.is_visible(".chart-box svg"), "line chart missing"
        page.screenshot(path="shots/04_dashboard.png", full_page=True)

        # 5. what-if
        page.click('a[href="#/whatif"]')
        page.wait_for_selector("#sc-shift", timeout=5000)
        page.eval_on_selector("#sc-shift", "el => { el.value = 60; el.dispatchEvent(new Event('input', {bubbles:true})); }")
        page.eval_on_selector("#sc-elec", "el => { el.value = 20; el.dispatchEvent(new Event('input', {bubbles:true})); }")
        page.select_option("#sc-diet", "vegetarian")
        time.sleep(1.2)
        banner = page.inner_text("#delta-banner")
        assert "cut" in banner or "ADD" in banner or "No meaningful" in banner, f"delta banner broken: {banner}"
        rows = page.inner_text("#delta-table")
        assert "Transport" in rows and "Electricity" in rows, "delta table broken"
        page.screenshot(path="shots/05_whatif.png", full_page=True)

        # 6. goals: create + badges
        page.click('a[href="#/goals"]')
        page.wait_for_selector("#goal-form", timeout=5000)
        page.select_option("#goal-type", "reduction")
        page.fill("#goal-target", "15")
        page.click("#goal-submit")
        time.sleep(1.0)
        goals = page.inner_text("#goal-list")
        assert "baseline" in goals.lower() or "target" in goals.lower(), f"goal not created: {goals[:200]}"
        badges = page.inner_text(".badge-grid")
        assert "First Steps" in badges and "Goal Setter" in badges, "badges missing"
        page.screenshot(path="shots/06_goals.png", full_page=True)

        # 7. community (second user for leaderboard)
        page.click('a[href="#/community"]')
        page.wait_for_selector(".board", timeout=5000)
        board = page.inner_text(".board")
        assert "Play Tester" in board, "me not on leaderboard"
        page.screenshot(path="shots/07_community.png")

        # register second user in a new context to compete
        ctx2 = browser.new_context()
        p2 = ctx2.new_page()
        p2.on("pageerror", lambda e: errors.append(f"pageerror2: {e}"))
        p2.goto(BASE, wait_until="networkidle")
        auth_register(p2, "rival", "The Rival")
        p2.click('a[href="#/calculator"]')
        p2.wait_for_selector("#calc-form")
        p2.fill("#elec_kwh", "300")
        p2.fill("#t_bus_km", "100")
        p2.select_option("#food_diet", "vegan")
        p2.click("#save-btn")
        p2.wait_for_selector(".kpi-grid", timeout=8000)
        p2.close(); ctx2.close()

        # reload page 1 (already on #/community — same-hash clicks don't refetch)
        page.reload(wait_until="networkidle")
        page.wait_for_selector(".board", timeout=8000)
        time.sleep(0.5)
        board = page.inner_text(".board")
        assert "rival" in board, "second user missing from leaderboard"
        assert "Play Tester" in board, "first user missing after reload"
        page.screenshot(path="shots/08_community2.png")

        # 8. report
        page.click('a[href="#/report"]')
        page.wait_for_selector(".report-sheet", timeout=8000)
        report = page.inner_text(".report-sheet")
        for needle in ["Footprint summary", "Category-wise emissions", "Highest-emitting",
                       "Personalized recommendations", "sustainability goals", "Achievements"]:
            assert needle.lower() in report.lower(), f"report missing section: {needle}"
        href = page.get_attribute('a[href="/api/report/pdf"]', "href")
        assert href == "/api/report/pdf"
        page.screenshot(path="shots/09_report.png", full_page=True)

        # 9. PDF download via request with session cookie
        resp = page.request.get(BASE + "/api/report/pdf")
        assert resp.status == 200, f"pdf status {resp.status}"
        body = resp.body()
        assert body[:4] == b"%PDF", f"not a pdf: {body[:20]}"
        print(f"PDF OK: {len(body)} bytes")

        # 10. logout returns to auth
        page.click("#logout-btn")
        page.wait_for_selector("#auth-screen:not(.hidden)", timeout=5000)

        browser.close()


if __name__ == "__main__":
    try:
        run()
        if errors:
            print("CONSOLE/PAGE ERRORS:")
            for e in errors:
                print("  -", e)
            sys.exit(2)
        print("E2E TEST PASSED — no console errors")
    except Exception as exc:
        print("E2E FAILED:", exc)
        for e in errors:
            print("  err:", e)
        sys.exit(1)
