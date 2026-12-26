/* EcoTrack — frontend application */
(function () {
  "use strict";

  /* ================= constants ================= */
  const CATS = {
    transport:   { label: "Transport",         color: "#38bdf8" },
    electricity: { label: "Electricity",       color: "#fbbf24" },
    household:   { label: "Household energy",  color: "#a78bfa" },
    food:        { label: "Food",              color: "#fb7185" },
    waste:       { label: "Waste",             color: "#4ade80" },
  };
  const T_FIELDS = [
    { k: "car_petrol_km",  label: "Petrol car",           unit: "km / week" },
    { k: "car_diesel_km",  label: "Diesel car",           unit: "km / week" },
    { k: "motorcycle_km",  label: "Motorcycle / scooter", unit: "km / week" },
    { k: "bus_km",         label: "Bus",                  unit: "km / week" },
    { k: "train_km",       label: "Train",                unit: "km / week" },
    { k: "taxi_km",        label: "Taxi / cab",           unit: "km / week" },
    { k: "auto_km",        label: "Auto-rickshaw",        unit: "km / week" },
    { k: "cycling_km",     label: "Cycling / walking",    unit: "km / week" },
    { k: "flight_km",      label: "Flights",              unit: "km / month" },
  ];
  const DIETS = [
    { k: "vegan",       label: "Vegan" },
    { k: "vegetarian",  label: "Vegetarian" },
    { k: "pescatarian", label: "Pescatarian" },
    { k: "moderate",    label: "Moderate (meat a few times a week)" },
    { k: "high_meat",   label: "High (meat most days)" },
  ];
  const MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  const state = {
    user: null,
    region: localStorage.getItem("ecotrack_region") || "IN",
    latest: null,
    history: [],
    goals: [],
    badges: null,
    regions: [],
  };

  const $ = sel => document.querySelector(sel);
  const fmt = n => Math.round(Number(n) || 0).toLocaleString("en-US");
  const fmt1 = n => (Math.round((Number(n) || 0) * 10) / 10).toLocaleString("en-US");
  const esc = s => String(s == null ? "" : s).replace(/[&<>"']/g, c =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const debounce = (fn, ms) => { let t; return function () { clearTimeout(t); const a = arguments; t = setTimeout(() => fn.apply(null, a), ms); }; };

  function monthLong(m) {
    const [y, mm] = String(m).split("-");
    return `${MONTH_NAMES[+mm - 1] || mm} ${y}`;
  }

  /* ================= api / toast ================= */
  async function api(path, opts) {
    opts = opts || {};
    const res = await fetch(path, {
      method: opts.method || (opts.body ? "POST" : "GET"),
      headers: opts.body ? { "Content-Type": "application/json" } : {},
      body: opts.body ? JSON.stringify(opts.body) : undefined,
      credentials: "same-origin",
    });
    let data = null;
    try { data = await res.json(); } catch (e) { /* no body */ }
    if (res.status === 401) { showAuth(); throw new Error("Please sign in"); }
    if (!res.ok) {
      let detail = data && data.detail;
      if (Array.isArray(detail)) detail = detail.map(d => d.msg || JSON.stringify(d)).join(", ");
      throw new Error(detail || `Request failed (${res.status})`);
    }
    return data;
  }

  let toastTimer;
  function toast(msg, isErr) {
    const t = $("#toast");
    t.textContent = msg;
    t.classList.toggle("error", !!isErr);
    t.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.add("hidden"), 3400);
  }

  /* ================= auth ================= */
  function showAuth() {
    $("#auth-screen").classList.remove("hidden");
    $("#app").classList.add("hidden");
  }
  function showApp() {
    $("#auth-screen").classList.add("hidden");
    $("#app").classList.remove("hidden");
  }
  function authError(msg) {
    const el = $("#auth-error");
    if (!msg) { el.classList.add("hidden"); return; }
    el.textContent = msg;
    el.classList.remove("hidden");
  }

  function bindAuth() {
    document.querySelectorAll(".auth-tab").forEach(tab => {
      tab.addEventListener("click", () => {
        document.querySelectorAll(".auth-tab").forEach(t => t.classList.toggle("active", t === tab));
        $("#login-form").classList.toggle("hidden", tab.dataset.tab !== "login");
        $("#register-form").classList.toggle("hidden", tab.dataset.tab !== "register");
        authError(null);
      });
    });

    $("#login-form").addEventListener("submit", async ev => {
      ev.preventDefault();
      authError(null);
      const f = new FormData(ev.target);
      try {
        await api("/api/auth/login", { body: { username: f.get("username"), password: f.get("password") } });
        ev.target.reset();
        await afterLogin();
      } catch (e) { authError(e.message); }
    });

    $("#register-form").addEventListener("submit", async ev => {
      ev.preventDefault();
      authError(null);
      const f = new FormData(ev.target);
      if (f.get("password") !== f.get("password2")) { authError("Passwords do not match"); return; }
      try {
        await api("/api/auth/register", {
          body: {
            username: f.get("username"),
            password: f.get("password"),
            display_name: f.get("display_name") || null,
          },
        });
        ev.target.reset();
        toast("Welcome to EcoTrack! 🌿");
        await afterLogin();
      } catch (e) { authError(e.message); }
    });

    $("#logout-btn").addEventListener("click", async () => {
      try { await api("/api/auth/logout", { method: "POST" }); } catch (e) { /* ignore */ }
      state.user = null;
      location.hash = "";
      showAuth();
    });
  }

  /* ================= boot / router ================= */
  async function afterLogin() {
    // Keep the app hidden while its initial data and async view are loading.
    // Otherwise a fast user can edit a form that the final initial route render
    // replaces, silently resetting the entered values.
    const u = await api("/api/auth/me");
    state.user = u;
    $("#user-name").textContent = u.display_name;
    $("#user-avatar").textContent = (u.display_name || "?").trim().charAt(0).toUpperCase();
    await loadRegions();
    await loadCore();
    const target = location.hash && location.hash !== "#" ? location.hash : "#/dashboard";
    if (location.hash !== target) {
      // Let the existing hashchange router perform the navigation, then wait
      // for that render (including async views) before revealing the app.
      await new Promise(resolve => {
        const done = () => {
          window.removeEventListener("hashchange", done);
          resolve();
        };
        window.addEventListener("hashchange", done);
        location.hash = target;
      });
      await currentRoute;
    } else {
      await route();
    }
    showApp();
  }

  async function loadRegions() {
    state.regions = await api("/api/regions");
    const sel = $("#region-select");
    sel.innerHTML = state.regions.map(r => `<option value="${r.key}">${r.flag} ${esc(r.label)}</option>`).join("");
    if (!state.regions.some(r => r.key === state.region)) state.region = "IN";
    sel.value = state.region;
    sel.onchange = () => {
      state.region = sel.value;
      localStorage.setItem("ecotrack_region", state.region);
      if ((location.hash || "").includes("calculator")) renderPreview();
      toast(`Region set to ${state.regions.find(r => r.key === state.region).label} emission factors`);
    };
  }

  async function loadCore() {
    const [latest, history, goals, badges] = await Promise.all([
      api("/api/footprint/latest"),
      api("/api/footprint/history"),
      api("/api/goals"),
      api("/api/badges"),
    ]);
    state.latest = latest;
    state.history = history;
    state.goals = goals;
    state.badges = badges;
  }

  let currentRoute = Promise.resolve();
  let routeVersion = 0;

  function route() {
    const version = ++routeVersion;
    const name = (location.hash || "#/dashboard").replace(/^#\//, "").split("?")[0] || "dashboard";
    document.querySelectorAll("#mainnav a").forEach(a => a.classList.toggle("active", a.dataset.route === name));
    const views = {
      dashboard: viewDashboard, calculator: viewCalculator, whatif: viewWhatIf,
      goals: viewGoals, community: viewCommunity, report: viewReport,
    };
    const fn = views[name] || viewDashboard;
    currentRoute = Promise.resolve()
      .then(() => {
        // A newer hash change may have happened before this queued render.
        if (version !== routeVersion) return;
        return fn(version);
      })
      .catch(err => {
        if (version !== routeVersion) return;
        $("#view").innerHTML = `<div class="empty"><div class="e-icon">⚠️</div><h3>Something went wrong</h3>
          <p>${esc(err.message)}</p><a class="btn btn-primary" href="#/dashboard">Back to dashboard</a></div>`;
      });
    window.scrollTo({ top: 0 });
    return currentRoute;
  }

  /* ================= shared builders ================= */
  function legendHTML(cats) {
    const entries = Object.entries(cats).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
    const total = entries.reduce((s, [, v]) => s + v, 0) || 1;
    if (!entries.length) return `<div class="muted" style="font-size:13.5px">Nothing logged yet.</div>`;
    return entries.map(([k, v]) => `
      <div class="legend-row">
        <span class="legend-dot" style="background:${CATS[k].color}"></span>
        <span class="lg-label">${CATS[k].label}</span>
        <span class="lg-val">${fmt(v)}</span>
        <span class="lg-pct">${(v / total * 100).toFixed(0)}%</span>
      </div>`).join("");
  }

  function hbarsHTML(items) {
    if (!items.length) return `<div class="muted" style="font-size:13.5px">No activities yet.</div>`;
    const max = Math.max.apply(null, items.map(i => i.kg).concat([1]));
    return `<div class="hbars">` + items.map(i => `
      <div class="hbar-row">
        <div class="hb-label" title="${esc(i.label)}">${esc(i.label)}</div>
        <div class="hbar-track"><div class="hbar-fill" style="width:${Math.max(2, i.kg / max * 100).toFixed(1)}%;background:${(CATS[i.category] || {}).color || "#34d399"}"></div></div>
        <div class="hb-val">${fmt(i.kg)} kg</div>
      </div>`).join("") + `</div>`;
  }

  function recItemHTML(r) {
    const save = r.saving_kg > 0
      ? `<span class="rec-save">−${fmt(r.saving_kg)} kg/mo</span>`
      : `<span class="rec-save tip">keep it up ✓</span>`;
    return `<div class="rec-item">
      <div class="rec-icon">${r.icon || "🌿"}</div>
      <div class="rec-body">
        <div class="rec-title">${esc(r.title)}</div>
        <div class="rec-detail">${esc(r.detail)}</div>
      </div>${save}
    </div>`;
  }

  function emptyState(icon, title, text, btn) {
    return `<div class="empty"><div class="e-icon">${icon}</div><h3>${esc(title)}</h3><p>${text}</p>${btn || ""}</div>`;
  }

  function statusPill(status) {
    if (status === "achieved") return `<span class="pill good">🎉 Achieved</span>`;
    if (status === "behind") return `<span class="pill warn">⚠ Behind</span>`;
    return `<span class="pill neutral">● On track</span>`;
  }

  /* ================= dashboard ================= */
  async function viewDashboard(version = routeVersion) {
    const el = $("#view");
    if (!state.history.length) {
      el.innerHTML = `<div class="page-head"><div><h2>Your dashboard</h2>
        <div class="sub">Every number here is built from your monthly habit log.</div></div></div>` +
        emptyState("🌱", "Let's measure your first footprint",
          "Answer a few questions about how you travel, power your home, eat and manage waste — EcoTrack will estimate your monthly CO<sub>2</sub>e and show you where to cut first.",
          `<a class="btn btn-primary" href="#/calculator">Open the calculator</a>`);
      return;
    }

    const latest = state.latest;
    const cats = latest.breakdown.categories;
    const items = latest.breakdown.items;
    const base = state.history[0];
    const change = base.total > 0 ? (base.total - latest.total) / base.total * 100 : 0;
    const topKey = Object.keys(cats).sort((a, b) => cats[b] - cats[a])[0];
    const topPct = (cats[topKey] / (latest.total || 1)) * 100;

    const goal = state.goals.length ? state.goals.slice().sort((a, b) => b.progress - a.progress)[0] : null;

    const donutData = Object.entries(cats).filter(([, v]) => v > 0)
      .sort((a, b) => b[1] - a[1])
      .map(([k, v]) => ({ label: CATS[k].label, value: v, color: CATS[k].color }));

    let recs = [];
    try { recs = await api("/api/recommendations"); } catch (e) { /* non-fatal */ }
    if (version !== routeVersion) return; // navigated away while loading

    const totalGoal = state.goals.find(g => g.gtype === "total");

    el.innerHTML = `
      <div class="page-head">
        <div>
          <h2>Hi ${esc(state.user.display_name)} 👋</h2>
          <div class="sub">Here's your carbon picture for <b>${monthLong(latest.month)}</b> · factors: ${esc((state.regions.find(r => r.key === latest.region) || {}).label || latest.region)}</div>
        </div>
        <div class="page-actions">
          <a class="btn btn-outline" href="#/whatif">🧪 Try a what-if</a>
          <a class="btn btn-primary" href="#/calculator">✏️ Update this month</a>
        </div>
      </div>

      <div class="kpi-grid">
        <div class="kpi">
          <div class="kpi-label">Total footprint</div>
          <div class="kpi-value">${fmt(latest.total)} <small>kg CO2e/mo</small></div>
          <div class="kpi-sub">${monthLong(latest.month)} estimate</div>
        </div>
        <div class="kpi k-amber">
          <div class="kpi-label">Vs your baseline</div>
          <div class="kpi-value">${change > 0.05 ? "−" : change < -0.05 ? "+" : ""}${fmt1(Math.abs(change))}<small>%</small></div>
          <div class="kpi-sub">${change > 0.05
            ? `<span class="pill good">↓ ${fmt(base.total - latest.total)} kg saved</span>`
            : change < -0.05 ? `<span class="pill bad">↑ up ${fmt(latest.total - base.total)} kg</span>`
            : `<span class="pill neutral">baseline month</span>`}</div>
        </div>
        <div class="kpi k-sky">
          <div class="kpi-label">Biggest contributor</div>
          <div class="kpi-value" style="font-size:24px">${esc(CATS[topKey].label)}</div>
          <div class="kpi-sub">${topPct.toFixed(0)}% of your footprint</div>
        </div>
        <div class="kpi k-violet">
          <div class="kpi-label">Goal progress</div>
          ${goal ? `
            <div class="ring-wrap" style="margin-top:8px">
              <div class="ring-box" style="width:64px;height:64px">
                ${Charts.ring(goal.progress, { size: 64, color: goal.status === "behind" ? "#fb7185" : "#34d399" })}
                <div class="ring-center" style="font-size:14px">${Math.round(goal.progress * 100)}<small>%</small></div>
              </div>
              <div>
                <div style="font-weight:800;font-size:14px">${esc(goal.target_text)}</div>
                <div style="margin-top:5px">${statusPill(goal.status)}</div>
              </div>
            </div>` : `
            <div class="kpi-value" style="font-size:20px">No goal yet</div>
            <div class="kpi-sub"><a href="#/goals">Set one →</a></div>`}
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <h3>🍩 Where your emissions come from</h3>
          <div class="card-sub">Category-wise distribution for ${monthLong(latest.month)}</div>
          <div class="donut-wrap">
            <div class="donut-box">
              ${Charts.donut(donutData)}
              <div class="donut-center">
                <div class="big">${fmt(latest.total)}</div>
                <div class="small">kg CO2e/mo</div>
              </div>
            </div>
            <div class="legend">${legendHTML(cats)}</div>
          </div>
        </div>
        <div class="card">
          <h3>📈 Monthly emission trend</h3>
          <div class="card-sub">Your logged totals over time${totalGoal ? " · dashed line = your monthly target" : ""}</div>
          <div class="chart-box">${Charts.line(state.history.map(h => ({ month: h.month, total: h.total })),
            { target: totalGoal ? totalGoal.target : null })}</div>
          <div class="chart-note">${state.history.length} month${state.history.length > 1 ? "s" : ""} tracked · baseline ${fmt(base.total)} kg</div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <h3>🔥 Highest-emitting activities</h3>
          <div class="card-sub">Top contributors across all categories</div>
          ${hbarsHTML(items.slice(0, 6))}
        </div>
        <div class="card">
          <h3>💡 Personalized recommendations</h3>
          <div class="card-sub">Based on YOUR inputs — biggest savings first</div>
          <div class="rec-list">${recs.slice(0, 4).map(recItemHTML).join("") || `<div class="muted" style="font-size:13.5px">Save a footprint to unlock recommendations.</div>`}</div>
          <div style="margin-top:14px"><a class="btn btn-outline btn-sm" href="#/report">See all in your report →</a></div>
        </div>
      </div>`;
  }

  /* ================= calculator ================= */
  function blankInputs() {
    return {
      region: state.region,
      transport: {}, electricity_kwh: 0,
      household: { lpg_kg: 0, gas_m3: 0, firewood_kg: 0 },
      food: { diet: "moderate", food_waste_kg: 0 },
      waste: { kg_week: 0, recycling_pct: 0 },
    };
  }

  function numField(id, label, unit, value) {
    return `<label class="field"><span>${esc(label)}<span class="unit">${esc(unit)}</span></span>
      <input type="number" id="${id}" min="0" step="any" value="${Number(value) || 0}" placeholder="0"></label>`;
  }

  function viewCalculator() {
    const inputs = state.latest ? JSON.parse(JSON.stringify(state.latest.inputs)) : blankInputs();
    inputs.region = state.region;
    const tr = inputs.transport || {};
    const hh = inputs.household || {};
    const food = inputs.food || {};
    const w = inputs.waste || {};

    $("#view").innerHTML = `
      <div class="page-head">
        <div><h2>Carbon footprint calculator</h2>
          <div class="sub">Enter your habits — the estimate updates live as you type. Save once a month to build your trend.</div></div>
        <div class="page-actions">
          <button class="btn btn-primary" id="save-btn">💾 Save ${monthLong(new Date().toISOString().slice(0, 7))} footprint</button>
        </div>
      </div>

      <div class="calc-layout">
        <form class="calc-form" id="calc-form" onsubmit="return false">

          <section class="calc-section">
            <h3><span class="sec-icon" style="background:#0c4a6e">🚗</span> Transportation</h3>
            <div class="sec-sub">Weekly distance for each mode, plus flights per month</div>
            <div class="field-grid">
              ${T_FIELDS.map(f => numField("t_" + f.k, f.label, f.unit, tr[f.k])).join("")}
            </div>
          </section>

          <section class="calc-section">
            <h3><span class="sec-icon" style="background:#713f12">⚡</span> Electricity</h3>
            <div class="sec-sub">Grid factor for ${(state.regions.find(r => r.key === state.region) || {}).label || state.region}: ${
              (state.regions.find(r => r.key === state.region) || {}).electricity || "?"} kg CO2e per kWh</div>
            <div class="field-grid two">
              ${numField("elec_kwh", "Electricity used", "kWh / month", inputs.electricity_kwh)}
            </div>
          </section>

          <section class="calc-section">
            <h3><span class="sec-icon" style="background:#3b2a63">🏠</span> Household energy</h3>
            <div class="sec-sub">Cooking fuel and heating sources</div>
            <div class="field-grid">
              ${numField("hh_lpg", "LPG / cooking gas", "kg / month", hh.lpg_kg)}
              ${numField("hh_gas", "Piped natural gas", "m³ / month", hh.gas_m3)}
              ${numField("hh_wood", "Firewood", "kg / month", hh.firewood_kg)}
            </div>
          </section>

          <section class="calc-section">
            <h3><span class="sec-icon" style="background:#4c1d3a">🥗</span> Food habits</h3>
            <div class="sec-sub">Your diet type and how much food you throw away</div>
            <div class="field-grid two">
              <label class="field"><span>Diet type</span>
                <select id="food_diet">
                  ${DIETS.map(d => `<option value="${d.k}" ${(food.diet || "moderate") === d.k ? "selected" : ""}>${esc(d.label)}</option>`).join("")}
                </select></label>
              ${numField("food_waste", "Food thrown away", "kg / week", food.food_waste_kg)}
            </div>
          </section>

          <section class="calc-section">
            <h3><span class="sec-icon" style="background:#2f4a12">♻️</span> Waste management</h3>
            <div class="sec-sub">Household trash and how much of it you divert from landfill</div>
            <div class="field-grid two">
              ${numField("waste_kg", "Household waste", "kg / week", w.kg_week)}
              <label class="field"><span>Recycled share <span class="slider-val" id="rec-val">${Math.round(w.recycling_pct || 0)}%</span></span>
                <input type="range" id="waste_rec" min="0" max="100" step="5" value="${Math.round(w.recycling_pct || 0)}"></label>
            </div>
          </section>
        </form>

        <aside class="calc-preview">
          <div class="card" id="preview-card"><div class="loading">Calculating…</div></div>
          <div class="card" id="preview-recs"><h3>💡 What you could change</h3>
            <div class="card-sub">Live recommendations for the numbers above</div>
            <div class="rec-list" id="rec-list"><div class="muted" style="font-size:13.5px">Waiting for input…</div></div>
          </div>
        </aside>
      </div>`;

    const form = $("#calc-form");
    form.addEventListener("input", ev => {
      if (ev.target.id === "waste_rec") $("#rec-val").textContent = ev.target.value + "%";
      renderPreview();
    });
    $("#save-btn").addEventListener("click", saveFootprint);
    renderPreview();
  }

  function gatherInputs() {
    const v = id => { const el = document.getElementById(id); return el ? (parseFloat(el.value) || 0) : 0; };
    return {
      region: state.region,
      transport: Object.fromEntries(T_FIELDS.map(f => [f.k, v("t_" + f.k)])),
      electricity_kwh: v("elec_kwh"),
      household: { lpg_kg: v("hh_lpg"), gas_m3: v("hh_gas"), firewood_kg: v("hh_wood") },
      food: { diet: (document.getElementById("food_diet") || {}).value || "moderate", food_waste_kg: v("food_waste") },
      waste: { kg_week: v("waste_kg"), recycling_pct: v("waste_rec") },
    };
  }

  let previewSeq = 0;
  const renderPreview = debounce(async function () {
    if (!document.getElementById("preview-card")) return;
    const seq = ++previewSeq;
    const version = routeVersion;
    let data;
    try {
      data = await api("/api/calculate", { body: gatherInputs() });
    } catch (e) {
      if (seq !== previewSeq || version !== routeVersion) return; // stale request/route
      if (document.getElementById("preview-card"))
        $("#preview-card").innerHTML = `<div class="muted">${esc(e.message)}</div>`;
      return;
    }
    if (seq !== previewSeq || version !== routeVersion || !document.getElementById("preview-card")) return; // stale response

    const total = data.total;
    const entries = Object.entries(data.categories).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]);
    const top = entries[0];
    const donutData = entries.map(([k, v]) => ({ label: CATS[k].label, value: v, color: CATS[k].color }));

    $("#preview-card").innerHTML = `
      <h3>📡 Live estimate</h3>
      <div class="preview-total">
        <div class="pt-num">${fmt(total)}</div>
        <div class="pt-unit">kg CO2e per month</div>
        <div class="pt-month">${(state.regions.find(r => r.key === state.region) || {}).label || ""} factors</div>
      </div>
      ${top ? `<div class="top-cat-banner">Biggest contributor: <b>${esc(CATS[top[0]].label)} — ${(top[1] / (total || 1) * 100).toFixed(0)}%</b></div>` : ""}
      <div class="donut-wrap" style="margin-top:16px">
        <div class="donut-box" style="width:150px;height:150px">
          ${Charts.donut(donutData, { size: 150, thickness: 22 })}
          <div class="donut-center"><div class="big" style="font-size:20px">${fmt(total)}</div><div class="small">kg/mo</div></div>
        </div>
        <div class="legend">${legendHTML(data.categories)}</div>
      </div>
      <div style="margin-top:16px">
        <div class="mini-breakdown">
          ${data.items.slice(0, 5).map(i => `
            <div class="mini-row">
              <span class="mr-dot" style="background:${(CATS[i.category] || {}).color || "#34d399"}"></span>
              <span>${esc(i.label)}</span>
              <span class="mr-val">${fmt(i.kg)} kg</span>
            </div>`).join("") || `<div class="muted" style="font-size:13px">Enter some activities…</div>`}
        </div>
      </div>`;

    const recs = data.recommendations || [];
    $("#rec-list").innerHTML = recs.slice(0, 4).map(recItemHTML).join("") ||
      `<div class="muted" style="font-size:13.5px">Fill in your habits to get tailored suggestions.</div>`;
  }, 350);

  async function saveFootprint() {
    const btn = $("#save-btn");
    btn.disabled = true;
    try {
      const res = await api("/api/footprint", { body: gatherInputs() });
      toast(`Saved! ${fmt(res.total)} kg CO2e for ${monthLong(res.month)} 🌿`);
      await loadCore();
      location.hash = "#/dashboard";
    } catch (e) {
      toast(e.message, true);
    } finally {
      btn.disabled = false;
    }
  }

  /* ================= what-if ================= */
  function viewWhatIf() {
    if (!state.latest) {
      $("#view").innerHTML = emptyState("🧪", "Log a footprint first",
        "What-if scenarios start from your saved monthly footprint. Save your current habits, then come back to experiment.",
        `<a class="btn btn-primary" href="#/calculator">Open the calculator</a>`);
      return;
    }
    const latest = state.latest;
    const tr = latest.inputs.transport || {};
    const w = latest.inputs.waste || {};
    const food = latest.inputs.food || {};
    const recMin = Math.round(w.recycling_pct || 0);

    $("#view").innerHTML = `
      <div class="page-head">
        <div><h2>What-if scenarios</h2>
          <div class="sub">Experiment with hypothetical changes — we'll instantly recompute your footprint and show the difference.</div></div>
        <div class="page-actions"><button class="btn btn-outline" id="sc-reset">↺ Reset changes</button></div>
      </div>

      <div class="card" style="margin-bottom:16px">
        <div class="compare-hero">
          <div class="compare-box">
            <div class="cb-label">Current footprint</div>
            <div class="cb-val" id="cmp-current">${fmt(latest.total)}</div>
            <div class="muted" style="font-size:12px">kg CO2e / month</div>
          </div>
          <div class="compare-arrow">➜</div>
          <div class="compare-box scenario">
            <div class="cb-label">Scenario footprint</div>
            <div class="cb-val" id="cmp-scenario">—</div>
            <div class="muted" style="font-size:12px">kg CO2e / month</div>
          </div>
        </div>
        <div class="delta-banner neutral" id="delta-banner">Move a slider to build your scenario…</div>
        <div style="margin-top:14px;text-align:center">
          <button class="btn btn-primary hidden" id="set-goal-btn">🎯 Make this reduction my goal</button>
        </div>
      </div>

      <div class="whatif-layout">
        <div class="card">
          <h3>🎛️ Scenario controls</h3>
          <div class="card-sub">Based on your ${monthLong(latest.month)} log ·
            ${esc((state.regions.find(r => r.key === latest.region) || {}).label || latest.region)} emission factors</div>
          <div class="scenario-controls">
            <div class="sc-ctrl">
              <div class="sc-head"><span class="sc-label">🚌 Shift driving to public transport</span><span class="slider-val" id="v-shift">0%</span></div>
              <input type="range" id="sc-shift" min="0" max="100" step="5" value="0">
              <div class="muted" style="font-size:12px;margin-top:4px">Currently ${fmt((tr.car_petrol_km || 0) + (tr.car_diesel_km || 0) + (tr.taxi_km || 0))} km/week of car &amp; taxi — moved km go to bus</div>
            </div>
            <div class="sc-ctrl">
              <div class="sc-head"><span class="sc-label">⚡ Cut electricity use</span><span class="slider-val" id="v-elec">0%</span></div>
              <input type="range" id="sc-elec" min="0" max="60" step="5" value="0">
              <div class="muted" style="font-size:12px;margin-top:4px">Currently ${fmt(latest.inputs.electricity_kwh || 0)} kWh/month</div>
            </div>
            <div class="sc-ctrl">
              <div class="sc-head"><span class="sc-label">🥗 Change diet</span></div>
              <select id="sc-diet">${DIETS.map(d => `<option value="${d.k}" ${(food.diet || "moderate") === d.k ? "selected" : ""}>${esc(d.label)}</option>`).join("")}</select>
            </div>
            <div class="sc-ctrl">
              <div class="sc-head"><span class="sc-label">🗑️ Cut food waste</span><span class="slider-val" id="v-foodw">0%</span></div>
              <input type="range" id="sc-foodw" min="0" max="100" step="10" value="0">
            </div>
            <div class="sc-ctrl">
              <div class="sc-head"><span class="sc-label">♻️ Raise recycling to</span><span class="slider-val" id="v-rec">${recMin}%</span></div>
              <input type="range" id="sc-rec" min="${recMin}" max="100" step="5" value="${recMin}">
            </div>
            <div class="sc-ctrl">
              <div class="sc-head"><span class="sc-label">✈️ Cut flights</span><span class="slider-val" id="v-flight">0%</span></div>
              <input type="range" id="sc-flight" min="0" max="100" step="10" value="0">
              <div class="muted" style="font-size:12px;margin-top:4px">Currently ${fmt(tr.flight_km || 0)} km/month</div>
            </div>
          </div>
        </div>

        <div class="card">
          <h3>📊 Category-by-category difference</h3>
          <div class="card-sub">Current vs scenario (kg CO2e / month)</div>
          <table class="delta-table" id="delta-table">
            <thead><tr><th>Category</th><th style="text-align:right">Current</th><th style="text-align:right">Scenario</th><th style="text-align:right">Change</th></tr></thead>
            <tbody><tr><td colspan="4" class="muted">Waiting for input…</td></tr></tbody>
          </table>
          <div class="chart-box" id="sc-bars" style="margin-top:18px"></div>
        </div>
      </div>`;

    const recompute = debounce(computeScenario, 180);
    ["sc-shift", "sc-elec", "sc-foodw", "sc-rec", "sc-flight"].forEach(id => {
      document.getElementById(id).addEventListener("input", ev => {
        const label = { "sc-shift": "v-shift", "sc-elec": "v-elec", "sc-foodw": "v-foodw", "sc-rec": "v-rec", "sc-flight": "v-flight" }[id];
        document.getElementById(label).textContent = ev.target.value + "%";
        recompute();
      });
    });
    $("#sc-diet").addEventListener("change", recompute);
    $("#sc-reset").addEventListener("click", () => {
      ["sc-shift", "sc-elec", "sc-foodw", "sc-flight"].forEach(id => {
        const el = document.getElementById(id); el.value = 0;
      });
      document.getElementById("sc-rec").value = recMin;
      ["v-shift", "v-elec", "v-foodw", "v-flight"].forEach(id => document.getElementById(id).textContent = "0%");
      document.getElementById("v-rec").textContent = recMin + "%";
      document.getElementById("sc-diet").value = food.diet || "moderate";
      computeScenario();
    });
    $("#set-goal-btn").addEventListener("click", setScenarioGoal);

    computeScenario();
  }

  function scenarioInputs() {
    const base = JSON.parse(JSON.stringify(state.latest.inputs));
    const shift = +$("#sc-shift").value;
    const elecCut = +$("#sc-elec").value;
    const foodCut = +$("#sc-foodw").value;
    const recTo = +$("#sc-rec").value;
    const flightCut = +$("#sc-flight").value;

    const driving = ["car_petrol_km", "car_diesel_km", "taxi_km"];
    const carTotal = driving.reduce((s, k) => s + (base.transport[k] || 0), 0);
    const moved = carTotal * shift / 100;
    driving.forEach(k => { base.transport[k] = (base.transport[k] || 0) * (1 - shift / 100); });
    base.transport.bus_km = (base.transport.bus_km || 0) + moved;

    base.electricity_kwh = (base.electricity_kwh || 0) * (1 - elecCut / 100);
    base.food.diet = $("#sc-diet").value;
    base.food.food_waste_kg = (base.food.food_waste_kg || 0) * (1 - foodCut / 100);
    base.waste.recycling_pct = recTo;
    base.transport.flight_km = (base.transport.flight_km || 0) * (1 - flightCut / 100);
    return base;
  }

  let scenarioSeq = 0;

  async function computeScenario() {
    if (!document.getElementById("cmp-scenario")) return;
    const seq = ++scenarioSeq;
    const version = routeVersion;
    let data;
    try {
      data = await api("/api/calculate", { body: scenarioInputs() });
    } catch (e) { return; }
    if (seq !== scenarioSeq || version !== routeVersion || !document.getElementById("cmp-scenario")) return; // stale response

    const current = state.latest.total;
    const scenario = data.total;
    const delta = scenario - current;
    const pct = current > 0 ? Math.abs(delta) / current * 100 : 0;

    $("#cmp-scenario").textContent = fmt(scenario);

    const banner = $("#delta-banner");
    if (delta < -1) {
      banner.className = "delta-banner good";
      banner.innerHTML = `✅ You'd cut ${fmt(Math.abs(delta))} kg CO2e/month — ${pct.toFixed(1)}% less than now
        <small>That's about ${fmt(Math.abs(delta) * 12)} kg saved per year.</small>`;
    } else if (delta > 1) {
      banner.className = "delta-banner bad";
      banner.innerHTML = `📈 This scenario would ADD ${fmt(delta)} kg CO2e/month (+${pct.toFixed(1)}%)
        <small>Try a different combination of changes.</small>`;
    } else {
      banner.className = "delta-banner neutral";
      banner.innerHTML = `≈ No meaningful change yet<small>Move the sliders to model a different lifestyle.</small>`;
    }

    // category delta table
    const cur = state.latest.breakdown.categories;
    const sc = data.categories;
    $("#delta-table").querySelector("tbody").innerHTML = Object.keys(CATS).map(k => {
      const c = cur[k] || 0, s = sc[k] || 0, d = s - c;
      const cls = Math.abs(d) < 0.5 ? "delta-flat" : d < 0 ? "delta-down" : "delta-up";
      const sign = Math.abs(d) < 0.5 ? "—" : (d > 0 ? "+" : "−") + fmt(Math.abs(d));
      return `<tr>
        <td><span class="legend-dot" style="display:inline-block;background:${CATS[k].color};margin-right:7px"></span>${CATS[k].label}</td>
        <td class="num">${fmt(c)}</td><td class="num">${fmt(s)}</td><td class="num ${cls}">${sign}</td></tr>`;
    }).join("");

    // side-by-side bars
    const max = Math.max(current, scenario, 1);
    $("#sc-bars").innerHTML = `
      <div class="hbars">
        <div class="hbar-row"><div class="hb-label">Current</div>
          <div class="hbar-track"><div class="hbar-fill" style="width:${(current / max * 100).toFixed(1)}%;background:#94a3b8"></div></div>
          <div class="hb-val">${fmt(current)} kg</div></div>
        <div class="hbar-row"><div class="hb-label">Scenario</div>
          <div class="hbar-track"><div class="hbar-fill" style="width:${(scenario / max * 100).toFixed(1)}%;background:#34d399"></div></div>
          <div class="hb-val">${fmt(scenario)} kg</div></div>
      </div>`;

    // goal button
    const base = state.history[0].total;
    const targetPct = base > 0 ? Math.round((base - scenario) / base * 100) : 0;
    const btn = $("#set-goal-btn");
    if (targetPct >= 1) {
      btn.classList.remove("hidden");
      btn.textContent = `🎯 Make this my goal (−${targetPct}% vs baseline)`;
      btn.dataset.target = targetPct;
    } else {
      btn.classList.add("hidden");
    }
  }

  async function setScenarioGoal() {
    const btn = $("#set-goal-btn");
    const target = +btn.dataset.target;
    if (!target) return;
    try {
      await api("/api/goals", { body: { gtype: "reduction", target } });
      await loadCore();
      toast(`Goal set: reduce ${target}% vs your baseline 🎯`);
      btn.classList.add("hidden");
    } catch (e) { toast(e.message, true); }
  }

  /* ================= goals & badges ================= */
  async function viewGoals(version = routeVersion) {
    let goals = state.goals;
    let badgesData = state.badges;
    try {
      [goals, badgesData] = await Promise.all([api("/api/goals"), api("/api/badges")]);
      state.goals = goals; state.badges = badgesData;
    } catch (e) { /* use cached */ }
    if (version !== routeVersion) return; // navigated away while loading

    const base = state.history.length ? state.history[0] : null;

    $("#view").innerHTML = `
      <div class="page-head">
        <div><h2>Goals &amp; badges</h2>
          <div class="sub">Set a personal target, track it every month, collect badges as you go.</div></div>
      </div>

      <div class="card" style="margin-bottom:16px">
        <h3>➕ Create a sustainability goal</h3>
        <div class="card-sub">${base ? `Your baseline is ${fmt(base.total)} kg CO2e/month (${monthLong(base.month)}) — progress is measured against it.` : "Log a footprint first — then goals can track your progress."}</div>
        <form class="goal-create" id="goal-form" onsubmit="return false">
          <label class="field"><span>Goal type</span>
            <select id="goal-type">
              <option value="total">Monthly target — stay under X kg CO2e</option>
              <option value="reduction">Reduction — cut X% vs my baseline</option>
            </select></label>
          <label class="field"><span id="goal-target-label">Target (kg CO2e / month)</span>
            <input type="number" id="goal-target" min="1" step="1" placeholder="e.g. 800"></label>
          <label class="field"><span>Deadline (optional)</span>
            <input type="month" id="goal-deadline"></label>
          <button class="btn btn-primary" id="goal-submit">Set goal</button>
        </form>
      </div>

      <div class="grid-2">
        <div class="card">
          <h3>🎯 Your goals</h3>
          <div class="card-sub">Live progress from your latest saved footprint</div>
          <div class="goal-list" id="goal-list">
            ${goals.length ? goals.map(goalCardHTML).join("") :
              `<div class="muted" style="font-size:13.5px">No goals yet — create one above to start tracking.</div>`}
          </div>
        </div>
        <div class="card">
          <h3>🏆 Progress snapshot</h3>
          <div class="card-sub">How you're doing overall</div>
          ${progressSnapshotHTML(base)}
        </div>
      </div>

      <div class="section-title">
        <h3>Achievement badges</h3>
        <span class="badge-count">${badgesData ? `${badgesData.earned} / ${badgesData.total} earned` : ""}</span>
      </div>
      <div class="badge-grid">
        ${(badgesData ? badgesData.badges : []).map(b => `
          <div class="badge ${b.earned ? "earned" : ""}">
            ${b.earned ? "" : `<span class="b-lock">🔒</span>`}
            <div class="b-icon">${b.icon}</div>
            <div class="b-name">${esc(b.name)}</div>
            <div class="b-desc">${esc(b.desc)}</div>
            ${!b.earned && b.progress != null ? `
              <div class="b-progress">
                <div class="progress-track"><div class="progress-fill" style="width:${Math.round(b.progress * 100)}%"></div></div>
                <div class="bp-text">${b.current} / ${b.target}</div>
              </div>` : ""}
          </div>`).join("")}
      </div>`;

    // events
    const typeSel = $("#goal-type");
    typeSel.addEventListener("change", () => {
      $("#goal-target-label").textContent = typeSel.value === "total"
        ? "Target (kg CO2e / month)" : "Reduction (% vs baseline)";
      $("#goal-target").placeholder = typeSel.value === "total" ? "e.g. 800" : "e.g. 20";
    });
    $("#goal-form").addEventListener("submit", createGoal);
    bindGoalDeletes(viewGoals);
  }

  function bindGoalDeletes(rerender) {
    document.querySelectorAll("[data-del-goal]").forEach(btn => {
      btn.addEventListener("click", async () => {
        try {
          await api("/api/goals/" + btn.dataset.delGoal, { method: "DELETE" });
          await loadCore();
          toast("Goal deleted");
          rerender();
        } catch (e) { toast(e.message, true); }
      });
    });
  }

  function goalCardHTML(g) {
    const title = g.gtype === "total"
      ? `Stay under ${fmt(g.target)} kg CO2e / month`
      : `Cut emissions by ${fmt(g.target)}% vs baseline`;
    const pct = Math.round(g.progress * 100);
    return `<div class="goal-card ${g.status}">
      <div class="goal-top">
        <span class="goal-title">${esc(title)}</span>
        ${statusPill(g.status)}
      </div>
      <div class="goal-detail">${esc(g.detail)}${g.deadline ? ` · deadline ${monthLong(g.deadline)}` : ""}</div>
      <div class="progress-track"><div class="progress-fill" style="width:${Math.max(2, pct)}%"></div></div>
      <div class="goal-foot">
        <span>${pct}% complete</span>
        <button class="btn btn-ghost btn-sm" data-del-goal="${g.id}">Delete</button>
      </div>
    </div>`;
  }

  function progressSnapshotHTML(base) {
    if (!base || !state.latest) {
      return `<div class="muted" style="font-size:13.5px">Save a footprint to see your progress snapshot.</div>`;
    }
    const latest = state.latest;
    const change = base.total > 0 ? (base.total - latest.total) / base.total * 100 : 0;
    const earned = state.badges ? state.badges.earned : 0;
    const total = state.badges ? state.badges.total : 0;
    return `
      <div class="ring-wrap" style="margin-bottom:16px">
        <div class="ring-box">
          ${Charts.ring(Math.max(0, Math.min(1, change / 25)), { size: 96, color: change > 0 ? "#34d399" : "#fbbf24" })}
          <div class="ring-center">${change > 0 ? "−" : ""}${fmt1(Math.abs(change))}%<small>vs baseline</small></div>
        </div>
        <div>
          <div style="font-weight:800">${change > 0.05 ? "You're reducing! 🎉" : change < -0.05 ? "Footprint is rising" : "Baseline month"}</div>
          <div class="muted" style="font-size:13px;margin-top:4px">${fmt(base.total)} → ${fmt(latest.total)} kg CO2e/month over ${state.history.length} month${state.history.length > 1 ? "s" : ""}</div>
        </div>
      </div>
      <div class="mini-breakdown">
        <div class="mini-row"><span class="mr-dot" style="background:#34d399"></span><span>Badges earned</span><span class="mr-val">${earned} / ${total}</span></div>
        <div class="mini-row"><span class="mr-dot" style="background:#a78bfa"></span><span>Active goals</span><span class="mr-val">${state.goals.filter(g => g.status !== "achieved").length}</span></div>
        <div class="mini-row"><span class="mr-dot" style="background:#fbbf24"></span><span>Goals achieved</span><span class="mr-val">${state.goals.filter(g => g.status === "achieved").length}</span></div>
        <div class="mini-row"><span class="mr-dot" style="background:#38bdf8"></span><span>Months tracked</span><span class="mr-val">${state.history.length}</span></div>
      </div>`;
  }

  async function createGoal(ev) {
    if (ev && ev.preventDefault) ev.preventDefault();
    const gtype = $("#goal-type").value;
    const target = parseFloat($("#goal-target").value);
    const deadline = $("#goal-deadline").value || null;
    if (!target || target <= 0) { toast("Enter a positive target number", true); return; }
    if (gtype === "total" && target < 1) { toast("Monthly target must be at least 1 kg CO2e", true); return; }
    if (gtype === "reduction" && (target < 1 || target > 99)) {
      toast("Reduction target must be between 1% and 99%", true); return;
    }
    try {
      await api("/api/goals", { body: { gtype, target, deadline } });
      await loadCore();
      toast("Goal created 🎯");
      viewGoals();
    } catch (e) { toast(e.message, true); }
  }

  /* ================= community ================= */
  async function viewCommunity(version = routeVersion) {
    const el = $("#view");
    el.innerHTML = `<div class="loading">Loading leaderboard…</div>`;
    let data;
    try { data = await api("/api/leaderboard"); }
    catch (e) {
      if (version !== routeVersion) return;
      el.innerHTML = emptyState("⚠️", "Couldn't load the leaderboard", esc(e.message), "");
      return;
    }
    if (version !== routeVersion) return; // navigated away while loading

    const medals = ["🥇", "🥈", "🥉"];
    el.innerHTML = `
      <div class="page-head">
        <div><h2>🌍 EcoTrack community</h2>
          <div class="sub">Ranked by <b>reduction against each member's own baseline</b> — everyone competes on progress, not on who started smallest. ${data.entries.length} member${data.entries.length === 1 ? "" : "s"} logging footprints.</div></div>
        <div class="page-actions"><a class="btn btn-outline" href="#/goals">My badges →</a></div>
      </div>
      <div class="card" style="padding:0;overflow-x:auto">
        ${data.entries.length ? `
        <table class="board">
          <thead><tr>
            <th>Rank</th><th>Member</th><th class="num">This month (kg)</th>
            <th class="num">Vs baseline</th><th class="num">Months</th><th class="num">Badges</th>
          </tr></thead>
          <tbody>
            ${data.entries.map(e => `
              <tr class="${e.username === data.me ? "me" : ""}">
                <td class="rank-cell">${e.rank <= 3 ? `<span class="medal">${medals[e.rank - 1]}</span>` : "#" + e.rank}</td>
                <td><div class="who">
                  <span class="avatar">${esc((e.display_name || e.username).charAt(0).toUpperCase())}</span>
                  <div><div class="un">${esc(e.display_name)}</div>
                  <div class="dn">@${esc(e.username)}${e.username === data.me ? " · you" : ""}</div></div>
                </div></td>
                <td class="num">${fmt(e.total)}</td>
                <td class="num">${e.reduction == null ? `<span class="pill neutral">baseline</span>`
                  : e.reduction > 0 ? `<span class="pill good">−${fmt1(e.reduction)}%</span>`
                  : e.reduction < 0 ? `<span class="pill bad">+${fmt1(Math.abs(e.reduction))}%</span>`
                  : `<span class="pill neutral">0%</span>`}</td>
                <td class="num">${e.months}</td>
                <td class="num">🏅 ${e.badges}</td>
              </tr>`).join("")}
          </tbody>
        </table>` : `<div style="padding:22px">${emptyState("🏁", "The leaderboard is waiting",
          "Save your first footprint and you'll be ranked #1 — invite friends to register and compete on reduction.",
          `<a class="btn btn-primary" href="#/calculator">Log my footprint</a>`)}</div>`}
      </div>
      <div class="chart-note" style="margin-top:12px">New members show <b>baseline</b> until they have two monthly entries — then their reduction % appears and they climb the ranks.</div>`;
  }

  /* ================= report ================= */
  async function viewReport(version = routeVersion) {
    const el = $("#view");
    el.innerHTML = `<div class="loading">Building your report…</div>`;
    let data;
    try { data = await api("/api/report"); }
    catch (e) {
      if (version !== routeVersion) return;
      el.innerHTML = `<div class="page-head"><div><h2>Sustainability report</h2></div></div>` +
        emptyState("📄", "Report not ready yet", esc(e.message),
          `<a class="btn btn-primary" href="#/calculator">Log a footprint first</a>`);
      return;
    }
    if (version !== routeVersion) return; // navigated away while loading

    const s = data.summary;
    const changeCls = s.change_pct > 0 ? "delta-down" : s.change_pct < 0 ? "delta-up" : "delta-flat";

    el.innerHTML = `
      <div class="page-head no-print">
        <div><h2>Sustainability report</h2>
          <div class="sub">A complete personalized summary — print it, save it as PDF, or download the generated file.</div></div>
      </div>
      <div class="report-toolbar no-print">
        <button class="btn btn-primary" id="print-btn">🖨️ Print / Save as PDF</button>
        <a class="btn btn-outline" href="/api/report/pdf">⬇️ Download PDF file</a>
        <a class="btn btn-ghost" href="#/dashboard">← Back to dashboard</a>
      </div>

      <div class="report-sheet" id="report-print">
        <div class="report-banner">
          <div class="rb-brand">🌿 ECOTRACK · SUSTAINABILITY REPORT</div>
          <h2>${esc(data.user.display_name)}</h2>
          <div class="rb-meta">Generated ${esc(data.generated_at)} &nbsp;·&nbsp; Region: ${esc(data.region.label)}
            &nbsp;·&nbsp; Reporting month: ${monthLong(s.latest_month)} &nbsp;·&nbsp; Months tracked: ${s.months_tracked}</div>
        </div>

        <div class="report-body">
          <section class="report-section">
            <h3>1 · Footprint summary</h3>
            <div class="report-kpis">
              <div class="report-kpi"><div class="rk-label">Total footprint</div>
                <div class="rk-val">${fmt(s.total)}</div><div class="rk-sub">kg CO2e per month</div></div>
              <div class="report-kpi"><div class="rk-label">Baseline</div>
                <div class="rk-val">${fmt(s.baseline)}</div><div class="rk-sub">kg CO2e · first entry</div></div>
              <div class="report-kpi"><div class="rk-label">Change vs baseline</div>
                <div class="rk-val ${changeCls}">${s.change_pct > 0 ? "−" : s.change_pct < 0 ? "+" : ""}${fmt1(Math.abs(s.change_pct))}%</div>
                <div class="rk-sub">${s.change_pct > 0 ? "emissions down" : s.change_pct < 0 ? "emissions up" : "no change yet"}</div></div>
              <div class="report-kpi"><div class="rk-label">Biggest category</div>
                <div class="rk-val" style="font-size:19px">${esc(s.top_category)}</div>
                <div class="rk-sub">${s.top_category_pct.toFixed(0)}% of your footprint</div></div>
            </div>
          </section>

          <section class="report-section">
            <h3>2 · Category-wise emissions</h3>
            <table class="report-table">
              <thead><tr><th>Category</th><th class="bar-cell">Share</th><th class="num">kg CO2e / month</th><th class="num">%</th></tr></thead>
              <tbody>
                ${data.categories.map(c => `<tr>
                  <td><span class="legend-dot" style="display:inline-block;background:${CATS[c.key].color};margin-right:8px"></span>${esc(c.label)}</td>
                  <td class="bar-cell"><div class="report-bar"><div style="width:${Math.max(2, c.pct)}%;background:${CATS[c.key].color}"></div></div></td>
                  <td class="num">${fmt(c.kg)}</td><td class="num">${c.pct.toFixed(1)}%</td></tr>`).join("")}
              </tbody>
            </table>
          </section>

          <section class="report-section">
            <h3>3 · Highest-emitting activities</h3>
            <table class="report-table">
              <thead><tr><th>#</th><th>Activity</th><th>Category</th><th class="num">kg CO2e / month</th></tr></thead>
              <tbody>
                ${data.items.map((i, idx) => `<tr><td>${idx + 1}</td><td>${esc(i.label)}</td>
                  <td>${esc(CATS[i.category].label)}</td><td class="num">${fmt(i.kg)}</td></tr>`).join("")}
              </tbody>
            </table>
          </section>

          <section class="report-section">
            <h3>4 · Personalized recommendations</h3>
            ${data.recommendations.map(r => `<div class="report-rec">
              <div class="rr-title">${r.icon || ""} ${esc(r.title)}</div>
              <div class="rr-detail">${esc(r.detail)}</div>
              ${r.saving_kg > 0 ? `<div class="rr-save">Potential saving: ${fmt(r.saving_kg)} kg CO2e / month</div>` : ""}
            </div>`).join("") || `<div class="muted">No recommendations yet.</div>`}
            <div class="potential-banner">
              🌱 Potential reduction through suggested changes:
              <span>${fmt(data.potential_reduction)} kg CO2e / month</span>
              (${((data.potential_reduction / (s.total || 1)) * 100).toFixed(0)}% of your current footprint — about ${fmt(data.potential_reduction * 12)} kg per year)
            </div>
          </section>

          <section class="report-section">
            <h3>5 · Progress towards sustainability goals</h3>
            ${data.goals.length ? data.goals.map(goalCardHTML).join("") :
              `<div class="muted" style="font-size:13.5px">No goals set yet — <a href="#/goals">create one</a> to start tracking progress.</div>`}
          </section>

          <section class="report-section">
            <h3>6 · Achievements &amp; community standing</h3>
            <div class="report-kpis">
              <div class="report-kpi"><div class="rk-label">Badges earned</div>
                <div class="rk-val">${data.badges.earned} / ${data.badges.total}</div>
                <div class="rk-sub">${esc(data.badges.list.map(b => b.name).join(", ") || "Keep tracking to unlock")}</div></div>
              <div class="report-kpi"><div class="rk-label">Leaderboard rank</div>
                <div class="rk-val">${data.rank ? "#" + data.rank : "—"}</div>
                <div class="rk-sub">${data.rank ? `of ${data.board_size} members` : "ranked once you have 2 months"}</div></div>
              <div class="report-kpi"><div class="rk-label">Months tracked</div>
                <div class="rk-val">${s.months_tracked}</div><div class="rk-sub">consistent monitoring</div></div>
              <div class="report-kpi"><div class="rk-label">Member since</div>
                <div class="rk-val" style="font-size:19px">${esc(data.user.member_since)}</div>
                <div class="rk-sub">@${esc(data.user.username)}</div></div>
            </div>
          </section>

          <div class="report-foot">
            🌿 <b>Methodology:</b> estimates are based on published lifecycle emission factors and vary by region,
            fuel mix and individual circumstances. Electricity factors follow the selected region's grid
            (${esc(data.region.label)}). This report is an estimate for guidance — not a certified measurement.
            &nbsp;·&nbsp; Generated by EcoTrack on ${esc(data.generated_at)}.
          </div>
        </div>
      </div>`;

    $("#print-btn").addEventListener("click", () => window.print());
    bindGoalDeletes(viewReport);
  }

  /* ================= init ================= */
  document.addEventListener("DOMContentLoaded", () => {
    bindAuth();
    showAuth();
    window.addEventListener("hashchange", route);
    api("/api/auth/me")
      .then(u => { state.user = u; return afterLogin(); })
      .catch(() => { /* stay on auth screen */ });
  });
})();
