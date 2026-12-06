import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const source = readFileSync(
  new URL("../custom_components/ev_charge_tracker/frontend/ev-charge-tracker-card.js", import.meta.url),
  "utf8",
);
const studioSource = readFileSync(new URL("../design-studio/index.html", import.meta.url), "utf8");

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

test("renders a reusable cable behind the vehicle and a separate wallbox", () => {
  assert.match(source, /charger-image-layer/);
  assert.match(source, /charging-effects-layer/);
  assert.match(source, /z-index:1/);
  assert.match(source, /vehicle-art[^}]*z-index:4/);
  assert.match(source, /wallbox-led-effect/);
  assert.match(source, /cable-energy-flow/);
  assert.doesNotMatch(source, /visual_port_[xy]/);
  assert.match(source, /CHARGER_IMAGES =/);
  assert.match(source, /state-charging \.cable-energy-flow/);
  assert.match(source, /prefers-reduced-motion:reduce/);
});

test("does not present an unconfigured status sensor as idle", () => {
  const html = createCard({ entities: {} });
  assert.match(html, /Estado sin configurar/);
  assert.match(html, /state-not_configured/);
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
  assert.match(unavailable, /state-unavailable/);
  assert.match(idle, /En espera/);
});

test("uses a bundled vehicle image with a separate layered cable and wallbox", () => {
  const html = createCard(
    { name: "Leapmotor C10", vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10" }, entities: { status: "sensor.status" } },
    { "sensor.status": { state: "idle", attributes: {} } },
  );
  assert.match(html, /Leapmotor-C10\.png/);
  assert.match(html, /charger-image-layer/);
  assert.match(html, /charging-effects-layer/);
  assert.match(html, /wallbox-led-effect/);
  assert.match(html, /charger-image-layer/);
});

test("renders the generic bundled image for vehicles without a selected catalogue model", () => {
  const html = createCard({ entities: {} });
  assert.match(html, /vehicle-generic\.png/);
});

test("maps each physical charging state to its correct visual CSS state", () => {
  const cases = [
    ["charging", { status: "charging" }, "state-charging"],
    ["connected", { status: "idle", plugged: "on" }, "state-connected"],
    ["disconnected", { status: "idle", plugged: "off" }, "state-disconnected"],
    ["completed", { status: "completed" }, "state-completed"],
    ["error", { status: "needs_attention" }, "state-error"],
    ["unavailable", { status: "unavailable" }, "state-unavailable"],
  ];
  for (const [name, values, expectedClass] of cases) {
    const entities = { status: "sensor.status" };
    const states = { "sensor.status": { state: values.status, attributes: {} } };
    if (values.plugged) {
      entities.plugged = "binary_sensor.plugged";
      states["binary_sensor.plugged"] = { state: values.plugged, attributes: {} };
    }
    const html = createCard({ entities }, states);
    assert.ok(html.includes(expectedClass), name + " state should render " + expectedClass);
  }
});

test("shows pending finalization as stopped and awaiting confirmation, not as an error", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "pending_finalization", attributes: {} },
      "binary_sensor.plugged": { state: "off", attributes: {} },
    },
  );
  assert.match(html, /state-pending_finalization/);
  assert.match(html, /Pendiente de confirmar · Validando fin/);
  assert.doesNotMatch(html, /class="[^"]*state-error/);
});

test("does not interpret an unavailable cable sensor as physically disconnected", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "binary_sensor.plugged": { state: "unavailable", attributes: {} },
    },
  );
  assert.match(html, /state-unavailable/);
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
  assert.match(html, /AUTONOMÍA/);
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

test("renders the actual cost from each tariff breakdown bucket", () => {
  const html = createCard(
    { entities: { cost: "sensor.cost" } },
    {
      "sensor.cost": {
        state: "1.23",
        attributes: {
          cost_status: "complete",
          known_cost: 1.23,
          currency: "EUR",
          tariff_breakdown: {
            Valle: { energy_kwh: 10, cost: 1.23, price_per_kwh: 0.123 },
          },
        },
      },
    },
  );
  assert.match(html, /Desglose de tarifa: Valle 1,23 EUR/);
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
  assert.match(source, /profile_manual_override: false/);
  assert.match(source, /vehicle_visual: \{ \.\.\.\(profile\.vehicle_visual/);
  assert.doesNotMatch(source, /api\/ev_charge_tracker\/vehicle-image|vehicle-image-credit|visual_image_license/);
});


// Retained Beta 13 regression coverage for telemetry, cost, history and display modes.
test("existing cards refresh their selected profile while retaining manual entity overrides", () => {
  assert.match(source, /_syncSelectedProfile/);
  assert.match(source, /window\.setInterval/);
  assert.match(source, /profile_manual_override: false/);
  assert.match(source, /vehicle_visual: \{ \.\.\.\(profile\.vehicle_visual/);
});

test("labels a calculated fixed-price cost as applied, not measured", () => {
  const html = createCard(
    { entities: { status: "sensor.status", cost: "sensor.cost" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.cost": {
        state: "3.25",
        attributes: { cost_status: "complete", known_cost: 3.25, tariff_estimated: false },
      },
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
  assert.match(html, /18/);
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

test("keeps chart placeholders when history is empty", () => {
  const html = createCard(
    { entities: { history: "sensor.history" } },
    { "sensor.history": { state: "0", attributes: { sessions: [] } } },
  );
  assert.match(html, /Aún no hay datos de energía suficientes/);
  assert.match(html, /Sin costes calculables todavía/);
});

test("keeps known cost visible when the session energy reading is missing", () => {
  const html = createCard(
    { entities: { history: "sensor.history" } },
    { "sensor.history": { state: "1", attributes: { sessions: [
      { started_at: "2026-11-21T10:00:00Z", energy_kwh: null, cost: null, known_cost: 1.25, cost_status: "partial" },
    ] } } },
  );
  assert.match(html, /Coste por carga/);
  assert.match(html, /1,25/);
  assert.doesNotMatch(html, /Sin costes calculables todavía/);
});

test("shows live battery SOC and odometer from the selected profile entities", () => {
  const html = createCard(
    { entities: { current_soc: "sensor.leapmotor_precise_battery", odometer: "sensor.leapmotor_odometer" } },
    {
      "sensor.leapmotor_precise_battery": { state: "87.4", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.leapmotor_odometer": { state: "12345", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "km" } },
    },
  );
  assert.match(html, /BATERÍA ACTUAL/);
  assert.ok(html.includes("87,4<small>%</small>"));
  assert.match(html, /KILOMETRAJE/);
  assert.ok(html.includes("12.345"));
  assert.match(html, /<small>km<\/small>/);
  assert.match(html, /vehicle-telemetry/);
  assert.doesNotMatch(html, /Datos complementarios del vehículo/);
});

test("flags contradictory charging and unplugged signals as an attention state", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "binary_sensor.plugged": { state: "off", attributes: {} },
    },
  );
  assert.match(html, /state-error/);
  assert.match(html, /Carga activa con cable desconectado/);
  assert.match(html, /class="vehicle-stage state-error"/);
  assert.doesNotMatch(html, /class="vehicle-stage state-charging"/);
});

test("supports compact, balanced and complete information density in Lovelace config", () => {
  const compact = createCard({ display_mode: "compact", entities: { status: "sensor.status" } }, { "sensor.status": { state: "idle", attributes: {} } });
  const complete = createCard({ display_mode: "complete", entities: { status: "sensor.status" } }, { "sensor.status": { state: "idle", attributes: {} } });
  assert.match(compact, /mode-compact/);
  assert.doesNotMatch(compact, /Energía por carga/);
  assert.match(complete, /Energía por carga/);
  assert.match(complete, /Histórico de cargas/);
});

test("supports automatic, light and dark card appearance independently of information density", () => {
  const automatic = createCard({ theme_mode: "auto", display_mode: "compact", entities: {} });
  const light = createCard({ theme_mode: "light", display_mode: "balanced", entities: {} });
  const dark = createCard({ theme_mode: "dark", display_mode: "complete", entities: {} });
  assert.match(automatic, /data-theme="auto"/);
  assert.match(light, /data-theme="light"/);
  assert.match(dark, /data-theme="dark"/);
  assert.match(dark, /--primary-text-color:#f5f5f7/);
  assert.match(light, /--primary-text-color:#1d1d1f/);
});

test("defaults invalid or missing appearance settings to Home Assistant automatic theme", () => {
  const fallback = createCard({ theme_mode: "sepia", entities: {} });
  const missing = createCard({ entities: {} });
  assert.match(fallback, /data-theme="auto"/);
  assert.match(missing, /data-theme="auto"/);
});

test("promotes live SOC and odometer into the dashboard hero", () => {
  const html = createCard(
    { entities: { current_soc: "sensor.soc", odometer: "sensor.odo" } },
    {
      "sensor.soc": { state: "87.4", last_updated: new Date().toISOString(), attributes: {} },
      "sensor.odo": { state: "12345", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "km" } },
    },
  );
  assert.match(html, /live-hero vehicle-telemetry/);
  assert.match(html, /BATERÍA ACTUAL/);
  assert.match(html, /87,4/);
  assert.match(html, /KILOMETRAJE/);
  assert.match(html, /12\.345/);
});

test("hides stale SOC and odometer readings instead of presenting obsolete values", () => {
  const staleAt = new Date(Date.now() - 181 * 60 * 1000).toISOString();
  const html = createCard(
    { entities: { current_soc: "sensor.soc", odometer: "sensor.odo" } },
    {
      "sensor.soc": { state: "87.4", last_updated: staleAt, attributes: {} },
      "sensor.odo": { state: "12345", last_updated: staleAt, attributes: { unit_of_measurement: "km" } },
    },
  );
  assert.match(html, /Batería no disponible/);
  assert.match(html, /Odómetro no disponible/);
  assert.doesNotMatch(html, /87,4/);
  assert.doesNotMatch(html, /12\.345/);
});

test("shows only an explicitly configured range sensor and does not estimate range", () => {
  const configured = createCard(
    { entities: { range: "sensor.range" } },
    { "sensor.range": { state: "410", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "km" } } },
  );
  const absent = createCard({ entities: { current_soc: "sensor.soc" } }, { "sensor.soc": { state: "80", attributes: {} } });
  assert.match(configured, /live-hero vehicle-telemetry with-range/);
  assert.match(configured, /AUTONOMÍA/);
  assert.match(configured, /410/);
  assert.doesNotMatch(absent, /AUTONOMÍA/);
});

test("rejects implausibly future-dated vehicle telemetry", () => {
  const futureAt = new Date(Date.now() + 60 * 60 * 1000).toISOString();
  const html = createCard(
    { entities: { current_soc: "sensor.soc" } },
    { "sensor.soc": { state: "88", last_updated: futureAt, attributes: {} } },
  );
  assert.match(html, /Batería no disponible/);
  assert.doesNotMatch(html, /88<small>%<\/small>/);
});

test("does not display unavailable source telemetry as a numeric reading", () => {
  const html = createCard(
    { entities: { current_soc: "sensor.soc", odometer: "sensor.odo" } },
    {
      "sensor.soc": { state: "unavailable", last_updated: new Date().toISOString(), attributes: {} },
      "sensor.odo": { state: "unknown", last_updated: new Date().toISOString(), attributes: {} },
    },
  );
  assert.match(html, /Batería no disponible/);
  assert.match(html, /Odómetro no disponible/);
  assert.doesNotMatch(html, /<small>%<\/small>/);
});

test("does not fabricate invalid live telemetry values", () => {
  const html = createCard(
    { entities: { current_soc: "sensor.soc", odometer: "sensor.odo" } },
    {
      "sensor.soc": { state: "140", attributes: {} },
      "sensor.odo": { state: "-1", attributes: {} },
    },
  );
  assert.match(html, /BATERÍA ACTUAL/);
  assert.match(html, /Odómetro no disponible/);
  assert.doesNotMatch(html, /140%/);
  assert.doesNotMatch(html, /-1 km/);
});

test("redesigned latest charge summary highlights delivered energy and SOC progression", () => {
  const html = createCard(
    { entities: { status: "sensor.status", energy: "sensor.energy", history: "sensor.history", cost: "sensor.cost", duration: "sensor.duration", soc_start: "sensor.start", soc_end: "sensor.end", soc_increase: "sensor.increase" } },
    {
      "sensor.status": { state: "completed", attributes: {} },
      "sensor.energy": { state: "24.6", attributes: { unit_of_measurement: "kWh" } },
      "sensor.cost": { state: "3.2", attributes: { cost_status: "complete", currency: "EUR" } },
      "sensor.duration": { state: "180", attributes: {} },
      "sensor.start": { state: "30", attributes: {} },
      "sensor.end": { state: "80", attributes: {} },
      "sensor.increase": { state: "50", attributes: {} },
      "sensor.history": { state: "1", attributes: { latest_session: { started_at: "2026-11-23T08:00:00Z", ended_at: "2026-11-23T11:00:00Z" }, sessions: [] } },
    },
  );
  assert.match(html, /session-energy/);
  assert.match(html, /24,6/);
  assert.match(html, /soc-progress/);
  assert.match(html, /Asignación de tarifa/);
});

test("redesigned history distinguishes partial cost and never plots invalid values as positive energy", () => {
  const html = createCard(
    { display_mode: "complete", entities: { history: "sensor.history" } },
    { "sensor.history": { state: "2", attributes: { sessions: [
      { started_at: "2026-11-22T10:00:00Z", energy_kwh: 10, known_cost: 1.2, cost: null, cost_status: "partial", soc_start: 40, soc_end: 65 },
      { started_at: "2026-11-21T10:00:00Z", energy_kwh: -5, cost: -2, cost_status: "unknown", soc_start: null, soc_end: null },
    ] } } },
  );
  assert.match(html, /row-energy/);
  assert.match(html, /Coste parcial/);
  assert.match(html, /cost-partial/);
  assert.match(html, /Progreso de batería no disponible/);
  assert.match(html, /row-main/);
});

test("autonomy gets its own telemetry column only when explicitly mapped", () => {
  const configured = createCard(
    { entities: { range: "sensor.range" } },
    { "sensor.range": { state: "282", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "km" } } },
  );
  const absent = createCard({ entities: {} });
  assert.match(configured, /live-hero vehicle-telemetry with-range/);
  assert.match(configured, /AUTONOMÍA/);
  assert.match(configured, /282/);
  assert.doesNotMatch(absent, /AUTONOMÍA/);
});

test("deduplicates vehicle generation and model year in the hero subtitle", () => {
  const html = createCard(
    { name: "Leap C10", vehicle_visual: {
      visual_brand: "Leapmotor", visual_model: "C10",
      visual_generation: "2026", visual_year: "2026", visual_trim: "Design",
    }, entities: {} },
  );
  assert.ok(html.includes("Design · 2026"));
  assert.doesNotMatch(html, /2026 · 2026/);
});


test("Beta 19.14 anchors all charger layers to the right edge and preserves the source aspect ratio", () => {
  assert.ok(source.includes('CARD_VERSION = "0.1.0-beta.19.21"'));
  for (const selector of [".charger-artwork", ".charger-wallbox-layer", ".charger-led-overlay"]) {
    const start = source.indexOf(selector + "{");
    const rule = source.slice(start, source.indexOf("}", start) + 1);
    assert.ok(rule.includes("left:auto;right:0;top:0;width:auto;height:100%;aspect-ratio:1700/1199"));
  }
  assert.ok(source.includes(".wallbox-image-crop{position:absolute;inset:0;display:block;width:100%;height:100%;object-fit:fill;clip-path:inset(3% 14% 48% 48%)}"));
  assert.ok(source.includes(".vehicle-art{position:absolute;left:0;bottom:0;z-index:4;"));
  assert.ok(source.includes("width:calc(var(--ct-car-base-width,clamp(58%,64cqi,66%)) * var(--ct-car-size,1))"));
  assert.ok(source.includes(".charger-caption{position:absolute;right:1%;bottom:3px;z-index:7;max-width:31%;"));
});

test("Beta 19.14 scales the vehicle stage and car by the Lovelace card container width", () => {
  assert.ok(source.includes(".vehicle-visual{margin-top:0;min-width:0;container-type:inline-size}"));
  assert.ok(source.includes("height:var(--ct-stage-height,clamp(154px,38cqi,250px))"));
  assert.ok(source.includes("@container (min-width:520px){.vehicle-stage{--ct-stage-height:clamp(190px,32cqi,230px);--ct-car-base-width:60%}"));
  assert.ok(source.includes("@container (min-width:760px){.vehicle-stage{--ct-stage-height:clamp(210px,27cqi,240px);--ct-car-base-width:64%}.charger-artwork,.charger-wallbox-layer,.charger-led-overlay{right:5%}"));
  assert.ok(source.includes("@container (min-width:1000px){.vehicle-stage{--ct-stage-height:250px;--ct-car-base-width:56%}"));
  assert.ok(source.includes(".vehicle-image{display:block;width:100%;height:100%;max-height:100%;object-fit:contain;object-position:left bottom}"));
});

test("Beta 19.14 keeps charger, cable artwork and LED on one responsive frame", () => {
  for (const selector of [".charger-artwork", ".charger-wallbox-layer", ".charger-led-overlay"]) {
    const start = source.indexOf(selector + "{");
    const rule = source.slice(start, source.indexOf("}", start) + 1);
    assert.ok(rule.includes("right:0;top:0;width:auto;height:100%;aspect-ratio:1700/1199"));
  }
});

test("Beta 19.14 preserves the static visual validation mode", () => {
  assert.ok(source.includes('CARD_VERSION = "0.1.0-beta.19.21"'));
  assert.ok(source.includes(".charging-effects-layer{display:none!important}"));
  assert.ok(source.includes(".state-pending_finalization .wallbox-led-effect,.state-completed .wallbox-led-effect,.state-error .wallbox-led-effect{animation:none!important}"));
  assert.ok(source.includes(".state-legend-effects{display:none!important}.state-legend-led{animation:none!important}"));
});
test("Beta 19.14 preserves restrained amber, blue and red LED states", () => {
  assert.ok(source.includes(".state-pending_finalization .wallbox-led-effect{background:#f0a020;box-shadow:0 0 3px 1px"));
  assert.ok(source.includes(".state-completed .wallbox-led-effect{background:#2588ff;box-shadow:0 0 3px 1px"));
  assert.ok(source.includes(".state-error .wallbox-led-effect{background:#ff003c;box-shadow:0 0 4px 2px"));
});

test("Beta 19.14 keeps the responsive layout static while visual geometry is validated", () => {
  assert.ok(source.includes('CARD_VERSION = "0.1.0-beta.19.21"'));
  assert.ok(source.includes(".charging-effects-layer{display:none!important}"));
  assert.ok(source.includes(".state-pending_finalization .wallbox-led-effect,.state-completed .wallbox-led-effect,.state-error .wallbox-led-effect{animation:none!important}"));
  assert.ok(source.includes(".state-legend-effects{display:none!important}.state-legend-led{animation:none!important}"));
});

test("Beta 19.14 preserves the physical cable curve in the vehicle artwork and state legend", () => {
  const cablePath = "M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730";
  assert.ok(source.includes(cablePath), "vehicle cable SVG path must remain present");
  assert.ok(source.split(cablePath).length - 1 >= 10, "the same cable geometry must be reused by the vehicle and state legend");
  assert.ok(source.includes("class='legend-energy-flow'"));
  assert.ok(source.includes("class='legend-finishing-flow'"));
});

test("Beta 19.14 preserves responsive state-legend layout and LED coverage", () => {
  assert.ok(source.includes(".state-legend-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))"));
  assert.ok(source.includes("@media(max-width:520px){.state-legend-grid{gap:12px}"));
  assert.ok(source.includes("@media(max-width:420px){.state-legend-grid{grid-template-columns:repeat(2,minmax(0,1fr))"));
  assert.ok(source.includes(".state-legend-visual{position:relative;width:112px;height:79px;flex:none;overflow:hidden}"));
  assert.ok(source.includes(".state-legend-led{position:absolute;left:68%;top:23%;width:.9%;height:16%"));
  assert.ok(source.includes(".state-legend-effects{display:none!important}.state-legend-led{animation:none!important}"));
});

test("Beta 19.14 does not let legacy viewport rules collapse the responsive vehicle stage", () => {
  assert.doesNotMatch(source, /\.vehicle-stage\{height:76px\}/);
  assert.doesNotMatch(source, /\.vehicle-stage\{height:68px\}/);
  assert.ok(source.includes("height:var(--ct-stage-height,clamp(154px,38cqi,250px))"));
});


test("Beta 19.15 keeps the wallbox inside tablet cards and closes the vehicle-to-cable gap", () => {
  assert.ok(source.includes("@container (min-width:760px){.vehicle-stage{--ct-stage-height:clamp(210px,27cqi,240px);--ct-car-base-width:64%}.charger-artwork,.charger-wallbox-layer,.charger-led-overlay{right:5%}"));
  assert.ok(source.includes(".charger-artwork,.charger-wallbox-layer,.charger-led-overlay{right:5%}"));
  assert.ok(source.includes(".charger-artwork,.charger-wallbox-layer,.charger-led-overlay{right:2%}"));
});

test("Beta 19.15 slightly reduces the charger assembly on narrow mobile cards without changing the legend", () => {
  assert.ok(source.includes("@media(max-width:520px){.charger-artwork,.charger-wallbox-layer,.charger-led-overlay{height:94%;top:3%;right:1%}"));
  assert.ok(source.includes(".state-legend-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))"));
});

test("Beta 19.18 exposes the same approved layout profiles to Lovelace and Design Studio", () => {
  assert.ok(source.includes('CARD_VERSION = "0.1.0-beta.19.21"'));
  assert.ok(source.includes("window.ChargeTrackLayoutProfiles = CHARGETRACK_LAYOUT_PROFILES"));
  assert.ok(source.includes("setDesignPreviewSettings(settings = {})"));
  for (const [name, values] of Object.entries({
    phone: ["carSize: 100", "carX: 12", "chargerSize: 43", "chargerX: -17", "chargerY: 88", "stageHeight: 190"],
    tablet: ["carSize: 100", "carX: 92", "chargerSize: 70", "chargerX: -122", "chargerY: -1", "stageHeight: 191"],
    desktop: ["carSize: 98", "carX: 35", "carY: -1", "chargerSize: 70", "chargerX: -74", "chargerY: -10", "stageHeight: 237", "stageZoom: 85"],
    wide: ["carSize: 98", "carX: 21", "carY: -1", "chargerSize: 70", "chargerX: -82", "chargerY: -10", "stageHeight: 237", "stageZoom: 86"],
  })) {
    const start = source.indexOf(name + ": Object.freeze({");
    const end = source.indexOf("}),", start);
    const profile = source.slice(start, end);
    for (const value of values) assert.ok(profile.includes(value), name + " profile must retain " + value);
  }
  assert.ok(source.includes("--ct-stage-height:190px"));
  assert.ok(source.includes("--ct-stage-height:191px"));
  assert.ok(source.includes("--ct-stage-height:237px"));
  assert.ok(source.includes("--ct-charger-x:-122px;--ct-charger-y:-1px"));
  assert.ok(source.includes("--ct-charger-size:.7;--ct-charger-x:-122px"));
  assert.ok(source.includes("--ct-charger-size:.7;--ct-charger-x:-74px;--ct-charger-y:-10px"));
  assert.ok(source.includes("--ct-charger-size:.7;--ct-charger-x:-82px;--ct-charger-y:-10px"));
  assert.ok(source.includes("transform:translate(var(--ct-charger-x,0px),var(--ct-charger-y,0px)) scale(var(--ct-charger-size,1))"));
  assert.ok(source.includes("transform:translate(var(--ct-car-x,0px),var(--ct-car-y,0px))"));
});

test("Design Studio loads the exact card frontend and delegates composition to its shared API", () => {
  assert.ok(studioSource.includes('REF="feature/beta19-18-shared-design-engine"'));
  assert.ok(studioSource.includes('fetch(RAW+"ev-charge-tracker-card.js")'));
  assert.ok(studioSource.includes("window.ChargeTrackLayoutProfiles"));
  assert.ok(studioSource.includes("card.setDesignPreviewSettings(values)"));
  assert.ok(studioSource.includes("el.style.pointerEvents=\"auto\""));
  assert.ok(studioSource.includes("presets[currentDevice]={...values,state:$(\"state\").value}"));
  assert.ok(studioSource.includes("presets={phone:profileCopy(\"phone\"),tablet:profileCopy(\"tablet\"),desktop:profileCopy(\"desktop\")}"));
  assert.doesNotMatch(studioSource, /studio-overrides|\.vehicle-stage\s*\{/);
});


test("Beta 19.20 selects responsive profiles from the Lovelace card container and preserves the approved iPhone layout", () => {
  assert.ok(source.includes('CARD_VERSION = "0.1.0-beta.19.21"'));
  for (const rule of [
    "@container (max-width:519px)",
    "@container (min-width:520px) and (max-width:679px)",
    "@container (min-width:680px) and (max-width:983px)",
    "@container (min-width:984px) and (max-width:1239px)",
    "@container (min-width:1240px)",
  ]) assert.ok(source.includes(rule), "missing container breakpoint " + rule);
  assert.doesNotMatch(source, /@media \(min-width:1024px\) and \(max-width:1279px\)/, "desktop profile must not depend on viewport width");
  assert.ok(source.includes("narrowDesktop: Object.freeze({ carSize: 100, carX: 0, carY: 0, chargerSize: 48, chargerX: -110, chargerY: 15, stageHeight: 190, stageZoom: 100 })"));
  assert.ok(source.includes("phone: Object.freeze({ carSize: 100, carX: 12, carY: 0, chargerSize: 43, chargerX: -17, chargerY: 88, stageHeight: 190, stageZoom: 100 })"));
  assert.ok(source.includes("tablet: Object.freeze({ carSize: 100, carX: 92, carY: 0, chargerSize: 70, chargerX: -122, chargerY: -1, stageHeight: 191, stageZoom: 100 })"));
  assert.ok(source.includes("desktop: Object.freeze({ carSize: 98, carX: 35, carY: -1, chargerSize: 70, chargerX: -74, chargerY: -10, stageHeight: 237, stageZoom: 85 })"));
  assert.ok(source.includes("wide: Object.freeze({ carSize: 98, carX: 21, carY: -1, chargerSize: 70, chargerX: -82, chargerY: -10, stageHeight: 237, stageZoom: 86 })"));
});
;
