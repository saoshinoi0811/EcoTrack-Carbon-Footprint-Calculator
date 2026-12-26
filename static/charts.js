/* EcoTrack — dependency-free SVG charts (donut, line, ring) */
window.Charts = (function () {
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function monthShort(m) {
    const [y, mm] = String(m).split("-");
    return (MONTHS[+mm - 1] || mm) + " '" + String(y).slice(2);
  }

  function fmtShort(v) {
    if (v >= 1000) return (v / 1000).toFixed(v >= 10000 ? 0 : 1).replace(/\.0$/, "") + "k";
    return String(Math.round(v));
  }

  function niceMax(v) {
    if (v <= 0) return 100;
    const pow = Math.pow(10, Math.floor(Math.log10(v)));
    const n = v / pow;
    const step = n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10;
    return step * pow;
  }

  function esc(s) {
    return String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  /* ---------- donut: data = [{label, value, color}] ---------- */
  function donut(data, opts) {
    opts = opts || {};
    const size = opts.size || 190;
    const thickness = opts.thickness || 26;
    const r = 70;
    const C = 2 * Math.PI * r;
    const total = data.reduce((s, d) => s + d.value, 0);

    let svg = `<svg viewBox="0 0 200 200" width="${size}" height="${size}" role="img" aria-label="Emission distribution">`;
    svg += `<circle cx="100" cy="100" r="${r}" fill="none" stroke="#1e293b" stroke-width="${thickness}"/>`;
    if (total > 0) {
      let offset = 0;
      for (const d of data) {
        const len = (d.value / total) * C;
        if (len <= 0.0001) continue;
        svg += `<circle cx="100" cy="100" r="${r}" fill="none" stroke="${d.color}" stroke-width="${thickness}" ` +
          `stroke-dasharray="${len.toFixed(3)} ${(C - len).toFixed(3)}" stroke-dashoffset="${(-offset).toFixed(3)}" ` +
          `transform="rotate(-90 100 100)"><title>${esc(d.label)}: ${Math.round(d.value).toLocaleString("en-US")} kg CO2e</title></circle>`;
        offset += len;
      }
    }
    svg += "</svg>";
    return svg;
  }

  /* ---------- line: points = [{month, total}], opts.target optional ---------- */
  function line(points, opts) {
    opts = opts || {};
    if (!points || !points.length) return "";
    const W = 560, H = opts.height || 240;
    const padL = 54, padR = 16, padT = 16, padB = 36;
    const innerW = W - padL - padR, innerH = H - padT - padB;

    const vals = points.map(p => p.total);
    if (opts.target) vals.push(opts.target);
    const max = niceMax(Math.max.apply(null, vals) * 1.15) || 100;

    const x = i => points.length === 1 ? padL + innerW / 2 : padL + (i / (points.length - 1)) * innerW;
    const y = v => padT + innerH - (Math.max(0, v) / max) * innerH;

    let g = "";
    const ticks = 4;
    for (let t = 0; t <= ticks; t++) {
      const v = (max / ticks) * t;
      const yy = y(v);
      g += `<line x1="${padL}" x2="${W - padR}" y1="${yy.toFixed(1)}" y2="${yy.toFixed(1)}" stroke="#1e293b" stroke-width="1"/>`;
      g += `<text x="${padL - 8}" y="${(yy + 4).toFixed(1)}" text-anchor="end" font-size="11" fill="#94a3b8">${fmtShort(v)}</text>`;
    }

    points.forEach((p, i) => {
      const show = points.length <= 8 || i % 2 === 0 || i === points.length - 1;
      if (!show) return;
      g += `<text x="${x(i).toFixed(1)}" y="${H - 12}" text-anchor="middle" font-size="11" fill="#94a3b8">${monthShort(p.month)}</text>`;
    });

    if (opts.target != null) {
      const ty = y(opts.target);
      g += `<line x1="${padL}" x2="${W - padR}" y1="${ty.toFixed(1)}" y2="${ty.toFixed(1)}" stroke="#fb7185" stroke-width="1.6" stroke-dasharray="6 5"/>`;
      g += `<text x="${W - padR}" y="${(ty - 6).toFixed(1)}" text-anchor="end" font-size="10.5" font-weight="700" fill="#fb7185">target ${fmtShort(opts.target)} kg</text>`;
    }

    if (points.length > 1) {
      const dPath = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.total).toFixed(1)}`).join(" ");
      const area = `${dPath} L${x(points.length - 1).toFixed(1)},${padT + innerH} L${x(0).toFixed(1)},${padT + innerH} Z`;
      g += `<path d="${area}" fill="url(#etGrad)"/>`;
      g += `<path d="${dPath}" fill="none" stroke="#34d399" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>`;
    }
    points.forEach((p, i) => {
      g += `<circle cx="${x(i).toFixed(1)}" cy="${y(p.total).toFixed(1)}" r="4.5" fill="#34d399" stroke="#0f172a" stroke-width="2">` +
        `<title>${monthLabelLong(p.month)}: ${Math.round(p.total).toLocaleString("en-US")} kg CO2e</title></circle>`;
    });

    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Monthly emission trend">
      <defs><linearGradient id="etGrad" x1="0" y1="0" x2="0" y2="1">
        <stop offset="0%" stop-color="#34d399" stop-opacity=".28"/>
        <stop offset="100%" stop-color="#34d399" stop-opacity=".02"/>
      </linearGradient></defs>
      ${g}
    </svg>`;
  }

  function monthLabelLong(m) {
    const [y, mm] = String(m).split("-");
    return (MONTHS[+mm - 1] || mm) + " " + y;
  }

  /* ---------- progress ring: pct in 0..1 ---------- */
  function ring(pct, opts) {
    opts = opts || {};
    const size = opts.size || 96;
    const r = 40, C = 2 * Math.PI * r;
    const p = Math.max(0, Math.min(1, pct || 0));
    const color = opts.color || "#34d399";
    return `<svg viewBox="0 0 100 100" width="${size}" height="${size}" role="img" aria-label="${Math.round(p * 100)} percent">
      <circle cx="50" cy="50" r="${r}" fill="none" stroke="#1e293b" stroke-width="10"/>
      <circle cx="50" cy="50" r="${r}" fill="none" stroke="${color}" stroke-width="10" stroke-linecap="round"
        stroke-dasharray="${(p * C).toFixed(2)} ${C.toFixed(2)}" transform="rotate(-90 50 50)"/>
    </svg>`;
  }

  return { donut, line, ring, monthShort };
})();
