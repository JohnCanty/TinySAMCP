const statusLine = document.getElementById("statusLine");
const detail = document.getElementById("detail");
const portSelect = document.getElementById("portSelect");
const deviceSelect = document.getElementById("deviceSelect");
const errorBox = document.getElementById("error");
const connectBtn = document.getElementById("connectBtn");
const disconnectBtn = document.getElementById("disconnectBtn");
const readTraceBtn = document.getElementById("readTraceBtn");
const captureScreenBtn = document.getElementById("captureScreenBtn");
const THEME_KEY = "tinysamcp-theme";

function currentTheme() {
  return document.documentElement.dataset.theme === "grayscale" ? "grayscale" : "logo";
}

function applyTheme(theme) {
  const next = theme === "grayscale" ? "grayscale" : "logo";
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem(THEME_KEY, next); } catch (err) {}
  const logoBtn = document.getElementById("themeLogo");
  const grayBtn = document.getElementById("themeGray");
  if (logoBtn) logoBtn.setAttribute("aria-pressed", next === "logo" ? "true" : "false");
  if (grayBtn) grayBtn.setAttribute("aria-pressed", next === "grayscale" ? "true" : "false");
}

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
    const tag = port.likely_analyzer || port.likely_tinysa ? "likely analyzer" : "serial";
    option.textContent = `${port.device} (${tag})`;
    if (selected && selected === port.device) option.selected = true;
    portSelect.appendChild(option);
  }
}

function renderWrites(status) {
  const permissions = status.write_permissions || {};
  const tools = status.write_tools || [];
  const list = document.getElementById("writeList");
  const summary = document.getElementById("writeSummary");
  const allowed = tools.filter(tool => permissions[tool.name]).map(tool => tool.name);
  if (!tools.length) {
    summary.textContent = status.selected_profile === "rigexpert-matchday"
      ? "This selection has no write tools. MATCHDAY identity reads do not change the analyzer."
      : "Write permission state is not available yet.";
  } else if (!allowed.length) {
    summary.textContent = "All write tools are off. An AI cannot change a setting until you enable a permission.";
  } else {
    summary.textContent = "Allowed write tools: " + allowed.join(", ") + ".";
  }
  list.innerHTML = "";
  for (const tool of tools) {
    const on = Boolean(permissions[tool.name]);
    const item = document.createElement("li");
    const copy = document.createElement("div");
    copy.className = "write-copy";
    copy.innerHTML = `<strong>${tool.label}</strong><span class="muted">${tool.description} Tool: <code>${tool.name}</code></span>`;
    const state = document.createElement("span");
    state.className = "write-state " + (on ? "on" : "off");
    state.textContent = on ? "Allowed" : "Off";
    const toggle = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = on;
    box.dataset.permission = tool.name;
    box.addEventListener("change", () => setPermission(tool.name, box.checked));
    toggle.appendChild(box);
    toggle.appendChild(document.createTextNode(on ? "On" : "Off"));
    item.appendChild(copy);
    item.appendChild(state);
    item.appendChild(toggle);
    list.appendChild(item);
  }
}

async function setPermission(name, enabled) {
  showError("");
  try {
    await api("/api/permissions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, enabled }),
    });
    await refresh();
  } catch (err) {
    showError(err.message);
    await refresh().catch(() => {});
  }
}

async function setAllPermissions(enabled) {
  showError("");
  try {
    await api("/api/permissions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ all: enabled }),
    });
    await refresh();
  } catch (err) {
    showError(err.message);
  }
}

function renderStatus(status) {
  statusLine.textContent = status.message;
  statusLine.className = "status " + (status.connected ? "ok" : "idle");
  fillPorts(status.ports || [], status.port);
  fillDevice(status);
  connectBtn.disabled = status.connected;
  disconnectBtn.disabled = !status.connected;
  readTraceBtn.disabled = !status.connected;
  if (captureScreenBtn) captureScreenBtn.disabled = !status.connected;
  renderWrites(status);
  renderLogging(status.logging || {});
  if (status.connected && status.identity) {
    document.getElementById("deviceModel").textContent = status.identity.model;
    document.getElementById("deviceFw").textContent = "Firmware " + status.identity.firmware;
    detail.textContent = status.writes_enabled
      ? "Connected on " + status.port + ". Enabled write tools can change analyzer settings."
      : "Connected on " + status.port + ". Measurement settings stay as they are until a write permission is enabled.";
  } else {
    document.getElementById("deviceModel").textContent = "—";
    document.getElementById("deviceFw").textContent = "Firmware —";
    document.getElementById("deviceBat").textContent = "Battery —";
    detail.textContent = "Choose the device firmware, plug in the analyzer, close any other program using the USB port, then connect.";
  }
}

function fillDevice(status) {
  const profiles = status.device_profiles || [];
  if (profiles.length) {
    deviceSelect.innerHTML = "<legend>Device</legend>";
    for (const profile of profiles) {
      const label = document.createElement("label");
      const input = document.createElement("input");
      input.type = "radio";
      input.name = "deviceProfile";
      input.value = profile.id;
      input.checked = profile.id === (status.selected_profile || "tinysa");
      input.disabled = Boolean(status.connected);
      input.addEventListener("change", () => chooseDevice(profile.id));
      label.appendChild(input);
      label.appendChild(document.createTextNode(" " + profile.label));
      deviceSelect.appendChild(label);
    }
  }
  const selected = status.selected_device || "tinySA / tinySA Ultra";
  document.getElementById("selectedDevice").textContent = "Selected device: " + selected;
}

async function chooseDevice(profile) {
  showError("");
  try {
    await api("/api/device-profile", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ profile }),
    });
    await refresh();
    await loadTools();
  } catch (err) {
    showError(err.message);
    await refresh().catch(() => {});
    await loadTools().catch(() => {});
  }
}

async function refresh() {
  const status = await api("/api/status");
  renderStatus(status);
}

document.getElementById("refreshPorts").onclick = () => refresh().catch(err => showError(err.message));
deviceSelect.querySelectorAll("input[name=deviceProfile]").forEach(input => {
  input.addEventListener("change", () => chooseDevice(input.value));
});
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
    await loadTools();
  } catch (err) {
    showError(err.message);
    await refresh().catch(() => {});
    await loadTools().catch(() => {});
  }
};
disconnectBtn.onclick = async () => {
  showError("");
  try {
    await api("/api/disconnect", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    await refresh();
    await loadTools();
  } catch (err) {
    showError(err.message);
    await loadTools().catch(() => {});
  }
};
if (captureScreenBtn) captureScreenBtn.onclick = async () => {
  showError("");
  try {
    const shot = await api("/api/screenshot");
    document.getElementById("screenSummary").textContent =
      `${shot.model || "Analyzer"} screen ${shot.width}×${shot.height}, ${shot.format}.`;
    const image = document.getElementById("screenImage");
    image.hidden = false;
    image.src = "data:image/png;base64," + shot.png_base64;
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

function commandKey(payload) {
  return JSON.stringify({
    profile: payload.profile || "",
    family: payload.family || "",
    note: payload.note || "",
    commands: payload.commands || [],
    tools: payload.tools || [],
  });
}

async function loadTools() {
  const payload = await api("/api/tools");
  const key = commandKey(payload);
  if (loadTools.lastKey === key) return;
  loadTools.lastKey = key;
  const note = document.getElementById("commandNote");
  if (note) note.textContent = payload.note || "";
  const nanovna = String(payload.profile || "").startsWith("nanovna-");
  const tinySAOnly = new Set(["read_rbw", "read_status", "set_rbw", "set_trace_settings", "rbw", "status"]);
  const list = document.getElementById("toolList");
  list.innerHTML = "";
  for (const command of payload.commands || []) {
    if (nanovna && (tinySAOnly.has(command.command) || tinySAOnly.has(command.tool))) continue;
    const item = document.createElement("li");
    const kind = command.kind === "write" ? "Write" : "Read";
    const tool = !nanovna && command.tool ? ` Tool: <code>${command.tool}</code>` : "";
    item.innerHTML = `<code>${command.command}</code> — ${command.description || ""} ${kind}.${tool}`;
    list.appendChild(item);
  }
  const mcpSection = document.getElementById("mcpToolsSection");
  const mcpList = document.getElementById("mcpToolList");
  if (mcpSection) mcpSection.hidden = nanovna;
  if (mcpList) {
    mcpList.innerHTML = "";
    if (!nanovna) {
      for (const tool of payload.tools || []) {
        const item = document.createElement("li");
        const command = tool.command ? ` Console: <code>${tool.command}</code>.` : "";
        item.innerHTML = `<code>${tool.name}</code> — ${tool.description || ""}${command}`;
        mcpList.appendChild(item);
      }
    }
  }
}
loadTools.lastKey = "";

function loggingFieldFocused() {
  const ids = ["logEnabled", "logFull", "logFile", "logSyslog", "logFilePath", "logSyslogHost", "logSyslogPort", "logSyslogProtocol"];
  return ids.some(id => document.activeElement === document.getElementById(id));
}

function renderLogging(logging) {
  if (loggingFieldFocused()) return;
  const enabled = Boolean(logging.enabled);
  const full = Boolean(logging.full);
  const destFile = Boolean(logging.dest_file);
  const destSyslog = Boolean(logging.dest_syslog);
  const enabledBox = document.getElementById("logEnabled");
  if (!enabledBox) return;
  enabledBox.checked = enabled;
  document.getElementById("logFull").checked = full;
  document.getElementById("logFile").checked = destFile;
  document.getElementById("logSyslog").checked = destSyslog;
  if (logging.file_path) document.getElementById("logFilePath").value = logging.file_path;
  if (logging.syslog_host) document.getElementById("logSyslogHost").value = logging.syslog_host;
  if (logging.syslog_port) document.getElementById("logSyslogPort").value = logging.syslog_port;
  if (logging.syslog_protocol) document.getElementById("logSyslogProtocol").value = logging.syslog_protocol;
  const summary = document.getElementById("logSummary");
  if (!enabled) {
    summary.textContent = "Logging is off. Turn it on here to write a file, send remote syslog, or both. Full logging records every AI request, every command sent to the device, and every reply.";
    return;
  }
  const dest = [];
  if (destFile) dest.push("file " + (logging.file_path || "tinysamcp.log"));
  if (destSyslog) dest.push("syslog " + (logging.syslog_host || "127.0.0.1") + ":" + (logging.syslog_port || 514));
  const mode = full ? "Full logging is on" : "Logging is on";
  summary.textContent = dest.length
    ? mode + ". Destinations: " + dest.join(", ") + "."
    : mode + ". Choose write to a file, remote syslog, or both.";
}

async function applyLogging() {
  showError("");
  try {
    await api("/api/logging", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        enabled: document.getElementById("logEnabled").checked,
        full: document.getElementById("logFull").checked,
        dest_file: document.getElementById("logFile").checked,
        dest_syslog: document.getElementById("logSyslog").checked,
        file_path: document.getElementById("logFilePath").value,
        syslog_host: document.getElementById("logSyslogHost").value,
        syslog_port: Number(document.getElementById("logSyslogPort").value),
        syslog_protocol: document.getElementById("logSyslogProtocol").value,
      }),
    });
    await refresh();
  } catch (err) {
    showError(err.message);
    await refresh().catch(() => {});
  }
}

document.getElementById("enableAllWrites").onclick = () => setAllPermissions(true);
document.getElementById("disableAllWrites").onclick = () => setAllPermissions(false);
if (document.getElementById("applyLogging")) {
  document.getElementById("applyLogging").onclick = () => applyLogging();
}
document.getElementById("themeLogo").onclick = () => applyTheme("logo");
document.getElementById("themeGray").onclick = () => applyTheme("grayscale");
applyTheme(currentTheme());
document.getElementById("mcpUrl").textContent = `${location.origin}/mcp`;
refresh().catch(err => showError(err.message));
loadTools().catch(err => showError(err.message));
setInterval(() => {
  refresh().catch(() => {});
  loadTools().catch(() => {});
}, 4000);
