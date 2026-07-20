"use strict";

const byId = (id) => document.getElementById(id);

async function fetchJson(path) {
  const response = await fetch(path, {headers: {"Accept": "application/json"}});
  const body = await response.json();
  if (!response.ok) throw new Error(body.error?.message || `HTTP ${response.status}`);
  return body.data;
}

function percent(value) { return value == null ? "—" : `${value.toFixed(1)}%`; }
function bytes(value) {
  if (value == null) return "—";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let number = value, index = 0;
  while (number >= 1024 && index < units.length - 1) { number /= 1024; index += 1; }
  return `${number.toFixed(1)} ${units[index]}`;
}
function duration(seconds) {
  if (seconds == null) return "—";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  return `${days}d ${hours}h`;
}
function applyState(element, state) {
  element.textContent = state || "unknown";
  element.className = `state ${state || "unknown"}`;
}
function rows(container, values, render) {
  container.replaceChildren();
  if (!values.length) { container.textContent = "No data"; return; }
  values.forEach((value) => {
    const row = document.createElement("div"); row.className = "row";
    const label = document.createElement("span"); label.className = "label";
    const state = document.createElement("span"); state.className = "state";
    const rendered = render(value); label.textContent = rendered.label; state.textContent = rendered.state;
    state.classList.add(rendered.state === "active" || rendered.state === "up" ? "ok" : rendered.state);
    row.append(label, state); container.append(row);
  });
}

function drawChart(canvas, points, color) {
  const context = canvas.getContext("2d");
  const width = canvas.width, height = canvas.height, padding = 28;
  context.clearRect(0, 0, width, height); context.strokeStyle = "#33445f"; context.lineWidth = 1;
  for (let value = 0; value <= 100; value += 25) {
    const y = height - padding - (value / 100) * (height - padding * 2);
    context.beginPath(); context.moveTo(padding, y); context.lineTo(width - padding, y); context.stroke();
  }
  if (!points.length) return;
  context.strokeStyle = color; context.lineWidth = 2; context.beginPath();
  points.forEach((point, index) => {
    const x = padding + (index / Math.max(1, points.length - 1)) * (width - padding * 2);
    const y = height - padding - (Math.max(0, Math.min(100, point.value)) / 100) * (height - padding * 2);
    if (index === 0) context.moveTo(x, y); else context.lineTo(x, y);
  });
  context.stroke();
}

async function refresh() {
  try {
    const [metrics, services, network, alerts, cpuHistory, memoryHistory] = await Promise.all([
      fetchJson("/api/v1/metrics/current"), fetchJson("/api/v1/services/current"),
      fetchJson("/api/v1/connectivity/current"), fetchJson("/api/v1/alerts?status=open"),
      fetchJson("/api/v1/metrics/history?metric=cpu_usage_percent"),
      fetchJson("/api/v1/metrics/history?metric=memory_usage_percent")
    ]);
    byId("host-context").textContent = `${metrics.host.hostname} · ${metrics.host.os_name} ${metrics.host.os_version} · ${metrics.sampled_at}`;
    byId("agent-state").textContent = `Agent: ${metrics.stale ? "stale" : metrics.run_status}`;
    byId("agent-state").className = `status ${metrics.stale ? "stale" : (metrics.run_status === "success" ? "ok" : "warning")}`;
    byId("cpu-value").textContent = percent(metrics.cpu?.usage_percent); applyState(byId("cpu-state"), metrics.cpu?.usage_state);
    byId("load-value").textContent = metrics.cpu?.normalized_load_5?.toFixed(2) ?? "—"; applyState(byId("load-state"), metrics.cpu?.load_state);
    byId("memory-value").textContent = percent(metrics.memory?.usage_percent); applyState(byId("memory-state"), metrics.memory?.state);
    byId("swap-value").textContent = metrics.swap?.total_bytes === 0 ? "Not configured" : percent(metrics.swap?.usage_percent); applyState(byId("swap-state"), metrics.swap?.state);
    byId("uptime-value").textContent = duration(metrics.uptime_seconds);
    rows(byId("disk-panel"), metrics.disks, (item) => ({label: `${item.mount_point}: ${percent(item.usage_percent)} · ${bytes(item.free_bytes)} free`, state: item.usage_state}));
    rows(byId("service-panel"), services, (item) => ({label: item.service_name, state: item.state}));
    rows(byId("network-panel"), network, (item) => ({label: `${item.target_name}: ${item.host}${item.port ? `:${item.port}` : ""}`, state: item.is_available ? "up" : "critical"}));
    rows(byId("alert-panel"), alerts, (item) => ({label: `${item.subject}: ${item.message}`, state: item.severity}));
    byId("collection-details").textContent = JSON.stringify({run_id: metrics.run_id, status: metrics.run_status, duration_ms: metrics.collection_duration_ms, errors: metrics.errors}, null, 2);
    drawChart(byId("cpu-chart"), cpuHistory, "#63b3ed"); drawChart(byId("memory-chart"), memoryHistory, "#b794f4");
  } catch (error) {
    byId("agent-state").textContent = `Dashboard error: ${error.message}`; byId("agent-state").className = "status critical";
  }
}

refresh();
setInterval(refresh, 30000);
