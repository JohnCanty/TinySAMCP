const statusLine = document.getElementById("statusLine");
const detail = document.getElementById("detail");
const portSelect = document.getElementById("portSelect");
const errorBox = document.getElementById("error");
const connectBtn = document.getElementById("connectBtn");
const disconnectBtn = document.getElementById("disconnectBtn");
const readTraceBtn = document.getElementById("readTraceBtn");

function showError(message) {
  errorBox.hidden = !message;
  errorBox.textContent = message || "";
}

async function api(path, options) {
  const response = await fetch(path, options);
  const payload = await response.json();
  if (!response.ok || payload.error) {
    throw new Error(payload.error || response.statusText);
  }
  return payload;
}

function fillPorts(ports, selected) {
  portSelect.innerHTML = "";
  if (!ports.length) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "No serial ports found";
    portSelect.appendChild(option);
    return;
  }
  for (const port of ports) {
    const option = document.createElement("option");
    option.value = port.device;
    const tag = port.likely_tinysa ? "likely tinySA" : "serial";
    option.textContent = `${port.device} (${tag})`;
    if (selected && selected === port.device) option.selected = true;
    portSelect.appendChild(option);
  }
}

function renderStatus(status) {
  statusLine.textContent = status.message;
  statusLine.className = "status " + (status.connected ? "ok" : "idle");
  fillPorts(status.ports || [], status.port);
  connectBtn.disabled = status.connected;
  disconnectBtn.disabled = !status.connected;
  readTraceBtn.disabled = !status.connected;
  if (status.connected && status.identity) {
    document.getElementById("deviceModel").textContent = status.identity.model;
    document.getElementById("deviceFw").textContent = "Firmware " + status.identity.firmware;
    detail.textContent = "Connected on " + status.port + ". Measurement settings stay as they are on the analyzer.";
  } else {
    document.getElementById("deviceModel").textContent = "—";
    document.getElementById("deviceFw").textContent = "Firmware —";
    document.getElementById("deviceBat").textContent = "Battery —";
    detail.textContent = "Plug in the analyzer, close any other program using the USB port, then connect.";
  }
}

async function refresh() {
  const status = await api("/api/status");
  renderStatus(status);
}

document.getElementById("refreshPorts").onclick = () => refresh().catch(err => showError(err.message));
connectBtn.onclick = async () => {
  showError("");
  try {
    const port = portSelect.value || null;
    await api("/api/connect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(port ? { port } : {}),
    });
    await refresh();
  } catch (err) {
    showError(err.message);
    await refresh().catch(() => {});
  }
};
disconnectBtn.onclick = async () => {
  showError("");
  try {
    await api("/api/disconnect", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    await refresh();
  } catch (err) {
    showError(err.message);
  }
};
readTraceBtn.onclick = async () => {
  showError("");
  try {
    const trace = await api("/api/trace?which=2");
    const peak = trace.peak
      ? `Peak ${trace.peak.level} ${trace.unit || ""} at ${trace.peak.frequency_hz} Hz.`
      : "No peak.";
    document.getElementById("traceSummary").textContent = `${trace.count} points. ${peak}`;
    const dump = document.getElementById("traceDump");
    dump.hidden = false;
    dump.textContent = JSON.stringify(trace, null, 2);
  } catch (err) {
    showError(err.message);
  }
};

async function loadTools() {
  const payload = await api("/api/tools");
  const list = document.getElementById("toolList");
  list.innerHTML = "";
  for (const tool of payload.tools) {
    const item = document.createElement("li");
    item.innerHTML = `<code>${tool.name}</code> — ${tool.description || ""}`;
    list.appendChild(item);
  }
}

document.getElementById("mcpUrl").textContent = `${location.origin}/mcp`;
refresh().catch(err => showError(err.message));
loadTools().catch(err => showError(err.message));
setInterval(() => refresh().catch(() => {}), 4000);
