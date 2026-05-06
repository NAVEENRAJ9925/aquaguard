const state = {
  token: localStorage.getItem("token"),
  user: null,
  route: "dashboard",
  history: [],
  latest: null,
  alerts: [],
  devices: [],
  poller: null,
};

const LIVE_REFRESH_MS = 1000;
const LIVE_SENSOR_WINDOW_MS = 6000;

const nav = [
  ["dashboard", "Dashboard"],
  ["sensors", "Sensor Monitoring"],
  ["image", "ML Prediction"],
  ["alerts", "Alerts"],
  ["history", "Prediction History"],
  ["devices", "Devices"],
  ["reports", "Reports"],
  ["settings", "Settings"],
];

const api = async (path, options = {}) => {
  const headers = options.headers || {};
  if (!(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  if (state.token) headers.Authorization = `Bearer ${state.token}`;
  const res = await fetch(path, { ...options, headers });
  if (!res.ok) throw new Error((await res.json()).detail || "Request failed");
  return res.json();
};

const app = document.getElementById("app");

function statusPill(value) {
  return `<span class="status ${value || "info"}">${(value || "unknown").replaceAll("_", " ")}</span>`;
}

function fmt(value, digits = 1) {
  return value === null || value === undefined ? "-" : Number(value).toFixed(digits);
}

function pct(value) {
  return value === null || value === undefined ? "-" : `${Math.round(Number(value) * 100)}%`;
}

function pct1(value) {
  return value === null || value === undefined ? "-" : `${(Number(value) * 100).toFixed(1)}%`;
}

function modelTable(title, model) {
  if (!model) return `<div class="card"><h3>${title}</h3><p class="small">Model metadata not found.</p></div>`;
  const bestParams = model.best_params
    ? Object.entries(model.best_params).map(([key, value]) => `${key.replace("model__", "")}: ${value}`).join(", ")
    : "-";
  return `<div class="card">
    <h3>${title}</h3>
    <table class="table">
      <tr><td>Model</td><td>${model.model_type || "-"}</td></tr>
      <tr><td>Test Accuracy</td><td>${pct1(model.test_accuracy ?? model.final_validation_accuracy)}</td></tr>
      <tr><td>Labels</td><td>${(model.labels || []).join(", ") || "-"}</td></tr>
      <tr><td>Best Params</td><td>${bestParams}</td></tr>
    </table>
  </div>`;
}

function predictionDetails(result) {
  if (!result) return `<p class="small">No prediction yet.</p>`;
  const sensor = result.sensor_prediction;
  const image = result.image_prediction;
  return `
    <div class="prediction-result">
      <div>
        <div class="label">Final Prediction</div>
        <div class="value">${statusPill(result.final_status)}</div>
      </div>
      ${sensor ? `<div><div class="label">Sensor ML</div><strong>${statusPill(sensor.status)}</strong><div class="small">Confidence: ${pct(sensor.confidence)}</div></div>` : ""}
      ${image ? `<div><div class="label">Image</div><strong>${statusPill(image.status)}</strong><div class="small">Confidence: ${pct(image.confidence)}</div></div>` : ""}
    </div>`;
}

async function init() {
  if (!state.token) return renderLogin();
  try {
    state.user = await api("/api/auth/me");
    await refreshData();
    renderApp();
    startLiveRefresh();
  } catch {
    localStorage.removeItem("token");
    state.token = null;
    stopLiveRefresh();
    renderLogin();
  }
}

function renderLogin() {
  app.innerHTML = `
    <section class="login-shell">
      <div class="login-brand">
        <div class="mark">AquaGuard Edge AI</div>
        <div>
          <h1>Water intelligence for real-time biodiversity protection.</h1>
          <p>Secure IoT monitoring, device-linked data, live dashboard insights, and hybrid ML predictions for water quality teams.</p>
          <div class="login-highlights">
            <div class="login-highlight"><strong>24/7</strong><span>Live sensor watch</span></div>
            <div class="login-highlight"><strong>AI</strong><span>Image and sensor fusion</span></div>
            <div class="login-highlight"><strong>ESP32</strong><span>Edge-ready ingestion</span></div>
          </div>
        </div>
        <p class="small">Demo login: admin@aquaguard.local / admin123</p>
      </div>
      <div class="login-card-wrap">
        <form class="login-card" id="loginForm">
          <h2>Sign in</h2>
          <p>Access your organization dashboard and registered ESP32 devices.</p>
          <div class="field">
            <label>Email</label>
            <input name="email" value="admin@aquaguard.local" />
          </div>
          <div class="field">
            <label>Password</label>
            <input name="password" type="password" value="admin123" />
          </div>
          <p id="loginError" class="small"></p>
          <button class="btn" style="width:100%;margin-top:18px">Login</button>
        </form>
      </div>
    </section>`;
  document.getElementById("loginForm").addEventListener("submit", login);
}

async function login(event) {
  event.preventDefault();
  const form = new FormData(event.target);
  try {
    const result = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
    });
    state.token = result.token;
    localStorage.setItem("token", state.token);
    await init();
  } catch (error) {
    document.getElementById("loginError").textContent = error.message;
  }
}

async function refreshData() {
  const [latest, history, alerts, devices] = await Promise.all([
    api("/api/sensor/latest").catch(() => null),
    api("/api/sensor/history?limit=60").catch(() => []),
    api("/api/alerts").catch(() => []),
    api("/api/devices").catch(() => []),
  ]);
  state.latest = isFreshSensorReading(latest) ? latest : null;
  state.history = history.reverse();
  state.alerts = alerts;
  state.devices = devices;
}

function isFreshSensorReading(reading) {
  if (!reading?.created_at) return false;
  const normalized = String(reading.created_at).includes("T")
    ? String(reading.created_at)
    : `${String(reading.created_at).replace(" ", "T")}Z`;
  const createdAt = new Date(normalized).getTime();
  return Number.isFinite(createdAt) && Date.now() - createdAt <= LIVE_SENSOR_WINDOW_MS;
}

function renderApp() {
  window.scrollTo({ top: 0, left: 0 });
  app.innerHTML = `
    <section class="app-shell">
      <aside class="sidebar">
        <div class="mark">AquaGuard</div>
        <nav class="nav">
          ${nav.map(([key, label]) => `<button data-route="${key}" class="${state.route === key ? "active" : ""}">${label}</button>`).join("")}
        </nav>
        <div class="user-box">
          <strong>${state.user.name}</strong>
          <div>${state.user.email}</div>
          <div style="margin-top:10px">${state.user.role.toUpperCase()} access</div>
        </div>
      </aside>
      <div class="content">
        <header class="topbar">
          <div>
            <strong>${state.user.organization.name}</strong>
            <div class="small">Device-linked, role-based environmental monitoring</div>
          </div>
          <div class="topbar-actions">
            ${state.latest ? statusPill("active") : statusPill("inactive")}
            <button class="btn ghost" id="logoutBtn">Logout</button>
          </div>
        </header>
        <main class="main" id="page"></main>
      </div>
    </section>`;
  document.querySelectorAll("[data-route]").forEach((button) => {
    button.addEventListener("click", () => {
      state.route = button.dataset.route;
      renderApp();
    });
  });
  document.getElementById("logoutBtn").onclick = () => {
    localStorage.removeItem("token");
    state.token = null;
    stopLiveRefresh();
    renderLogin();
  };
  renderPage();
  setTimeout(drawCharts, 20);
}

function startLiveRefresh() {
  stopLiveRefresh();
  state.poller = setInterval(async () => {
    if (!state.token || !state.user) return;
    const previousLatestId = state.latest?.id || null;
    const previousLiveState = Boolean(state.latest);
    await refreshData();
    const latestId = state.latest?.id || null;
    const liveState = Boolean(state.latest);
    if (previousLiveState !== liveState) {
      renderPage();
      setTimeout(drawCharts, 20);
    } else if (latestId !== previousLatestId && (state.route === "dashboard" || state.route === "sensors")) {
      updateLiveValues();
    }
  }, LIVE_REFRESH_MS);
}

function stopLiveRefresh() {
  if (state.poller) clearInterval(state.poller);
  state.poller = null;
}

function pageHeader(title, subtitle, action = "") {
  return `<div class="page-title"><div><div class="eyebrow">AquaGuard Command Center</div><h1>${title}</h1><p>${subtitle}</p></div>${action}</div>`;
}

function renderPage() {
  const pages = {
    dashboard,
    sensors,
    image,
    alerts: alertsPage,
    history,
    devices,
    reports,
    settings,
  };
  document.getElementById("page").innerHTML = pages[state.route]();
  attachPageHandlers();
}

function setHtml(id, value) {
  const el = document.getElementById(id);
  if (el) el.innerHTML = value;
}

function updateLiveValues() {
  const r = state.latest;
  if (!r) return;
  if (state.route === "dashboard") {
    setHtml("dashMlStatus", statusPill(r.ml_sensor_status || r.final_status));
    setHtml("dashMlConfidence", pct(r.ml_sensor_confidence));
    setHtml("dashPh", fmt(r.ph));
    setHtml("dashTurbidity", `${fmt(r.turbidity_ntu)} NTU`);
    setHtml("dashFinalStatus", statusPill(r.final_status));
    setHtml("dashDetailMlStatus", statusPill(r.ml_sensor_status || r.final_status));
    setHtml("dashDetailConfidence", pct(r.ml_sensor_confidence));
    setHtml("dashPredictionMode", r.prediction_mode || "sensor");
    setHtml("dashPressureDiff", `${fmt(r.pressure_difference_hpa)} hPa`);
  }
  if (state.route === "sensors") {
    setHtml("sensorPh", fmt(r.ph));
    setHtml("sensorTurbidity", `${fmt(r.turbidity_ntu)} NTU`);
    setHtml("sensorTemperature", `${fmt(r.temperature_c)} C`);
    setHtml("sensorPressure", `${fmt(r.surface_pressure_hpa)} / ${fmt(r.bottom_pressure_hpa)}`);
  }
}

function dashboard() {
  const r = state.latest;
  if (!r) {
    return `
      ${pageHeader("Operational Dashboard", "Live water quality status and ML prediction results.", dashboardActions())}
      ${dashboardHero(r)}
      <div class="empty-state">
        <h2>No Live Sensor Data</h2>
        <p>Connect an ESP32 device to send the first live reading. The dashboard will show sensor values and ML results only while fresh data is available.</p>
      </div>
      <div class="grid cols-2" style="margin-top:16px">
        <div class="card"><h3>Registered Devices</h3>${deviceTable()}</div>
        <div class="card"><h3>Latest Alerts</h3>${alertList(5)}</div>
      </div>`;
  }
  return `
    ${pageHeader("Operational Dashboard", "Live water quality status and ML prediction results.", dashboardActions())}
    ${dashboardHero(r)}
    <div class="grid cols-4">
      ${metric("ML Status", statusPill(r.ml_sensor_status || r.final_status), "Best trained sensor model", "dashMlStatus")}
      ${metric("ML Confidence", pct(r.ml_sensor_confidence), "Prediction probability", "dashMlConfidence")}
      ${metric("pH", fmt(r.ph), "Safe range: 6.5 - 8.5", "dashPh")}
      ${metric("Turbidity", `${fmt(r.turbidity_ntu)} NTU`, "Pollution visibility", "dashTurbidity")}
    </div>
    <div class="grid cols-2" style="margin-top:16px">
      <div class="card"><h3>Water Quality Trend</h3><canvas class="chart" id="mainChart"></canvas></div>
      <div class="card"><h3>ML Result Details</h3>
        <table class="table">
          <tr><td>Final Status</td><td id="dashFinalStatus">${statusPill(r.final_status)}</td></tr>
          <tr><td>Sensor ML Status</td><td id="dashDetailMlStatus">${statusPill(r.ml_sensor_status || r.final_status)}</td></tr>
          <tr><td>Sensor ML Confidence</td><td id="dashDetailConfidence">${pct(r.ml_sensor_confidence)}</td></tr>
          <tr><td>Prediction Mode</td><td id="dashPredictionMode">${r.prediction_mode || "sensor"}</td></tr>
          <tr><td>Pressure Difference</td><td id="dashPressureDiff">${fmt(r.pressure_difference_hpa)} hPa</td></tr>
        </table>
      </div>
    </div>
    <div class="grid cols-2" style="margin-top:16px">
      <div class="card"><h3>Latest Alerts</h3>${alertList(5)}</div>
      <div class="card"><h3>Registered Devices</h3>${deviceTable()}</div>
    </div>`;
}

function dashboardActions() {
  return `<button class="btn" id="demoBtn" type="button">Simulate Reading</button>`;
}

function dashboardHero(reading) {
  const status = reading?.final_status || "standby";
  const confidence = reading?.ml_sensor_confidence ? pct(reading.ml_sensor_confidence) : "Waiting";
  const ph = reading ? fmt(reading.ph) : "--";
  const turbidity = reading ? `${fmt(reading.turbidity_ntu)} NTU` : "--";
  const temp = reading ? `${fmt(reading.temperature_c)} C` : "--";
  return `
    <section class="hero-panel">
      <div class="hero-copy">
        <span class="hero-kicker">Hybrid AI Surveillance</span>
        <h2>${reading ? "Fresh water-quality signal is active." : "Standby mode: ready for the next ESP32 signal."}</h2>
        <p>${reading ? "Sensor readings, pressure changes, and model confidence are being fused into a single operational risk view." : "Use a live device or simulate a reading to see the monitoring dashboard light up with real-time intelligence."}</p>
        <div class="hero-chips">
          <span>${statusPill(status)}</span>
          <span>Confidence ${confidence}</span>
          <span>${state.devices.length || 0} devices</span>
        </div>
      </div>
      <div class="water-visual" aria-hidden="true">
        <div class="scan-ring">
          <span></span>
          <span></span>
          <span></span>
        </div>
        <div class="water-card">
          <div><strong>${ph}</strong><span>pH</span></div>
          <div><strong>${turbidity}</strong><span>Turbidity</span></div>
          <div><strong>${temp}</strong><span>Temp</span></div>
        </div>
        <div class="signal-bars"><i></i><i></i><i></i><i></i><i></i></div>
      </div>
    </section>`;
}

function metric(label, value, hint, valueId = "") {
  return `<div class="card metric"><div><div class="label">${label}</div><div class="value"${valueId ? ` id="${valueId}"` : ""}>${value}</div><div class="small">${hint}</div></div></div>`;
}

function score(title, text) {
  return `<div class="notice"><strong>${title}</strong><br /><span class="small">${text}</span></div>`;
}

function sensors() {
  const r = state.latest;
  if (!r) {
    return `
      ${pageHeader("Sensor Monitoring", "Live pH, turbidity, temperature, and pressure readings from the ESP32.")}
      <div class="empty-state">
        <h2>No Live Sensor Data</h2>
        <p>The ESP32 is not sending data right now. Sensor values will appear automatically as soon as a fresh reading reaches the backend.</p>
      </div>`;
  }
  return `
    ${pageHeader("Sensor Monitoring", "Detailed pH, turbidity, temperature, and pressure readings differentiated by registered device.")}
    <div class="grid cols-4">
      ${metric("pH", fmt(r.ph), "Chemical balance", "sensorPh")}
      ${metric("Turbidity", `${fmt(r.turbidity_ntu)} NTU`, "Suspended particles", "sensorTurbidity")}
      ${metric("Temperature", `${fmt(r.temperature_c)} C`, "Thermal discharge", "sensorTemperature")}
      ${metric("Surface/Bottom", `${fmt(r.surface_pressure_hpa)} / ${fmt(r.bottom_pressure_hpa)}`, "Pressure sensors", "sensorPressure")}
    </div>
    <div class="card" style="margin-top:16px"><h3>Multi-Parameter History</h3><canvas class="chart" id="sensorChart"></canvas></div>
    <div class="grid cols-3" style="margin-top:16px">
      ${sensorChartCard("pH", "phChart")}
      ${sensorChartCard("Turbidity", "turbidityChart")}
      ${sensorChartCard("Temperature", "temperatureChart")}
      ${sensorChartCard("Pressure Difference", "pressureDiffChart")}
      ${sensorChartCard("Surface Pressure", "surfacePressureChart")}
      ${sensorChartCard("Bottom Pressure", "bottomPressureChart")}
    </div>`;
}

function sensorChartCard(title, id) {
  return `<div class="card"><h3>${title}</h3><canvas class="chart small-chart" id="${id}"></canvas></div>`;
}

function image() {
  return `
    ${pageHeader("ML Prediction", "Enter manual sensor values, upload an image, or combine both for hybrid prediction.")}
    <div class="grid cols-2">
      <form class="card uploader" id="predictForm">
        <h3>Prediction Mode</h3>
        <div class="mode-options">
          <label><input type="radio" name="mode" value="sensor" checked /> Sensor data only</label>
          <label><input type="radio" name="mode" value="image" /> Image only</label>
          <label><input type="radio" name="mode" value="hybrid" /> Hybrid</label>
        </div>
        <div class="grid cols-2">
          <div class="field"><label>pH</label><input name="ph" type="number" step="0.01" value="7.2" /></div>
          <div class="field"><label>Turbidity NTU</label><input name="turbidity_ntu" type="number" step="0.01" value="12" /></div>
          <div class="field"><label>Temperature C</label><input name="temperature_c" type="number" step="0.01" value="28" /></div>
          <div class="field"><label>Surface Pressure hPa</label><input name="surface_pressure_hpa" type="number" step="0.01" value="1013" /></div>
          <div class="field"><label>Bottom Pressure hPa</label><input name="bottom_pressure_hpa" type="number" step="0.01" value="1018" /></div>
          <div class="field"><label>Turbidity Delta</label><input name="turbidity_delta" type="number" step="0.01" value="0" /></div>
          <div class="field"><label>Temperature Delta</label><input name="temperature_delta" type="number" step="0.01" value="0" /></div>
        </div>
        <div class="field">
          <label>Water Image</label>
          <input type="file" name="file" accept="image/*" />
        </div>
        <button class="btn" style="margin-top:16px">Predict</button>
        <p class="small">Sensor and hybrid modes use the manual values above. Image and hybrid modes use the trained CNN model.</p>
      </form>
      <div class="card"><h3>Prediction Result</h3>
        <div id="predictResult"><p class="small">Select a mode and run prediction.</p></div>
      </div>
    </div>
    <div class="card" style="margin-top:16px"><h3>Image Prediction History</h3><div id="imageHistory">Loading...</div></div>`;
}

function alertsPage() {
  return `${pageHeader("Alerts", "Actionable warnings generated from threshold logic now and ML later.")}<div class="card">${alertList(30)}</div>`;
}

function history() {
  return `${pageHeader("Prediction History", "Stored sensor predictions by device, time, and risk level.")}
    <div class="card">${historyTable()}</div>`;
}

function devices() {
  return `${pageHeader("Device Management", "Each ESP32 is registered under the logged-in user organization using device ID and API key.")}
    <div class="grid cols-2">
      <div class="card">${deviceTable()}</div>
      <div class="card">
        <h3>Register New ESP32</h3>
        <form id="deviceForm">
          <div class="field"><label>Device ID</label><input name="device_id" value="ESP32-POND-002" required /></div>
          <div class="field"><label>Device Name</label><input name="name" value="Pond Sensor Node" required /></div>
          <div class="field"><label>Location</label><select name="location_id" id="locationSelect" required></select></div>
          <div class="field"><label>API Key</label><input name="api_key" value="change-this-device-secret" required /></div>
          <button class="btn" style="margin-top:16px">Register Device</button>
        </form>
        <p class="small" id="deviceResult"></p>
      </div>
    </div>
    <div class="card" style="margin-top:16px">
        <h3>ESP32 Ingestion Credentials</h3>
        <p class="small">Seeded demo device uses these headers:</p>
        <pre>X-Device-Id: ESP32-TANK-001
X-API-Key: dev-secret-001</pre>
        <p class="small">The backend matches this device to your organization before storing live sensor data.</p>
    </div>`;
}

function reports() {
  return `${pageHeader("Reports", "Operational metrics and trained ML model performance.")}
    <div class="grid cols-4" id="reportCards"><div class="card">Loading...</div></div>
    <div class="grid cols-2" style="margin-top:16px" id="modelReportCards"></div>`;
}

function settings() {
  return `${pageHeader("Settings", "Configure threshold values used until ML is resumed.")}
    <form class="card" id="settingsForm"><div class="grid cols-4" id="settingsFields">Loading...</div><button class="btn" style="margin-top:16px">Save Thresholds</button></form>`;
}

function info(title, text) {
  return `<div class="card"><h3>${title}</h3><p class="small">${text}</p></div>`;
}

function alertList(limit) {
  if (!state.alerts.length) return `<p class="small">No alerts yet. Live ESP32 readings will create alerts when risk is detected.</p>`;
  return `<table class="table"><tr><th>Severity</th><th>Device</th><th>Message</th><th>Time</th></tr>${state.alerts.slice(0, limit).map((a) => `<tr><td>${statusPill(a.severity)}</td><td>${a.device_id}</td><td>${a.message}</td><td>${a.created_at}</td></tr>`).join("")}</table>`;
}

function deviceTable() {
  if (!state.devices.length) return `<p class="small">No devices registered.</p>`;
  return `<table class="table"><tr><th>Device</th><th>Location</th><th>Status</th><th>Last Seen</th></tr>${state.devices.map((d) => `<tr><td>${d.device_id}<br /><span class="small">${d.name}</span></td><td>${d.location_name}</td><td>${statusPill(d.status)}</td><td>${d.last_seen_at || "Waiting"}</td></tr>`).join("")}</table>`;
}

function historyTable() {
  if (!state.history.length) return `<p class="small">No readings yet.</p>`;
  return `<table class="table"><tr><th>Time</th><th>Device</th><th>pH</th><th>Turbidity</th><th>Temp</th><th>ML Status</th><th>Confidence</th></tr>${[...state.history].reverse().map((r) => `<tr><td>${r.created_at}</td><td>${r.device_id}</td><td>${fmt(r.ph)}</td><td>${fmt(r.turbidity_ntu)}</td><td>${fmt(r.temperature_c)}</td><td>${statusPill(r.ml_sensor_status || r.final_status)}</td><td>${pct(r.ml_sensor_confidence)}</td></tr>`).join("")}</table>`;
}

async function attachPageHandlers() {
  const demoBtn = document.getElementById("demoBtn");
  if (demoBtn) {
    demoBtn.onclick = async () => {
      demoBtn.textContent = "Scanning...";
      demoBtn.disabled = true;
      try {
        await api("/api/demo/sensor", { method: "POST", body: "{}" });
        await refreshData();
        renderApp();
      } catch (error) {
        demoBtn.textContent = error.message;
        setTimeout(renderPage, 1400);
      }
    };
  }
  if (state.route === "image") {
    const history = await api("/api/image/history");
    document.getElementById("imageHistory").innerHTML = history.length ? `<table class="table"><tr><th>Image</th><th>Result</th><th>Confidence</th><th>Time</th></tr>${history.map((i) => `<tr><td>${i.image_path.split("\\").pop()}</td><td>${statusPill(i.image_status)}</td><td>${Math.round(i.confidence * 100)}%</td><td>${i.created_at}</td></tr>`).join("")}</table>` : `<p class="small">No image uploads yet.</p>`;
    document.getElementById("predictForm").onsubmit = async (event) => {
      event.preventDefault();
      const form = new FormData(event.target);
      const mode = form.get("mode");
      const file = form.get("file");
      const payload = new FormData();
      payload.append("mode", mode);
      const sensorFields = [
        "ph",
        "turbidity_ntu",
        "temperature_c",
        "surface_pressure_hpa",
        "bottom_pressure_hpa",
        "turbidity_delta",
        "temperature_delta",
      ];
      if (mode === "sensor" || mode === "hybrid") {
        const missing = sensorFields.slice(0, 5).filter((key) => form.get(key) === "");
        if (missing.length) {
          document.getElementById("predictResult").innerHTML = `<p class="small">Enter all manual sensor values before predicting.</p>`;
          return;
        }
        sensorFields.forEach((key) => payload.append(key, form.get(key) || "0"));
      }
      if ((mode === "image" || mode === "hybrid") && (!file || !file.size)) {
        document.getElementById("predictResult").innerHTML = `<p class="small">Upload an image for image or hybrid prediction.</p>`;
        return;
      }
      if (file && file.size) payload.append("file", file);
      try {
        const result = await api("/api/predict", { method: "POST", body: payload, headers: {} });
        document.getElementById("predictResult").innerHTML = predictionDetails(result);
        await refreshData();
      } catch (error) {
        document.getElementById("predictResult").innerHTML = `<p class="small">${error.message}</p>`;
      }
    };
  }
  if (state.route === "reports") {
    const r = await api("/api/reports/summary");
    document.getElementById("reportCards").innerHTML = `
      ${metric("Readings", r.readings || 0, "Stored sensor samples")}
      ${metric("Alerts", r.alerts || 0, "Risk events")}
      ${metric("Avg pH", fmt(r.avg_ph), "Chemical balance")}
      ${metric("Max Turbidity", `${fmt(r.max_turbidity)} NTU`, "Worst clarity event")}`;
    document.getElementById("modelReportCards").innerHTML = `
      ${modelTable("Sensor ML Model", r.models?.sensor)}
      ${modelTable("Image CNN Model", r.models?.image)}`;
  }
  if (state.route === "settings") {
    const t = await api("/api/settings/thresholds");
    const fields = ["ph_min", "ph_max", "turbidity_warn", "turbidity_danger", "temperature_warn", "temperature_danger", "pressure_diff_warn", "pressure_diff_danger"];
    document.getElementById("settingsFields").innerHTML = fields.map((key) => `<div class="field"><label>${key.replaceAll("_", " ")}</label><input name="${key}" type="number" step="0.1" value="${t[key]}" /></div>`).join("");
    document.getElementById("settingsForm").onsubmit = async (event) => {
      event.preventDefault();
      const form = new FormData(event.target);
      const payload = Object.fromEntries(fields.map((key) => [key, Number(form.get(key))]));
      await api("/api/settings/thresholds", { method: "PATCH", body: JSON.stringify(payload) });
      alert("Thresholds updated");
    };
  }
  if (state.route === "devices") {
    const locations = await api("/api/locations");
    document.getElementById("locationSelect").innerHTML = locations
      .map((location) => `<option value="${location.id}">${location.name} (${location.code})</option>`)
      .join("");
    document.getElementById("deviceForm").onsubmit = async (event) => {
      event.preventDefault();
      const form = new FormData(event.target);
      const payload = {
        device_id: form.get("device_id"),
        name: form.get("name"),
        location_id: Number(form.get("location_id")),
        api_key: form.get("api_key"),
      };
      try {
        await api("/api/devices", { method: "POST", body: JSON.stringify(payload) });
        document.getElementById("deviceResult").textContent = "Device registered. Use this Device ID and API key in the ESP32 code.";
        await refreshData();
        renderApp();
      } catch (error) {
        document.getElementById("deviceResult").textContent = error.message;
      }
    };
  }
}

function drawCharts() {
  const main = document.getElementById("mainChart");
  const sensor = document.getElementById("sensorChart");
  if (main) drawLineChart(main, ["ph", "turbidity_ntu", "temperature_c"]);
  if (sensor) drawLineChart(sensor, ["ph", "turbidity_ntu", "temperature_c", "pressure_difference_hpa"]);
  drawSingleChart("phChart", "ph", "#087f8c");
  drawSingleChart("turbidityChart", "turbidity_ntu", "#d9911b");
  drawSingleChart("temperatureChart", "temperature_c", "#c8463c");
  drawSingleChart("pressureDiffChart", "pressure_difference_hpa", "#3269b1");
  drawSingleChart("surfacePressureChart", "surface_pressure_hpa", "#2fbf9b");
  drawSingleChart("bottomPressureChart", "bottom_pressure_hpa", "#7a5cff");
}

function drawSingleChart(id, key, color) {
  const canvas = document.getElementById(id);
  if (!canvas) return;
  drawLineChart(canvas, [key], [color]);
}

function drawLineChart(canvas, keys, palette = ["#087f8c", "#d9911b", "#c8463c", "#3269b1"]) {
  const ctx = canvas.getContext("2d");
  const rect = canvas.getBoundingClientRect();
  canvas.width = rect.width * devicePixelRatio;
  canvas.height = rect.height * devicePixelRatio;
  ctx.scale(devicePixelRatio, devicePixelRatio);
  ctx.clearRect(0, 0, rect.width, rect.height);
  ctx.strokeStyle = "#dde6e8";
  ctx.lineWidth = 1;
  for (let i = 0; i < 5; i++) {
    const y = 20 + i * ((rect.height - 40) / 4);
    ctx.beginPath();
    ctx.moveTo(34, y);
    ctx.lineTo(rect.width - 16, y);
    ctx.stroke();
  }
  keys.forEach((key, index) => {
    const values = state.history.map((r) => Number(r[key])).filter(Number.isFinite);
    if (values.length < 2) return;
    const min = Math.min(...values);
    const max = Math.max(...values);
    ctx.strokeStyle = palette[index % palette.length];
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    values.forEach((value, i) => {
      const x = 34 + (i / (values.length - 1)) * (rect.width - 56);
      const y = rect.height - 24 - ((value - min) / (max - min || 1)) * (rect.height - 52);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    ctx.fillStyle = palette[index % palette.length];
    ctx.fillText(key.replaceAll("_", " "), 36 + index * 130, 16);
  });
}

init();
