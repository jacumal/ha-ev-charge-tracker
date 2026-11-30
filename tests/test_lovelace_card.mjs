import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const source = readFileSync(
  new URL("../custom_components/ev_charge_tracker/frontend/ev-charge-tracker-card.js", import.meta.url),
  "utf8",
);

function createEditorInstance(config = {}) {
  const registry = new Map();
  class HTMLElement {}
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
    URL,
  });
  const Editor = registry.get("ev-charge-tracker-card-editor");
  const editor = new Editor();
  editor.setConfig(config);
  return editor;
}

function createCard(config, states = {}) {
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


test("configuration legend mirrors the real Lovelace wallbox, cable and energy states", () => {
  assert.match(source, /legend-connected \.mini-led\{fill:#0a84ff;animation:legend-blue-pulse/);
  assert.match(source, /legend-connected \.mini-cable\{stroke:#64748b\}/);
  assert.match(source, /legend-charging \.mini-cable\{stroke:#64748b\}/);
  assert.match(source, /legend-charging \.mini-pulse\{opacity:1;animation:legend-pulse/);
  assert.match(source, /legend-error \.mini-led\{fill:#f59e0b;animation:legend-blink/);
  assert.match(source, /legend-error \.mini-cable\{stroke:#f59e0b\}/);
  assert.match(source, /state-error \.wallbox-led-bar \{ fill:#f59e0b; animation:wallbox-alert/);
  assert.doesNotMatch(source, /legend-error \.mini-led\{fill:#ef4444/);
  assert.doesNotMatch(source, /class="mini-cable-glow"/);
  assert.match(source, /state-charging \.energy-line \{ opacity:1; animation:energy-flow/);
});
 
test("editor exposes simplified vehicle selection, personal image and explained charge-port controls", () => {
  assert.match(source, /id="visual_brand"/);
  assert.match(source, /id="visual_model"/);
  assert.match(source, /id="visual_image"/);
  assert.match(source, /id="visual_port_x"/);
  assert.match(source, /id="visual_port_y"/);
  assert.match(source, /setCustomValidity/);
});

test("existing cards refresh their selected profile while retaining manual entity overrides", () => {
  assert.match(source, /_syncSelectedProfile/);
  assert.match(source, /window\.setInterval/);
  assert.match(source, /profile_manual_override/);
  assert.match(source, /vehicle_visual = profile\.vehicle_visual/);
});

test("does not present an unconfigured status sensor as idle", () => {
  const html = createCard({ entities: {} });
  assert.match(html, /Estado sin configurar/);
  assert.doesNotMatch(html, />En espera</);
});

test("distinguishes unavailable status from a real idle state", () => {
  const unavailable = createCard(
    { entities: { status: "sensor.charge_status" } },
    { "sensor.charge_status": { state: "unavailable", attributes: {} } },
  );
  const idle = createCard(
    { entities: { status: "sensor.charge_status" } },
    { "sensor.charge_status": { state: "idle", attributes: {} } },
  );
  assert.match(unavailable, /Estado no disponible/);
  assert.match(idle, /En espera/);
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

test("keeps a valid parked-vehicle odometer reading without a stale telemetry warning", () => {
  const html = createCard(
    { entities: { odometer: "sensor.odometer" } },
    { "sensor.odometer": {
      state: "9490",
      last_updated: "2026-11-20T08:00:00Z",
      attributes: { unit_of_measurement: "km" },
    } },
  );
  assert.match(html, /Lectura del vehículo/);
  assert.match(html, /Odómetro registrado/);
  assert.doesNotMatch(html, /Odómetro antiguo/);
  assert.doesNotMatch(html, /telemetry-freshness stale/);
});

test("renders the official transparent C10 image and cable state without a custom image", () => {
  const html = createCard(
    { name: "Leapmotor C10", vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10", visual_color: "#AABBCC", visual_body_style: "suv" }, entities: { status: "sensor.status" } },
    { "sensor.status": { state: "idle", attributes: {} } },
  );
  assert.match(html, /vehicle-visual/);
  assert.match(html, /Leapmotor C10/);
  assert.ok(html.includes("/ev_charge_tracker/vehicle-images/Leapmotor-C10.png"));
  assert.match(html, /state-unknown/);
  assert.match(html, /Conexión sin monitorizar/);
});

test("animates energy flow only while charging and supports local transparent images", () => {
  const html = createCard(
    { vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10", visual_image: "/local/ev-charge-tracker/c10.webp" }, entities: { status: "sensor.status" } },
    { "sensor.status": { state: "charging", attributes: {} } },
  );
  assert.ok(html.includes("c10.webp"));
  assert.match(html, /state-charging/);
  assert.match(html, /energy-flow/);
});

test("distinguishes connected idle and error vehicle states", () => {
  const connected = createCard(
    { vehicle_visual: {}, entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    { "sensor.status": { state: "idle", attributes: {} }, "binary_sensor.plugged": { state: "on", attributes: {} } },
  );
  const error = createCard(
    { entities: { status: "sensor.status" } },
    { "sensor.status": { state: "needs_attention", attributes: {} } },
  );
  assert.match(connected, /state-connected/);
  assert.match(connected, /Cable conectado/);
  assert.match(error, /state-stale/);
  assert.match(error, /Atención · Datos antiguos/);
});


test("keeps the vehicle in completed state after the live charging sensor returns to idle", () => {
  const html = createCard(
    { entities: { status: "sensor.status", history: "sensor.history" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.history": { state: "1", attributes: {
        current_session: null,
        latest_session: { status: "completed", completed_at: "2026-11-23T07:00:00Z" },
        sessions: [],
      } },
    },
  );
  assert.match(html, /state-completed/);
  assert.match(html, /Carga finalizada/);
});


test("does not interpret an unavailable cable sensor as physically disconnected", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "binary_sensor.plugged": { state: "unavailable", attributes: {} },
    },
  );
  assert.match(html, /state-unknown/);
  assert.match(html, /Conexión no disponible/);
  assert.doesNotMatch(html, /Cable desconectado/);
});


test("positions cable and connector using the vehicle-specific port anchor", () => {
  const html = createCard(
    { vehicle_visual: { visual_port_x: 55, visual_port_y: 30 }, entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    { "sensor.status": { state: "charging", attributes: {} }, "binary_sensor.plugged": { state: "on", attributes: {} } },
  );
  assert.match(html, /M286 111 C286 132 292 142 206 142 C176 142 182 94 190 80 Q184 68 176 60/);
  assert.match(html, /translate\(176 60\) rotate\(90\) translate\(-10 -18\)/);
  assert.doesNotMatch(html, /class="charge-port"/);
  assert.match(html, /wallbox-holster/);
  assert.match(html, /translate\(270 64\)/);
  assert.match(html, /176 60/);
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
  assert.match(html, /Señales contradictorias/);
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


test("hides stale SOC but retains a valid event-driven odometer reading", () => {
  const staleAt = new Date(Date.now() - 181 * 60 * 1000).toISOString();
  const html = createCard(
    { entities: { current_soc: "sensor.soc", odometer: "sensor.odo" } },
    {
      "sensor.soc": { state: "87.4", last_updated: staleAt, attributes: {} },
      "sensor.odo": { state: "12345", last_updated: staleAt, attributes: { unit_of_measurement: "km" } },
    },
  );
  assert.match(html, /Batería no disponible/);
  assert.match(html, /Odómetro registrado/);
  assert.doesNotMatch(html, /87,4/);
  assert.match(html, /Lectura del vehículo/);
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

test("editor forwards config changes to Lovelace and never claims persistence before native save", () => {
  const registry = new Map();
  class HTMLElement {
    dispatchEvent(event) { this.lastEvent = event; return true; }
  }
  class CustomEvent {
    constructor(type, options) { this.type = type; Object.assign(this, options); }
  }
  runInNewContext(source, {
    HTMLElement,
    CustomEvent,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Editor = registry.get("ev-charge-tracker-card-editor");
  const editor = new Editor();
  editor._config = { name: "Mi C10", entities: { status: "sensor.status" } };
  editor._fireConfigChanged();
  assert.equal(editor.lastEvent.type, "config-changed");
  assert.equal(editor.lastEvent.bubbles, true);
  assert.equal(editor.lastEvent.composed, true);
  assert.deepEqual(JSON.parse(JSON.stringify(editor.lastEvent.detail.config)), editor._config);
  assert.match(source, /Cambios enviados a Lovelace, pero aún pendientes de guardar/);
  assert.match(source, /no ofrece a esta tarjeta una confirmación fiable/);
});

function createCardInstance() {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "" }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    URL,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  return new Card();
}

test("gallery choices are stored per vehicle and shared by that vehicle's charger profiles", () => {
  const editor = createEditorInstance({
    vehicle_visuals: {
      "leapmotor-c10": { visual_image: "https://upload.wikimedia.org/wikipedia/commons/thumb/a/a1/C10.jpg/900px-C10.jpg" },
      "tesla-model-y": { visual_image: "https://upload.wikimedia.org/wikipedia/commons/thumb/b/b1/ModelY.jpg/900px-ModelY.jpg" },
    },
  });
  const c10Home = { entry_id: "c10-home", vehicle_name: "C10 casa", charger_name: "Wallbox", vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10" }, entities: {} };
  const c10Work = { entry_id: "c10-work", vehicle_name: "C10 trabajo", charger_name: "AC", vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10" }, entities: {} };
  const tesla = { entry_id: "tesla-home", vehicle_name: "Tesla Model Y", charger_name: "Wallbox", vehicle_visual: { visual_brand: "Tesla", visual_model: "Model Y" }, entities: {} };

  editor._applyProfile(c10Home, false);
  assert.equal(editor._config.vehicle_visual.visual_image, editor._config.vehicle_visuals["leapmotor-c10"].visual_image);
  editor._applyProfile(c10Work, false);
  assert.equal(editor._config.vehicle_visual.visual_image, editor._config.vehicle_visuals["leapmotor-c10"].visual_image);
  editor._applyProfile(tesla, false);
  assert.equal(editor._config.vehicle_visual.visual_image, editor._config.vehicle_visuals["tesla-model-y"].visual_image);
  assert.notEqual(editor._profileVisualKey(c10Home), editor._profileVisualKey(tesla));
});

test("editor selector tracks the catalog model while keeping image choice per vehicle", () => {
  assert.match(source, /const matchingCatalog = this\._vehicleCatalog\.find/);
  assert.match(source, /next\.vehicle_visuals = \{ \.\.\.\(next\.vehicle_visuals \|\| \{\}\), \[visualKey\]: \{ \.\.\.next\.vehicle_visual \} \}/);
});

test("beta 11 keeps personal image upload outside the vehicle selector", () => {
  assert.doesNotMatch(source, /Galería gratuita de vehículos/);
  assert.match(source, /this\._vehicleCatalog/);
  assert.doesNotMatch(source, /value="__personal__"/);
  assert.match(source, /id="choosePersonalVehicleImage"/);
  assert.match(source, /id="personalVehicleImage"/);
  assert.match(source, /https:\/\/commons\.wikimedia\.org\/w\/api\.php/);
  assert.match(source, /LicenseShortName/);
});


test("personal image upload gives visible local feedback and actionable HTTP errors", () => {
  assert.match(source, /id="vehicleImageFeedback"/);
  assert.match(source, /getElementById\("vehicleImageFeedback"\)/);
  assert.match(source, /Home Assistant no encuentra el servicio de subida de ChargeTrack \(404\)/);
  assert.match(source, /La sesión de Home Assistant ha caducado o no tiene permisos/);
  assert.match(source, /credentials: "same-origin"/);
});

test("only local images or HTTPS Wikimedia Commons uploads are accepted", () => {
  const card = createCardInstance();
  assert.equal(card._validVehicleImage("/local/ev-charge-tracker/c10.webp"), true);
  assert.equal(card._validVehicleImage("/local/ev-charge-tracker/custom/" + "b".repeat(64) + ".png"), true);
  assert.equal(card._validVehicleImage("https://upload.wikimedia.org/wikipedia/commons/thumb/a/a1/C10.jpg/900px-C10.jpg"), true);
  assert.equal(card._validVehicleImage("http://upload.wikimedia.org/wikipedia/commons/a/a1/C10.jpg"), false);
  assert.equal(card._validVehicleImage("https://example.com/c10.jpg"), false);
  assert.equal(card._validVehicleImage("https://upload.wikimedia.org.evil.example/c10.jpg"), false);
  assert.equal(card._validVehicleImage("/local/ev-charge-tracker/../secret.png"), false);
});

test("bundled vehicle gallery images are accepted by card and editor validators", () => {
  const card = createCardInstance();
  const editor = createEditorInstance();
  const image = "/ev_charge_tracker/vehicle-images/BYD-Seal.png";
  assert.equal(card._validVehicleImage(image), true);
  assert.equal(editor._validVehicleImage(image), true);
  assert.equal(card._validVehicleImage("/ev_charge_tracker/vehicle-images/../secret.png"), false);
});

test("selected Commons images retain creator, license and source-page attribution", () => {
  assert.match(source, /visual_image_credit/);
  assert.match(source, /visual_image_license/);
  assert.match(source, /visual_image_license_url/);
  assert.match(source, /visual_image_page/);
  assert.match(source, /visual_image_source/);
  assert.match(source, /vehicle-image-credit/);
  assert.match(source, /noopener noreferrer/);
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

test("card links both image source and reusable license when attribution is available", () => {
  assert.match(source, /visual_image_license_url/);
  assert.match(source, /creativecommons/);
  assert.match(source, /noopener noreferrer/);
});

test("editor clears stale license attribution when a selected image is replaced manually", () => {
  assert.match(source, /delete next\.vehicle_visual\.visual_image_license_url/);
  assert.match(source, /const previousImage/);
});

test("Leapmotor C10 default cable anchor is on the rear-left quarter", () => {
  const html = createCard(
    {
      vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10" },
      entities: { status: "sensor.status", plugged: "binary_sensor.plugged" },
    },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
    },
  );
  assert.match(html, /translate\(266 114\) rotate\(90\) translate\(-10 -18\)/);
});


test("editor image validation is available independently from the card class", () => {
  const editor = createEditorInstance();
  assert.equal(editor._validVehicleImage("/ev_charge_tracker/vehicle-images/Leapmotor-C10.png"), true);
  assert.equal(editor._validVehicleImage("/local/ev-charge-tracker/c10.webp"), true);
  assert.equal(editor._validVehicleImage("/local/ev-charge-tracker/custom/" + "a".repeat(64) + ".png"), true);
  assert.equal(editor._validVehicleImage("https://upload.wikimedia.org/wikipedia/commons/a/a1/C10.jpg"), true);
  assert.equal(editor._validVehicleImage("https://example.com/c10.jpg"), false);
  assert.equal(editor._validVehicleImage("https://www.leapmotor.net/_next/image?q=90"), false);
});

test("card uses the bundled C10 image when the selected vehicle identity names C10", () => {
  const html = createCard(
    { name: "Leapmotor C10", entities: {} },
    {},
  );
  assert.ok(html.includes("/ev_charge_tracker/vehicle-images/Leapmotor-C10.png"));
});

test("card does not render the generic cartoon car when no vehicle image is configured", () => {
  const html = createCard({ name: "Mi vehículo", entities: {} }, {});
  assert.match(html, /vehicle-generic\.png/);
  assert.doesNotMatch(html, /vehicle-body/);
});


test("editor preview derives the C10 default image from the selected profile identity", () => {
  assert.match(source, /const activeProfile = this\._profiles\.find\(item => item\.entry_id === this\._config\.profile_entry_id\)/);
  assert.match(source, /const identityText = \[visual\.visual_brand, visual\.visual_model, activeProfile\?\.vehicle_name, this\._config\.name\]/);
  assert.match(source, /const image = this\._validVehicleImage\(visual\.visual_image\) \? visual\.visual_image : \(isLeapmotorC10 \? DEFAULT_C10_IMAGE_URL/);
  assert.match(source, /preview\.innerHTML = '<div class="preview-stage">' \+ imageOrFallback/);
});


test("uses the same verified official transparent C10 image in card and editor", () => {
  assert.match(source, /DEFAULT_C10_IMAGE_URL/);
  assert.ok(source.includes("/ev_charge_tracker/vehicle-images/Leapmotor-C10.png"));
  assert.doesNotMatch(source, /officialC10Image/);
  const html = createCard(
    { name: "Leap C10", vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10" }, entities: {} },
  );
  assert.ok(html.includes("/ev_charge_tracker/vehicle-images/Leapmotor-C10.png"));
  assert.match(html, /vehicle-image custom/);
});

test("does not animate energy when a configured power sensor reports zero", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged", power: "sensor.power" } },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
      "sensor.power": { state: "0", attributes: { unit_of_measurement: "kW" } },
    },
  );
  assert.match(html, /state-connected/);
  assert.doesNotMatch(html, /class="energy-line"/);
  assert.doesNotMatch(html, /class="energy-particle/);
  assert.match(html, /class="vehicle-stage state-connected"/);
});

test("shows live energy flow when measured power is positive despite a stale completed status", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged", power: "sensor.power" } },
    {
      "sensor.status": { state: "completed", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
      "sensor.power": { state: "850", last_reported: new Date().toISOString(), attributes: { unit_of_measurement: "W" } },
    },
  );
  assert.match(html, /state-charging/);
  assert.match(html, /Potencia activa · Revisar sesión/);
  assert.match(html, /class="energy-line"/);
});

test("falls back to the explicit charging state when configured power telemetry is stale", () => {
  const stale = new Date(Date.now() - 10 * 60 * 1000).toISOString();
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged", power: "sensor.power" } },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
      "sensor.power": { state: "850", last_reported: stale, attributes: { unit_of_measurement: "W" } },
    },
  );
  assert.match(html, /state-charging/);
  assert.match(html, /class="energy-line"/);
  assert.match(html, /class="energy-particle"/);
});

test("does not animate energy from a stale positive power reading", () => {
  const stale = new Date(Date.now() - 10 * 60 * 1000).toISOString();
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged", power: "sensor.power" } },
    {
      "sensor.status": { state: "completed", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
      "sensor.power": { state: "850", last_reported: stale, attributes: { unit_of_measurement: "W" } },
    },
  );
  assert.match(html, /state-connected/);
  assert.doesNotMatch(html, /class="energy-line"/);
  assert.doesNotMatch(html, /class="energy-particle/);
});

test("surfaces unavailable and stale configured telemetry sources in card diagnostics", () => {
  const html = createCard(
    { display_mode: "complete", entities: { history: "sensor.history" } },
    {
      "sensor.history": {
        state: "0",
        attributes: {
          sessions: [],
          configured_source_diagnostics: {
            "sensor.leapmotor_battery": { role: "battery_soc", status: "stale" },
            "sensor.evse_energy": { role: "energy_counter", status: "unavailable_state" },
          },
        },
      },
    },
  );
  assert.match(html, /Fuentes a revisar \(2\)/);
  assert.match(html, /sensor\.leapmotor_battery/);
  assert.match(html, /Sin actualización reciente/);
  assert.match(html, /sensor\.evse_energy/);
  assert.match(html, /No disponible/);
});

test("uses the approved vehicle-first layout and neutral image fallback", () => {
  assert.match(source, /grid-template-areas:"stage state"/);
  assert.match(source, /vehicle-subtitle/);
  assert.match(source, /history-summary/);
  assert.match(source, /DEFAULT_GENERIC_IMAGE_URL/);
});


test("migrates beta 7 legacy C10 image setting to the official default", () => {
  const html = createCard(
    { name: "Leapmotor C10", vehicle_visual: {
      visual_brand: "Leapmotor", visual_model: "C10",
      visual_image: "/ev_charge_tracker/vehicle-images/Leapmotor-C10.png",
    }, entities: {} },
  );
  assert.ok(html.includes("/ev_charge_tracker/vehicle-images/Leapmotor-C10.png"));
  assert.ok(html.includes("/ev_charge_tracker/vehicle-images/Leapmotor-C10.png"));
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


test("beta 9 selector is limited to bundled images plus generic and personal options", () => {
  assert.ok(source.includes('id="visual_catalog"'));
  assert.ok(source.includes("payload.vehicles.filter"));
  assert.ok(source.includes('item.image.startsWith("/ev_charge_tracker/vehicle-images/")'));
  assert.ok(source.includes('value="__generic__">Vehículo genérico'));
  assert.ok(source.includes('id="choosePersonalVehicleImage"'));
  assert.ok(!source.includes('value="__personal__"'));
  assert.ok(source.includes('id="personalVehicleImage"'));
  assert.ok(source.includes('id="restoreVehicleImage"'));
  assert.ok(source.includes("_restoreCatalogVehicleImage"));
  assert.ok(source.includes("Configuración del punto de carga"));
  assert.ok(source.includes("el punto exacto donde debe terminar el cable en el vehículo"));
  assert.ok(source.includes("portPreview"));
  assert.ok(source.includes("1200"));
  assert.ok(source.includes("675"));
  assert.ok(source.includes("api/ev_charge_tracker/vehicle-image"));
  assert.ok(source.includes('Authorization: "Bearer " + token'));
  assert.ok(!source.includes("DEFAULT_VEHICLE_CATALOG"));
  assert.ok(!source.includes("full-401"));
});


test("keeps the vehicle image node between Home Assistant telemetry refreshes", () => {
  assert.match(source, /previousVehicleImage/);
  assert.match(source, /previousVehicleImageSrc/);
  assert.match(source, /customVehicleImage\.replaceWith\(previousVehicleImage\)/);
});

test("keeps wallbox and cable visible while the vehicle is disconnected", () => {
  const html = createCard(
    { vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10" }, entities: {
      status: "sensor.status", plugged: "binary_sensor.plugged",
    } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "binary_sensor.plugged": { state: "off", attributes: {} },
    },
  );
  assert.match(html, /state-disconnected/);
  assert.match(html, /Cable desconectado/);
  assert.doesNotMatch(html, /charge-port/);
  assert.match(html, /class="wallbox"/);
  assert.match(html, /class="cable-line"/);
});

test("renders the wallbox and cable in all states and animates energy only while charging", () => {
  const connected = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
    },
  );
  const charging = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
    },
  );
  assert.match(connected, /class="wallbox"/);
  assert.match(connected, /class="wallbox-shell"/);
  assert.match(connected, /class="cable-line"/);
  assert.match(connected, /class="connector connector-plug"/);
  assert.doesNotMatch(connected, /class="energy-line"/);
  assert.doesNotMatch(connected, /class="energy-particle/);
  assert.match(charging, /state-charging/);
  assert.match(charging, /class="energy-line"/);
  assert.doesNotMatch(charging, /class="energy-particle"/);
  assert.match(connected, /class="connector-head"/);
  assert.match(source, /animation:energy-flow 1s linear infinite/);
  assert.match(source, /stroke:#86efac; stroke-width:2\.6; stroke-dasharray:5 7/);
  assert.match(source, /wallbox-ready-pulse/);
});

test("Beta 16 wallbox uses a compact minimalist enclosure with a single vertical status LED", () => {
  const html = createCard({ entities: {} });
  for (const detail of [
    "wallbox-shell", "wallbox-face", "wallbox-led-halo",
    "wallbox-led-bar", "wallbox-holster", "translate(270 64)", "ctCableSheath", "ctGlow",
  ]) assert.ok(html.includes(detail), `missing premium wallbox detail: ${detail}`);
});

test("all six visual states preserve the physical dark cable and connector finish", () => {
  assert.match(source, /state-connected \.cable-line[^}]*stroke:url\(#ctCableSheath\)/);
  assert.match(source, /state-charging \.cable-line[^}]*stroke:url\(#ctCableSheath\)/);
  assert.match(source, /\.cable-line \.?\{ stroke:url\(#ctCableSheath\); stroke-width:5\.2/);
  assert.doesNotMatch(source, /class="cable-shadow"/);
  assert.doesNotMatch(source, /class="cable-highlight"/);
  assert.doesNotMatch(source, /class="charge-port"/);
  assert.doesNotMatch(source, /state-charging \.cable-line\s*\{\s*stroke:var\(--success-color/);
  assert.match(source, /state-error \.wallbox-led-bar \{ fill:#f59e0b/);
  assert.match(source, /state-error \.wallbox-led-halo \{ fill:#f59e0b/);
  assert.match(source, /state-error \.cable-line \{ stroke:#f59e0b/);
  assert.doesNotMatch(source, /state-error \.cable-line[^}]*stroke:#ef4444/);
  assert.doesNotMatch(source, /state-stale \.cable-line[^}]*stroke:#f59e0b/);
  assert.match(source, /state-charging \.wallbox-led-halo \{ fill:#22c55e/);
  assert.match(source, /state-connected \.wallbox-led-halo \{ fill:#0a84ff/);
  assert.match(source, /state-connected \.wallbox-led-bar \{ fill:#0a84ff; animation:wallbox-ready-pulse/);
  assert.match(source, /state-error \.wallbox-led-bar \{ fill:#f59e0b; animation:wallbox-alert/);
});

test("Beta 18 Type 2 connector has a larger seven-contact face and ergonomic grip", () => {
  const html = createCard({ entities: {} });
  for (const detail of [
    "connector-strain", "connector-grip", "connector-grip-detail", "connector-collar",
    "connector-head", "connector-face", "connector-contact",
  ]) assert.ok(html.includes(detail), `missing Type 2 connector detail: ${detail}`);
  assert.equal((html.match(/class="connector-contact"/g) || []).length, 7);
});

test("card legend shows six standalone wallbox and cable state illustrations", () => {
  for (const state of ["legend-disconnected", "legend-connected", "legend-charging", "legend-completed", "legend-error", "legend-stale"]) {
    assert.ok(source.includes(state), `missing legend state: ${state}`);
  }
  assert.match(source, /Estados del wallbox y el cable/);
  assert.match(source, /mini-wallbox/);
  assert.match(source, /mini-cable/);
  assert.match(source, /legend-pulse/);
  assert.match(source, /legend-blink/);
});


test("beta 14.3 keeps connected standby blue when parked telemetry is old", () => {
  const html = createCard(
    { vehicle_visual: { visual_brand: "Leapmotor", visual_model: "C10" }, entities: {
      status: "sensor.status", plugged: "binary_sensor.plugged", current_soc: "sensor.soc",
    } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
      "sensor.soc": { state: "80.3", last_updated: new Date(Date.now() - 20 * 60000).toISOString(), attributes: { unit_of_measurement: "%" } },
    },
  );
  assert.match(html, /class="vehicle-stage state-connected"/);
  assert.doesNotMatch(html, /class="vehicle-stage state-stale"/);
  assert.match(source, /\.vehicle-image\.custom \{ width:82%; right:auto; object-position:left center; \}/);
  assert.match(source, /class="wallbox-face"/);
  assert.match(source, /class="connector-collar"/);
});


test("keeps the Type 2 connector docked in the fixed wallbox holster while unplugged", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "binary_sensor.plugged": { state: "off", attributes: {} },
    },
  );
  assert.match(html, /state-disconnected/);
  assert.match(html, /wallbox-holster/);
  assert.match(html, /M286 111 C286 130 292 148 280 151/);
  assert.match(html, /translate\(278 108\) rotate\(180\)/);
  assert.doesNotMatch(html, /<circle class="energy-particle/);
  assert.doesNotMatch(html, /<path id="chargeCablePath"/);
});

test("keeps wallbox fixed while changing only the user-defined vehicle port anchor", () => {
  const html = createCard(
    { vehicle_visual: { visual_port_x: 42, visual_port_y: 68 }, entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
    },
  );
  assert.match(html, /translate\(270 64\)/);
  assert.match(html, /translate\(134 136\) rotate\(90\) translate\(-10 -18\)/);
  assert.doesNotMatch(html, /class="charge-port"/);
  assert.match(html, /M286 111 C286 132 292 184 164 184/);
  assert.match(html, /energy-flow/);
});


test("Beta 18 avoids SVG SMIL motion paths for Home Assistant WebView stability", () => {
  assert.doesNotMatch(source, /animateMotion|mpath href/);
  assert.match(source, /\.state-charging \.energy-line \{ opacity:1; animation:energy-flow/);
  assert.match(source, /@keyframes energy-flow/);
});
