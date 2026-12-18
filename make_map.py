"""Build an interactive web map of one or more seasons' results.

PRISM pixels are drawn over a zoomable basemap (towns, roads, terrain), with pickers
for measure, statistic and threshold. Hovering a pixel shows its numbers and a
year-by-year chart.

Statistics across winters (computed in the browser from the per-season results):
median, 25th / 75th percentile, spread (75th - 25th), worst winter, and the number
of winters that reached each threshold.

Usage:
    python make_map.py 2016 2025     # winters 2016-17 .. 2025-26
    python make_map.py 2025          # a single winter
Add --no-open to skip opening the browser.
"""
import base64
import gzip
import json
import sys
import webbrowser

import numpy as np
from matplotlib import colormaps
from matplotlib.colors import to_hex

import config
from season_metrics import load_states, season_label
from summarize_years import load_stack, range_label

NODATA = 65535  # marks pixels outside OR/WA in the packed arrays

# Color buckets for "days at/below threshold": [low, high, label]. Every day count
# from 0-10 gets its own color; more than 10 is one capped bucket.
DAY_BUCKETS = [[n, n, str(n)] for n in range(11)] + [[11, 10**6, "11+"]]

# Color buckets for "longest streak": 0-5 individually, then wider groups, 46+ capped.
RUN_BUCKETS = [[n, n, str(n)] for n in range(6)] + [
    [6, 10, "6–10"], [11, 15, "11–15"], [16, 30, "16–30"], [31, 45, "31–45"], [46, 10**6, "46+"]]


def to_u16(arr, scale=1, offset=0):
    return np.where(np.isnan(arr), NODATA, np.round((arr + offset) * scale)).astype("<u2")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) not in (1, 2):
        sys.exit(__doc__)
    first = int(args[0]); last = int(args[-1])
    days, runs, cold = load_stack(first, last)
    seasons = list(range(first, last + 1))
    label = season_label(first) if first == last else range_label(first, last)
    title = (f"Sep–May {season_label(first)}" if first == last else
             f"{len(seasons)} winters, {season_label(first)} to {season_label(last)}")

    nrows, ncols = cold.shape[-2:]
    west, south, east, north = cold.rio.bounds()

    # One gzip blob: for each season -> days (per threshold), runs (per threshold), coldest night
    parts = []
    for i in range(len(seasons)):
        parts += [to_u16(b) for b in days.values[i]] + [to_u16(b) for b in runs.values[i]]
        parts.append(to_u16(cold.values[i], scale=10, offset=100))  # (°F + 100) * 10
    blob = base64.b64encode(gzip.compress(np.concatenate([a.ravel() for a in parts]).tobytes())).decode()

    payload = dict(
        title=title, seasons=[season_label(s) for s in seasons],
        nrows=int(nrows), ncols=int(ncols), west=west, east=east, south=south, north=north,
        res=(east - west) / ncols, nodata=NODATA, thresholds=config.THRESHOLDS_F,
        buckets=dict(days=DAY_BUCKETS, runs=RUN_BUCKETS),
        viridis=[to_hex(c) for c in colormaps["viridis"](np.linspace(0, 1, 32))],
        bucket_colors={k: [to_hex(c) for c in colormaps["viridis"](np.linspace(0, 1, len(b)))]
                       for k, b in (("days", DAY_BUCKETS), ("runs", RUN_BUCKETS))},
        reached_colors=[to_hex(c) for c in colormaps["viridis"](np.linspace(0, 1, len(seasons) + 1))],
        blob=blob,
        states=json.loads(load_states().to_crs("EPSG:4326").simplify(0.001).to_json()),
    )
    out = config.OUTPUT_DIR / label
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"map_{label}.html"
    path.write_text(TEMPLATE.replace("__DATA__", json.dumps(payload)).replace("__TITLE__", title))
    print(f"Wrote {path} ({path.stat().st_size / 1e6:.1f} MB)")
    if "--no-open" not in sys.argv:
        webbrowser.open(path.as_uri())


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Cold metrics · __TITLE__ · Oregon & Washington</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
  :root { --ink:#1f2328; --muted:#5b636e; --line:#e3e6ea; --hl:#eef5fe; }
  html, body { margin:0; height:100%; font:14px/1.4 -apple-system, system-ui, sans-serif; color:var(--ink); }
  #app { display:flex; height:100%; }
  #map { flex:1; }
  #side { width:310px; padding:14px 16px; overflow-y:auto; border-left:1px solid var(--line); background:#fff; }
  h1 { font-size:16px; margin:0 0 2px; }
  .sub { color:var(--muted); font-size:12px; margin-bottom:12px; }
  label.ctl { display:block; font-size:12px; color:var(--muted); margin:10px 0 4px; }
  select, input[type=range] { width:100%; }
  select { font:inherit; padding:4px; }
  .thr { display:flex; flex-wrap:wrap; gap:4px; }
  .thr button { font:inherit; font-size:12px; padding:3px 7px; border:1px solid var(--line); background:#fff; border-radius:4px; cursor:pointer; }
  .thr button.on { background:#1b64be; border-color:#1b64be; color:#fff; }
  .thr.disabled { opacity:.35; pointer-events:none; }
  #legend { margin-top:14px; }
  #legend .bar { height:12px; border-radius:2px; }
  #legend .ticks { display:flex; justify-content:space-between; font-size:12px; color:var(--muted); margin-top:3px; }
  #legend .ttl { font-size:12px; margin-bottom:4px; }
  .swatches { display:grid; grid-template-columns:repeat(4, 1fr); gap:4px 8px; font-size:12px; font-variant-numeric:tabular-nums; }
  .swatches div { display:flex; align-items:center; gap:5px; }
  .sw { width:14px; height:14px; border-radius:2px; flex:none; }
  #readout { margin-top:16px; border-top:1px solid var(--line); padding-top:10px; }
  #readout .hint { color:var(--muted); font-size:12px; }
  #readout .loc { font-size:12px; color:var(--muted); }
  #readout .big { font-size:20px; font-weight:600; margin:2px 0 8px; }
  table { border-collapse:collapse; width:100%; font-size:13px; font-variant-numeric:tabular-nums; }
  th, td { padding:3px 5px; text-align:right; white-space:nowrap; border-bottom:1px solid var(--line); }
  th:first-child, td:first-child { text-align:left; }
  th { font-weight:500; color:var(--muted); font-size:12px; }
  tr.sel td { background:var(--hl); font-weight:600; }
  .pinnote { font-size:12px; color:var(--muted); margin-top:6px; }
  .data-img { image-rendering:pixelated; }
  #loading { position:absolute; inset:0; display:flex; align-items:center; justify-content:center; background:#fffc; z-index:2000; font-size:15px; }
  .chart { margin-top:12px; }
  .chart .ttl { font-size:12px; color:var(--muted); margin-bottom:2px; }
  .chart svg { width:100%; height:auto; display:block; font-size:10px; }
  .chart .bar { fill:#3b528b; }
  .chart .bar.worst { fill:#440154; }
  .chart .ax { fill:var(--muted); }
  .chart .med { stroke:#1f2328; stroke-dasharray:3 3; }
</style>
</head>
<body>
<div id="loading">Loading data…</div>
<div id="app">
  <div id="map"></div>
  <div id="side">
    <h1>Cold metrics</h1><div class="sub" style="margin:0">__TITLE__</div>
    <div class="sub">PRISM daily low temperature, 4 km pixels · Oregon & Washington</div>

    <label class="ctl" for="metric">Measure</label>
    <select id="metric">
      <option value="days">Days with low at/below threshold</option>
      <option value="runs">Longest streak of consecutive nights at/below</option>
      <option value="cold">Coldest night of the winter (°F)</option>
    </select>

    <label class="ctl" for="stat">Statistic across winters</label>
    <select id="stat"></select>

    <label class="ctl">Threshold</label>
    <div class="thr" id="thr"></div>

    <label class="ctl" for="opacity">Data opacity</label>
    <input type="range" id="opacity" min="0" max="100" value="70">

    <div id="legend"></div>

    <div id="readout"><div class="hint">Hover over the map to see a pixel's values. Click to pin it.</div></div>
  </div>
</div>
<script>
const D = __DATA__;
const N = D.nrows * D.ncols, S = D.seasons.length, T = D.thresholds.length;
let DAYS, RUNS, COLD;   // DAYS[season][threshold] -> Float32Array(N); COLD[season] -> Float32Array(N)

async function loadData() {
  const bin = atob(D.blob), bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  const buf = await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
  const u = new Uint16Array(buf);
  let off = 0;
  const take = (scale = 1, offset = 0) => {
    const f = new Float32Array(N);
    for (let i = 0; i < N; i++) { const v = u[off + i]; f[i] = v === D.nodata ? NaN : v / scale - offset; }
    off += N; return f;
  };
  DAYS = []; RUNS = []; COLD = [];
  for (let s = 0; s < S; s++) {
    DAYS.push(Array.from({ length: T }, () => take()));
    RUNS.push(Array.from({ length: T }, () => take()));
    COLD.push(take(10, 100));
  }
}

// ---- statistics across winters ----
const STAT_NAMES = {
  median: "Median (typical winter)",
  p25: "25th percentile", p75: "75th percentile",
  spread: "Spread (75th − 25th percentile)",
  worst: "Worst winter",
  reached: "Winters that reached the threshold",
};
function statLabel(metric, stat) {
  if (stat === "p25") return metric === "cold" ? "25th percentile (colder winters)" : "25th percentile (milder winters)";
  if (stat === "p75") return metric === "cold" ? "75th percentile (milder winters)" : "75th percentile (harsher winters)";
  return STAT_NAMES[stat];
}
function quantile(sorted, q) {                       // linear interpolation, same as numpy
  const pos = (sorted.length - 1) * q, lo = Math.floor(pos), hi = Math.min(lo + 1, sorted.length - 1);
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
}
function series(metric, k, i) {                      // one pixel's value in each winter
  const out = new Array(S);
  for (let s = 0; s < S; s++) out[s] = metric === "cold" ? COLD[s][i] : (metric === "days" ? DAYS : RUNS)[s][k][i];
  return out;
}
function statOf(vals, metric, stat, k, i) {
  if (stat === "reached") { let n = 0; for (let s = 0; s < S; s++) if (DAYS[s][k][i] > 0) n++; return n; }
  const v = vals.slice().sort((a, b) => a - b);
  switch (stat) {
    case "median": return quantile(v, 0.5);
    case "p25": return quantile(v, 0.25);
    case "p75": return quantile(v, 0.75);
    case "spread": return quantile(v, 0.75) - quantile(v, 0.25);
    case "worst": return metric === "cold" ? v[0] : v[v.length - 1];
  }
}
const cache = new Map();
function statLayer(metric, stat, k) {
  const key = `${metric}|${stat}|${metric === "cold" ? "" : k}`;
  if (cache.has(key)) return cache.get(key);
  const out = new Float32Array(N);
  for (let i = 0; i < N; i++) {
    if (isNaN(COLD[0][i])) { out[i] = NaN; continue; }
    out[i] = statOf(series(metric, k, i), metric, stat, k, i);
  }
  cache.set(key, out); return out;
}

// ---- colors: viridis, flipped so more cold = darker purple ----
const hexRGB = h => [1,3,5].map(i => parseInt(h.slice(i, i+2), 16));
const RAMP = D.viridis.slice().reverse().map(hexRGB);
const BUCKET_RGB = { days: D.bucket_colors.days.slice().reverse().map(hexRGB),
                     runs: D.bucket_colors.runs.slice().reverse().map(hexRGB) };
const REACHED_RGB = D.reached_colors.slice().reverse().map(hexRGB);
function rampColor(t) {
  t = Math.max(0, Math.min(1, t)) * (RAMP.length - 1);
  const i = Math.min(Math.floor(t), RAMP.length - 2), f = t - i, a = RAMP[i], b = RAMP[i+1];
  return [0,1,2].map(k => Math.round(a[k] + (b[k]-a[k]) * f));
}
function bucketOf(v, metric) { const r = Math.round(v); return D.buckets[metric].findIndex(([lo, hi]) => r >= lo && r <= hi); }
function range(arr) {
  let lo = Infinity, hi = -Infinity;
  for (const v of arr) if (!isNaN(v)) { if (v < lo) lo = v; if (v > hi) hi = v; }
  return [lo, hi];
}

const state = { metric: "days", stat: "median", ti: D.thresholds.indexOf(32), opacity: 0.7, pinned: null };
const mode = () => state.stat === "reached" ? "reached" : state.metric !== "cold" ? "buckets" : "continuous";

// ---- map ----
const map = L.map("map", { zoomSnap: 0.25 }).fitBounds([[D.south, D.west], [D.north, D.east]]);
map.createPane("labels"); map.getPane("labels").style.zIndex = 650; map.getPane("labels").style.pointerEvents = "none";
const esri = name => `https://server.arcgisonline.com/ArcGIS/rest/services/${name}/MapServer/tile/{z}/{y}/{x}`;
const attr = "Basemap &copy; Esri, HERE, Garmin, USGS · Data: PRISM Climate Group, Oregon State Univ.";
const bases = {
  "Light gray": L.tileLayer(esri("Canvas/World_Light_Gray_Base"), { attribution: attr, maxZoom: 16 }),
  "Terrain": L.tileLayer(esri("World_Topo_Map"), { attribution: attr, maxZoom: 18 }),
  "Satellite": L.tileLayer(esri("World_Imagery"), { attribution: attr, maxZoom: 18 }),
};
bases["Light gray"].addTo(map);
const labels = L.tileLayer(esri("Canvas/World_Light_Gray_Reference"), { pane: "labels", maxZoom: 16 }).addTo(map);
const borders = L.geoJSON(D.states, { pane: "labels", interactive: false,
  style: { color: "#1f2328", weight: 1.5, fill: false } }).addTo(map);
L.control.layers(bases, { "Town & road labels": labels, "State borders": borders }, { collapsed: false }).addTo(map);
L.control.scale({ imperial: true, metric: false }).addTo(map);

// PRISM pixels are on a lat/lon grid; web maps use Mercator. Re-sample rows so
// each pixel lands at its true latitude rather than stretching the image linearly.
const mercY = lat => Math.log(Math.tan(Math.PI/4 + lat * Math.PI/360));
const invMerc = y => (2 * Math.atan(Math.exp(y)) - Math.PI/2) * 180 / Math.PI;
const SUB = 4, H = D.nrows * SUB, rowLookup = new Int32Array(H);
{ const yN = mercY(D.north), yS = mercY(D.south);
  for (let r = 0; r < H; r++) {
    const lat = invMerc(yN - (r + 0.5) / H * (yN - yS));
    rowLookup[r] = Math.min(D.nrows - 1, Math.floor((D.north - lat) / D.res));
  } }
const canvas = document.createElement("canvas"); canvas.width = D.ncols; canvas.height = H;
let overlay = null;

function draw() {
  const arr = statLayer(state.metric, state.stat, state.ti), [lo, hi] = range(arr), m = mode();
  const invert = state.metric === "cold" && state.stat !== "spread";   // lower °F = darker
  const ctx = canvas.getContext("2d"), img = ctx.createImageData(D.ncols, H);
  for (let r = 0; r < H; r++) {
    const sr = rowLookup[r];
    for (let c = 0; c < D.ncols; c++) {
      const v = arr[sr * D.ncols + c], o = 4 * (r * D.ncols + c);
      if (isNaN(v)) { img.data[o+3] = 0; continue; }
      let rgb;
      if (m === "reached") rgb = REACHED_RGB[v];
      else if (m === "buckets") rgb = BUCKET_RGB[state.metric][bucketOf(v, state.metric)];
      else { let t = hi > lo ? (v - lo) / (hi - lo) : 0; if (invert) t = 1 - t; rgb = rampColor(t); }
      img.data[o] = rgb[0]; img.data[o+1] = rgb[1]; img.data[o+2] = rgb[2]; img.data[o+3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  const url = canvas.toDataURL();
  if (overlay) overlay.setUrl(url);
  else overlay = L.imageOverlay(url, [[D.south, D.west], [D.north, D.east]], { opacity: state.opacity, className: "data-img" }).addTo(map);
  drawLegend(lo, hi, invert);
}

function drawLegend(lo, hi, invert) {
  const t = D.thresholds[state.ti], m = mode(), el = document.getElementById("legend");
  const what = state.metric === "days" ? `days with low ≤ ${t}°F` :
               state.metric === "runs" ? `longest streak of nights ≤ ${t}°F (days)` : "coldest night (°F)";
  const swatches = (colors, labs) => `<div class="swatches">` + labs.map((lab, i) =>
      `<div><span class="sw" style="background:rgb(${colors[i]})"></span>${lab}</div>`).join("") + `</div>`;
  if (m === "reached") {
    el.innerHTML = `<div class="ttl">Winters (out of ${S}) with at least one night ≤ ${t}°F</div>` +
      swatches(REACHED_RGB, REACHED_RGB.map((_, i) => String(i))) +
      `<div class="pinnote">Roughly the yearly odds of reaching ${t}°F: ${S} of ${S} = every winter.</div>`;
    return;
  }
  const ttl = `<div class="ttl">${statLabel(state.metric, state.stat)}: ${what}</div>`;
  if (m === "buckets") {
    el.innerHTML = ttl + swatches(BUCKET_RGB[state.metric], D.buckets[state.metric].map(b => b[2])) +
      `<div class="pinnote">Same buckets for every threshold. Colors use the value rounded to the nearest day; hover shows exact values.</div>`;
    return;
  }
  const stops = RAMP.map((c, i) => `rgb(${c}) ${(i / (RAMP.length - 1) * 100).toFixed(1)}%`);
  const fmt = v => state.metric === "cold" && state.stat !== "spread" ? v.toFixed(0) + "°" : v.toFixed(0);
  const left = invert ? hi : lo, right = invert ? lo : hi;
  el.innerHTML = ttl +
    `<div class="bar" style="background:linear-gradient(to right, ${stops.join(",")})"></div>
     <div class="ticks"><span>${fmt(left)}</span><span>${fmt((lo + hi) / 2)}</span><span>${fmt(right)}</span></div>
     <div class="pinnote">Scale runs from this layer's lowest to highest value.</div>`;
}

// ---- controls ----
const thrBox = document.getElementById("thr"), statSel = document.getElementById("stat");
D.thresholds.forEach((t, i) => {
  const b = document.createElement("button"); b.textContent = `≤ ${t}°F`;
  b.onclick = () => { state.ti = i; sync(); draw(); refreshReadout(); };
  thrBox.appendChild(b);
});
function sync() {
  [...thrBox.children].forEach((b, i) => b.classList.toggle("on", i === state.ti));
  thrBox.classList.toggle("disabled", state.metric === "cold");
  const keys = Object.keys(STAT_NAMES).filter(k => !(k === "reached" && state.metric === "cold"));
  if (!keys.includes(state.stat)) state.stat = "median";
  statSel.innerHTML = keys.map(k => `<option value="${k}"${k === state.stat ? " selected" : ""}>${statLabel(state.metric, k)}</option>`).join("");
}
document.getElementById("metric").onchange = e => { state.metric = e.target.value; sync(); draw(); refreshReadout(); };
statSel.onchange = e => { state.stat = e.target.value; draw(); refreshReadout(); };
document.getElementById("opacity").oninput = e => { state.opacity = e.target.value / 100; overlay.setOpacity(state.opacity); };

// ---- hover / click readout ----
let lastHover = null, pinMarker = null;
const fmtN = v => Number.isInteger(v) ? String(v) : v.toFixed(1);
function cellAt(ll) {
  const r = Math.floor((D.north - ll.lat) / D.res), c = Math.floor((ll.lng - D.west) / D.res);
  if (r < 0 || c < 0 || r >= D.nrows || c >= D.ncols) return null;
  const i = r * D.ncols + c;
  return isNaN(COLD[0][i]) ? null : { i, lat: D.north - (r + 0.5) * D.res, lon: D.west + (c + 0.5) * D.res };
}

function chartSVG(cell) {
  const metric = state.metric, k = state.ti, vals = series(metric, k, cell.i);
  const W = 278, Hc = 120, padL = 26, padB = 16, padT = 14, iw = W - padL - 4, ih = Hc - padB - padT;
  const isCold = metric === "cold";
  let lo = isCold ? Math.min(...vals) : 0, hi = Math.max(...vals);
  if (isCold) { lo = Math.floor(lo / 5) * 5 - 5; hi = Math.ceil(hi / 5) * 5; } else hi = Math.max(hi, 1);
  const y = v => padT + ih - (v - lo) / (hi - lo) * ih, bw = iw / S;
  const med = quantile(vals.slice().sort((a, b) => a - b), 0.5);
  const worstIdx = vals.indexOf(isCold ? Math.min(...vals) : Math.max(...vals));
  let g = "";
  vals.forEach((v, s) => {
    const x = padL + s * bw + 2, base = isCold ? y(lo) : y(0), top = y(v);
    g += `<rect class="bar${s === worstIdx ? " worst" : ""}" x="${x}" y="${Math.min(top, base)}" width="${bw - 4}" height="${Math.max(Math.abs(base - top), v === 0 && !isCold ? 0 : 1)}" rx="2"><title>${D.seasons[s]}: ${fmtN(v)}</title></rect>`;
    g += `<text class="ax" x="${x + (bw - 4) / 2}" y="${Hc - 3}" text-anchor="middle">'${D.seasons[s].slice(2, 4)}</text>`;
  });
  const wx = padL + worstIdx * bw + bw / 2;
  g += `<text x="${wx}" y="${y(vals[worstIdx]) - 3}" text-anchor="middle" font-weight="600">${fmtN(vals[worstIdx])}</text>`;
  g += `<line class="med" x1="${padL}" x2="${W - 4}" y1="${y(med)}" y2="${y(med)}"/>`;
  g += `<text class="ax" x="${padL - 4}" y="${y(hi) + 3}" text-anchor="end">${hi}</text><text class="ax" x="${padL - 4}" y="${y(lo) + 3}" text-anchor="end">${lo}</text>`;
  const what = metric === "days" ? `Days with low ≤ ${D.thresholds[k]}°F` : metric === "runs" ? `Longest streak ≤ ${D.thresholds[k]}°F` : "Coldest night (°F)";
  return `<div class="chart"><div class="ttl">${what}, by winter (dashed = median ${fmtN(med)}; dark = worst)</div>
          <svg viewBox="0 0 ${W} ${Hc}">${g}</svg></div>`;
}

function showCell(cell, pinned) {
  const el = document.getElementById("readout");
  if (!cell) { el.innerHTML = '<div class="hint">Hover over the map to see a pixel\'s values. Click to pin it.</div>'; return; }
  const i = cell.i, useRuns = state.metric === "runs";
  const cv = series("cold", 0, i), cs = cv.slice().sort((a, b) => a - b);
  const rows = D.thresholds.map((t, k) => {
    const v = series(useRuns ? "runs" : "days", k, i), sv = v.slice().sort((a, b) => a - b);
    const reached = statOf(v, "days", "reached", k, i);
    return `<tr class="${k === state.ti && state.metric !== "cold" ? "sel" : ""}"><td>≤ ${t}°F</td>
      <td>${fmtN(quantile(sv, 0.5))}</td><td>${fmtN(quantile(sv, 0.25))}–${fmtN(quantile(sv, 0.75))}</td>
      <td>${fmtN(sv[S - 1])}</td><td>${reached}/${S}</td></tr>`;
  }).join("");
  el.innerHTML =
    `<div class="loc">${pinned ? "📍 Pinned · " : ""}${cell.lat.toFixed(3)}°N, ${Math.abs(cell.lon).toFixed(3)}°W (pixel center)</div>
     <div class="loc">Coldest night: median · worst</div>
     <div class="big">${fmtN(quantile(cs, 0.5))}°F · ${fmtN(cs[0])}°F</div>
     <div class="loc" style="margin-bottom:4px">${useRuns ? "Longest streak (days)" : "Days with low at/below"} across ${S} winters</div>
     <table><thead><tr><th>Threshold</th><th>Median</th><th>25–75%</th><th>Worst</th><th>Reached</th></tr></thead><tbody>${rows}</tbody></table>
     ${chartSVG(cell)}
     ${pinned ? '<div class="pinnote">Click the pin again to release it.</div>' : ""}`;
}
function refreshReadout() { showCell(state.pinned || lastHover, !!state.pinned); }
map.on("mousemove", e => { if (!COLD) return; lastHover = cellAt(e.latlng); if (!state.pinned) showCell(lastHover, false); });
map.on("mouseout", () => { lastHover = null; if (!state.pinned) showCell(null); });
map.on("click", e => {
  if (!COLD) return;
  const cell = cellAt(e.latlng);
  if (pinMarker) { map.removeLayer(pinMarker); pinMarker = null; }
  if (!cell || (state.pinned && state.pinned.i === cell.i)) { state.pinned = null; refreshReadout(); return; }
  state.pinned = cell;
  const h = D.res / 2;
  pinMarker = L.rectangle([[cell.lat - h, cell.lon - h], [cell.lat + h, cell.lon + h]],
    { color: "#111", weight: 2, fill: false }).addTo(map);
  refreshReadout();
});

loadData().then(() => {
  document.getElementById("loading").remove();
  sync(); draw();
  const q = new URLSearchParams(location.hash.slice(1));       // e.g. #pin=45.52,-122.68 (used for testing)
  if (q.get("pin")) { const [la, lo] = q.get("pin").split(",").map(Number); map.fire("click", { latlng: L.latLng(la, lo) }); }
  if (q.get("metric")) { state.metric = q.get("metric"); document.getElementById("metric").value = state.metric; sync(); draw(); refreshReadout(); }
  if (q.get("stat")) { state.stat = q.get("stat"); sync(); draw(); refreshReadout(); }
});
</script>
</body>
</html>
"""

if __name__ == "__main__":
    main()
