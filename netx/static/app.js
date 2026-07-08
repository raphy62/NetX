/* NetX dashboard — vanilla JS single-page app over the NetX REST API. */
"use strict";

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

async function api(path, options = {}) {
  if (options.body) {
    options.headers = { "Content-Type": "application/json", ...options.headers };
    options.body = JSON.stringify(options.body);
  }
  const res = await fetch(path, options);
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch (e) { /* not JSON */ }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  const type = res.headers.get("content-type") || "";
  return type.includes("json") ? res.json() : res.text();
}

let toastTimer;
function toast(message, isError = false) {
  const el = $("#toast");
  el.textContent = message;
  el.className = isError ? "error" : "";
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3500);
}

function badge(text, cls) {
  return `<span class="badge ${cls || text}">${text}</span>`;
}

function fmtDate(value) {
  return value ? new Date(value).toLocaleString() : "—";
}

/* ---- Tabs ---- */
const loaders = {
  dashboard: loadDashboard, devices: loadDevices, ipam: loadNetworks,
  dns: loadZones, dhcp: loadScopes, alerts: loadAlerts,
  config: loadConfig, topology: loadTopology,
};
$$("#tabs button").forEach((btn) => btn.addEventListener("click", () => {
  $$("#tabs button").forEach((b) => b.classList.remove("active"));
  $$(".tab").forEach((t) => t.classList.remove("active"));
  btn.classList.add("active");
  $(`#tab-${btn.dataset.tab}`).classList.add("active");
  loaders[btn.dataset.tab]();
}));

/* ---- Header actions ---- */
$("#btn-discover").addEventListener("click", async () => {
  const target = prompt("CIDR to discover (simulated lab will be generated):", "10.10.0.0/24");
  if (!target) return;
  try {
    const job = await api("/api/discovery/run", {
      method: "POST",
      body: { target, method: "simulated", site: "hq" },
    });
    toast(job.detail || `discovery ${job.status}`, job.status === "failed");
    loadDashboard();
  } catch (err) { toast(err.message, true); }
});

$("#btn-poll").addEventListener("click", async () => {
  try {
    const result = await api("/api/monitoring/poll", { method: "POST" });
    toast(`Polled ${result.devices_polled} devices, ${result.alerts_raised} new alerts`);
    loadDashboard();
  } catch (err) { toast(err.message, true); }
});

/* ---- Dashboard ---- */
async function loadDashboard() {
  const s = await api("/api/dashboard/summary");
  const cards = [
    ["Devices", s.devices.total, ""],
    ["Devices up", s.devices.up, "ok"],
    ["Devices down", s.devices.down, s.devices.down ? "crit" : ""],
    ["Active alerts", s.alerts.active, s.alerts.critical ? "crit" : ""],
    ["Networks", s.ipam.networks, ""],
    ["IP conflicts", s.ipam.conflicts, s.ipam.conflicts ? "crit" : ""],
    ["DNS zones", s.dns.zones, ""],
    ["DHCP leases", s.dhcp.active_leases, ""],
  ];
  $("#summary-cards").innerHTML = cards.map(([label, value, cls]) =>
    `<div class="card ${cls}"><div class="value">${value}</div>
     <div class="label">${label}</div></div>`).join("");

  const jobs = await api("/api/discovery/jobs");
  $("#jobs-table tbody").innerHTML = jobs.map((j) =>
    `<tr><td>${j.target}</td><td>${j.method}</td><td>${badge(j.status,
      j.status === "done" ? "up" : j.status === "failed" ? "down" : "unknown")}</td>
     <td>${j.devices_found}</td><td>${j.detail}</td></tr>`).join("")
    || `<tr><td colspan="5">No discovery jobs yet — click Discover.</td></tr>`;
}

/* ---- Devices ---- */
async function loadDevices() {
  const devices = await api("/api/devices");
  $("#devices-table tbody").innerHTML = devices.map((d) =>
    `<tr><td>${badge(d.status)}</td><td>${d.hostname}</td><td>${d.mgmt_ip}</td>
     <td>${d.vendor}</td><td>${d.model}</td><td>${d.role}</td><td>${d.site}</td>
     <td>${fmtDate(d.last_polled)}</td></tr>`).join("")
    || `<tr><td colspan="8">Inventory empty — run a discovery.</td></tr>`;
}

/* ---- IPAM ---- */
async function loadNetworks() {
  const nets = await api("/api/ipam/networks");
  $("#networks-table tbody").innerHTML = nets.map((n) =>
    `<tr class="clickable" data-id="${n.id}"><td>${n.cidr}</td>
     <td>${n.description}</td><td>${n.site}</td><td>${n.used} / ${n.total}</td>
     <td>${n.utilization_pct}%</td>
     <td><button class="small" data-del="${n.id}">delete</button></td></tr>`).join("")
    || `<tr><td colspan="6">No networks defined.</td></tr>`;
  $$("#networks-table tr.clickable").forEach((row) =>
    row.addEventListener("click", () => loadIPs(row.dataset.id)));
  $$("#networks-table [data-del]").forEach((btn) =>
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      try { await api(`/api/ipam/networks/${btn.dataset.del}`, { method: "DELETE" });
        loadNetworks(); } catch (err) { toast(err.message, true); }
    }));
}

async function loadIPs(networkId) {
  const ips = await api(`/api/ipam/networks/${networkId}/ips`);
  $("#ips-heading").hidden = false;
  $("#ips-table").hidden = false;
  $("#ips-table tbody").innerHTML = ips.map((ip) =>
    `<tr><td>${ip.address}</td><td>${badge(ip.status,
      ip.status === "conflict" ? "conflict" : "unknown")}</td>
     <td>${ip.hostname}</td><td>${ip.mac}</td><td>${ip.source}</td></tr>`).join("")
    || `<tr><td colspan="5">No addresses recorded.</td></tr>`;
}

$("#network-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const data = Object.fromEntries(new FormData(e.target));
  try {
    await api("/api/ipam/networks", { method: "POST", body: data });
    e.target.reset();
    loadNetworks();
  } catch (err) { toast(err.message, true); }
});

/* ---- DNS ---- */
let currentZone = null;
async function loadZones() {
  const zones = await api("/api/dns/zones");
  $("#zones-table tbody").innerHTML = zones.map((z) =>
    `<tr class="clickable" data-id="${z.id}" data-name="${z.name}">
     <td>${z.name}</td><td>${z.kind}</td><td>${z.serial}</td>
     <td><button class="small" data-del="${z.id}">delete</button></td></tr>`).join("")
    || `<tr><td colspan="4">No zones.</td></tr>`;
  $$("#zones-table tr.clickable").forEach((row) =>
    row.addEventListener("click", () => {
      currentZone = { id: row.dataset.id, name: row.dataset.name };
      loadRecords();
    }));
  $$("#zones-table [data-del]").forEach((btn) =>
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      try { await api(`/api/dns/zones/${btn.dataset.del}`, { method: "DELETE" });
        $("#records-panel").hidden = true; loadZones();
      } catch (err) { toast(err.message, true); }
    }));
}

async function loadRecords() {
  if (!currentZone) return;
  $("#records-panel").hidden = false;
  $("#records-heading").textContent = `Records — ${currentZone.name}`;
  const records = await api(`/api/dns/zones/${currentZone.id}/records`);
  $("#records-table tbody").innerHTML = records.map((r) =>
    `<tr><td>${r.name}</td><td>${r.rtype}</td><td>${r.value}</td>
     <td>${r.ttl ?? "—"}</td>
     <td><button class="small" data-del="${r.id}">delete</button></td></tr>`).join("")
    || `<tr><td colspan="5">Zone is empty.</td></tr>`;
  $$("#records-table [data-del]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      try { await api(`/api/dns/records/${btn.dataset.del}`, { method: "DELETE" });
        loadRecords(); } catch (err) { toast(err.message, true); }
    }));
  $("#zone-export").textContent = await api(`/api/dns/zones/${currentZone.id}/export`);
}

$("#zone-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/dns/zones", {
      method: "POST", body: Object.fromEntries(new FormData(e.target)),
    });
    e.target.reset();
    loadZones();
  } catch (err) { toast(err.message, true); }
});

$("#record-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!currentZone) return;
  const form = new FormData(e.target);
  try {
    await api(`/api/dns/zones/${currentZone.id}/records`, {
      method: "POST",
      body: {
        name: form.get("name"), rtype: form.get("rtype"),
        value: form.get("value"), create_ptr: form.get("create_ptr") === "on",
      },
    });
    e.target.reset();
    loadRecords();
  } catch (err) { toast(err.message, true); }
});

/* ---- DHCP ---- */
let currentScope = null;
async function loadScopes() {
  const scopes = await api("/api/dhcp/scopes");
  $("#scopes-table tbody").innerHTML = scopes.map((s) =>
    `<tr class="clickable" data-id="${s.id}" data-name="${s.name}">
     <td>${s.name}</td><td>${s.subnet}</td>
     <td>${s.range_start} – ${s.range_end}</td><td>${s.router || "—"}</td>
     <td><button class="small" data-del="${s.id}">delete</button></td></tr>`).join("")
    || `<tr><td colspan="5">No scopes.</td></tr>`;
  $$("#scopes-table tr.clickable").forEach((row) =>
    row.addEventListener("click", () => {
      currentScope = { id: row.dataset.id, name: row.dataset.name };
      loadLeases();
    }));
  $$("#scopes-table [data-del]").forEach((btn) =>
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      try { await api(`/api/dhcp/scopes/${btn.dataset.del}`, { method: "DELETE" });
        $("#leases-panel").hidden = true; loadScopes();
      } catch (err) { toast(err.message, true); }
    }));
}

async function loadLeases() {
  if (!currentScope) return;
  $("#leases-panel").hidden = false;
  $("#leases-heading").textContent = `Leases — ${currentScope.name}`;
  const leases = await api(`/api/dhcp/scopes/${currentScope.id}/leases`);
  $("#leases-table tbody").innerHTML = leases.map((l) =>
    `<tr><td>${l.ip}</td><td>${l.mac}</td><td>${l.hostname}</td>
     <td>${badge(l.state, l.state === "active" ? "active-lease" : l.state)}</td>
     <td>${fmtDate(l.ends_at)}</td>
     <td>${l.state === "active"
        ? `<button class="small" data-release="${l.id}">release</button>` : ""}</td>
     </tr>`).join("") || `<tr><td colspan="6">No leases.</td></tr>`;
  $$("#leases-table [data-release]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      try { await api(`/api/dhcp/leases/${btn.dataset.release}/release`, { method: "POST" });
        loadLeases(); } catch (err) { toast(err.message, true); }
    }));
}

$("#scope-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/dhcp/scopes", {
      method: "POST", body: Object.fromEntries(new FormData(e.target)),
    });
    e.target.reset();
    loadScopes();
  } catch (err) { toast(err.message, true); }
});

$("#lease-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!currentScope) return;
  try {
    await api(`/api/dhcp/scopes/${currentScope.id}/leases`, {
      method: "POST", body: Object.fromEntries(new FormData(e.target)),
    });
    e.target.reset();
    loadLeases();
  } catch (err) { toast(err.message, true); }
});

/* ---- Alerts ---- */
async function loadAlerts() {
  const alerts = await api("/api/monitoring/alerts");
  $("#alerts-table tbody").innerHTML = alerts.map((a) =>
    `<tr><td>${badge(a.severity)}</td><td>${a.message}</td>
     <td>${badge(a.status, a.status === "active" ? "down" : "unknown")}</td>
     <td>${fmtDate(a.raised_at)}</td>
     <td>${a.status === "active"
        ? `<button class="small" data-ack="${a.id}">ack</button>` : ""}</td>
     </tr>`).join("") || `<tr><td colspan="5">No alerts.</td></tr>`;
  $$("#alerts-table [data-ack]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      await api(`/api/monitoring/alerts/${btn.dataset.ack}/ack`, { method: "POST" });
      loadAlerts();
    }));
}

/* ---- Config management ---- */
async function loadConfig() {
  const devices = await api("/api/devices");
  $("#config-device").innerHTML = devices.map((d) =>
    `<option value="${d.id}">${d.hostname} (${d.mgmt_ip})</option>`).join("");
  if (devices.length) loadSnapshots(devices[0].id);
}

async function loadSnapshots(deviceId) {
  const snaps = await api(`/api/config/devices/${deviceId}/snapshots`);
  $("#snapshots-table tbody").innerHTML = snaps.map((s) =>
    `<tr><td>v${s.version}</td><td>${s.source}</td><td>${fmtDate(s.taken_at)}</td>
     <td><code>${s.sha256.slice(0, 16)}…</code></td></tr>`).join("")
    || `<tr><td colspan="4">No snapshots yet.</td></tr>`;
}

$("#config-device").addEventListener("change", (e) => loadSnapshots(e.target.value));

$("#btn-backup").addEventListener("click", async () => {
  const deviceId = $("#config-device").value;
  if (!deviceId) return toast("no device selected", true);
  try {
    await api(`/api/config/devices/${deviceId}/backup`, { method: "POST" });
    toast("Config backed up");
    loadSnapshots(deviceId);
  } catch (err) { toast(err.message, true); }
});

$("#btn-audit").addEventListener("click", async () => {
  const results = await api("/api/config/audit");
  $("#audit-table").hidden = false;
  $("#audit-table tbody").innerHTML = results.map((r) =>
    `<tr><td>${r.hostname}</td><td>${r.policy_name}</td>
     <td>${badge(r.compliant ? "compliant" : "violation")}</td>
     <td>${badge(r.severity)}</td></tr>`).join("")
    || `<tr><td colspan="4">No policies defined or no configs to audit.</td></tr>`;
});

/* ---- Topology ---- */
const SVG_NS = "http://www.w3.org/2000/svg";
let topoGraph = { nodes: [], links: [] };
let pathLinkIds = new Set();

async function loadTopology() {
  topoGraph = await api("/api/topology/graph");
  const options = topoGraph.nodes.map((n) =>
    `<option value="${n.id}">${n.label}</option>`).join("");
  $("#path-src").innerHTML = options;
  $("#path-dst").innerHTML = options;
  renderTopology();
}

function renderTopology() {
  const svg = $("#topo-canvas");
  svg.innerHTML = "";
  const byId = Object.fromEntries(topoGraph.nodes.map((n) => [n.id, n]));
  for (const link of topoGraph.links) {
    const a = byId[link.a_node_id], b = byId[link.b_node_id];
    if (!a || !b) continue;
    const line = document.createElementNS(SVG_NS, "line");
    line.setAttribute("x1", a.x); line.setAttribute("y1", a.y);
    line.setAttribute("x2", b.x); line.setAttribute("y2", b.y);
    line.setAttribute("class",
      "topo-link" + (pathLinkIds.has(link.id) ? " path" : ""));
    svg.appendChild(line);
  }
  for (const node of topoGraph.nodes) {
    const g = document.createElementNS(SVG_NS, "g");
    g.setAttribute("class", `topo-node ${node.kind}`);
    g.setAttribute("transform", `translate(${node.x},${node.y})`);
    const circle = document.createElementNS(SVG_NS, "circle");
    circle.setAttribute("r", 16);
    const label = document.createElementNS(SVG_NS, "text");
    label.setAttribute("y", 30);
    label.textContent = node.label;
    g.appendChild(circle); g.appendChild(label);
    enableDrag(g, node);
    svg.appendChild(g);
  }
}

function enableDrag(el, node) {
  let dragging = false;
  el.addEventListener("pointerdown", (e) => {
    dragging = true;
    el.setPointerCapture(e.pointerId);
  });
  el.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const svg = $("#topo-canvas");
    const point = new DOMPoint(e.clientX, e.clientY)
      .matrixTransform(svg.getScreenCTM().inverse());
    node.x = Math.round(point.x); node.y = Math.round(point.y);
    renderTopology();
  });
  el.addEventListener("pointerup", async (e) => {
    if (!dragging) return;
    dragging = false;
    el.releasePointerCapture(e.pointerId);
    await api(`/api/topology/nodes/${node.id}/position`, {
      method: "PATCH", body: { x: node.x, y: node.y },
    }).catch((err) => toast(err.message, true));
  });
}

$("#btn-path").addEventListener("click", async () => {
  const src = Number($("#path-src").value);
  const dst = Number($("#path-dst").value);
  if (!src || !dst) return;
  const result = await api("/api/topology/path", {
    method: "POST", body: { src_node_id: src, dst_node_id: dst },
  });
  pathLinkIds = new Set(result.links.map((l) => l.id));
  $("#path-result").textContent = result.found
    ? `${result.total_hops} hop(s): ${result.hops.map((h) => h.label).join(" → ")}`
    : "no path found";
  renderTopology();
});

/* ---- Init ---- */
loadDashboard();
