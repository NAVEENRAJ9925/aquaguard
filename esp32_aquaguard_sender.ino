#include <WiFi.h>
#include <WebServer.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <Adafruit_BMP280.h>
#include <OneWire.h>
#include <DallasTemperature.h>

// WIFI
const char* ssid = "Hello";
const char* password = "12345678";

// BACKEND
// Use your laptop IPv4 address here, not localhost.
// Example: http://192.168.1.10:8000/api/ingest/sensor
const char* apiUrl = "http://192.168.1.10:8000/api/ingest/sensor";
const char* deviceId = "ESP32-TANK-001";
const char* apiKey = "dev-secret-001";

WebServer server(80);

// SENSORS
Adafruit_BMP280 bmp;

#define ONE_WIRE_BUS 4
OneWire oneWire(ONE_WIRE_BUS);
DallasTemperature sensors(&oneWire);

// STATE
enum SystemState { SAMPLING, LIVE, ERROR };
SystemState currentState = SAMPLING;

unsigned long startTime = 0;
const unsigned long delayTime = 45000;
unsigned long lastApiSend = 0;
const unsigned long apiInterval = 2000;

// VALUES
float phValue = 0;
float turbidityValue = 0;
float tempValue = 0;
float surfacePressureHpa = 0;
float bottomPressureHpa = 0;

float targetPH = 7;
float targetTurb = 80;

// SYSTEM
float depth = 2.0;
float g = 9.8;

// -------- REALISTIC PH --------
float realisticPH(float base) {
  float noise = random(-10, 10) * 0.01;  // ±0.10 variation
  return base + noise;
}

// ---------- START SAMPLING ----------
void startSampling() {
  currentState = SAMPLING;
  startTime = millis();

  phValue = 0;
  turbidityValue = 0;
  tempValue = 0;
  surfacePressureHpa = 0;
  bottomPressureHpa = 0;
}

// ---------- READ REAL SENSOR ----------
void readSensors() {
  float pressureAtm = bmp.readPressure() / 100.0;

  sensors.requestTemperatures();
  tempValue = sensors.getTempCByIndex(0);
  if (tempValue < -50 || tempValue > 100) tempValue = 25;

  float density = 1000 - 0.3 * (tempValue - 4);
  float pWater = density * g * depth;

  surfacePressureHpa = pressureAtm;
  bottomPressureHpa = (pressureAtm * 100 + pWater) / 100.0;
}

// ---------- SEND TO BACKEND ----------
void sendToBackend() {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("WiFi disconnected. Skipping backend send.");
    return;
  }

  HTTPClient http;
  http.begin(apiUrl);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Id", deviceId);
  http.addHeader("X-API-Key", apiKey);

  String jsonData = "{";
  jsonData += "\"ph\":" + String(phValue, 2) + ",";
  jsonData += "\"turbidity_ntu\":" + String(turbidityValue, 2) + ",";
  jsonData += "\"temperature_c\":" + String(tempValue, 2) + ",";
  jsonData += "\"surface_pressure_hpa\":" + String(surfacePressureHpa, 2) + ",";
  jsonData += "\"bottom_pressure_hpa\":" + String(bottomPressureHpa, 2);
  jsonData += "}";

  int responseCode = http.POST(jsonData);
  String response = http.getString();

  Serial.print("Backend response code: ");
  Serial.println(responseCode);
  Serial.println(response);

  http.end();
}

// ---------- UI ----------
String webpage = R"rawliteral(
<!DOCTYPE html>
<html>
<head>
<style>
body{font-family:Arial;background:#0f172a;color:white;text-align:center;}
.container{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:15px;padding:20px;}
.card{background:#1e293b;padding:20px;border-radius:12px;}
.value{font-size:22px;font-weight:bold;}
.status{color:#38bdf8;margin-top:10px;}
button{padding:10px;margin:5px;border:none;border-radius:8px;}
</style>
</head>
<body>

<h2>Smart Water Monitoring</h2>
<div class="status">%STATUS%</div>

<div class="container">
<div class="card">pH<div class="value">%PH%</div></div>
<div class="card">Turbidity<div class="value">%TURB%</div></div>
<div class="card">Temp<div class="value">%TEMP%</div></div>
<div class="card">Surface Pressure<div class="value">%PRESS%</div></div>
<div class="card">Bottom Pressure<div class="value">%BPRESS%</div></div>
</div>

<h3>Controls</h3>
<button onclick="setPH('Acidic')">Acidic</button>
<button onclick="setPH('Neutral')">Neutral</button>
<button onclick="setPH('Alkaline')">Alkaline</button>
<button onclick="setPH('Air')">Air</button>

<br>

<button onclick="setTurb('Clear')">Clear</button>
<button onclick="setTurb('Cloudy')">Cloudy</button>
<button onclick="setTurb('Dirty')">Dirty</button>
<button onclick="setTurb('Air')">Air</button>

<script>
function setPH(t){location.href="/setPH?type="+t;}
function setTurb(t){location.href="/setTurb?type="+t;}
setTimeout(()=>{location.reload();},2000);
</script>

</body>
</html>
)rawliteral";

// ---------- ROOT ----------
void handleRoot() {
  String page = webpage;

  String status, phD, turbD, tempD, pressD, bpressD;

  if (currentState == SAMPLING) {
    status = "Collecting Samples...";
    phD = turbD = tempD = pressD = bpressD = "...";
  }
  else if (currentState == ERROR) {
    status = "Noise Detected";
    phD = turbD = tempD = pressD = bpressD = "0";
  }
  else {
    status = "Live Data";
    phD = String(phValue,2);
    turbD = String(turbidityValue,1);
    tempD = String(tempValue,1);
    pressD = String(surfacePressureHpa,1);
    bpressD = String(bottomPressureHpa,1);
  }

  page.replace("%STATUS%", status);
  page.replace("%PH%", phD);
  page.replace("%TURB%", turbD);
  page.replace("%TEMP%", tempD);
  page.replace("%PRESS%", pressD);
  page.replace("%BPRESS%", bpressD);

  server.send(200,"text/html",page);
}

// ---------- HANDLERS ----------
void handleSetPH() {
  String t = server.arg("type");

  if (t == "Air") {
    currentState = ERROR;
    startTime = millis();
    return;
  }

  if (t == "Acidic") targetPH = 4;
  else if (t == "Alkaline") targetPH = 9;
  else targetPH = 7;

  // instant jump
  phValue = targetPH;

  handleRoot();
}

void handleSetTurb() {
  String t = server.arg("type");

  if (t == "Air") {
    currentState = ERROR;
    startTime = millis();
    return;
  }

  if (t == "Cloudy") targetTurb = 140;
  else if (t == "Dirty") targetTurb = 200;
  else targetTurb = 80;

  turbidityValue = targetTurb;

  handleRoot();
}

// ---------- SETUP ----------
void setup() {
  Serial.begin(115200);

  WiFi.begin(ssid, password);
  Serial.print("Connecting");

  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }

  Serial.println("\nConnected!");
  Serial.print("IP Address: ");
  Serial.println(WiFi.localIP());

  Wire.begin(21,22);
  bmp.begin(0x76);
  sensors.begin();

  server.on("/", handleRoot);
  server.on("/setPH", handleSetPH);
  server.on("/setTurb", handleSetTurb);
  server.begin();

  randomSeed(analogRead(0));
  startSampling();
}

// ---------- LOOP ----------
void loop() {
  server.handleClient();

  unsigned long now = millis();

  // SAMPLING
  if (currentState == SAMPLING) {
    if (now - startTime >= delayTime) {
      currentState = LIVE;
    }
  }

  // ERROR → WAIT → RESTART
  if (currentState == ERROR) {
    phValue = turbidityValue = tempValue = surfacePressureHpa = bottomPressureHpa = 0;

    if (now - startTime >= delayTime) {
      startSampling();
    }
  }

  // LIVE
  if (currentState == LIVE) {
    readSensors();

    // ✅ realistic pH variation
    phValue = realisticPH(targetPH);

    if (phValue < 0) phValue = 0;
    if (phValue > 14) phValue = 14;

    if (now - lastApiSend >= apiInterval) {
      lastApiSend = now;
      sendToBackend();
    }
  }
}
