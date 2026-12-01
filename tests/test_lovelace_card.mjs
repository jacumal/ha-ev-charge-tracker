import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const source = readFileSync(
  new URL("../custom_components/ev_charge_tracker/frontend/ev-charge-tracker-card.js", import.meta.url),
  "utf8",
);

function createCard(config = {}, states = {}) {
  const registry = new Map();
  class HTMLElement {
    attachShadow() {
      this.shadowRoot = { innerHTML: "" };
      return this.shadowRoot;
    }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.setConfig(config);
  card.hass = { states, locale: { language: "es-ES" } };
  return card.shadowRoot.innerHTML;
}

test("registers the ChargeTrack Lovelace card and its configuration editor", () => {
  assert.match(source, /customElements\.define\("ev-charge-tracker-card"/);
  assert.match(source, /customElements\.define\("ev-charge-tracker-card-editor"/);
});

test("editor offers only bundled vehicle models and a generic fallback", () => {
  assert.match(source, /id='vehicleSelect'/);
  assert.match(source, /value='__generic__'/);
  assert.match(source, /vehicle-catalog\.json/);
  assert.match(source, /vehicle-images\/vehicle-generic\.png/);
  assert.doesNotMatch(source, /personalVehicleImage|uploadPersonalVehicleImage|wikimedia|gallery-search/);
  assert.doesNotMatch(source, /visual_port_[xy]|charge-port-settings|portPreview/);
});

test("old wallbox, cable SVG and CSS animation graphics are fully retired", () => {
  assert.doesNotMatch(source, /<svg|animateMotion|energy-particle|cable-overlay|wallbox|connector-plug/);
  assert.doesNotMatch(source, /@keyframes|animation:energy-flow|visual_port_[xy]/);
});

test("does not present an unconfigured status sensor as idle", () => {
  const html = createCard({ entities: {} });
  assert.match(html, /Estado sin configurar/);
  assert.match(html, /state-gifs\/unavailable\.gif/);
  assert.doesNotMatch(html, />En espera</);
});

test("distinguishes unavailable status from a real idle state", () => {
  const unavailable = createCard(
    { entities: { status: "sensor.status" } },
    { "sensor.status": { state: "unavailable", attributes: {} } },
  );
  const idle = createCard(
    { entities: { status: "sensor.status" } },
    { "sensor.status": { state: "idle", attributes: {} } },
  );
  assert.match(unavailable, /state-gifs\/unavailable\.gif/);
  assert.match(idle, /En espera/);
});

test("uses a bundled C10 image and a fixed state GIF instead of a drawn vehicle", () => {
  const html = createCard(
    { name: "Leapmotor C10", vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10" }, entities: { status: "sensor.status" } },
    { "sensor.status": { state: "idle", attributes: {} } },
  );
  assert.match(html, /Leapmotor-C10\.png/);
  assert.match(html, /state-gifs\/disconnected\.gif/);
  assert.doesNotMatch(html, /vehicle-body|<svg|cable-line|wallbox/);
});

test("renders the generic bundled image for vehicles without a selected catalogue model", () => {
  const html = createCard({ entities: {} });
  assert.match(html, /vehicle-generic\.png/);
});

test("maps each physical charging state to its dedicated GIF", () => {
  const cases = [
    ["charging", { status: "charging" }, "charging.gif"],
    ["connected", { status: "idle", plugged: "on" }, "connected.gif"],
    ["disconnected", { status: "idle", plugged: "off" }, "disconnected.gif"],
    ["completed", { status: "completed" }, "completed.gif"],
    ["error", { status: "needs_attention" }, "error.gif"],
    ["unavailable", { status: "unavailable" }, "unavailable.gif"],
  ];
  for (const [name, values, gif] of cases) {
    const entities = { status: "sensor.status" };
    const states = { "sensor.status": { state: values.status, attributes: {} } };
    if (values.plugged) {
      entities.plugged = "binary_sensor.plugged";
      states["binary_sensor.plugged"] = { state: values.plugged, attributes: {} };
    }
    const html = createCard({ entities }, states);
    assert.ok(html.includes("/state-gifs/" + gif), name + " state should use " + gif);
  }
});

test("does not interpret an unavailable cable sensor as physically disconnected", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "binary_sensor.plugged": { state: "unavailable", attributes: {} },
    },
  );
  assert.match(html, /state-gifs\/unavailable\.gif/);
  assert.match(html, /Conexión no disponible/);
});

test("shows live battery SOC, odometer and range from configured profile entities", () => {
  const html = createCard(
    { entities: { current_soc: "sensor.soc", odometer: "sensor.odo", range: "sensor.range" } },
    {
      "sensor.soc": { state: "84", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.odo": { state: "9500", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "km" } },
      "sensor.range": { state: "420", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "km" } },
    },
  );
  assert.match(html, /Batería actual/);
  assert.match(html, /Odómetro/);
  assert.match(html, /Autonomía/);
  assert.match(html, /84/);
  assert.match(html, /9500/);
  assert.match(html, /420/);
});

test("labels a calculated fixed-price cost as applied, not measured", () => {
  const html = createCard(
    { entities: { status: "sensor.status", cost: "sensor.cost" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.cost": { state: "3.25", attributes: { cost_status: "complete", known_cost: 3.25, tariff_estimated: false } },
    },
  );
  assert.match(html, /Precio aplicado/);
  assert.doesNotMatch(html, />Medido</);
});

test("shows estimated tariff allocation and missing tariff data distinctly", () => {
  const estimated = createCard(
    { entities: { cost: "sensor.cost" } },
    { "sensor.cost": { state: "2.5", attributes: { tariff_estimated: true } } },
  );
  const missing = createCard({ entities: {} });
  assert.match(estimated, /Estimado/);
  assert.match(missing, /Sin datos/);
});

test("renders energy and cost history charts from stored sessions", () => {
  const html = createCard(
    { entities: { history: "sensor.history" } },
    { "sensor.history": { state: "2", attributes: { sessions: [
      { started_at: "2026-11-20T10:00:00Z", energy_kwh: 12, cost: 2.4, cost_status: "complete" },
      { started_at: "2026-11-21T10:00:00Z", energy_kwh: 18, known_cost: 1.8, cost: null, cost_status: "partial" },
    ] } } },
  );
  assert.match(html, /Energía por carga/);
  assert.match(html, /Coste por carga/);
  assert.match(html, /parcial/);
});

test("does not plot null energy or unknown cost as zero", () => {
  const html = createCard(
    { entities: { history: "sensor.history" } },
    { "sensor.history": { state: "1", attributes: { sessions: [
      { started_at: "2026-11-21T10:00:00Z", energy_kwh: null, cost: null, known_cost: null },
    ] } } },
  );
  assert.match(html, /Aún no hay datos de energía suficientes/);
  assert.match(html, /Sin costes calculables todavía/);
});

test("clamps the history display to at most 50 records", () => {
  const sessions = Array.from({ length: 60 }, (_, index) => ({
    started_at: `2026-01-${String((index % 28) + 1).padStart(2, "0")}T10:00:00Z`,
    energy_kwh: 10,
    cost: 2,
    cost_status: "complete",
  }));
  const html = createCard(
    { max_history: 1000, display_mode: "complete", entities: { history: "sensor.history" } },
    { "sensor.history": { state: "60", attributes: { sessions } } },
  );
  assert.match(html, /50 registros/);
});

test("preserves profile synchronization without the old visual editor or image upload", () => {
  assert.match(source, /_syncSelectedProfile/);
  assert.match(source, /profile_manual_override/);
  assert.match(source, /vehicle_visual = profile\.vehicle_visual/);
  assert.doesNotMatch(source, /api\/ev_charge_tracker\/vehicle-image|vehicle-image-credit|visual_image_license/);
});
