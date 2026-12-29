// Actual state and attributes from the registered platform in a booted HA Core.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
const { now, entities, states }=JSON.parse(readFileSync(0,"utf8"));
const source=readFileSync(new URL("../custom_components/ev_charge_tracker/frontend/ev-charge-tracker-card.js",import.meta.url),"utf8");
const registry=new Map();
class HTMLElement {
  attachShadow(){this.shadowRoot={innerHTML:"",querySelectorAll:()=>[],querySelector:()=>null};return this.shadowRoot}
}
class SimDate extends Date {
  static now(){return Date.parse(now)}
  constructor(...a){super(...(a.length?a:[Date.parse(now)]))}
}
runInNewContext(source,{HTMLElement,Date:SimDate,window:{},customElements:{define:(n,c)=>registry.set(n,c)}});
const card=new (registry.get("ev-charge-tracker-card"))();
card.setConfig({name:"Isolated EV",display_mode:"complete",show_range_history:false,battery_reference_capacity_kwh:81.9,entities});
card.hass={states,locale:{language:"es-ES"}};
const html=card.shadowRoot.innerHTML;
assert.match(html,/state-disconnected/);
assert.match(html,/3 registros/);
assert.equal((html.match(/<select class="session-location-select"/g)||[]).length,3);
assert.equal((html.match(/<input[^>]*class="public-cost-input"/g)||[]).length,2);
assert.equal((html.match(/<input[^>]*class="public-receipt-input"/g)||[]).length,2);
assert.match(html, /class="public-receipt-input"[^>]*value="3"/);
assert.match(html, /class="public-receipt-input"[^>]*value="32"/);
assert.match(html,/value="3\.25" data-session-id/);
assert.match(html,/value="9\.75" data-session-id/);
assert.match(html,/Coste total conocido<\/span><strong>13,13 €/);
assert.match(html,/0,13 €<\/strong><span>COSTE CONSOLIDADO/);
assert.match(html,/Estimación según la potencia de carga indicada|Estimación usando el último SOC disponible/);
assert.doesNotMatch(html,/No se puede calcular la previsión/);
