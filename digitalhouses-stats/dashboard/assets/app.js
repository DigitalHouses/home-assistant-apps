const $ = (id) => document.getElementById(id);

// Browser-provided ISO 3166 region names, always in English.
const countryNames = typeof Intl.DisplayNames === "function"
  ? new Intl.DisplayNames(["en"], { type: "region" }) : null;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

async function getJson(path) {
  const response = await fetch(path, { cache: "no-store" });
  if (!response.ok) throw new Error(path + " returned HTTP " + response.status);
  return response.json();
}

function setStatus(ok, message) {
  $("status-dot").className = "dot " + (ok ? "ok" : "error");
  $("status-text").textContent = message;
}

function tableRows(target, rows, render, colspan) {
  const body = $(target);
  body.innerHTML = "";
  if (!rows.length) {
    body.innerHTML = '<tr><td class="empty" colspan="' + colspan + '">No data</td></tr>';
    return;
  }
  for (const row of rows) body.insertAdjacentHTML("beforeend", render(row));
}

function countryName(code) {
  if (!code || ["XX", "ZZ"].includes(String(code).toUpperCase())) return "Unknown";
  try {
    return countryNames?.of(String(code).toUpperCase()) || String(code);
  } catch {
    return String(code);
  }
}

// Numeric version ordering, newest first (e.g. 0.5.107 before 0.5.96).
const versionOrder = new Intl.Collator("en", {numeric:true, sensitivity:"base"});
function compareVersions(a,b) {
  return versionOrder.compare(String(b.version), String(a.version));
}

let distributionMode = "version";
let distributionVersions = [], distributionCountries = [];

function renderDistribution() {
  const byCountry = distributionMode === "country";
  $("distribution-title").textContent = byCountry ? "Countries" : "Versions";
  $("distribution-description").textContent = "Latest reported " + (byCountry ? "country" : "version") + " per installation";
  $("distribution-column").textContent = byCountry ? "Country" : "Version";
  $("distribution-column").className = byCountry ? "distribution-country" : "";
  $("show-versions").setAttribute("aria-pressed", String(!byCountry));
  $("show-countries").setAttribute("aria-pressed", String(byCountry));

  const grouped = new Map();
  // Seed product order from the existing version table.
  for (const r of distributionVersions) {
    const key = r.product || r.name;
    if (!grouped.has(key)) grouped.set(key, []);
    if (!byCountry) grouped.get(key).push(r);
  }
  if (byCountry) {
    for (const c of distributionCountries) {
      for (const r of c.products || []) {
        const key = r.product || r.name;
        if (!grouped.has(key)) grouped.set(key, []);
        const group = grouped.get(key);
        const country = countryName(c.country) === "Unknown" ? "XX" : c.country;
        const existing = group.find(row => row.country === country);
        if (existing) {
          existing.observed_installations += Number(r.observed_installations) || 0;
          existing.active_7d += Number(r.active_7d) || 0;
        } else {
          group.push({...r, country, observed_installations:Number(r.observed_installations) || 0, active_7d:Number(r.active_7d) || 0});
        }
      }
    }
  }
  const compareCountries = (a,b) => b.observed_installations - a.observed_installations ||
    countryName(a.country).localeCompare(countryName(b.country), "en");
  if (byCountry) {
    const rows = Array.from(grouped.values()).flatMap(group => {
      if (!group.length) return [];
      const totals = group.reduce((sum, r) => ({
        observed_installations: sum.observed_installations + r.observed_installations,
        active_7d: sum.active_7d + r.active_7d
      }), {observed_installations:0, active_7d:0});
      return [
        {...totals, name:group[0].name || group[0].product, total:true},
        ...group.sort(compareCountries)
      ];
    });
    tableRows("versions", rows, r => r.total
      ? '<tr class="distribution-product-total"><td class="product">' + escapeHtml(r.name) +
        '</td><td></td><td>' + escapeHtml(r.observed_installations) + '</td><td>' + escapeHtml(r.active_7d) + '</td></tr>'
      : '<tr><td></td><td class="distribution-country">' + escapeHtml(countryName(r.country)) +
        '</td><td>' + escapeHtml(r.observed_installations) + '</td><td>' + escapeHtml(r.active_7d) + '</td></tr>', 4);
    return;
  }
  tableRows("versions", Array.from(grouped.values()).flatMap(group =>
    group.sort(compareVersions).map((r,i) => ({...r, first:i===0}))), r =>
    '<tr><td class="product">' + (r.first ? escapeHtml(r.name || r.product) : "") +
    '</td><td>' + escapeHtml(r.version) + '</td><td>' + escapeHtml(r.observed_installations) +
    '</td><td>' + escapeHtml(r.active_7d) + '</td></tr>', 4);
}

function setDistributionMode(mode) {
  distributionMode = mode;
  renderDistribution();
}

const expandedCountries = new Set();
let siteTimezone = "UTC", timezoneFallback = true;

function formatSiteTime(value) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en-GB", {
    timeZone:siteTimezone, day:"2-digit", month:"short", year:"numeric",
    hour:"2-digit", minute:"2-digit", second:"2-digit", hourCycle:"h23"
  }).format(new Date(value));
}
function timezoneLabel() {
  return siteTimezone + (timezoneFallback ? " (fallback: LXC timezone unavailable)" : "");
}
function updateTimezone(data) {
  const changed = siteTimezone !== data.timezone || timezoneFallback !== Boolean(data.timezone_fallback);
  if (typeof data.timezone !== "string") return false;
  siteTimezone = data.timezone;
  timezoneFallback = Boolean(data.timezone_fallback);
  $("timezone").textContent = timezoneLabel();
  return changed;
}
const countryPalette = ["#699bd4", "#50bba7", "#e0ae72", "#a58bd4", "#d67f91", "#80c6e1", "#9ebc76", "#a0a8bd", "#7889a0"];

const productPalette = [...countryPalette, "#c58d64", "#83a5e6", "#ca90c7"];

function renderDonut(entries, {donutId, legendId, totalId, palette, limit, emptyLabel}) {
  entries = entries.filter(r => r.count > 0).sort((a,b) => b.count-a.count || a.name.localeCompare(b.name));
  const total = entries.reduce((sum,r) => sum+r.count, 0);
  const visible = entries.slice(0,limit);
  if (entries.length > limit) visible.push({name:"Other", count:entries.slice(limit).reduce((sum,r)=>sum+r.count,0)});
  const donut = $(donutId), legend = $(legendId);
  $(totalId).textContent = total;
  legend.replaceChildren();
  let start = 0;
  const stops = visible.map((r,i) => {
    const end = start + r.count / total * 100;
    const color = palette[i] || "hsl(" + ((i * 137.508) % 360) + " 55% 65%)";
    const stop = color + " " + start + "% " + end + "%";
    start = end;
    const line = document.createElement("div");
    line.className = "legend-row";
    const swatch = document.createElement("i");
    swatch.style.background = color;
    const name = document.createElement("span");
    name.textContent = r.name;
    name.title = r.name;
    const count = document.createElement("strong");
    count.textContent = r.count;
    const pct = document.createElement("small");
    pct.textContent = (r.count / total * 100).toFixed(1) + "%";
    line.append(swatch,name,count,pct);
    legend.append(line);
    return stop;
  });
  donut.style.background = stops.length ? "conic-gradient(" + stops.join(",") + ")" : "var(--border)";
  donut.setAttribute("aria-label", total ? visible.map(r=>r.name+": "+r.count+" installations").join("; ") : emptyLabel);
  if (!total) legend.textContent = "No data";
}

function renderCountryChart(rows) {
  renderDonut(rows.map(r => ({name:countryName(r.country), count:Math.max(0,Number(r.observed_installations)||0)})), {
    donutId:"country-donut", legendId:"country-legend", totalId:"donut-total",
    palette:countryPalette, limit:8, emptyLabel:"No country data"
  });
}

function renderProductChart(versions) {
  const products = new Map();
  // Each installation belongs to exactly one latest version within its product.
  for (const r of versions) {
    const key = r.product || r.name;
    const count = Math.max(0,Number(r.observed_installations)||0);
    if (!count) continue;
    if (!products.has(key)) products.set(key,{name:r.name || r.product,count:0});
    products.get(key).count += count;
  }
  $("product-count").textContent = products.size;
  renderDonut(Array.from(products.values()), {
    donutId:"product-donut", legendId:"product-legend", totalId:"product-donut-total",
    palette:productPalette, limit:Infinity, emptyLabel:"No product data"
  });
}

function renderCountries(rows) {
  const body = $("countries");
  body.innerHTML = "";
  let total = 0;

  $("country-count").textContent = rows.length;
  const newest = rows
    .filter((row) => row.first_seen)
    .reduce((latest, row) =>
      !latest || new Date(row.first_seen) > new Date(latest.first_seen) ? row : latest,
      null);
  $("country-newest-name").textContent = newest ? countryName(newest.country) : "—";
  $("country-newest-first-seen").textContent = newest
    ? formatSiteTime(newest.first_seen)
    : "—";

  if (!rows.length) {
    body.innerHTML = '<tr><td class="empty" colspan="2">No data</td></tr>';
  }

  for (const country of rows) {
    const count = Number(country.observed_installations) || 0;
    const key = String(country.country || "XX");
    total += count;
    const group = document.createElement("tr");
    group.className = "country-summary-row";
    const nameCell = group.insertCell();
    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "country-toggle";
    toggle.textContent = countryName(country.country);
    const products = country.products || [];
    toggle.disabled = !products.length;
    nameCell.append(toggle);
    group.insertCell().textContent = count;
    body.append(group);
    const details = products.map(product => {
      const tr = document.createElement("tr");
      tr.className = "country-product-row";
      const name = tr.insertCell();
      name.className = "country-product-name";
      name.textContent = product.name || product.product;
      tr.insertCell().textContent = Number(product.observed_installations) || 0;
      body.append(tr);
      return tr;
    });
    function update() {
      const open = expandedCountries.has(key);
      toggle.setAttribute("aria-expanded", String(open));
      for (const tr of details) tr.hidden = !open;
    }
    toggle.addEventListener("click", () => {
      if (expandedCountries.has(key)) expandedCountries.delete(key);
      else expandedCountries.add(key);
      update();
    });
    update();
  }

  $("country-total").textContent = total;
}

function renderProtocol(summary) {
  const v1 = Number(summary.protocol_v1) || 0;
  const v2 = Number(summary.protocol_v2) || 0;
  const total = v1 + v2;
  const share = total ? v1 / total * 100 : 0;
  const pct1 = Math.round(share);
  const pct2 = 100 - pct1;
  $("protocol-v1-percent").textContent = "v1 " + (total ? "(" + pct1 + "%)" : "—");
  $("protocol-v2-percent").textContent = "v2 " + (total ? "(" + pct2 + "%)" : "—");
  $("protocol-v1-count").textContent = total ? String(v1) : "—";
  $("protocol-v2-count").textContent = total ? String(v2) : "—";
  $("protocol-v1-bar").style.width = share + "%";
  $("protocol-v2-bar").style.width = (total ? 100 - share : 0) + "%";
  $("protocol-bar").setAttribute("aria-label", total
    ? "v1: " + v1 + " installations (" + pct1 + "%); v2: " + v2 + " installations (" + pct2 + "%)"
    : "No protocol data");
}

function formatLastHeartbeat(value) {
  if (!value) {
    return { relative: "—", exact: "No data" };
  }

  const date = new Date(value);
  const deltaSeconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));

  let relative;
  if (deltaSeconds < 60) {
    relative = "just now";
  } else if (deltaSeconds < 3600) {
    relative = Math.floor(deltaSeconds / 60) + " min ago";
  } else if (deltaSeconds < 86400) {
    relative = Math.floor(deltaSeconds / 3600) + " h ago";
  } else {
    relative = Math.floor(deltaSeconds / 86400) + " d ago";
  }

  return {
    relative,
    exact: formatSiteTime(date)
  };
}

function dayLabel(day) {
  return day.slice(8, 10) + "." + day.slice(5, 7);
}

function renderChart(points) {
  const chart = $("chart");
  chart.innerHTML = "";

  if (!points.length) {
    chart.textContent = "No data";
    return;
  }

  const maxTotal = Math.max(1, ...points.map((p) => Number(p.total_installations) || 0));
  const step = Math.max(1, Math.ceil(maxTotal / 4));
  const ceiling = step * 4;
  points.forEach((point, index) => {
    const total = Math.max(0, Number(point.total_installations) || 0);
    const active = Math.max(0, Math.min(total, Number(point.active_installations) || 0));
    const inactive = total - active;

    const day = document.createElement("div");
    day.className = "day-wrap";
    day.title = point.day + " · Known: " + total + " · Active 7d: " + active + " · Inactive: " + inactive;
    day.setAttribute("aria-label", day.title);
    day.setAttribute("tabindex", "0");

    const bars = document.createElement("div");
    bars.className = "bars";
    const column = document.createElement("div");
    column.className = "stacked-column";
    column.style.height = (total / ceiling * 100) + "%";
    // Flex column-reverse places inactive at the baseline and active above it.
    for (const [kind, count] of [["inactive", inactive], ["active", active]]) {
      const segment = document.createElement("div");
      segment.className = "stacked-segment " + kind + "-segment";
      segment.style.height = (total ? count / total * 100 : 0) + "%";
      column.appendChild(segment);
    }
    bars.appendChild(column);
    // Anchor labels to the upper edge of each segment, outside the clipped
    // column. Separate labels when the active segment is very short.
    if (total > 0) {
      const inactiveTop = inactive / ceiling * 100;
      const totalTop = total / ceiling * 100;
      for (const [kind, count, bottom] of [
        ["inactive", inactive, "calc(" + inactiveTop + "% + 2px)"],
        ["active", active, "max(calc(" + totalTop + "% + 2px), calc(" + inactiveTop + "% + 13px))"]
      ]) {
        const value = document.createElement("span");
        value.className = "stacked-value " + kind + "-value";
        value.textContent = String(count);
        value.style.bottom = bottom;
        value.setAttribute("aria-hidden", "true");
        bars.appendChild(value);
      }
    }
    day.appendChild(bars);

    const label = document.createElement("span");
    label.className = "day-label";
    if (index === 0 || index === points.length - 1 ||
        (index % 7 === 0 && points.length - 1 - index >= 4)) {
      label.textContent = dayLabel(point.day);
    }
    day.appendChild(label);
    chart.appendChild(day);
  });

  const axis = document.createElement("div");
  axis.className = "history-axis";
  axis.setAttribute("aria-hidden", "true");
  for (let i = 0; i <= 4; i++) {
    const line = document.createElement("div");
    line.className = "history-gridline";
    line.style.bottom = (i * 25) + "%";
    const tick = document.createElement("span");
    tick.textContent = String(i * step);
    line.appendChild(tick);
    axis.appendChild(line);
  }
  chart.appendChild(axis);
}

// Manual and event-driven refresh share one queue. A batch received during
// a request schedules one follow-up, never overlapping requests.
let statsScope = "client";
function setStatsScope(scope) {
  statsScope = scope;
  return load();
}
function scopedPath(path, scope) {
  return path + (path.includes("?") ? "&" : "?") + "scope=" + scope;
}
// A summary probe catches ordinary heartbeats, expiry of activity windows,
// and Almaty midnight even when no notification is emitted.
let lastSummary = null;
let probeRunning = false;
async function pollSummary() {
  if (document.hidden || refreshRunning || probeRunning) return;
  probeRunning = true;
  const scope = statsScope, previous = lastSummary;
  try {
    const summary = await getJson(scopedPath("/api/summary", scope));
    if (scope !== statsScope || refreshRunning || previous !== lastSummary) return;
    if (JSON.stringify(summary) !== previous) {
      await load();
    } else {
      $("last-heartbeat").textContent = formatLastHeartbeat(summary.last_heartbeat).relative;
    }
  } catch (error) {
    if (scope === statsScope && !refreshRunning && previous === lastSummary) {
      lastSummary = null;
      setStatus(false, "Unavailable");
    }
  } finally {
    probeRunning = false;
  }
}
let refreshRunning = false;
let refreshQueued = false;
async function load() {
  if (refreshRunning) {
    refreshQueued = true;
    return;
  }
  refreshRunning = true;
  try {
    do {
      refreshQueued = false;
      await loadData();
    } while (refreshQueued);
  } finally {
    refreshRunning = false;
  }
}

async function loadData() {
  // Connection status is not a loading indicator. Keep the last known
  // connectivity state while fetching new data, including scope switches.
  $("refresh").disabled = true;

  const scope = statsScope;
  try {
    const [summary, versions, countries, history] = await Promise.all([
      getJson(scopedPath("/api/summary", scope)),
      getJson(scopedPath("/api/versions", scope)),
      getJson(scopedPath("/api/countries", scope)),
      getJson(scopedPath("/api/installation-history?days=30", scope))
    ]);

    // Do not display a stale scope if the selection changed during a request.
    if (scope !== statsScope) return;
    $("scope-all").setAttribute("aria-pressed", String(scope === "all"));
    $("scope-clients").setAttribute("aria-pressed", String(scope === "client"));
    $("scope-my").setAttribute("aria-pressed", String(scope === "my"));
    // Capture immediately before updating, not before the asynchronous requests.
    const scrollX = window.scrollX, scrollY = window.scrollY;
    updateTimezone(summary);
    $("known").textContent = summary.observed_installations;
    $("active24").textContent = summary.active_24h;
    $("active7").textContent = summary.active_7d;
    $("active30").textContent = summary.active_30d;
    $("heartbeats").textContent = summary.heartbeats;
    $("heartbeats-today").textContent = summary.heartbeats_today;
    renderProtocol(summary);

    const lastHeartbeat = formatLastHeartbeat(summary.last_heartbeat);
    $("last-heartbeat").textContent = lastHeartbeat.relative;
    $("last-heartbeat-exact").textContent = lastHeartbeat.exact;

    distributionVersions = versions;
    distributionCountries = countries;
    renderDistribution();

    renderCountries(countries);
    renderProductChart(versions);
    renderCountryChart(countries);

    renderChart(history);
    if (window.scrollX !== scrollX || window.scrollY !== scrollY) {
      window.scrollTo({left: scrollX, top: scrollY, behavior: "instant"});
    }
    $("updated").textContent = "Updated " + formatSiteTime(new Date());
    lastSummary = JSON.stringify(summary);
    setStatus(true, "Online");
  } catch (error) {
    lastSummary = null;
    console.error(error);
    setStatus(false, "Unavailable");
    $("updated").textContent = error.message;
  } finally {
    $("refresh").disabled = false;
  }
}

$("show-versions").addEventListener("click", () => setDistributionMode("version"));
$("show-countries").addEventListener("click", () => setDistributionMode("country"));
$("scope-all").addEventListener("click", () => setStatsScope("all"));
$("scope-clients").addEventListener("click", () => setStatsScope("client"));
$("scope-my").addEventListener("click", () => setStatsScope("my"));
$("refresh").addEventListener("click", load);
load();
setInterval(pollSummary, 5000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) pollSummary(); });
