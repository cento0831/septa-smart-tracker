import express from "express";
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT) || 3000;
const HOST = "0.0.0.0";
const PUBLIC_DIR = path.join(__dirname, "public");
const LIVE_STATE_PATH = path.join(__dirname, "data", "live_state.json");

const SEPTA_BASE = "https://www3.septa.org";
const TRAIN_VIEW_URL = `${SEPTA_BASE}/api/TrainView/index.php`;
const SUBWAY_TRIPS_URL = `${SEPTA_BASE}/api/v2/trips/`;
const ALERTS_URL = `${SEPTA_BASE}/api/Alerts/get_alert_data.php`;

const SUBWAY_ROUTE_IDS = {
  BSL: "B1",
  MFL: "L1",
};

const STATION_COORDS = {
  BSL: [
    { name: "NRG", lat: 39.9054, lon: -75.1736 },
    { name: "Oregon", lat: 39.9167, lon: -75.167 },
    { name: "Snyder", lat: 39.925, lon: -75.167 },
    { name: "Tasker-Morris", lat: 39.933, lon: -75.166 },
    { name: "Ellsworth-Federal", lat: 39.938, lon: -75.165 },
    { name: "Lombard-South", lat: 39.944, lon: -75.165 },
    { name: "Walnut-Locust", lat: 39.9485, lon: -75.1645 },
    { name: "City Hall", lat: 39.9524, lon: -75.1636 },
    { name: "Race-Vine", lat: 39.957, lon: -75.162 },
    { name: "Spring Garden", lat: 39.9625, lon: -75.16 },
    { name: "Fairmount", lat: 39.967, lon: -75.158 },
    { name: "Girard", lat: 39.9715, lon: -75.156 },
    { name: "Cecil B. Moore", lat: 39.978, lon: -75.154 },
    { name: "Susquehanna-Dauphin", lat: 39.984, lon: -75.152 },
    { name: "North Philadelphia", lat: 39.997, lon: -75.15 },
    { name: "Erie", lat: 40.0012, lon: -75.1498 },
    { name: "Allegheny", lat: 40.007, lon: -75.148 },
    { name: "Huntingdon", lat: 40.012, lon: -75.146 },
    { name: "York-Dauphin", lat: 40.016, lon: -75.145 },
    { name: "Olney", lat: 40.036, lon: -75.142 },
    { name: "Logan", lat: 40.04, lon: -75.14 },
    { name: "Wyoming", lat: 40.044, lon: -75.138 },
    { name: "Fern Rock", lat: 40.057, lon: -75.14 },
  ],
  MFL: [
    { name: "69th St", lat: 39.9623, lon: -75.2587 },
    { name: "Millbourne", lat: 39.9635, lon: -75.252 },
    { name: "52nd St", lat: 39.959, lon: -75.226 },
    { name: "46th St", lat: 39.957, lon: -75.214 },
    { name: "40th St", lat: 39.956, lon: -75.202 },
    { name: "34th St", lat: 39.955, lon: -75.191 },
    { name: "30th St", lat: 39.954, lon: -75.182 },
    { name: "15th St", lat: 39.9522, lon: -75.1653 },
    { name: "13th St", lat: 39.952, lon: -75.161 },
    { name: "11th St", lat: 39.952, lon: -75.157 },
    { name: "8th St", lat: 39.951, lon: -75.152 },
    { name: "5th St", lat: 39.951, lon: -75.148 },
    { name: "2nd St", lat: 39.95, lon: -75.143 },
    { name: "Spring Garden", lat: 39.961, lon: -75.141 },
    { name: "Girard", lat: 39.97, lon: -75.13 },
    { name: "Berks", lat: 39.982, lon: -75.12 },
    { name: "York-Dauphin", lat: 39.99, lon: -75.11 },
    { name: "Huntingdon", lat: 39.995, lon: -75.105 },
    { name: "Somerset", lat: 40.0, lon: -75.1 },
    { name: "Allegheny", lat: 40.005, lon: -75.095 },
    { name: "Tioga", lat: 40.01, lon: -75.09 },
    { name: "Erie-Torresdale", lat: 40.015, lon: -75.085 },
    { name: "Church", lat: 40.018, lon: -75.082 },
    { name: "Arrott", lat: 40.02, lon: -75.08 },
    { name: "Frankford TC", lat: 40.0229, lon: -75.0877 },
  ],
};

async function fetchJson(url, timeoutMs = 10_000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const resp = await fetch(url, {
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status} from ${url}`);
    }
    return await resp.json();
  } finally {
    clearTimeout(timer);
  }
}

function directionFromHeading(heading) {
  const h = Number(heading);
  if (Number.isNaN(h)) return null;
  if (h >= 315 || h < 45) return "Northbound";
  if (h < 135) return "Eastbound";
  if (h < 225) return "Southbound";
  return "Westbound";
}

function mapTrainViewRow(row) {
  const lat = row.lat != null ? Number(row.lat) : null;
  const lon = row.lon != null ? Number(row.lon) : null;
  return {
    train_id: row.trainno ?? null,
    line: row.line ?? null,
    lat: Number.isNaN(lat) ? null : lat,
    lon: Number.isNaN(lon) ? null : lon,
    next_stop: row.nextstop ?? null,
    delay: row.late != null ? Number(row.late) : null,
    direction: row.DIRECTION ?? row.direction ?? directionFromHeading(row.heading),
  };
}

function estimateSubwayPosition(line, sequence) {
  const stations = STATION_COORDS[line];
  if (!stations?.length || sequence == null) return { lat: null, lon: null };
  const idx = Math.max(0, Math.min(stations.length - 1, Number(sequence) - 1));
  if (Number.isNaN(idx)) return { lat: null, lon: null };
  const station = stations[idx];
  return { lat: station.lat, lon: station.lon, estimated_stop: station.name };
}

function mapSubwayTrip(row, line) {
  let lat = row.lat != null ? Number(row.lat) : null;
  let lon = row.lon != null ? Number(row.lon) : null;
  if (Number.isNaN(lat)) lat = null;
  if (Number.isNaN(lon)) lon = null;

  const sequence = row.current_stop_sequence ?? row.next_stop_sequence ?? null;
  let estimated = false;
  let estimatedStop = null;

  if (lat == null || lon == null) {
    const guess = estimateSubwayPosition(line, sequence);
    if (guess.lat != null) {
      lat = guess.lat;
      lon = guess.lon;
      estimated = true;
      estimatedStop = guess.estimated_stop;
    }
  }

  return {
    trip_id: row.trip_id ?? null,
    line,
    route_id: row.route_id ?? SUBWAY_ROUTE_IDS[line],
    vehicle_id: row.vehicle_id === "None" ? null : row.vehicle_id ?? null,
    lat,
    lon,
    estimated,
    estimated_stop: estimatedStop,
    delay: row.delay != null ? Number(row.delay) : null,
    next_station: row.next_stop_name ?? null,
    next_stop_sequence: sequence != null ? Number(sequence) : null,
    direction:
      row.direction_name && row.direction_name !== "N/A"
        ? row.direction_name
        : row.direction_id === 0
          ? line === "BSL"
            ? "Southbound"
            : "Eastbound"
          : line === "BSL"
            ? "Northbound"
            : "Westbound",
    headsign: row.trip_headsign ?? null,
    status: row.status ?? null,
  };
}

function stripHtml(html) {
  if (!html) return null;
  return html
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/\s+/g, " ")
    .trim();
}

const app = express();
app.use(express.static(PUBLIC_DIR));

app.get("/health", (_req, res) => {
  try {
    res.status(200).json({ ok: true, service: "septa-smart-tracker-web" });
  } catch {
    res.status(200).json({ status: "error", ok: false, data: [] });
  }
});

app.get("/api/v1/trains", async (_req, res) => {
  try {
    try {
      const raw = await fs.readFile(LIVE_STATE_PATH, "utf8");
      const parsed = JSON.parse(raw);
      const trains = Array.isArray(parsed?.data)
        ? parsed.data
        : Array.isArray(parsed)
          ? parsed
          : null;
      if (trains && trains.length > 0) {
        return res.status(200).json({
          ok: true,
          source: "live_state",
          updated_at: parsed?.updated_at ?? null,
          count: trains.length,
          data: trains,
        });
      }
    } catch {
      // Fall through to live SEPTA TrainView if live_state.json is missing or invalid.
    }

    const payload = await fetchJson(TRAIN_VIEW_URL);
    const trains = Array.isArray(payload) ? payload.map(mapTrainViewRow) : [];
    return res.status(200).json({
      ok: true,
      source: "trainview-fallback",
      count: trains.length,
      data: trains,
    });
  } catch (err) {
    console.warn("[trains] Fallback:", err.message);
    return res.status(200).json({ status: "error", ok: false, data: [] });
  }
});

app.get("/api/v1/subway", async (req, res) => {
  try {
    const line = String(req.query.line ?? "").toUpperCase();
    const routeId = SUBWAY_ROUTE_IDS[line];
    if (!routeId) {
      return res.status(200).json({ status: "error", ok: false, data: [] });
    }

    const url = `${SUBWAY_TRIPS_URL}?route_id=${encodeURIComponent(routeId)}`;
    const payload = await fetchJson(url);
    const trips = Array.isArray(payload)
      ? payload.map((row) => mapSubwayTrip(row, line))
      : [];

    return res.status(200).json({
      ok: true,
      line,
      route_id: routeId,
      count: trips.length,
      data: trips,
    });
  } catch (err) {
    console.warn("[subway] Fallback:", err.message);
    return res.status(200).json({ status: "error", ok: false, data: [] });
  }
});

app.get("/api/v1/alerts", async (_req, res) => {
  try {
    const payload = await fetchJson(ALERTS_URL);
    const alerts = Array.isArray(payload)
      ? payload
          .filter((e) => !["APP", "generic"].includes(e.route_name ?? e.route_id ?? ""))
          .map((e) => {
            const msg =
              stripHtml(e.detour_message) ||
              stripHtml(e.advisory_message) ||
              stripHtml(e.current_message) ||
              (e.isSnow === "Y" ? "SEPTA weather advisory in effect." : null);
            if (!msg) return null;
            const critical = e.isSnow === "Y" || Boolean(e.detour_message);
            return {
              routeId: e.route_id ?? null,
              route: e.route_name ?? e.route_id ?? "System",
              severity: critical ? "critical" : "normal",
              message: msg,
            };
          })
          .filter(Boolean)
      : [];

    return res.status(200).json({
      ok: true,
      count: alerts.length,
      alerts,
    });
  } catch (err) {
    console.warn("[alerts] Fallback:", err.message);
    return res.status(200).json({ status: "error", ok: false, alerts: [], data: [] });
  }
});

app.use((err, _req, res, _next) => {
  console.warn("[server] Unhandled route error:", err?.message ?? err);
  res.status(200).json({ status: "error", ok: false, data: [] });
});

app.listen(PORT, HOST, () => {
  console.log(`Web server listening on http://${HOST}:${PORT}`);
});
