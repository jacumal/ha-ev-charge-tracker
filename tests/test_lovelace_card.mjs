import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const manifest = JSON.parse(readFileSync(
  new URL("../custom_components/ev_charge_tracker/manifest.json", import.meta.url),
  "utf8",
));
const source = readFileSync(
  new URL("../custom_components/ev_charge_tracker/frontend/ev-charge-tracker-card.js", import.meta.url),
  "utf8",
);
const studioSource = readFileSync(new URL("../design-studio/index.html", import.meta.url), "utf8");
const integrationSource = readFileSync(new URL("../custom_components/ev_charge_tracker/__init__.py", import.meta.url), "utf8");

function createCard(config = {}, states = {}, language = "es-ES") {
  const registry = new Map();
  class HTMLElement {
    attachShadow() {
      this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null };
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
  card.hass = { states, locale: { language } };
  return card.shadowRoot.innerHTML;
}

test("shows the latest charge date only in the session details", () => {
  assert.ok(source.includes('${currentPaused ? "Sesión pausada" : current ? "Sesión en curso" : "Última carga"}'));
  assert.ok(source.includes('class="dates"><div class="date session-start">Inicio<b>${start}</b></div><div class="date session-end">${record.public_end_observed_at && !current ? "Fin observado" : "Fin"}<b>'));
  assert.doesNotMatch(source, /Última carga[^\n]*record\.started_at/);
});

test("registers the ChargeTrack Lovelace card and its configuration editor", () => {
  assert.match(source, /customElements\.define\("ev-charge-tracker-card"/);
  assert.match(source, /customElements\.define\("ev-charge-tracker-card-editor"/);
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



test("uses dedicated artwork for charging, idle, unavailable and unconfigured states", () => {
  const cases = [
    [{ status: "charging" }, "coche_carga_fondo_transparente.gif"],
    [{ status: "idle" }, "idle.gif"],
    [{ status: "unavailable" }, "unavailable.gif"],
    [{}, "not_configured.gif"],
  ];
  for (const [values, asset] of cases) {
    const entities = values.status === undefined ? {} : { status: "sensor.status" };
    const states = values.status === undefined ? {} : { "sensor.status": { state: values.status, attributes: {} } };
    const html = createCard({ entities }, states);
    assert.ok(html.includes("/ev_charge_tracker/pixel-art/" + asset), asset + " should be selected for its state");
  }
});

test("uses distinct artwork for a connection anomaly and a charger error", () => {
  const anomaly = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "binary_sensor.plugged": { state: "off", attributes: {} },
    },
  );
  const chargerError = createCard(
    { entities: { status: "sensor.status" } },
    { "sensor.status": { state: "needs_attention", attributes: {} } },
  );
  assert.match(anomaly, /\/ev_charge_tracker\/pixel-art\/alerta_anomalia_ochentera\.gif/);
  assert.match(chargerError, /\/ev_charge_tracker\/pixel-art\/cargador_error_ochentero\.gif/);
});

test("maps idle and active physical charging states to their correct visual CSS state", () => {
  const cases = [
    ["charging", { status: "charging" }, "state-charging"],
    ["connected", { status: "idle", plugged: "on" }, "state-connected"],
    ["disconnected", { status: "idle", plugged: "off" }, "state-disconnected"],
    ["completed", { status: "completed" }, "state-idle"],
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
    if (name === "disconnected") {
      assert.ok(html.includes("/ev_charge_tracker/pixel-art/idle.gif"), "disconnected state must use the idle pixel-art GIF");
      assert.ok(!html.includes("/ev_charge_tracker/charger-images/"), "main scene must not load a static charger image");
    }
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
  // Physical cable state wins visually; pending finalization remains available
  // in the session status elsewhere in the card.
  assert.match(html, /state-disconnected/);
  assert.match(html, /Cable desconectado/);
  assert.doesNotMatch(html, /class="[^"]*state-error/);
});

test("shows an actionable manual finalization button inside a pending session", () => {
  const html = createCard(
    { entities: { status: "sensor.status", history: "sensor.history", manual_finalize: "button.manual_finalize" } },
    {
      "sensor.status": { state: "pending_finalization", attributes: {} },
      "sensor.history": { state: "1", attributes: {
        finalization_mode: "manual",
        current_session: {
          status: "pending_finalization",
          started_at: "2026-12-14T07:00:00Z",
          ended_at: "2026-12-14T09:00:00Z",
          energy_kwh: 12,
        },
      } },
      "button.manual_finalize": { state: "unknown", attributes: {} },
    },
  );
  assert.match(html, /Confirmar y guardar carga/);
  assert.match(source, /callService\("button", "press"/);
});

test("keeps the manual confirmation visible but disabled while safety signals are unavailable", () => {
  const html = createCard(
    { entities: { status: "sensor.status", history: "sensor.history", manual_finalize: "button.manual_finalize" } },
    {
      "sensor.status": { state: "pending_finalization", attributes: {} },
      "sensor.history": { state: "1", attributes: {
        finalization_mode: "manual",
        current_session: { status: "pending_finalization", started_at: "2026-12-14T07:00:00Z", ended_at: "2026-12-14T09:00:00Z" },
      } },
      "button.manual_finalize": { state: "unavailable", attributes: {} },
    },
  );
  assert.match(html, /Confirmar y guardar carga/);
  assert.match(html, /disabled/);
  assert.match(html, /Esperando señales de carga en OFF/);
});

test("keeps the completed scene while a physically disconnected session awaits consolidation", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged", history: "sensor.history" } },
    {
      "sensor.status": { state: "pending_finalization", attributes: {} },
      "binary_sensor.plugged": { state: "off", attributes: {} },
      "sensor.history": { state: "1", attributes: {
        current_session: { status: "pending_finalization", finalization_reason: "cable_disconnected", ended_at: new Date().toISOString() },
        latest_session: { status: "completed", completed_at: "2026-12-01T10:00:00Z" },
        sessions: [],
      } },
    },
  );
  assert.match(html, /class="vehicle-stage state-completed"/);
  assert.match(html, /carga_completa_ochentera_charged_solid\.gif/);
});

test("shows stop-connected rather than completed while finalization is pending and the cable remains connected", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged", history: "sensor.history" } },
    {
      "sensor.status": { state: "pending_finalization", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
      "sensor.history": { state: "1", attributes: {
        current_session: { status: "pending_finalization", finalization_reason: "charger_stopped", ended_at: new Date().toISOString() },
        sessions: [],
      } },
    },
  );
  assert.match(html, /class="vehicle-stage state-stop-connected"/);
  assert.match(html, /cargador_error_ochentero_stop_arcade\.gif/);
});

test("shows the dedicated pause scene for a paused session, not the completed scene", () => {
  const html = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged", history: "sensor.history" } },
    {
      "sensor.status": { state: "pending_finalization", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
      "sensor.history": { state: "1", attributes: {
        current_session: { status: "paused" },
        sessions: [],
      } },
    },
  );
  assert.match(html, /class="vehicle-stage state-pause"/);
  assert.match(html, /cargador_error_ochentero_pause_arcade\.gif/);
  assert.doesNotMatch(html, /carga_completa_ochentera_charged_solid\.gif/);
});

test("returns to the physical connected or idle scene after the session is consolidated", () => {
  const disconnected = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged", history: "sensor.history" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "binary_sensor.plugged": { state: "off", attributes: {} },
      "sensor.history": { state: "1", attributes: {
        latest_session: { status: "completed", completed_at: new Date().toISOString() },
        sessions: [],
      } },
    },
  );
  assert.match(disconnected, /class="vehicle-stage state-disconnected"/);
  assert.match(disconnected, /\/pixel-art\/idle\.gif/);
  assert.doesNotMatch(disconnected, /carga_completa_ochentera_charged_solid\.gif/);

  const connected = createCard(
    { entities: { status: "sensor.status", plugged: "binary_sensor.plugged", history: "sensor.history" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "binary_sensor.plugged": { state: "on", attributes: {} },
      "sensor.history": { state: "1", attributes: {
        latest_session: { status: "completed", completed_at: new Date().toISOString() },
        sessions: [],
      } },
    },
  );
  assert.match(connected, /class="vehicle-stage state-connected"/);
  assert.match(connected, /cargador_esperando_ochentero_waiting_doc_v2\.gif/);
  assert.doesNotMatch(connected, /carga_completa_ochentera_charged_solid\.gif/);
});

test("maps the ten approved state GIFs exactly", () => {
  const cases = [
    ["charging", { status: "charging" }, "coche_carga_fondo_transparente.gif"],
    ["idle", { status: "idle" }, "idle.gif"],
    ["unavailable", { status: "unavailable" }, "unavailable.gif"],
    ["not_configured", {}, "not_configured.gif"],
    ["connected", { status: "idle", plugged: "on" }, "cargador_esperando_ochentero_waiting_doc_v2.gif"],
    ["pause", { status: "pending_finalization", plugged: "on", current: { status: "paused" } }, "cargador_error_ochentero_pause_arcade.gif"],
    ["stop-connected", { status: "pending_finalization", plugged: "on", current: { status: "pending_finalization" } }, "cargador_error_ochentero_stop_arcade.gif"],
    ["completed", { status: "pending_finalization", plugged: "off", current: { status: "pending_finalization" } }, "carga_completa_ochentera_charged_solid.gif"],
    ["needs_attention", { status: "charging", plugged: "off" }, "alerta_anomalia_ochentera.gif"],
    ["Error", { status: "needs_attention" }, "cargador_error_ochentero.gif"],
  ];
  for (const [name, values, asset] of cases) {
    const entities = values.status === undefined ? {} : { status: "sensor.status" };
    const states = values.status === undefined ? {} : { "sensor.status": { state: values.status, attributes: {} } };
    if (values.plugged) {
      entities.plugged = "binary_sensor.plugged";
      states["binary_sensor.plugged"] = { state: values.plugged, attributes: {} };
    }
    if (values.current) {
      entities.history = "sensor.history";
      states["sensor.history"] = { state: "1", attributes: { current_session: values.current } };
    }
    const html = createCard({ entities }, states);
    assert.ok(html.includes("/ev_charge_tracker/pixel-art/" + asset), name + " should use " + asset);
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

test("shows configured target SOC in the main vehicle overview", () => {
  const html = createCard(
    { entities: { current_soc: "sensor.soc", soc_target: "sensor.soc_target" } },
    {
      "sensor.soc": { state: "41.5", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.soc_target": { state: "80", attributes: { unit_of_measurement: "%" } },
    },
  );
  assert.match(html, /BATERÍA ACTUAL/);
  assert.match(html, /class="[^"]*\btarget-soc\b[^"]*"/);
  assert.match(html, /OBJETIVO DE CARGA/);
  assert.match(html, /<strong[^>]*>80%<\/strong>/);
});

test("accepts an input_number helper configured as target SOC", () => {
  const html = createCard(
    { entities: { current_soc: "sensor.soc", soc_target: "input_number.soc_target" } },
    {
      "sensor.soc": { state: "41.5", last_updated: new Date().toISOString(), attributes: {} },
      "input_number.soc_target": { state: "80", attributes: { min: 0, max: 100, step: 1 } },
    },
  );
  assert.match(html, /OBJETIVO DE CARGA/);
  assert.match(html, /<strong[^>]*>80%<\/strong>/);
});

test("estimates remaining time to target SOC from battery capacity and live charging power", () => {
  const now = new Date().toISOString();
  const html = createCard(
    {      battery_capacity_kwh: 81.9,
      entities: {
        status: "sensor.status", history: "sensor.history", soc_start: "sensor.soc_start",
        current_soc: "sensor.soc", soc_target: "sensor.soc_target", power: "sensor.power",
      },
    },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "sensor.history": { state: "1", attributes: { current_session: { status: "charging" } } },
      "sensor.soc_start": { state: "20", attributes: {} },
      "sensor.soc": { state: "40", last_updated: now, attributes: { unit_of_measurement: "%" } },
      "sensor.soc_target": { state: "80", attributes: { unit_of_measurement: "%" } },
      "sensor.power": { state: "11000", attributes: { unit_of_measurement: "W" } },
    },
  );
  // 40% of an 81.9 kWh battery at 11 kW and 90% efficiency: 199 minutes.
  assert.match(html, /3 h 19 min restantes/);
  assert.match(html, /live-countdown/);
  assert.doesNotMatch(html, /Inicio 20% · Actual 40%/);
});

test("shows paused instead of a countdown when a session is not actively charging", () => {
  const html = createCard(
    {
      battery_capacity_kwh: 81.9,
      entities: { status: "sensor.status", history: "sensor.history", current_soc: "sensor.soc", soc_target: "sensor.target", power: "sensor.power" },
    },
    {
      "sensor.status": { state: "pending_finalization", attributes: {} },
      "sensor.history": { state: "1", attributes: { current_session: { status: "paused" } } },
      "sensor.soc": { state: "40", last_updated: new Date().toISOString(), attributes: {} },
      "sensor.target": { state: "80", attributes: {} },
      "sensor.power": { state: "0", attributes: { unit_of_measurement: "W" } },
    },
  );
  assert.match(html, />En pausa</);
  assert.match(html, /Sesión pausada/);
  assert.match(html, /EN PAUSA/);
  assert.doesNotMatch(html, /EN CURSO/);
  assert.match(html, /\.metrics\{grid-template-columns:repeat\(3,minmax\(0,1fr\)\)/);
  assert.doesNotMatch(html, /\.metrics\{grid-template-columns:repeat\(4,minmax\(0,1fr\)\)/);
  assert.doesNotMatch(html, /restantes/);
});

test("keeps completed-session target progress without an active countdown", () => {
  const html = createCard(
    { entities: { status: "sensor.status", history: "sensor.history", soc_start: "sensor.start", soc_end: "sensor.end", soc_target: "sensor.target" } },
    {
      "sensor.status": { state: "completed", attributes: {} },
      "sensor.history": { state: "1", attributes: { latest_session: { status: "completed" }, sessions: [] } },
      "sensor.start": { state: "20", attributes: {} },
      "sensor.end": { state: "60", attributes: {} },
      "sensor.target": { state: "80", attributes: {} },
    },
  );
  assert.match(html, /Progreso registrado: 67%/);
  assert.doesNotMatch(html, /restantes|Calculando tiempo restante/);
});

test("exposes an optional power sensor in the configuration editor", () => {
  assert.match(source, /\["power","Potencia instantánea de carga \(W o kW\)"\]/);
  assert.match(source, /picker\.dataset\.key === "power"\) picker\.includeDomains = \["sensor"\]/);
});

test("does not display a target SOC reference that is not present in Home Assistant states", () => {
  const html = createCard(
    { entities: { current_soc: "sensor.soc", soc_target: "sensor.missing_target" } },
    { "sensor.soc": { state: "41.5", last_updated: new Date().toISOString(), attributes: {} } },
  );
  assert.doesNotMatch(html, /OBJETIVO DE CARGA/);
  assert.doesNotMatch(html, /class="[^"]*\btarget-soc\b[^"]*"/);
});

test("configuration editor allows sensor and adjustable SOC helper entities", () => {
  assert.ok(source.includes('picker.includeDomains = ["sensor", "input_number", "number"]'));
  assert.ok(source.includes('key === "soc_target" && value &&'));
  assert.ok(source.includes('input_number'));
});

test("does not display an invalid target SOC value", () => {
  const html = createCard(
    { entities: { current_soc: "sensor.soc", soc_target: "sensor.soc_target" } },
    {
      "sensor.soc": { state: "41.5", last_updated: new Date().toISOString(), attributes: {} },
      "sensor.soc_target": { state: "unknown", attributes: { unit_of_measurement: "%" } },
    },
  );
  assert.match(html, /class="[^"]*\btarget-soc\b[^"]*"/);
  assert.match(html, /OBJETIVO DE CARGA/);
  assert.match(html, /<strong[^>]*>—<\/strong>/);
});

test("labels a calculated fixed-price cost as applied, not measured", () => {
  const html = createCard(
    { entities: { status: "sensor.status", cost: "sensor.cost" } },
    {
      "sensor.status": { state: "completed", attributes: {} },
      "sensor.cost": { state: "3.25", attributes: { cost_status: "complete", known_cost: 3.25, tariff_estimated: false } },
    },
  );
  assert.match(html, /Provisional/);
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
  assert.ok(html.includes("0,123 €/kWh"));
  assert.match(html, /Valle/);
  assert.doesNotMatch(html, /Detalle de tarifa/);
});

test("shows estimated tariff allocation and missing tariff data distinctly", () => {
  const estimated = createCard(
    { entities: { cost: "sensor.cost" } },
    { "sensor.cost": { state: "2.5", attributes: { tariff_estimated: true } } },
  );
  const missing = createCard({ entities: {} });
  assert.match(estimated, /Estimado/);
  assert.match(missing, /Tarifa no disponible/);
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

test("clamps the initial history page to at most 50 records", () => {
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
  assert.equal((html.match(/<div class="row">/g)||[]).length,50);
  assert.match(html,/Mostrar más · 50 de 60/);
});

test("linked cards are profile-owned and the editor exposes only visual settings", () => {
  assert.match(source, /function chargeTrackApplyProfile/);
  assert.match(source, /profile_manual_override: false/);
  assert.match(source, /entities: \{ \.\.\.\(profile\.entities \|\| \{\}\) \}/);
  assert.match(source, /get\("manualToggle"\)\.classList\.toggle\("hidden", linked\)/);
  assert.match(source, /if \(this\._config\.profile_entry_id\) return;/);
  assert.match(source, /historyProfileId && sessionId \? `<label class="session-location-control">/);
  assert.doesNotMatch(source, /api\/ev_charge_tracker\/vehicle-image|vehicle-image-credit|visual_image_license/);
});


test("labels a calculated fixed-price cost as applied, not measured", () => {
  const html = createCard(
    { entities: { status: "sensor.status", cost: "sensor.cost" } },
    {
      "sensor.status": { state: "completed", attributes: {} },
      "sensor.cost": {
        state: "3.25",
        attributes: { cost_status: "complete", known_cost: 3.25, price_per_kwh: 0.22, price_source: "manual", tariff_estimated: false },
      },
    },
  );
  assert.match(html, /Precio fijo/);
  assert.ok(html.includes("0,22 €/kWh"));
  assert.doesNotMatch(html, />Medido</);
});

test("shows estimated tariff allocation and missing tariff data distinctly", () => {
  const estimated = createCard(
    { entities: { cost: "sensor.cost" } },
    { "sensor.cost": { state: "2.5", attributes: { tariff_estimated: true } } },
  );
  const missing = createCard({ entities: {} });
  assert.match(estimated, /Estimado/);
  assert.match(missing, /Tarifa no disponible/);
});

test("clamps the initial history page to at most 50 records", () => {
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
  assert.equal((html.match(/<div class="row">/g)||[]).length,50);
  assert.match(html,/Mostrar más · 50 de 60/);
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
      { started_at: "2026-11-21T10:00:00Z", energy_kwh: null, cost: null, known_cost: 1.25, cost_status: "partial", currency:"EUR" },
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

test("displays old valid SOC and odometer with explicit age instead of unavailable", () => {  const staleAt = new Date(Date.now() - 181 * 60 * 1000).toISOString();
  const html = createCard(
    { entities: { current_soc: "sensor.soc", odometer: "sensor.odo" } },
    {
      "sensor.soc": { state: "87.4", last_updated: staleAt, attributes: {} },
      "sensor.odo": { state: "12345", last_updated: staleAt, attributes: { unit_of_measurement: "km" } },
    },
  );
  assert.match(html, /Batería antigua/);
  assert.match(html, /Odómetro antiguo/);
  assert.match(html, /87,4/);
  assert.match(html, /12\.345/);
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
      "sensor.start": { state: "65.2", attributes: {} },
      "sensor.end": { state: "65.7", attributes: {} },
      "sensor.increase": { state: "0.5", attributes: {} },
      "sensor.history": { state: "1", attributes: { latest_session: { started_at: "2026-11-23T08:00:00Z", ended_at: "2026-11-23T11:00:00Z" }, sessions: [] } },
    },
  );
  assert.match(html, /session-energy/);
  assert.match(html, /24,6/);
  assert.match(html, /soc-progress/);
  assert.match(html, /65,2%/);
  assert.match(html, /65,7%/);
  // The duplicate SOC-increase metric was intentionally removed from the latest-session summary.
  assert.doesNotMatch(html, /Incremento de batería · \+0,5%/);
  assert.doesNotMatch(html, /\+0,5\s*pp/);
  assert.match(html, /Tarifa no disponible/);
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
  assert.match(html, /SOC no registrado/);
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









test("Beta 19.14 does not let legacy viewport rules collapse the responsive vehicle stage", () => {
  assert.doesNotMatch(source, /\.vehicle-stage\{height:76px\}/);
  assert.doesNotMatch(source, /\.vehicle-stage\{height:68px\}/);
  assert.ok(source.includes("height:var(--ct-stage-height,clamp(154px,38cqi,250px))"));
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


;

test("current release serves only the current pixel-art and state-scene assets", () => {
  assert.match(source, /"\/ev_charge_tracker\/pixel-art\/" \+ sceneGifNames\[sceneName\]/);
  assert.match(integrationSource, /pixel_art_path = Path\(__file__\)\.parent \/ "frontend" \/ "pixel-art"/);
  assert.doesNotMatch(integrationSource, /charger-images|state-gifs/);
  assert.ok(source.includes(`const CARD_VERSION = "${manifest.version}";`));
  assert.doesNotMatch(source, /vehicle-images|vehicle-catalog\.json|vehicleSelect/);
  assert.match(source, /Estados visuales del cargador \(10\)/);
  const sceneAssets = [
    "cargador_error_ochentero.gif",
    "coche_carga_fondo_transparente.gif",
    "cargador_esperando_ochentero_waiting_doc_v2.gif",
    "carga_completa_ochentera_charged_solid.gif"
  ];
  for (const asset of sceneAssets) assert.ok(source.includes(asset), "missing pixel-art scene " + asset);
  assert.match(source, /cargador_error_ochentero\.gif/);
  assert.match(source, /disconnected:\s*"idle\.gif"/);
  assert.match(source, /const sceneUrl = "\/ev_charge_tracker\/pixel-art\/" \+ sceneGifNames\[sceneName\]/);
  assert.doesNotMatch(source, /charger-images\/Cable_desconectado\.png/);
  assert.match(source, /state-scene-image/);
});

test("configuration legend uses enlarged GIF previews without legacy red or blue LEDs", () => {
  const legend = source.slice(source.indexOf("Estados visuales del cargador (10)"));
  for (const asset of [
    "alerta_anomalia_ochentera.gif",
    "cargador_error_ochentero.gif",
    "coche_carga_fondo_transparente.gif",
    "cargador_esperando_ochentero_waiting_doc_v2.gif",
    "cargador_error_ochentero_pause_arcade.gif",
    "cargador_error_ochentero_stop_arcade.gif",
    "carga_completa_ochentera_charged_solid.gif",
    "idle.gif",
    "unavailable.gif",
    "not_configured.gif",
  ]) {
    assert.ok(legend.includes("/ev_charge_tracker/pixel-art/" + asset), asset + " should appear in the configuration legend");
  }
  assert.doesNotMatch(legend, /\/ev_charge_tracker\/charger-images\//);
  assert.doesNotMatch(legend, /state-legend-effects/);
  assert.doesNotMatch(legend, /state-legend-led/);
  assert.match(source, /\.state-legend-visual\{position:relative;width:156px;height:110px/);
  assert.match(source, /max-width:156px/);
});

test("maps visual scene names from the resolved state and distinguishes connection anomalies", () => {
  assert.match(source, /const sceneName = visualState === "error" \? \(inconsistentConnection \? "needs_attention" : "Error"\) : visualState/);
  assert.match(source, /const sceneUrl = "\/ev_charge_tracker\/pixel-art\/" \+ sceneGifNames\[sceneName\]/);
  assert.match(source, /charging:"Cargando/);
  assert.match(source, /completed:"Carga finalizada/);
  assert.match(source, /"stop-connected":"Carga detenida/);
});

test("Beta 19.24 uses responsive Apple-style ambient lighting without geometry-bound halos", () => {
  assert.match(source, /vehicle-stage::before/);
  assert.match(source, /vehicle-stage::after/);
  assert.match(source, /mix-blend-mode:screen/);
  assert.match(source, /state-error::before/);
  assert.match(source, /state-connected::before/);
  assert.match(source, /state-pending_finalization::before/);
  assert.match(source, /state-completed::before/);
  assert.match(source, /state-charging::after/);
  assert.match(source, /ct-ambient-sweep/);
  assert.doesNotMatch(source, /scene-charger-halo|scene-cable-halo/);
  assert.match(source, /prefers-reduced-motion:reduce/);
});
test("Beta 19.27 keeps final SOC blank during charging and pause", () => {
  for (const status of ["charging", "pending_finalization"]) {
    const html = createCard(
      { entities: {
        status: "sensor.status",
        history: "sensor.history",
        soc_start: "sensor.soc_start",
        soc_end: "sensor.soc_end",
      } },
      {
        "sensor.status": { state: status, attributes: {} },
        "sensor.history": { state: "1", attributes: {
          current_session: { started_at: new Date().toISOString(), soc_start: 64 },
        } },
        "sensor.soc_start": { state: "64", attributes: {} },
        "sensor.soc_end": { state: "65.5", attributes: {} },
      },
    );
    assert.match(html, /Batería inicial/);
    assert.match(html, /<div class="ring" style="--pct:0"><span>—<\/span><\/div>\s*<div class="soc-label">Batería actual/);
  }
  assert.match(source, /const displaySocEnd = current \? null : socEnd/);
});

test("Beta 19.26 gives the active charging status a green pulsing indicator", () => {
  const html = createCard(
    { entities: { status: "sensor.status" } },
    { "sensor.status": { state: "charging", attributes: {} } },
  );
  assert.match(html, /status active/);
  assert.match(source, /\.status\.active \.dot \{ background:#30d158/);
  assert.match(source, /ct-status-charge-pulse/);
});

test("Beta 19.28 renders the electric mist only during charging and preserves reduced-motion fallback", () => {
  const charging = createCard(
    { entities: { status: "sensor.status" } },
    { "sensor.status": { state: "charging", attributes: {} } },
  );
  const idle = createCard(
    { entities: { status: "sensor.status" } },
    { "sensor.status": { state: "idle", attributes: {} } },
  );
  assert.match(charging, /coche_carga_fondo_transparente\.gif/);
  assert.doesNotMatch(charging, /class="scene-effects"|scene-electric-mist/);
  assert.doesNotMatch(idle, /class="vehicle-stage state-charging"/);
  assert.match(source, /prefers-reduced-motion:reduce/);

});

test("Beta 19.34 uses the transparent charging GIF instead of a duplicate SVG energy overlay", () => {
  assert.match(source, /coche_carga_fondo_transparente\.gif/);
  assert.doesNotMatch(source, /<svg class="scene-effects"/);
});

test("Beta 19.24 retains the shared responsive layout profiles and reduced-motion accessibility fallback", () => {
  assert.ok(source.includes("const CHARGETRACK_LAYOUT_PROFILES = Object.freeze({"));
  for (const profile of ["phone", "narrowDesktop", "tablet", "desktop", "wide"]) {
    assert.ok(source.includes(profile + ": Object.freeze({"), "missing layout profile " + profile);
  }
  assert.ok(source.includes("container-type:inline-size"), "the card stage must size itself from its container");
  assert.match(source, /@media\(prefers-reduced-motion:reduce\)/);
});

test("keeps all ten approved pixel-art GIFs in the configuration legend", () => {
  const legend = source.slice(source.indexOf("Estados visuales del cargador (10)"));
  for (const asset of [
    "alerta_anomalia_ochentera.gif",
    "cargador_esperando_ochentero_waiting_doc_v2.gif",
    "coche_carga_fondo_transparente.gif",
    "cargador_error_ochentero_pause_arcade.gif",
    "cargador_error_ochentero_stop_arcade.gif",
    "carga_completa_ochentera_charged_solid.gif",
    "cargador_error_ochentero.gif",
    "idle.gif",
    "unavailable.gif",
    "not_configured.gif",
  ]) {
    assert.ok(legend.includes("/ev_charge_tracker/pixel-art/" + asset), "missing pixel-art legend GIF " + asset);
    assert.equal(legend.split("/ev_charge_tracker/pixel-art/" + asset).length - 1, 1, asset + " must represent exactly one legend state");
  }
  assert.equal(legend.includes("/ev_charge_tracker/charger-images/"), false);
});

test("pending finalization suppresses stale positive charger power", () => {
  const html = createCard({
    entities: { status: "sensor.status", power: "sensor.power", history: "sensor.history" },
  }, {
    "sensor.status": { state: "pending_finalization", attributes: {} },
    "sensor.power": { state: "2.4", attributes: { unit_of_measurement: "kW" } },
    "sensor.history": { state: "1", attributes: {
      current_session: { status: "pending_finalization", ended_at: new Date().toISOString() },
    } },
  });
  assert.match(html, /session-power-reading"><strong>0,00 <small>kW<\/small>/);
});

test("a paused public session remains visibly paused while its cable is connected", () => {
  const html = createCard({ entities: { status: "sensor.status", plugged: "binary_sensor.plugged", history: "sensor.history" } }, {
    "sensor.status": { state: "paused", attributes: {} },
    "binary_sensor.plugged": { state: "off", attributes: {} },
    "sensor.history": { state: "paused", attributes: {
      current_session: { status: "paused", location_type: "public", charging_type: "ac", public_vehicle_cable_connected: true, public_live_power_kw: 0 },
    } },
  });
  assert.match(html, /Sesión pausada/);
  assert.match(html, /status pause/);
  assert.doesNotMatch(html, /Listo para cargar · Cable conectado/);
});

test("waiting with a connected cable uses a blue neutral indicator and ready caption", () => {
  const html = createCard({ entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } }, {
    "sensor.status": { state: "idle", attributes: {} },
    "binary_sensor.plugged": { state: "on", attributes: {} },
  });
  assert.match(html, /Listo para cargar · Cable conectado/);
  assert.match(html, /status connected/);
  assert.match(source, /\.status\.connected \.dot/);
});

test("charging view exposes target SOC and a progress indicator", () => {
  const html = createCard({ entities: { status: "sensor.status", current_soc: "sensor.soc", soc_start: "sensor.start", soc_target: "sensor.target" } }, {
    "sensor.status": { state: "charging", attributes: {} },
    "sensor.soc": { state: "55", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
    "sensor.start": { state: "40", attributes: {} },
    "sensor.target": { state: "80", attributes: { unit_of_measurement: "%" } },
  });
  assert.match(html, /OBJETIVO DE CARGA/);
  assert.match(html, /class="soc-progress-target">80%/);
  assert.match(html, /soc-progress-fill/);
});

test("energy and cost charts include Y-axis labels and history summary has no unlabeled sparkline", () => {
  const html = createCard({ entities: { status: "sensor.status", history: "sensor.history" } }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "ready", attributes: { sessions: [
      { energy_kwh: 12, cost: 2.4, currency:"EUR", started_at: "2026-12-01T10:00:00Z", status: "completed" },
      { energy_kwh: 8, cost: 1.6, currency:"EUR", started_at: "2026-12-02T10:00:00Z", status: "completed" },
    ] } },
  });
  assert.match(html, /chart-y-axis/);
  assert.doesNotMatch(html, /class="history-sparkline"/);
});

test("ready state is physically accurate after a completed session and uses neutral blue", () => {
  const html = createCard({ entities: { status: "sensor.status", plugged: "binary_sensor.plugged", history: "sensor.history" } }, {
    "sensor.status": { state: "completed", attributes: {} },
    "binary_sensor.plugged": { state: "on", attributes: {} },
    "sensor.history": { state: "ready", attributes: { latest_session: { status: "completed", ended_at: "2026-12-08T10:00:00Z" } } },
  });
  assert.match(html, /status connected/);
  assert.match(html, /Listo para cargar · Cable conectado/);
  assert.match(html, /class="vehicle-stage state-connected"/);  assert.match(html, /cargador_esperando_ochentero_waiting_doc_v2\.gif/);
  assert.doesNotMatch(html, /status active/);
});

test("battery progress uses the real 0–100 scale when the vehicle exceeds its target", () => {
  const html = createCard({ entities: { status: "sensor.status", current_soc: "sensor.soc", soc_start: "sensor.start", soc_target: "sensor.target" } }, {
    "sensor.status": { state: "charging", attributes: {} },
    "sensor.soc": { state: "82", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
    "sensor.start": { state: "40", attributes: {} },
    "sensor.target": { state: "80", last_reported: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
  });
  assert.match(html, /soc-progress-fill" style="width:82%/);
  assert.match(html, /soc-progress-marker" style="--ct-soc-target:80%/);
  assert.match(html, /Objetivo alcanzado/);
  assert.match(html, /Objetivo alcanzado/);
});

test("target SOC progress is hidden when current SOC is stale", () => {
  const staleAt = new Date(Date.now() - 181 * 60 * 1000).toISOString();
  const html = createCard({ entities: { status: "sensor.status", current_soc: "sensor.soc", soc_start: "sensor.start", soc_target: "sensor.target" } }, {
    "sensor.status": { state: "charging", attributes: {} },
    "sensor.soc": { state: "55", last_updated: staleAt, attributes: { unit_of_measurement: "%" } },
    "sensor.start": { state: "40", attributes: {} },
    "sensor.target": { state: "80", attributes: { unit_of_measurement: "%" } },
  });
  assert.match(html, /Progreso hacia el objetivo no disponible/);
  assert.match(html, /soc-progress-fill" style="width:0%/);
});

test("three session metrics use three desktop columns and reflow to two narrow columns", () => {
  const html = createCard({ entities: { status: "sensor.status" } }, {
    "sensor.status": { state: "idle", attributes: {} },
  });
  assert.match(html, /\.metrics\s*\{[^}]*grid-template-columns:repeat\(3,minmax\(0,1fr\)\)/);
  assert.doesNotMatch(html, /\.metrics\s*\{[^}]*grid-template-columns:repeat\(4,minmax\(0,1fr\)\)/);
  assert.match(html, /@media\(max-width:900px\)\{.metrics\{grid-template-columns:repeat\(2,minmax\(0,1fr\)\)\}/);
});

test("EUR tariff and historical cost labels use the euro symbol and euro per kWh", () => {
  const html = createCard({ entities: { status: "sensor.status", history: "sensor.history", cost: "sensor.cost" } }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.cost": { state: "0.12", attributes: { currency: "EUR", price_per_kwh: 0.12 } },
    "sensor.history": { state: "1", attributes: { sessions: [
      { energy_kwh: 10, cost: 1.2, currency: "EUR", cost_status: "complete", started_at: "2026-12-01T10:00:00Z" },
    ] } },
  });
  assert.match(html, /€/);
  assert.match(html, /€/);
  assert.doesNotMatch(html, /EUR\/kWh/);
});

test("completed session summary hides redundant battery-side energy estimates", () => {
  const html = createCard({ battery_capacity_kwh: 80, entities: {
    status: "sensor.status", energy: "sensor.energy", current_soc: "sensor.soc",
    soc_start: "sensor.start", history: "sensor.history",
  } }, {
    "sensor.status": { state: "completed", attributes: {} },
    "sensor.energy": { state: "14", attributes: { unit_of_measurement: "kWh" } },
    "sensor.soc": { state: "55", attributes: { unit_of_measurement: "%" } },
    "sensor.start": { state: "40", attributes: {} },
    "sensor.history": { state: "1", attributes: { latest_session: {
      started_at: "2026-12-08T10:00:00Z", ended_at: "2026-12-08T10:13:00Z", soc_start: 40, soc_end: 55,
    } } },
  });
  assert.match(html, /Inicio/);
  assert.match(html, /Fin/);
  assert.doesNotMatch(html, /Energía estimada en batería|Energía entregada por cargador|Diferencia estimada|No representa una medición de eficiencia/);
});

test("battery-side energy comparison is not rendered in session summaries", () => {
  const html = createCard({ entities: { status: "sensor.status", energy: "sensor.energy", soc_start: "sensor.start", soc_end: "sensor.end" } }, {
    "sensor.status": { state: "completed", attributes: {} },
    "sensor.energy": { state: "14", attributes: { unit_of_measurement: "kWh" } },
    "sensor.start": { state: "40", attributes: {} },
    "sensor.end": { state: "55", attributes: {} },
  });
  assert.doesNotMatch(html, /Batería: .*kWh estimados/);
  // Battery capacity is configured in the integration profile, not duplicated
  // as an optional card-level field.
  assert.match(source, /battery_reference_capacity_kwh: profile\.battery_reference_capacity_kwh \?\? 0/);
  assert.doesNotMatch(source, /Capacidad útil de batería \(kWh\) · Opcional/);
});

test("waiting without a connected cable is neutral rather than green", () => {
  const html = createCard({ entities: { status: "sensor.status", plugged: "binary_sensor.plugged" } }, {
    "sensor.status": { state: "idle", attributes: {} },
    "binary_sensor.plugged": { state: "off", attributes: {} },
  });
  assert.match(html, /class="status idle"/);
  assert.match(source, /\.status\.idle \.dot\{background:#8b929b\}/);
});

test("cost chart labels EUR as the euro symbol", () => {
  const html = createCard({ entities: { status: "sensor.status", history: "sensor.history", cost: "sensor.cost" } }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.cost": { state: "0.12", attributes: { currency: "EUR" } },
    "sensor.history": { state: "1", attributes: { sessions: [
      { energy_kwh: 10, cost: 1.2, currency: "EUR", started_at: "2026-12-01T10:00:00Z" },
    ] } },
  });
  assert.match(html, /Coste por carga <span class="chart-subtitle">€ · últimas 1/);
  assert.doesNotMatch(html, /Coste por carga <span class="chart-subtitle">EUR/);
});


test("physical cable disconnection overrides completed badge text and color", () => {
  const html = createCard({ entities: { status: "sensor.status", plugged: "binary_sensor.plugged", history: "sensor.history" } }, {
    "sensor.status": { state: "completed", attributes: {} },
    "binary_sensor.plugged": { state: "off", attributes: {} },
    "sensor.history": { state: "ready", attributes: { latest_session: { status: "completed", ended_at: "2026-12-08T10:00:00Z" } } },
  });
  assert.match(html, /class="status disconnected"/);
  assert.match(html, /Cable desconectado/);
  assert.doesNotMatch(html, /class="status completed"/);
});

test("completed-session target progress uses its final SOC, not the vehicle's later live SOC", () => {
  const html = createCard({ entities: {
    status: "sensor.status", current_soc: "sensor.soc", soc_start: "sensor.start",
    soc_end: "sensor.end", soc_target: "sensor.target", history: "sensor.history",
  } }, {
    "sensor.status": { state: "completed", attributes: {} },
    "sensor.soc": { state: "95", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
    "sensor.start": { state: "40", attributes: {} },
    "sensor.end": { state: "75", attributes: {} },
    "sensor.target": { state: "80", attributes: { unit_of_measurement: "%" } },
    "sensor.history": { state: "ready", attributes: { latest_session: { status: "completed" } } },
  });
  assert.match(html, /Progreso registrado: 88%/);
  assert.match(html, /class="soc-progress-target">80%/);
  assert.match(html, /soc-progress-fill" style="width:75%/);
  assert.match(html, /soc-progress-marker" style="--ct-soc-target:80%/);
  assert.doesNotMatch(html, /Actual 95%/);
});

test("battery health settings are managed once by the integration profile, not duplicated in the card editor", () => {
  assert.match(source, /battery_reference_capacity_kwh: profile\.battery_reference_capacity_kwh \?\? 0/);
  assert.match(source, /battery_charging_efficiency: profile\.battery_charging_efficiency \?\? 0\.90/);
  assert.doesNotMatch(source, /id=['"]battery_capacity_kwh['"]/);
  assert.doesNotMatch(source, /id=['"]charging_efficiency['"]/);
  assert.match(source, /La capacidad nominal y la eficiencia de carga se configuran una sola vez en ChargeTrack/);
});

test("charging scene uses the new transparent car-and-charger animation", () => {
  assert.match(source, /coche_carga_fondo_transparente\.gif/);
  assert.doesNotMatch(source, /cargador_cargando_ochentero\.gif/);
  assert.doesNotMatch(source, /<svg class="scene-effects"/);
});


test("target SOC accepts an adjustable input_number helper and renders target progress", () => {
  const html = createCard({ entities: { status: "sensor.status", current_soc: "sensor.soc", soc_start: "sensor.start", soc_target: "input_number.soc_objetivo" } }, {
    "sensor.status": { state: "charging", attributes: {} },
    "sensor.soc": { state: "55", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
    "sensor.start": { state: "20", attributes: {} },
    "input_number.soc_objetivo": { state: "90", attributes: { min: 0, max: 100 } },
  });
  assert.match(html, /OBJETIVO DE CARGA/);
  assert.match(html, /class="soc-progress-target">90%/);
  assert.match(html, /Calculando tiempo restante…/);
  assert.match(html, /class="soc-progress-target">90%/);
});

test("manual SOC target from the selected profile drives the live progress and endpoint label", () => {
  const html = createCard({ entities: { status: "sensor.status", current_soc: "sensor.soc", soc_start: "sensor.start", soc_target_manual: 85 } }, {
    "sensor.status": { state: "charging", attributes: {} },
    "sensor.soc": { state: "63", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
    "sensor.start": { state: "30", attributes: {} },
  });
  assert.match(html, /class="soc-progress-target">85%/);
  assert.match(html, /soc-progress-fill" style="width:63%/);
  assert.match(html, /soc-progress-marker" style="--ct-soc-target:85%/);
  assert.match(html, /Calculando tiempo restante…/);
});

test("history rows show SOC delta and identify the progress bar as battery increase", () => {
  const html = createCard({ display_mode: "complete", entities: { status: "sensor.status", history: "sensor.history" } }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "ready", attributes: { sessions: [
      { energy_kwh: 73.15, cost: 16.09, soc_start: 20, soc_end: 91.6, started_at: "2026-12-09T20:38:00Z", status: "completed" },
    ] } },
  });
  assert.match(html, /20,0% → 91,6%/);
  assert.doesNotMatch(html, /20,0% → 91,6% · \+71,6 puntos/);
  assert.match(html, /Incremento de batería · \+71,6%/);
  assert.match(html, /aria-label="Incremento de batería 71,6%"/);
});

test("energy and cost charts use five Y-axis ticks and angled compact date labels", () => {
  const html = createCard({ entities: { status: "sensor.status", history: "sensor.history" } }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "ready", attributes: { sessions: [
      { energy_kwh: 12, cost: 2.4, currency:"EUR", started_at: "2026-12-01T10:00:00Z", status: "completed" },
      { energy_kwh: 8, cost: 1.6, currency:"EUR", started_at: "2026-12-02T10:00:00Z", status: "completed" },
    ] } },
  });
  assert.equal((html.match(/class="chart-y-axis"/g) || []).length, 2);
  assert.ok(source.includes("maxEnergy*0.75"));
  assert.ok(source.includes("maxCost*0.25"));
  assert.ok(source.includes("rotate(-40deg)"));
  assert.equal((html.match(/class="chart-trendline"/g) || []).length, 2);
  assert.match(html, /viewBox="0 0 100 94"/);
  assert.match(source, /const y = value => 94 - \(Math\.max\(0, Math\.min\(chartMax, value\)\) \/ chartMax \* 88\)/);
  assert.match(source, /La línea discontinua muestra la tendencia lineal/);
});


test("Beta 19.32 adds a configurable autonomy history period with seven supported ranges", () => {
  for (const [value, label] of [["30d","30 días"],["3m","3 meses"],["9m","9 meses"],["1y","1 año"],["2y","2 años"],["3y","3 años"],["all","Todo el histórico"]]) {
    assert.ok(source.includes("value='" + value + "'"), "missing period " + value);
    assert.ok(source.includes(label), "missing label " + label);
  }
  assert.match(source, /range_history_period/);
  assert.match(source, /_loadRangeHistory/);
  assert.ok(source.includes("recorder/statistics_during_period"));
});

test("Beta 19.32 charts only available autonomy statistics and retains charging session markers", () => {
  assert.match(source, /Autonomía restante indicada/);
  assert.match(source, /Autonomía en condiciones favorables al 100 %/);
  assert.match(source, /range_cltc_estimated/);
  assert.match(source, /started_at/);
  assert.match(source, /Las curvas aparecerán cuando Home Assistant disponga de estadísticas de largo plazo/);
});

test("Beta 19.33 keeps only the two external autonomy sources in manual card configuration", () => {
  assert.match(source, /\["range","Autonomía indicada"\]/);
  assert.match(source, /\["range_cltc","Autonomía CLTC \(opcional\)"\]/);
  assert.doesNotMatch(source, /\["range_estimated","Autonomía real estimada/);
  assert.doesNotMatch(source, /\["range_cltc_estimated","Autonomía real estimada CLTC/);
  assert.match(source, /range_estimated/);
  assert.match(source, /range_cltc_estimated/);
});


test("Beta 19.32 autonomy chart renders readable date and distance axes with series-specific colors", () => {
  assert.match(source, /toLocaleDateString\(this\._hass\?\.locale\?\.language/);
  assert.match(source, /Proyección indicada al 100 %/);
  assert.match(source, /#FF9800/);
  assert.match(source, /#4CAF50/);
  assert.match(source, /viewBox="0 0 710 216"/);
  assert.match(source, /stroke="var\(--divider-color\)"/);
  assert.match(source, /km/);
});

test("Beta 19.32 autonomy history ignores stale requests after the selected period changes", () => {
  assert.match(source, /this\._rangeHistoryLoading !== key/);
  assert.match(source, /Consultando el histórico de Home Assistant/);
});


test("Beta 19.32 retries failed autonomy history requests and rerenders the error state", () => {
  assert.match(source, /this\._rangeHistoryError = true;[\s\S]*?this\._rangeHistoryLoading = null;[\s\S]*?this\._render\(\)/);
  assert.match(source, /_rangeHistoryRetryTimer/);
  assert.match(source, /}, 30000\)/);
  assert.match(source, /this\._rangeHistoryKey = null/);
});

test("Beta 19.32 queries autonomy statistics independently so missing external statistics do not block other curves", () => {
  assert.match(source, /Promise\.allSettled\(ids\.map/);
  assert.match(source, /statistic_ids: \[statisticId\]/);
  assert.match(source, /Object\.fromEntries\(available\.map/);
});

test("Beta 19.32 does not request autonomy history in compact display mode", () => {
  assert.match(source, /displayMode !== "compact" && showRangeHistory && e\.range/);
});

test("Beta 19.32 distinguishes remaining autonomy from full-battery projections", () => {
  assert.match(source, /Autonomía restante indicada/);
  assert.match(source, /Proyección indicada al 100 %/);
  assert.match(source, /Autonomía restante en condiciones favorables/);
  assert.match(source, /Autonomía en condiciones favorables al 100 %/);
  assert.match(source, /Autonomía indicada/);
  assert.match(source, /Proyección indicada al 100 %/);
  assert.match(source, /Qué muestra cada línea/);
  assert.match(source, /Marcas verticales/);
});


test("Beta 19.33 places the target immediately above the session progress bar and removes the duplicate top metric", () => {
  assert.match(source, /progress-target-heading/);
  assert.match(source, /OBJETIVO DE CARGA/);
  assert.doesNotMatch(source, /Aumento batería/);
  assert.match(source, /Incremento de batería · \+/);
});

test("Beta 19.33 exposes an autonomy chart visibility option and defaults it on when the indicated range sensor is configured", () => {
  assert.match(source, /show_range_history/);
  assert.match(source, /this\.config\.show_range_history !== false/);
  assert.match(source, /showRangeHistory && e\.range/);
  assert.match(source, /Mostrar gráfica de evolución de autonomía/);
});

test("Beta 19.33 uses high-contrast independent trendline colors for energy and cost", () => {
  assert.match(source, /trendlineMarkup\(chartRows, reportedEnergy, maxEnergy, "#0a84ff"\)/);
  assert.match(source, /trendlineMarkup\(costRows, historyCost, maxCost, "#30d158"\)/);
  assert.match(source, /stroke-width:2\.8/);
});


test("Beta 19.34 autonomy chart shows the live vehicle range independently of historical statistics", () => {
  assert.match(source, /Autonomía actual indicada por el vehículo/);
  assert.match(source, /_rangeChartMarkup\(e, rangePeriod, history, validRange \? rangeValue : null, rangeUnit\)/);
  assert.match(source, /currentRange === null \? "—"/);
});

test("Beta 19.34 autonomy chart exposes accessible pointer and touch tooltips with same-timestamp series", () => {
  assert.match(source, /class="range-data-point"/);
  assert.match(source, /tabindex="0" role="button"/);
  assert.match(source, /pointerdown/);
  assert.match(source, /pointermove/);
  assert.match(source, /focusin/);
  assert.match(source, /_bindHistoricalChartInteractions\("\.range-history-chart", "\.range-data-point", false\)/);
  assert.match(source, /range-chart-tooltip/);
});

test("historical chart tooltips rebind after incremental renders and stay outside the clipped plot", () => {
  const interactionStart = source.indexOf("  _bindHistoricalChartInteractions(chartSelector");
  const interactionEnd = source.indexOf("  _createFallbackVehicle(", interactionStart);
  const interaction = source.slice(interactionStart, interactionEnd);
  assert.match(interaction, /!this\._renderListeners && svg\.dataset\.interactionsBound/);
  assert.match(interaction, /svg\.querySelectorAll\(pointSelector\)/);
  assert.ok(interaction.indexOf('tooltip.classList.add("visible")') < interaction.indexOf("const tooltipWidth=tooltip.offsetWidth"));
  assert.match(interaction, /viewport\.clientWidth-tooltipWidth/);
  assert.match(interaction, /chart\.clientHeight-tooltipHeight/);
  assert.match(interaction, /_historicalChartSelections\.set\(svg,group.time\)/);
});

test("Beta 19.34 autonomy explanation only describes series that are configured and available", () => {
  assert.match(source, /Qué muestra cada línea/);
  assert.match(source, /rows\.some\(row=>row\.key==="range_cltc"\)/);
  assert.match(source, /rows\.some\(row=>row\.key==="range_cltc_estimated"\)/);
  assert.doesNotMatch(source, /Azul y verde: autonomía restante/);
});

test("Beta 19.34 removes duplicate vehicle subtitle and repeated status under the scene", () => {
  assert.match(source, /vehicleLabel !== title \|\| vehicleDetails/);
  assert.doesNotMatch(source, /<span class="charger-caption">/);
});

test("completed session summaries omit redundant battery-side energy comparison", () => {
  assert.doesNotMatch(source, /Energía estimada en batería/);
  assert.doesNotMatch(source, /Energía entregada por cargador/);
  assert.doesNotMatch(source, /Diferencia estimada/);
  assert.doesNotMatch(source, /No representa una medición de eficiencia/);
  assert.doesNotMatch(source, /battery-energy-comparison/);
});

test("Beta 19.34 historical sessions use concise wording when SOC is unavailable", () => {
  assert.match(source, /SOC no registrado/);
  assert.match(source, /Incremento no calculable/);
});
test("keeps chart explanations optional in accessible information disclosures", () => {
  assert.match(source, /<details class="chart-info" data-info-key=/);
  assert.match(source, /_chartInfo\("range-history","Información sobre la gráfica de autonomía"/);
  assert.match(source, /_chartInfo\("energy-per-charge","Información sobre energía por carga"/);
  assert.match(source, /_chartInfo\("cost-per-charge","Información sobre coste por carga"/);
  assert.match(source, /class="chart-info-popup"/);
  assert.match(source, /Qué muestra cada línea/);
  assert.match(source, /Energía de cada sesión: contador validado o ticket/);
  assert.match(source, /Los costes parciales se muestran atenuados/);
  assert.ok(source.includes(".chart-info[open]>summary"));
  assert.doesNotMatch(source, /class="range-chart-help"/);
});

test("preserves the active animated state GIF across Home Assistant telemetry rerenders", () => {
  assert.match(source, /previousStateSceneImage[\s\S]*?querySelector\("\.state-scene-image"\)/);
  assert.match(source, /previousStateSceneImageSrc[\s\S]*?this\._applyCardMarkup/);
  assert.match(source, /stateSceneImage\.replaceWith\(previousStateSceneImage\)/);
  assert.match(source, /previousStateSceneImageSrc === \(stateSceneImage\.getAttribute\?\.\("src"\) \|\| stateSceneImage\.src\)/);
});

test("skips card rerenders for unrelated Home Assistant entity updates", () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() {
      this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null };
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
  card.setConfig({ entities: { status: "sensor.status" } });
  const status = { state: "idle", attributes: {} };
  card.hass = { states: { "sensor.status": status }, locale: { language: "es-ES" } };
  let renders = 0;
  card._render = () => { renders += 1; };

  card.hass = {
    states: {
      "sensor.status": status,
      "sensor.unrelated": { state: "42", attributes: {} },
    },
    locale: { language: "es-ES" },
  };
  assert.equal(renders, 0, "unrelated entity changes must not rebuild the card");

  card.hass = {
    states: { "sensor.status": { state: "charging", attributes: {} } },
    locale: { language: "es-ES" },
  };
  assert.equal(renders, 1, "a configured entity change must rebuild the card");

  card.hass = {
    states: { "sensor.status": card._lastRenderedEntityStates[0] },
    locale: { language: "es-ES" },
    themes: { darkMode: true },
  };
  assert.equal(renders, 2, "theme changes must rebuild the card");
});

test("refreshes time-dependent telemetry freshness once per minute and cleans up the timer", () => {
  assert.match(source, /socAgeMinutes <= socFreshMinutes/);
  assert.match(source, /odometerAgeMinutes <= 15/);
  assert.match(source, /targetAgeMinutes <= targetFreshMinutes/);

  const registry = new Map();
  const timers = new Map();
  const clearedTimers = [];
  let nextTimerId = 1;
  const window = {
    setInterval(callback, delay) {
      const id = nextTimerId++;
      timers.set(id, { callback, delay });
      return id;
    },
    clearInterval(id) {
      clearedTimers.push(id);
      timers.delete(id);
    },
  };
  class HTMLElement {
    attachShadow() {
      this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null };
      return this.shadowRoot;
    }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window,
  });

  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.setConfig({ entities: { current_soc: "sensor.soc" } });
  let renders = 0;
  card._render = () => { renders += 1; };
  card.isConnected = true;
  card.hass = {
    states: { "sensor.soc": { state: "50", attributes: {} } },
    locale: { language: "es-ES" },
  };

  assert.equal(timers.size, 1, "the telemetry timer must be created once");
  const [timerId, timer] = [...timers.entries()][0];
  assert.equal(timer.delay, 60000, "freshness must be refreshed every 60 seconds");

  // Further Home Assistant updates must not create duplicate minute timers.
  card.hass = {
    states: { "sensor.soc": { state: "51", attributes: {} } },
    locale: { language: "es-ES" },
  };
  assert.equal(timers.size, 1, "only one telemetry timer may be active");

  const beforeRefresh = renders;
  timer.callback();
  assert.equal(renders, beforeRefresh + 1, "the timer must execute a real card refresh");

  card.isConnected = false;
  const whileDisconnected = renders;
  timer.callback();
  assert.equal(renders, whileDisconnected, "the timer must not render a disconnected card");

  card.disconnectedCallback();
  assert.deepEqual(clearedTimers, [timerId], "disconnecting must clear the telemetry timer");
  assert.equal(timers.size, 0, "no telemetry timer may remain after disconnect");
  assert.equal(card._telemetryRefreshTimer, null, "the timer handle must be reset after cleanup");
});


test("editor automatically applies a selected or new sole profile and leaves unmatched legacy cards unlinked", async () => {
  const registry = new Map();
  class HTMLElement {}
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Editor = registry.get("ev-charge-tracker-card-editor");
  const editor = new Editor();
  const select = { value: "", innerHTML: "" };
  editor.shadowRoot = { getElementById: id => id === "profileSelect" ? select : null };
  editor._hass = { callWS: async () => ({ profiles: [{
    entry_id: "profile-1",
    entities: {
      battery_health_soh: "sensor.vehicle_soh",
      battery_health_capacity: "sensor.vehicle_capacity",
      battery_health_degradation: "sensor.vehicle_loss",
      battery_health_samples: "sensor.vehicle_samples",
      battery_health_confidence: "sensor.vehicle_confidence",
      history: "sensor.vehicle_history",
      manual_finalize: "button.vehicle_manual_finalize",
    },
  }] }) };
  editor._syncControls = () => {};
  editor._fireConfigChanged = () => {};
  await editor._loadProfiles();
  assert.equal(editor._config.profile_entry_id, "profile-1", "a single profile should be applied without manual selection");
  assert.equal(editor._config.entities.battery_health_samples, "sensor.vehicle_samples");
  assert.equal(editor._config.entities.history, "sensor.vehicle_history");
  assert.equal(editor._config.entities.manual_finalize, "button.vehicle_manual_finalize");

  editor._profilesLoaded = false;
  editor._config = { profile_manual_override: true, entities: { battery_health_samples: "sensor.custom_samples" } };
  await editor._loadProfiles(true);
  assert.equal(editor._config.entities.battery_health_samples, "sensor.custom_samples", "manual entity overrides must never be overwritten");

  // Backward compatibility: older Lovelace cards can have manual entity IDs
  // but no profile_manual_override flag. A sole profile must not replace them.
  editor._profilesLoaded = false;
  editor._config = {
    entities: {
      soc: "sensor.legacy_soc",
      battery_health_samples: "sensor.legacy_samples",
    },
  };
  await editor._loadProfiles(true);
  assert.equal(editor._config.entities.soc, "sensor.legacy_soc", "legacy manual entity mappings must be preserved");
  assert.equal(editor._config.entities.battery_health_samples, "sensor.legacy_samples", "legacy battery-health mappings must be preserved");
  assert.equal(editor._config.profile_entry_id, undefined, "an unrelated legacy card must not be silently linked");

  // A legacy card may already be linked to a profile and still contain
  // manually customized entity IDs, without the newer override flag.
  editor._profilesLoaded = false;
  editor._config = {
    profile_entry_id: "profile-1",
    entities: {
      battery_health_samples: "sensor.legacy_custom_samples",
    },
  };
  await editor._loadProfiles(true);
  assert.equal(editor._config.entities.battery_health_samples, "sensor.vehicle_samples", "linked legacy mappings must migrate to the profile");
});

test("editor migrates all stale linked mappings including working manual overrides", async () => {
  const registry = new Map();
  class HTMLElement {}
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Editor = registry.get("ev-charge-tracker-card-editor");
  const editor = new Editor();
  editor._config = {
    profile_entry_id: "profile-1",
    profile_manual_override: true,
    entities: { current_soc: "sensor.leapmotor_precise_battery", odometer: "sensor.custom_odometer" },
  };
  editor.shadowRoot = { getElementById: () => null };
  editor._hass = {
    states: {
      "sensor.leapmotor_precise_battery": { state: "unavailable" },
      "sensor.leapmotor_battery": { state: "53", attributes: { unit_of_measurement: "%" } },
    },
    callWS: async () => ({ profiles: [{
      entry_id: "profile-1",
      entities: { current_soc: "sensor.leapmotor_battery", odometer: "sensor.profile_odometer" },
    }] }),
  };
  let configChanges = 0;
  editor._syncControls = () => {};
  editor._fireConfigChanged = () => { configChanges += 1; };

  await editor._loadProfiles(true);

  assert.equal(editor._config.entities.current_soc, "sensor.leapmotor_battery");
  assert.equal(editor._config.entities.odometer, "sensor.profile_odometer");
  assert.equal(editor._config.profile_manual_override, false);
  assert.equal(configChanges, 1, "the repaired SOC mapping must be saved by the Lovelace editor");
});

test("profile synchronization rerenders only when the effective profile configuration changes", async () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.setConfig({
    profile_entry_id: "profile-1",
    entities: { status: "sensor.status" },
    vehicle_visual: { visual_brand: "Leapmotor" },
  });
  card._hass = {
    callWS: async () => ({
      profiles: [{
        entry_id: "profile-1",
        entities: { status: "sensor.status" },
        vehicle_visual: { visual_brand: "Leapmotor" },
      }],
    }),
  };
  await card._syncSelectedProfile(true); // first verified profile
  let renders = 0;
  card._render = () => { renders += 1; };

  await card._syncSelectedProfile(true);
  assert.equal(renders, 0, "an unchanged profile must not rebuild the card");

  card._hass.callWS = async () => ({
    profiles: [{
      entry_id: "profile-1",
      entities: { status: "sensor.status", current_soc: "sensor.soc" },
      vehicle_visual: { visual_brand: "Leapmotor" },
    }],
  });
  await card._syncSelectedProfile(true);
  assert.equal(renders, 1, "a changed profile must rebuild the card");
  assert.equal(card.config.entities.current_soc, "sensor.soc");
});

test("linked profile replaces all stale manual sources", async () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.setConfig({
    profile_entry_id: "profile-1",
    profile_manual_override: true,
    entities: { current_soc: "sensor.leapmotor_precise_battery", odometer: "sensor.custom_odometer" },
  });
  card._hass = {
    states: {
      "sensor.leapmotor_precise_battery": { state: "unavailable" },
      "sensor.leapmotor_battery": { state: "53", attributes: { unit_of_measurement: "%" } },
    },
    callWS: async () => ({
      profiles: [{
        entry_id: "profile-1",
        entities: { current_soc: "sensor.leapmotor_battery", odometer: "sensor.profile_odometer" },
      }],
    }),
  };
  let renders = 0;
  card._render = () => { renders += 1; };

  await card._syncSelectedProfile(true);

  assert.equal(card.config.entities.current_soc, "sensor.leapmotor_battery");
  assert.equal(card.config.entities.odometer, "sensor.profile_odometer", "all sources follow the linked profile");
  assert.equal(card.config.profile_manual_override, false, "linked cards cannot keep manual mode");
  assert.equal(renders, 1, "the card must rerender after switching to the valid profile SOC");
});

test("linked profile remains authoritative even if its SOC is unavailable", async () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.setConfig({
    profile_entry_id: "profile-1",
    profile_manual_override: true,
    entities: { current_soc: "sensor.leapmotor_precise_battery" },
  });
  card._hass = {
    states: {
      "sensor.leapmotor_precise_battery": { state: "unavailable" },
      "sensor.leapmotor_battery": { state: "unavailable" },
    },
    callWS: async () => ({
      profiles: [{ entry_id: "profile-1", entities: { current_soc: "sensor.leapmotor_battery" } }],
    }),
  };

  await card._syncSelectedProfile(true);

  assert.equal(card.config.entities.current_soc, "sensor.leapmotor_battery");
});

test("linked profile replaces all telemetry sources and removes stale generated mappings", async () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.setConfig({
    profile_entry_id: "profile-1",
    profile_manual_override: true,
    entities: {
      current_soc: "sensor.old_soc",
      soc_target: "sensor.old_target",
      range: "sensor.old_range",
      range_cltc: "sensor.old_cltc",
      consumption_total_energy: "sensor.old_energy_total",
      consumption_total_mileage: "sensor.working_odometer",
      consumption_six_week_average: "sensor.old_average",
      odometer: "sensor.old_odometer",
      plugged: "binary_sensor.old_plugged",
      parked: "binary_sensor.old_parked",
      charging: "binary_sensor.old_charging",
      charging_confirm: "binary_sensor.old_confirm",
      energy_source: "sensor.old_energy",
      dc_energy: "sensor.old_dc_energy",
      price: "sensor.old_price",
      power: "sensor.old_power",
      cost: "sensor.manual_cost",
    },
  });
  card._hass = {
    states: {
      "sensor.old_soc": { state: "unavailable" },
      "sensor.valid_soc": { state: "0" },
      "sensor.old_target": { state: "unknown" },
      "sensor.valid_target": { state: "80" },
      "sensor.old_range": { state: "unavailable" },
      "sensor.valid_range": { state: "312" },
      "sensor.old_cltc": { state: "unavailable" },
      "sensor.valid_cltc": { state: "420" },
      "sensor.old_energy_total": { state: "unavailable" },
      "sensor.valid_energy_total": { state: "1234" },
      "sensor.working_odometer": { state: "10500" },
      "sensor.valid_mileage": { state: "10500" },
      "sensor.old_average": { state: "unavailable" },
      "sensor.valid_average": { state: "18.4" },
      "sensor.old_odometer": { state: "unknown" },
      "sensor.valid_odometer": { state: "10500" },
      "binary_sensor.old_plugged": { state: "unavailable" },
      "binary_sensor.valid_plugged": { state: "off" },
      "binary_sensor.old_parked": { state: "unavailable" },
      "binary_sensor.valid_parked": { state: "on" },
      "binary_sensor.old_charging": { state: "unavailable" },
      "binary_sensor.valid_charging": { state: "off" },
      "binary_sensor.old_confirm": { state: "unknown" },
      "binary_sensor.valid_confirm": { state: "on" },
      "sensor.old_energy": { state: "unavailable" },
      "sensor.valid_energy": { state: "45.2" },
      "sensor.old_dc_energy": { state: "unavailable" },
      "sensor.valid_dc_energy": { state: "46.1" },
      "sensor.old_price": { state: "unavailable" },
      "sensor.valid_price": { state: "0.11" },
      "sensor.old_power": { state: "unavailable" },
      "sensor.valid_power": { state: "0" },
      "sensor.manual_cost": { state: "2.5" },
    },
    callWS: async () => ({ profiles: [{
      entry_id: "profile-1",
      entities: {
        current_soc: "sensor.valid_soc",
        soc_target: "sensor.valid_target",
        range: "sensor.valid_range",
        range_cltc: "sensor.valid_cltc",
        consumption_total_energy: "sensor.valid_energy_total",
        consumption_total_mileage: "sensor.valid_mileage",
        consumption_six_week_average: "sensor.valid_average",
        odometer: "sensor.valid_odometer",
        plugged: "binary_sensor.valid_plugged",
        parked: "binary_sensor.valid_parked",
        charging: "binary_sensor.valid_charging",
        charging_confirm: "binary_sensor.valid_confirm",
        energy_source: "sensor.valid_energy",
        dc_energy: "sensor.valid_dc_energy",
        price: "sensor.valid_price",
        power: "sensor.valid_power",
      },
    }] }),
  };
  await card._syncSelectedProfile(true);
  for (const key of ["current_soc","soc_target","range","range_cltc","consumption_total_energy","consumption_six_week_average","odometer","plugged","parked","charging","charging_confirm","energy_source","dc_energy","price","power"]) {
    assert.equal(card.config.entities[key], ({
      current_soc:"sensor.valid_soc", soc_target:"sensor.valid_target", range:"sensor.valid_range",
      range_cltc:"sensor.valid_cltc", consumption_total_energy:"sensor.valid_energy_total",
      consumption_six_week_average:"sensor.valid_average", odometer:"sensor.valid_odometer",
      plugged:"binary_sensor.valid_plugged", parked:"binary_sensor.valid_parked",
      charging:"binary_sensor.valid_charging", charging_confirm:"binary_sensor.valid_confirm",
      energy_source:"sensor.valid_energy", dc_energy:"sensor.valid_dc_energy", price:"sensor.valid_price",
      power:"sensor.valid_power",
    })[key], key + " should fall back to the valid integration profile source");
  }
  assert.equal(card.config.entities.consumption_total_mileage, "sensor.valid_mileage", "even valid prior sources must follow the linked profile");
  assert.equal(card.config.entities.cost, undefined, "a missing profile role cannot use stale YAML");
});

test("profile synchronization updates cumulative mileage source", async () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.setConfig({
    profile_entry_id: "profile-1",
    profile_manual_override: true,
    entities: { consumption_total_mileage: "sensor.manual_mileage" },
  });
  card._hass = {
    states: {
      "sensor.manual_mileage": { state: "unavailable", attributes: { unit_of_measurement: "km" } },
      "sensor.profile_mileage": { state: "12345", attributes: { unit_of_measurement: "km" } },
    },
    callWS: async () => ({ profiles: [{
      entry_id: "profile-1",
      entities: { consumption_total_mileage: "sensor.profile_mileage" },
    }] }),
  };
  await card._syncSelectedProfile(true);
  assert.equal(card.config.entities.consumption_total_mileage, "sensor.profile_mileage");
});

test("profile synchronization keeps source identity independent of source availability", async () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.setConfig({
    profile_entry_id: "profile-1",
    profile_manual_override: true,
    entities: { current_soc: "sensor.bad_soc", plugged: "binary_sensor.bad_plugged" },
  });
  card._hass = {
    states: {
      "sensor.bad_soc": { state: "101" },
      "sensor.profile_soc": { state: "unavailable" },
      "binary_sensor.bad_plugged": { state: "maybe" },
      "binary_sensor.profile_plugged": { state: "unknown" },
    },
    callWS: async () => ({ profiles: [{
      entry_id: "profile-1",
      entities: { current_soc: "sensor.profile_soc", plugged: "binary_sensor.profile_plugged" },
    }] }),
  };
  await card._syncSelectedProfile(true);
  assert.equal(card.config.entities.current_soc, "sensor.profile_soc", "profile SOC role is authoritative even when unavailable");
  assert.equal(card.config.entities.plugged, "binary_sensor.profile_plugged", "unknown profile cable is never replaced with an unrelated source");
});

test("creates the minute freshness timer only when time-dependent telemetry is configured", () => {
  const registry = new Map();
  const timers = new Map();
  let nextTimerId = 1;
  const window = {
    setInterval(callback, delay) {
      const id = nextTimerId++;
      timers.set(id, { callback, delay });
      return id;
    },
    clearInterval(id) { timers.delete(id); },
  };
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window,
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card._hass = { states: { "sensor.status": { state: "idle", attributes: {} }, "sensor.soc": { state: "50", attributes: {} } } };

  card.setConfig({ entities: { status: "sensor.status" } });
  assert.equal(timers.size, 0, "cards without SOC, odometer or range must not schedule freshness renders");

  card.setConfig({ entities: { status: "sensor.status", current_soc: "sensor.soc" } });
  assert.equal(timers.size, 1, "a configured live telemetry source must schedule freshness renders");
  assert.equal([...timers.values()][0].delay, 60000);

  card.setConfig({ entities: { status: "sensor.status" } });
  assert.equal(timers.size, 0, "removing all time-dependent telemetry must clear the timer");
  assert.equal(card._telemetryRefreshTimer, null);
});


test("falls back to energy-derived SOC and recent average power when vehicle SOC is stale", () => {
  const html = createCard(
    {
      battery_capacity_kwh: 81.9,
      charging_efficiency: 0.90,
      entities: {
        status: "sensor.status",
        current_soc: "sensor.vehicle_soc",
        soc_start: "sensor.soc_start",
        soc_target: "sensor.soc_target",
        history: "sensor.history",
      },
    },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "sensor.vehicle_soc": { state: "35", last_updated: new Date(Date.now() - 20 * 60 * 1000).toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.soc_start": { state: "35", attributes: { unit_of_measurement: "%" } },
      "sensor.soc_target": { state: "80", attributes: { unit_of_measurement: "%" } },
      "sensor.history": { state: "1", attributes: {
        current_session: {
          status: "charging",
          soc_start: 35,
          energy_kwh: 10,
          energy_valid: true,
          power_samples: [
            { at: new Date(Date.now() - 2 * 60 * 1000).toISOString(), power_kw: 7.2 },
            { at: new Date(Date.now() - 1 * 60 * 1000).toISOString(), power_kw: 7.4 },
            { at: new Date().toISOString(), power_kw: 7.3 },
          ],
        },
        sessions: [],
      } },
    },
  );
  assert.match(html, /Progreso estimado por energía/);
  assert.match(html, /SOC estimado/);
  assert.match(html, /restantes/);
});

test("shows the idle forecast panel and asks for a target when none is configured", () => {
  const html = createCard(
    { entities: { status: "sensor.status", current_soc: "sensor.vehicle_soc" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.vehicle_soc": { state: "42", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
    },
  );
  assert.match(html, /aria-label="Previsión de próxima carga"/);
  assert.match(html, /Configura un objetivo de batería/);
});

test("calculates an idle forecast from the last known SOC even when telemetry is older than ten minutes", () => {
  const html = createCard(
    {
      battery_capacity_kwh: 81.9,
      entities: { status: "sensor.status", current_soc: "sensor.vehicle_soc", soc_target: "sensor.soc_target", history: "sensor.history" },
    },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.vehicle_soc": { state: "42", last_updated: new Date(Date.now() - 20 * 60 * 1000).toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.soc_target": { state: "80", attributes: { unit_of_measurement: "%" } },
      "sensor.history": { state: "1", attributes: { sessions: [{ status: "completed", location_type: "domestic", charging_type: "ac", average_power_source: "sensor", average_power_kw: 7.2 }] } },
    },
  );
  assert.doesNotMatch(html, /La lectura de batería no es reciente/);
  assert.match(html, /\d+ h \d+ min restantes/);
});

test("forecasts time to target while idle using learned completed-session power", () => {
  const html = createCard(    {
      battery_capacity_kwh: 81.9,
      entities: {
        status: "sensor.status",
        current_soc: "sensor.vehicle_soc",
        soc_target: "sensor.soc_target",
        history: "sensor.history",
      },
    },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.vehicle_soc": { state: "35", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.soc_target": { state: "80", attributes: { unit_of_measurement: "%" } },
      "sensor.history": { state: "3", attributes: {
        current_session: null,
        sessions: [
          { status: "completed", location_type: "domestic", charging_type: "ac", average_power_source: "sensor", average_power_kw: 7.2 },
          { status: "completed", location_type: "domestic", charging_type: "ac", average_power_source: "sensor", average_power_kw: 7.4 },
          { status: "completed", location_type: "domestic", charging_type: "ac", average_power_source: "sensor", average_power_kw: 7.1 },
        ],
      } },
    },
  );
  assert.match(html, /Potencia aprendida/);
  assert.match(html, /restantes/);
});

 
test("idle target forecast uses the vehicle's current SOC, not the previous completed session SOC", () => {
  const html = createCard(
    {
      battery_capacity_kwh: 81.9,
      entities: {
        status: "sensor.status",
        current_soc: "sensor.vehicle_soc",
        soc_end: "sensor.soc_end",
        soc_target: "sensor.soc_target",
        history: "sensor.history",
      },
    },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.vehicle_soc": { state: "55", last_reported: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.soc_end": { state: "80", attributes: { unit_of_measurement: "%" } },
      "sensor.soc_target": { state: "90", attributes: { unit_of_measurement: "%" } },
      "sensor.history": { state: "1", attributes: {
        current_session: null,
        latest_session: { status: "completed", soc_end: 80 },
        sessions: [{ status: "completed", location_type: "domestic", charging_type: "ac", average_power_source: "sensor", average_power_kw: 7.2 }],
      } },
    },
  );
  assert.match(html, /55/);
  assert.match(html, /TIEMPO ESTIMADO DE CARGA/);
  assert.match(html, /7,20 kW/);
  assert.doesNotMatch(html, /Progreso registrado: 100%/);
});

test("last_reported keeps an unchanged but actively reported SOC fresh", () => {
  const html = createCard(
    {
      battery_capacity_kwh: 81.9,
      charging_efficiency: 0.90,
      entities: {
        status: "sensor.status",
        current_soc: "sensor.vehicle_soc",
        soc_start: "sensor.soc_start",
        soc_target: "sensor.soc_target",
        history: "sensor.history",
      },
    },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "sensor.vehicle_soc": {
        state: "35",
        last_updated: new Date(Date.now() - 20 * 60 * 1000).toISOString(),
        last_reported: new Date().toISOString(),
        attributes: { unit_of_measurement: "%" },
      },
      "sensor.soc_start": { state: "35", attributes: { unit_of_measurement: "%" } },
      "sensor.soc_target": { state: "80", attributes: { unit_of_measurement: "%" } },
      "sensor.history": { state: "1", attributes: {
        current_session: {
          status: "charging",
          soc_start: 35,
          energy_kwh: 10,
          power_samples: [
            { at: new Date(Date.now() - 2 * 60 * 1000).toISOString(), power_kw: 7.2 },
            { at: new Date(Date.now() - 1 * 60 * 1000).toISOString(), power_kw: 7.4 },
            { at: new Date().toISOString(), power_kw: 7.3 },
          ],
        },
        sessions: [],
      } },
    },
  );
  assert.doesNotMatch(html, /Progreso estimado por energía/);
  // Fresh last_reported SOC keeps the live countdown; stale SOC would add the energy-estimate label.
  assert.match(html, /restantes/);
  assert.doesNotMatch(html, /Progreso estimado por energía/);
});


test("does not estimate SOC from an invalid session energy counter", () => {
  const html = createCard(
    {
      battery_capacity_kwh: 81.9,
      charging_efficiency: 0.90,
      entities: {
        status: "sensor.status",
        current_soc: "sensor.vehicle_soc",
        soc_start: "sensor.soc_start",
        soc_target: "sensor.soc_target",
        history: "sensor.history",
      },
    },
    {
      "sensor.status": { state: "charging", attributes: {} },
      "sensor.vehicle_soc": { state: "35", last_updated: new Date(Date.now() - 20 * 60 * 1000).toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.soc_start": { state: "35", attributes: { unit_of_measurement: "%" } },
      "sensor.soc_target": { state: "80", attributes: { unit_of_measurement: "%" } },
      "sensor.history": { state: "1", attributes: {
        current_session: { status: "charging", energy_kwh: 10, energy_valid: false, power_samples: [] },
        sessions: [],
      } },
    },
  );
  assert.doesNotMatch(html, /Progreso estimado por energía/);
  assert.doesNotMatch(html, /SOC estimado/);
});


test("target countdown accounts for charging efficiency and rejects invalid values", () => {
  assert.match(source, /validBatteryCapacity && validChargingEfficiency && effectivePowerKw !== null/);
  assert.ok(source.includes("/ (effectivePowerKw * chargingEfficiency) * 60"));
});


test("sensor-only idle forecast ignores energy/time estimates from history", () => {
  const html = createCard(
    {
      battery_capacity_kwh: 81.9,
      entities: {
        status: "sensor.status",
        current_soc: "sensor.vehicle_soc",
        soc_target: "sensor.soc_target",
        history: "sensor.history",
      },
    },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.vehicle_soc": { state: "35", last_updated: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.soc_target": { state: "80", attributes: { unit_of_measurement: "%" } },
      "sensor.history": { state: "3", attributes: {
        power_source_mode: "sensor",
        manual_power_kw: 7.4,
        sessions: [
          { status: "completed", location_type: "domestic", charging_type: "ac", average_power_kw: 7.2, average_power_source: "energy_time_estimate" },
          { status: "completed", location_type: "domestic", charging_type: "ac", average_power_kw: 7.4, average_power_source: "energy_time_estimate" },
          { status: "completed", location_type: "domestic", charging_type: "ac", average_power_kw: 7.1, average_power_source: "sensor" },
          { status: "completed", location_type: "domestic", charging_type: "ac", average_power_source: "sensor", average_power_kw: 7.0 },
        ],
      } },
    },
  );
  assert.match(html, /Potencia medida/);
  assert.match(html, /7,05 kW/);
  assert.doesNotMatch(html, /7,23 kW/);
});

test("uses the last known battery SOC for the idle next-charge forecast regardless of age", () => {
  const old = new Date(Date.now() - 7 * 24 * 60 * 60 * 1000).toISOString();
  const html = createCard(
    {
      battery_capacity_kwh: 81.9,
      entities: { status: "sensor.status", history: "sensor.history", current_soc: "sensor.soc", soc_target: "sensor.target" },
    },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.history": { state: "1", attributes: { power_source_mode: "manual", manual_power_kw: 4.5, sessions: [] } },
      "sensor.soc": { state: "75.6", last_updated: old, attributes: { unit_of_measurement: "%" } },
      "sensor.target": { state: "90", attributes: { unit_of_measurement: "%" } },
    },
  );
  assert.match(html, /BATERÍA ACTUAL[\s\S]*75,6%/);
  assert.match(html, /90%/);
  assert.match(html, /restantes/);
  assert.doesNotMatch(html, /La lectura de batería no es reciente/);
});

test("renders autonomy summary values without labels, titles or hidden text", () => {
  const summaryLabels = ["Restante indicada", "Real al 100 %", "Restante · favorables", "Favorables al 100 %"];
  assert.match(source, /const summaryDefs = \[/);
  assert.match(source, /range-summary-item/);
  assert.ok(source.includes("@media(max-width:520px){.range-summary{grid-template-columns:repeat(4,minmax(0,1fr))"));
  assert.doesNotMatch(source, /range-summary-item[^`]*title=/);
  assert.doesNotMatch(source, /range-summary-item[^`]*<span>/);
  for (const label of summaryLabels) assert.ok(!source.includes(label), "summary label must be removed: " + label);
  assert.ok(source.includes(".range-history-chart{grid-column:1/-1;margin-top:14px}"));
  assert.ok(source.includes("const raw = this._number(entity);"));
  assert.doesNotMatch(source, /Autonomía restante CLTC|Proyección CLTC/);
});

test("renders current consumption summary values above the chart", () => {
  assert.match(source, /consumption-summary-item/);
  assert.match(source, /latestConsumption/);
  assert.match(source, /latestAverage/);
  assert.match(source, /latestKm/);
});

test("supports optional consumption history chart with configured Leapmotor statistics", () => {
  assert.match(source, /show_consumption_history === true/);
  assert.match(source, /consumption_total_energy/);
  assert.match(source, /consumption_total_mileage/);
  assert.match(source, /consumption_six_week_average/);
  assert.ok(source.includes("recorder/statistics_during_period"));
  assert.match(source, /Evolución del consumo/);
  assert.match(source, /Consumo real/);
  assert.match(source, /Media 6 semanas/);
  assert.match(source, /Kilómetros \(escala visual propia\)/);
  assert.match(source, /_bindConsumptionChartInteractions/);
  assert.match(source, /show_consumption_history/);
  assert.match(source, /show_consumption_history === true \? "true" : "false"/);
});


test("skips optional consumption chart interaction binding when the host has no DOM query API", () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.shadowRoot = { innerHTML: "" };
  assert.doesNotThrow(() => card._bindConsumptionChartInteractions());
});


test("calculates historical consumption from consecutive cumulative energy and mileage deltas", () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card._hass = { locale: { language: "es-ES" }, states: { "sensor.energy": { attributes: { unit_of_measurement: "kWh" } }, "sensor.mileage": { attributes: { unit_of_measurement: "km" } }, "sensor.average": { attributes: { unit_of_measurement: "kWh/100 km" } } } };
  const yesterday = new Date(Date.now() - 86400000).toISOString().slice(0, 10) + "T00:00:00Z";
  const today = new Date().toISOString().slice(0, 10) + "T00:00:00Z";
  card._consumptionHistory = {
    "sensor.energy": [
      { start: yesterday, state: 1000 },
      { start: today, state: 1010 },
    ],
    "sensor.mileage": [
      { start: yesterday, state: 5000 },
      { start: today, state: 5050 },
    ],
    "sensor.average": [
      { start: yesterday, mean: 19.0 },
      { start: today, mean: 19.2 },
    ],
  };
  const html = card._consumptionChartMarkup({
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  }, "30d");
  assert.match(html, /data-series='Consumo calculado' data-value='20'/);
  assert.match(html, /data-series='Kilómetros' data-value='50'/);
  assert.match(html, /Kilómetros \(escala visual propia\)/);
  assert.match(html, /diferencias de energía acumulada \/ diferencias de kilometraje × 100/);
});

test("does not draw historical consumption across cumulative counter resets", () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card._hass = { locale: { language: "es-ES" }, states: { "sensor.energy": { attributes: { unit_of_measurement: "kWh" } }, "sensor.mileage": { attributes: { unit_of_measurement: "km" } }, "sensor.average": { attributes: { unit_of_measurement: "kWh/100 km" } } } };
  const dates = [2, 1, 0].map(daysAgo => new Date(Date.now() - daysAgo * 86400000).toISOString().slice(0, 10) + "T00:00:00Z");
  card._consumptionHistory = {
    "sensor.energy": [{ start: dates[2], state: 1000 }, { start: dates[1], state: 2 }, { start: dates[0], state: 12 }],
    "sensor.mileage": [{ start: dates[2], state: 5000 }, { start: dates[1], state: 10 }, { start: dates[0], state: 60 }],
    "sensor.average": [{ start: dates[2], mean: 19 }, { start: dates[1], mean: 19 }, { start: dates[0], mean: 19 }],
  };
  const html = card._consumptionChartMarkup({
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  }, "30d");
  assert.equal((html.match(/data-series='Consumo calculado'/g) || []).length, 1);
  assert.match(html, /data-series='Consumo calculado' data-value='20'/);
});



test("shows the final timestamp for every completed historical session", () => {
  assert.match(source, /\$\{item\.public_end_observed_at \? "Fin observado" : item\.domestic_transfer_end_at \? "Desconexión o fin de sesión" : "Fin"\}: \$\{this\._date\(item\.ended_at \|\| item\.completed_at\)\}/);
});

test("consumption chart exposes a separate period selector and uses it for history", () => {
  assert.match(source, /id='consumption_history_period'/);
  assert.match(source, /this\.config\.consumption_history_period/);
  assert.match(source, /_consumptionChartMarkup\(e, consumptionPeriod\)/);
});

test("consumption chart displays a right-side kilometre axis and visible data markers", () => {
  assert.match(source, /pyKm=v=>bottom-/);
  assert.match(source, /text x='\"\+\(right\+8\)/);
  assert.match(source, /r='3\.5' fill='\"\+color\+\"'/);
  assert.match(source, /r='3\.5' fill='#4CAF50'/);
});

test("keeps the integration manifest and Lovelace card version synchronized", () => {
  assert.match(manifest.version, /^\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)\.\d+)?$/);
  assert.ok(source.includes(`const CARD_VERSION = "${manifest.version}";`));
});


test("persists the consumption chart toggle from the Lovelace editor", () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    CustomEvent: class CustomEvent { constructor(type, init) { this.type = type; this.detail = init.detail; } },
    window: {},
  });
  const Editor = registry.get("ev-charge-tracker-card-editor");
  const editor = new Editor();
  const values = {    name: "Mi vehículo",
    display_mode: "balanced",
    theme_mode: "auto",
    range_history_period: "30d",
    show_range_history: "true",
    show_consumption_history: "true",
    max_history: "8",
  };
  editor._config = { entities: {} };
  editor.shadowRoot = {
    getElementById: id => ({ value: values[id] }),
  };
  let emitted = null;
  editor.dispatchEvent = event => { emitted = event.detail.config; };
  editor._updateSimpleConfig();
  assert.equal(emitted.show_consumption_history, true);
  values.show_consumption_history = "false";
  editor._updateSimpleConfig();
  assert.equal(emitted.show_consumption_history, false);
});

test("does not calculate a daily consumption value across missing statistics periods", () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card._hass = { locale: { language: "es-ES" }, states: { "sensor.energy": { attributes: { unit_of_measurement: "kWh" } }, "sensor.mileage": { attributes: { unit_of_measurement: "km" } }, "sensor.average": { attributes: { unit_of_measurement: "kWh/100 km" } } } };
  const dates = [3, 1, 0].map(daysAgo => new Date(Date.now() - daysAgo * 86400000).toISOString().slice(0, 10) + "T00:00:00Z");
  card._consumptionHistory = {
    "sensor.energy": [{ start: dates[0], state: 1000 }, { start: dates[1], state: 1020 }, { start: dates[2], state: 1030 }],
    "sensor.mileage": [{ start: dates[0], state: 5000 }, { start: dates[1], state: 5100 }, { start: dates[2], state: 5150 }],
    "sensor.average": [{ start: dates[0], mean: 19 }, { start: dates[1], mean: 19 }, { start: dates[2], mean: 19 }],
  };
  const html = card._consumptionChartMarkup({
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  }, "30d");
  assert.equal((html.match(/data-series='Consumo calculado'/g) || []).length, 1);
  assert.match(html, /data-series='Consumo calculado' data-value='20'/);
  assert.doesNotMatch(html, /data-series='Consumo calculado' data-value='10'/);
});


test("smooths low-distance consumption intervals with a distance-weighted rolling window", () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card"), card = new Card();
  card._hass = { locale: { language: "es-ES" }, states: {
    "sensor.energy": { attributes: { unit_of_measurement: "kWh" } },
    "sensor.mileage": { attributes: { unit_of_measurement: "km" } },
  } };
  const dates = Array.from({length:8},(_,index)=>new Date(Date.now()-(7-index)*86400000).toISOString().slice(0,10)+"T00:00:00Z");
  const energy=[1000,1003.8,1007.6,1011.4,1015.2,1019,1022.8,1025.8];
  const mileage=[5000,5020,5040,5060,5080,5100,5120,5123];
  card._consumptionHistory = {
    "sensor.energy": dates.map((start,index)=>({start,state:energy[index]})),
    "sensor.mileage": dates.map((start,index)=>({start,state:mileage[index]})),
  };
  const html=card._consumptionChartMarkup({consumption_total_energy:"sensor.energy",consumption_total_mileage:"sensor.mileage"},"30d");
  assert.match(html,/data-series='Consumo calculado' data-value='20,98'/);
  assert.doesNotMatch(html,/data-series='Consumo calculado' data-value='100'/);
  assert.match(html,/data-series='Kilómetros' data-value='3'/);
  assert.match(html,/ventana móvil de 7 días/);
});

test("normalizes Wh and metres to kWh and kilometres in consumption history", () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  const yesterday = new Date(Date.now() - 86400000).toISOString().slice(0, 10) + "T00:00:00Z";
  const today = new Date().toISOString().slice(0, 10) + "T00:00:00Z";
  card._hass = { locale: { language: "es-ES" }, states: {
    "sensor.energy": { attributes: { unit_of_measurement: "Wh" } },
    "sensor.mileage": { attributes: { unit_of_measurement: "m" } },
    "sensor.average": { attributes: { unit_of_measurement: "kWh/100 km" } },
  } };
  card._consumptionHistory = {
    "sensor.energy": [{ start: yesterday, state: 1000000 }, { start: today, state: 1010000 }],
    "sensor.mileage": [{ start: yesterday, state: 500000 }, { start: today, state: 550000 }],
    "sensor.average": [{ start: yesterday, mean: 19 }, { start: today, mean: 19 }],
  };
  const html = card._consumptionChartMarkup({
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  }, "30d");
  assert.match(html, /data-series='Consumo calculado' data-value='20'/);
  assert.match(html, /data-series='Kilómetros' data-value='50'/);
});

test("refuses to calculate consumption when cumulative sensor units are unknown or incompatible", () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card._hass = { locale: { language: "es-ES" }, states: {
    "sensor.energy": { attributes: { unit_of_measurement: "MJ" } },
    "sensor.mileage": { attributes: { unit_of_measurement: "mi" } },
  } };
  card._consumptionHistory = {};
  const html = card._consumptionChartMarkup({
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  }, "30d");
  assert.match(html, /Unidades no compatibles/);
});

test("consumption history schedules a thirty-minute refresh after successful statistics loading", async () => {
  const registry = new Map();
  const timers = [];
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { setTimeout: (callback, delay) => { timers.push({ callback, delay }); return timers.length; }, clearTimeout: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.isConnected = true;
  card._render = () => {};
  card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "30d", entities: {
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  } };
  card._hass = { callWS: async ({ statistic_ids }) => ({ [statistic_ids[0]]: [{ start: new Date().toISOString(), state: 1, mean: 1 }] }) };
  await card._loadConsumptionHistory(card.config.entities, "30d");
  assert.equal(card._consumptionHistoryKey, "30d|sensor.energy|sensor.mileage|sensor.average");
  assert.ok(timers.at(-1).delay <= 1800000 && timers.at(-1).delay >= 1799000, `expected refresh close to thirty minutes, got ${timers.at(-1).delay}ms`);
});

test("consumption history retries empty statistics no more than every thirty minutes", async () => {
  const registry = new Map();
  const timers = [];
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { setTimeout: (callback, delay) => { timers.push({ callback, delay }); return timers.length; }, clearTimeout: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.isConnected = true;
  card._render = () => {};
  card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "30d", entities: {
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  } };
  card._hass = { callWS: async () => ({}) };
  await card._loadConsumptionHistory(card.config.entities, "30d");
  assert.equal(card._consumptionHistoryKey, "30d|sensor.energy|sensor.mileage|sensor.average");
  assert.ok(timers.at(-1).delay <= 1800000 && timers.at(-1).delay >= 1799000, `expected retry close to thirty minutes, got ${timers.at(-1).delay}ms`);
});


test("refreshes only a three-day overlap instead of re-querying years of cached daily statistics", async () => {
  const registry = new Map();
  const requests = [];
  const timers = [];
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {
      setTimeout: (callback, delay) => { timers.push({ callback, delay }); return timers.length; },
      clearTimeout: () => {},
    },
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.isConnected = true;
  card._render = () => {};
  const entities = {
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  };
  card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "3y", entities };
  card._consumptionHistoryCacheKey = "3y|sensor.energy|sensor.mileage|sensor.average";
  card._consumptionHistoryLastUpdated = Date.now();
  card._consumptionHistory = {
    "sensor.energy": [{ start: "2026-01-01T00:00:00Z", state: 100 }],
    "sensor.mileage": [{ start: "2026-01-01T00:00:00Z", state: 1000 }],
    "sensor.average": [],
  };
  card._hass = {
    callWS: async args => {
      requests.push(args);
      return { [args.statistic_ids[0]]: [{ start: new Date().toISOString(), state: 101, mean: 20 }] };
    },
  };
  await card._loadConsumptionHistory(entities, "3y");
  assert.equal(requests.length, 3, "the refresh keeps the three independent, fault-isolated series requests");
  const oldestRequested = Math.min(...requests.map(request => Date.parse(request.start_time)));
  assert.ok(Date.now() - oldestRequested < 4 * 86400000, "cached three-year history must only refresh a short overlap window");
  assert.ok(timers.at(-1).delay >= 1799000 && timers.at(-1).delay <= 1800000, `successful refreshes wait thirty minutes; got ${timers.at(-1).delay}ms`);
  assert.ok(card._consumptionHistory["sensor.energy"].length >= 2, "new buckets merge with older cached history");
});


test("deduplicates consumption history Recorder requests across card instances", async () => {
  const registry = new Map();
  const requests = [];
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { setTimeout: () => 1, clearTimeout: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card");
  const entities = {
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  };
  const hass = {
    callWS: async args => {
      requests.push(args);
      return { [args.statistic_ids[0]]: [{ start: new Date().toISOString(), state: 1, mean: 1 }] };
    },
  };
  const makeCard = () => {
    const card = new Card();
    card.isConnected = false;
    card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "30d", entities };
    card._hass = hass;
    return card;
  };
  const first = makeCard(), second = makeCard();
  await Promise.all([first._loadConsumptionHistory(entities, "30d"), second._loadConsumptionHistory(entities, "30d")]);
  assert.equal(requests.length, 3, "cards using the same HA connection share one set of Recorder requests");
  assert.deepEqual(second._consumptionHistory, first._consumptionHistory);
});

test("shared history request completes for other cards when its initiating card disconnects", async () => {
  const registry = new Map(), pending = [], requests = [];
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { setTimeout: () => 1, clearTimeout: () => {}, clearInterval: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card");
  const entities = { consumption_total_energy: "sensor.energy", consumption_total_mileage: "sensor.mileage", consumption_six_week_average: "sensor.average" };
  const hass = { callWS: args => { requests.push(args); return new Promise(resolve => pending.push(() => resolve({ [args.statistic_ids[0]]: [{ start: "2026-12-17T00:00:00Z", state: 10, mean: 20 }] }))); } };
  const makeCard = () => {
    const card = new Card(); card.isConnected = true;
    card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "30d", entities };
    card._hass = hass; card._render = () => {};
    return card;
  };
  const owner = makeCard(), waiter = makeCard();
  const ownerLoad = owner._loadConsumptionHistory(entities, "30d");
  const waiterLoad = waiter._loadConsumptionHistory(entities, "30d");
  assert.equal(requests.length, 3);
  owner.disconnectedCallback();
  pending.forEach(resolve => resolve());
  await Promise.all([ownerLoad, waiterLoad]);
  assert.equal(owner._consumptionHistory, undefined, "a disconnected card must not receive stale UI state");
  assert.equal(waiter._consumptionHistory["sensor.energy"][0].state, 10, "the waiting card receives the independently cached result");
  assert.equal(requests.length, 3, "disconnecting the owner must not trigger duplicate Recorder requests");
});

test("consumption history releases loading after Recorder failure during hass refresh", async () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { setTimeout: () => 1, clearTimeout: () => {}, clearInterval: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card");
  const entities = { consumption_total_energy: "sensor.energy", consumption_total_mileage: "sensor.mileage" };
  const rejectRequests = [];
  const hass = { callWS: () => new Promise((_, reject) => { rejectRequests.push(reject); }) };
  const card = new Card();
  card.isConnected = true;
  card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "30d", entities };
  card._hass = hass;
  card._render = () => {};
  const loading = card._loadConsumptionHistory(entities, "30d");
  card._hass = { callWS: async () => ({}) };
  rejectRequests.forEach(reject => reject(new Error("Recorder unavailable")));
  await loading;
  assert.equal(card._consumptionHistoryLoading, null, "failed requests must never leave the chart permanently loading");
  assert.equal(card._consumptionHistoryError, true, "the failed refresh must be recorded");
});

test("isolates shared consumption history cache between Home Assistant connections", async () => {
  const registry = new Map(), requests = [];
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { setTimeout: () => 1, clearTimeout: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card");
  const entities = { consumption_total_energy: "sensor.energy", consumption_total_mileage: "sensor.mileage", consumption_six_week_average: "sensor.average" };
  const makeHass = value => ({ callWS: async args => {
    requests.push(value);
    return { [args.statistic_ids[0]]: [{ start: "2026-12-17T00:00:00Z", state: value, mean: value }] };
  } });
  const makeCard = hass => {
    const card = new Card(); card.isConnected = false;
    card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "30d", entities };
    card._hass = hass; return card;
  };
  const first = makeCard(makeHass(11)), second = makeCard(makeHass(22));
  await Promise.all([first._loadConsumptionHistory(entities, "30d"), second._loadConsumptionHistory(entities, "30d")]);
  assert.equal(requests.length, 6, "each HA connection must perform its own three statistics requests");
  assert.equal(first._consumptionHistory["sensor.energy"][0].state, 11);
  assert.equal(second._consumptionHistory["sensor.energy"][0].state, 22);
});

test("refresh timer uses the remaining shared-cache lifetime", () => {
  const registry = new Map(), timers = [];
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { setTimeout: (callback, delay) => { timers.push({ callback, delay }); return timers.length; }, clearTimeout: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card"), card = new Card();
  card.isConnected = true;
  card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "30d", entities: {
    consumption_total_energy: "sensor.energy", consumption_total_mileage: "sensor.mileage", consumption_six_week_average: "sensor.average",
  } };
  card._scheduleConsumptionHistoryRefresh("30d|sensor.energy|sensor.mileage|sensor.average", Date.now() - 20 * 60 * 1000);  assert.ok(timers[0].delay >= 9 * 60 * 1000 && timers[0].delay <= 10 * 60 * 1000);
});

test("validates and normalizes the six-week average sensor unit", () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, { HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) }, window: {} });
  const Card = registry.get("ev-charge-tracker-card"), card = new Card();
  const yesterday = new Date(Date.now() - 86400000).toISOString().slice(0, 10) + "T00:00:00Z";
  const today = new Date().toISOString().slice(0, 10) + "T00:00:00Z";
  card._hass = { locale: { language: "es-ES" }, states: {
    "sensor.energy": { attributes: { unit_of_measurement: "kWh" } },
    "sensor.mileage": { attributes: { unit_of_measurement: "km" } },
    "sensor.average": { attributes: { unit_of_measurement: "Wh/100 km" } },
  } };
  card._consumptionHistory = {
    "sensor.energy": [{ start: yesterday, state: 100 }, { start: today, state: 110 }],
    "sensor.mileage": [{ start: yesterday, state: 1000 }, { start: today, state: 1050 }],
    "sensor.average": [{ start: yesterday, mean: 19000 }, { start: today, mean: 20000 }],
  };
  const html = card._consumptionChartMarkup({
    consumption_total_energy: "sensor.energy", consumption_total_mileage: "sensor.mileage", consumption_six_week_average: "sensor.average",
  }, "30d");
  assert.match(html, /data-series='Media 6 semanas' data-value='20'/);
  card._hass.states["sensor.average"].attributes.unit_of_measurement = "mi/100km";
  const invalid = card._consumptionChartMarkup({
    consumption_total_energy: "sensor.energy", consumption_total_mileage: "sensor.mileage", consumption_six_week_average: "sensor.average",
  }, "30d");
  assert.match(invalid, /data-series='Consumo calculado'/);
  assert.match(invalid, /data-series='Kilómetros'/);
  assert.doesNotMatch(invalid, /data-series='Media 6 semanas'/);
  assert.doesNotMatch(invalid, /Unidades no compatibles/);
});

test("clears stale in-flight state when consumption chart entities are removed", async () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { clearTimeout: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card"), card = new Card();
  card._consumptionHistoryLoading = "30d|sensor.energy|sensor.mileage|sensor.average";
  card._consumptionHistoryKey = card._consumptionHistoryLoading;
  await card._loadConsumptionHistory({ consumption_total_energy: "sensor.energy" }, "30d");
  assert.equal(card._consumptionHistoryLoading, null);
  assert.equal(card._consumptionHistoryKey, null);
});

test("renders consumption history without the optional six-week average sensor", () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, { HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) }, window: {} });
  const Card = registry.get("ev-charge-tracker-card"), card = new Card();
  const yesterday = new Date(Date.now() - 86400000).toISOString().slice(0, 10) + "T00:00:00Z";
  const today = new Date().toISOString().slice(0, 10) + "T00:00:00Z";
  card._hass = { locale: { language: "es-ES" }, states: {
    "sensor.energy": { attributes: { unit_of_measurement: "kWh" } },
    "sensor.mileage": { attributes: { unit_of_measurement: "km" } },
  } };
  card._consumptionHistory = {
    "sensor.energy": [{ start: yesterday, state: 100 }, { start: today, state: 110 }],
    "sensor.mileage": [{ start: yesterday, state: 1000 }, { start: today, state: 1050 }],
  };
  const html = card._consumptionChartMarkup({
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
  }, "30d");
  assert.match(html, /data-series='Consumo calculado'/);
  assert.match(html, /data-series='Kilómetros'/);
  assert.doesNotMatch(html, /data-series='Media 6 semanas'/);
  assert.doesNotMatch(html, /<span><i style='background:#FF9800/);
  assert.doesNotMatch(html, /#FF9800/);
});

test("unsupported optional average units do not disable real consumption and mileage", () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, { HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) }, window: {} });
  const Card = registry.get("ev-charge-tracker-card"), card = new Card();
  const yesterday = new Date(Date.now() - 86400000).toISOString().slice(0, 10) + "T00:00:00Z";
  const today = new Date().toISOString().slice(0, 10) + "T00:00:00Z";
  card._hass = { locale: { language: "es-ES" }, states: {
    "sensor.energy": { attributes: { unit_of_measurement: "kWh" } },
    "sensor.mileage": { attributes: { unit_of_measurement: "km" } },
    "sensor.average": { attributes: { unit_of_measurement: "%" } },
  } };
  card._consumptionHistory = {
    "sensor.energy": [{ start: yesterday, state: 100 }, { start: today, state: 110 }],
    "sensor.mileage": [{ start: yesterday, state: 1000 }, { start: today, state: 1050 }],
    "sensor.average": [{ start: yesterday, mean: 20 }, { start: today, mean: 21 }],
  };
  const html = card._consumptionChartMarkup({
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  }, "30d");
  assert.match(html, /data-series='Consumo calculado'/);
  assert.match(html, /data-series='Kilómetros'/);
  assert.doesNotMatch(html, /data-series='Media 6 semanas'/);
});

test("refresh key remains stable when the optional six-week average sensor is absent", () => {
  const registry = new Map(), timers = [];
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { setTimeout: (callback, delay) => { timers.push({ callback, delay }); return timers.length; }, clearTimeout: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card"), card = new Card();
  card.isConnected = true;
  card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "30d", entities: {
    consumption_total_energy: "sensor.energy", consumption_total_mileage: "sensor.mileage",
  } };
  card._scheduleConsumptionHistoryRefresh("30d|sensor.energy|sensor.mileage", Date.now());
  assert.equal(timers.length, 1);
  assert.equal(timers[0].delay, 1800000, "the shared history cache refreshes every thirty minutes");
});

test("shows actionable guidance when optional consumption history entities are missing", () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, { HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) }, window: {} });
  const Card = registry.get("ev-charge-tracker-card"), card = new Card();
  const html = card._consumptionChartMarkup({}, "30d");
  assert.match(html, /Configura el sensor de energía total acumulada y utiliza el odómetro ya configurado en ChargeTrack/);
});

test("retries missing all-history statistics with a ninety-five-day overlap, not a full-history query", async () => {
  const registry = new Map();
  const requests = [];
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: { setTimeout: () => 1, clearTimeout: () => {} },
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  card.isConnected = false;
  const entities = {
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  };
  card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "all", entities };
  card._consumptionHistoryCacheKey = "all|sensor.energy|sensor.mileage|sensor.average";
  card._consumptionHistoryLastUpdated = Date.now();
  card._consumptionHistory = { "sensor.energy": [], "sensor.mileage": [], "sensor.average": [] };
  card._hass = { callWS: async args => { requests.push(args); return {}; } };
  await card._loadConsumptionHistory(entities, "all");
  assert.equal(requests.length, 3);
  const oldestRequested = Math.min(...requests.map(request => Date.parse(request.start_time)));
  assert.ok(Date.now() - oldestRequested < 96 * 86400000, "missing monthly series must retry only the recent overlap");
});

test("loads Home Assistant Recorder statistics with numeric millisecond timestamps", async () => {
  const registry = new Map();
  class HTMLElement { attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; } }
  runInNewContext(source, {
    HTMLElement,
    customElements: { define: (name, constructor) => registry.set(name, constructor) },
    window: {},
  });
  const Card = registry.get("ev-charge-tracker-card");
  const card = new Card();
  const entities = {
    consumption_total_energy: "sensor.energy",
    consumption_total_mileage: "sensor.mileage",
    consumption_six_week_average: "sensor.average",
  };
  const midnight = new Date();
  midnight.setUTCHours(0, 0, 0, 0);
  const starts = [2, 1, 0].map(daysAgo => midnight.getTime() - daysAgo * 86400000);
  const series = {
    "sensor.energy": starts.map((start, index) => ({ start, state: [1000, 1020, 1030][index] })),
    "sensor.mileage": starts.map((start, index) => ({ start, state: [5000, 5100, 5150][index] })),
    "sensor.average": starts.map(start => ({ start, mean: 19 })),
  };
  card.isConnected = false;
  card.config = { display_mode: "balanced", show_consumption_history: true, range_history_period: "30d", entities };
  card._hass = {
    locale: { language: "es-ES" },
    states: {
      "sensor.energy": { attributes: { unit_of_measurement: "kWh" } },
      "sensor.mileage": { attributes: { unit_of_measurement: "km" } },
      "sensor.average": { attributes: { unit_of_measurement: "kWh/100 km" } },
    },
    callWS: async ({ statistic_ids }) => ({ [statistic_ids[0]]: series[statistic_ids[0]] }),
  };
  await card._loadConsumptionHistory(entities, "30d");
  assert.equal(card._consumptionHistory["sensor.energy"].length, 3, "numeric Recorder timestamps must not be discarded");
  assert.equal(card._consumptionHistory["sensor.mileage"].length, 3);
  assert.equal(card._consumptionHistory["sensor.average"].length, 3);
  const html = card._consumptionChartMarkup(entities, "30d");
  assert.match(html, /data-series='Consumo calculado' data-value='20'/);
  assert.match(html, /data-series='Media 6 semanas' data-value='19'/);
});


test("consumption history sensor selection is removed from the card editor and sourced from the profile", () => {
  for (const key of ["consumption_total_energy", "consumption_total_mileage", "consumption_six_week_average"]) {
    assert.doesNotMatch(source, new RegExp("data-key='" + key + "'"));
  }
  assert.match(source, /sensores de la gráfica de consumo se configuran en ChargeTrack/);
  assert.match(source, /entities: \{ \.\.\.\(profile\.entities \|\| \{\}\) \}/);
});


test("idle forecast keeps compact current and target battery rings visible", () => {
  const card = createCard(
    { entities: { status: "sensor.status", soc: "sensor.soc", soc_target: "sensor.target" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.soc": { state: "78.9", attributes: { unit_of_measurement: "%" } },
      "sensor.target": { state: "90", attributes: { unit_of_measurement: "%" } },
    },
  );
  assert.match(card, /rings rings-compact/);
  assert.match(card, /Batería actual/);
  assert.match(card, /Objetivo/);
});

test("idle state preserves the last consolidated battery rings and the next-charge forecast", () => {
  const card = createCard(
    { entities: { status: "sensor.status", current_soc: "sensor.soc", soc_target: "sensor.target", history: "sensor.history" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.soc": { state: "78.9", last_reported: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.target": { state: "90", last_reported: new Date().toISOString(), attributes: { unit_of_measurement: "%" } },
      "sensor.history": { state: "idle", attributes: { latest_session: {
        status: "completed", soc_start: 33.6, soc_end: 92.2,
        energy_kwh: 54.06, cost: 17.85,
        started_at: "2026-12-20T08:00:00+00:00",
        ended_at: "2026-12-20T20:15:00+00:00",
      } } },
    },
  );
  assert.match(card, /Última sesión consolidada/);
  assert.match(card, /Batería inicial/);
  assert.match(card, /Batería final/);
  assert.match(card, /Previsión de próxima carga/);
  assert.match(card, /Batería actual/);
  assert.match(card, /Objetivo/);
  assert.match(card, /33,6/);
  assert.match(card, /92,2/);
  assert.match(card, /78,9/);
  assert.match(card, /90/);
});

test("historical session panel respects configured currency and preserves partial known cost", () => {
  const partial = createCard(
    { entities: { status: "sensor.status", history: "sensor.history", cost: "sensor.cost" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.cost": { state: "unknown", attributes: { currency: "USD" } },
      "sensor.history": { state: "idle", attributes: { latest_session: {
        status: "completed", soc_start: 30, soc_end: 80,
        energy_kwh: 40, cost: null, known_cost: 12.34, cost_status: "partial",
        started_at: "2026-12-20T08:00:00+00:00",
        ended_at: "2026-12-20T12:00:00+00:00",
      } } },
    },
  );
  assert.match(partial, /12,34 USD/);
  assert.match(partial, /COSTE PARCIAL/);
  assert.doesNotMatch(partial, /COSTE CONSOLIDADO/);

  const consolidated = createCard(
    { entities: { status: "sensor.status", history: "sensor.history", cost: "sensor.cost" } },
    {
      "sensor.status": { state: "idle", attributes: {} },
      "sensor.cost": { state: "unknown", attributes: { currency: "EUR" } },
      "sensor.history": { state: "idle", attributes: { latest_session: {
        status: "completed", soc_start: 30, soc_end: 80,
        energy_kwh: 40, cost: 18.5, known_cost: 18.5, cost_status: "complete",
        started_at: "2026-12-20T08:00:00+00:00",
        ended_at: "2026-12-20T12:00:00+00:00",
      } } },
    },
  );
  assert.match(consolidated, /18,5 €|18,50 €/);
  assert.match(consolidated, /COSTE CONSOLIDADO/);
});

test("Big Expansion panels render from validated history attributes and configured sensors", () => {
  const now = Date.now();
  const iso = minutes => new Date(now - minutes * 60000).toISOString();
  const historyAttributes = {
    current_session: {
      status: "charging",
      started_at: iso(10),
      curve_samples: [
        { at: iso(10), soc_pct: 40, power_kw: 6.5, energy_kwh: 1.0 },
        { at: iso(5), soc_pct: 41, power_kw: 7.0, energy_kwh: 1.6 },
        { at: iso(0), soc_pct: 42, power_kw: 7.2, energy_kwh: 2.2 },
      ],
    },
    vampire_drain: {
      status: "no_detectable_drain", energy_kwh_per_day: 0, soc_percent_per_day: 0,
      average_power_w: 0, window_hours: 24, sample_count: 24,
      windows: { "24h": { status: "no_detectable_drain", energy_kwh_per_day: 0, soc_percent_per_day: 0 } },
    },
    energy_efficiency: {
      status: "in_progress", estimated: false, ac_energy_kwh: 2.4,
      dc_energy_kwh: 2.1, losses_kwh: 0.3, efficiency_pct: 87.5,
    },
    charging_analytics: {
      session_count: 1,
      monthly: { "2026-12": { sessions: 1, energy_kwh: 20, known_cost: 2.2, average_energy_per_session_kwh: 20, average_duration_minutes: 60, average_efficiency_pct: 90, currency: "EUR" } },
      yearly: { "2026": { sessions: 1, energy_kwh: 20, known_cost: 2.2, currency: "EUR" } },
      session_comparisons: [],
    },
    sessions: [],
    latest_session: null,
  };
  const html = createCard({
    display_mode: "complete",
    entities: {
      status: "sensor.status",
      history: "sensor.history",
      soc_rate: "sensor.soc_rate",
      range_rate: "sensor.range_rate",
      vampire_drain: "sensor.vampire_drain",
      parked: "binary_sensor.parked",
      plugged: "binary_sensor.plugged",
    },
  }, {
    "sensor.status": { state: "charging", attributes: {} },
    "sensor.history": { state: "2.2", attributes: historyAttributes },
    "sensor.soc_rate": { state: "12.0", attributes: {} },
    "sensor.range_rate": { state: "100", attributes: {} },
    "sensor.vampire_drain": { state: "0", attributes: {} },
    "binary_sensor.parked": { state: "on", attributes: {} },
    "binary_sensor.plugged": { state: "off", attributes: {} },
  });
  assert.match(html, /Curva de carga/);
  assert.match(html, /Consumo de batería en reposo/);
  assert.match(html, /TODO OK · SIN CONSUMO DETECTABLE/);
  assert.match(html, /vampire-drain is-ok/);
  assert.match(html, /0 kWh/);
  assert.match(html, /Eficiencia de carga/);
  assert.match(html, /Análisis de cargas/);
  assert.match(html, /SOC\/h/);
  assert.match(html, /km\/h de autonomía/);
});


test("completed history rows expose an explicit domestic/public correction control", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "sensor.status", history: "sensor.history", profile_entry_id: "entry-1" },
  }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "idle", attributes: {
      sessions: [{
        session_id: "session-1",
        started_at: "2026-12-20T08:00:00+00:00",
        ended_at: "2026-12-20T09:00:00+00:00",
        location_type: "public",
        charging_type: "dc",
        classification_source: "automatic",
        energy_kwh: 20,
      }],
      latest_session: null,
    } },
  });
  assert.match(html, /session-location-select/);
  assert.match(html, /Doméstica/);
  assert.match(html, /Pública/);
  assert.match(source, /ev_charge_tracker\/correct_session_location/);
});


test("domestic history rows keep the editable type selector but hide public cost input", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "sensor.status", history: "sensor.history", profile_entry_id: "entry-1" },
  }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "idle", attributes: {
      sessions: [{
        session_id: "domestic-session-1",
        started_at: "2026-12-24T08:00:00+00:00",
        ended_at: "2026-12-24T09:00:00+00:00",
        location_type: "domestic",
        charging_type: "ac",
        energy_kwh: 18.5,
      }],
      latest_session: null,
    } },
  });
  assert.match(html, /session-location-select/);
  assert.doesNotMatch(html, /<input[^>]*class="public-cost-input"/);
});

test("completed public history rows expose an optional editable euro cost", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "sensor.status", history: "sensor.history", profile_entry_id: "entry-1" },
  }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "idle", attributes: {
      sessions: [{
        session_id: "public-session-1",
        started_at: "2026-12-24T08:00:00+00:00",
        ended_at: "2026-12-24T09:00:00+00:00",
        location_type: "public",
        charging_type: "dc",
        energy_kwh: 18.5,
        public_cost_eur: null,
      }],
      latest_session: null,
    } },
  });
  assert.match(html, /public-cost-input/);
  assert.match(html, /Coste público/);
  assert.match(html, /Pendiente/);
  assert.match(source, /ev_charge_tracker\/set_public_session_cost/);
  assert.match(source, /public_cost_eur/);
});


test("complete analytics separates domestic efficiency from public AC and DC costs", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "sensor.status", history: "sensor.history" },
  }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "idle", attributes: {
      sessions: [],
      latest_session: null,
      charging_analytics: {
        session_count: 3,
        monthly: {
          "2026-12": {
            sessions: 3, energy_kwh: 70, cost_eur: 20,
            efficiency_by_category: {
              domestic_ac: { efficiency_pct: 82.5, sessions: 2 },
              public_ac: { efficiency_pct: 90.0, sessions: 1 },
              public_dc: { efficiency_pct: 75.0, sessions: 1 },
            },
          },
        },
        yearly: {
          "2026": {
            sessions: 3, energy_kwh: 70, cost_eur: 20,
            efficiency_by_category: {
              domestic_ac: { efficiency_pct: 82.5, sessions: 2 },
              public_ac: { efficiency_pct: 90.0, sessions: 1 },
              public_dc: { efficiency_pct: 75.0, sessions: 1 },
            },
          },
        },
        session_comparisons: [
          { started_at: "2026-12-03T08:00:00+00:00", energy_kwh: 20, known_cost: 8, currency: "EUR", duration_seconds: 3600, soc_delta: 20, efficiency_pct: 90, efficiency_category: "public_ac" },
          { started_at: "2026-12-04T08:00:00+00:00", energy_kwh: 40, known_cost: 20, currency: "EUR", duration_seconds: 1800, soc_delta: 30, efficiency_pct: 75, efficiency_category: "public_dc" },
        ],
        charging_breakdown: {
          domestic: { sessions: 1, average_efficiency_pct: 91.2 },
          public: {
            sessions: 2, known_cost_eur: 28, average_cost_per_session_eur: 14,
            sessions_with_cost_pct: 100, efficiency_pct: null,
          },
          public_ac: { sessions: 1, average_cost_per_kwh_eur: 0.4, cost_per_100km_eur: 8 },
          public_dc: { sessions: 1, average_cost_per_kwh_eur: 0.5, cost_per_100km_eur: 10 },
          public_unknown: { sessions: 0 },
        },
      },
    } },
  });
  assert.match(html, /Doméstica y pública/);
  assert.match(html, /charge-type-card kind-domestic_ac/);
  assert.match(html, /charge-type-card kind-public_ac/);
  assert.match(html, /charge-type-card kind-public_dc/);
  assert.match(html, /Eficiencia por categoría/);
  assert.match(html, /Evolución anual/);
  assert.match(html, /data-analytics-period="month"/);
  assert.match(html, /data-analytics-period="year"/);
  assert.match(html, /91,2%/);
  assert.match(html, /Pública AC/);
  assert.match(html, /Pública DC/);
  assert.match(html, /Eficiencia 90% Pública AC/);
  assert.match(html, /Eficiencia 75% Pública DC/);
  assert.doesNotMatch(html, /Comparativa de sesiones recientes/);
  assert.ok(html.includes("0,4 €/kWh"));
  assert.ok(html.includes("0,5 €/kWh"));
  assert.match(html, /energía de entrada válida del cargador/);
  assert.doesNotMatch(html, /la eficiencia pública no se estima/);
});


test("public history labels partial OTA coverage and hides invalid energy values", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "sensor.status", history: "sensor.history" },
  }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "2", attributes: {
      sessions: [
        {
          session_id: "public-partial",
          started_at: "2026-12-22T08:00:00Z",
          ended_at: "2026-12-22T09:00:00Z",
          status: "completed",
          location_type: "public",
          charging_type: "dc",
          energy_valid: true,
          energy_kwh: 5,
          energy_measurement_status: "partial",
          energy_coverage_pct: 40,
          public_cost_eur: 10,
        },
        {
          session_id: "public-no-energy",
          started_at: "2026-12-23T08:00:00Z",
          ended_at: "2026-12-23T09:00:00Z",
          status: "completed",
          location_type: "public",
          charging_type: "ac",
          energy_valid: false,
          energy_kwh: 0,
          energy_measurement_status: "partial",
          energy_coverage_pct: 0,
          public_cost_eur: null,
        },
      ],
      latest_session: null,
      charging_analytics: { charging_breakdown: {} },
    } },
  });
  // _fmt intentionally trims insignificant trailing zeroes in es-ES.
  assert.match(html, /Medición parcial · cobertura 40%/);
  assert.match(html, /5 kWh/);
  assert.match(html, /Medición no disponible/);
  assert.doesNotMatch(html, /0(?:,0+)? kWh/);
});


test("public or unclassified sessions never fall back to legacy AC/DC efficiency", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "sensor.status", history: "sensor.history" },
  }, {
    "sensor.status": { state: "charging", attributes: {} },
    "sensor.history": { state: "charging", attributes: {
      current_session: {
        status: "charging",
        location_type: "public",
        charging_type: "unknown",
        energy_efficiency: {
          status: "available",
          efficiency_pct: 95.0,
          ac_energy_kwh: 20.0,
          dc_energy_kwh: 19.0,
        },
        categorized_energy_efficiency: {
          status: "unknown_category",
          category: null,
          efficiency_pct: null,
        },
      },
      latest_session: null,
      sessions: [],
    } },
  });

  assert.match(html, /TIPO DE CARGA NO CLASIFICADO/);
  assert.match(html, /SIN CLASIFICAR/);
  assert.doesNotMatch(html, /95(?:,0)?%/);
  assert.doesNotMatch(html, /Eficiencia de carga · AC\/DC/);
});

test("public efficiency without a validated charger meter shows the reason and never a legacy percentage", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "sensor.status", history: "sensor.history" },
  }, {
    "sensor.status": { state: "charging", attributes: {} },
    "sensor.history": { state: "charging", attributes: {
      current_session: {
        status: "charging",
        location_type: "public",
        charging_type: "dc",
        energy_efficiency: {
          status: "available",
          efficiency_pct: 95.0,
          ac_energy_kwh: 40.0,
          dc_energy_kwh: 38.0,
        },
        categorized_energy_efficiency: {
          status: "missing_input_energy",
          category: "public_dc",
          efficiency_pct: null,
          input_energy_kwh: null,
          battery_energy_kwh: 20.0,
          measurement_quality: "unavailable",
        },
      },
      latest_session: null,
      sessions: [],
    } },
  });

  assert.match(html, /PÚBLICA · DC/);
  assert.match(html, /ESPERANDO CONTADOR DEL CARGADOR/);
  assert.match(html, /La potencia OTA del coche no sustituye esa medida/);
  assert.doesNotMatch(html, /95(?:,0)?%/);
});


test("completed public session renders its own categorized efficiency result", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "idle", history: "sensor.history" },
  }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "idle", attributes: {
      current_session: null,
      latest_session: {
        status: "completed",
        location_type: "public",
        charging_type: "ac",
        categorized_energy_efficiency: {
          status: "available",
          category: "public_ac",
          efficiency_pct: 88.6,
          input_energy_kwh: 30.0,
          battery_energy_kwh: 26.58,
          losses_kwh: 3.42,
          estimated: true,
          measurement_quality: "validated",
        },
      },
      sessions: [],
    } },
  });

  assert.match(html, /PÚBLICA · AC/);
  assert.match(html, /88,6%|88\.6%/);
  assert.match(html, /ESTIMACIÓN POR SOC/);
});

test("paused public AC session keeps its category and does not expose a legacy efficiency", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "sensor.status", history: "sensor.history" },
  }, {
    "sensor.status": { state: "paused", attributes: {} },
    "sensor.history": { state: "paused", attributes: {
      current_session: {
        status: "paused",
        location_type: "public",
        charging_type: "ac",
        energy_efficiency: { status: "available", efficiency_pct: 96.0 },
        categorized_energy_efficiency: {
          status: "missing_input_energy",
          category: "public_ac",
          efficiency_pct: null,
          input_energy_kwh: null,
          battery_energy_kwh: 8.0,
          measurement_quality: "unavailable",
        },
      },
      latest_session: null,
      sessions: [],
    } },
  });

  assert.match(html, /PÚBLICA · AC/);
  assert.match(html, /ESPERANDO CONTADOR DEL CARGADOR/);
  assert.doesNotMatch(html, /96(?:,0)?%/);
});


test("completed public DC session is labeled as DC and uses only its own result", () => {
  const html = createCard({
    display_mode: "complete",
    entities: { status: "sensor.status", history: "sensor.history" },
  }, {
    "sensor.status": { state: "idle", attributes: {} },
    "sensor.history": { state: "idle", attributes: {
      current_session: null,
      latest_session: {
        status: "completed",
        location_type: "public",
        charging_type: "dc",
        energy_efficiency: { status: "available", efficiency_pct: 96.0 },
        categorized_energy_efficiency: {
          status: "available",
          category: "public_dc",
          efficiency_pct: 74.2,
          input_energy_kwh: 50.0,
          battery_energy_kwh: 37.1,
          losses_kwh: 12.9,
          estimated: true,
          measurement_quality: "validated",
        },
      },
      sessions: [],
    } },
  });

  assert.match(html, /PÚBLICA · DC/);
  assert.match(html, /74,2%|74\.2%/);
  assert.doesNotMatch(html, /96(?:,0)?%/);
});



test("unlinked legacy cards are retained, but exact history ownership migrates to the profile", async () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, {
    HTMLElement, customElements: { define: (name, constructor) => registry.set(name, constructor) }, window: {},
  });
  const editor = new (registry.get("ev-charge-tracker-card-editor"))();
  editor._config = { entities: { current_soc: "sensor.legacy_soc" } };
  editor.shadowRoot = { getElementById: () => null };
  editor._hass = { callWS: async () => ({ profiles: [{
    entry_id: "profile-1",
    entities: { history: "sensor.profile_history", current_soc: "sensor.profile_soc" },
  }] }) };
  editor._syncControls = () => {};
  editor._fireConfigChanged = () => {};
  await editor._loadProfiles(true);
  assert.equal(editor._config.profile_entry_id, undefined);
  assert.equal(editor._config.entities.current_soc, "sensor.legacy_soc");

  editor._config.entities.history = "sensor.profile_history";
  await editor._loadProfiles(true);
  assert.equal(editor._config.profile_entry_id, "profile-1");
  assert.equal(editor._config.profile_manual_override, false);
  assert.equal(editor._config.entities.current_soc, "sensor.profile_soc");
  editor._updateEntity("current_soc", "sensor.not_allowed");
  assert.equal(editor._config.entities.current_soc, "sensor.profile_soc", "linked editor rejects direct manual edits");
});

test("linked dashboards converge after profile edits, clear optional roles and preserve presentation", async () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = { innerHTML: "", querySelectorAll: () => [], querySelector: () => null }; return this.shadowRoot; }
  }
  runInNewContext(source, { HTMLElement, customElements: { define: (n,c) => registry.set(n,c) }, window: {} });
  const Card = registry.get("ev-charge-tracker-card");
  let profiles = [{ entry_id: "p1", entities: { status:"sensor.old_status", current_soc:"sensor.old_soc", range:"sensor.old_range", parked:"binary_sensor.old_parked", history:"sensor.old_history" }, battery_reference_capacity_kwh:81.9, battery_charging_efficiency:.8 }];
  const hass = { states: {}, callWS: async () => ({ profiles }) };
  const make = (display_mode, theme_mode) => {
    const card = new Card();
    card.setConfig({ profile_entry_id:"p1", profile_manual_override:true, display_mode, theme_mode, max_history:12, vehicle_visual_override:true, vehicle_visual:{visual_brand:"Custom"}, battery_capacity_kwh:123, soc_target_manual:70, entities:{current_soc:"sensor.stale", history:"sensor.wrong_history"} });
    card._hass = hass;
    return card;
  };
  const a=make("compact","light"), b=make("complete","dark");
  assert.equal(a.config.entities.current_soc,undefined,"unverified saved YAML must not be used by a linked card");
  await Promise.all([a._syncSelectedProfile(true),b._syncSelectedProfile(true)]);
  for (const card of [a,b]) {
    assert.equal(card.config.entities.current_soc,"sensor.old_soc");
    assert.equal(card.config.entities.history,"sensor.old_history");
    assert.equal(card.config.battery_reference_capacity_kwh,81.9);
    assert.equal(card.config.battery_capacity_kwh,undefined);
    assert.equal(card.config.soc_target_manual,undefined);
  }

  profiles = [{ entry_id:"p1", entities:{ status:"sensor.new_status", current_soc:"sensor.new_soc", range:null, history:"sensor.new_history", manual_finalize:"button.new_finish" }, battery_reference_capacity_kwh:0, battery_charging_efficiency:.9 },
              { entry_id:"p2", entities:{ current_soc:"sensor.other_car" } }];
  await Promise.all([a._syncSelectedProfile(true),b._syncSelectedProfile(true)]);
  for (const card of [a,b]) {
    assert.equal(card.config.entities.current_soc,"sensor.new_soc");
    assert.equal(card.config.entities.range,null);
    assert.equal(card.config.entities.parked,undefined);
    assert.equal(card.config.entities.history,"sensor.new_history");
    assert.equal(card.config.entities.manual_finalize,"button.new_finish");
    assert.equal(card.config.battery_reference_capacity_kwh,0);
    assert.equal(card.config.battery_charging_efficiency,.9);
    assert.equal(card.config.vehicle_visual.visual_brand,"Custom");
    assert.equal(card.config.max_history,12);
  }
  assert.equal(a.config.display_mode,"compact");
  assert.equal(b.config.display_mode,"complete");
  assert.equal(a.config.theme_mode,"light");
  assert.equal(b.config.theme_mode,"dark");
  a.setConfig({profile_entry_id:"p1", entities:{current_soc:"sensor.stale_again"}, display_mode:"balanced"});
  assert.equal(a.config.entities.current_soc,"sensor.new_soc");
  // A transient transport outage preserves the last verified profile.
  hass.callWS = async () => { throw Error("offline"); };
  await a._syncSelectedProfile(true);
  assert.equal(a.config.entities.current_soc,"sensor.new_soc");
  // A successful response showing a deleted profile must not mix in another vehicle.
  hass.callWS = async () => ({profiles:[profiles[1]]});
  await a._syncSelectedProfile(true);
  assert.equal(a.config.profile_entry_id,"p1");
  assert.deepEqual(Object.keys(a.config.entities),[]);
});

test("reached battery target is presented as no charging required", () => {
  assert.match(source, /No es necesario cargar: ya has alcanzado o superado tu objetivo/);
  assert.match(source, /NO NECESITA CARGA/);
});

test("last valid parked-drain estimate stays visible while a new sample window is collected", () => {
  assert.match(source, /ÚLTIMA ESTIMACIÓN · ACTUALIZANDO/);
  assert.match(source, /Último valor válido conservado desde/);
  assert.match(source, /Boolean\(vampireDrain\.observation_status\)/);
});


test("public DC session displays vehicle cable and power, not disconnected domestic wallbox", () => {
  const html = createCard({ entities: { status: "sensor.status", plugged: "binary_sensor.wallbox_cable", power: "sensor.wallbox_power", history: "sensor.history" } }, {
    "sensor.status": { state: "charging", attributes: {} },
    "binary_sensor.wallbox_cable": { state: "off", attributes: {} },
    "sensor.wallbox_power": { state: "0", attributes: { unit_of_measurement: "kW" } },
    "sensor.history": { state: "charging", attributes: { current_session: { status: "charging", location_type: "public", charging_type: "dc", public_vehicle_cable_connected: true, public_live_power_kw: 128.4 } } },
  });
  assert.match(html, /status active/);
  assert.match(html, /state-charging/);
  assert.match(html, /session-power-reading"><strong>128,40 <small>kW<\/small>/);
  assert.doesNotMatch(html, /Carga activa con cable desconectado/);
});

test("unknown public vehicle cable and power do not fall back to domestic signals", () => {
  const html = createCard({ entities: { status: "sensor.status", plugged: "binary_sensor.wallbox_cable", power: "sensor.wallbox_power", history: "sensor.history" } }, {
    "sensor.status": { state: "charging", attributes: {} },
    "binary_sensor.wallbox_cable": { state: "off", attributes: {} },
    "sensor.wallbox_power": { state: "4.5", attributes: { unit_of_measurement: "kW" } },
    "sensor.history": { state: "charging", attributes: { current_session: { status: "charging", location_type: "public", charging_type: "dc", public_vehicle_cable_connected: null, public_live_power_kw: null } } },
  });
  assert.match(html, /state-unavailable/);
  assert.match(html, /session-power-reading"><strong>— <small>kW<\/small>/);
  assert.doesNotMatch(html, /Carga activa con cable desconectado/);
});

test("public energy without a measured interval is unknown rather than zero", () => {
  const html = createCard({ entities: { status: "sensor.status", energy: "sensor.energy", history: "sensor.history" } }, {
    "sensor.status": { state: "charging", attributes: {} },
    "sensor.energy": { state: "0", attributes: { unit_of_measurement: "kWh" } },
    "sensor.history": { state: "charging", attributes: { current_session: { status: "charging", location_type: "public", charging_type: "dc", public_vehicle_cable_connected: true, public_live_power_kw: 128.4, energy_valid: false } } },
  });
  assert.match(html, /session-energy-reading"><strong>— <small>kWh<\/small>/);
  assert.match(html, /ENERGÍA REGISTRADA · VEHÍCULO/);
});

test("public curves render observed SOC, DC power, measured energy and optional ranges on the current and completed session", () => {
  const now = Date.now();
  const iso = minutes => new Date(now - minutes * 60000).toISOString();
  const samples = [
    { at: iso(12), public_curve_segment: 0, status: "charging", soc_pct: 20, soc_at: iso(12), power_kw: 128.4, power_at: iso(12), range_km: 100, range_at: iso(12), range_cltc_km: 150, range_cltc_at: iso(12) },
    { at: iso(6), public_curve_segment: 0, status: "charging", soc_pct: 32, soc_at: iso(6), power_kw: 120, power_at: iso(6), energy_kwh: 12.42, energy_at: iso(6), range_km: 160, range_at: iso(6), range_cltc_km: 200, range_cltc_at: iso(6) },
    { at: iso(0), public_curve_segment: 0, status: "charging", soc_pct: 44, soc_at: iso(0), power_kw: 110, power_at: iso(0), energy_kwh: 23.92, energy_at: iso(0), range_km: 220, range_at: iso(0), range_cltc_km: 250, range_cltc_at: iso(0) },
  ];
  const record = { location_type: "public", charging_type: "dc", started_at: iso(12), status: "charging", soc_start: 20, energy_valid: true, energy_kwh: 23.92, public_vehicle_cable_connected: true, public_live_power_kw: 110, public_live_soc_pct: 44, public_live_soc_at: iso(0), public_range_configured: true, public_live_range_km: 220, public_live_range_at: iso(0), curve_samples: samples };
  const entities = { status: "sensor.status", history: "sensor.history", current_soc: "sensor.home_soc", range: "sensor.home_range", soc_start: "sensor.start", soc_rate: "sensor.soc_rate", range_rate: "sensor.range_rate" };
  const states = { "sensor.status": { state: "charging", attributes: {} }, "sensor.history": { state: "0", attributes: { current_session: record } }, "sensor.home_soc": { state: "99", last_reported: iso(0), attributes: {} }, "sensor.home_range": { state: "999", last_reported: iso(0), attributes: { unit_of_measurement: "km" } }, "sensor.start": { state: "20", attributes: {} }, "sensor.soc_rate": { state: "120", attributes: {} }, "sensor.range_rate": { state: "600", attributes: {} } };
  let html = createCard({ entities }, states);
  assert.match(html, /Carga pública · telemetría del vehículo/);
  assert.match(html, /aria-label="Batería"/);
  assert.match(html, /aria-label="Potencia"/);
  assert.match(html, /aria-label="Energía"/);
  assert.match(html, /aria-label="Autonomía indicada"/);
  assert.match(html, /aria-label="Autonomía CLTC"/);
  assert.match(html, /23,92 kWh/);
  assert.match(html, /BATERÍA ACTUAL<\/div>\s*<div class="live-reading">44<small>%/);
  assert.match(html, /<div class="odo-reading">220 <small>km/);
  assert.match(html, /SOC\/h/);
  assert.match(html, /km\/h de autonomía/);
  const completed = { ...record, status: "completed", ended_at: iso(0), soc_end: 44 };
  states["sensor.status"] = {state:"idle", attributes:{}};
  states["sensor.history"] = {state:"1", attributes:{latest_session: completed}};
  html = createCard({ entities }, states);
  assert.match(html, /Carga pública · telemetría del vehículo/);
  assert.match(html, /23,92 kWh/);
});

test("public curve leaves OTA outages disconnected, deduplicates reports, and does not invent a zero for missing energy", () => {
  const start = "2026-12-27T10:00:00Z";
  const later = "2026-12-27T10:12:00Z";
  const end = "2026-12-27T10:13:00Z";
  const samples = [
    { at: start, public_curve_segment:0, status:"charging", power_kw:128.4, power_at:start, energy_kwh:null },
    { at: "2026-12-27T10:01:00Z", public_curve_segment:0, status:"charging", power_kw:128.4, power_at:start },
    { at: later, public_curve_segment:1, status:"charging", power_kw:70, power_at:later, energy_kwh:12, energy_at:later },
    { at: end, public_curve_segment:1, status:"charging", power_kw:60, power_at:end, energy_kwh:13, energy_at:end },
  ];
  const html = createCard({entities:{status:"sensor.status",history:"sensor.history"}}, {
    "sensor.status":{state:"idle",attributes:{}}, "sensor.history":{state:"1",attributes:{latest_session:{location_type:"public", status:"completed", started_at:start, ended_at:end, curve_samples:samples}}},
  });
  const powerPath = html.match(/aria-label="Potencia"><path d="([^"]+)"/)[1];
  assert.equal((powerPath.match(/M/g)||[]).length,2,"no line spans the OTA outage or restart");
  assert.equal((powerPath.match(/L/g)||[]).length,1,"new segment has only the observed interval");
  assert.match(html,/12–13 kWh/);
  assert.doesNotMatch(html,/0–13 kWh/);
});

test("a public history record with only legacy domestic samples shows an honest empty public curve", () => {
  const html = createCard({entities:{status:"sensor.status",history:"sensor.history"}}, {
    "sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{latest_session:{location_type:"public",status:"completed",curve_samples:[{at:"2026-12-27T10:00:00Z",power_kw:4.5},{at:"2026-12-27T10:05:00Z",power_kw:4.5}]}}},
  });
  assert.match(html,/No hay curva pública registrada/);
  assert.doesNotMatch(html,/aria-label="Potencia"><path/);
});

test("public manual cost is consistent in latest summary, history, chart and totals without fabricating price per kWh", () => {
  const record = { location_type:"public", charging_type:"dc", status:"completed", started_at:"2026-12-27T10:00:00Z", ended_at:"2026-12-27T10:30:00Z", soc_start:20, soc_end:45, energy_kwh:21.4, energy_valid:true, public_cost_eur:4.25, cost:null, cost_status:"unknown", currency:"USD", energy_input_valid:false };
  const make = (record, currency="EUR") => createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history",cost:"sensor.cost",profile_entry_id:"profile"}}, {
    "sensor.status":{state:"idle",attributes:{}},
    "sensor.cost":{state:"unknown",attributes:{currency}},
    "sensor.history":{state:"1",attributes:{latest_session:record,sessions:[record]}},
  });
  const html = make(record);
  assert.match(html,/4,25 €<\/strong><span>COSTE CONSOLIDADO/);
  assert.match(html,/ENERGÍA REGISTRADA · VEHÍCULO/);
  assert.match(html,/Coste por carga <span class="chart-subtitle">€ · últimas 1/);
  assert.match(html,/data-bar-value="4,25 €" data-bar-source="Coste público introducido"/);
  assert.match(html,/Coste total conocido<\/span><strong>4,25 €/);
  assert.match(html,/Coste medio<\/span><strong>—/);
  assert.match(html,/4,25 €<small class="">Coste<\/small>/);
  const metered = make({...record, energy_input_valid:true,energy_measurement_point_verified:true,measurement_quality:"validated",energy_input_kwh:25});
  assert.match(metered,/Coste medio<\/span><strong>0,17 €\/kWh/);
  const cleared = make({...record,public_cost_eur:null,energy_valid:false});
  assert.match(cleared,/—<\/strong><span>ENERGÍA REGISTRADA · VEHÍCULO/);
  assert.match(cleared,/COSTE NO DISPONIBLE/);
  assert.match(cleared,/Sin costes calculables todavía/);
  const free = make({...record,public_cost_eur:0});
  assert.match(free,/0 €<\/strong><span>COSTE CONSOLIDADO/);
  const nonEuro = make(record,"USD");
  assert.match(nonEuro,/4,25 €<\/strong><span>COSTE CONSOLIDADO/);
  assert.match(nonEuro,/4,25 €<small class="">Coste<\/small>/);
  assert.match(nonEuro,/Coste total conocido<\/span><strong>—/);
});

test("history owner metadata restores type and public cost controls to legacy cards with no profile selector", () => {
  const record={status:"completed",location_type:"public",charging_type:"ac",session_id:"same-timestamp",soc_start:30,soc_end:50,started_at:"2026-12-28T10:00:00Z",ended_at:"2026-12-28T11:00:00Z"};
  const states={"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{profile_entry_id:"actual-owner",sessions:[record],latest_session:record}}};
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},states);
  assert.match(html,/class="session-location-select"/);
  assert.match(html,/class="public-cost-input"/);
});

test("idle forecast explains a valid duration and ignores public sessions when learning home charging power", () => {
  const now=new Date().toISOString();
  const states={"sensor.status":{state:"idle",attributes:{}},"sensor.soc":{state:"69",last_reported:now,attributes:{unit_of_measurement:"%"}},"sensor.target":{state:"90",last_reported:now,attributes:{unit_of_measurement:"%"}},"sensor.history":{state:"2",attributes:{sessions:[
    {status:"completed",location_type:"public",average_power_kw:80},
    {status:"completed",location_type:"domestic",charging_type:"ac",average_power_source:"sensor",average_power_kw:4.42},
  ]}}};
  const config={display_mode:"complete",battery_reference_capacity_kwh:81.9,entities:{status:"sensor.status",current_soc:"sensor.soc",soc_target:"sensor.target",history:"sensor.history"}};
  const html=createCard(config,states);
  assert.match(html,/4 h 19 min restantes/);
  assert.match(html,/Estimación según la potencia de carga indicada/);
  assert.match(html,/Potencia aprendida: <strong>4,42 kW/);
  assert.doesNotMatch(html,/No se puede calcular la previsión/);
  states["sensor.soc"]={state:"unknown",attributes:{}};
  const missing=createCard(config,states);
  assert.match(missing,/No hay una lectura válida de batería/);
  assert.doesNotMatch(missing,/min restantes/);
});

test("history actions use the profile that owns the displayed sessions, not a stale configured ID", async () => {
  const registry=new Map();
  const buttons=[];
  const input={value:"4.25",setCustomValidity:()=>{}};
  const costButton={dataset:{sessionId:"same-timestamp"},addEventListener:(name,fn)=>buttons.push(fn),disabled:false};
  const typeSelect={dataset:{sessionId:"same-timestamp",locationType:"public"},value:"domestic",addEventListener:(name,fn)=>buttons.push(fn),disabled:false};
  class HTMLElement {
    attachShadow(){this.shadowRoot={innerHTML:"",querySelectorAll:sel=>sel===".public-cost-save"?[costButton]:sel===".session-location-select"?[typeSelect]:[],querySelector:sel=>sel.startsWith(".public-cost-input")?input:null};return this.shadowRoot}
  }
  runInNewContext(source,{HTMLElement,customElements:{define:(n,c)=>registry.set(n,c)},window:{}});
  const card=new (registry.get("ev-charge-tracker-card"))();
  card.setConfig({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history",profile_entry_id:"stale-id"}});
  const calls=[];
  card.hass={locale:{language:"es-ES"},states:{"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{profile_entry_id:"actual-owner",sessions:[{session_id:"same-timestamp",status:"completed",location_type:"public"}]}}},callWS:async msg=>{calls.push(msg);return {success:true}}};
  await buttons[0]();
  await buttons[1]();
  assert.equal(calls.length,2);
  assert.ok(calls.every(call=>call.entry_id==="actual-owner"));
});

test("old known SOC or target is retained but only recent readings confirm no charge is needed", () => {
  const now=new Date().toISOString();
  const old=new Date(Date.now()-24*60*60*1000).toISOString();
  const config={battery_capacity_kwh:81.9,entities:{status:"sensor.status",current_soc:"sensor.soc",soc_target:"sensor.target",history:"sensor.history"}};
  const states={"sensor.status":{state:"idle",attributes:{}},"sensor.soc":{state:"92",last_reported:old,attributes:{unit_of_measurement:"%"}},"sensor.target":{state:"90",last_reported:now,attributes:{unit_of_measurement:"%"}},"sensor.history":{state:"0",attributes:{forecast_freshness:{soc_seconds:600,target_seconds:300}}}};
  let html=createCard(config,states);
  assert.match(html,/92%/);
  assert.match(html,/POR CONFIRMAR/);
  assert.match(html,/Según la última lectura, se alcanzó el objetivo/);
  assert.doesNotMatch(html,/NO NECESITA CARGA/);
  states["sensor.soc"].last_reported=now;
  states["sensor.soc"].attributes.restored=true;
  html=createCard(config,states);
  assert.match(html,/92%/);
  assert.doesNotMatch(html,/NO NECESITA CARGA/);
  delete states["sensor.soc"].attributes.restored;
  states["sensor.target"].last_reported=old;
  html=createCard(config,states);
  assert.match(html,/90%/);
  assert.match(html,/Objetivo antiguo/);
  assert.doesNotMatch(html,/NO NECESITA CARGA/);
  states["sensor.target"].last_reported=now;
  html=createCard(config,states);
  assert.match(html,/NO NECESITA CARGA/);
  // A local helper is a stable setting, not periodically refreshed telemetry.
  config.entities.soc_target="input_number.target";
  states["input_number.target"]={state:"90",last_changed:old,attributes:{}};
  html=createCard(config,states);
  assert.match(html,/NO NECESITA CARGA/);
  // An unavailable or physically invalid target is never replaced with the manual fallback.
  config.entities.soc_target_manual=80;
  states["input_number.target"].state="unavailable";
  html=createCard(config,states);
  assert.doesNotMatch(html,/NO NECESITA CARGA/);
  assert.match(html,/Configura un objetivo de batería válido/);
});

test("old public SOC and range remain visible without using stale data for live progress", () => {
  const old=new Date(Date.now()-45*60*1000).toISOString();
  const html=createCard({entities:{status:"sensor.status",history:"sensor.history",soc_start:"sensor.start",current_soc:"sensor.home_soc",range:"sensor.home_range",soc_target_manual:90}},{
    "sensor.status":{state:"charging",attributes:{}},
    "sensor.start":{state:"20",attributes:{}},
    "sensor.home_soc":{state:"1",last_reported:new Date().toISOString(),attributes:{}},
    "sensor.home_range":{state:"10",attributes:{}},
    "sensor.history":{state:"0",attributes:{current_session:{status:"charging",location_type:"public",soc_start:20,public_live_soc_pct:null,public_live_soc_at:null,public_display_soc_pct:55,public_display_soc_at:old,public_range_configured:true,public_live_range_km:null,public_display_range_km:220,public_display_range_at:old}}},
  });
  assert.match(html,/55<small>%/);
  assert.match(html,/220/);
  assert.match(html,/Batería antigua/);
  assert.match(html,/Progreso hacia el objetivo no disponible/);
  assert.match(html,/soc-progress-fill" style="width:0%/);
  assert.doesNotMatch(html,/Objetivo alcanzado/);
});

test("uses a separate clearly labelled SOC energy fallback for a slow public session", () => {
  const started = "2026-12-29T18:32:00Z";
  const observed = "2026-12-29T18:47:00Z";
  const current = {
    location_type: "public", charging_type: "dc", status: "charging", started_at: started,
    energy_valid: false, energy_kwh: 0, soc_start: 73, public_live_soc_pct: 81,
    public_estimated_battery_energy_kwh: 6.552, public_estimated_battery_energy_at: observed,
    public_estimated_battery_energy_status: "in_progress", public_estimate_capacity_kwh: 81.9,
    curve_samples: [{ at: observed, public_curve_segment: 0, estimated_battery_energy_kwh: 6.552, estimated_battery_energy_at: observed }],
  };
  const config = { display_mode:"complete", entities: {status:"sensor.status", energy:"sensor.energy",history:"sensor.history"} };
  const states = {"sensor.status":{state:"charging",attributes:{}},
    "sensor.energy":{state:"unavailable",attributes:{unit_of_measurement:"kWh"}},
    "sensor.history":{state:"0",attributes:{current_session:current,sessions:[]}}};
  const html = createCard(config,states);
  assert.match(html,/≈ 6[.,]55 <small>kWh<\/small>/);
  assert.match(html,/ENERGÍA BATERÍA ESTIMADA · SOC/);
  assert.match(html,/No es energía medida por el cargador/);
  assert.match(html,/Energía batería estimada · kWh/);
  current.energy_valid = true;
  current.energy_kwh = 2.5;
  states["sensor.energy"].state = "2.5";
  const both = createCard(config,states);
  assert.match(both,/2[.,]5[0]? <small>kWh<\/small><\/strong><span>ENERGÍA REGISTRADA · VEHÍCULO/);
  assert.match(both,/≈ 6[.,]55 kWh · ENERGÍA BATERÍA ESTIMADA/);
  const completed = {...current, status:"completed", energy_valid:false, energy_kwh:0,
    soc_end:81, ended_at:observed, public_estimated_battery_energy_status:"final"};
  states["sensor.status"].state = "idle";
  states["sensor.history"].attributes = {latest_session:completed,sessions:[completed]};
  const history = createCard(config,states);
  assert.match(history,/≈ 6[.,]55 kWh · Batería estimada por SOC/);
  assert.match(history,/Medición no disponible/);
  assert.match(history,/Est\. batería/);
});

test("dashes sparse public observations, retains real points, and never bridges measured energy or pause segments", () => {
  const start = "2026-12-29T18:32:00Z";
  const late = "2026-12-29T18:43:00Z";
  const recent = "2026-12-29T18:46:00Z";
  const paused = "2026-12-29T19:00:00Z";
  const samples = [
    {at:start,public_curve_segment:0,soc_pct:73,soc_at:start,power_kw:43.57,power_at:start,energy_kwh:1,energy_at:start},
    {at:"2026-12-29T18:34:00Z",public_curve_segment:0,soc_pct:73,soc_at:start,power_kw:43.57,power_at:start},
    {at:late,public_curve_segment:0,soc_pct:83,soc_at:late,power_kw:33.27,power_at:late,energy_kwh:1.5,energy_at:late},
    {at:recent,public_curve_segment:0,soc_pct:85,soc_at:recent,power_kw:31,power_at:recent,energy_kwh:3,energy_at:recent},
    {at:paused,public_curve_segment:1,soc_pct:86,soc_at:paused,power_kw:20,power_at:paused,energy_kwh:4,energy_at:paused},
  ];
  const html=createCard({entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"charging",attributes:{}},
     "sensor.history":{state:"0",attributes:{current_session:{location_type:"public",status:"charging",started_at:start,curve_samples:samples}}}});
  const curve = label => html.match(new RegExp('aria-label="'+label+'"><path[^]*?</svg>'))[0];
  const power = curve("Potencia");
  assert.equal((power.match(/class="curve-gap"/g)||[]).length,1,"one guide only within a continuous segment");
  const dashed = power.match(/class="curve-gap" d="([^"]+)"/)[1];
  assert.equal((dashed.match(/M/g)||[]).length,1);
  assert.equal((dashed.match(/L/g)||[]).length,1);
  assert.equal((power.match(/class="curve-point"/g)||[]).length,4,"only the four real source timestamps");
  const solid = power.match(/<path d="([^"]+)"/)[1];
  assert.equal((solid.match(/L/g)||[]).length,1,"only the short measured interval is solid");
  assert.doesNotMatch(curve("Energía"),/class="curve-gap"/);
  assert.match(html,/Línea discontinua: más de 10 min sin lecturas/);
  assert.match(html,/La energía integrada no se extrapola/);
});

test("completed public receipt kWh is a separate optional input and labels estimated efficiency", () => {
  const receipt={location_type:"public",charging_type:"dc",status:"completed",session_id:"ticket",
    started_at:"2026-12-29T18:32:00Z",ended_at:"2026-12-29T19:00:00Z",soc_start:73,soc_end:90,
    energy_valid:false,energy_kwh:0,public_cost_eur:6,public_receipt_energy_kwh:15,
    categorized_energy_efficiency:{category:"public_dc",status:"available",input_energy_method:"manual_public_charger_receipt",
      measurement_quality:"user_reported",input_energy_kwh:15,battery_energy_kwh:13.923,losses_kwh:1.077,efficiency_pct:92.82,estimated:true}};
  const make=record=>createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{profile_entry_id:"owner",latest_session:record,sessions:[record]}}});
  const html=make(receipt);
  assert.match(html,/class="public-receipt-input"[^>]*value="15"/);
  assert.match(html,/class="public-receipt-saved" role="status">Guardado: 15 kWh/);
  assert.match(make({...receipt,public_receipt_energy_kwh:null}),/class="public-receipt-saved" role="status">Sin ticket guardado/);
  assert.match(make({...receipt,energy_input_kwh:17,energy_input_valid:true,energy_measurement_point_verified:true,measurement_quality:"validated"}),/class="public-receipt-saved" role="status">Guardado: 15 kWh/);
  assert.match(html,/TICKET MANUAL/);
  assert.match(html,/15 <small>kWh<\/small><\/strong><span>TICKET DEL CARGADOR/);
  assert.match(html,/92[.,]8%/);
  assert.match(html,/ENERGÍA EN BATERÍA · ESTIMADA/);
  assert.doesNotMatch(make({...receipt,location_type:"domestic"}),/class="public-receipt-input"/);
  assert.doesNotMatch(make({...receipt,status:"charging",ended_at:null}),/class="public-receipt-input"/);
});

test("receipt save action targets the history profile and supports clearing", async () => {
  const registry=new Map(), listeners=[], requests=[];
  const input={value:"15,2",dataset:{sessionId:"same-id"},setCustomValidity:()=>{},addEventListener:()=>{}};
  const button={dataset:{sessionId:"same-id"},disabled:false,closest:()=>({querySelector:()=>input}),
    addEventListener:(event,fn)=>listeners.push(fn)};
  class HTMLElement {
    attachShadow(){this.shadowRoot={innerHTML:"",querySelectorAll:s=>s===".public-receipt-save"?[button]:s===".public-receipt-input"?[input]:[],querySelector:()=>null};return this.shadowRoot;}
  }
  runInNewContext(source,{HTMLElement,customElements:{define:(n,c)=>registry.set(n,c)},window:{}});
  const card=new (registry.get("ev-charge-tracker-card"))();
  card.setConfig({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history",profile_entry_id:"wrong"}});
  card.hass={states:{"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{profile_entry_id:"actual-owner",sessions:[{session_id:"same-id",status:"completed",location_type:"public",ended_at:"2026-12-29T19:00:00Z"}]}}},
    callWS:async message=>{requests.push(message);return {success:true}}};
  await listeners[0]();
  input.value="1,2.3";
  await listeners.at(-1)();
  assert.equal(requests.length,1); // Ambiguous separators never clear or overwrite.
  input.value="12.75";
  await listeners.at(-1)();
  input.value="";
  await listeners.at(-1)();
  assert.equal(requests.length,3);
  assert.ok(requests.every(x=>x.type==="ev_charge_tracker/set_public_session_receipt_energy" && x.entry_id==="actual-owner" && x.session_id==="same-id"));
  assert.equal(requests[0].energy_kwh,15.2);
  assert.equal(requests[1].energy_kwh,12.75);
  assert.equal(requests[2].energy_kwh,null);
});

test("stale public data preserves an aged last power and marks session status uncertain without a green charging badge", () => {
  const old = new Date(Date.now()-20*60000).toISOString();
  const record={status:"charging",location_type:"public",charging_type:"dc",started_at:old,
    public_vehicle_cable_connected:null, public_live_power_kw:null,public_live_soc_pct:null,
    public_display_power_kw:33.27,public_display_power_at:old,public_display_soc_pct:83,public_display_soc_at:old,
    public_display_range_km:320,public_display_range_at:old,energy_valid:false};
  const html=createCard({entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"charging",attributes:{}},"sensor.history":{state:"0",attributes:{current_session:record}}});
  assert.match(html,/class="status warn"[^]*?Telemetría desactualizada/);
  assert.doesNotMatch(html,/class="status active"/);
  assert.match(html,/33[.,]27 <small>kW<\/small><\/strong><span>ÚLTIMA POTENCIA · hace 20 min/);
  assert.match(html,/Sesión abierta · esperando nueva telemetría/);
  assert.match(html,/Último SOC/);
});

test("ticket replaces partial or absent public energy in history, latest and chart without double counting", () => {
  const base={location_type:"public",charging_type:"dc",status:"completed",session_id:"ticket",
    started_at:"2026-12-29T18:32:00Z",ended_at:"2026-12-29T19:00:00Z",energy_valid:true,
    energy_kwh:12,energy_measurement_status:"partial",energy_coverage_pct:40,public_receipt_energy_kwh:25.5,
    public_estimated_battery_energy_kwh:20,public_estimated_battery_energy_status:"final",public_cost_eur:10};
  const unknown={...base,session_id:"unknown",charging_type:"unknown",energy_valid:false,energy_kwh:0,
    public_receipt_energy_kwh:16,started_at:"2026-12-28T18:32:00Z",ended_at:"2026-12-28T19:00:00Z"};
  const domestic={...base,location_type:"domestic",charging_type:"ac",session_id:"home",energy_kwh:8,energy_meter_complete:true,
    started_at:"2026-12-27T18:32:00Z",ended_at:"2026-12-27T19:00:00Z"};
  const make=record=>createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"3",attributes:{profile_entry_id:"owner",latest_session:record,sessions:[record,unknown,domestic]}}});
  const html=make(base);
  assert.match(html,/25[.,]5 <small>kWh<\/small><\/strong><span>TICKET DEL CARGADOR/);
  assert.match(html,/class="row-value">25[.,]5 kWh<small>Ticket del cargador/);
  assert.match(html,/class="row-value">16 kWh<small>Ticket del cargador/);
  assert.match(html,/class="row-value">8 kWh<small>Energía/);
  assert.match(html,/Energía total<\/span><strong>49[.,]5 kWh/);
  assert.match(html,/data-bar-value="25[.,]5 kWh" data-bar-source="Ticket del cargador"/);
  assert.match(html,/12 kWh · TELEMETRÍA DEL VEHÍCULO \(PARCIAL\)/);
  assert.match(make({...base,energy_input_kwh:27,energy_input_valid:true,energy_measurement_point_verified:true,measurement_quality:"validated"}),/27 <small>kWh<\/small><\/strong><span>CONTADOR DEL CARGADOR/);
  const cleared=make({...base,public_receipt_energy_kwh:null});
  assert.match(cleared,/12 <small>kWh<\/small><\/strong><span>ENERGÍA REGISTRADA · VEHÍCULO/);
  assert.match(cleared,/Energía total registrada<\/span><strong>36 kWh/);
});

test("public closure distinguishes observed end from later consolidation in the card", () => {
  const end="2026-12-29T18:13:00Z";
  const record={status:"completed",location_type:"public",charging_type:"dc",session_id:"late-close",
    started_at:"2026-12-29T18:00:00Z",ended_at:end,completed_at:"2026-12-29T18:34:00Z",
    public_end_observed_at:end,public_consolidation_delay_seconds:1260,soc_start:54,soc_end:80,
    energy_valid:true,energy_kwh:17,energy_measurement_status:"partial"};
  const config={display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history",duration:"sensor.duration"}};
  const html=createCard(config,{"sensor.status":{state:"idle",attributes:{}},"sensor.duration":{state:"13",attributes:{}},
    "sensor.history":{state:"1",attributes:{latest_session:record,sessions:[record]}}});
  assert.match(html,/Fin observado/);
  assert.match(html,/Consolidada:/);
  assert.match(html,/13 min/);
  const paused=createCard(config,{"sensor.status":{state:"paused",attributes:{}},"sensor.history":{state:"0",attributes:{current_session:{...record,status:"paused",ended_at:null,completed_at:null,soc_end:null},sessions:[]}}});
  assert.match(paused,/Transferencia detenida · esperando desconexión o reanudación/);
  assert.doesNotMatch(paused,/Consolidada:/);
});

test("history summary distinguishes full and partial known costs with explicit comparable coverage and currency", () => {
  const base={status:"completed",started_at:"2026-12-29T18:00:00Z",ended_at:"2026-12-29T19:00:00Z",energy_valid:true,currency:"EUR"};
  const records=[
    {...base,session_id:"public",location_type:"public",charging_type:"dc",public_receipt_energy_kwh:40,energy_kwh:12,public_cost_eur:20},
    {...base,session_id:"home",location_type:"domestic",charging_type:"ac",energy_kwh:20,cost:10,cost_status:"complete"},
    {...base,session_id:"partial",location_type:"domestic",energy_kwh:6,cost:null,known_cost:3,cost_status:"partial"},
    {...base,session_id:"missing",location_type:"domestic",energy_kwh:5,cost_status:"unknown"},
    {...base,session_id:"currency",location_type:"domestic",currency:"USD",energy_kwh:5,cost:99,cost_status:"complete"}
  ];
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"5",attributes:{profile_entry_id:"profile",sessions:records}}});
  assert.match(html,/Coste total conocido<\/span><strong>33 €/);
  assert.match(html,/Coste consolidado<\/span><strong>30 €/);
  assert.match(html,/Coste parcial conocido<\/span><strong>3 €/);
  assert.match(html,/Coste medio<\/span><strong>0,5 €\/kWh/);
  assert.match(html,/2 de 5 cargas con coste y energía válidos/);
  assert.match(html,/Las sesiones en otras monedas no se suman/);
  assert.match(html,/Pública · DC/);
  assert.match(html,/Doméstica · AC/);
  assert.match(html,/Doméstica · Tipo pendiente/);
  assert.match(html,/class="history-editor" data-editor-key="profile:public" >/);
  assert.match(html,/Detalles y editar ticket/);
});
test("public curve uses elapsed time of real observations and separate observed end marker", () => {
  const start="2026-12-29T18:00:00Z", end="2026-12-29T18:13:00Z", delayed="2026-12-29T18:34:00Z";
  const record={status:"completed",location_type:"public",charging_type:"dc",started_at:start,ended_at:end,completed_at:delayed,public_end_observed_at:end,public_consolidation_delay_seconds:1260,
    curve_samples:[{at:start,public_curve_segment:0,soc_pct:54,soc_at:start,power_kw:120,power_at:start},
      {at:delayed,public_curve_segment:0,soc_pct:80,soc_at:end,power_kw:0,power_at:end}]};
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{latest_session:record,sessions:[record]}}});
  const axis=html.match(/<div class="curve-axis" aria-label="Tiempo transcurrido">([^]*?)<\/div>/)[1];
  assert.match(axis,/13 min/);
  assert.doesNotMatch(axis,/34 min/);
  assert.match(html,/class="curve-end-marker" x1="320\.0"/);
  assert.equal((html.match(/class="curve-point"/g)||[]).length,4);
  assert.match(html,/Fin observado/);
});

test("long domestic curve retains full elapsed time and labels delayed SOC estimates", () => {
  const start="2026-12-30T00:48:00Z", end="2026-12-30T10:30:00Z", delayed="2026-12-30T10:31:30Z";
  const record={status:"completed",location_type:"domestic",charging_type:"ac",session_id:start,started_at:start,ended_at:end,soc_start:25,soc_end:71,
    soc_start_quality:"early_observation",soc_end_quality:"late_observation",curve_compacted:true,energy_kwh:41.16,energy_valid:true,
    curve_samples:[{at:"2026-12-30T00:56:00Z",soc_pct:25,power_kw:4.5,energy_kwh:.6},{at:end,soc_pct:70,power_kw:0,energy_kwh:41.16},{at:delayed,soc_pct:71}]};
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{latest_session:record,sessions:[record]}}});
  assert.match(html,/Batería inicial · aproximada/);
  assert.match(html,/Curva resumida/);
  const axis=html.match(/<div class="curve-axis" aria-label="Tiempo transcurrido">([^]*?)<\/div>/)[1];
  assert.match(axis,/584 min/);
  assert.match(html,/Fin observado/);
});

test("legacy truncated curve explains missing historical samples and the vertical end marker", () => {
  const start="2026-12-30T00:48:00Z", first="2026-12-30T05:26:00Z", end="2026-12-30T10:30:00Z";
  const record={status:"completed",location_type:"domestic",started_at:start,ended_at:end,curve_samples:[{at:first,soc_pct:49,power_kw:4.5,energy_kwh:21.02},{at:end,soc_pct:70,power_kw:0,energy_kwh:41.16}]};
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}}, {"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{latest_session:record,sessions:[record]}}});
  assert.match(html,/Datos históricos no disponibles/);
  assert.match(html,/Línea vertical discontinua: fin de carga observado/);
  assert.match(html,/class="curve-missing-region"/);
  assert.match(html,/data-curve-series="soc_pct"/);
  assert.match(html,/class="curve-tooltip" role="status"/);
  assert.match(html,/Toca la gráfica o pasa el cursor/);
  const path=html.match(/aria-label="Potencia"><path d="([^"]+)"/)[1];
  assert.equal((path.match(/M/g)||[]).length,2,"no solid line across unavailable interval");
  assert.doesNotMatch(path,/L/);
});

test("domestic SOC draws visual guides for slow reports but leaves missing history and meter gaps open", () => {
  const start = "2026-12-30T00:48:00Z", end = "2026-12-30T10:30:00Z";
  const record={status:"completed",location_type:"domestic",started_at:start,ended_at:end,curve_samples:[
    {at:"2026-12-30T05:26:00Z",soc_pct:49,power_kw:4.57,energy_kwh:21.02},
    {at:"2026-12-30T05:44:00Z",soc_pct:50,power_kw:4.55,energy_kwh:22.3},
    {at:"2026-12-30T06:06:00Z",soc_pct:52,power_kw:4.55,energy_kwh:24.0},
    {at:"2026-12-30T08:30:00Z",soc_pct:61,power_kw:4.5,energy_kwh:34.0},
    {at:end,soc_pct:70,power_kw:0,energy_kwh:41.16}
  ]};
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},{"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{latest_session:record,sessions:[record]}}});
  const series=key=>html.match(new RegExp('data-curve-series="'+key+'"[\\s\\S]*?</svg>'))[0];
  const soc=series("soc_pct"), guide=soc.match(/class="curve-gap" d="([^"]+)"/)[1];
  assert.equal((guide.match(/M/g)||[]).length,2,"only the 18- and 22-minute bounded SOC gaps get guides");
  assert.doesNotMatch(series("power_kw"),/class="curve-gap"/);
  assert.doesNotMatch(series("energy_kwh"),/class="curve-gap"/);
  assert.match(soc,/class="curve-missing-region"/);
  assert.match(html,/Guía entre muestras/);
  assert.match(html,/no son mediciones intermedias/);
});

test("unified history retains cost/receipt provenance and never publishes provisional estimated efficiency", () => {
  const domestic={session_id:"d",status:"completed",location_type:"domestic",charging_type:"ac",
    started_at:"2026-12-30T00:48:00Z",ended_at:"2026-12-30T10:30:00Z",duration_seconds:34920,
    energy_kwh:41.16,energy_valid:true,cost:8.26,cost_status:"complete",currency:"EUR",soc_start:31,soc_end:70,
    soc_start_quality:"provisional",categorized_energy_efficiency:{category:"domestic_ac",status:"available",estimated:true,efficiency_pct:77.6,input_energy_kwh:41.16,battery_energy_kwh:31.94}};
  const publicDC={session_id:"p",status:"completed",location_type:"public",charging_type:"dc",
    started_at:"2026-12-29T22:05:00Z",ended_at:"2026-12-29T22:18:00Z",duration_seconds:780,
    energy_kwh:17.29,energy_valid:true,public_receipt_energy_kwh:28.49,public_cost_eur:11.12,soc_start:54,soc_end:80,
    categorized_energy_efficiency:{category:"public_dc",status:"available",estimated:true,efficiency_pct:74.7,input_energy_kwh:28.49,battery_energy_kwh:21.29}};
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"2",attributes:{profile_entry_id:"profile",sessions:[domestic,publicDC],latest_session:domestic,
      charging_analytics:{session_count:2,session_comparisons:[{started_at:domestic.started_at,location_type:"domestic",charging_type:"ac",efficiency_pct:77.6,efficiency_category:"domestic_ac"},{started_at:publicDC.started_at,location_type:"public",charging_type:"dc",efficiency_pct:74.7,efficiency_category:"public_dc"}]}}}});
  assert.equal((html.match(/<div class="row">/g)||[]).length,2);
  assert.doesNotMatch(html,/Comparativa de sesiones recientes/);
  const rows=html.split('<div class="row">').slice(1);
  assert.match(rows[0],/9 h 42 min/);assert.match(rows[0],/SOC provisional/);
  assert.match(rows[0],/<small>Eficiencia<\/small><b>—<\/b>/);
  assert.match(rows[1],/28,49 kWh/);assert.match(rows[1],/Ticket del cargador/);
  assert.match(rows[1],/<small>Eficiencia est\.<\/small><b>74,7%<\/b>/);
  assert.match(rows[1],/13 min/);assert.match(rows[1],/Guardado: 28,49 kWh/);
  assert.match(html,/data-analytics-period="month"/);
  assert.match(html,/Filtrar histórico por periodo/);
});

test("uses release-versioned GIF URLs in the active scene and all ten legend previews", () => {
  assert.match(source, /sceneGifNames\[sceneName\] \+ "\?v=" \+ CARD_VERSION/);
  const legend = source.slice(source.indexOf("Estados visuales del cargador (10)")).split("Actualizar perfiles")[0];
  assert.equal((legend.match(/\.gif\?v=" \+ CARD_VERSION/g)||[]).length,10);
  assert.match(source,/\.vehicle-stage\.state-completed \.state-scene-image\{position:absolute/);
});

test("effective charging timer remains stable across pauses, and the total session time is separate", () => {
  const config={display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history",duration:"sensor.duration"}};
  const base={started_at:"2026-12-30T23:37:00Z",status:"paused",duration_basis:"effective",
    duration_seconds:27600,session_elapsed_seconds:37080,location_type:"domestic",charging_type:"ac"};
  const html=createCard(config,{"sensor.status":{state:"paused",attributes:{}},
    "sensor.duration":{state:"618",attributes:{}},
    "sensor.history":{state:"0",attributes:{current_session:base,sessions:[]}}});
  assert.match(html,/<strong>7 h 40 min<\/strong><span>Tiempo efectivo<\/span>/);
  assert.match(html,/Tiempo de sesión \(incluidas pausas\): 10 h 18 min/);
  const later=createCard(config,{"sensor.status":{state:"stop",attributes:{}},
    "sensor.duration":{state:"660",attributes:{}},
    "sensor.history":{state:"0",attributes:{current_session:{...base,status:"stop",session_elapsed_seconds:39600},sessions:[]}}});
  assert.match(later,/<strong>7 h 40 min<\/strong><span>Tiempo efectivo<\/span>/);
  assert.match(later,/Tiempo de sesión \(incluidas pausas\): 11 h 0 min/);
  const history={...base,status:"completed",ended_at:"2026-12-31T10:37:00Z",duration_basis:"effective_partial",session_elapsed_seconds:39600};
  const done=createCard(config,{"sensor.status":{state:"idle",attributes:{}},
    "sensor.duration":{state:"460",attributes:{}},
    "sensor.history":{state:"1",attributes:{latest_session:history,sessions:[history]}}});
  assert.match(done,/Tiempo efectivo registrado: 7 h 40 min/);
  assert.match(done,/Registro parcial del tiempo efectivo/);
  assert.match(done,/<small>Tiempo efectivo registrado<\/small><b>7 h 40 min<\/b>/);
});

test("historical AC/DC is independently editable for domestic and public sessions",()=>{
  const base={status:"completed",started_at:"2026-12-29T08:00:00Z",ended_at:"2026-12-29T09:00:00Z",energy_valid:true,energy_kwh:20,currency:"EUR"};
  const records=[
    {...base,session_id:"public-pending",location_type:"public",charging_type:"unknown",public_receipt_energy_kwh:28.49,public_cost_eur:11.12},
    {...base,session_id:"home-dc",location_type:"domestic",charging_type:"dc",charging_type_manually_corrected:true,cost:4,cost_status:"complete"},
    {...base,session_id:"home-unknown",location_type:"domestic",charging_type:"unknown",cost:4,cost_status:"complete"},
    {...base,session_id:"location-unknown",location_type:"unknown"},
  ];
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"4",attributes:{profile_entry_id:"profile",sessions:records}}});
  assert.equal((html.match(/<select class="session-charging-type-select"/g)||[]).length,3);
  assert.match(html,/data-session-id="public-pending" data-charging-type="unknown" aria-label="Corregir tipo AC\/DC"/);
  assert.match(html,/data-session-id="home-dc" data-charging-type="dc" aria-label="Corregir tipo AC\/DC"/);
  assert.match(html,/Doméstica · DC · Corregida/);
  assert.match(html,/charge-type-card kind-domestic_dc/);
  assert.match(html,/option value="domestic_dc"/);
  assert.match(html,/Doméstica · tipo pendiente/);
  assert.match(html,/Guardado: 28,49 kWh/);
  assert.match(html,/11,12 €/);
});

test("AC/DC correction targets the actual owning profile, and failures restore selection",async()=>{
  const registry=new Map(), listeners=[], messages=[], validity=[];
  const select={dataset:{sessionId:"same-timestamp",chargingType:"unknown"},value:"dc",
    addEventListener:(name,fn)=>listeners.push(fn),disabled:false,setCustomValidity:message=>validity.push(message),reportValidity:()=>{}};
  class HTMLElement{
    attachShadow(){this.shadowRoot={innerHTML:"",querySelectorAll:sel=>sel===".session-charging-type-select"?[select]:[],querySelector:()=>null};return this.shadowRoot}
  }
  runInNewContext(source,{HTMLElement,customElements:{define:(n,c)=>registry.set(n,c)},window:{}});
  const card=new (registry.get("ev-charge-tracker-card"))();
  card.setConfig({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history",profile_entry_id:"wrong"}});
  let fail=true;
  card.hass={locale:{language:"es-ES"},states:{"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{profile_entry_id:"owner",sessions:[{session_id:"same-timestamp",status:"completed",ended_at:"2026-12-29T09:00:00Z",location_type:"public",charging_type:"unknown"}]}}},callWS:async msg=>{messages.push(msg);if(fail)throw Error("rejected");return {success:true}}};
  await listeners[0]();
  assert.equal(select.value,"unknown");assert.equal(select.disabled,false);assert.match(validity.at(-1),/No se ha podido guardar/);
  fail=false;select.value="ac";
  await listeners[0]();
  assert.equal(select.dataset.chargingType,"ac");
  assert.equal(messages.length,2);
  assert.ok(messages.every(msg=>msg.type==="ev_charge_tracker/correct_session_charging_type"&&msg.entry_id==="owner"&&msg.session_id==="same-timestamp"));
  assert.equal(messages[1].charging_type,"ac");
});

test("confirmed domestic transfer end marker is separate from later disconnect and consolidation", () => {
  const start="2026-12-30T22:37:00Z", stop="2026-12-31T06:17:00Z", end="2026-12-31T16:48:00Z", completed="2026-12-31T16:53:00Z";
  const record={status:"completed",location_type:"domestic",charging_type:"ac",session_id:start,
    started_at:start,ended_at:end,completed_at:completed,domestic_transfer_end_at:stop,soc_start:52,soc_end:90,
    soc_end_quality:"confirmed",energy_kwh:34.53,energy_valid:true,cost:6.93,
    curve_samples:[{at:start,soc_pct:52,power_kw:4.5,energy_kwh:0},
      {at:stop,soc_pct:89,power_kw:0,energy_kwh:34.53},{at:"2026-12-31T06:28:41Z",soc_pct:90,power_kw:0,energy_kwh:34.53},
      {at:end,soc_pct:90,power_kw:0,energy_kwh:34.53}]};
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},
    {"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"1",attributes:{latest_session:record,sessions:[record]}}});
  const marker=Number(html.match(/class="curve-end-marker" x1="([^"]+)"/)[1]);
  assert.ok(Math.abs(marker-(460/1091*320))<0.1);
  assert.match(html,/Fin de transferencia:/);
  assert.match(html,/Desconexión o fin de sesión:/);
  assert.match(html,/Consolidada:/);
  assert.doesNotMatch(html,/Batería final · provisional/);
});


test("battery health explicitly distinguishes assumption range and BMS source", () => {
  const config={display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history",battery_health_soh:"sensor.soh",battery_health_capacity:"sensor.capacity",battery_health_degradation:"sensor.loss",battery_health_confidence:"sensor.confidence"}};
  const states={"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"idle",attributes:{sessions:[]}},
    "sensor.soh":{state:"88.8",attributes:{method:"charger_assumption",soh_range_pct:[77,101],capacity_range_kwh:[63,83],nominal_within_range:true,efficiency_assumption:0.8,dispersion_pct:2,sample_span_days:30}},
    "sensor.capacity":{state:"72.7",attributes:{}},"sensor.loss":{state:"9.2",attributes:{}},"sensor.confidence":{state:"low",attributes:{}}};
  let html=createCard(config,states);
  assert.match(html,/SOH orientativo/);
  assert.match(html,/Rango orientativo: 77(?:[,.]0)?–101(?:[,.]0)? %/);
  assert.match(html,/La capacidad nominal está dentro del rango/);
  assert.match(html,/No es un intervalo de confianza estadístico/);
  states["sensor.soh"]={state:"97",attributes:{method:"bms_reported",bms_observed_at:"2026-12-30T00:00:00+00:00"}};
  states["sensor.confidence"]={state:"bms_reported",attributes:{}};
  html=createCard(config,states);
  assert.match(html,/SOH del BMS/);
  assert.match(html,/BMS · Última lectura/);
  assert.doesNotMatch(html,/Rango orientativo:/);
});

test("home forecast uses the actual effective duration and never learns from public or unknown sessions", () => {
  const now=new Date().toISOString();
  const config={battery_reference_capacity_kwh:81.9,battery_charging_efficiency:.9,entities:{status:"sensor.status",history:"sensor.history",current_soc:"sensor.soc",soc_target:"sensor.target"}};
  const home={status:"completed",location_type:"domestic",charging_type:"ac",energy_valid:true,energy_meter_complete:true,
    energy_kwh:34.53,effective_duration_seconds:27600,session_elapsed_seconds:65460,duration_basis:"effective",
    average_power_kw:1.9,average_power_source:"energy_time_estimate"};
  const states={"sensor.status":{state:"idle",attributes:{}},"sensor.soc":{state:"52",last_reported:now,attributes:{unit_of_measurement:"%"}},
    "sensor.target":{state:"90",last_reported:now,attributes:{unit_of_measurement:"%"}},
    "sensor.history":{state:"4",attributes:{sessions:[
      {...home,location_type:"public",charging_type:"dc",energy_kwh:400},
      {...home,location_type:"unknown",energy_kwh:250},
      home, {...home,charging_type:"dc",energy_kwh:200},
    ]}}};
  const html=createCard(config,states);
  assert.match(html,/Potencia aprendida: <strong>4,50 kW/);
  assert.match(html,/7 h 41 min restantes|7 h 40 min restantes/);
  states["sensor.history"].attributes.sessions=[{...home,energy_meter_complete:false},{...home,duration_basis:"effective_partial"}];
  assert.match(createCard(config,states),/Potencia manual · respaldo: <strong>7,40 kW/);
});

test("observed domestic AC SOC rate bypasses fixed charging efficiency only for comparable complete sessions", () => {
  const now=new Date().toISOString();
  const row={status:"completed",location_type:"domestic",charging_type:"ac",average_power_source:"sensor",average_power_kw:4.5,forecast_ac_soc_rate:5};
  const config={battery_reference_capacity_kwh:81.9,battery_charging_efficiency:.8,entities:{status:"sensor.status",history:"sensor.history",current_soc:"sensor.soc",soc_target:"sensor.target"}};
  const states={"sensor.status":{state:"idle",attributes:{}},"sensor.soc":{state:"50",last_reported:now,attributes:{unit_of_measurement:"%"}},
    "sensor.target":{state:"90",last_reported:now,attributes:{unit_of_measurement:"%"}},
    "sensor.history":{state:"2",attributes:{sessions:[{...row,session_id:"a"},{...row,session_id:"b"}]}}};
  const html=createCard(config,states);
  assert.match(html,/8 h(?: 0 min)? restantes/);
  assert.match(html,/Ritmo SOC observado · 2 cargas AC/);
  states["sensor.history"].attributes.power_source_mode="manual";
  assert.doesNotMatch(createCard(config,states),/Ritmo SOC observado · 2 cargas AC/);
  states["sensor.history"].attributes.power_source_mode="automatic";
  states["sensor.history"].attributes.sessions[1].average_power_kw=11;
  assert.doesNotMatch(createCard(config,states),/Ritmo SOC observado · 2 cargas AC/);
});

test("DC forecast learns taper across real bands and labels uncovered portions; never uses AC or duplicate sessions", () => {
  const now=new Date().toISOString(), started=new Date(Date.now()-600000).toISOString();
  const config={battery_reference_capacity_kwh:81.9,battery_charging_efficiency:.9,soc_target:80,entities:{status:"sensor.status",history:"sensor.history"}};
  const current={status:"charging",location_type:"public",charging_type:"dc",started_at:started,
    public_vehicle_cable_connected:true,public_live_soc_pct:60,public_live_soc_at:now,public_live_power_kw:140,public_live_power_at:now};
  const row={status:"completed",location_type:"public",charging_type:"dc",dc_forecast_bands:{"60":20,"65":30,"70":60,"75":90}};
  const states={"sensor.status":{state:"charging",attributes:{}},"sensor.history":{state:"2",attributes:{current_session:current,sessions:[{...row,session_id:"a"},{...row,session_id:"b"}]}}};
  const html=createCard(config,states);
  assert.match(html,/17 min restantes/); // 5*(20+30+60+90)/60 = 16.67, rounded.
  assert.match(html,/Curva DC histórica · 100% del recorrido observado/);
  states["sensor.history"].attributes.sessions[1]={...row,session_id:"a"};
  assert.doesNotMatch(createCard(config,states),/Curva DC histórica/);
  states["sensor.history"].attributes.sessions[1]={...row,session_id:"b",charging_type:"ac"};
  assert.doesNotMatch(createCard(config,states),/Curva DC histórica/);
  states["sensor.history"].attributes.sessions[1]={...row,session_id:"b",dc_forecast_bands:{"60":20,"65":30}};
  assert.match(createCard(config,states),/50% del recorrido observado · resto a ritmo actual/);
  current.status="paused";
  states["sensor.status"].state="paused";
  assert.doesNotMatch(createCard(config,states),/min restantes/);
});

test("public AC uses fresh observed SOC rate for current segment only", () => {
  const now=new Date().toISOString(), started=new Date(Date.now()-600000).toISOString();
  const config={battery_reference_capacity_kwh:81.9,battery_charging_efficiency:.9,soc_target:80,entities:{status:"sensor.status",history:"sensor.history",soc_rate:"sensor.rate"}};
  const current={status:"charging",location_type:"public",charging_type:"ac",started_at:started,
    public_vehicle_cable_connected:true,public_live_soc_pct:60,public_live_soc_at:now,public_live_power_kw:11,public_live_power_at:now};
  const states={"sensor.status":{state:"charging",attributes:{}},"sensor.rate":{state:"8",last_reported:now,attributes:{unit_of_measurement:"%/h"}},"sensor.history":{state:"0",attributes:{current_session:current,sessions:[]}}};
  assert.match(createCard(config,states),/2 h 30 min restantes/);
  assert.match(createCard(config,states),/Ritmo SOC observado · carga actual/);
  states["sensor.rate"].last_reported=new Date(Date.now()-20*60000).toISOString();
  assert.doesNotMatch(createCard(config,states),/Ritmo SOC observado · carga actual/);
});

test("live power uses time-weighted readings above 100 kW and excludes old zero-power segments", () => {
  const reg=new Map(); class HTMLElement {}
  const ctx={HTMLElement,customElements:{define:(n,c)=>reg.set(n,c)},window:{}};
  runInNewContext(source,ctx);
  const now=Date.now();
  const rows=[[120,0],[90,140],[60,120],[0,120]].map(([age,p])=>({at:new Date(now-age*1000).toISOString(),power_kw:p}));
  assert.equal(ctx.chargeTrackRecentPower(rows,now), (130*30+120*60)/90);
  assert.equal(ctx.chargeTrackRecentPower([...rows,{at:new Date(now).toISOString(),power_kw:0}],now),null);
  assert.equal(ctx.chargeTrackRecentPower(rows,now+181000),null);
});

test("HA calendar buckets preserve midnight around new year, summer and DST transitions",()=>{
  const context={HTMLElement:class{},customElements:{define(){}},window:{}};
  runInNewContext(source,context);
  const calendar=context.chargeTrackCalendar({config:{time_zone:"Europe/Madrid"}});
  for(const [stamp,expected] of [
    ["2026-12-31T23:00:00Z","2027-01-01"],
    ["2027-06-30T22:00:00Z","2027-07-01"],
    ["2027-03-27T23:00:00Z","2027-03-28"],
    ["2027-03-28T22:00:00Z","2027-03-29"],
    ["2027-10-30T22:00:00Z","2027-10-31"],
    ["2027-10-31T23:00:00Z","2027-11-01"],
  ]) assert.equal(calendar(Date.parse(stamp)),expected);
  assert.equal(calendar("invalid"),"");
  assert.equal(context.chargeTrackConsecutive("2027-03-28","2027-03-29",false),true);
  const rows=context.chargeTrackBucketRows([
    {start:"2026-12-31T23:00:00Z",state:10},
    {start:Date.parse("2027-01-01T23:00:00Z"),state:12},
    {start:"invalid",state:1000},
    {start:"2026-12-31T23:15:00Z",state:11},
  ],calendar,false);
  assert.equal(rows.size,2);
  assert.equal(rows.get("2027-01-01").state,11);
});

test("consumption chart uses HA dates and rejects hidden counter reset, labels charging input separately",()=>{
  const registry=new Map();
  class FixedDate extends Date { constructor(...args){super(...(args.length?args:["2027-01-04T12:00:00Z"]));} static now(){return Date.parse("2027-01-04T12:00:00Z");} }
  runInNewContext(source,{Date:FixedDate,HTMLElement:class{},customElements:{define:(n,c)=>registry.set(n,c)},window:{}});
  const card=new (registry.get("ev-charge-tracker-card"))();
  card.config={consumption_energy_basis:"charger"};
  card._hass={config:{time_zone:"Europe/Madrid"},locale:{language:"es-ES"},states:{
    "sensor.energy":{attributes:{unit_of_measurement:"kWh"}},"sensor.odo":{attributes:{unit_of_measurement:"km"}}
  }};
  const stamps=["2026-12-31T23:00:00Z","2027-01-01T23:00:00Z","2027-01-02T23:00:00Z","2027-01-03T23:00:00Z"];
  card._consumptionHistory={
    "sensor.energy":stamps.map((start,i)=>({start,state:[100,110,120,130][i],sum:[50,60,90,100][i]})),
    "sensor.odo":stamps.map((start,i)=>({start,state:[1000,1050,1100,1150][i],sum:[500,550,600,650][i]}))
  };
  const markup=card._consumptionChartMarkup({consumption_total_energy:"sensor.energy",consumption_total_mileage:"sensor.odo"},"30d");
  assert.equal((markup.match(/data-series='Energía de recarga \/ 100 km'/g)||[]).length,2);
  assert.match(markup,/no equivale al consumo de conducción/);
  assert.doesNotMatch(markup,new RegExp("data-time='"+Date.parse(stamps[2])+"' data-series='Energía"));
  assert.match(markup,new RegExp("data-time='"+Date.parse(stamps[1])+"' data-series='Energía de recarga / 100 km' data-value='20'"));
});

test("coverage separates complete charger/ticket, partial meter, OTA and missing without counting OTA twice",()=>{
  const base={status:"completed",ended_at:"2027-01-02T00:00:00Z",currency:"EUR",energy_valid:true};
  const rows=[
    {...base,session_id:"t",started_at:"2027-01-01T00:00:00Z",location_type:"public",charging_type:"dc",public_receipt_energy_kwh:28.49,energy_kwh:11,public_cost_eur:10},
    {...base,session_id:"p",started_at:"2027-01-01T01:00:00Z",location_type:"public",charging_type:"ac",energy_kwh:9,public_cost_eur:4},
    {...base,session_id:"h",started_at:"2027-01-01T02:00:00Z",location_type:"domestic",charging_type:"ac",energy_meter_complete:true,energy_kwh:34.53,cost:6.93,cost_status:"complete"},
    {...base,session_id:"q",started_at:"2027-01-01T03:00:00Z",location_type:"domestic",charging_type:"ac",energy_meter_complete:false,energy_kwh:5,cost:2,cost_status:"complete"},
    {...base,session_id:"m",started_at:"2027-01-01T04:00:00Z",location_type:"domestic",energy_valid:false,energy_kwh:0,currency:null,known_cost:99,cost_status:"partial"}
  ];
  const html=createCard({display_mode:"complete",entities:{status:"sensor.status",history:"sensor.history"}},{"sensor.status":{state:"idle",attributes:{}},"sensor.history":{state:"5",attributes:{sessions:rows}}});
  assert.match(html,/Cargador\/ticket completo: 2\/5 cargas · 63 kWh/);
  assert.match(html,/Sólo telemetría: 9 kWh/);
  assert.match(html,/Contador parcial: 5 kWh/);
  assert.match(html,/Sin dato: 1/);
  assert.match(html,/2 de 5 cargas con coste y energía válidos/);
  assert.match(html,/1 cargas sin divisa registrada/);
  assert.match(html,/Coste medio<\/span><strong>0,269 €\/kWh/);
});

test("linked read-only history remains visible without mutation controls", async () => {
  const item = {session_id:"public-1", status:"completed", location_type:"public", charging_type:"dc",
    started_at:"2026-12-29T08:00:00Z", ended_at:"2026-12-29T08:30:00Z", energy_kwh:20,
    public_receipt_energy_kwh:20, public_cost_eur:8, soc_start:30, soc_end:54};
  const states = {"sensor.status":{state:"idle",attributes:{}},
    "sensor.history":{state:"1",attributes:{profile_entry_id:"profile",sessions:[item]}}};
  const config = {display_mode:"complete",profile_entry_id:"profile",entities:{status:"sensor.status",history:"sensor.history"}};
  const registry = new Map();
  class HTMLElement {
    attachShadow() { this.shadowRoot = {innerHTML:"",querySelectorAll:()=>[],querySelector:()=>null}; return this.shadowRoot; }
  }
  runInNewContext(source,{HTMLElement,customElements:{define:(n,c)=>registry.set(n,c)},window:{}});
  const card = new (registry.get("ev-charge-tracker-card"))();
  card.setConfig(config);
  let allowed = true;
  card._hass = {states, locale:{language:"es-ES"},callWS:async()=>({profiles:[{entry_id:"profile",entities:config.entities,can_edit_history:allowed}]})};
  card._syncSelectedProfile(true);
  await card._profileSyncPromise;
  const writable = card.shadowRoot.innerHTML;
  allowed = false;
  card._syncSelectedProfile(true);
  await card._profileSyncPromise;
  const readonly = card.shadowRoot.innerHTML;
  for (const control of ["session-location-select","session-charging-type-select","public-cost-input","public-receipt-input"]) {
    assert.match(writable,new RegExp('<(?:select|input)[^>]*class="'+control+'"'));
    assert.doesNotMatch(readonly,new RegExp('<(?:select|input)[^>]*class="'+control+'"'));
  }
  assert.match(readonly,/Detalles de la carga/);
});

test("auto-registered and manually registered resources do not redefine custom elements", () => {
  const registry = new Map(), window = {};
  const elements = { get:name=>registry.get(name), define:(name,constructor)=>{
    assert.ok(!registry.has(name),"duplicate registration"); registry.set(name,constructor);
  }};
  for(let i=0;i<2;i++) runInNewContext(source,{HTMLElement:class {}, customElements:elements, window});
  assert.equal(registry.size,2);
  assert.equal(window.customCards.filter(card=>card.type==="ev-charge-tracker-card").length,1);
});

test("English display changes labels without changing configured entities, user names, values or IDs", async () => {
  const registry = new Map();
  class HTMLElement {
    attachShadow(){this.shadowRoot={innerHTML:"",querySelectorAll:()=>[],querySelector:()=>null};return this.shadowRoot;}
  }
  runInNewContext(source,{HTMLElement,customElements:{define:(n,c)=>registry.set(n,c)},window:{}});
  const card=new (registry.get("ev-charge-tracker-card"))();
  const status="sensor.carga_personal",history="sensor.history",soc="sensor.bateria";
  const config={name:"Mi vehículo · Carga pública",display_mode:"complete",entities:{status,history,current_soc:soc}};
  const record={session_id:"Carga pública",status:"completed",location_type:"public",charging_type:"dc",
    started_at:"2026-12-29T08:00:00Z",ended_at:"2026-12-29T08:30:00Z",energy_valid:true,energy_kwh:20,public_receipt_energy_kwh:20,public_cost_eur:8,soc_start:30,soc_end:54};
  const states={[status]:{state:"idle",attributes:{}},[history]:{state:"1",attributes:{profile_entry_id:"profile",sessions:[record],latest_session:record}},[soc]:{state:"54",attributes:{unit_of_measurement:"%"},last_reported:new Date().toISOString()}};
  card.setConfig(config);
  card.hass={locale:{language:"es-ES"},states};
  const spanish=card.shadowRoot.innerHTML;
  assert.match(spanish,/BATERÍA ACTUAL/);
  assert.match(spanish,/Histórico de cargas/);
  assert.match(spanish,/data-session-id="Carga pública"/);
  card.hass={locale:{language:"en-US"},states};
  const english=card.shadowRoot.innerHTML;
  assert.match(english,/CURRENT BATTERY/);
  assert.match(english,/Charging history/);
  assert.match(english,/Public cost/);
  assert.match(english,/data-session-id="Carga pública"/);
  assert.match(english,/<h2>Mi vehículo · Carga pública<\/h2>/);
  assert.doesNotMatch(english,/BATERÍA ACTUAL|Histórico de cargas/);
  assert.deepEqual(JSON.parse(JSON.stringify(card.config.entities)),config.entities);
  card.hass={locale:{language:"es-ES"},states};
  assert.equal(card.shadowRoot.innerHTML,spanish);
});

test("English fallback for other HA locales does not translate data attributes or user-supplied values", () => {
  const ctx={HTMLElement:class{},customElements:{define(){}},window:{}};
  runInNewContext(source+'\nwindow.ctLocalize=chargeTrackMarkup;',ctx);
  const html='<style>.title{content:"Cargando"}</style><h2>Mi vehículo</h2><span data-ct-literal>Precio fijo</span><button data-session-id="Carga pública" value="Guardar" aria-label="Guardar">Guardar</button>';
  const spanish=ctx.window.ctLocalize(html,{locale:{language:"es-ES"}});
  assert.equal(spanish,html);
  const en=ctx.window.ctLocalize(html,{locale:{language:"de-DE"}});
  assert.match(en,/<style>\.title\{content:"Cargando"\}<\/style>/);
  assert.match(en,/<h2>Mi vehículo<\/h2>/);
  assert.match(en,/<span data-ct-literal>Precio fijo<\/span>/);
  assert.match(en,/data-session-id="Carga pública" value="Guardar" aria-label="Save">Save<\/button>/);
});

test("the documented English catalog contains normalized translations with locale-safe HTML output", () => {
  const ctx={HTMLElement:class{},customElements:{define(){}},window:{}};
  runInNewContext(source+'\nwindow.ctLocalize=chargeTrackMarkup;',ctx);
  const html='<section aria-label="Curva de carga"><span>Evolución de autonomía</span><span>3 min restantes</span><span>4 de 5 sesiones analizadas válidas. Las estimaciones requieren al menos 3 sesiones independientes comparables. Los datos del BMS prevalecen cuando están disponibles.</span></section>';
  const en=ctx.window.ctLocalize(html,{locale:{language:"en-US"}});
  assert.match(en,/aria-label="Charging curve"/);
  assert.match(en,/Range history/);
  assert.match(en,/3 min remaining/);
  assert.match(en,/4 of 5 valid sessions analyzed/);
});


test("renders operational diagnostics completely in English and retains the original Spanish, including legacy history", () => {
  const fixtures = [
    ["Esperando una nueva carga", "Waiting for a new charge"],
    ["Telemetría recuperada", "Telemetry recovered"],
    ["Sesión recuperada tras reiniciar Home Assistant", "Session recovered after restarting Home Assistant"],
    ["Carga detectada al iniciar Home Assistant", "Charge detected at Home Assistant startup"],
    ["Carga reanudada según el cargador", "Charging resumed according to the charger"],
    ["Carga pública detectada", "Public charge detected"],
    ["Carga pública consolidada", "Public charge finalized"],
    ["Sesión iniciada", "Session started"],
    ["Carga terminada; pendiente de consolidación", "Charging ended; awaiting finalization"],
    ["Referencia inicial de energía establecida", "Initial energy reference established"],
    ["Contador reiniciado; nueva referencia establecida", "Meter reset; new reference established"],
    ["Tarifas no válidas: tramo no contabilizado", "Invalid tariffs: interval not accounted for"],
    ["Energía detectada durante pausa sin intervalo tarifario atribuible", "Energy detected during a pause with no attributable tariff interval"],
    ["Precio dinámico no disponible para parte de la energía", "Dynamic price unavailable for part of the energy"],
    ["Intervalo o energía no válidos.", "Invalid interval or energy."],
    ["El número de periodos debe ser 1, 2 o 3.", "The number of periods must be 1, 2 or 3."],
    ["El precio debe ser un número finito no negativo.", "The price must be a finite non-negative number."],
    ["Sesión pendiente; se conserva hasta odómetro y SOC válidos", "Session pending; retained until valid odometer and SOC readings are available"],
    ["Fin del cargador detectado; comprobando señales de seguridad", "Charger completion detected; checking safety signals"],
    ["Potencia activa; sesión mantenida en curso", "Power is active; keeping the session in progress"],
    ["Sesión pendiente; esperando una nueva señal del cargador", "Session pending; waiting for a new charger signal"],
    ["Carga reanudada; se conserva la sesión", "Charging resumed; retaining the session"],
    ["Recuperación tras reinicio: el cargador doméstico no ofreció un estado válido en 5 minutos", "Recovery after restart: the home charger did not report a valid state within 5 minutes"],
    ["Recuperación tras reinicio; esperando un estado válido del cargador doméstico", "Recovery after restart; waiting for a valid home charger state"],
    ["Recuperación tras reinicio; esperando una marca temporal válida del cargador doméstico", "Recovery after restart; waiting for a valid home charger timestamp"],
    ["Recuperación tras reinicio; esperando 30 s de estado del cargador doméstico sin cambios", "Recovery after restart; waiting for 30 s of an unchanged home charger state"],
    ["Sesión recuperada; el cargador doméstico continúa indicando carga activa", "Session recovered; the home charger still reports active charging"],
    ["Recuperación tras reinicio; comprobando desconexión física del cable", "Recovery after restart; checking physical cable disconnection"],
    ["Carga activa según el cargador doméstico", "Home charger reports active charging"],
    ["Esperando fin de carga o desconexión física del cable", "Waiting for charging to end or the cable to be disconnected"],
    ["Sesión pendiente; hora de fin no válida", "Session pending; invalid end time"],
    ["Carga pendiente de confirmación manual", "Charge awaiting manual confirmation"],
    ["Recuperación tras reinicio; esperando 30 s de lecturas estables del EVSE", "Recovery after restart; waiting for 30 s of stable EVSE readings"],
    ["Potencia activa detectada; la sesión continúa", "Active power detected; the session continues"],
    ["Esperando la señal de fin del cargador", "Waiting for the charger completion signal"],
    ["Fin del cargador detectado; esperando una lectura OFF válida", "Charger completion detected; waiting for a valid OFF reading"],
    ["Otra señal de carga no está confirmada OFF; se mantiene la sesión", "Another charging signal is not confirmed OFF; retaining the session"],
    ["Potencia activa detectada; se mantiene la sesión", "Active power detected; retaining the session"],
    ["Fin del cargador detectado; esperando una lectura válida de energía", "Charger completion detected; waiting for a valid energy reading"],
    ["Energía todavía activa o contador actualizándose; esperando estabilidad", "Energy is still active or the meter is updating; waiting for stability"],
    ["Última carga consolidada", "Last charge finalized"],
    ["Confirmación manual bloqueada: actividad de carga no descartada; falta confirmar que todas las señales están OFF", "Manual confirmation blocked: charging activity has not been ruled out; all signals must be confirmed OFF"],
    ["Lectura no disponible: sensor.carga_publica · Lectura no disponible: binary_sensor.estado_del_cargador", "Reading unavailable: sensor.carga_publica · Reading unavailable: binary_sensor.estado_del_cargador"],
    ["Unidad de energía no compatible: sin unidad", "Unsupported energy unit: no unit"],
    ["Unidad de energía no compatible: watt", "Unsupported energy unit: watt"],
    ["No hay tarifa configurada para 2027-01-01T22:00:00+01:00", "No tariff configured for 2027-01-01T22:00:00+01:00"],
    ["Fin de carga doméstica detectado; sesión pendiente de consolidación: esperando odómetro aumentado", "Home charging ended; session awaiting finalization: waiting for odometer increase"],
    ["Fin de carga doméstica detectado; sesión pendiente de consolidación: esperando SOC válido", "Home charging ended; session awaiting finalization: waiting for valid SOC"],
    ["Fin de carga doméstica detectado; sesión pendiente de consolidación: esperando odómetro aumentado y SOC válido", "Home charging ended; session awaiting finalization: waiting for odometer increase and valid SOC"],
    ["Fin del cargador detectado; validando estabilidad (87 s)", "Charger completion detected; checking stability (87 s)"],
  ];
  const ctx={HTMLElement:class{},customElements:{define(){}},window:{}};
  runInNewContext(source+'\nwindow.localize=chargeTrackText;',ctx);
  for(const [es,en] of fixtures){
    assert.equal(ctx.window.localize(es,{locale:{language:"es-ES"}}),es);
    assert.equal(ctx.window.localize(es,{locale:{language:"en-US"}}),en,es);
    assert.equal(ctx.window.localize(es,{locale:{language:"de-DE"}}),en,es);
  }
  assert.equal(ctx.window.localize("telemetría del vehículo",{locale:{language:"en"}}),"vehicle telemetry");
  assert.equal(ctx.window.localize("TELEMETRÍA DEL VEHÍCULO",{locale:{language:"en"}}),"VEHICLE TELEMETRY");
});

test("idle forecast and delayed consolidation seen in the live HA card render completely in either language", () => {
  const old = new Date(Date.now()-22*60000).toISOString();
  const config={display_mode:"complete",battery_reference_capacity_kwh:81.9,entities:{
    status:"sensor.status",history:"sensor.history",current_soc:"sensor.soc",soc_target:"sensor.target"}};
  const diagnostic="Fin de carga doméstica detectado; sesión pendiente de consolidación: esperando odómetro aumentado";
  const states={"sensor.status":{state:"idle",attributes:{}},
    "sensor.soc":{state:"71",last_reported:old,attributes:{unit_of_measurement:"%"}},
    "sensor.target":{state:"90",last_reported:old,attributes:{unit_of_measurement:"%"}},
    "sensor.history":{state:"1",attributes:{diagnostic,sessions:[{status:"completed",location_type:"domestic",charging_type:"ac",average_power_source:"sensor",average_power_kw:4.44}]}}};
  const en=createCard(config,states,"en-US");
  assert.match(en,/Home AC charging forecast to your battery target/);
  assert.match(en,/Last available readings; the data may have changed/);
  assert.match(en,/Home charging ended; session awaiting finalization: waiting for odometer increase/);
  assert.match(en,/Learned power: <strong>4.44 kW/);
  assert.doesNotMatch(en,/Previsión home|hasta tu target|lecturas disponibles|End de charge|consolidación/);
  const es=createCard(config,states,"es-ES");
  assert.match(es,/Previsión doméstica AC hasta tu objetivo de batería/);
  assert.match(es,/Últimas lecturas disponibles; los datos pueden haber cambiado/);
  assert.match(es,/Fin de carga doméstica detectado; sesión pendiente de consolidación: esperando odómetro aumentado/);
  assert.match(es,/Potencia aprendida: <strong>4,44 kW/);
  const fallback=createCard(config,states,"fr-FR");
  assert.match(fallback,/Home AC charging forecast to your battery target/);
  assert.match(fallback,/Home charging ended; session awaiting finalization: waiting for odometer increase/);
  states["sensor.history"].attributes.sessions[0].charging_type="dc";
  assert.match(createCard(config,states,"en-US"),/Home DC charging forecast to your battery target/);
});

test("English chart information and missing data messages translate complete sentences and never mix languages", () => {
  const ctx={HTMLElement:class{},customElements:{define(){}},window:{}};
  runInNewContext(source+'\nwindow.localize=chargeTrackMarkup;',ctx);
  const blocks=[
    ["Las curvas públicas requieren telemetría del vehículo; no se recrean muestras ausentes.","Public charging curves require vehicle telemetry; missing samples are not reconstructed."],
    ["El importe mostrado solo incluye la parte del consumo con precio conocido; el coste final puede variar.","The amount shown includes only energy with a known price; the final cost may vary."],
    ["SOC y autonomía se han actualizado en momentos distintos; esperando una pareja coherente.","SOC and range were updated at different times; waiting for a consistent pair of readings."],
    ["La autonomía se calcula a partir de las lecturas históricas disponibles; los sensores opcionales se muestran sólo si tienen datos suficientes.","Range is calculated from available historical readings; optional sensors are displayed only when enough data is available."],
    ["No se han podido consultar las estadísticas. Se volverá a intentar automáticamente. Comprueba que los sensores obligatorios de energía y kilometraje tienen estadísticas de largo plazo; la media de seis semanas es opcional.","Statistics could not be retrieved. The card will retry automatically. Check that the required energy and odometer sensors have long-term statistics; the six-week average is optional."]
  ];
  for(const [es,en] of blocks){
    const original='<p aria-label="'+es+'">'+es+'</p>';
    assert.equal(ctx.window.localize(original,{locale:{language:"es"}}),original);
    assert.equal(ctx.window.localize(original,{locale:{language:"en"}}),'<p aria-label="'+en+'">'+en+'</p>');
  }
});

test("all ten visual states have localized accessible labels without changing custom vehicle names or assets", () => {
  const fixtures=[
    ["charging","charging",null,null,"Cargando · Flujo de energía activo","Charging · Energy transfer active","coche_carga_fondo_transparente.gif"],
    ["idle","idle",null,null,"En espera","Idle","idle.gif"],
    ["unavailable","unavailable",null,null,"Conexión sin monitorizar","Connection not monitored","unavailable.gif"],
    ["not_configured",null,null,null,"Sin configurar · Faltan sensores","Not configured · Missing sensors","not_configured.gif"],
    ["connected","idle","on",null,"Listo para cargar · Cable conectado","Ready to charge · Cable connected","cargador_esperando_ochentero_waiting_doc_v2.gif"],
    ["paused","pending_finalization","on","paused","Sesión pausada","Session paused","cargador_error_ochentero_pause_arcade.gif"],
    ["stopped","pending_finalization","on","pending_finalization","Carga detenida · Cable conectado","Charging stopped · Cable connected","cargador_error_ochentero_stop_arcade.gif"],
    ["completed","pending_finalization","off","pending_finalization","Carga finalizada","Charge finished","carga_completa_ochentera_charged_solid.gif"],
    ["anomaly","charging","off",null,"Carga activa con cable desconectado","Active charge with cable disconnected","alerta_anomalia_ochentera.gif"],
    ["error","needs_attention",null,null,"Estado que requiere atención","State needs attention","cargador_error_ochentero.gif"]
  ];
  const name="Mi vehículo · Carga pública";
  for(const [label,status,plugged,current,es,en,asset] of fixtures){
    const entities={},states={};
    if(status){entities.status="sensor.status";states["sensor.status"]={state:status,attributes:{}};}
    if(plugged){entities.plugged="binary_sensor.plugged";states["binary_sensor.plugged"]={state:plugged,attributes:{}};}
    if(current){entities.history="sensor.history";states["sensor.history"]={state:"1",attributes:{current_session:{status:current}}};}
    for(const [locale,expected] of [["es-ES",es],["en-US",en],["de-DE",en]]){
      const html=createCard({name,entities},states,locale);
      const alt=html.match(/<img class="state-scene-image"[^>]+alt="([^"]+)"/)?.[1];
      assert.equal(alt,name+" · "+expected,label+" "+locale);
      assert.ok(html.includes("/ev_charge_tracker/pixel-art/"+asset),label+" "+locale);
    }
  }
});

test("battery-health rejection reasons from the integration use readable localized labels without changing stored codes", () => {
  const fixtures = {
    "registro_no_valido": ["Registro no válido", "Invalid record"],
    "sesion_no_completada": ["Sesión no completada", "Session not completed"],
    "soc_no_confirmado": ["SOC no confirmado", "SOC not confirmed"],
    "soc_inicial_ausente": ["SOC inicial ausente", "Initial SOC missing"],
    "soc_final_ausente": ["SOC final ausente", "Final SOC missing"],
    "soc_fuera_de_rango": ["SOC fuera de rango", "SOC out of range"],
    "incremento_soc_fuera_de_rango": ["Incremento del SOC fuera de rango", "SOC increase out of range"],
    "fechas_no_validas": ["Fechas no válidas", "Invalid dates"],
    "duracion_fuera_de_rango": ["Duración fuera de rango", "Duration out of range"],
    "energia_inconsistente": ["Energía inconsistente", "Inconsistent energy"],
    "energia_bateria_independiente_ausente": ["Energía independiente de batería ausente", "Independent battery energy missing"],
    "punto_medida_no_verificado": ["Punto de medida no verificado", "Measurement point unverified"],
    "energia_no_validada": ["Energía no validada", "Energy not validated"],
    "eficiencia_no_valida": ["Eficiencia no válida", "Invalid efficiency"],
    "energia_ausente_o_no_numerica": ["Energía ausente o no numérica", "Energy missing or non-numeric"],
    "energia_fuera_de_rango": ["Energía fuera de rango", "Energy out of range"],
    "capacidad_fuera_de_rango": ["Capacidad fuera de rango", "Capacity out of range"],
    "sesion_duplicada": ["Sesión duplicada", "Duplicate session"],
    "metodo_no_comparable_o_limite": ["Método no comparable o límite de muestras", "Non-comparable method or sample limit"],
  };
  const rejected=Object.fromEntries(Object.keys(fixtures).map(k=>[k,1]));
  const states={"sensor.status":{state:"idle",attributes:{}},
    "sensor.samples":{state:"0",attributes:{total_sessions:19,rejected_sessions:rejected}}};
  const config={display_mode:"complete",entities:{status:"sensor.status",battery_health_samples:"sensor.samples"}};
  for(const [language,index] of [["es-ES",0],["en-US",1],["fr-FR",1]]){
    const html=createCard(config,states,language);
    for(const [code,labels] of Object.entries(fixtures)){
      assert.ok(html.includes("1 × "+labels[index]),language+" "+code);
      assert.ok(!html.includes(code),language+" raw code "+code);
    }
  }
  assert.deepEqual(states["sensor.samples"].attributes.rejected_sessions,rejected);
});
