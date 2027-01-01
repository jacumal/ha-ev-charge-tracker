/** Browser demo only: load the actual bundled card and supply synthetic state.
 * Never contact Home Assistant or vehicle/charger providers. */
const assetBase=new URL("../custom_components/ev_charge_tracker/frontend/",import.meta.url).href;
const browserLanguage=navigator.language||navigator.languages?.[0]||"en";
const initialLanguage=String(browserLanguage).toLowerCase().split(/[-_]/)[0]==="es"?"es":"en";
const state={scenario:"home",theme:"light",language:initialLanguage};
const copy={
  en:{subtitle:"EV Management Platform for Home Assistant",eyebrow:"INTERACTIVE DEMO · FICTIONAL DATA",heading:"Know every charge.",description:"Explore the real Lovelace card using a fictional EV. Switch a scenario, inspect a graph or change the theme; no Home Assistant account is needed.",hint:"Only the demo controls simulated states. The demo uses your browser language (Spanish or English) automatically; you can also switch languages. its graphs and period selectors are interactive. History is read-only. No real data, login, charging control or external telemetry.",labels:["🔋 Home AC","⚡ Public DC","⏸ Paused","✓ Completed","🌙 Parked / idle"],light:"☀ Light",dark:"🌙 Dark",guide:"User guide"},
  es:{subtitle:"Plataforma de gestión de vehículos eléctricos para Home Assistant",eyebrow:"DEMO INTERACTIVA · DATOS FICTICIOS",heading:"Conoce cada recarga.",description:"Explora la tarjeta Lovelace real de un coche ficticio. Cambia de escenario, consulta las gráficas o cambia el tema; no necesitas cuenta de Home Assistant.",hint:"Los controles solo simulan estados. La demo detecta automáticamente el idioma del navegador (español o inglés); también puedes cambiarlo. las gráficas y selectores son interactivos. Histórico de solo lectura. Sin datos reales, inicio de sesión, control de carga ni telemetría externa.",labels:["🔋 Doméstica AC","⚡ Pública DC","⏸ En pausa","✓ Completada","🌙 Aparcado / inactivo"],light:"☀ Claro",dark:"🌙 Oscuro",guide:"Manual de usuario"}
};
const now=Date.now(),ago=m=>new Date(now-m*60000).toISOString(),day=d=>new Date(now-d*86400000).toISOString();
const sensor=(v,u="",extra={})=>({state:String(v),attributes:{unit_of_measurement:u,...extra},last_updated:ago(0),last_reported:ago(0)});
const efficiency=(category,input,battery)=>({status:"available",category,estimated:true,input_energy_kwh:input,battery_energy_kwh:battery,ac_energy_kwh:input,dc_energy_kwh:battery,losses_kwh:input-battery,efficiency_pct:100*battery/input});
const make=(id,d,location,kind,input,soc0,soc1,cost,minutes)=>({session_id:id,status:"completed",location_type:location,charging_type:kind,
  started_at:day(d),ended_at:new Date(Date.parse(day(d))+minutes*60000).toISOString(),currency:"EUR",energy_valid:true,
  energy_kwh:input,cost,cost_status:"complete",soc_start:soc0,soc_end:soc1,soc_start_quality:"confirmed",soc_end_quality:"confirmed",
  duration_basis:"effective",duration_seconds:minutes*60,session_elapsed_seconds:minutes*60,
  ...(location==="public"?{public_receipt_energy_kwh:input,public_cost_eur:cost}:{}),
  categorized_energy_efficiency:efficiency(location+"_"+kind,input,70*(soc1-soc0)/100)});
const records=[make("demo-dc",1,"public","dc",35,30,75,14.7,30),make("demo-home",3,"domestic","ac",24,45,75,4.8,210),
  make("demo-ac",6,"public","ac",22,35,60,7.7,150),make("demo-home-2",9,"domestic","ac",32,30,70,6.4,280)];
const dates=Array.from({length:14},(_,i)=>day(14-i));
const stats={"sensor.demo_range":dates.map((start,i)=>({start,mean:240+Math.sin(i/2)*15+i*2})),
  "sensor.demo_range_projected":dates.map((start,i)=>({start,mean:370+Math.sin(i/3)*8})),
  "sensor.demo_drive_energy":dates.map((start,i)=>({start,state:1000+10*i+.5*Math.sin(i)})),
  "sensor.demo_odometer":dates.map((start,i)=>({start,state:5000+i*50}))};
const entities={status:"sensor.demo_state",history:"sensor.demo_history",current_soc:"sensor.demo_soc",soc_start:"sensor.demo_start",soc_target:"sensor.demo_target",
  odometer:"sensor.demo_odometer",range:"sensor.demo_range",range_estimated:"sensor.demo_range_projected",power:"sensor.demo_power",
  energy:"sensor.demo_charge_energy",cost:"sensor.demo_cost",duration:"sensor.demo_duration",plugged:"binary_sensor.demo_cable",parked:"binary_sensor.demo_parked",
  consumption_total_energy:"sensor.demo_drive_energy",consumption_total_mileage:"sensor.demo_odometer",consumption_six_week_average:"sensor.demo_average",
  battery_health_soh:"sensor.demo_soh",battery_health_capacity:"sensor.demo_capacity",battery_health_degradation:"sensor.demo_loss",battery_health_confidence:"sensor.demo_confidence",
  battery_health_samples:"sensor.demo_samples",vampire_drain:"sensor.demo_vampire"};
let card;
function setLanguage(lang){
  state.language=lang;document.documentElement.lang=lang;const p=copy[lang];
  for(const key of ["subtitle","eyebrow","heading","description","hint","light","dark","guide"])document.getElementById(key).textContent=p[key];
  document.querySelectorAll("[data-scenario]").forEach((el,i)=>el.textContent=p.labels[i]);
  document.getElementById("guide").href="https://github.com/jacumal/ha-ev-charge-tracker/blob/main/docs/user-guide-"+lang+".md";
  document.getElementById("en").setAttribute("aria-pressed",lang==="en");document.getElementById("es").setAttribute("aria-pressed",lang==="es");render();
}
function render(){
  if(!card)return;
  const isDC=state.scenario==="public",paused=state.scenario==="paused",complete=state.scenario==="completed",idle=state.scenario==="idle";
  const active=!idle&&!complete,home=!isDC,period=complete?300:isDC?24:120,soc0=isDC?30:45,soc1=complete?90:isDC?67:63,input=complete?35:isDC?27:14,power=isDC?105:7,cost=isDC?null:complete?7:2.8;
  const chargingState=complete?"pending_finalization":idle?"idle":paused?"paused":"charging";
  const session={session_id:"demo-active",status:complete?"pending_finalization":paused?"paused":"charging",location_type:home?"domestic":"public",charging_type:home?"ac":"dc",
    started_at:ago(period),soc_start:soc0,soc_last:soc1,energy_valid:true,energy_kwh:input,cost,known_cost:cost,cost_status:cost===null?"unknown":"in_progress",
    price_per_kwh:.20,price_source:"manual",duration_basis:"effective",duration_seconds:period*60,session_elapsed_seconds:period*60,
    curve_samples:Array.from({length:13},(_,i)=>({at:ago(period-period*i/12),soc_pct:soc0+(soc1-soc0)*i/12,power_kw:complete&&i===12?0:isDC?135-30*i/12:7+.18*Math.sin(i),energy_kwh:input*i/12})),
    ...(isDC?{public_vehicle_cable_connected:true,public_live_soc_pct:soc1,public_live_soc_at:ago(0),public_range_configured:true,public_live_range_km:301,public_live_range_at:ago(0),public_live_power_kw:power,public_live_power_at:ago(0),public_estimated_battery_energy_kwh:25.9,public_estimated_battery_energy_status:"partial",energy_measurement_status:"partial"}:{}),
    categorized_energy_efficiency:isDC?{category:"public_dc",status:"missing_input_energy"}:{...efficiency("domestic_ac",input,70*(soc1-soc0)/100),status:"in_progress"}};
  const latest=records[0],current=active||complete?session:null,shown=active||complete?session:latest;
  const cfg={name:"Demo EV",display_mode:"complete",theme_mode:state.theme,show_range_history:true,show_consumption_history:true,range_history_period:"30d",
    consumption_history_period:"30d",consumption_energy_basis:"vehicle",battery_reference_capacity_kwh:70,battery_charging_efficiency:.9,max_history:4,
    profile_can_edit_history:false,entities};
  const costState=active||complete?cost:latest.public_cost_eur;
  const states={"sensor.demo_state":sensor(chargingState),"sensor.demo_soc":sensor(active||complete?soc1:75,"%"),"sensor.demo_start":sensor(active||complete?soc0:30,"%"),
    "sensor.demo_target":sensor(90,"%"),"sensor.demo_odometer":sensor(5650,"km"),"sensor.demo_range":sensor(active?283:330,"km"),
    "sensor.demo_range_projected":sensor(375,"km"),"sensor.demo_power":sensor(active&&!paused?power:0,"kW"),"sensor.demo_charge_energy":sensor(shown.energy_kwh,"kWh"),
    "sensor.demo_cost":sensor(costState===null?"unknown":costState,"EUR",{known_cost:costState,cost_status:active?"in_progress":"complete",price_per_kwh:.20,price_source:"manual"}),
    "sensor.demo_duration":sensor(active||complete?period:30,"min"),"binary_sensor.demo_cable":sensor(active&&!isDC?"on":"off"),
    "binary_sensor.demo_parked":sensor(idle?"on":"off"),"sensor.demo_drive_energy":sensor(1130,"kWh"),"sensor.demo_average":sensor(19.8,"kWh/100km"),
    "sensor.demo_soh":sensor(95,"%",{method:"charger_assumption",soh_range_pct:[84,105],capacity_range_kwh:[58.8,73.5],nominal_within_range:true,efficiency_assumption:.9,dispersion_pct:2,sample_span_days:30}),
    "sensor.demo_capacity":sensor(66.5,"kWh"),"sensor.demo_loss":sensor(3.5,"kWh"),"sensor.demo_confidence":sensor("low"),"sensor.demo_samples":sensor(4),"sensor.demo_vampire":sensor(.35,"kWh/d"),
    "sensor.demo_history":sensor(records.length,"",{profile_entry_id:"demo",current_session:current,sessions:records,latest_session:latest,
      categorized_energy_efficiency:shown.categorized_energy_efficiency,
      vampire_drain:{status:"available",energy_kwh_per_day:.35,soc_percent_per_day:.5,average_power_w:14.6,window_hours:24,sample_count:15,windows:{"24h":{status:"available",energy_kwh_per_day:.35,soc_percent_per_day:.5},"7d":{status:"collecting"}}}})};
  card.setConfig(cfg);card.hass={config:{time_zone:"Europe/Madrid"},locale:{language:state.language==="en"?"en-US":"es-ES"},states,
    callWS:async req=>Object.fromEntries((req.statistic_ids||[]).map(id=>[id,stats[id]||[]]))};
}
for(const button of document.querySelectorAll("[data-scenario]"))button.addEventListener("click",()=>{
  state.scenario=button.dataset.scenario;for(const b of document.querySelectorAll("[data-scenario]"))b.setAttribute("aria-pressed",String(b===button));render();
});
for(const theme of ["light","dark"])document.getElementById(theme).addEventListener("click",()=>{state.theme=theme;for(const t of ["light","dark"])document.getElementById(t).setAttribute("aria-pressed",String(t===theme));render();});
for(const lang of ["en","es"])document.getElementById(lang).addEventListener("click",()=>setLanguage(lang));
setLanguage(initialLanguage);
try{
  const response=await fetch(new URL("ev-charge-tracker-card.js",assetBase));
  if(!response.ok)throw Error("Card module unavailable");
  // Only for the demo: resolve the integration's root-relative media paths
  // to the repository's static frontend folder. Do not edit shipped card JS.
  const source=(await response.text()).replaceAll("/ev_charge_tracker/",assetBase);
  const objectUrl=URL.createObjectURL(new Blob([source],{type:"text/javascript"}));
  try{await import(objectUrl);}finally{URL.revokeObjectURL(objectUrl);}
  await customElements.whenDefined("ev-charge-tracker-card");
  card=document.createElement("ev-charge-tracker-card");
  document.getElementById("host").replaceChildren(card);render();
}catch(error){
  document.getElementById("loading").textContent="Demo unavailable. Serve the repository over HTTP as described in demo/README.md.";
  const el=document.getElementById("error");el.style.display="block";el.textContent=String(error);
}
