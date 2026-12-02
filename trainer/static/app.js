"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const md = (s) => (s ? DOMPurify.sanitize(marked.parse(s)) : "");
const fmt = (v, d = 0) => (v == null || isNaN(v) ? "–" : Number(v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }));
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const todayISO = () => new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const addDays = (iso, n) => { const d = new Date(iso + "T12:00:00"); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
const dayName = (iso, opts = { weekday: "short", month: "short", day: "numeric" }) => new Date(iso + "T12:00:00").toLocaleDateString(undefined, opts);
const localTs = (utc) => { if (!utc) return ""; const d = new Date(utc.replace(" ", "T") + "Z"); return isNaN(d) ? utc : d.toLocaleString([], { month: "2-digit", day: "2-digit", hour: "numeric", minute: "2-digit" }).replace(",", ""); };
const shortDate = (iso) => dayName(iso, { month: "short", day: "numeric" });

// ---------------------------------------------------------------- US units (data is stored metric)
const U = {
  lb: (kg) => (kg == null ? null : kg * 2.20462262),
  kg: (lb) => (lb == null || lb === "" ? null : Number(lb) / 2.20462262),
  mi: (m) => (m == null ? null : m / 1609.344),
  yd: (m) => (m == null ? null : m / 0.9144),
  dist: (m, sport) => (!m ? "" : sport === "swim" ? `${fmt(U.yd(m))} yd` : `${fmt(U.mi(m), 1)} mi`),
  pace: (sec) => (sec == null || !isFinite(sec) ? "" : `${Math.floor(sec / 60)}:${String(Math.round(sec % 60)).padStart(2, "0")}`),
  parsePace: (s) => { if (!s) return null; const [m, sec] = String(s).split(":").map(Number); return sec == null ? m * 60 : m * 60 + sec; },
  dur: (min) => { min = Math.round(min || 0); return min >= 60 ? `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, "0")}m` : `${min} min`; },
};

// ---------------------------------------------------------------- icons
const P = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const ICONS = {
  sun: P('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
  calendar: P('<rect x="3" y="4.5" width="18" height="16" rx="3"/><path d="M8 2.5v4M16 2.5v4M3 10h18"/>'),
  chart: P('<path d="M3 3v18h18"/><path d="M7 15l4-5 3 3 5-7"/>'),
  leaf: P('<path d="M11 20A7 7 0 0 1 4 13c0-6 7-10 16-10 0 9-4 16-10 16"/><path d="M4 20c4-6 8-9 12-11"/>'),
  chat: P('<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20.5l1.4-4.8A8 8 0 1 1 21 12z"/>'),
  gear: P('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>'),
  send: P('<path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4 20-7z"/>'),
  sunrise: P('<path d="M17 18a5 5 0 0 0-10 0"/><path d="M12 2v7M4.2 10.2l1.4 1.4M1 18h2M21 18h2M18.4 11.6l1.4-1.4M23 22H1M8 6l4-4 4 4"/>'),
  flag: P('<path d="M4 22V4M4 4h13l-2 4 2 4H4"/>'),
  left: P('<path d="M15 18l-6-6 6-6"/>'), right: P('<path d="M9 18l6-6-6-6"/>'),
  spark: P('<path d="M12 3l1.9 5.6L19.5 10l-5.6 1.9L12 17.5l-1.9-5.6L4.5 10l5.6-1.4z"/><path d="M19 3v4M17 5h4"/>'),
  target: P('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1"/>'),
  upload: P('<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M17 8l-5-5-5 5M12 3v12"/>'),
  check: P('<path d="M20 6L9 17l-5-5"/>'),
  alert: P('<path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>'),
  heart: P('<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l1 1.1L12 21l7.8-7.5 1-1.1a5.5 5.5 0 0 0 0-7.8z"/>'),
  pulse: P('<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>'),
  moon: P('<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>'),
  battery: P('<rect x="2" y="7" width="17" height="10" rx="2"/><path d="M22 11v2M6 10v4M10 10v4"/>'),
  scale: P('<rect x="3" y="3" width="18" height="18" rx="4"/><path d="M8 9a5 5 0 0 1 8 0l-3 3"/>'),
  watch: P('<circle cx="12" cy="12" r="6"/><path d="M12 9v3l2 1M9 2h6l1 4M9 22h6l1-4"/>'),
  bell: P('<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0"/>'),
  sync: P('<path d="M21 12a9 9 0 0 1-15 6.7L3 16M3 12a9 9 0 0 1 15-6.7L21 8"/><path d="M21 3v5h-5M3 21v-5h5"/>'),
  swim: P('<circle cx="17" cy="6" r="2"/><path d="M5 13l4-4 3 2 3-2"/><path d="M2 18c1.5 0 2.5-1.2 4-1.2s2.5 1.2 4 1.2 2.5-1.2 4-1.2 2.5 1.2 4 1.2 2-1 4-1"/>'),
  bike: P('<circle cx="5.5" cy="16.5" r="3.5"/><circle cx="18.5" cy="16.5" r="3.5"/><path d="M5.5 16.5l4-7h6l3 7M9.5 9.5l3 7h-7M14 6h3"/>'),
  run: P('<circle cx="15" cy="4.5" r="2"/><path d="M8 21l3-6 3 2.5V22M5.5 11.5L8.5 8l4.5 1 2.5 4 3 1M11 15l1.5-6"/>'),
  strength: P('<path d="M6 6v12M18 6v12M3 9v6M21 9v6M6 12h12"/>'),
  rest: P('<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>'),
  brick: P('<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>'),
  other: P('<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>'),
};
const icon = (name) => ICONS[name] || ICONS.other;
function hydrateIcons(root = document) { $$("i[data-icon]", root).forEach((i) => { if (!i.innerHTML) i.innerHTML = icon(i.dataset.icon); }); }
const SPORT_LABEL = { swim: "Swim", bike: "Bike", run: "Run", brick: "Brick", strength: "Strength", rest: "Rest", other: "Other" };
const badge = (sport) => `<span class="sport-badge ${esc(sport)}">${icon(sport)}</span>`;

async function api(path, opts = {}) {
  const r = await fetch(path, { headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}, ...opts });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || r.statusText);
  return data;
}
async function busy(btn, fn) {
  const html = btn.innerHTML; btn.disabled = true;
  if (!btn.classList.contains("send")) btn.textContent = "Working…";
  try { return await fn(); } finally { btn.disabled = false; btn.innerHTML = html; }
}

// ---------------------------------------------------------------- tabs
const TITLES = { today: "Today", plan: "Training plan", trends: "Trends", nutrition: "Nutrition", coach: "Coach", settings: "Settings" };
const loaders = { today: loadToday, plan: loadPlan, trends: loadTrends, nutrition: loadNutrition, coach: loadCoach, settings: loadSettings };
function showTab(name) {
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab").forEach((t) => t.classList.toggle("active", t.id === "tab-" + name));
  $("#page-title").textContent = TITLES[name];
  try { localStorage.setItem("tab", name); } catch {}
  window.scrollTo({ top: 0 });
  loaders[name]().catch((e) => console.error(e));
}
$$("#tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
const activeTab = () => $("#tabs button.active").dataset.tab;

// ---------------------------------------------------------------- charts
const charts = {};
function chartDefaults() {
  Chart.defaults.color = css("--muted");
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
  Chart.defaults.font.size = 11.5;
  Chart.defaults.borderColor = css("--grid");
  Object.assign(Chart.defaults.plugins.legend.labels, { boxWidth: 8, boxHeight: 8, usePointStyle: true, pointStyle: "circle", padding: 16 });
  Object.assign(Chart.defaults.plugins.tooltip, {
    backgroundColor: css("--bg-2"), titleColor: css("--text"), bodyColor: css("--text-2"), borderColor: css("--glass-border"),
    borderWidth: 1, padding: 12, cornerRadius: 12, boxPadding: 4, usePointStyle: true,
  });
  Chart.defaults.maintainAspectRatio = false;
}
function deepMerge(a, b) { for (const k in b) a[k] = b[k] && typeof b[k] === "object" && !Array.isArray(b[k]) ? deepMerge(a[k] || {}, b[k]) : b[k]; return a; }
function draw(id, config) {
  if (charts[id]) charts[id].destroy();
  config.options = deepMerge({
    interaction: { mode: "index", intersect: false },
    scales: { x: { grid: { display: false }, border: { display: false }, ticks: { maxRotation: 0, autoSkipPadding: 18 } },
              y: { grid: { color: css("--grid") }, border: { display: false } } },
  }, config.options || {});
  charts[id] = new Chart(document.getElementById(id), config);
}
const lineSeries = (label, data, color, extra = {}) => ({ label, data, borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 0, pointHoverRadius: 4, tension: 0.3, spanGaps: true, ...extra });
function areaFill(color) {
  return (ctx) => {
    const { chartArea, ctx: c } = ctx.chart;
    if (!chartArea) return "transparent";
    const g = c.createLinearGradient(0, chartArea.top, 0, chartArea.bottom);
    g.addColorStop(0, color + "40"); g.addColorStop(1, color + "00");
    return g;
  };
}
function rolling(arr, n) { return arr.map((_, i) => { const w = arr.slice(Math.max(0, i - n + 1), i + 1).filter((v) => v != null); return w.length ? w.reduce((a, b) => a + b, 0) / w.length : null; }); }

// ---------------------------------------------------------------- small SVG widgets
function sparkline(values, color) {
  const pts = values.map((v, i) => [i, v]).filter(([, v]) => v != null);
  if (pts.length < 2) return `<svg class="spark"></svg>`;
  const W = 160, H = 34, xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const sx = (x) => ((x - x0) / (x1 - x0 || 1)) * (W - 6) + 3, sy = (y) => H - 4 - ((y - y0) / (y1 - y0 || 1)) * (H - 10);
  const d = pts.map(([x, y], i) => `${i ? "L" : "M"}${sx(x).toFixed(1)},${sy(y).toFixed(1)}`).join("");
  const id = "sg" + Math.random().toString(36).slice(2, 8);
  const [lx, ly] = pts[pts.length - 1];
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
    <stop offset="0" stop-color="${color}" stop-opacity=".28"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
    <path d="${d}L${sx(lx).toFixed(1)},${H}L${sx(x0).toFixed(1)},${H}Z" fill="url(#${id})"/><path d="${d}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>`;
}
function ring(value, target, label, color, unit) {
  const pct = target ? (value || 0) / target : 0, r = 40, C = 2 * Math.PI * r, shown = Math.min(pct, 1);
  const col = pct > 1.1 ? css("--warn") : color;
  return `<div class="ring"><svg viewBox="0 0 100 100">
      <circle cx="50" cy="50" r="${r}" fill="none" stroke="${css("--line")}" stroke-width="9"/>
      <circle cx="50" cy="50" r="${r}" fill="none" stroke="${col}" stroke-width="9" stroke-linecap="round"
        stroke-dasharray="${(C * shown).toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 50 50)" style="transition:stroke-dasharray .8s ease"/>
      <text x="50" y="50" text-anchor="middle" font-size="19" font-weight="750" fill="${css("--text")}">${value == null ? "–" : Math.round(pct * 100) + "%"}</text>
      <text x="50" y="65" text-anchor="middle" font-size="9.5" fill="${css("--muted")}">of ${fmt(target)} ${unit}</text></svg>
    <div class="r-label">${label}</div><div class="r-sub">${value == null ? "not logged" : fmt(value) + " " + unit + " eaten"}</div></div>`;
}
const FORM_ZONES = [[-40, -30, "#ef7a7a", "Overreaching"], [-30, -10, "#4cc47e", "Productive training"], [-10, 5, "#8a8f9e", "Neutral"], [5, 25, "#3987e5", "Fresh"]];
const formZone = (tsb) => (tsb == null ? null : tsb < -40 ? FORM_ZONES[0] : tsb >= 25 ? FORM_ZONES[3] : FORM_ZONES.find(([a, b]) => tsb >= a && tsb < b));
function formGauge(tsb) {
  const min = -40, max = 25, R = 80, cx = 100, cy = 100;
  const ang = (v) => Math.PI * (1 - (Math.max(min, Math.min(max, v)) - min) / (max - min));
  const pt = (v, r = R) => [cx + r * Math.cos(ang(v)), cy - r * Math.sin(ang(v))];
  const arc = (a, b, color) => { const [x1, y1] = pt(a), [x2, y2] = pt(b); return `<path d="M${x1.toFixed(1)},${y1.toFixed(1)} A${R},${R} 0 0 1 ${x2.toFixed(1)},${y2.toFixed(1)}" stroke="${color}" stroke-width="12" fill="none"/>`; };
  const z = formZone(tsb);
  const [nx, ny] = tsb == null ? [cx, cy - R + 24] : pt(tsb, R - 24);
  return `<svg viewBox="0 -6 200 158" role="img" aria-label="Form ${tsb ?? "unknown"}">
    ${FORM_ZONES.map(([a, b, c]) => arc(a + 0.5, b - 0.5, c)).join("")}
    <line x1="${cx}" y1="${cy}" x2="${nx.toFixed(1)}" y2="${ny.toFixed(1)}" stroke="${css("--text")}" stroke-width="3" stroke-linecap="round"/>
    <circle cx="${cx}" cy="${cy}" r="6" fill="${css("--text")}"/>
    <text x="${cx}" y="${cy + 30}" text-anchor="middle" font-size="24" font-weight="800" fill="${css("--text")}">${tsb == null ? "–" : (tsb > 0 ? "+" : "") + Math.round(tsb)}</text>
    <text x="${cx}" y="${cy + 47}" text-anchor="middle" font-size="11" font-weight="650" fill="${z ? z[2] : css("--text-2")}">${z ? "Form · " + z[3] : "Form"}</text>
  </svg>`;
}
function phaseTrack(daysToRace) {
  if (daysToRace == null) return `<div class="muted small">Set your race date in Settings to see your season timeline.</div>`;
  const phases = [["Base", 10], ["Build", 12], ["Peak", 5], ["Taper", 3]], total = 30;
  const weeksIn = Math.max(0, Math.min(total, total - daysToRace / 7));
  let acc = 0;
  const segs = phases.map(([n, w]) => { const s = acc, e = (acc += w); return { n, w, st: weeksIn >= e ? "done" : weeksIn >= s ? "cur" : "" }; });
  return `<div class="phase-bar">${segs.map((s) => `<span class="${s.st}" style="flex:${s.w}"></span>`).join("")}</div>
    <div class="phase-labels">${segs.map((s) => `<span class="${s.st}" style="flex:${s.w}">${s.n}</span>`).join("")}</div>`;
}

// ---------------------------------------------------------------- status / chrome
let STATUS = null;
async function loadStatus() {
  STATUS = await api("/api/status");
  const msgs = [];
  if (STATUS.demo) msgs.push("Showing <b>demo data</b>. Run <code>python -m trainer.cli clear-demo</code> once your accounts are connected.");
  if (!STATUS.claude) msgs.push("No Anthropic API key set — plans and summaries use the rule-based coach. Add <code>ANTHROPIC_API_KEY</code> to <code>.env</code>.");
  if (!STATUS.garmin && !STATUS.demo) msgs.push("Garmin not connected. Run <code>python -m trainer.cli garmin-key</code>.");
  $("#banner").hidden = !msgs.length;
  $("#banner").innerHTML = msgs.join("<br>");
  const dot = (on, label) => `<div><span class="dot ${on ? "on" : ""}"></span>${label}</div>`;
  $("#side-foot").innerHTML = dot(STATUS.garmin, "Garmin") + dot(STATUS.cronometer_auto, "Cronometer") + dot(STATUS.claude, "Claude coach") + dot(STATUS.ntfy, "Push");
  const last = STATUS.last_syncs.find((s) => s.source === "garmin" && s.status !== "error");
  $("#top-right").innerHTML = (last ? `<span class="chip">Garmin synced ${esc(localTs(last.at))}</span>` : "")
    + `<button class="btn ghost sm" id="quick-sync"><i data-icon="sync"></i> Sync</button>`;
  hydrateIcons($("#top-right"));
  $("#quick-sync").onclick = (ev) => busy(ev.currentTarget, async () => {
    try { await api("/api/sync/garmin?days=3", { method: "POST" }); } catch (e) { alert(e.message); }
    await loadStatus(); loaders[activeTab()]();
  });
}

// ---------------------------------------------------------------- today
function workoutCard(w) {
  const el = document.createElement("div");
  el.className = "workout";
  const meta = w.sport === "rest" ? ["Recovery day"] : [w.display_sub || U.dur(w.duration_min), `TSS ${fmt(w.target_tss)}`];
  el.innerHTML = `${badge(w.sport)}<div class="w-body">
    <div class="t">${esc(w.display_title || w.title)}<span class="status ${esc(w.status)}">${esc(w.status)}</span></div>
    <div class="meta">${meta.map((m) => `<span>${esc(m)}</span>`).join("")}</div>
    ${(w.bullets || []).length ? `<div class="d">${w.bullets.slice(0, 2).map(esc).join(" · ")}</div>` : ""}</div>`;
  el.addEventListener("click", () => openWorkout(w));
  return el;
}

function kcalBreakdown(tg) {
  const k = tg.kcal_source;
  if (!k) return "";
  if (tg.coach_set) {
    const f = tg.formula || {};
    return `<div class="kcal-breakdown coach-set"><i data-icon="spark"></i><span><b>Set by your coach:</b> ${esc(tg.coach_set.reason)}
      <br>Calories = projected burn today <b>${fmt(tg.coach_set.projected_burn)}</b>${tg.coach_set.offset ? ` + <b>${fmt(tg.coach_set.offset)}</b> from your coach` : ""}${tg.kcal > tg.coach_set.projected_burn + (tg.coach_set.offset || 0) + 20 ? " (raised to fit your carbs and protein)" : ""}. It updates as Garmin syncs.
      <br><span class="muted">App estimate from your Garmin burn and training: ${fmt(f.kcal)} kcal · ${fmt(f.carbs_g)} g carbs · ${fmt(f.protein_g)} g protein · ${fmt(f.fat_g)} g fat.</span>
      <button type="button" class="link-btn" data-clear-targets="${esc(tg.date)}">Use app estimate instead</button></span></div>`;
  }
  const parts = k.method === "garmin"
    ? [[k.bmr, `resting${k.bmr_source === "garmin" ? " (Garmin)" : ""}`], k.rest_of_day ? [k.rest_of_day, "usual movement still to come today"] : null, [k.active, (k.live ? "active so far" : "active") + (k.swim_added ? ` (Garmin ${fmt(k.garmin_active)} + ${fmt(k.swim_added)} from workouts the watch hasn't uploaded to your daily total yet)` : " (Garmin)")], k.planned_remaining ? [k.planned_remaining, "planned sessions still to do"] : null]
    : [[k.bmr, "resting (estimate)"], [k.daily_activity, "daily activity (estimate)"], k.training ? [k.training, "training"] : null];
  if (k.adjust) parts.push([k.adjust, "your goal adjustment"]);
  const txt = parts.filter(Boolean).map(([v, l], i) => `${i ? (v < 0 ? " − " : " + ") : ""}<b>${fmt(Math.abs(v))}</b> ${l}`).join("");
  const watch = k.live && k.garmin_total_so_far
    ? `<br>Garmin says burned today: <b>${fmt(k.garmin_total_so_far)}</b>${k.data_through ? ` as of <b>${new Date(k.data_through).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}</b> (open Garmin Connect on your phone to update it)` : ""}. This target covers your <b>whole day</b>.` : "";
  const pre = k.preload
    ? `<br><b>Carb-loading for tomorrow's ${esc(k.preload.for)}:</b> +${fmt(k.preload.extra_carbs_g)} g carbs today${k.carb_extra_kcal ? `, which puts you <b>${fmt(k.carb_extra_kcal)} kcal</b> above what you burn` : ""}.`
    : (k.carb_extra_kcal ? `<br>Includes <b>${fmt(k.carb_extra_kcal)} kcal</b> above your burn to cover today's carb and protein targets.` : "");
  return `<div class="kcal-breakdown"><i data-icon="${k.method === "garmin" ? "watch" : "spark"}"></i><span>Calorie target = ${txt}${k.live ? " · updates with each Garmin sync" : ""}${watch}${pre}</span></div>`;
}

let tdDay = null; // null = today
async function loadToday() {
  const day = tdDay || todayISO();
  const [t, tr] = await Promise.all([api(`/api/today?day=${day}`), api(`/api/trends?days=14&end=${day}`)]);
  $("#td-label").textContent = t.is_today ? "Today · " + dayName(day, { weekday: "long", month: "short", day: "numeric" }) : dayName(day, { weekday: "long", month: "long", day: "numeric" });
  $("#td-next").disabled = t.is_today;
  $("#td-today").hidden = t.is_today;
  $("#page-title").textContent = t.is_today ? "Today" : dayName(day, { weekday: "long", month: "short", day: "numeric" });
  const p = t.profile, f = t.fitness || {}, w = t.wellness || {}, b = t.baselines;
  const hr = new Date().getHours();
  $("#hero-greeting").textContent = t.is_today ? `${hr < 12 ? "Good morning" : hr < 18 ? "Good afternoon" : "Good evening"}${p.name ? ", " + p.name.split(" ")[0] : ""}` : `Looking back · ${dayName(day, { weekday: "long" })}`;
  $("#cd-days").textContent = t.days_to_race != null ? t.days_to_race : "–";
  $("#cd-label").textContent = t.days_to_race != null ? `days to race · ${Math.floor(t.days_to_race / 7)} weeks` : "set your race date in Settings";
  $("#race-name").textContent = p.race_name ? `${p.race_name}${p.race_date ? " · " + dayName(p.race_date, { month: "long", day: "numeric", year: "numeric" }) : ""}` : "";
  $("#phase-track").innerHTML = phaseTrack(t.days_to_race);
  const formNow = f.tsb_adj ?? f.tsb;
  $("#form-gauge").innerHTML = formGauge(formNow) + `<div class="gauge-hint"><i data-icon="spark"></i>Recovery-adjusted${f.tsb != null && f.tsb_adj != null ? ` · TSS only: ${f.tsb > 0 ? "+" : ""}${Math.round(f.tsb)}` : ""} · tap to see why</div>`;
  $("#hero-stats").innerHTML = [["Fitness", f.ctl, "--ctl"], ["Fatigue", f.atl_adj ?? f.atl, "--atl"], ["Readiness", t.readiness ? t.readiness.score : null, "--tsb"], ["Compliance", t.compliance.pct != null ? t.compliance.pct + "%" : null, null]]
    .map(([l, v, c]) => `<div class="hero-stat"><b>${typeof v === "number" ? fmt(v) : v ?? "–"}</b><span>${c ? `<i class="sw" style="background:${css(c)}"></i>` : ""}${l}</span></div>`).join("");

  const wl = tr.wellness, series = (k, fn = (x) => x) => wl.map((x) => (x[k] == null ? null : fn(x[k])));
  const delta = (v, base, higherIsBad) => {
    if (v == null || base == null) return ["", ""];
    const d = v - base, bad = higherIsBad ? d > 3 : d < -0.1 * base;
    return [`${d >= 0 ? "+" : ""}${fmt(d, Math.abs(d) < 10 ? 1 : 0)} vs 4-wk avg`, bad ? "warn" : "good"];
  };
  const [hrvTxt, hrvCls] = delta(w.hrv, b.hrv), [rhrTxt, rhrCls] = delta(w.resting_hr, b.resting_hr, true);
  const lastWeight = t.targets.weight_kg ?? w.weight_kg ?? [...wl].reverse().find((x) => x.weight_kg)?.weight_kg;
  const rdy = t.readiness, rdyParts = rdy ? Object.entries(rdy.parts).sort((a, b) => a[1] - b[1]) : [];
  const partName = { hrv: "HRV", rhr: "resting HR", sleep: "sleep", bb: "Body Battery" };
  const kpis = [
    ["readiness", "Readiness", "spark", rdy ? rdy.score : null, "/100",
      rdy ? (rdy.score >= 60 ? `well recovered · best: ${partName[rdyParts[rdyParts.length - 1][0]]}` : rdy.score >= 40 ? "normal" : `low · ${partName[rdyParts[0][0]]} is down`) : "not enough data yet",
      rdy ? (rdy.score >= 40 ? "good" : "warn") : "", tr.fitness.filter((x) => !x.projected).map((x) => x.readiness), css("--tsb")],
    ["hrv", "HRV", "pulse", w.hrv, "ms", hrvTxt || (w.hrv_status || "").toLowerCase(), hrvCls, series("hrv"), css("--ctl")],
    ["resting_hr", "Resting HR", "heart", w.resting_hr, "bpm", rhrTxt, rhrCls, series("resting_hr"), css("--atl")],
    ["sleep_hours", "Sleep", "moon", w.sleep_hours, "h", w.sleep_score ? `score ${fmt(w.sleep_score)}` : "", "", series("sleep_hours"), css("--tsb"), 1],
    ["body_battery_high", "Body Battery", "battery", w.body_battery_high, "", "peak today", "", series("body_battery_high"), css("--run")],
    ["weight_kg", "Weight", "scale", t.targets.weight_lb ?? (lastWeight == null ? null : Math.round(U.lb(lastWeight) * 10) / 10), "lb", "current", "", series("weight_kg", U.lb), css("--bike"), 1],
  ];
  $("#kpis").innerHTML = kpis.map(([key, l, ic, v, unit, sub, cls, sp, col, dp]) => `<div class="glass kpi" data-metric="${key}" role="button" tabindex="0" aria-label="Open ${l} details">
      <div class="k-top"><span class="label"><i data-icon="${ic}"></i>${l}</span><i data-icon="right" class="open"></i></div>
      <div class="value">${v == null ? "–" : fmt(v, dp || 0)}${v != null && unit ? `<small>${unit}</small>` : ""}</div>
      <div class="sub ${cls}">${esc(sub) || "&nbsp;"}</div>${sparkline(sp, col)}</div>`).join("");

  $("#today-flags").innerHTML = t.flags.map((x) => `<div class="flag"><i data-icon="alert"></i><span>${esc(x)}</span></div>`).join("");
  const list = $("#today-workouts");
  list.innerHTML = t.workouts.length ? "" : `<div class="empty">Nothing planned ${t.is_today ? "today" : "this day"}.${t.is_today ? " Build a plan on the Plan tab." : ""}</div>`;
  t.workouts.forEach((x) => list.appendChild(workoutCard(x)));
  const planned = t.workouts.reduce((s, x) => s + (x.duration_min || 0), 0);
  $("#today-load").textContent = planned ? `${U.dur(planned)} · TSS ${fmt(t.workouts.reduce((s, x) => s + (x.target_tss || 0), 0))}` : "Rest";
  $("#today-acts").innerHTML = t.activities.length ? `<h3>Recorded on Garmin · tap for details</h3>` + t.activities.map((a) =>
    `<div class="act-row" data-aid="${esc(a.id)}">${badge(a.sport)}<span style="flex:1">${esc(a.name)}</span><span>${U.dur(a.duration_s / 60)}</span>${a.sport === "strength" ? "" : `<span>${U.dist(a.distance_m, a.sport)}</span>`}<span class="chip">TSS ${fmt(a.tss)}</span></div>`).join("") : "";
  $$("#today-acts .act-row").forEach((r) => (r.onclick = () => openActivity(r.dataset.aid)));

  const tg = t.targets, n = t.nutrition || {};
  $("#daytype").textContent = tg.day_type + (tg.custom_goals ? " · custom goals" : "");
  $("#macro-rings").innerHTML = ring(n.kcal, tg.kcal, "Calories", css("--ctl"), "kcal") + ring(n.carbs_g, tg.carbs_g, "Carbs", css("--bike"), "g")
    + ring(n.protein_g, tg.protein_g, "Protein", css("--run"), "g") + ring(n.fat_g, tg.fat_g, "Fat", css("--strength"), "g");
  const sodPct = tg.sodium_mg ? Math.min(100, (100 * (n.sodium_mg || 0)) / tg.sodium_mg) : 0;
  $("#fuel-extra").innerHTML = `<div class="fuel-line"><span>Sodium</span><span><b>${fmt(n.sodium_mg)}</b> / ${fmt(tg.sodium_mg)} mg</span></div>
    <div class="bar"><span style="width:${sodPct}%"></span></div>
    <div class="fuel-line"><span>Fluid target</span><span><b>~${fmt(tg.fluid_oz)} oz</b> · carbs ${fmt(tg.carbs_g_per_lb, 1)} g/lb at ${fmt(tg.weight_lb, 1)} lb</span></div>
    ${kcalBreakdown(tg)}
    <ul class="tips">${tg.fueling.map((x) => `<li>${esc(x)}</li>`).join("")}${t.nutrition ? "" : "<li>No food logged for today yet.</li>"}</ul>`;
  $("#morning").innerHTML = md(t.morning?.content);
  $("#evening").innerHTML = md(t.evening?.content);
  $$("#kpis .kpi").forEach((k) => { k.onclick = () => openMetric(k.dataset.metric); k.onkeydown = (e) => { if (e.key === "Enter") openMetric(k.dataset.metric); }; });
  $(".hero-right").onclick = () => openMetric("form");
  hydrateIcons($("#tab-today"));
}

$("#td-prev").addEventListener("click", () => { tdDay = addDays(tdDay || todayISO(), -1); loadToday(); });
$("#td-next").addEventListener("click", () => { const n = addDays(tdDay || todayISO(), 1); tdDay = n >= todayISO() ? null : n; loadToday(); });
$("#td-today").addEventListener("click", () => { tdDay = null; loadToday(); });

$$("[data-report]").forEach((btn) => btn.addEventListener("click", () => busy(btn, async () => {
  try {
    const r = await api(`/api/reports/${btn.dataset.report}?send=${btn.dataset.send ? "true" : "false"}`, { method: "POST" });
    $(btn.dataset.report === "morning" ? "#morning" : "#evening").innerHTML = md(r.content);
    if (btn.dataset.send && r.sent === false) alert("Report written, but the push failed. Check NTFY_TOPIC in .env.");
  } catch (e) { alert(e.message); }
})));

// coach chat: your message appears instantly, then a typing bubble until the coach answers
function chatBubble(cls, html) {
  const el = document.createElement("div");
  el.className = "msg " + cls;
  el.innerHTML = html;
  const th = $("#thread");
  $(".empty", th)?.remove();
  th.appendChild(el);
  th.scrollTop = th.scrollHeight;
  return el;
}
const nowLabel = () => new Date().toLocaleString([], { month: "2-digit", day: "2-digit", hour: "numeric", minute: "2-digit" }).replace(",", "");
$("form.composer[data-scope=coach]").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = ev.currentTarget, ta = $("textarea", form), btn = $("button", form);
  const text = ta.value.trim();
  if (!text || btn.disabled) return;
  ta.value = ""; ta.disabled = true; btn.disabled = true;
  chatBubble("athlete", `${esc(text)}<div class="when">${nowLabel()}</div>`);
  const typing = chatBubble("coach typing", "<span></span><span></span><span></span>");
  try {
    const r = await api("/api/comments", { method: "POST", body: JSON.stringify({ text, date: todayISO() }) });
    const notes = [r.changed_dates.length ? `✓ Plan updated for ${r.changed_dates.map(shortDate).join(", ")}` : "", (r.target_days || []).length ? `✓ Nutrition targets set for ${r.target_days.map(shortDate).join(", ")}` : r.nutrition_goals_changed ? "✓ Nutrition goals updated" : ""].filter(Boolean);
    typing.className = "msg coach";
    typing.innerHTML = `${esc(r.reply)}${notes.map((n) => `<span class="note">${esc(n)}</span>`).join("")}<div class="when">${nowLabel()}</div>`;
  } catch (e) {
    typing.className = "msg coach err";
    typing.textContent = "Couldn't reach the coach: " + e.message;
  } finally {
    ta.disabled = false; btn.disabled = false; ta.focus();
    $("#thread").scrollTop = $("#thread").scrollHeight;
  }
});
$("form.composer[data-scope=coach] textarea").addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form.requestSubmit(); }
});

// other composers (nutrition goals) — Cmd/Ctrl+Enter sends
$$("form.composer:not([data-scope=coach])").forEach((form) => {
  const ta = $("textarea", form);
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) form.requestSubmit(); });
  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const out = form.nextElementSibling, btn = $("button", form);
    let text = ta.value.trim();
    if (!text) return;
    if (form.dataset.scope === "nutrition") text = "[About my nutrition goals] " + text;
    await busy(btn, async () => {
      try {
        const r = await api("/api/comments", { method: "POST", body: JSON.stringify({ text, date: todayISO() }) });
        out.className = "reply";
        const extra = [r.changed_dates.length ? `Plan updated for ${r.changed_dates.map(shortDate).join(", ")}.` : "", r.nutrition_goals_changed ? "Nutrition goals updated." : ""].filter(Boolean).join(" ");
        out.textContent = r.reply + (extra ? "\n\n✓ " + extra : "");
        ta.value = "";
        if (form.dataset.scope === "coach") loadCoach();
        if (form.dataset.scope === "nutrition" && r.nutrition_goals_changed) { loadGoals(); loadIntake(); }
        if (form.dataset.scope === "today" && (r.changed_dates.length || r.nutrition_goals_changed)) loadToday();
      } catch (e) { out.className = "reply err"; out.textContent = e.message; }
    });
  });
});

// ---------------------------------------------------------------- workout dialog
let currentWorkout = null;
function openWorkout(w) {
  currentWorkout = w;
  $("#wd-icon").className = `sport-badge lg ${w.sport}`;
  $("#wd-icon").innerHTML = icon(w.sport);
  $("#wd-title").textContent = w.display_title || w.title;
  $("#wd-meta").textContent = [dayName(w.date, { weekday: "long", month: "short", day: "numeric" }), w.display_sub, w.status !== "planned" ? w.status : ""].filter(Boolean).join(" · ");
  const items = (w.bullets && w.bullets.length ? w.bullets : [w.description || "No details for this session."]).map((x) => `<li>${esc(x)}</li>`);
  if (w.activity_id) items.push(`<li>Completed ✓ <button type="button" class="done-link" id="wd-open-act">see what you did</button></li>`);
  $("#wd-bullets").innerHTML = items.join("");
  const link = $("#wd-open-act");
  if (link) link.onclick = () => { $("#wdialog").close(); openActivity(w.activity_id); };
  $("#wdialog").showModal();
}
$$("#wform [data-status]").forEach((b) => b.addEventListener("click", async () => {
  await api(`/api/workouts/${currentWorkout.id}`, { method: "PATCH", body: JSON.stringify({ status: b.dataset.status }) });
  $("#wdialog").close();
  loaders[activeTab()]();
}));


// ---------------------------------------------------------------- activity detail view
const HR_ZONE_COLORS = ["#7c8296", "#3987e5", "#199e70", "#d95926", "#ef7a7a"];
const PWR_ZONE_COLORS = ["#7c8296", "#3987e5", "#199e70", "#e0a640", "#d95926", "#ef7a7a", "#d55181"];
function zoneBar(secs, colors, names) {
  const total = secs.reduce((a, b) => a + b, 0) || 1;
  return `<div class="zone-bar">${secs.map((v, i) => (v ? `<span style="flex:${v};background:${colors[i]}" title="${names[i]}: ${U.dur(v / 60)}"></span>` : "")).join("")}</div>
    <div class="zone-legend">${secs.map((v, i) => `<span><i style="background:${colors[i]}"></i>${names[i]} ${U.dur(v / 60)} · ${Math.round((100 * v) / total)}%</span>`).join("")}</div>`;
}
async function openActivity(id) {
  const d = await api(`/api/activities/${encodeURIComponent(id)}`);
  const a = d.activity;
  $("#ad-icon").className = `sport-badge lg ${a.sport}`;
  $("#ad-icon").innerHTML = icon(a.sport);
  $("#ad-title").textContent = a.name;
  const t = a.start_time ? new Date(a.start_time.replace(" ", "T")) : null;
  $("#ad-meta").textContent = [dayName(a.date, { weekday: "long", month: "long", day: "numeric" }), t ? t.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) : "", d.location, (d.type || "").replace(/_/g, " ")].filter(Boolean).join(" · ");
  let html = `<div class="stat-grid">${d.stats.map((x) => `<div class="md-stat"><div class="k">${esc(x.label)}</div><div class="v" style="font-size:17px">${esc(x.value)}</div></div>`).join("")}</div>`;
  if (d.hr_zones) html += `<div class="detail-sec"><div class="eyebrow">Time in heart-rate zones</div>${zoneBar(d.hr_zones, HR_ZONE_COLORS, ["Z1", "Z2", "Z3", "Z4", "Z5"])}</div>`;
  if (d.power_zones) html += `<div class="detail-sec"><div class="eyebrow">Time in power zones</div>${zoneBar(d.power_zones, PWR_ZONE_COLORS, d.power_zones.map((_, i) => "Z" + (i + 1)))}</div>`;
  if (d.power_curve) html += `<div class="detail-sec"><div class="eyebrow">Best power</div><div class="chip-row">${d.power_curve.map((p) => `<span class="chip">${p.label}: <b>${p.watts} W</b></span>`).join("")}</div></div>`;
  if (d.plan) html += `<div class="detail-sec"><div class="eyebrow">Planned</div><div class="plan-box"><b>${esc(d.plan.title)}</b> · ${U.dur(d.plan.duration_min)} · ${esc(d.plan.intensity)}<br>${esc(d.plan.description || "")}</div></div>`;
  html += `<div class="detail-sec"><div class="eyebrow">Insights</div><ul class="insights">${d.insights.map((x) => `<li>${md(x)}</li>`).join("")}</ul></div>`;
  html += `<div class="detail-sec"><div class="eyebrow">Coach's take</div><div id="ad-coach" class="report">${d.coach ? md(d.coach.content) : ""}</div>
    ${d.coach ? "" : d.can_ask_coach ? `<button type="button" class="btn primary sm" id="ad-ask"><i data-icon="spark"></i> Get the coach's analysis</button>` : `<div class="muted small">Add an Anthropic API key to get the coach's analysis.</div>`}</div>`;
  $("#ad-body").innerHTML = html;
  hydrateIcons($("#adialog"));
  const ask = $("#ad-ask");
  if (ask) ask.onclick = () => busy(ask, async () => {
    try { const r = await api(`/api/activities/${encodeURIComponent(id)}/insight`, { method: "POST" }); $("#ad-coach").innerHTML = md(r.content); ask.remove(); }
    catch (e) { $("#ad-coach").innerHTML = `<div class="reply err">${esc(e.message)}</div>`; }
  });
  if (!$("#adialog").open) $("#adialog").showModal();
}

// ---------------------------------------------------------------- metric detail view
const METRICS = {
  hrv: { title: "HRV", unit: "ms", digits: 0, color: "--ctl",
    explain: `<b>Heart-rate variability</b> is the variation between heartbeats, measured by your watch overnight. Compare it to <b>your own</b> normal, not to other people.
      <br><br>Higher than usual generally means you've recovered. More than about <b>10% below your 4-week average</b> often signals fatigue, illness, poor sleep, alcohol or stress, so ease off intensity that day. One low night isn't a problem; several in a row is.` },
  resting_hr: { title: "Resting heart rate", unit: "bpm", digits: 0, color: "--atl",
    explain: `Your lowest heart rate during the day and night. As aerobic fitness builds it usually drifts <b>down</b> over months.
      <br><br>A jump of <b>5+ bpm above your 4-week average</b> is an early warning of fatigue, illness, dehydration or heat stress. It's worth an easy day.` },
  sleep_hours: { title: "Sleep", unit: "h", digits: 1, color: "--tsb", second: ["sleep_score", "Sleep score"],
    explain: `Total sleep from your watch. During Ironman training most athletes need <b>7.5-9 hours</b>, more in big training weeks. Sleep is when most adaptation happens.
      <br><br>Under 6.5 h is flagged on your Today page. Garmin's sleep score (0-100) is shown above the chart.` },
  body_battery_high: { title: "Body Battery", unit: "", digits: 0, color: "--strength",
    explain: `Garmin's 0-100 estimate of your energy reserves, built from HRV, stress, sleep and activity. This chart shows each day's <b>peak</b>, which is how well you recharged overnight.
      <br><br>A peak regularly under about 60 means you aren't recovering fully between sessions.` },
  weight_kg: { title: "Weight", unit: "lb", digits: 1, color: "--ctl", conv: (v) => U.lb(v),
    explain: `Your weigh-ins in pounds. Day-to-day changes are mostly water and glycogen, which swing several pounds after big training days or high-carb meals, so watch the <b>7-day average</b> rather than single readings.
      <br><br>For an Ironman, losing more than about 0.5-1 lb per week during heavy training usually costs performance.` },
  readiness: { title: "Readiness", unit: "/100", digits: 0, color: "--tsb",
    explain: `<b>Readiness</b> compares last night's numbers with <b>your own</b> previous 60 days: HRV (35%), resting heart rate (25%, lower is better), sleep (25%, vs. your norm and a 7.5 h need) and Body Battery peak (15%). <b>50 is your normal</b>; 65+ means unusually well recovered, under 35 means clearly run down.
      <br><br>It changes how much your training counts toward fatigue: on a low-readiness day the same workout counts for up to 40% more, and on a very good day slightly less. <b>Energy availability</b> (food eaten minus exercise calories, per kg of fat-free mass) works the same way: under 30 adds fatigue, because under-fueled training is harder to recover from.` },
  form: { title: "Form (recovery-adjusted)", unit: "", digits: 0,
    explain: `Every workout gets a <b>Training Stress Score (TSS)</b>: roughly, 100 = one hour as hard as you can sustain.
      <div class="zones">
        <div class="zone"><span class="sw" style="background:#3987e5"></span><b>Fitness (CTL)</b>: your average daily load over ~6 weeks, i.e. how much training your body is adapted to. You want this to climb steadily toward race day.</div>
        <div class="zone"><span class="sw" style="background:#d95926"></span><b>Fatigue (ATL)</b>: your average daily load over the last ~7 days, i.e. how much you've done lately.</div>
        <div class="zone"><span class="sw" style="background:#199e70"></span><b>Form (TSB)</b> = fitness − fatigue. Negative means you're carrying fatigue from recent training.</div>
      </div>
      <br><b>Recovery-adjusted:</b> standard models (TrainingPeaks, Intervals.icu) treat a TSS of 100 the same whether you slept 5 hours or 9. Here each day's TSS is scaled by your <b>readiness</b> (HRV, resting HR, sleep, Body Battery vs. your own baseline) and <b>energy availability</b> before it adds to fatigue: ×0.90 on a great day, up to ×1.40 when you're run down or under-fueled. Fitness still builds from the work you actually did. The faint lines show the plain TSS-only version for comparison.
      <br>How to read form:
      <div class="zones">
        <div class="zone"><span class="sw" style="background:#ef7a7a"></span><b>Below −30 · Overreaching</b>: very high fatigue. Fine for a few days in a big block, but risky for longer (illness, injury, burnout).</div>
        <div class="zone"><span class="sw" style="background:#4cc47e"></span><b>−30 to −10 · Productive training</b>: where most of a build should sit. You're tired but getting fitter.</div>
        <div class="zone"><span class="sw" style="background:#8a8f9e"></span><b>−10 to +5 · Neutral</b>: maintaining, or a recovery week.</div>
        <div class="zone"><span class="sw" style="background:#3987e5"></span><b>Above +5 · Fresh</b>: what you want on race day after a taper (about +5 to +25). Staying here for weeks means fitness is slipping.</div>
      </div>` },
};
let mdKey = null, mdDays = 90;
async function openMetric(key) {
  mdKey = key;
  const m = METRICS[key];
  $("#md-eyebrow").textContent = key === "form" ? "Training load" : "Recovery & health";
  $("#md-explain").innerHTML = m.explain;
  if (!$("#mdialog").open) $("#mdialog").showModal();
  await drawMetric();
}
async function drawMetric() {
  chartDefaults();
  const m = METRICS[mdKey];
  const r = await api(`/api/trends?days=${mdDays}`);
  const avg = (a) => { const v = a.filter((x) => x != null); return v.length ? v.reduce((p, c) => p + c, 0) / v.length : null; };
  const stat = (k, v, d = m.digits) => `<div class="md-stat"><div class="k">${k}</div><div class="v">${v == null ? "–" : fmt(v, d)}${v != null && m.unit ? ` <span class="muted small">${m.unit}</span>` : ""}</div></div>`;
  if (mdKey === "form") {
    const fit = r.fitness.filter((x) => !x.projected), last = fit[fit.length - 1] || {};
    const fa = last.tsb_adj ?? last.tsb;
    $("#md-title").innerHTML = `${fa == null ? "–" : (fa > 0 ? "+" : "") + Math.round(fa)}<small>${formZone(fa)?.[3] || ""}</small>`;
    $("#md-stats").innerHTML = stat("Fitness (CTL)", last.ctl) + stat("Fatigue (adjusted)", last.atl_adj) + stat("Form (adjusted)", last.tsb_adj)
      + stat("Form (TSS only)", last.tsb) + stat("Fatigue multiplier (7d avg)", avg(fit.slice(-7).map((x) => x.mult)), 2) + stat(`Fitness change (${mdDays}d)`, fit.length ? last.ctl - fit[0].ctl : null);
    draw("c-detail", { type: "line",
      data: { labels: fit.map((x) => shortDate(x.date)), datasets: [
        lineSeries("Fitness (CTL)", fit.map((x) => x.ctl), css("--ctl"), { borderWidth: 2.5, fill: "origin", backgroundColor: areaFill(css("--ctl")) }),
        lineSeries("Fatigue (adjusted)", fit.map((x) => x.atl_adj), css("--atl")),
        lineSeries("Form (adjusted)", fit.map((x) => x.tsb_adj), css("--tsb")),
        lineSeries("Fatigue (TSS only)", fit.map((x) => x.atl), css("--atl") + "55", { borderWidth: 1 }),
        lineSeries("Form (TSS only)", fit.map((x) => x.tsb), css("--tsb") + "55", { borderWidth: 1 })] },
      options: { scales: { y: { ticks: { callback: (v) => fmt(v) } } } } });
    return;
  }
  if (mdKey === "readiness") {
    const fit = r.fitness.filter((x) => !x.projected), vals = fit.map((x) => x.readiness), filled = vals.filter((v) => v != null);
    const lastR = filled[filled.length - 1];
    $("#md-title").innerHTML = lastR == null ? "–" : `${lastR}<small>/100</small>`;
    $("#md-stats").innerHTML = stat("Latest", lastR) + stat("7-day avg", avg(vals.slice(-7))) + stat("28-day avg", avg(vals.slice(-28)))
      + `<div class="md-stat"><div class="k">Energy availability (7d)</div><div class="v">${fmt(avg(fit.slice(-7).map((x) => x.ea)))} <span class="muted small">kcal/kg FFM</span></div></div>`
      + `<div class="md-stat"><div class="k">Fatigue multiplier (7d)</div><div class="v">×${fmt(avg(fit.slice(-7).map((x) => x.mult)), 2)}</div></div>`;
    draw("c-detail", { type: "line",
      data: { labels: fit.map((x) => shortDate(x.date)), datasets: [
        lineSeries("7-day avg", rolling(vals, 7), css("--tsb"), { borderWidth: 2.5, fill: "origin", backgroundColor: areaFill(css("--tsb")) }),
        lineSeries("Readiness", vals, css("--tsb") + "70", { borderWidth: 1, tension: 0, pointRadius: mdDays <= 30 ? 2.5 : 0 })] },
      options: { scales: { y: { min: 0, max: 100 } } } });
    return;
  }
  const conv = m.conv || ((v) => v);
  const raw = r.wellness.map((x) => (x[mdKey] == null ? null : conv(x[mdKey])));
  const filled = raw.filter((v) => v != null), last = filled[filled.length - 1];
  $("#md-title").innerHTML = last == null ? "–" : `${fmt(last, m.digits)}<small>${m.unit}</small>`;
  $("#md-stats").innerHTML = stat("Latest", last) + stat("7-day avg", avg(raw.slice(-7))) + stat("28-day avg", avg(raw.slice(-28)))
    + stat(`${mdDays}d low`, filled.length ? Math.min(...filled) : null) + stat(`${mdDays}d high`, filled.length ? Math.max(...filled) : null)
    + (m.second ? `<div class="md-stat"><div class="k">Avg ${m.second[1].toLowerCase()} (7d)</div><div class="v">${fmt(avg(r.wellness.slice(-7).map((x) => x[m.second[0]])))}</div></div>` : "");
  const datasets = [
    lineSeries("7-day avg", rolling(raw, 7), css(m.color), { borderWidth: 2.5, fill: "origin", backgroundColor: areaFill(css(m.color)) }),
    lineSeries(m.title, raw, css(m.color) + "70", { borderWidth: 1, tension: 0, pointRadius: mdDays <= 30 ? 2.5 : 0 }),
  ];
  draw("c-detail", { type: "line", data: { labels: r.wellness.map((x) => shortDate(x.date)), datasets },
    options: { scales: { y: { ticks: { callback: (v) => fmt(v, m.digits) } } },
               plugins: { tooltip: { callbacks: { label: (i) => ` ${i.dataset.label}: ${fmt(i.raw, m.digits)}` } } } } });
}
$$("#md-range button").forEach((b) => b.addEventListener("click", () => {
  $$("#md-range button").forEach((x) => x.classList.toggle("on", x === b));
  mdDays = +b.dataset.v; drawMetric();
}));

// ---------------------------------------------------------------- plan
let planStart = null;
const mondayOf = (iso) => addDays(iso, -((new Date(iso + "T12:00:00").getDay() + 6) % 7));
async function loadPlan() {
  planStart = planStart || mondayOf(todayISO());
  const r = await api(`/api/plan?start=${planStart}&days=21`);
  const today = todayISO(), box = $("#plan-weeks");
  box.innerHTML = "";
  for (let wk = 0; wk < 3; wk++) {
    const ws = addDays(planStart, wk * 7), days = [...Array(7)].map((_, i) => addDays(ws, i));
    const items = r.workouts.filter((w) => w.date >= ws && w.date <= days[6]);
    const acts = r.activities.filter((a) => a.date >= ws && a.date <= days[6]);
    const hrs = items.reduce((s, w) => s + (w.duration_min || 0), 0) / 60, tss = items.reduce((s, w) => s + (w.target_tss || 0), 0);
    const doneH = acts.reduce((s, a) => s + (a.duration_s || 0), 0) / 3600;
    const dist = (sp) => acts.filter((a) => a.sport === sp).reduce((s, a) => s + (a.distance_m || 0), 0);
    const week = document.createElement("div");
    week.className = "week";
    week.innerHTML = `<div class="week-head"><b>Week of ${shortDate(ws)}</b><div class="week-stats">
        <span class="chip accent">Plan ${fmt(hrs, 1)} h · TSS ${fmt(tss)}</span>
        ${doneH ? `<span class="chip good">Done ${fmt(doneH, 1)} h</span>` : ""}
        ${dist("swim") ? `<span class="chip">${fmt(U.yd(dist("swim")))} yd swim</span>` : ""}
        ${dist("bike") ? `<span class="chip">${fmt(U.mi(dist("bike")))} mi bike</span>` : ""}
        ${dist("run") ? `<span class="chip">${fmt(U.mi(dist("run")), 1)} mi run</span>` : ""}
        ${acts.some((a) => a.sport === "strength") ? `<span class="chip">${fmt(acts.filter((a) => a.sport === "strength").reduce((s, a) => s + (a.duration_s || 0), 0) / 3600, 1)} h strength</span>` : ""}</div></div><div class="days"></div>`;
    const grid = $(".days", week);
    for (const d of days) {
      const cell = document.createElement("div");
      cell.className = "day" + (d === today ? " today" : d < today ? " past" : "");
      cell.innerHTML = `<div class="dh"><span>${dayName(d, { weekday: "short" })}</span><b>${dayName(d, { day: "numeric" })}</b></div>`;
      const linked = new Set(items.map((x) => x.activity_id).filter(Boolean));
      for (const a of acts.filter((x) => x.date === d && !linked.has(x.id))) {
        const el = document.createElement("div");
        el.className = `w ${a.sport} done`;
        el.innerHTML = `${esc(a.name)}<div class="wm"><i class="ok">${icon("check")}</i>${U.dur(a.duration_s / 60)}${a.sport === "strength" || !a.distance_m ? "" : " · " + U.dist(a.distance_m, a.sport)}</div>`;
        el.addEventListener("click", () => openActivity(a.id));
        cell.appendChild(el);
      }
      for (const w of items.filter((x) => x.date === d)) {
        const el = document.createElement("div");
        el.className = `w ${w.sport} ${w.status}`;
        el.innerHTML = `<div class="wt">${esc(w.display_title || w.title)}</div><div class="wm">${w.status === "completed" ? `<i class="ok">${icon("check")}</i>` : ""}${esc(w.display_sub || "")}${w.status === "missed" || w.status === "skipped" ? " · " + esc(w.status) : ""}</div>`;
        el.addEventListener("click", () => openWorkout(w));
        cell.appendChild(el);
      }
      grid.appendChild(cell);
    }
    box.appendChild(week);
  }
  $("#plan-form [name=start]").value ||= today;
  hydrateIcons($("#tab-plan"));
}
$("#plan-prev").addEventListener("click", () => { planStart = addDays(planStart, -7); loadPlan(); });
$("#plan-next").addEventListener("click", () => { planStart = addDays(planStart, 7); loadPlan(); });
$("#plan-today").addEventListener("click", () => { planStart = null; loadPlan(); });
$("#plan-form").addEventListener("submit", (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target), btn = $("button[type=submit]", ev.target);
  busy(btn, async () => {
    try {
      const r = await api("/api/plan/generate", { method: "POST", body: JSON.stringify(Object.fromEntries(f)) });
      $("#plan-result").className = "reply"; $("#plan-result").textContent = r.rationale;
      loadPlan();
    } catch (e) { $("#plan-result").className = "reply err"; $("#plan-result").textContent = e.message; }
  });
});

// ---------------------------------------------------------------- trends
let trendDays = 120;
async function loadTrends() {
  chartDefaults();
  const r = await api(`/api/trends?days=${trendDays}`);
  const fit = r.fitness, today = todayISO();
  const proj = (k) => fit.map((x) => (x.projected || x.date === today ? x[k] : null));
  const past = (k) => fit.map((x) => (x.projected ? null : x[k]));
  draw("c-fitness", {
    type: "line",
    data: {
      labels: fit.map((x) => shortDate(x.date)),
      datasets: [
        lineSeries("Fitness (CTL)", past("ctl"), css("--ctl"), { fill: "origin", backgroundColor: areaFill(css("--ctl")), borderWidth: 2.5 }),
        lineSeries("Fatigue (adjusted)", past("atl_adj"), css("--atl")),
        lineSeries("Form (adjusted)", past("tsb_adj"), css("--tsb")),
        lineSeries("Fatigue (TSS only)", past("atl"), css("--atl") + "55", { borderWidth: 1 }),
        lineSeries("CTL projected", proj("ctl"), css("--ctl"), { borderDash: [5, 4] }),
        lineSeries("ATL projected", proj("atl_adj"), css("--atl"), { borderDash: [5, 4] }),
        lineSeries("TSB projected", proj("tsb_adj"), css("--tsb"), { borderDash: [5, 4] }),
      ],
    },
    options: {
      plugins: { legend: { labels: { filter: (i) => !i.text.includes("projected") } },
                 tooltip: { filter: (i) => i.raw != null && !(i.dataset.label.includes("projected") && !fit[i.dataIndex].projected) } },
    },
  });
  draw("c-weekly", {
    type: "bar",
    data: {
      labels: r.weekly.map((x) => shortDate(x.week)),
      datasets: [["swim", "Swim"], ["bike", "Bike"], ["run", "Run"], ["strength", "Strength"], ["other", "Other"]].map(([k, l]) => ({
        label: l, data: r.weekly.map((x) => x[k]), backgroundColor: css("--" + k), borderColor: css("--bg"), borderWidth: { top: 2 },
        borderRadius: 5, borderSkipped: "bottom", maxBarThickness: 34,
      })),
    },
    options: { scales: { x: { stacked: true }, y: { stacked: true, ticks: { callback: (v) => v + " h" } } },
               plugins: { tooltip: { callbacks: { label: (i) => ` ${i.dataset.label}: ${fmt(i.raw, 1)} h`, footer: (items) => "Total " + fmt(items.reduce((s, i) => s + i.raw, 0), 1) + " h" } } } },
  });
  const wl = r.wellness, labels = wl.map((x) => shortDate(x.date));
  const small = (id, key, label, color, digits = 0, conv = (x) => x) => {
    const raw = wl.map((x) => (x[key] == null ? null : conv(x[key])));
    draw(id, {
      type: "line",
      data: { labels, datasets: [
        lineSeries("7-day avg", rolling(raw, 7), color, { borderWidth: 2.5, fill: "origin", backgroundColor: areaFill(color) }),
        lineSeries(label, raw, color + "66", { borderWidth: 1, tension: 0 })] },
      options: { plugins: { legend: { display: false }, tooltip: { callbacks: { label: (i) => ` ${i.dataset.label}: ${fmt(i.raw, digits)}` } } },
                 scales: { y: { ticks: { callback: (v) => fmt(v, digits) } } } },
    });
  };
  small("c-hrv", "hrv", "HRV", css("--ctl"));
  small("c-rhr", "resting_hr", "Resting HR", css("--atl"));
  small("c-sleep", "sleep_hours", "Sleep", css("--tsb"), 1);
  small("c-weight", "weight_kg", "Weight", css("--run"), 1, U.lb);
  const vo2 = (k) => wl.map((x) => x[k] ?? null);
  const hasBike = wl.some((x) => x.vo2max_bike);
  draw("c-vo2", { type: "line",
    data: { labels, datasets: [lineSeries("Running", vo2("vo2max_run"), css("--run"), { borderWidth: 2.5, stepped: "before" }),
      ...(hasBike ? [lineSeries("Cycling", vo2("vo2max_bike"), css("--bike"), { borderWidth: 2.5, stepped: "before" })] : [])] },
    options: { plugins: { legend: { display: hasBike }, tooltip: { callbacks: { label: (i) => ` ${i.dataset.label}: ${fmt(i.raw, 1)}` } } },
               scales: { y: { ticks: { callback: (v) => fmt(v, 0) } } } } });
  $("#weekly-table").innerHTML = `<tr><th>Week</th><th class="num">Swim</th><th class="num">Bike</th><th class="num">Run</th><th class="num">Strength</th><th class="num">Hours</th><th class="num">TSS</th><th class="num">VO2 max</th></tr>` +
    r.weekly.slice().reverse().map((x) => `<tr><td>${shortDate(x.week)}</td><td class="num">${fmt(U.yd(x.swim_km * 1000))} yd</td><td class="num">${fmt(U.mi(x.bike_km * 1000), 1)} mi</td><td class="num">${fmt(U.mi(x.run_km * 1000), 1)} mi</td><td class="num">${x.strength ? `${fmt(x.strength, 1)} h` : "–"}</td><td class="num">${fmt(x.swim + x.bike + x.run + x.strength + x.other, 1)}</td><td class="num">${fmt(x.tss)}</td><td class="num">${[x.vo2max_run ? `${fmt(x.vo2max_run, 1)} run` : "", x.vo2max_bike ? `${fmt(x.vo2max_bike, 1)} bike` : ""].filter(Boolean).join(" · ") || "–"}</td></tr>`).join("");
}
$$("#trend-range button").forEach((b) => b.addEventListener("click", () => {
  $$("#trend-range button").forEach((x) => x.classList.toggle("on", x === b));
  trendDays = +b.dataset.v; loadTrends();
}));

// ---------------------------------------------------------------- nutrition
const DAY_TYPES = [["rest", "Rest"], ["easy", "Easy"], ["moderate", "Moderate"], ["hard", "Hard"], ["very_hard", "Very hard"]];
async function loadGoals() {
  const [g, n] = await Promise.all([api("/api/nutrition/goals"), api(`/api/nutrition?days=1`)]);
  const cur = g.goals, wlb = g.weight_lb, todayKey = n.targets.day_type_key;
  $("#goals-badge").textContent = g.custom ? "Custom" : "Default";
  $("#goals-badge").className = "chip " + (g.custom ? "accent" : "");
  $("#goals-view").innerHTML = `<div class="eyebrow" style="margin-bottom:10px">Carbohydrate by training day · at ${fmt(wlb, 1)} lb</div>
    <div class="goal-grid">${DAY_TYPES.map(([k, l]) => `<div class="goal-tile ${k === todayKey ? "today" : ""}">
      <div class="gt-k">${l}${k === todayKey ? " · today" : ""}</div><div class="gt-v">${fmt(cur.carbs_g_per_lb[k], 2)}<small> g/lb</small></div>
      <div class="gt-s">${fmt(cur.carbs_g_per_lb[k] * wlb)} g</div></div>`).join("")}</div>
    <div class="goal-facts">
      <span class="chip">Protein ${fmt(cur.protein_g_per_lb, 2)} g/lb · ${fmt(cur.protein_g_per_lb * wlb)} g</span>
      <span class="chip">Fat min ${fmt(cur.fat_min_g_per_lb, 2)} g/lb</span>
      <span class="chip ${cur.calorie_adjust_kcal ? "warn" : ""}">Calories ${cur.calorie_adjust_kcal ? (cur.calorie_adjust_kcal > 0 ? "+" : "") + cur.calorie_adjust_kcal + " kcal/day" : "maintenance"}</span>
      ${cur.goal_weight_lb ? `<span class="chip accent">Goal weight ${fmt(cur.goal_weight_lb, 1)} lb</span>` : ""}
      ${cur.notes ? `<span class="chip">${esc(cur.notes)}</span>` : ""}
    </div>`;
  $("#goals-form").innerHTML = DAY_TYPES.map(([k, l]) => `<label>${l} carbs (g/lb)<input type="number" step="0.05" min="0" name="c_${k}" value="${cur.carbs_g_per_lb[k]}"></label>`).join("")
    + `<label>Protein (g/lb)<input type="number" step="0.05" min="0" name="protein_g_per_lb" value="${cur.protein_g_per_lb}"></label>
       <label>Fat minimum (g/lb)<input type="number" step="0.05" min="0" name="fat_min_g_per_lb" value="${cur.fat_min_g_per_lb}"></label>
       <label>Calorie adjustment (kcal/day)<input type="number" step="50" name="calorie_adjust_kcal" value="${cur.calorie_adjust_kcal}"></label>
       <label>Goal weight (lb)<input type="number" step="0.5" name="goal_weight_lb" value="${cur.goal_weight_lb ?? ""}"></label>
       <label class="full">Notes / preferences<input name="notes" value="${esc(cur.notes)}" placeholder="e.g. vegetarian, no dairy, caffeine before long rides"></label>
       <div class="full btn-row"><button type="submit" class="btn primary">Save goals</button><button type="button" class="btn ghost" id="goals-cancel">Cancel</button></div>`;
  $("#goals-cancel").onclick = () => toggleGoalsEdit(false);
}
$("#goals-open").addEventListener("click", async () => { toggleGoalsEdit(false); $("#gdialog").showModal(); await loadGoals(); hydrateIcons($("#gdialog")); });
$$("dialog [data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));
function toggleGoalsEdit(on) { $("#goals-form").hidden = !on; $("#goals-view").hidden = on; $("#goals-edit").hidden = on; }
$("#goals-edit").addEventListener("click", () => toggleGoalsEdit(true));
$("#goals-reset").addEventListener("click", async () => {
  if (!confirm("Reset nutrition goals to the defaults?")) return;
  await api("/api/nutrition/goals", { method: "DELETE" }); toggleGoalsEdit(false); loadGoals(); loadIntake();
});
$("#goals-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const f = Object.fromEntries(new FormData(ev.target));
  const body = { carbs_g_per_lb: Object.fromEntries(DAY_TYPES.map(([k]) => [k, Number(f["c_" + k])])),
    protein_g_per_lb: Number(f.protein_g_per_lb), fat_min_g_per_lb: Number(f.fat_min_g_per_lb), calorie_adjust_kcal: Number(f.calorie_adjust_kcal || 0),
    goal_weight_lb: f.goal_weight_lb === "" ? null : Number(f.goal_weight_lb), notes: f.notes };
  await api("/api/nutrition/goals", { method: "PUT", body: JSON.stringify(body) });
  toggleGoalsEdit(false); loadGoals(); loadIntake();
});

async function loadNutrition() { await loadIntake(); }
async function loadIntake() {
  const day = $("#food-day").value || todayISO();
  $("#food-day").value = day;
  $("#day-next").disabled = day >= todayISO();
  const r = await api(`/api/nutrition?days=1&day=${day}`);
  const n = r.day_totals || {}, t = r.targets;
  $("#intake-daytype").textContent = `${day === todayISO() ? "Today" : dayName(day)} · ${t.day_type}`;
  const rows = [["Calories", n.kcal, t.kcal, "kcal", css("--ctl")], ["Carbs", n.carbs_g, t.carbs_g, "g", css("--bike")], ["Protein", n.protein_g, t.protein_g, "g", css("--run")], ["Fat", n.fat_g, t.fat_g, "g", css("--strength")]];
  $("#intake-bars").innerHTML = (r.day_totals ? "" : `<div class="muted small" style="margin-bottom:4px">Nothing logged for this day yet. Showing targets only.</div>`) + rows.map(([l, v, tgt, unit, col]) => {
    const scale = Math.max(tgt * 1.3, v || 0) || 1, pct = v == null ? null : Math.round((100 * v) / tgt);
    const cls = pct == null ? "" : pct < 85 ? "low" : pct > 125 ? "high" : "ok";
    return `<div class="ib-row"><span class="ib-label"><span class="sw" style="background:${col}"></span>${l}</span>
      <div class="ib-track" title="${fmt(v)} of ${fmt(tgt)} ${unit}"><div class="ib-fill ${pct > 100 ? "over" : ""}" style="width:${v ? (100 * v) / scale : 0}%;background-color:${col}"></div>
        <div class="ib-target" style="left:calc(${(100 * tgt) / scale}% - 1px)"></div></div>
      <span class="ib-val"><b>${fmt(v)}</b> / ${fmt(tgt)} ${unit}<span class="pct ${cls}">${pct == null ? "" : pct + "%"}</span></span></div>`;
  }).join("") + kcalBreakdown(t) + `<div class="muted small">The white tick on each bar is your target for a ${t.day_type.toLowerCase()} day${t.custom_goals ? " (custom goals)" : ""}.</div>`;
  const low = r.micros.filter((m) => m.pct != null && m.pct < 70).length;
  $("#micros-summary").textContent = r.all_nutrients.length ? `${r.all_nutrients.length} tracked · ${low ? low + " key nutrient" + (low > 1 ? "s" : "") + " below 70%" : "key nutrients on track"}` : "no data for this day";
  $("#micros").innerHTML = r.micros.length ? `<div class="eyebrow" style="margin-bottom:10px">Key for endurance athletes · % of target</div>` + r.micros.map((m) => {
    const cls = m.pct == null ? "" : m.pct < 70 ? "low" : m.pct < 90 ? "mid" : "ok";
    return `<div class="micro" title="${fmt(m.avg, 1)} of ${fmt(m.target, 1)} ${esc(m.unit)}"><span>${esc(m.name)}</span>
      <div class="bar ${cls}"><span style="width:${Math.min(100, m.pct || 0)}%"></span></div><span class="pct ${cls}">${m.pct == null ? "–" : m.pct + "%"}</span></div>`;
  }).join("") + `<p class="muted small">Red is under 70% of target, amber under 90%. Hover a row for amounts.</p>`
    + (r.all_nutrients.length ? `<div class="eyebrow" style="margin-top:18px">Everything Cronometer logged</div><div class="all-nutrients">${r.all_nutrients.map((x) => `<div><span>${esc(x.name)}</span><span>${fmt(x.value, x.value < 10 ? 1 : 0)} ${esc(x.unit)}</span></div>`).join("")}</div>` : "")
    : `<div class="empty">No micronutrient data for this day. Log food in Cronometer, then sync.</div>`;
  hydrateIcons($("#tab-nutrition"));
}
$("#food-day").addEventListener("change", loadIntake);
document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-clear-targets]");
  if (!b) return;
  await api(`/api/nutrition/day-targets/${b.dataset.clearTargets}`, { method: "DELETE" });
  loaders[activeTab()]();
});
$("#day-prev").addEventListener("click", () => { $("#food-day").value = addDays($("#food-day").value || todayISO(), -1); loadIntake(); });
$("#day-next").addEventListener("click", () => { $("#food-day").value = addDays($("#food-day").value || todayISO(), 1); loadIntake(); });
const drop = $("#drop");
async function uploadFiles(files) {
  const fd = new FormData();
  [...files].forEach((f) => fd.append("files", f));
  try {
    const r = await api("/api/nutrition/upload", { method: "POST", body: fd });
    $("#cron-result").className = "reply"; $("#cron-result").textContent = r.results.join("\n");
    loadIntake();
  } catch (e) { $("#cron-result").className = "reply err"; $("#cron-result").textContent = e.message; }
}
$("#csv-input").addEventListener("change", (e) => uploadFiles(e.target.files));
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("hover"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("hover"); }));
drop.addEventListener("drop", (e) => uploadFiles(e.dataTransfer.files));
const cronAction = (path, fmtRes) => (ev) => busy(ev.currentTarget, async () => {
  try { const r = await api(path, { method: "POST" }); $("#cron-result").className = "reply"; $("#cron-result").textContent = fmtRes(r.result); loadIntake(); }
  catch (e) { $("#cron-result").className = "reply err"; $("#cron-result").textContent = e.message; }
});
$("#cron-scan").addEventListener("click", cronAction("/api/sync/cronometer", (x) => x.join("\n")));
$("#cron-auto").addEventListener("click", cronAction("/api/sync/cronometer-auto?days=2", (x) => x));

// ---------------------------------------------------------------- coach
async function loadCoach() {
  const [cs, rs] = await Promise.all([api("/api/comments"), api("/api/reports")]);
  const th = $("#thread");
  th.innerHTML = cs.length ? cs.map((c) => `<div class="msg ${c.author === "athlete" ? "athlete" : "coach"}">${esc(c.text.replace(/^\[About my nutrition goals\] /, ""))}<div class="when">${esc(localTs(c.created_at))}${c.workout_id ? " · about a workout" : ""}</div></div>`).join("")
    : `<div class="empty">No messages yet. Tell the coach about your schedule, how sessions feel, or what to change.</div>`;
  th.scrollTop = th.scrollHeight;
  $("#reports").innerHTML = rs.length ? rs.map((r) => `<details class="rep"><summary><i data-icon="${r.kind === "morning" ? "sunrise" : "flag"}"></i>${dayName(r.date)} · ${r.kind === "morning" ? "Morning brief" : "Day summary"}${r.sent ? `<span class="chip good">Pushed</span>` : ""}</summary><div class="report">${md(r.content)}</div></details>`).join("")
    : `<div class="empty">No reports yet. They're written each morning and evening.</div>`;
  hydrateIcons($("#tab-coach"));
}

// ---------------------------------------------------------------- settings (shown in US units, stored metric)
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const PROFILE_FIELDS = [
  { sec: "About you" },
  { k: "name", l: "Name" }, { k: "age", l: "Age", t: "number" }, { k: "sex", l: "Sex", opts: ["male", "female"] },
  { k: "weight_lb", l: "Weight (lb)", t: "number", get: (p) => (p.weight_kg ? +U.lb(p.weight_kg).toFixed(1) : ""), set: (v, o) => (o.weight_kg = U.kg(v)) },
  { k: "height", custom: true },
  { sec: "Race" },
  { k: "race_name", l: "Race name" }, { k: "race_date", l: "Race date", t: "date" }, { k: "goals", l: "Race goals", t: "textarea", full: true },
  { sec: "Thresholds" },
  { k: "ftp_w", l: "Bike FTP (watts)", t: "number" }, { k: "threshold_hr", l: "Threshold HR (bpm)", t: "number" }, { k: "max_hr", l: "Max HR (bpm)", t: "number" },
  { k: "css_100yd", l: "Swim CSS (min:sec / 100 yd)", ph: "1:40", get: (p) => U.pace(p.css_sec_per_100m * 0.9144), set: (v, o) => (o.css_sec_per_100m = U.parsePace(v) / 0.9144) },
  { k: "pace_mi", l: "Run threshold pace (min:sec / mile)", ph: "7:30", get: (p) => U.pace(p.run_threshold_pace_sec_per_km * 1.609344), set: (v, o) => (o.run_threshold_pace_sec_per_km = U.parsePace(v) / 1.609344) },
  { sec: "Schedule" },
  { k: "weekly_hours", l: "Hours available per week", t: "number" },
  { k: "rest_day", l: "Rest day", opts: [["", "No rest day"], ...DAYS.map((d) => [d, d])] }, { k: "long_ride_day", l: "Long ride day", opts: DAYS }, { k: "long_run_day", l: "Long run day", opts: DAYS },
  { sec: "Daily reports" },
  { k: "morning_time", l: "Morning brief at", t: "time" }, { k: "evening_time", l: "Day summary at", t: "time" },
  { k: "limiters", l: "Limiters / injury history", t: "textarea", full: true }, { k: "notes", l: "Other notes for the coach", t: "textarea", full: true },
  { k: "cronometer_autosync", l: "Auto-sync Cronometer each evening", t: "checkbox", full: true },
];
async function loadSettings() {
  const [p0, sched] = await Promise.all([api("/api/profile"), api("/api/schedule"), loadStatus()]);
  const p = { ...p0, morning_time: p0.morning_time || sched.morning_time, evening_time: p0.evening_time || sched.evening_time };
  const form = $("#profile-form");
  form.innerHTML = PROFILE_FIELDS.map((f) => {
    if (f.sec) return `<div class="section eyebrow">${f.sec}</div>`;
    if (f.custom) {
      const inches = p.height_cm ? p.height_cm / 2.54 : null;
      return `<label>Height (ft / in)<div class="inline-pair"><input type="number" name="h_ft" min="3" max="8" value="${inches ? Math.floor(inches / 12) : ""}" aria-label="feet"><input type="number" name="h_in" min="0" max="11.5" step="0.5" value="${inches ? Math.round(inches % 12) : ""}" aria-label="inches"></div></label>`;
    }
    const v = f.get ? f.get(p) ?? "" : p[f.k] ?? "";
    const cls = f.full ? ' class="full"' : "";
    if (f.opts) return `<label${cls}>${f.l}<select name="${f.k}">${f.opts.map((o) => { const [val, txt] = Array.isArray(o) ? o : [o, o]; return `<option value="${esc(val)}" ${val === v ? "selected" : ""}>${esc(txt)}</option>`; }).join("")}</select></label>`;
    if (f.t === "textarea") return `<label${cls}>${f.l}<textarea name="${f.k}" rows="2">${esc(v)}</textarea></label>`;
    if (f.t === "checkbox") return `<label${cls} style="flex-direction:row;align-items:center;gap:10px"><input type="checkbox" name="${f.k}" style="width:auto" ${v ? "checked" : ""}>${f.l}</label>`;
    return `<label${cls}>${f.l}<input type="${f.t || "text"}" name="${f.k}" value="${esc(v)}" ${f.t === "number" ? 'step="any"' : ""} ${f.ph ? `placeholder="${f.ph}"` : ""}></label>`;
  }).join("") + `<div class="full btn-row"><button type="submit" class="btn primary">Save profile</button><span class="muted small" id="profile-msg"></span></div>`;
  const s = STATUS;
  const row = (ic, label, ok, how) => `<div class="status-row"><span class="left"><span class="ico"><i data-icon="${ic}"></i></span>${label}</span><span>${ok ? `<span class="chip good">${ok === true ? "Connected" : esc(ok)}</span>` : `<span class="muted small">${how}</span>`}</span></div>`;
  $("#status").innerHTML = row("watch", "Garmin Connect", s.garmin ? s.garmin_mode || true : false, "Run <code>python -m trainer.cli garmin-key</code>")
    + row("leaf", "Cronometer auto-sync", s.cronometer_auto, "Optional: <code>python -m trainer.cli cronometer-login</code>")
    + `<div class="status-row"><span class="left"><span class="ico"><i data-icon="upload"></i></span>Cronometer CSV folder</span><code>${esc(s.watch_dir)}</code></div>`
    + row("spark", "Claude coach", s.claude, "Add ANTHROPIC_API_KEY to .env")
    + row("bell", "Phone push (ntfy)", s.ntfy, "Add NTFY_TOPIC to .env");
  $("#sync-log").innerHTML = `<tr><th>When</th><th>Source</th><th>Status</th><th>Detail</th></tr>` +
    s.last_syncs.map((x) => `<tr><td>${esc(localTs(x.at))}</td><td>${esc(x.source)}</td><td><span class="status ${x.status === "ok" ? "completed" : x.status === "error" ? "missed" : "skipped"}">${esc(x.status)}</span></td><td style="white-space:normal">${esc(x.message)}</td></tr>`).join("");
  hydrateIcons($("#tab-settings"));
}
$("#profile-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const el = ev.target.elements, body = {};
  for (const f of PROFILE_FIELDS) {
    if (f.sec || f.custom) continue;
    const e = el[f.k];
    const v = f.t === "checkbox" ? e.checked : e.value;
    if (f.set) { if (v !== "" && v !== e.defaultValue) f.set(v, body); continue; }  // convert only edited unit fields (avoids rounding drift)
    body[f.k] = f.t === "number" ? (v === "" ? null : Number(v)) : v;
  }
  const heightEdited = el.h_ft.value !== el.h_ft.defaultValue || el.h_in.value !== el.h_in.defaultValue;
  if (el.h_ft.value !== "" && heightEdited) body.height_cm = (Number(el.h_ft.value) * 12 + Number(el.h_in.value || 0)) * 2.54;
  try {
    await api("/api/profile", { method: "PUT", body: JSON.stringify(body) });
    $("#profile-msg").textContent = `Saved ✓ — reports arrive at ${body.morning_time} and ${body.evening_time}. Regenerate your plan to apply training changes.`;
  } catch (e) { $("#profile-msg").textContent = e.message; }
});
$("#sync-garmin").addEventListener("click", (ev) => busy(ev.currentTarget, async () => {
  try { const r = await api("/api/sync/garmin?days=3", { method: "POST" }); alert("Garmin: " + r.result); loadSettings(); } catch (e) { alert(e.message); }
}));
$("#test-push").addEventListener("click", (ev) => busy(ev.currentTarget, async () => {
  try { await api("/api/notify/test", { method: "POST" }); alert("Sent — check your phone."); } catch { alert("Push failed. Set NTFY_TOPIC in .env and restart."); }
}));

matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => loaders[activeTab()]());

// ---------------------------------------------------------------- boot
(async () => {
  hydrateIcons();
  $(".mobile-brand .logo").innerHTML = $(".sidebar .logo").innerHTML.replace('id="lg"', 'id="lg2"').replace("url(#lg)", "url(#lg2)");
  $("#today-date").textContent = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
  await loadStatus().catch(() => {});
  let tab = "today";
  try { tab = localStorage.getItem("tab") || "today"; } catch {}
  if (loaders[location.hash.slice(1)]) tab = location.hash.slice(1);  // e.g. /#plan opens the Plan tab
  showTab(loaders[tab] ? tab : "today");
})();
