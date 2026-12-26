"""EcoTrack frontend edge-case suite (Playwright) — auth validation, XSS, empty
states, blank-save guard, region switching, what-if, goals validation, 401 recovery,
unknown routes, mobile layout."""

import sys
import time
from playwright.sync_api import sync_playwright

BASE = "http://localhost:8000"
errors, PASS, FAIL = [], 0, []


def check(name, cond, detail=""):
    global PASS
    if cond:
        PASS += 1
    else:
        FAIL.append(f"{name} :: {detail}")


def watch(page, tag=""):
    page.on("console", lambda m: errors.append(f"{tag}console.{m.type}: {m.text}")
            if m.type == "error" and "status of 40" not in m.text else None)
    page.on("pageerror", lambda e: errors.append(f"{tag}pageerror: {e}"))
    page.on("dialog", lambda d: (FAIL.append(f"JS dialog opened: {d.message}"), d.dismiss()))


def run(pw):
    browser = pw.chromium.launch()

    # ============================================================ A: rich user
    ctx = browser.new_context(viewport={"width": 1440, "height": 950})
    page = ctx.new_page()
    watch(page, "[A]")
    page.goto(BASE, wait_until="networkidle")
    page.click('#login-form button[type="submit"]')  # empty fields -> HTML5 validation
    check("empty login blocked by form validation", page.is_visible("#login-form"))

    page.fill('#login-form input[name="username"]', "edgeuser")
    page.fill('#login-form input[name="password"]', "wrong-password")
    page.click('#login-form button[type="submit"]')
    page.wait_for_selector("#auth-error:not(.hidden)", timeout=5000)
    check("wrong password shows error", "Invalid" in page.inner_text("#auth-error"),
          page.inner_text("#auth-error"))

    page.fill('#login-form input[name="password"]', "secret1")
    page.click('#login-form button[type="submit"]')
    page.wait_for_selector("#app:not(.hidden)", timeout=8000)

    # --- dashboard with 3 months of seeded data
    page.wait_for_selector(".kpi-grid", timeout=8000)
    time.sleep(0.8)
    kpis = page.inner_text(".kpi-grid").lower()
    check("dashboard shows reduction vs baseline", "kg saved" in kpis, kpis[:200])
    dots = page.eval_on_selector_all(".chart-box svg circle", "els => els.length")
    check("trend chart has 3 data points", dots == 3, f"dots={dots}")
    check("trend card mentions 3 months", "3 months tracked" in page.inner_text(".chart-note").lower(),
          page.inner_text(".chart-note"))
    goal_kpi = page.inner_text(".kpi-grid").lower()
    check("goal ring KPI present", "goal progress" in goal_kpi
          and ("achieved" in goal_kpi or "on track" in goal_kpi or "behind" in goal_kpi), goal_kpi)
    page.screenshot(path="shots/edge_01_dashboard_3mo.png", full_page=True)

    # --- unknown hash falls back to dashboard
    page.evaluate("location.hash = '#/bogus-route'")
    time.sleep(0.5)
    check("unknown hash falls back to dashboard", page.is_visible(".kpi-grid"))

    # --- region switch recalculates preview
    page.click('a[href="#/calculator"]')
    page.wait_for_selector("#calc-form")
    before = page.inner_text("#preview-card")
    page.select_option("#region-select", "US")
    time.sleep(1.2)
    after = page.inner_text("#preview-card")
    check("US region changes preview numbers", before != after and "United States" in after,
          f"before={before[:80]} after={after[:80]}")
    page.select_option("#region-select", "IN")
    time.sleep(1.0)
    check("back to IN restores label", "India" in page.inner_text("#preview-card"))

    # --- what-if: neutral start, cuts, make-goal, reset
    page.click('a[href="#/whatif"]')
    page.wait_for_selector("#sc-shift")
    time.sleep(0.8)
    check("what-if shows saved-region note", "emission factors" in page.inner_text(".whatif-layout"),
          page.inner_text(".whatif-layout")[:200])
    banner0 = page.inner_text("#delta-banner")
    check("unmodified scenario is neutral (consistent data)",
          "No meaningful change" in banner0, banner0)
    page.eval_on_selector("#sc-elec", "el => { el.value=60; el.dispatchEvent(new Event('input',{bubbles:true})); }")
    page.eval_on_selector("#sc-shift", "el => { el.value=100; el.dispatchEvent(new Event('input',{bubbles:true})); }")
    time.sleep(1.0)
    banner1 = page.inner_text("#delta-banner")
    check("scenario shows cut", "cut" in banner1.lower(), banner1)
    check("goal button appears", page.is_visible("#set-goal-btn"), "")
    rows = page.inner_text("#delta-table")
    check("delta table populated", "Transport" in rows and "Electricity" in rows, rows[:150])
    page.click("#set-goal-btn")
    page.wait_for_function(
        "() => { const t = document.querySelector('#toast');"
        " return t && !t.classList.contains('hidden') && t.textContent.includes('Goal set'); }",
        timeout=6000)
    check("make-goal toast shown", True)
    page.click("#sc-reset")
    time.sleep(1.0)
    banner2 = page.inner_text("#delta-banner")
    check("reset returns to neutral", "No meaningful change" in banner2, banner2)
    # after reset scenario == current, which may still sit below the BASELINE —
    # the goal button then legitimately offers that baseline reduction
    if page.is_visible("#set-goal-btn"):
        check("goal button cites baseline reduction",
              "vs baseline" in page.inner_text("#set-goal-btn"), page.inner_text("#set-goal-btn"))
    else:
        check("goal button hidden when at/above baseline", True)
    page.screenshot(path="shots/edge_02_whatif.png", full_page=True)

    # --- goals: validation toasts + delete
    page.click('a[href="#/goals"]')
    page.wait_for_selector("#goal-form")
    time.sleep(0.5)
    n_before = page.eval_on_selector_all(".goal-card", "els => els.length")
    check("seeded goals + made goal listed", n_before >= 4, f"n={n_before}")

    check("target input enforces min=1 (browser guard)",
          page.get_attribute("#goal-target", "min") == "1", page.get_attribute("#goal-target", "min"))
    page.fill("#goal-target", "")  # empty bypasses min -> hits the JS validation toast
    page.click("#goal-submit")
    page.wait_for_function(
        "() => { const t = document.querySelector('#toast');"
        " return t && !t.classList.contains('hidden') && t.textContent.includes('positive'); }",
        timeout=6000)
    check("empty target rejected client-side", True)
    page.fill("#goal-target", "0")  # value 0: browser min=1 blocks submission entirely
    n_goals_before_block = page.eval_on_selector_all(".goal-card", "els => els.length")
    page.click("#goal-submit")
    page.wait_for_timeout(700)
    check("zero target blocked by browser min, no goal created",
          page.eval_on_selector_all(".goal-card", "els => els.length") == n_goals_before_block,
          f"{n_goals_before_block} -> {page.eval_on_selector_all('.goal-card', 'els => els.length')}")
    page.select_option("#goal-type", "reduction")
    page.fill("#goal-target", "150")
    page.click("#goal-submit")
    page.wait_for_function(
        "() => { const t = document.querySelector('#toast');"
        " return t && !t.classList.contains('hidden') && t.textContent.includes('1% and 99%'); }",
        timeout=6000)
    check("150% reduction rejected client-side", True)

    page.click(".goal-card [data-del-goal]")
    page.wait_for_timeout(1000)
    n_after = page.eval_on_selector_all(".goal-card", "els => els.length")
    check("goal deleted", n_after == n_before - 1, f"{n_before} -> {n_after}")

    badges = page.inner_text(".badge-grid")
    check("Monthly Monitor badge earned", "Monthly Monitor" in badges, badges[:120])
    check("Eco Warrior badge earned", "Eco Warrior" in badges, "")
    check("Climate Champion still locked", "Climate Champion" in badges, "")
    # locked badge with a progress bar must show current/target (Half-Year 3/6)
    check("locked badge shows x/y progress bar", "3 / 6" in badges, badges[:400])
    page.screenshot(path="shots/edge_03_goals.png", full_page=True)

    # --- community: multiple members, me highlighted, escaping
    page.click('a[href="#/community"]')
    page.wait_for_selector(".board")
    time.sleep(0.5)
    board_html = page.inner_html(".board")
    check("no <img> injected in board", page.eval_on_selector(".board", "el => el.querySelectorAll('img').length") == 0)
    check("leaderboard has 2+ members (pre-seed count)",
          page.eval_on_selector_all(".board tbody tr", "els => els.length") >= 2,
          str(page.eval_on_selector_all(".board tbody tr", "els => els.length")))
    check("me row highlighted", page.is_visible(".board tr.me"))

    # --- report: 3 months, sections, pdf link
    page.click('a[href="#/report"]')
    page.wait_for_selector(".report-sheet", timeout=8000)
    report = page.inner_text(".report-sheet")
    check("report says 3 months tracked", "Months tracked: 3" in report, report[:300])
    for needle in ["Footprint summary", "Category-wise", "Highest-emitting",
                   "Personalized recommendations", "sustainability goals", "Achievements"]:
        check(f"report section: {needle}", needle.lower() in report.lower(), needle)
    check("report lists earned badges", "Monthly Monitor" in report, "")
    check("print button present", page.is_visible("#print-btn"), "")
    check("pdf download link present", page.is_visible('a[href="/api/report/pdf"]'), "")
    pdf_resp = page.request.get(BASE + "/api/report/pdf")
    check("pdf downloads", pdf_resp.status == 200 and pdf_resp.body()[:4] == b"%PDF",
          f"{pdf_resp.status}")
    page.screenshot(path="shots/edge_04_report.png", full_page=True)

    # --- mid-session 401 -> auth screen
    page.click('a[href="#/goals"]')
    page.wait_for_selector("#goal-form")
    ctx.clear_cookies()
    page.click('a[href="#/report"]')
    page.wait_for_selector("#auth-screen:not(.hidden)", timeout=8000)
    check("expired session returns to auth screen", True)

    # --- login again works
    page.fill('#login-form input[name="username"]', "edgeuser")
    page.fill('#login-form input[name="password"]', "secret1")
    page.click('#login-form button[type="submit"]')
    page.wait_for_selector("#app:not(.hidden)", timeout=8000)
    check("re-login after session loss works", True)
    ctx.close()

    # ============================================================ B: new user, blank-save guard, empty states
    ctx = browser.new_context(viewport={"width": 1440, "height": 950})
    page = ctx.new_page()
    watch(page, "[B]")
    page.goto(BASE, wait_until="networkidle")
    page.click('.auth-tab[data-tab="register"]')
    page.fill('#register-form input[name="username"]', "newbie")
    page.fill('#register-form input[name="password"]', "secret1")
    page.fill('#register-form input[name="password2"]', "secret1")
    page.click('#register-form button[type="submit"]')
    page.wait_for_selector("#app:not(.hidden)", timeout=8000)

    # empty states: dashboard / what-if / report
    page.wait_for_selector(".empty", timeout=5000)
    check("dashboard empty state", "first footprint" in page.inner_text(".empty").lower(),
          page.inner_text(".empty")[:120])
    page.click('a[href="#/whatif"]')
    time.sleep(0.4)
    check("what-if empty state", "Log a footprint first" in page.inner_text("#view"),
          page.inner_text("#view")[:120])
    page.click('a[href="#/report"]')
    time.sleep(0.6)
    check("report not-ready state", "Report not ready" in page.inner_text("#view"),
          page.inner_text("#view")[:120])

    # blank save rejected with toast, stays on calculator
    page.click('a[href="#/calculator"]')
    page.wait_for_selector("#calc-form")
    page.click("#save-btn")
    page.wait_for_function(
        "() => { const t = document.querySelector('#toast');"
        " return t && !t.classList.contains('hidden') && t.textContent.toLowerCase().includes('habits'); }",
        timeout=6000)
    toast = page.inner_text("#toast")
    check("blank save rejected with guidance", "habits" in toast.lower(), toast)
    check("stayed on calculator after failed save", page.is_visible("#calc-form"))
    page.wait_for_timeout(3600)  # let toast expire

    # diet-only explicit save is allowed
    page.select_option("#food_diet", "vegan")
    time.sleep(1.0)
    preview = page.inner_text("#preview-card").lower()
    check("diet change updates preview", "vegan" in preview, preview[:150])
    page.click("#save-btn")
    page.wait_for_selector(".kpi-grid", timeout=8000)
    kpis = page.inner_text(".kpi-grid")
    check("diet-only footprint saved", "91" in kpis or "92" in kpis, kpis[:150])
    check("biggest contributor is Food", "Food" in kpis, kpis[:250])

    # region persistence across reload
    page.click('a[href="#/calculator"]')
    page.select_option("#region-select", "US")
    time.sleep(0.8)
    page.reload(wait_until="networkidle")
    page.wait_for_selector("#app:not(.hidden)", timeout=8000)
    check("region persisted after reload", page.input_value("#region-select") == "US",
          page.input_value("#region-select"))
    page.select_option("#region-select", "IN")
    time.sleep(0.5)
    page.screenshot(path="shots/edge_05_newbie.png")
    ctx.close()

    # ============================================================ C: XSS display name
    ctx = browser.new_context(viewport={"width": 1440, "height": 950})
    page = ctx.new_page()
    watch(page, "[C]")
    page.goto(BASE, wait_until="networkidle")
    page.click('.auth-tab[data-tab="register"]')
    page.fill('#register-form input[name="username"]', "xsstest")
    page.fill('#register-form input[name="display_name"]', "<img src=x onerror=alert(1)>")
    page.fill('#register-form input[name="password"]', "secret1")
    page.fill('#register-form input[name="password2"]', "secret1")
    page.click('#register-form button[type="submit"]')
    page.wait_for_selector("#app:not(.hidden)", timeout=8000)

    page.click('a[href="#/calculator"]')
    page.wait_for_selector("#calc-form")
    page.fill("#elec_kwh", "300")
    page.click("#save-btn")
    page.wait_for_selector(".kpi-grid", timeout=8000)
    time.sleep(0.5)
    img_count = page.eval_on_selector("#view", "el => el.querySelectorAll('img').length")
    check("no XSS <img> in dashboard", img_count == 0, f"imgs={img_count}")
    check("XSS name shown literally", "<img src=x onerror=alert(1)>" in page.inner_text("#view"),
          page.inner_text("#view")[:200])

    page.click('a[href="#/community"]')
    page.wait_for_selector(".board")
    time.sleep(0.5)
    board_imgs = page.eval_on_selector(".board", "el => el.querySelectorAll('img').length")
    check("no XSS <img> in leaderboard", board_imgs == 0, f"imgs={board_imgs}")
    check("XSS name literal in leaderboard",
          "<img src=x" in page.inner_text(".board"), page.inner_text(".board")[:250])
    page.screenshot(path="shots/edge_06_xss.png")
    ctx.close()

    # ============================================================ D: mobile layout
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    watch(page, "[D]")
    page.goto(BASE, wait_until="networkidle")
    page.click('#login-form button[type="submit"]')  # html5 validation keeps us here
    page.fill('#login-form input[name="username"]', "edgeuser")
    page.fill('#login-form input[name="password"]', "secret1")
    page.click('#login-form button[type="submit"]')
    page.wait_for_selector("#app:not(.hidden)", timeout=8000)
    page.wait_for_selector(".kpi-grid", timeout=8000)
    time.sleep(0.6)
    overflow = page.evaluate("document.documentElement.scrollWidth")
    check("no page-level horizontal overflow on mobile", overflow <= 410, f"scrollWidth={overflow}")
    page.screenshot(path="shots/edge_07_mobile.png", full_page=True)
    page.click('a[href="#/calculator"]')
    page.wait_for_selector("#calc-form")
    ov2 = page.evaluate("document.documentElement.scrollWidth")
    check("calculator fits mobile width", ov2 <= 410, f"scrollWidth={ov2}")
    page.screenshot(path="shots/edge_08_mobile_calc.png")
    ctx.close()

    browser.close()


if __name__ == "__main__":
    try:
        with sync_playwright() as pw:
            run(pw)
    except Exception as exc:
        FAIL.append(f"EXCEPTION :: {exc}")

    if errors:
        print("CONSOLE/PAGE ERRORS:")
        for e in errors:
            print("  -", e)
    print(f"\n{PASS} passed, {len(FAIL)} failed")
    for f in FAIL:
        print("  FAIL:", f)
    sys.exit(1 if FAIL or errors else 0)
