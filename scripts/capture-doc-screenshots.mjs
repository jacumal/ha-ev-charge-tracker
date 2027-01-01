/** Generate documentation images from the real bundled card and synthetic entities.
 * npm install --no-save playwright; npx playwright install chromium
 * node scripts/capture-doc-screenshots.mjs
 * Optional CHROMIUM_EXECUTABLE_PATH points to an installed Chromium binary.
 */
import {createServer} from "node:http";
import {readFile,mkdir} from "node:fs/promises";
import {join,resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {chromium} from "playwright";

const root=fileURLToPath(new URL("../",import.meta.url));
const frontend=join(root,"custom_components/ev_charge_tracker/frontend");
const language=process.env.CHARGETRACK_SCREENSHOT_LANGUAGE === "en" ? "en-US" : "es-ES";
const output=join(root,"docs/screenshots",language.startsWith("en")?"en":"es");
const html='<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><style>body{margin:0;background:#fff}ev-charge-tracker-card{display:block;width:500px;max-width:100%}</style><script src="/ev_charge_tracker/ev-charge-tracker-card.js"></script><ev-charge-tracker-card></ev-charge-tracker-card>';
const server=createServer(async(req,res)=>{
  try{
    const path=new URL(req.url,"http://127.0.0.1").pathname;
    if(path==="/"){res.setHeader("Content-Type","text/html");return res.end(html);}
    if(!path.startsWith("/ev_charge_tracker/"))throw Error("unknown asset");
    const file=resolve(frontend,path.slice("/ev_charge_tracker/".length));
    if(!file.startsWith(frontend+"/"))throw Error("unknown asset");
    const ext=file.split(".").pop();
    res.setHeader("Content-Type",({js:"text/javascript",gif:"image/gif",ttf:"font/ttf",png:"image/png",svg:"image/svg+xml"})[ext]||"application/octet-stream");
    res.end(await readFile(file));
  }catch{res.writeHead(404);res.end();}
});
await mkdir(output,{recursive:true});
await new Promise(r=>server.listen(0,"127.0.0.1",r));
let browser;
try{
  browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.CHROMIUM_EXECUTABLE_PATH}:{})});
  const page=await browser.newPage({viewport:{width:500,height:1100},deviceScaleFactor:1});
  await page.goto("http://127.0.0.1:"+server.address().port+"/",{waitUntil:"networkidle"});
  await page.evaluate(language=>{
    const card=document.querySelector("ev-charge-tracker-card"),now=Date.now();
    const ago=m=>new Date(now-m*60000).toISOString(),day=d=>new Date(now-d*86400000).toISOString();
    const sensor=(v,u="",extra={})=>({state:String(v),attributes:{unit_of_measurement:u,...extra},last_updated:ago(0),last_reported:ago(0)});
    const efficiency=(category,input,battery)=>({status:"available",category,estimated:true,input_energy_kwh:input,battery_energy_kwh:battery,ac_energy_kwh:input,dc_energy_kwh:battery,losses_kwh:input-battery,efficiency_pct:100*battery/input});
    const make=(id,d,location,kind,input,soc0,soc1,cost,minutes)=>({session_id:id,status:"completed",location_type:location,charging_type:kind,
      started_at:day(d),ended_at:new Date(Date.parse(day(d))+minutes*60000).toISOString(),currency:"EUR",energy_valid:true,
      energy_kwh:input,cost,cost_status:"complete",soc_start:soc0,soc_end:soc1,soc_start_quality:"confirmed",soc_end_quality:"confirmed",
      duration_basis:"effective",duration_seconds:minutes*60,session_elapsed_seconds:minutes*60,
      ...(location==="public"?{public_receipt_energy_kwh:input,public_cost_eur:cost}:{}),
      categorized_energy_efficiency:efficiency(location+"_"+kind,input,70*(soc1-soc0)/100)});
    const history=[make("demo-dc",1,"public","dc",35,30,75,14.7,30),make("demo-home",3,"domestic","ac",24,45,75,4.8,210),
      make("demo-ac",6,"public","ac",22,35,60,7.7,150),make("demo-home-2",9,"domestic","ac",32,30,70,6.4,280)];
    const active={session_id:"demo-active",status:"charging",location_type:"domestic",charging_type:"ac",started_at:ago(120),
      soc_start:45,soc_last:63,energy_valid:true,energy_kwh:14,cost:2.8,known_cost:2.8,cost_status:"in_progress",price_per_kwh:.20,price_source:"manual",duration_basis:"effective",
      duration_seconds:7200,session_elapsed_seconds:7200,
      curve_samples:Array.from({length:13},(_,i)=>({at:ago(120-i*10),soc_pct:45+i*1.5,power_kw:[6.9,7.1,7,6.8,7.2,7.1,7,7,6.9,6.8,7,7.1,7][i],energy_kwh:14*i/12})),
      categorized_energy_efficiency:{...efficiency("domestic_ac",14,12.6),status:"in_progress"}};
    const dates=[7,6,5,4,3,2,1].map(day);
    const energy=[1000,1010,1022,1031,1043,1054,1064],mileage=[5000,5050,5110,5160,5220,5270,5320];
    const records={"sensor.demo_range":dates.map((start,i)=>({start,mean:235+8*i})),
      "sensor.demo_range_projected":dates.map((start,i)=>({start,mean:365+2*i})),
      "sensor.demo_drive_energy":dates.map((start,i)=>({start,state:energy[i],mean:energy[i]})),
      "sensor.demo_odometer":dates.map((start,i)=>({start,state:mileage[i],mean:mileage[i]}))};
    const entities={status:"sensor.demo_state",history:"sensor.demo_history",current_soc:"sensor.demo_soc",soc_start:"sensor.demo_start",soc_target:"sensor.demo_target",
      odometer:"sensor.demo_odometer",range:"sensor.demo_range",range_estimated:"sensor.demo_range_projected",power:"sensor.demo_power",
      energy:"sensor.demo_charge_energy",cost:"sensor.demo_cost",duration:"sensor.demo_duration",plugged:"binary_sensor.demo_cable",parked:"binary_sensor.demo_parked",
      consumption_total_energy:"sensor.demo_drive_energy",consumption_total_mileage:"sensor.demo_odometer",consumption_six_week_average:"sensor.demo_average",
      battery_health_soh:"sensor.demo_soh",battery_health_capacity:"sensor.demo_capacity",battery_health_degradation:"sensor.demo_loss",battery_health_confidence:"sensor.demo_confidence",
      battery_health_samples:"sensor.demo_samples",vampire_drain:"sensor.demo_vampire"};
    const cfg={name:"Demo EV",display_mode:"complete",theme_mode:"light",show_range_history:true,show_consumption_history:true,range_history_period:"30d",
      consumption_history_period:"30d",consumption_energy_basis:"vehicle",battery_reference_capacity_kwh:70,battery_charging_efficiency:.9,max_history:4,entities};
    const states={"sensor.demo_state":sensor("charging"),"sensor.demo_soc":sensor(63,"%"),"sensor.demo_start":sensor(45,"%"),
      "sensor.demo_target":sensor(90,"%"),"sensor.demo_odometer":sensor(5320,"km"),"sensor.demo_range":sensor(283,"km"),
      "sensor.demo_range_projected":sensor(375,"km"),"sensor.demo_power":sensor(7,"kW"),"sensor.demo_charge_energy":sensor(14,"kWh"),
      "sensor.demo_cost":sensor(2.8,"EUR",{known_cost:2.8,cost_status:"in_progress",price_per_kwh:.20,price_source:"manual"}),"sensor.demo_duration":sensor(120,"min"),"binary_sensor.demo_cable":sensor("on"),
      "binary_sensor.demo_parked":sensor("off"),"sensor.demo_drive_energy":sensor(1064,"kWh"),"sensor.demo_average":sensor(19.8,"kWh/100km"),
      "sensor.demo_soh":sensor(95,"%",{method:"charger_assumption",soh_range_pct:[84,105],capacity_range_kwh:[58.8,73.5],nominal_within_range:true,efficiency_assumption:.9,dispersion_pct:2,sample_span_days:30}),
      "sensor.demo_capacity":sensor(66.5,"kWh"),"sensor.demo_loss":sensor(3.5,"kWh"),"sensor.demo_confidence":sensor("low"),"sensor.demo_samples":sensor(4),
      "sensor.demo_vampire":sensor(.35,"kWh/d"),
      "sensor.demo_history":sensor(history.length,"",{profile_entry_id:"demo",current_session:active,sessions:history,latest_session:history[0],
        categorized_energy_efficiency:active.categorized_energy_efficiency,
        vampire_drain:{status:"available",energy_kwh_per_day:.35,soc_percent_per_day:.5,average_power_w:14.6,window_hours:24,sample_count:15,windows:{"24h":{status:"available",energy_kwh_per_day:.35,soc_percent_per_day:.5},"7d":{status:"collecting"}}}})};
    card.setConfig(cfg);card.hass={config:{time_zone:"Europe/Madrid"},locale:{language},states,
      callWS:async req=>Object.fromEntries((req.statistic_ids||[]).map(id=>[id,records[id]||[]]))};
    window.demo={cfg,states,history};
  },language);
  const card=page.locator("ev-charge-tracker-card");
  await card.locator(".range-data-point").first().waitFor();
  await card.locator(".consumption-data-point").first().waitFor();
  await page.evaluate(()=>document.fonts.ready);

  async function shot(selector,name){await card.locator(selector).first().screenshot({path:join(output,name+".jpg"),type:"jpeg",quality:86,animations:"disabled"});}
  // Feature-specific crops preserve every actual UI label, not a mock illustration.
  await card.locator(".latest").scrollIntoViewIfNeeded();
  await page.evaluate(()=>window.scrollTo(0,0));
  const bottom=await card.locator(".latest").evaluate(el=>el.getBoundingClientRect().bottom+scrollY);
  await page.screenshot({path:join(output,"dashboard-live.jpg"),type:"jpeg",quality:86,clip:{x:0,y:0,width:500,height:Math.ceil(bottom)}});
  await shot(".battery-health","battery-health");
  await shot(".charging-curve-chart","charge-curve");
  await shot(".vampire-drain","parked-drain");
  await shot(".range-history-chart","range-history");
  await shot(".consumption-history-chart","consumption-history");
  await shot(".charts","energy-cost");
  await shot(".analytics-overview","analytics-periods");
  await shot(".category-overview","category-comparison");
  // Completed public charge with receipt editing and efficiency.
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card"),{states,history}=window.demo;
    const record=history[0],change={...states["sensor.demo_history"],attributes:{...states["sensor.demo_history"].attributes,current_session:null,latest_session:record,categorized_energy_efficiency:record.categorized_energy_efficiency}};
    card.hass={...card._hass,states:{...states,"sensor.demo_history":change,"sensor.demo_state":{state:"idle",attributes:{}},"binary_sensor.demo_cable":{state:"off",attributes:{}}}};
  });
  await shot(".energy-efficiency","charging-efficiency");
  await card.locator(".row").first().locator(".history-editor summary").click();
  await shot(".row","session-editing");
  await page.setViewportSize({width:390,height:900});
  await page.evaluate(()=>{const card=document.querySelector("ev-charge-tracker-card");card.setConfig({...window.demo.cfg,theme_mode:"dark"});});
  await shot(".category-overview","dark-mobile-comparison");
  const live=await page.evaluate(()=>document.querySelector("ev-charge-tracker-card").shadowRoot.querySelector(".wrap").textContent);
  if(!live.includes("Demo EV"))throw Error("fixture not rendered");
  console.log("Generated 12 feature screenshots from the actual card.");
}finally{await browser?.close();await new Promise(r=>server.close(r));}
