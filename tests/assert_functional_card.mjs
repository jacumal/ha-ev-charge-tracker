// Invoked by the real HA Core event-bus charge matrix with its exact published states.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const payload = JSON.parse(readFileSync(0, "utf8"));
const { entities, states, kind, phase, now } = payload;
const source = readFileSync(new URL("../custom_components/ev_charge_tracker/frontend/ev-charge-tracker-card.js", import.meta.url), "utf8");
const registry = new Map();
class HTMLElement {
  attachShadow() {
    this.shadowRoot = { innerHTML:"", querySelectorAll:()=>[], querySelector:()=>null };
    return this.shadowRoot;
  }
}
class SimulationDate extends Date {
  static now() { return Date.parse(now); }
  constructor(...args) { super(...(args.length ? args : [Date.parse(now)])); }
}
runInNewContext(source, {
  HTMLElement, Date:SimulationDate, window:{},
  customElements:{ define:(name, ctor)=>registry.set(name, ctor) },
});
const card = new (registry.get("ev-charge-tracker-card"))();
card.setConfig({ name:"Functional simulation", display_mode:"complete", theme_mode:"light",
  show_range_history:false, battery_reference_capacity_kwh:81.9, entities });
card.hass = { states, locale:{ language:"es-ES" } };
const html = card.shadowRoot.innerHTML;
const attrs = states[entities.history].attributes;
const record = attrs.current_session || attrs.latest_session;
const isPublic = kind.startsWith("public");
const dc = kind === "public_dc";
const power = dc ? "128,40" : isPublic ? "9,60" : "4,50";
const energy = dc ? "21,4" : isPublic ? "1,6" : "0,75";
const category = dc ? "PÚBLICA · DC" : isPublic ? "PÚBLICA · AC" : "DOMÉSTICA · AC";
assert.ok(html.includes(category), "correct category");
assert.doesNotMatch(html, /Carga activa con cable desconectado/);
const scene = phase === "completed" ? "disconnected" : phase === "pause" ? "pause" : "charging";
assert.ok(html.includes('class="vehicle-stage state-' + scene + '"'), "correct scene: " + scene);
assert.match(html, /class="ring" style="--pct:20"><span>20,0%<\/span>/);
if (phase === "completed") {
  assert.equal(attrs.sessions.length, 1);
  assert.ok(html.includes("Última sesión consolidada"));
  assert.ok(html.includes("Batería final"));
  assert.ok(html.includes('style="--pct:' + record.soc_end + '"'), "final SOC ring");
  assert.ok(html.includes(energy + " <small>kWh</small>"));
  assert.ok(html.includes(isPublic ? "ENERGÍA REGISTRADA · VEHÍCULO" : "ENERGÍA ENTREGADA"));
  assert.ok(html.includes(isPublic ? "4,25 €</strong><span>COSTE CONSOLIDADO" : "0,08 €</strong><span>COSTE CONSOLIDADO"));
  assert.ok(html.includes(isPublic ? "Coste medio</span><strong>—" : "87,4%"), "public tariff not inferred, domestic efficiency visible");
  assert.equal(html.includes('class="public-cost-input"'),isPublic);
  assert.ok(html.includes(isPublic ? "4,25 €<small" : "0,08 €<small"), "historical cost");
} else {
  assert.ok(html.includes("Batería actual"));
  assert.doesNotMatch(html, /<div class="soc-label">Batería final<\/div>/);
  assert.ok(html.includes((phase === "pause" ? "0,00" : power) + " <small>kW</small>"), "actual power");
  assert.ok(html.includes((phase === "start" ? (isPublic ? "—" : "0") : energy) + " <small>kWh</small>"), "actual energy");
  if (phase === "active") {
    assert.ok(html.includes("10 min"), "elapsed duration uses simulation clock");
    assert.ok(html.includes('style="--pct:' + (dc ? 44 : isPublic ? 21.6 : 20.8) + '"'), "actual live SOC");
  }
  if (phase === "pause") assert.ok(html.includes("EN PAUSA"));
  if (isPublic) assert.match(html, /<strong>—<\/strong><em class="cost-badge unknown">Sin cálculo/);
}
if (phase !== "start") {
  for (const label of ["Batería", "Potencia", "Energía", ...(isPublic ? ["Autonomía indicada", "Autonomía CLTC"] : [])])
    assert.ok(html.includes('aria-label="' + label + '"><path'), "curve: " + label);
}
