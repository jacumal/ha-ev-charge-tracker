import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile, mkdtemp, readdir, rm } from "node:fs/promises";
import { execFileSync } from "node:child_process";
import { tmpdir } from "node:os";
import { mkdir } from "node:fs/promises";
import { join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const root = fileURLToPath(new URL("../", import.meta.url));
const frontend = join(root, "custom_components/ev_charge_tracker/frontend");
const artifacts = join(root, "artifacts/charge-track-visual");

function contentType(path) {
  if (path.endsWith(".js")) return "text/javascript; charset=utf-8";
  if (path.endsWith(".png")) return "image/png";
  if (path.endsWith(".ttf")) return "font/ttf";
  if (path.endsWith(".gif")) return "image/gif";
  if (path.endsWith(".webp")) return "image/webp";
  return "text/html; charset=utf-8";
}

const server = createServer(async (req, res) => {
  try {
    const pathname = decodeURIComponent(new URL(req.url, "http://127.0.0.1").pathname);
    let path;
    if (pathname === "/") path = join(root, "tests/visual-layout.html");
    else if (pathname === "/ev-charge-tracker-card.js") path = join(frontend, "ev-charge-tracker-card.js");
    else if (pathname.startsWith("/ev_charge_tracker/")) {
      const relative = normalize(pathname.slice("/ev_charge_tracker/".length));
      if (relative.startsWith("..")) throw new Error("Invalid asset path");
      path = join(frontend, relative);
    } else { res.writeHead(404); res.end("Not found"); return; }
    const body = await readFile(path);
    res.writeHead(200, { "content-type": contentType(path), "cache-control": "no-store" });
    res.end(body);
  } catch { res.writeHead(404); res.end("Not found"); }
});

async function startBrowser(t, viewportWidth = 1664, hasTouch = false) {
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  const browser = await chromium.launch({ headless: true, ...(process.env.CHROMIUM_EXECUTABLE_PATH ? { executablePath: process.env.CHROMIUM_EXECUTABLE_PATH } : {}) });
  const page = await browser.newPage({ viewport: { width: viewportWidth, height: 1000 }, deviceScaleFactor: 1, hasTouch });
  await page.goto(`http://127.0.0.1:${address.port}/`, { waitUntil: "networkidle" });
  await page.waitForFunction(() => Boolean(document.querySelector("ev-charge-tracker-card")?.shadowRoot?.querySelector(".vehicle-stage .state-scene-image")));
  t.after(async () => { await browser.close(); await new Promise(resolve => server.close(resolve)); });
  return page;
}

test("Beta 19.36 pixel-art scenes and ambient lighting stay integrated and responsive at common card widths", async t => {
  await mkdir(artifacts, { recursive: true });
  const page = await startBrowser(t, 1664);
  for (const cardWidth of [320, 390, 590, 768, 1024, 1280]) {
    await page.evaluate(width => document.getElementById("host").style.setProperty("--fixture-card-width", width + "px"), cardWidth);
    await page.waitForTimeout(60);
    const result = await page.evaluate(() => {
      const root = document.querySelector("ev-charge-tracker-card").shadowRoot;
      const visual = root.querySelector(".vehicle-visual");
      const stage = root.querySelector(".vehicle-stage");
      const scene = root.querySelector(".state-scene-image");
      // The fixture starts with the cable disconnected; reset this before each viewport pass.
      stage.className = "vehicle-stage state-disconnected";
      const initialSceneState = stage.className;
      const rect = element => {
        const r = element.getBoundingClientRect();
        return { x:r.x, y:r.y, width:r.width, height:r.height, right:r.right, bottom:r.bottom };
      };
      const states = ["state-connected","state-pending_finalization","state-error","state-completed","state-charging"].map(state => {
        stage.className = "vehicle-stage " + state;
        const before = getComputedStyle(stage, "::before");
        const after = getComputedStyle(stage, "::after");
        return { state, beforeOpacity:Number(before.opacity), afterOpacity:Number(after.opacity),
          beforeAnimation:before.animationName, afterAnimation:after.animationName };
      });
      return { visual:rect(visual), stage:rect(stage), sceneLoaded:scene.complete && scene.naturalWidth > 0,
        sceneSource:scene.getAttribute("src"), sceneState:initialSceneState,
        obsoleteEffects:Boolean(root.querySelector(".scene-effects, .scene-electric-mist-halo, .scene-electric-mist-core")),
        states, scrollWidth:document.documentElement.scrollWidth, viewportWidth:innerWidth };
    });
    assert.ok(result.visual.width > 0 && result.stage.width > 0 && result.stage.height > 0, `card ${cardWidth}px: scene must retain dimensions`);
    assert.ok(result.sceneLoaded, `card ${cardWidth}px: complete pixel-art scene image must load`);
    assert.match(result.sceneState, /state-disconnected/, `card ${cardWidth}px: fixture must represent a disconnected cable`);
    assert.match(result.sceneSource, /\/pixel-art\/idle\.gif(?:\?|$)/i, `card ${cardWidth}px: disconnected state must use the idle pixel-art GIF`);
    assert.equal(result.obsoleteEffects, false, `card ${cardWidth}px: obsolete SVG effects must not be reintroduced over the GIF`);
    const expected = {
      "state-connected":{before:"ct-ambient-breathe",after:"none"},
      "state-pending_finalization":{before:"ct-ambient-breathe",after:"none"},
      "state-error":{before:"ct-ambient-alert",after:"none"},
      "state-completed":{before:"ct-ambient-complete",after:"none"},
      "state-charging":{before:"ct-ambient-charge",after:"ct-ambient-sweep"}
    };
    for (const state of result.states) {
      assert.ok(state.beforeOpacity > 0, `${state.state}: ambient background must be visible`);
      assert.equal(state.beforeAnimation, expected[state.state].before, `${state.state}: expected restrained ambient motion`);
      assert.equal(state.afterAnimation, expected[state.state].after, `${state.state}: only charging gets the energy sweep`);
      if (state.state !== "state-charging") assert.equal(state.afterOpacity, 0, `${state.state}: no extra sweep outside charging`);
    }
    const expectedHeight = Math.max(154, Math.min(250, result.visual.width * 0.38));
    assert.ok(Math.abs(result.stage.height - expectedHeight) <= 1, `card ${cardWidth}px: stage height should follow container width`);
    assert.ok(result.scrollWidth <= result.viewportWidth, `card ${cardWidth}px: page must not overflow horizontally`);
    await page.screenshot({ path:join(artifacts, `beta-19-36-card-${cardWidth}.png`), fullPage:true });
    console.log(`Validated Beta 19.34 pixel-art scene at ${cardWidth}px card width`, JSON.stringify(result.stage));
  }
});
test("actual scene layout follows its own container across responsive boundary widths", async t => {
  const page = await startBrowser(t, 1664);
  const host = page.locator("#host");
  const card = page.locator("ev-charge-tracker-card");
  for (const width of [320, 390, 519, 520, 679, 680, 983, 984, 1239, 1240]) {
    await host.evaluate((element, cardWidth) => element.style.setProperty("--fixture-card-width", cardWidth + "px"), width + 40);
    await page.waitForTimeout(30);
    const measured = await card.evaluate(element => {
      const root = element.shadowRoot;
      const visual = root.querySelector(".vehicle-visual");
      const stage = root.querySelector(".vehicle-stage");
      return { containerWidth: visual.getBoundingClientRect().width, stageHeight: stage.getBoundingClientRect().height };
    });
    const expected = Math.max(154, Math.min(250, measured.containerWidth * 0.38));
    assert.ok(Math.abs(measured.stageHeight - expected) <= 1, `actual scene container at ${width}px must use its own width (${measured.containerWidth}px), expected ${expected}px, got ${measured.stageHeight}px`);
  }
});


test("Big Expansion panels remain readable and overflow-free at responsive card widths", async t => {
  await mkdir(artifacts, { recursive:true });
  const page = await startBrowser(t, 1664);
  await page.evaluate(() => {
    const card = document.querySelector("ev-charge-tracker-card");
    const now = Date.now();
    const iso = minutes => new Date(now - minutes * 60000).toISOString();
    card.setConfig({
      name:"Leap C10", vehicle_name:"Leap C10", display_mode:"complete", theme_mode:"light",
      vehicle_visual:{visual_brand:"Leapmotor",visual_model:"C10"},
      battery_reference_capacity_kwh:81.9,
      entities:{
        status:"sensor.ct_status", history:"sensor.ct_history", soc_start:"sensor.ct_soc_start", current_soc:"sensor.ct_soc",
        power:"sensor.ct_power", energy:"sensor.ct_energy", cost:"sensor.ct_cost",
        duration:"sensor.ct_duration", plugged:"binary_sensor.ct_plugged",
        parked:"binary_sensor.ct_parked", soc_rate:"sensor.ct_soc_rate",
        range_rate:"sensor.ct_range_rate", vampire_drain:"sensor.ct_vampire_drain"
      }
    });
    const samples = [
      {at:iso(10),soc_pct:40,power_kw:6.5,energy_kwh:1.0},
      {at:iso(5),soc_pct:41,power_kw:7.0,energy_kwh:1.6},
      {at:iso(0),soc_pct:42,power_kw:7.2,energy_kwh:2.2}
    ];
    card.hass = {
      locale:{language:"es-ES"},
      states:{
        "sensor.ct_status":{state:"charging",attributes:{}},
        "sensor.ct_history":{state:"2.2",attributes:{
          current_session:{status:"charging",location_type:"domestic",charging_type:"ac",started_at:iso(10),session_id:"visual-domestic-ac",soc_start:40,soc_last:42,energy_kwh:2.2,energy_valid:true,curve_samples:samples,categorized_energy_efficiency:{status:"in_progress",category:"domestic_ac",estimated:true,input_energy_kwh:2.4,battery_energy_kwh:2.1,losses_kwh:0.3,efficiency_pct:87.5,measurement_quality:"validated"}},
          sessions:[],latest_session:null,
          vampire_drain:{status:"available",energy_kwh_per_day:1.2,soc_percent_per_day:1.5,average_power_w:50,window_hours:24,sample_count:24,windows:{"24h":{status:"available",energy_kwh_per_day:1.2,soc_percent_per_day:1.5},"7d":{status:"collecting"}}},
          categorized_energy_efficiency:{status:"in_progress",category:"domestic_ac",estimated:true,input_energy_kwh:2.4,battery_energy_kwh:2.1,losses_kwh:0.3,efficiency_pct:87.5,measurement_quality:"validated"},
          charging_analytics:{session_count:4,monthly:{"2026-12":{sessions:4,energy_kwh:90,known_cost:26.6,average_energy_per_session_kwh:22.5,average_duration_minutes:60,average_efficiency_pct:90,currency:"EUR",efficiency_by_category:{domestic_ac:{efficiency_pct:87.5},public_ac:{efficiency_pct:90.0},public_dc:{efficiency_pct:75.0}}}},yearly:{"2026":{sessions:4,energy_kwh:90,known_cost:26.6,currency:"EUR",efficiency_by_category:{domestic_ac:{efficiency_pct:87.5},public_ac:{efficiency_pct:90.0},public_dc:{efficiency_pct:75.0}}}},session_comparisons:[],charging_breakdown:{domestic:{sessions:2,average_efficiency_pct:87.5},public:{sessions:2,sessions_with_cost_pct:100,known_cost_eur:18.0},public_ac:{sessions:1,efficiency_pct:90.0,average_cost_per_kwh_eur:0.4},public_dc:{sessions:1,efficiency_pct:75.0,average_cost_per_kwh_eur:0.5},public_unknown:{sessions:0}}}
        }},
        "sensor.ct_soc":{state:"42",attributes:{unit_of_measurement:"%"}},
        "sensor.ct_soc_start":{state:"40",attributes:{unit_of_measurement:"%"}},
        "sensor.ct_power":{state:"7.2",attributes:{unit_of_measurement:"kW"}},
        "sensor.ct_energy":{state:"2.2",attributes:{unit_of_measurement:"kWh"}},
        "sensor.ct_cost":{state:"0.24",attributes:{unit_of_measurement:"€"}},
        "sensor.ct_duration":{state:"600",attributes:{unit_of_measurement:"s"}},
        "sensor.ct_soc_rate":{state:"12.0",attributes:{unit_of_measurement:"%/h"}},
        "sensor.ct_range_rate":{state:"100",attributes:{unit_of_measurement:"km/h"}},
        "sensor.ct_vampire_drain":{state:"1.2",attributes:{unit_of_measurement:"kWh/d"}},
        "binary_sensor.ct_plugged":{state:"on",attributes:{}},
        "binary_sensor.ct_parked":{state:"off",attributes:{}}
      }
    };
  });
  await page.waitForFunction(() => {
    const root = document.querySelector("ev-charge-tracker-card")?.shadowRoot;
    return Boolean(root?.querySelector(".charging-curve-chart") && root.querySelector(".energy-efficiency") && root.querySelector(".vampire-drain"));
  });
  for (const width of [320,390,500,590,768,1024,1280]) {
    // Reproduce a 500px dashboard column inside a wide desktop viewport.
    await page.setViewportSize({width:width===500?1353:width,height:1000});
    await page.evaluate(w => document.getElementById("host").style.setProperty("--fixture-card-width", w===500?"500px":"100%"),width);
    await page.waitForTimeout(80);
    const result = await page.evaluate(() => {
      const root = document.querySelector("ev-charge-tracker-card").shadowRoot;
      const wrap = root.querySelector(".wrap");
      const selectors = [".charging-curve-chart",".vampire-drain",".energy-efficiency",'[aria-label="Comparativa doméstica y pública"]',".history-summary",".charge-rate-strip"];
      const panels = selectors.map(selector => {
        const element = root.querySelector(selector);
        return element ? {selector,width:element.clientWidth,scrollWidth:element.scrollWidth,height:element.getBoundingClientRect().height} : {selector,missing:true};
      });
      return {
        wrapWidth:wrap.clientWidth,wrapScrollWidth:wrap.scrollWidth,panels,
        panelGaps:[...wrap.children].filter(e=>e.matches(".live-hero,.latest,.battery-health,.vampire-drain,.energy-efficiency,.chart-card,.charts,.history-summary,.history-filter-panel")).map(e=>e.getBoundingClientRect().top-e.previousElementSibling.getBoundingClientRect().bottom),
        activeTileGaps:[...root.querySelectorAll(".metrics,.battery-health-grid,.energy-efficiency-grid,.vampire-drain-grid")].map(e=>getComputedStyle(e).gap),
        batteryValues:[...root.querySelectorAll(".rings .soc .ring span")].map(el=>Number(el.textContent.replace("%","").replace(",", "."))),
        curveSeries:root.querySelectorAll(".charging-curve-chart .curve-series").length,
        hasAnalytics:root.querySelector('[aria-label="Estadísticas mensuales y anuales"]') !== null,
        hasVampire:root.querySelector('[aria-label="Consumo de batería en reposo"]') !== null,
        hasEfficiency:root.querySelector('[aria-label="Eficiencia energética por categoría"]') !== null,
        hasSegmentedAnalytics:root.querySelector('[aria-label="Comparativa doméstica y pública"]') !== null,
        efficiencyHeading:root.querySelector(".energy-efficiency-head strong")?.textContent || "",
        segmentedText:root.querySelector('[aria-label="Comparativa doméstica y pública"]')?.textContent || "",
        vampirePadding:getComputedStyle(root.querySelector(".vampire-drain")).padding,
        vampireBorderRadius:getComputedStyle(root.querySelector(".vampire-drain")).borderRadius,
        vampireFontSize:getComputedStyle(root.querySelector(".vampire-drain-head strong")).fontSize,
        vampireFontWeight:getComputedStyle(root.querySelector(".vampire-drain-head strong")).fontWeight,
        vampireValues:[...root.querySelectorAll(".vampire-drain-item strong")].map(el=>({text:el.textContent,clientWidth:el.clientWidth,scrollWidth:el.scrollWidth})),
        efficiencyGridColumns:getComputedStyle(root.querySelector(".energy-efficiency-grid")).gridTemplateColumns.split(" ").length,
        chartColumns:getComputedStyle(root.querySelector(".charts")).gridTemplateColumns.split(" ").length,
        efficiencyValues:[...root.querySelectorAll(".energy-efficiency-item strong")].map(el=>({text:el.textContent,clientWidth:el.clientWidth,scrollWidth:el.scrollWidth})),
        rateText:root.querySelector(".charge-rate-strip")?.textContent || ""
      };
    });
    assert.ok(result.panelGaps.every(g=>Math.abs(g-14)<1),`card ${width}px: active panels must retain a 14px gap ${JSON.stringify(result.panelGaps)}`);
    assert.ok(result.activeTileGaps.length>=4&&result.activeTileGaps.every(g=>g==="8px"),`card ${width}px: active tiles must retain an 8px gap`);
    assert.equal(result.batteryValues.length,2,`card ${width}px: both live battery rings must render`);
    assert.ok(Math.abs(result.batteryValues[0]-40)<0.05,`card ${width}px: initial SOC ring must show 40%, got ${result.batteryValues[0]}`);
    assert.ok(Number.isFinite(result.batteryValues[1]) && result.batteryValues[1]>40 && result.batteryValues[1]<=100,`card ${width}px: current SOC ring must show a valid progressed value, got ${result.batteryValues[1]}`);
    assert.equal(result.curveSeries,3,`card ${width}px: all three charging-curve series must render`);
    assert.equal(result.hasAnalytics,true,`card ${width}px: monthly/yearly analytics must render`);
    assert.equal(result.hasVampire,true,`card ${width}px: Vampire Drain panel must render`);
    assert.equal(result.hasEfficiency,true,`card ${width}px: categorized efficiency panel must render`);
    assert.match(result.efficiencyHeading,/DOMÉSTICA · AC/, `card ${width}px: active session must show its category`);
    assert.equal(result.hasSegmentedAnalytics,true,`card ${width}px: domestic/public comparison must render`);
    assert.match(result.segmentedText,/Doméstica AC/);
    assert.match(result.segmentedText,/Pública AC/);
    assert.match(result.segmentedText,/Pública DC/);
    assert.match(result.segmentedText,/87,5%|87\.5%/);
    assert.match(result.segmentedText,/90%|90,0%|90\\.0%/);
    assert.match(result.segmentedText,/75%|75,0%|75\\.0%/);
    assert.notEqual(result.vampirePadding,"0px",`card ${width}px: Vampire Drain panel must have visual padding`);
    assert.notEqual(result.vampireBorderRadius,"0px",`card ${width}px: Vampire Drain panel must have rounded corners`);
    assert.ok(parseFloat(result.vampireFontSize)>=12&&parseFloat(result.vampireFontSize)<=16&&parseInt(result.vampireFontWeight)>=700,`card ${width}px: Vampire Drain title must use V4 component typography`);
    assert.equal(result.efficiencyGridColumns,width <= 640 ? 2 : 4,`viewport ${width}px: AC/DC metrics must use responsive columns`);
    if (width <= 640) assert.equal(result.chartColumns,1,`card ${width}px: chart columns must respond to the card, not the viewport`);
    for (const value of [...result.vampireValues,...result.efficiencyValues]) {
      assert.ok(value.scrollWidth <= value.clientWidth + 1,`viewport ${width}px: metric must be fully readable: ${value.text} (${value.scrollWidth}/${value.clientWidth})`);
    }
    assert.match(result.rateText,/SOC\/h/);
    assert.match(result.rateText,/km\/h/);
    assert.ok(result.wrapScrollWidth <= result.wrapWidth + 1,`card ${width}px: card content must not overflow horizontally (${result.wrapScrollWidth}/${result.wrapWidth})`);
    for (const panel of result.panels) {
      assert.equal(panel.missing,undefined,`card ${width}px: ${panel.selector} must be present`);
      assert.ok(panel.scrollWidth <= panel.width + 1,`card ${width}px: ${panel.selector} must not overflow (${panel.scrollWidth}/${panel.width})`);
    }
    await page.screenshot({path:join(artifacts,`beta-0.2.23-big-expansion-${width}.png`),fullPage:true});
  }
});

test("real HA charge-cycle snapshots render the public AC/DC and home AC card without layout or accounting divergence", async t => {
  const snapshotDir = await mkdtemp(join(tmpdir(), "ct-visual-charge-"));
  t.after(() => rm(snapshotDir, {recursive:true,force:true}));
  // Use the integration's actual sensor payloads instead of hand-authored
  // frontend records. The workflow has already installed Home Assistant Core.
  execFileSync(process.env.CHARGETRACK_PYTHON || "python", ["-m","pytest","-q","tests/test_functional_charge_matrix.py","-k","real_ha_events_charge_matrix"], {
    cwd:root,env:{...process.env,CHARGETRACK_CARD_SNAPSHOTS:snapshotDir},stdio:"inherit",timeout:120000,
  });
  const files=(await readdir(snapshotDir)).filter(name=>name.includes("-False-"));
  assert.equal(files.length,13,"five public DC, five public AC, three domestic AC checkpoints");
  await mkdir(artifacts,{recursive:true});
  const page=await startBrowser(t,390);
  for (const width of [390,1024]) {
    await page.setViewportSize({width,height:1000});
    await page.evaluate(()=>document.getElementById("host").style.setProperty("--fixture-card-width","100%"));
    for (const file of files.sort()) {
      const fixture=JSON.parse(await readFile(join(snapshotDir,file),"utf8"));
      const result=await page.evaluate(x=>{
        Date.now=()=>Date.parse(x.now);
        const card=document.querySelector("ev-charge-tracker-card");
        card.setConfig({name:"Functional simulation",display_mode:"complete",theme_mode:"light",show_range_history:false,battery_reference_capacity_kwh:81.9,entities:x.entities});
        card.hass={states:x.states,locale:{language:"es-ES"}};
        const root=card.shadowRoot;
        const text=sel=>root.querySelector(sel)?.textContent?.trim().replace(/\s+/g," ")||"";
        const panels=[".latest",".charging-curve-chart",".energy-efficiency",".history-summary"].map(selector=>{
          const el=root.querySelector(selector);
          return el?{selector,width:el.clientWidth,scrollWidth:el.scrollWidth}:null;
        }).filter(Boolean);
        return {
          scene:root.querySelector(".vehicle-stage").className,
          power:text(".session-power-reading strong"),
          energy:text(".session-energy-reading strong"),
          category:text(".energy-efficiency-head strong"),
          rings:[...root.querySelectorAll(x.phase==="completed"?".last-session-panel .ring span":".rings-live .ring span")].map(el=>el.textContent),
          cost:text(".last-session-metrics .session-energy-reading:nth-child(2) strong"),
          locationControls:root.querySelectorAll(".session-location-select").length,
          publicCostControls:root.querySelectorAll(".public-cost-input").length,
          publicReceiptControls:root.querySelectorAll(".public-receipt-input").length,
          receiptOverflow:[...root.querySelectorAll(".public-receipt-control")].some(el=>el.scrollWidth>el.clientWidth+1),
          forecast:text(".forecast-panel .forecast-time"),
          curveSeries:root.querySelectorAll(".charging-curve-chart .curve-series").length,
          estimatedCurve:root.querySelector(".charging-curve-chart")?.textContent.includes("Energía batería estimada"),
          panels,invalid:root.textContent.includes("Carga activa con cable desconectado"),
        };
      },fixture);
      const pub=fixture.kind.startsWith("public"), dc=fixture.kind==="public_dc", phase=fixture.phase;
      const expectedScene=phase==="completed"?"disconnected":phase==="pause"?"pause":"charging";
      assert.ok(result.scene.includes("state-"+expectedScene),file);
      assert.equal(result.invalid,false,file);
      assert.match(result.category,dc?/PÚBLICA · DC/:pub?/PÚBLICA · AC/:/DOMÉSTICA · AC/,file);
      assert.equal(result.rings.length,2,file);
      assert.equal(result.rings[0],"20,0%",file);
      if (phase==="completed") {
        assert.equal(result.cost,pub?"4,25 €":"0,08 €",file);
        assert.equal(result.locationControls,1,file+" legacy history profile");
        assert.equal(result.publicCostControls,pub?1:0,file+" public cost input");
        assert.equal(result.publicReceiptControls,pub?1:0,file+" public receipt input");
        assert.equal(result.receiptOverflow,false,file+" receipt field overflows");
        if (result.forecast.includes("restantes")) assert.doesNotMatch(result.forecast,/No se puede calcular la previsión/);
        assert.equal(result.rings[1],dc?"45,0%":pub?"21,8%":"20,8%",file);
      } else {
        const power=phase==="pause"?"0,00":dc?"128,40":pub?"9,60":"4,50";
        assert.equal(result.power,power+" kW",file);
      }
      const energy=dc?"21,4":pub?"1,6":"0,75";
      if (phase!=="start") {
        assert.equal(result.energy,energy+" kWh",file);
        assert.equal(result.curveSeries,pub?6:3,file);
        assert.equal(result.estimatedCurve,pub,file);
      }
      for (const panel of result.panels) {
        assert.ok(panel.width>0 && panel.scrollWidth<=panel.width+1, width+"px "+file+" "+panel.selector+" "+panel.scrollWidth+"/"+panel.width);
      }
      if (phase==="active" || phase==="completed") {
        await page.screenshot({path:join(artifacts,`functional-${fixture.kind}-${phase}-${width}.png`),fullPage:true});
      }
    }
  }
});

test("linked Lovelace editor hides sensor overrides but keeps visual preferences", async t => {
  const page = await startBrowser(t, 390);
  const result = await page.evaluate(async () => {
    const editor = document.createElement("ev-charge-tracker-card-editor");
    document.body.append(editor);
    editor.setConfig({
      profile_entry_id: "profile-1", profile_manual_override: true,
      display_mode: "complete", theme_mode: "dark", max_history: 12,
      entities: { current_soc: "sensor.stale", history: "sensor.stale_history" },
    });
    let config;
    editor.addEventListener("config-changed", event => { config = event.detail.config; });
    editor.hass = { states: {}, callWS: async () => ({ profiles: [{
      entry_id: "profile-1", entities: { current_soc: "sensor.canonical", history: "sensor.canonical_history" },
      battery_reference_capacity_kwh: 81.9, battery_charging_efficiency: .8,
    }] }) };
    // Flush the actual asynchronous profile loading and custom-element render.
    await new Promise(resolve => setTimeout(resolve, 20));
    const root = editor.shadowRoot;
    const picker = root.querySelector("[data-key='current_soc']");
    picker.value = "sensor.try_override";
    picker.dispatchEvent(new CustomEvent("value-changed", { detail: { value: "sensor.try_override" } }));
    const theme = root.getElementById("theme_mode");
    theme.value = "light";
    theme.dispatchEvent(new Event("change"));
    return {
      sensorControlsHidden: getComputedStyle(root.getElementById("entityFields")).display === "none",
      manualToggleHidden: getComputedStyle(root.getElementById("manualToggle")).display === "none",
      pickerDisabled: picker.disabled,
      source: config.entities.current_soc, history: config.entities.history,
      theme: config.theme_mode, display: config.display_mode, maxHistory: config.max_history,
      manual: config.profile_manual_override,
    };
  });
  assert.equal(result.sensorControlsHidden, true);
  assert.equal(result.manualToggleHidden, true);
  assert.equal(result.pickerDisabled, true);
  assert.equal(result.source, "sensor.canonical");
  assert.equal(result.history, "sensor.canonical_history");
  assert.equal(result.manual, false);
  assert.equal(result.theme, "light");
  assert.equal(result.display, "complete");
  assert.equal(result.maxHistory, 12);
});

test("mobile forecast shows old values with age and does not assert charge unnecessary", async t => {
  const page = await startBrowser(t,390);
  await page.evaluate(()=>document.getElementById("host").style.setProperty("--fixture-card-width","100%"));
  const result = await page.evaluate(() => {
    const card=document.querySelector("ev-charge-tracker-card");
    const now=new Date().toISOString(), old=new Date(Date.now()-7*86400000).toISOString();
    card.setConfig({display_mode:"complete",battery_reference_capacity_kwh:81.9,entities:{
      status:"sensor.status",current_soc:"sensor.soc",soc_target:"sensor.target",odometer:"sensor.odo",range:"sensor.range",
    }});
    card.hass={states:{
      "sensor.status":{state:"idle",attributes:{}},
      "sensor.soc":{state:"93",last_reported:old,attributes:{unit_of_measurement:"%"}},
      "sensor.target":{state:"90",last_reported:now,attributes:{unit_of_measurement:"%"}},
      "sensor.odo":{state:"12345",last_reported:old,attributes:{unit_of_measurement:"km"}},
      "sensor.range":{state:"350",last_reported:old,attributes:{unit_of_measurement:"km"}},
    }};
    const root=card.shadowRoot, telemetry=root.querySelector(".live-hero"), forecast=root.querySelector(".forecast-panel");
    return {text:root.textContent, forecast:forecast.textContent, batt:root.querySelector(".live-reading").textContent,
      telemetryOverflow:telemetry.scrollWidth-telemetry.clientWidth, forecastOverflow:forecast.scrollWidth-forecast.clientWidth};
  });
  assert.match(result.batt,/93/);
  assert.match(result.text,/hace 7 d/);
  assert.match(result.forecast,/POR CONFIRMAR/);
  assert.doesNotMatch(result.forecast,/NO NECESITA CARGA/);
  assert.ok(result.telemetryOverflow<=1 && result.forecastOverflow<=1);
});

test("public SOC energy fallback and separately measured energy remain readable at phone widths", async t => {
  const page = await startBrowser(t, 590);
  await page.evaluate(() => {
    const card = document.querySelector("ev-charge-tracker-card");
    const now = new Date();
    const started = new Date(now.getTime() - 15*60000).toISOString();
    const observed = now.toISOString();
    const record = {
      status:"charging", location_type:"public", charging_type:"dc",
      started_at:started, soc_start:73, public_live_soc_pct:81, public_live_soc_at:observed,
      public_live_power_kw:43.57, public_live_power_at:observed, energy_valid:false, energy_kwh:0,
      public_estimated_battery_energy_kwh:6.552, public_estimated_battery_energy_status:"in_progress",
      public_estimated_battery_energy_at:observed, public_estimate_capacity_kwh:81.9,
      curve_samples:[
        {at:started,public_curve_segment:0,soc_pct:73,soc_at:started,power_kw:43.57,power_at:started},
        {at:observed,public_curve_segment:0,soc_pct:81,soc_at:observed,power_kw:33.27,power_at:observed,
          estimated_battery_energy_kwh:6.552,estimated_battery_energy_at:observed}]
    };
    card.setConfig({display_mode:"complete", entities:{status:"sensor.ct_status",history:"sensor.ct_history",energy:"sensor.ct_energy"}});
    card.hass = {locale:{language:"es-ES"},states:{
      "sensor.ct_status":{state:"charging",attributes:{}},
      "sensor.ct_energy":{state:"unavailable",attributes:{unit_of_measurement:"kWh"}},
      "sensor.ct_history":{state:"0",attributes:{current_session:record,sessions:[]}}
    }};
  });
  const host = page.locator("#host");
  const card = page.locator("ev-charge-tracker-card");
  for (const width of [320,390,590]) {
    await page.setViewportSize({width,height:1000});
    await host.evaluate((el,w)=>el.style.setProperty("--fixture-card-width",w+"px"),width);
    await page.waitForFunction(()=>document.querySelector("ev-charge-tracker-card")?.shadowRoot?.querySelector(".session-energy-reading")?.innerText.includes("ESTIMADA"));
    const result = await card.evaluate(el=>{
      const root=el.shadowRoot, reading=root.querySelector(".session-energy-reading"), power=root.querySelector(".session-power-reading");
      const rr=reading.getBoundingClientRect(), pr=power.getBoundingClientRect();
      const chart=root.querySelector(".charging-curve-chart");
      const powerCurve=chart.querySelector('svg[aria-label="Potencia"]');
      const gap=powerCurve.querySelector(".curve-gap");
      const css=getComputedStyle(gap);
      return {estimated:reading.innerText,curve:chart.textContent,
        overlaps:pr.right>rr.left+1, clip:reading.scrollWidth>reading.clientWidth+1,
        chartOverflow:chart.scrollWidth-chart.clientWidth, gapDash:css.strokeDasharray,
        markers:powerCurve.querySelectorAll(".curve-point").length, gapWidth:gap.getBoundingClientRect().width};
    });
    assert.match(result.estimated,/≈ 6[.,]55\s*kWh/);
    assert.match(result.estimated,/ENERGÍA BATERÍA ESTIMADA/);
    assert.match(result.curve,/Energía batería estimada/);
    assert.match(result.curve,/Línea discontinua: más de 10 min/);
    assert.equal(result.markers,2);
    assert.notEqual(result.gapDash,"none");
    assert.ok(result.gapWidth>0 && result.chartOverflow<=1);
    assert.equal(result.overlaps,false);
    assert.equal(result.clip,false);
  }
  const powerPlot=card.locator('[data-curve-series="power_kw"]');
  const powerSvg=powerPlot.locator("svg");
  await powerSvg.scrollIntoViewIfNeeded();
  const bounds=await powerSvg.boundingBox();
  await page.mouse.move(bounds.x+bounds.width/2,bounds.y+bounds.height/2);
  assert.match(await powerPlot.locator(".curve-tooltip").innerText(),/Sin muestra conservada/);
  await powerSvg.focus();await powerSvg.press("End");
  assert.match(await powerPlot.locator(".curve-tooltip").innerText(),/Potencia: 33,27 kW/);
  const estimatedPlot=card.locator('[data-curve-series="estimated_battery_energy_kwh"]');
  await estimatedPlot.locator("svg").focus();await estimatedPlot.locator("svg").press("End");
  assert.match(await estimatedPlot.locator(".curve-tooltip").innerText(),/Energía batería estimada: 6,55 kWh/);
  assert.equal(await powerPlot.locator(".curve-tooltip").isVisible(),false);
});

test("mobile public session shows stale telemetry and last power without falsely confirming charging", async t => {
  const page=await startBrowser(t,390);
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card");
    const old=new Date(Date.now()-20*60000).toISOString();
    card.setConfig({display_mode:"complete",entities:{status:"sensor.ct_status",history:"sensor.ct_history",energy:"sensor.ct_energy"}});
    card.hass={locale:{language:"es-ES"},states:{
      "sensor.ct_status":{state:"charging",attributes:{}},
      "sensor.ct_energy":{state:"unavailable",attributes:{unit_of_measurement:"kWh"}},
      "sensor.ct_history":{state:"0",attributes:{current_session:{status:"charging",location_type:"public",charging_type:"dc",
        started_at:old,public_vehicle_cable_connected:null,public_live_soc_pct:null,public_live_power_kw:null,
        public_display_soc_pct:83,public_display_soc_at:old,public_display_power_kw:33.27,public_display_power_at:old,energy_valid:false},sessions:[]}}
    }};
  });
  const host=page.locator("#host"), card=page.locator("ev-charge-tracker-card");
  for (const width of [320,390,590]) {
    await page.setViewportSize({width,height:1000});
    await host.evaluate((el,w)=>el.style.setProperty("--fixture-card-width",w+"px"),width);
    const result=await card.evaluate(el=>{
      const root=el.shadowRoot, status=root.querySelector(".status"), power=root.querySelector(".session-power-reading");
      const wrap=root.querySelector(".wrap");
      return {status:status.innerText,className:status.className,power:power.innerText,
        overflow:wrap.scrollWidth-wrap.clientWidth, powerOverflow:power.scrollWidth-power.clientWidth};
    });
    assert.match(result.status,/Telemetría desactualizada/);
    assert.match(result.className,/warn/);
    assert.doesNotMatch(result.className,/active/);
    assert.match(result.power,/33[.,]27\s*kW/);
    assert.match(result.power,/ÚLTIMA POTENCIA · hace 20 min/);
    assert.ok(result.overflow<=1 && result.powerOverflow<=1);
  }
});

test("mobile completed history shows saved ticket next to the decimal editor and updates on confirmation", async t => {
  const page=await startBrowser(t,390);
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card");
    const record={status:"completed",location_type:"public",charging_type:"dc",session_id:"ticket",
      started_at:"2026-12-29T18:00:00Z",ended_at:"2026-12-29T18:30:00Z",energy_valid:true,
      energy_kwh:12,energy_measurement_status:"partial",public_receipt_energy_kwh:25.5,public_cost_eur:10};
    card.setConfig({display_mode:"complete",entities:{status:"sensor.ct_status",history:"sensor.ct_history"}});
    const publish=()=>card.hass={locale:{language:"es-ES"},states:{
      "sensor.ct_status":{state:"idle",attributes:{}},
      "sensor.ct_history":{state:"1",attributes:{profile_entry_id:"profile",latest_session:{...record},sessions:[{...record}]}}
    },callWS:async message=>{
      if(message.type!=="ev_charge_tracker/set_public_session_receipt_energy" || message.entry_id!=="profile") throw Error("wrong session");
      record.public_receipt_energy_kwh=message.energy_kwh; publish(); return {success:true};
    }};
    publish();
  });
  const host=page.locator("#host"), card=page.locator("ev-charge-tracker-card");
  assert.equal(await card.locator(".public-receipt-input").isVisible(),false);
  await card.locator(".history-editor summary").click();
  assert.equal(await card.locator(".public-receipt-input").isVisible(),true);
  for (const width of [320,390,500,590]) {
    await page.setViewportSize({width:width===500?1353:width,height:1000});
    await host.evaluate((el,w)=>el.style.setProperty("--fixture-card-width",w+"px"),width);
    const result=await card.evaluate(el=>{
      const control=el.shadowRoot.querySelector(".public-receipt-control");
      return {saved:control.querySelector(".public-receipt-saved").textContent,
        value:control.querySelector("input").value,overflow:control.scrollWidth-control.clientWidth};
    });
    assert.equal(result.saved,"Guardado: 25,5 kWh");
    assert.equal(result.value,"25.5");
    assert.ok(result.overflow<=1,width+"px: receipt overflows");
  }
  await card.locator(".public-receipt-input").fill("27,75");
  assert.equal(await card.locator(".public-receipt-saved").textContent(),"Guardado: 25,5 kWh");
  await card.locator(".public-receipt-save").click();
  await page.waitForFunction(()=>document.querySelector("ev-charge-tracker-card").shadowRoot.querySelector(".public-receipt-saved").textContent==="Guardado: 27,75 kWh");
  assert.equal(await card.locator(".public-receipt-input").isVisible(),true);
  await card.locator(".public-receipt-input").fill("");
  await card.locator(".public-receipt-save").click();
  await page.waitForFunction(()=>document.querySelector("ev-charge-tracker-card").shadowRoot.querySelector(".public-receipt-saved").textContent==="Sin ticket guardado");
});

test("eight history bars and public efficiency remain legible on a 500px dashboard column and phone", async t => {
  const page=await startBrowser(t,1353);
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card");
    const records=Array.from({length:8},(_,index)=>({
      session_id:"receipt-"+index,status:"completed",location_type:"public",charging_type:"dc",
      started_at:new Date(Date.UTC(2026,11,20-index,18)).toISOString(),
      ended_at:new Date(Date.UTC(2026,11,20-index,19)).toISOString(),
      soc_start:40,soc_end:66,energy_valid:true,energy_kwh:18,
      public_receipt_energy_kwh:28.55+index,public_cost_eur:10+index,
      categorized_energy_efficiency:{category:"public_dc",status:"available",input_energy_method:"manual_public_charger_receipt",measurement_quality:"user_reported",
        input_energy_kwh:28.55,battery_energy_kwh:21.33,losses_kwh:7.22,efficiency_pct:74.7,estimated:true}
    }));
    card.setConfig({display_mode:"complete",entities:{status:"sensor.ct_status",history:"sensor.ct_history"}});
    card.hass={locale:{language:"es-ES"},states:{"sensor.ct_status":{state:"idle",attributes:{}},
      "sensor.ct_history":{state:"8",attributes:{profile_entry_id:"profile",latest_session:records[0],sessions:records}}}};
  });
  const host=page.locator("#host"), card=page.locator("ev-charge-tracker-card");
  for (const width of [320,390,500,700]) {
    await page.setViewportSize({width:width===500||width===700?1353:width,height:1000});
    await host.evaluate((el,w)=>el.style.setProperty("--fixture-card-width",w+"px"),width);
    const result=await card.evaluate(el=>{
      const root=el.shadowRoot, grids=root.querySelector(".charts");
      const labels=[...grids.children].map(chart=>[...chart.querySelectorAll(".bar-label")].filter(e=>getComputedStyle(e).visibility!=="hidden").map(e=>{const r=e.getBoundingClientRect();return {left:r.left,right:r.right};}));
      return {metrics:[...root.querySelectorAll(".energy-efficiency-item strong")].map(e=>({text:e.textContent,scroll:e.scrollWidth,width:e.clientWidth})),
        chartCols:getComputedStyle(grids).gridTemplateColumns.split(" ").length,
        efficiencyCols:getComputedStyle(root.querySelector(".energy-efficiency-grid")).gridTemplateColumns.split(" ").length,
        labels,rows:[...root.querySelectorAll(".row")].map(e=>({height:e.getBoundingClientRect().height,overflow:e.scrollWidth-e.clientWidth})),
        allClosed:[...root.querySelectorAll(".history-editor")].every(e=>!e.open)};
    });
    assert.equal(result.efficiencyCols,width<=640?2:4);
    assert.equal(result.chartCols,width<=640?1:2);
    assert.ok(result.metrics.every(m=>m.scroll<=m.width+1),JSON.stringify(result.metrics));
    assert.equal(result.allClosed,true);
    assert.ok(result.rows.every(row=>row.overflow<=1 && row.height<220),JSON.stringify(result.rows));
    if(width<=640) for(const labels of result.labels) {
      assert.ok(labels.length>=4);
      for(let i=1;i<labels.length;i++) assert.ok(labels[i-1].right<=labels[i].left+1,width+"px: labels overlap "+JSON.stringify(labels));
    }
  }
});

for (const touch of [false,true]) test(`charging curve exposes original points, missing intervals and end legend by ${touch?'touch':'mouse/keyboard'}`, async t => {
  await mkdir(artifacts,{recursive:true});
  const page=await startBrowser(t,touch?390:1353,touch);
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card");
    const start="2026-12-30T00:48:00Z", first="2026-12-30T05:26:00Z", end="2026-12-30T10:30:00Z";
    const session={status:"completed",location_type:"domestic",charging_type:"ac",started_at:start,ended_at:end,session_id:start,soc_start:31,soc_end:70,energy_kwh:41.16,energy_valid:true,
      curve_samples:[{at:first,soc_pct:49,soc_at:"2026-12-30T05:25:00Z",power_kw:4.57,energy_kwh:21.02},{at:"2026-12-30T05:28:00Z",soc_pct:50,power_kw:4.55,energy_kwh:21.17},{at:end,soc_pct:70,power_kw:0,energy_kwh:41.16}]};
    card.setConfig({display_mode:"complete",entities:{status:"sensor.ct_status",history:"sensor.ct_history"}});
    card.hass={locale:{language:"es-ES"},states:{"sensor.ct_status":{state:"idle",attributes:{}},"sensor.ct_history":{state:"1",attributes:{latest_session:session,sessions:[session]}}}};
  });
  const card=page.locator("ev-charge-tracker-card");
  assert.match(await card.locator(".curve-coverage-note").innerText(),/Datos históricos no disponibles/);
  assert.match(await card.locator(".curve-legend").innerText(),/fin de carga observado/);
  const plot=card.locator('[data-curve-series="power_kw"]');
  const svg=plot.locator("svg"), tooltip=plot.locator(".curve-tooltip");
  await svg.scrollIntoViewIfNeeded();
  const rect=await svg.boundingBox(); assert.ok(rect?.width>100);
  const atFraction=async fraction=>{const x=rect.x+rect.width*fraction,y=rect.y+rect.height/2;if(touch)await page.touchscreen.tap(x,y);else await page.mouse.move(x,y);};
  await atFraction(.15);
  assert.equal(await tooltip.isVisible(),true);
  assert.match(await tooltip.innerText(),/Sin muestra conservada/);
  assert.equal(await plot.locator(".curve-selection").isVisible(),false);
  await atFraction(278/582);
  assert.match(await tooltip.innerText(),/Potencia: 4,57 kW/);
  assert.match(await tooltip.innerText(),/278 min/);
  assert.equal(await plot.locator(".curve-selection").isVisible(),true);
  assert.ok(await tooltip.evaluate(el=>{const r=el.getBoundingClientRect(),p=el.parentElement.getBoundingClientRect();return r.left>=p.left-1&&r.right<=p.right+1;}));
  await atFraction(.997);
  assert.match(await tooltip.innerText(),/Potencia: 0 kW/);
  assert.match(await tooltip.innerText(),/582 min/);
  // Re-render as Home Assistant sends an ordinary state update; the selected
  // point stays readable as long as it is still part of the same session.
  await page.evaluate(()=>{const card=document.querySelector("ev-charge-tracker-card");card._render();});
  assert.match(await tooltip.innerText(),/Potencia: 0 kW/);
  if(!touch){
    await svg.focus();await svg.press("Home");
    assert.match(await tooltip.innerText(),/4,57 kW/);
    await svg.press("ArrowRight");assert.match(await tooltip.innerText(),/4,55 kW/);
    await svg.press("Escape");assert.equal(await tooltip.isVisible(),false);
  }
  await page.screenshot({path:join(artifacts,`charging-curve-${touch?'touch':'mouse'}.png`)});
});

for(const nested of [true,false]) test(`telemetry refresh preserves visible history in a ${nested?"nested":"document"} scrolling dashboard`, async t=>{
  const page=await startBrowser(t,1353);
  const before=await page.evaluate(nested=>{
    const host=document.getElementById("host"),card=document.querySelector("ev-charge-tracker-card");
    host.style.cssText=nested?"width:500px;height:600px;overflow-y:auto;overflow-anchor:none":"width:500px;overflow-anchor:none";
    document.documentElement.style.overflowAnchor="none";
    const scroller=nested?host:document.scrollingElement;
    const spacer=document.createElement("div");spacer.style.height="1600px";host.append(spacer);
    const record={status:"completed",location_type:"domestic",charging_type:"ac",session_id:"scroll-session",started_at:"2026-12-30T00:48:00Z",ended_at:"2026-12-30T10:30:00Z",soc_start:25,soc_end:71,energy_kwh:41.16,energy_valid:true};
    card.setConfig({display_mode:"complete",entities:{status:"sensor.ct_status",history:"sensor.ct_history",current_soc:"sensor.ct_soc"}});
    card.hass={locale:{language:"es-ES"},states:{"sensor.ct_status":{state:"idle",attributes:{}},"sensor.ct_soc":{state:"60",attributes:{unit_of_measurement:"%"},last_updated:new Date().toISOString()},"sensor.ct_history":{state:"1",attributes:{latest_session:record,sessions:[record]}}}};
    const row=card.shadowRoot.querySelector(".row");
    scroller.scrollTop=scroller.scrollTop+row.getBoundingClientRect().top+20;
    return {top:row.getBoundingClientRect().top,scroll:scroller.scrollTop};
  },nested);
  assert.ok(before.scroll>200);
  const after=await page.evaluate(nested=>{
    const card=document.querySelector("ev-charge-tracker-card"),host=document.getElementById("host");
    const scroller=nested?host:document.scrollingElement;
    const state=card._hass.states["sensor.ct_history"],record={...state.attributes.latest_session,categorized_energy_efficiency:{category:"domestic_ac",status:"available",input_energy_kwh:41.16,battery_energy_kwh:37.67,losses_kwh:3.49,efficiency_pct:91.5,estimated:true}};
    card.hass={...card._hass,states:{...card._hass.states,"sensor.ct_history":{...state,attributes:{...state.attributes,latest_session:record,sessions:[record],categorized_energy_efficiency:record.categorized_energy_efficiency}}}};
    return {top:card.shadowRoot.querySelector(".row").getBoundingClientRect().top,scroll:scroller.scrollTop};
  },nested);
  assert.ok(Math.abs(after.top-before.top)<=2,`reading position changed: ${JSON.stringify({before,after})}`);
  // After manually scrolling to the top, a refresh must not yank the user back.
  const top=await page.evaluate(nested=>{const card=document.querySelector("ev-charge-tracker-card"),scroller=nested?document.getElementById("host"):document.scrollingElement;scroller.scrollTop=0;card._render();return scroller.scrollTop;},nested);
  assert.equal(top,0);
});

for (const touch of [false,true]) test(`unified chart information and energy/cost bar inspection on ${touch?"phone":"desktop"}`,async t=>{
  const page=await startBrowser(t,touch?390:1353,touch);
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card"),host=document.getElementById("host");host.style.setProperty("--fixture-card-width",innerWidth>600?"500px":"100%");
    const start="2026-12-30T00:48:00Z",end="2026-12-30T10:30:00Z";
    const efficiency={status:"available",category:"domestic_ac",estimated:true,input_energy_kwh:41.16,battery_energy_kwh:37.67,losses_kwh:3.49,efficiency_pct:91.5};
    const latest={status:"completed",location_type:"domestic",charging_type:"ac",session_id:"domestic",currency:"EUR",started_at:start,ended_at:end,soc_start:25,soc_end:71,energy_kwh:41.16,energy_valid:true,cost_status:"partial",known_cost:8.26,categorized_energy_efficiency:efficiency,curve_samples:[{at:"2026-12-30T05:26:00Z",soc_pct:49,power_kw:4.57,energy_kwh:21.02},{at:end,soc_pct:71,power_kw:0,energy_kwh:41.16}]};
    const receipt={status:"completed",location_type:"public",charging_type:"dc",session_id:"ticket",started_at:"2026-12-29T22:05:00Z",ended_at:"2026-12-29T22:18:00Z",energy_kwh:17.29,energy_valid:true,public_receipt_energy_kwh:28.49,public_cost_eur:11.12};
    const partial={...receipt,session_id:"partial",started_at:"2026-12-28T18:51:00Z",ended_at:"2026-12-28T23:21:00Z",public_receipt_energy_kwh:null,public_cost_eur:null,energy_measurement_status:"partial"};
    card.setConfig({display_mode:"complete",show_consumption_history:true,show_range_history:true,entities:{status:"sensor.ct_status",history:"sensor.ct_history",vampire_drain:"sensor.ct_drain",parked:"binary_sensor.ct_parked",plugged:"binary_sensor.ct_plugged",range:"sensor.ct_range",consumption_total_energy:"sensor.ct_total",consumption_total_mileage:"sensor.ct_mileage"}});
    card.hass={locale:{language:"es-ES"},states:{"sensor.ct_status":{state:"idle",attributes:{}},"sensor.ct_drain":{state:"0",attributes:{unit_of_measurement:"kWh/d"}},"binary_sensor.ct_parked":{state:"on",attributes:{}},"binary_sensor.ct_plugged":{state:"off",attributes:{}},"sensor.ct_range":{state:"222",attributes:{unit_of_measurement:"km"}},"sensor.ct_total":{state:"1000",attributes:{unit_of_measurement:"kWh"}},"sensor.ct_mileage":{state:"10000",attributes:{unit_of_measurement:"km"}},
      "sensor.ct_history":{state:"3",attributes:{profile_entry_id:"test-profile",latest_session:latest,sessions:[latest,receipt,partial],categorized_energy_efficiency:efficiency,vampire_drain:{status:"no_detectable_drain",energy_kwh_per_day:0,soc_percent_per_day:0,average_power_w:0,window_hours:24,sample_count:24,windows:{}},charging_analytics:{session_count:3,monthly:{"2026-12":{sessions:3,energy_kwh:86.94,known_cost:19.38,currency:"EUR"}},charging_breakdown:{domestic:{sessions:1},public:{sessions:2,sessions_with_cost_pct:50}}}}}}};
  });
  const card=page.locator("ev-charge-tracker-card");
  const allKeys=await card.locator(".chart-info").evaluateAll(els=>els.map(el=>el.dataset.infoKey));
  for(const key of ["battery-health","charging-curve","vampire-drain","efficiency","range-history","consumption-history","energy-per-charge","cost-per-charge","charging-analytics","charging-comparison","history-summary"]){assert.ok(allKeys.includes(key),`missing information control ${key}`);}
  assert.equal(new Set(allKeys).size,allKeys.length);
  assert.equal(await card.locator(".chart-info[open]").count(),0);
  const info=card.locator('[data-info-key="vampire-drain"]');
  assert.equal(await info.locator(".chart-info-popup").isVisible(),false);
  assert.equal(await card.locator(".vampire-drain-grid").isVisible(),true);
  await info.locator("summary").click();
  assert.equal(await info.locator(".chart-info-popup").isVisible(),true);
  assert.match(await info.locator(".chart-info-popup").innerText(),/Ventana observada/);
  assert.ok(await info.locator(".chart-info-popup").evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  await page.evaluate(()=>document.querySelector("ev-charge-tracker-card")._render());
  assert.equal(await info.locator(".chart-info-popup").isVisible(),true);
  await info.locator("summary").click();assert.equal(await info.locator(".chart-info-popup").isVisible(),false);
  assert.match(await card.locator(".curve-coverage-note").innerText(),/Datos históricos no disponibles/);
  const inspect=async (chart,key,value,source)=>{
    const bars=card.locator(`[data-bar-chart="${chart}"]`);const bar=bars.locator(`[data-bar-key="test-profile:${key}"]`);await bar.scrollIntoViewIfNeeded();const r=await bar.boundingBox();
    if(touch)await page.touchscreen.tap(r.x+r.width/2,r.y+r.height/2);else await page.mouse.move(r.x+r.width/2,r.y+r.height/2);
    const tooltip=bars.locator(".bar-chart-tooltip");assert.equal(await tooltip.isVisible(),true);assert.match(await tooltip.innerText(),value);assert.match(await tooltip.innerText(),source);assert.ok(await tooltip.evaluate(el=>{const r=el.getBoundingClientRect(),b=el.parentElement.getBoundingClientRect();return r.left>=b.left-1&&r.right<=b.right+1;}));
    return tooltip;
  };
  await inspect("energy","ticket",/28,49 kWh/,/Ticket del cargador/);
  await inspect("energy","partial",/17,29 kWh/,/Telemetría del vehículo · parcial/);
  const tip=await inspect("cost","domestic",/8,26 €/,/Coste parcial/);
  await page.evaluate(()=>document.querySelector("ev-charge-tracker-card")._render());
  assert.match(await tip.innerText(),/8,26 €/);
  await inspect("cost","ticket",/11,12 €/,/Coste público introducido/);
  if(!touch){const bar=card.locator('[data-bar-chart="cost"] [data-bar-key="test-profile:domestic"]');await bar.focus();assert.match(await tip.innerText(),/8,26 €/);await bar.press("Escape");assert.equal(await tip.isVisible(),false);}
});

test("ordinary HA updates never detach the card or its unchanged sections, even after paint", async t => {
  const page=await startBrowser(t,1353);
  const result=await page.evaluate(async ()=>{
    const card=document.querySelector("ev-charge-tracker-card"), host=document.getElementById("host");
    host.style.cssText="width:500px;overflow-anchor:auto";
    const start="2026-12-30T00:48:00Z",end="2026-12-30T10:30:00Z";
    const record={status:"completed",location_type:"public",charging_type:"dc",session_id:"ticket-test",started_at:start,ended_at:end,energy_kwh:17.29,energy_valid:true,public_receipt_energy_kwh:28.49,public_cost_eur:11.12,soc_start:54,soc_end:80};
    const states={"sensor.ct_status":{state:"idle",attributes:{}},"sensor.ct_soc":{state:"55",attributes:{unit_of_measurement:"%"},last_updated:new Date().toISOString()},"sensor.ct_history":{state:"1",attributes:{profile_entry_id:"profile",sessions:[record],latest_session:record}}};
    const requests=[];
    const hass={locale:{language:"es-ES"},states,callWS:async req=>{if(req.type==="ev_charge_tracker/set_public_session_receipt_energy")requests.push(req);return {};}};
    card.setConfig({display_mode:"complete",entities:{status:"sensor.ct_status",current_soc:"sensor.ct_soc",history:"sensor.ct_history"}});
    card.hass=hass;
    const root=card.shadowRoot, shell=root.querySelector("ha-card"), wrap=root.querySelector(".wrap"), img=root.querySelector(".state-scene-image"), history=root.querySelector(".row"), plot=root.querySelector('[data-bar-chart="energy"]');
    const details=history.querySelector("details");details.open=true;
    const input=history.querySelector(".public-receipt-input");
    input.value="28,50";input.dispatchEvent(new Event("input",{bubbles:true}));
    input.focus({preventScroll:true});input.setSelectionRange(2,4);
    const scroller=document.scrollingElement;scroller.scrollTop=scroller.scrollTop+history.getBoundingClientRect().top+20;
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    const before=scroller.scrollTop, top=history.getBoundingClientRect().top;
    const changes=[];const observer=new MutationObserver(records=>changes.push(...records));observer.observe(root,{childList:true,subtree:true});
    const results=[];
    for(const soc of [56,57,58]){
      card.hass={...hass,states:{...states,"sensor.ct_soc":{...states["sensor.ct_soc"],state:String(soc),last_updated:new Date().toISOString()}}};
      await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
      results.push({scroll:scroller.scrollTop,top:history.getBoundingClientRect().top,soc:root.querySelector(".live-reading").textContent,focus:root.activeElement===input});
    }
    // Same renderer is also called by the minute freshness timer and history promises.
    card._render();
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    const stayedMounted=[shell,wrap,img,history,plot,input].every(node=>node.isConnected)&&root.querySelector("ha-card")===shell&&root.querySelector(".wrap")===wrap&&root.querySelector(".row")===history;
    const removed=changes.flatMap(m=>[...m.removedNodes]).some(node=>node===shell||node===wrap||node===history||node===plot||node===input||node===img);
    const saved={value:input.value,selection:[input.selectionStart,input.selectionEnd],open:details.open};
    const button=history.querySelector(".public-receipt-save");
    button.click();await new Promise(resolve=>setTimeout(resolve,30));
    observer.disconnect();
    return {before,top,results,stayedMounted,removed,after:scroller.scrollTop,saved,requests};
  });
  assert.ok(result.before>200);
  assert.ok(result.stayedMounted&&!result.removed,JSON.stringify(result));
  assert.ok(result.results.every((r,i)=>Math.abs(r.scroll-result.before)<=2&&Math.abs(r.top-result.top)<=2&&r.soc===String(56+i)+"%"&&r.focus),JSON.stringify(result));
  assert.deepEqual(result.saved,{value:"28,50",selection:[2,4],open:true});
  assert.equal(result.requests.length,1,"repeated renders must not duplicate save listeners");
  assert.equal(result.requests[0].energy_kwh,28.5);
});

for(const mobile of [true,false]) test(`unified analytics and filtered history in ${mobile?"dark mobile":"light narrow desktop"}`,async t=>{
  const page=await startBrowser(t,mobile?390:1353,mobile);
  await page.evaluate(mobile=>{
    const host=document.getElementById("host"),card=document.querySelector("ev-charge-tracker-card");
    host.style.setProperty("--fixture-card-width",mobile?"100%":"500px");
    const make=(key,start,location,charging_type,energy,extra={})=>({session_id:key,status:"completed",started_at:start,ended_at:new Date(Date.parse(start)+3600000).toISOString(),location_type:location,charging_type,energy_kwh:energy,energy_valid:true,currency:"EUR",...extra});
    const dc=make("dc","2026-02-02T09:00:00Z","public","dc",17.29,{public_receipt_energy_kwh:28.49,public_cost_eur:11.12,soc_start:54,soc_end:80,duration_seconds:780,categorized_energy_efficiency:{category:"public_dc",status:"available",efficiency_pct:74.7,input_energy_kwh:28.49,battery_energy_kwh:21.28203}});
    const home=make("home","2026-01-31T23:30:00Z","domestic","ac",40,{cost:8,cost_status:"complete",soc_start:20,soc_end:60,duration_seconds:34920,categorized_energy_efficiency:{category:"domestic_ac",status:"available",efficiency_pct:81.9,input_energy_kwh:40,battery_energy_kwh:32.76}});
    const ac=make("ac","2026-01-05T07:00:00Z","public","ac",10,{public_cost_eur:5,energy_measurement_status:"partial"});
    const pending=make("pending","2025-12-11T07:00:00Z","public","unknown",12,{public_receipt_energy_kwh:12});
    const partial=make("partial","2025-12-10T07:00:00Z","domestic","ac",20,{known_cost:3,cost_status:"partial"});
    const records=[dc,home,ac,pending,partial];
    card.setConfig({display_mode:"complete",theme_mode:mobile?"dark":"light",max_history:2,entities:{status:"sensor.ct_status",history:"sensor.ct_history",cost:"sensor.ct_cost"}});
    card.hass={config:{time_zone:"Europe/Madrid"},locale:{language:"es-ES"},states:{"sensor.ct_status":{state:"idle",attributes:{}},
      "sensor.ct_cost":{state:"8",attributes:{currency:"EUR"}},"sensor.ct_history":{state:"5",attributes:{profile_entry_id:"profile",sessions:records,latest_session:dc}}}};
  },mobile);
  const c=page.locator("ev-charge-tracker-card");
  const overview=c.locator(".analytics-overview"), types=c.locator(".category-overview"), filters=c.locator(".history-filter-panel");
  assert.match(await overview.innerText(),/110,5 kWh/);
  assert.match(await overview.innerText(),/27,12 €/);
  assert.match(await overview.innerText(),/0,279 €\/kWh/);
  assert.match(await overview.innerText(),/2 de 5 cargas con coste y energía válidos/);
  assert.equal(await c.locator(".row").count(),2);
  assert.equal(await c.locator(".legacy-comparison").count(),0);
  assert.match(await types.locator(".kind-domestic_ac").innerText(),/81,9%/);
  assert.match(await types.locator(".kind-public_dc").innerText(),/74,7%/);
  assert.match(await types.locator(".kind-public_ac").innerText(),/Coste\/kWh\s*—/);
  assert.match(await types.innerText(),/Pública · tipo pendiente/);
  const group=c.locator('.period-bucket[data-period-key="all:2026"]');
  await group.locator("summary").click();
  assert.match(await group.innerText(),/Coste público conocido/);
  await page.evaluate(()=>document.querySelector("ev-charge-tracker-card")._render());
  assert.equal(await group.evaluate(el=>el.open),true);
  await group.locator("summary").click();
  await overview.locator('[data-analytics-metric="cost"]').click();
  assert.match(await group.locator("summary").innerText(),/24,12 €/);
  await overview.locator('[data-analytics-period="month"]').click();
  assert.match(await overview.innerText(),/68,5 kWh/);
  assert.match(await overview.innerText(),/19,12 €/);
  assert.match(await overview.innerText(),/Evolución semanal/);
  assert.equal(await overview.locator(".period-bucket").count(),1,"local HA calendar places 31 Jan UTC in February in Madrid");
  await overview.locator(".analytics-bucket-select").selectOption("2026-01");
  assert.match(await overview.innerText(),/10 kWh/);
  assert.match(await types.locator(".kind-public_ac").innerText(),/1 carga/);
  await overview.locator('[data-analytics-period="year"]').click();
  await overview.locator(".analytics-bucket-select").selectOption("2025");
  assert.match(await overview.innerText(),/32 kWh/);
  assert.match(await overview.innerText(),/3 €/);
  assert.match(await overview.innerText(),/Evolución mensual/);
  await overview.locator('[data-analytics-period="all"]').click();
  await c.locator(".history-more").click();assert.equal(await c.locator(".row").count(),4);
  await c.locator(".history-more").click();assert.equal(await c.locator(".row").count(),5);
  await filters.locator(".history-type-filter").selectOption("public_dc");
  assert.equal(await c.locator(".row").count(),1);
  const row=c.locator(".row");
  assert.match(await row.innerText(),/28,49 kWh/);assert.match(await row.innerText(),/11,12 €/);
  assert.match(await row.innerText(),/13 min/);assert.match(await row.innerText(),/74,7%/);
  await row.locator(".history-editor summary").click();
  assert.match(await row.locator(".public-receipt-saved").innerText(),/Guardado: 28,49 kWh/);
  await filters.locator(".history-period-filter").selectOption("2026-01");
  assert.equal(await c.locator(".row").count(),0);
  assert.match(await c.locator(".history-empty").innerText(),/No hay cargas que coincidan/);
  await filters.locator(".history-period-filter").selectOption("2026-02");
  assert.equal(await c.locator(".row").count(),1);
  await page.evaluate(()=>document.querySelector("ev-charge-tracker-card")._render());
  assert.equal(await filters.locator(".history-type-filter").evaluate(el=>el.value),"public_dc");
  assert.equal(await filters.locator(".history-period-filter").evaluate(el=>el.value),"2026-02");
  assert.match(await overview.innerText(),/110,5 kWh/,"history filters do not change total analytics");
  await filters.locator(".history-type-filter").selectOption("all");
  await filters.locator(".history-period-filter").selectOption("all");
  const bounds=await c.evaluate(el=>{
    const root=el.shadowRoot,panels=[...root.querySelectorAll(".analytics-overview,.category-overview,.history-filter-panel,.row")];
    return panels.map(p=>({name:p.className,width:p.clientWidth,scroll:p.scrollWidth}));
  });
  assert.ok(bounds.every(p=>p.scroll<=p.width+1),JSON.stringify(bounds));
  await overview.scrollIntoViewIfNeeded();
  await page.screenshot({path:join(artifacts,`analytics-${mobile?"mobile-dark":"desktop-light"}.png`)});
  await c.locator(".row").first().scrollIntoViewIfNeeded();
  await page.screenshot({path:join(artifacts,`history-${mobile?"mobile-dark":"desktop-light"}.png`)});
});

for(const touch of [false,true]) test(`range and consumption tooltips survive repeated HA updates on ${touch?"touch":"mouse and keyboard"}`,async t=>{
  const page=await startBrowser(t,touch?350:1353,touch);
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card"),host=document.getElementById("host");
    host.style.setProperty("--fixture-card-width",innerWidth>600?"500px":"100%");
    const days=[6,5,4,3].map(d=>new Date(Date.now()-d*86400000).toISOString().slice(0,10)+"T00:00:00Z");
    const statistics={
      "sensor.ct_range":days.map((start,i)=>({start,mean:220+i*10})),
      "sensor.ct_estimated":days.map((start,i)=>({start,mean:400+i*5})),
      "sensor.ct_cltc":days.map((start,i)=>({start,mean:260+i*10})),
      "sensor.ct_cltc_estimated":days.map((start,i)=>({start,mean:480+i*5})),
      "sensor.ct_energy":days.map((start,i)=>({start,state:1000+10*i})),
      "sensor.ct_mileage":days.map((start,i)=>({start,state:5000+50*i})),
      "sensor.ct_average":days.map((start,i)=>({start,mean:19+i/10}))
    };
    // These are Recorder responses, not fabricated rendered tooltip values.
    const states=Object.fromEntries(Object.keys(statistics).map(id=>[id,{state:"250",attributes:{unit_of_measurement:id==="sensor.ct_energy"?"kWh":id==="sensor.ct_average"?"kWh/100 km":"km"}}]));
    states["sensor.ct_status"]={state:"idle",attributes:{}};
    states["sensor.ct_soc"]={state:"55",attributes:{unit_of_measurement:"%"}};
    const session={status:"completed",location_type:"domestic",charging_type:"ac",started_at:days[0],ended_at:days[1],curve_samples:[{at:days[0],soc_pct:40,power_kw:4.5},{at:days[1],soc_pct:60,power_kw:0}]};
    states["sensor.ct_history"]={state:"1",attributes:{latest_session:session,sessions:[session]}};
    card.setConfig({display_mode:"complete",show_range_history:true,show_consumption_history:true,range_history_period:"30d",entities:{status:"sensor.ct_status",current_soc:"sensor.ct_soc",history:"sensor.ct_history",range:"sensor.ct_range",range_estimated:"sensor.ct_estimated",range_cltc:"sensor.ct_cltc",range_cltc_estimated:"sensor.ct_cltc_estimated",consumption_total_energy:"sensor.ct_energy",consumption_total_mileage:"sensor.ct_mileage",consumption_six_week_average:"sensor.ct_average"}});
    card.hass={locale:{language:"es-ES"},states,callWS:async req=>Object.fromEntries((req.statistic_ids||[]).map(id=>[id,statistics[id]||[]]))};
  });
  const card=page.locator("ev-charge-tracker-card");
  await card.locator(".range-data-point").first().waitFor();
  await card.locator(".consumption-data-point").first().waitFor();
  const firstCurve=card.locator(".curve-series").first();
  const styles=await firstCurve.evaluate(el=>({line:parseFloat(getComputedStyle(el.querySelector("path")).strokeWidth),marker:parseFloat(el.querySelector(".curve-point").getAttribute("r")),outline:parseFloat(getComputedStyle(el.querySelector(".curve-point")).strokeWidth)}));
  assert.ok(styles.line<1.6&&styles.marker<=1.15&&styles.outline<=.5, JSON.stringify(styles));
  for(const [selector,pointSelector,first,last] of [
    [".range-history-chart",".range-data-point",/220 km/,/250 km/],
    [".consumption-history-chart",".consumption-data-point",/19 kWh\/100 km/,/19,3 kWh\/100 km/]
  ]){
    const chart=card.locator(selector),svg=chart.locator("svg"),tip=chart.locator(".range-chart-tooltip");
    await svg.scrollIntoViewIfNeeded();
    const positions=await svg.evaluate((el,sel)=>{
      const points=[...el.querySelectorAll(sel)].sort((a,b)=>+a.dataset.time-+b.dataset.time);
      const center=p=>{const r=p.getBoundingClientRect();return r.x+r.width/2;};
      return {first:center(points[0]),last:center(points.at(-1)),y:el.getBoundingClientRect().top+el.getBoundingClientRect().height*.5};
    },pointSelector);
    const inspect=async x=>touch?page.touchscreen.tap(x,positions.y):page.mouse.move(x,positions.y);
    // Hover/tap by x, far from at least one of the plotted series' actual dots.
    await inspect(positions.first);
    assert.equal(await tip.isVisible(),true);assert.match(await tip.innerText(),first);
    await page.evaluate(sel=>{
      const c=document.querySelector("ev-charge-tracker-card");
      c._testHistoricalSvg=c.shadowRoot.querySelector(sel+" svg");
      for(const soc of [56,57,58])c.hass={...c._hass,states:{...c._hass.states,"sensor.ct_soc":{state:String(soc),attributes:{unit_of_measurement:"%"}}}};
      c._render();
      if(c._testHistoricalSvg!==c.shadowRoot.querySelector(sel+" svg"))throw Error("the unchanged SVG was detached");
    },selector);
    assert.equal(await tip.isVisible(),true,"selection survives refresh");assert.match(await tip.innerText(),first);
    await inspect(positions.last);
    assert.match(await tip.innerText(),last,"listeners still work on retained SVG after abort/rebind");
    if(selector.includes("range")){assert.match(await tip.innerText(),/415 km/);assert.match(await tip.innerText(),/495 km/);}
    else{assert.match(await tip.innerText(),/20 kWh\/100 km/);assert.match(await tip.innerText(),/50 km/);}
    assert.ok(await tip.evaluate(el=>{const r=el.getBoundingClientRect(),v=el.parentElement.querySelector(".range-chart-scroll").getBoundingClientRect(),c=el.parentElement.getBoundingClientRect();return r.left>=v.left-1&&r.right<=v.right+1&&r.top>=c.top-1&&r.bottom<=c.bottom+1&&el.scrollWidth<=el.clientWidth+1;}));
    if(!touch){await svg.focus();await svg.press("Home");assert.match(await tip.innerText(),first);await svg.press("End");assert.match(await tip.innerText(),last);await svg.press("Escape");assert.equal(await tip.isVisible(),false);}
  }
});

test("ten refreshed GIFs load with versioned URLs and the completed scene keeps the same stage dimensions", async t=>{
  const page=await startBrowser(t,1353);
  const releaseVersion=JSON.parse(await readFile(join(root,"custom_components/ev_charge_tracker/manifest.json"),"utf8")).version;
  const cases=[
    ["idle","off",null,"idle.gif",887,295],
    ["idle","on",null,"cargador_esperando_ochentero_waiting_doc_v2.gif",887,295],
    ["charging","on",null,"coche_carga_fondo_transparente.gif",887,295],
    ["paused","on",{status:"paused"},"cargador_error_ochentero_pause_arcade.gif",887,295],
    ["stop","on",{status:"stop"},"cargador_error_ochentero_stop_arcade.gif",887,295],
    ["pending_finalization","off",{status:"pending_finalization"},"carga_completa_ochentera_charged_solid.gif",724,362],
    ["unavailable","unavailable",null,"unavailable.gif",887,295],
    [null,"off",null,"not_configured.gif",887,295],
    ["charging","off",null,"alerta_anomalia_ochentera.gif",887,295],
    ["needs_attention","on",null,"cargador_error_ochentero.gif",887,295]
  ];
  for (const width of [320,500,1024]){
    let stageHeight=null;
    for(const [status,plugged,session,name,iw,ih] of cases){
      await page.evaluate(({width,status,plugged,session})=>{
        const host=document.getElementById("host"),card=document.querySelector("ev-charge-tracker-card");
        host.style.setProperty("--fixture-card-width",width+"px");
        card.setConfig({display_mode:"complete",entities:{...(status?{status:"sensor.ct_status"}:{}),plugged:"binary_sensor.ct_plugged",history:"sensor.ct_history"}});
        card.hass={locale:{language:"es-ES"},states:{"sensor.ct_status":{state:status||"unavailable",attributes:{}},"binary_sensor.ct_plugged":{state:plugged,attributes:{}},"sensor.ct_history":{state:"0",attributes:{current_session:session}}}};
      },{width,status,plugged,session});
      await page.waitForFunction(({name,iw,ih})=>{
        const image=document.querySelector("ev-charge-tracker-card").shadowRoot.querySelector(".state-scene-image");
        return image?.src.includes("/"+name+"?v=")&&image.complete&&image.naturalWidth===iw&&image.naturalHeight===ih;
      },{name,iw,ih});
      const result=await page.evaluate(()=>{
        const root=document.querySelector("ev-charge-tracker-card").shadowRoot,stage=root.querySelector(".vehicle-stage"),img=root.querySelector(".state-scene-image");
        const s=stage.getBoundingClientRect(),r=img.getBoundingClientRect();
        // Completed animation has the full union of visible pixels inside y=55..320.
        // Its tall transparent canvas can extend beyond the stage; artwork cannot.
        return {height:s.height,visibleTop:r.top+55/362*r.height-s.top,visibleBottom:s.bottom-(r.top+320/362*r.height),src:img.getAttribute("src")};
      });
      if(stageHeight===null)stageHeight=result.height;
      else assert.ok(Math.abs(result.height-stageHeight)<=1, name+" changed stage height");
      assert.ok(result.src.endsWith("?v="+releaseVersion),result.src);
      if(name.includes("charged_solid"))assert.ok(result.visibleTop>=-1&&result.visibleBottom>=-1,JSON.stringify(result));
    }
  }
});

test("mobile and narrow desktop show stable effective time plus total connection-session time",async t=>{
  const page=await startBrowser(t,1353);
  const card=page.locator("ev-charge-tracker-card");
  await page.evaluate(()=>{
    const c=document.querySelector("ev-charge-tracker-card");
    c.setConfig({display_mode:"complete",entities:{status:"sensor.ct_status",history:"sensor.ct_history",duration:"sensor.ct_duration"}});
    c.hass={locale:{language:"es-ES"},states:{
      "sensor.ct_status":{state:"paused",attributes:{}},
      "sensor.ct_duration":{state:"618",attributes:{}},
      "sensor.ct_history":{state:"0",attributes:{sessions:[],current_session:{
        status:"paused",location_type:"domestic",charging_type:"ac",started_at:"2026-12-30T23:37:00Z",
        duration_seconds:27600,duration_basis:"effective",session_elapsed_seconds:37080
      }}}
    }};
  });
  for (const width of [320,390,500]) {
    await page.setViewportSize({width:Math.max(width,500),height:1000});
    await page.locator("#host").evaluate((el,w)=>el.style.setProperty("--fixture-card-width",w+"px"),width);
    await card.locator(".metrics .metric").first().waitFor();
    assert.match(await card.locator(".metrics .metric").first().innerText(),/7 h 40 min\s+Tiempo efectivo/);
    assert.ok(await card.locator(".wrap").evaluate(el=>el.scrollWidth-el.clientWidth<=1));
    await page.evaluate(()=>{
      const c=document.querySelector("ev-charge-tracker-card");
      const h=c._hass.states["sensor.ct_history"];
      c.hass={...c._hass,states:{...c._hass.states,"sensor.ct_status":{state:"stop",attributes:{}},
        "sensor.ct_history":{...h,attributes:{...h.attributes,current_session:{...h.attributes.current_session,status:"stop",session_elapsed_seconds:39600}}}}};
    });
    assert.match(await card.locator(".metrics .metric").first().innerText(),/7 h 40 min\s+Tiempo efectivo/);
    assert.match(await card.locator(".latest").innerText(),/Tiempo de sesión \(incluidas pausas\): 11 h 0 min/);
  }
});

test("historical public pending and home AC can be corrected to DC with receipt intact on desktop and phone",async t=>{
  const page=await startBrowser(t,1353);
  const card=page.locator("ev-charge-tracker-card");
  await page.evaluate(()=>{
    const c=document.querySelector("ev-charge-tracker-card");
    c.setConfig({display_mode:"complete",entities:{status:"sensor.ct_status",history:"sensor.ct_history",profile_entry_id:"stale-profile"}});
    const base={status:"completed",energy_valid:true,energy_kwh:20,currency:"EUR"};
    const records=[
      {...base,started_at:"2026-12-30T08:00:00Z",ended_at:"2026-12-30T09:00:00Z",session_id:"public-pending",location_type:"public",charging_type:"unknown",public_receipt_energy_kwh:28.49,public_cost_eur:11.12},
      {...base,started_at:"2026-12-29T08:00:00Z",ended_at:"2026-12-29T09:00:00Z",session_id:"home-ac",location_type:"domestic",charging_type:"ac",cost:4,cost_status:"complete"},
    ];
    const states={"sensor.ct_status":{state:"idle",attributes:{}},"sensor.ct_history":{state:"2",attributes:{sessions:records,profile_entry_id:"actual-owner",latest_session:records[0]}}};
    window.typeWrites=[];
    c.hass={locale:{language:"es-ES"},states,callWS:async msg=>{
      if(msg.type!=="ev_charge_tracker/correct_session_charging_type")return {profiles:[]};
      window.typeWrites.push(msg);
      const old=c._hass.states["sensor.ct_history"];
      const sessions=old.attributes.sessions.map(r=>r.session_id===msg.session_id?{...r,charging_type:msg.charging_type,charging_type_manually_corrected:true}:r);
      c.hass={...c._hass,states:{...c._hass.states,"sensor.ct_history":{...old,attributes:{...old.attributes,sessions,latest_session:sessions[0]}}}};
      return {success:true};
    }};
  });
  const pub=card.locator(".row").filter({hasText:"Pública · Tipo pendiente"});
  await pub.locator("summary").click();
  await pub.locator(".session-charging-type-select").selectOption("dc");
  const dc=card.locator(".row").filter({hasText:"Pública · DC"});
  await dc.waitFor();
  assert.match(await dc.innerText(),/28,49 kWh/);assert.match(await dc.innerText(),/11,12 €/);
  assert.match(await dc.innerText(),/Corregida/);
  const home=card.locator(".row").filter({hasText:"Doméstica · AC"});
  await home.locator("summary").click();
  await home.locator(".session-charging-type-select").selectOption("dc");
  const homeDC=card.locator(".row").filter({hasText:"Doméstica · DC"});
  await homeDC.waitFor();assert.match(await homeDC.innerText(),/20 kWh/);
  assert.match(await card.locator(".category-overview .kind-domestic_dc").innerText(),/1 carga/);
  assert.match(await card.locator(".category-overview .kind-domestic_ac").innerText(),/0 cargas/);
  assert.match(await card.locator(".category-overview .kind-public_dc").innerText(),/1 carga/);
  const writes=await page.evaluate(()=>window.typeWrites);assert.equal(writes.length,2);
  assert.ok(writes.every(w=>w.entry_id==="actual-owner"));
  for(const width of [320,390,500,900]){
    await page.setViewportSize({width:Math.max(width,500),height:1000});
    await page.locator("#host").evaluate((el,w)=>el.style.setProperty("--fixture-card-width",w+"px"),width);
    assert.ok(await card.locator(".wrap").evaluate(el=>el.scrollWidth-el.clientWidth<=1));
    assert.ok(await card.locator(".category-overview").evaluate(el=>el.scrollWidth-el.clientWidth<=1));
  }
  await card.locator(".history-type-filter").selectOption("domestic_dc");
  assert.equal(await card.locator(".row").count(),1);
  assert.match(await card.locator(".row").innerText(),/Doméstica · DC/);
});

test("Turbo loads the local face and fits custom mixed-case titles in narrow and wide cards", async t => {
  const page = await startBrowser(t);
  const title = "¿Mi eléctrico? ¡Sí! · C10 ProMax";
  for (const [width, theme] of [[320, "dark"], [390, "light"], [768, "auto"]]) {
    const result = await page.evaluate(async ({ width, theme, title }) => {
      document.getElementById("host").style.setProperty("--fixture-card-width", width + "px");
      const card = document.querySelector("ev-charge-tracker-card");
      card.setConfig({ name: title, theme_mode: theme, entities: { current_soc: "sensor.demo_soc" } });
      card.hass = { states: { "sensor.demo_soc": { state: "68.4", attributes: {} } }, locale: { language: "es-ES" } };
      const faces = await document.fonts.load('20px "ChargeTrack Turbo"', title);
      const top = card.shadowRoot.querySelector(".top");
      const heading = top.querySelector("h2");
      return {
        loaded: faces.some(face => face.status === "loaded"),
        family: getComputedStyle(heading).fontFamily,
        transform: getComputedStyle(heading).textTransform,
        title: heading.textContent,
        overflow: top.scrollWidth - top.clientWidth,
        fill: card.shadowRoot.querySelector(".battery-track span")?.style.width,
      };
    }, { width, theme, title });
    assert.ok(result.loaded);
    assert.match(result.family, /ChargeTrack Turbo/);
    assert.equal(result.transform, "none");
    assert.equal(result.title, title);
    assert.ok(result.overflow <= 1, JSON.stringify(result));
    assert.equal(result.fill, "68.4%");
  }
});

test("main panels and equivalent data tiles have a consistent spacing scale",async t=>{
  const page=await startBrowser(t,1353);
  const c=page.locator("ev-charge-tracker-card");
  const config={
    name:"Leap C10",display_mode:"complete",show_range_history:true,show_consumption_history:true,
    range_history_period:"30d",battery_reference_capacity_kwh:81.9,entities:{
      status:"sensor.ct_status",history:"sensor.ct_history",current_soc:"sensor.ct_soc",range:"sensor.ct_range",
      odometer:"sensor.ct_mileage",consumption_total_mileage:"sensor.ct_mileage",consumption_total_energy:"sensor.ct_energy",
      parked:"binary_sensor.ct_parked",plugged:"binary_sensor.ct_plugged",vampire_drain:"sensor.ct_vampire",battery_health_soh:"sensor.ct_soh",battery_health_capacity:"sensor.ct_capacity",battery_health_degradation:"sensor.ct_loss"
    }
  };
  await page.evaluate(config=>{
    const card=document.querySelector("ev-charge-tracker-card");
    const dates=[7,6,5,4].map(d=>new Date(Date.now()-d*86400000).toISOString());
    const stats={
      "sensor.ct_range":dates.map((start,i)=>({start,mean:220+10*i})),
      "sensor.ct_energy":dates.map((start,i)=>({start,state:1000+10*i})),
      "sensor.ct_mileage":dates.map((start,i)=>({start,state:5000+50*i}))
    };
    const efficiency={status:"available",category:"domestic_ac",efficiency_pct:90,input_energy_kwh:20,battery_energy_kwh:18,losses_kwh:2};
    const records=dates.slice(0,2).map((started_at,i)=>({session_id:"space-"+i,status:"completed",location_type:"domestic",charging_type:"ac",currency:"EUR",
      started_at,ended_at:new Date(Date.parse(started_at)+3600000).toISOString(),energy_kwh:20,energy_valid:true,
      cost:4,cost_status:"complete",soc_start:40,soc_end:62,categorized_energy_efficiency:efficiency,
      curve_samples:[{at:started_at,soc_pct:40,power_kw:4.5,energy_kwh:0},{at:new Date(Date.parse(started_at)+3600000).toISOString(),soc_pct:62,power_kw:0,energy_kwh:20}]}));
    const sensor=(state,unit)=>({state:String(state),attributes:{unit_of_measurement:unit}});
    const states={"sensor.ct_status":sensor("idle",""),"sensor.ct_soc":sensor(62,"%"),"sensor.ct_range":sensor(250,"km"),
      "sensor.ct_mileage":sensor(5150,"km"),"sensor.ct_energy":sensor(1030,"kWh"),"sensor.ct_soh":sensor(95,"%"),
      "binary_sensor.ct_parked":sensor("on",""),"binary_sensor.ct_plugged":sensor("off",""),"sensor.ct_vampire":sensor(0.1,"kWh/d"),"sensor.ct_capacity":sensor(77.8,"kWh"),"sensor.ct_loss":sensor(4.1,"kWh"),
      "sensor.ct_history":{state:"2",attributes:{sessions:records,latest_session:records[0],categorized_energy_efficiency:efficiency,
        vampire_drain:{status:"available",energy_kwh_per_day:0.1,soc_percent_per_day:0.12,average_power_w:4,window_hours:24,sample_count:24}}}};
    card.setConfig(config);
    card.hass={locale:{language:"es-ES"},states,callWS:async req=>Object.fromEntries((req.statistic_ids||[]).map(id=>[id,stats[id]||[]]))};
  },config);
  await c.locator(".range-data-point").first().waitFor();
  await c.locator(".consumption-data-point").first().waitFor();
  for(const [width,theme] of [[320,"dark"],[390,"light"],[500,"light"],[900,"dark"]]){
    await page.setViewportSize({width:width<500?width:1353,height:1000});
    await page.evaluate(({width,theme,config})=>{
      const card=document.querySelector("ev-charge-tracker-card");
      document.getElementById("host").style.setProperty("--fixture-card-width",width+"px");
      card.setConfig({...config,theme_mode:theme});
    },{width,theme,config});
    const result=await c.evaluate(el=>{
      const r=el.shadowRoot,wrap=r.querySelector(".wrap"),rect=e=>e.getBoundingClientRect();
      const panels=[...wrap.children].filter(e=>e.matches(".live-hero,.latest,.battery-health,.vampire-drain,.energy-efficiency,.chart-card,.charts,.history-summary,.history-filter-panel"));
      const samePadding=[...r.querySelectorAll(".chart-card,.battery-health,.vampire-drain,.energy-efficiency,.history-summary")];
      const tileGrids=[...r.querySelectorAll(".metrics,.battery-health-grid,.vampire-drain-grid,.energy-efficiency-grid,.range-summary,.overview-grid,.history-summary-stats,.charge-type-grid,.history-filters,.period-detail-grid")].filter(e=>rect(e).height>0);
      const chartGrid=r.querySelector(".charts"),a=rect(chartGrid.children[0]),b=rect(chartGrid.children[1]);
      return {
        all:panels.map(e=>e.className),gaps:panels.map(e=>({name:e.className,gap:rect(e).top-rect(e.previousElementSibling).bottom})),
        aligned:panels.map(e=>Math.round(rect(e).left)),padding:samePadding.map(e=>getComputedStyle(e).padding),
        tileGaps:tileGrids.map(e=>({name:e.className,gap:getComputedStyle(e).gap})),
        chartGap:Math.abs(a.top-b.top)<1?b.left-a.right:b.top-a.bottom,
        historyGap:rect(r.querySelectorAll(".row")[1]).top-rect(r.querySelector(".row")).bottom,
        consumptionGap:rect(r.querySelector(".consumption-history-chart")).top-rect(r.querySelector(".range-history-chart")).bottom,
        overflow:wrap.scrollWidth-wrap.clientWidth
      };
    });
    for(const required of ["battery-health","charging-curve-chart","vampire-drain","energy-efficiency","range-history-chart","consumption-history-chart","analytics-overview","category-overview","history-filter-panel"]){
      assert.ok(result.all.some(name=>name.split(" ").includes(required)),width+"px missing "+required);
    }
    assert.ok(result.gaps.every(p=>Math.abs(p.gap-14)<1),width+"px: "+JSON.stringify(result.gaps));
    assert.equal(new Set(result.aligned).size,1,width+"px: panel edges must align");
    assert.ok(result.padding.every(p=>p===(width<=420?"12px":"14px")),JSON.stringify(result.padding));
    assert.ok(result.tileGaps.every(p=>p.gap==="8px"),JSON.stringify(result.tileGaps));
    assert.ok(Math.abs(result.chartGap-14)<1);
    assert.ok(Math.abs(result.historyGap-8)<1);
    assert.ok(Math.abs(result.consumptionGap-14)<1);
    assert.ok(result.overflow<=1,width+"px: no horizontal overflow");
  }
  // With optional graphs hidden or compact mode, no reserved gap remains.
  for(const display_mode of ["complete","compact"]){
    await page.evaluate(({config,display_mode})=>document.querySelector("ev-charge-tracker-card").setConfig({...config,display_mode,show_range_history:false,show_consumption_history:false}),{config,display_mode});
    const gaps=await c.evaluate(el=>{
      const r=el.shadowRoot,panels=[...r.querySelector(".wrap").children].filter(e=>e.matches(".live-hero,.latest,.battery-health,.vampire-drain,.energy-efficiency,.chart-card,.charts,.history-summary,.history-filter-panel"));
      return {optional:r.querySelectorAll(".range-history-chart,.consumption-history-chart").length,gaps:panels.map(e=>e.getBoundingClientRect().top-e.previousElementSibling.getBoundingClientRect().bottom)};
    });
    assert.equal(gaps.optional,0);
    assert.ok(gaps.gaps.every(g=>Math.abs(g-14)<1),JSON.stringify(gaps));
  }
});

test("retro target marker uses the same absolute battery scale in preview, charge and pause",async t=>{
  const page=await startBrowser(t,1353);
  const c=page.locator("ev-charge-tracker-card");
  const cfg={name:"Leap C10",display_mode:"complete",entities:{status:"sensor.ct_status",current_soc:"sensor.ct_soc",soc_start:"sensor.ct_start",soc_target:"input_number.ct_goal",history:"sensor.ct_history",plugged:"binary_sensor.ct_plugged"}};
  for(const [width,theme] of [[320,"dark"],[500,"light"],[900,"dark"]]){
    await page.setViewportSize({width:width===320?320:1353,height:1000});
    await page.evaluate(({width,theme,cfg})=>{
      const card=document.querySelector("ev-charge-tracker-card");
      document.getElementById("host").style.setProperty("--fixture-card-width",width+"px");
      card.setConfig({...cfg,theme_mode:theme});
    },{width,theme,cfg});
    for(const [mode,soc,target] of [["idle",62,90],["charging",72,90],["paused",82,80],["charging",45,100],["charging",45,0],["charging",45,105],["charging",null,90]]){
      await page.evaluate(({mode,soc,target})=>{
        const card=document.querySelector("ev-charge-tracker-card");
        const sensor=(v,u="%")=>({state:v===null?"unavailable":String(v),last_updated:new Date().toISOString(),attributes:{unit_of_measurement:u}});
        const now=new Date().toISOString();
        const current_session=mode==="idle"?null:{session_id:"active",status:mode,location_type:"domestic",charging_type:"ac",started_at:now,soc_start:20,soc_last:soc,energy_valid:false};
        card.hass={locale:{language:"es-ES"},states:{
          "sensor.ct_status":sensor(mode,""),"sensor.ct_soc":sensor(soc),"sensor.ct_start":sensor(20),
          "input_number.ct_goal":sensor(target),"binary_sensor.ct_plugged":sensor(mode==="idle"?"off":"on",""),
          "sensor.ct_history":{state:"0",attributes:{current_session,sessions:[]}}
        }};
      },{mode,soc,target});
      const bar=c.locator(".soc-progress");
      await bar.waitFor();
      const visual=await bar.evaluate(el=>{
        const track=el.querySelector(".soc-progress-track"),fill=el.querySelector(".soc-progress-fill"),marker=el.querySelector(".soc-progress-marker");
        const b=el.getBoundingClientRect(),m=marker?.getBoundingClientRect();
        return {width:fill.style.width,marker:marker?.style.getPropertyValue("--ct-soc-target")||null,
          pos:m?(m.left+m.width/2-b.left)/b.width*100:null,protrudes:m?m.top<b.top&&m.bottom>b.bottom:false,
          within:m?m.left>=b.left-1&&m.right<=b.right+1:true,masked:getComputedStyle(el).maskImage,
          trackMasked:getComputedStyle(track).maskImage,role:el.getAttribute("role"),label:el.getAttribute("aria-label")};
      });
      assert.equal(visual.width,`${soc??0}%`,JSON.stringify({mode,soc,target,visual}));
      assert.equal(visual.role,"img");
      assert.match(visual.label,/Escala de 0 a 100%/);
      assert.equal(visual.masked,"none");
      assert.notEqual(visual.trackMasked,"none");
      if(target>=0&&target<=100){
        assert.equal(visual.marker,`${target}%`);
        assert.ok(Math.abs(visual.pos-target)<=1.2 && visual.protrudes && visual.within,JSON.stringify({width,target,visual}));
      }else{
        assert.equal(visual.marker,null);
        assert.match(visual.label,/Objetivo no disponible/);
      }
      if(soc===null)assert.match(visual.label,/Progreso hacia el objetivo no disponible/);
    }
  }
});

test("V4 hierarchy, panel finish and period controls work with actual fixtures in both themes", async t=>{
  const page=await startBrowser(t,1353);
  const c=page.locator("ev-charge-tracker-card");
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card");
    const now=Date.now(), iso=m=>new Date(now-m*60000).toISOString();
    const daily=[6,5,4,3].map(d=>new Date(now-d*86400000).toISOString());
    const range=daily.map((start,i)=>({start,mean:240+i*10}));
    const energy=daily.map((start,i)=>({start,state:1000+10*i,mean:1000+10*i}));
    const mileage=daily.map((start,i)=>({start,state:5000+50*i,mean:5000+50*i}));
    const records={"sensor.range":range,"sensor.energy":energy,"sensor.mileage":mileage};
    const sensor=(v,u)=>({state:String(v),attributes:{unit_of_measurement:u},last_updated:iso(0)});
    const session={session_id:"v4",status:"charging",location_type:"domestic",charging_type:"ac",started_at:iso(20),soc_start:57.4,energy_valid:true,energy_kwh:10,
      cost:1.10,cost_status:"complete",duration_basis:"effective",duration_seconds:9000,session_elapsed_seconds:9000,
      curve_samples:[{at:iso(20),soc_pct:57.4,power_kw:3.9,energy_kwh:0},{at:iso(10),soc_pct:60,power_kw:4.1,energy_kwh:2.33},{at:iso(0),soc_pct:68.4,power_kw:4.0,energy_kwh:10}]};
    const cfg={name:"Leap C10",display_mode:"complete",theme_mode:"light",show_range_history:true,show_consumption_history:true,range_history_period:"30d",
      entities:{status:"sensor.state",history:"sensor.history",current_soc:"sensor.soc",soc_start:"sensor.start",range:"sensor.range",odometer:"sensor.mileage",soc_target:"input_number.goal",power:"sensor.power",energy:"sensor.charge_energy",cost:"sensor.cost",consumption_total_energy:"sensor.energy",consumption_total_mileage:"sensor.mileage",plugged:"binary_sensor.plug",parked:"binary_sensor.park"}};
    const states={"sensor.state":sensor("charging",""),"sensor.soc":sensor(68.4,"%"),"sensor.start":sensor(57.4,"%"),"sensor.range":sensor(286,"km"),
      "sensor.mileage":sensor(10294,"km"),"input_number.goal":sensor(90,"%"),"sensor.power":sensor(4,"kW"),"sensor.cost":sensor(1.1,"€"),
      "sensor.charge_energy":sensor(10,"kWh"),"sensor.energy":sensor(1100,"kWh"),"binary_sensor.plug":sensor("on",""),"binary_sensor.park":sensor("off",""),
      "sensor.history":{state:"0",attributes:{current_session:session,sessions:[]}}};
    card._testV4Requests=[];card._testV4Config=cfg;card._testV4Hass={locale:{language:"es-ES"},states,callWS:async req=>{
      if(req.type==="recorder/statistics_during_period"){card._testV4Requests.push(req);return Object.fromEntries(req.statistic_ids.map(id=>[id,records[id]||[]]));}
      return {};
    }};
    card.setConfig(cfg);card.hass=card._testV4Hass;
  });
  await c.locator(".range-data-point").first().waitFor();
  await c.locator(".consumption-data-point").first().waitFor();
  for(const [width,theme] of [[320,"dark"],[390,"light"],[500,"light"],[900,"dark"]]){
    await page.setViewportSize({width:width<500?width:1353,height:1000});
    await page.evaluate(({width,theme})=>{
      const card=document.querySelector("ev-charge-tracker-card");document.getElementById("host").style.setProperty("--fixture-card-width",width+"px");
      card.setConfig({...card._testV4Config,theme_mode:theme});
    },{width,theme});
    const result=await c.evaluate(el=>{
      const r=el.shadowRoot,wrap=r.querySelector(".wrap"),rect=e=>e.getBoundingClientRect(),at=s=>rect(r.querySelector(s)).top;
      const panel=r.querySelector(".battery-health"),ring=r.querySelector(".session-rings"),delta=r.querySelector(".session-soc-delta"),overview=r.querySelector(".session-overview"),curve=r.querySelector(".curve-series"),period=r.querySelector(".chart-period-selector");
      return {order:[".top",".live-hero",".vehicle-visual",".latest-heading",".session-rings",".soc-progress-wrap",".session-overview",".session-detail-grid"].map(at),
        metrics:[...overview.children].map(e=>({class:e.className,x:rect(e).x,over:e.scrollWidth-e.clientWidth})),
        ringOverflow:ring.scrollWidth-ring.clientWidth,delta:delta.textContent,deltaBetween:rect(delta).left>=rect(ring.firstElementChild).right-1&&rect(delta).right<=rect(ring.lastElementChild).left+1,
        initial:r.querySelector(".soc-progress-initial")?.style.width,gradient:getComputedStyle(wrap).backgroundImage,panel:getComputedStyle(panel).backgroundImage,
        palette:wrap.parentElement.dataset.palette,ringColor:getComputedStyle(ring.querySelector(".ring span")).color,
        chartColumns:getComputedStyle(curve).gridTemplateColumns.split(" ").length,periodButtons:period.querySelectorAll("button").length,
        iRight:rect(panel.querySelector(".chart-info summary")).right>rect(panel).left+rect(panel).width/2,
        overflow:wrap.scrollWidth-wrap.clientWidth};
    });
    assert.ok(result.order.every((v,i)=>!i||v>result.order[i-1]),JSON.stringify(result.order));
    assert.deepEqual(result.metrics.map(x=>x.class),["session-power-reading","session-energy-reading","session-cost-reading"]);
    assert.ok(result.metrics.every((x,i)=>x.over<=1&&(!i||x.x>result.metrics[i-1].x)),JSON.stringify(result.metrics));
    assert.match(result.delta,/\+11[.,]?0?/);
    assert.ok(result.deltaBetween&&result.ringOverflow<=1&&result.overflow<=1,JSON.stringify(result));
    assert.ok(Math.abs(parseFloat(result.initial)-57.4/68.4*100)<.01);
    assert.match(result.gradient,/radial-gradient/);assert.match(result.panel,/linear-gradient/);
    assert.equal(result.palette,theme);
    if(theme==="dark")assert.ok(parseInt(result.ringColor.match(/\d+/)?.[0]||"0")>=200,JSON.stringify(result));
    assert.equal(result.chartColumns,width>=470?3:2);
    assert.equal(result.periodButtons,7);
    assert.ok(result.iRight);
    if(width===500||width===320){
      await mkdir(artifacts,{recursive:true});
      await page.screenshot({path:join(artifacts,`v4-start-${width}-${theme}.png`)});
      await c.locator(".battery-health").scrollIntoViewIfNeeded();
      await page.screenshot({path:join(artifacts,`v4-body-${width}-${theme}.png`)});
      await page.evaluate(()=>window.scrollTo(0,0));
    }
  }
  // Period selection changes only the requested graph, not the editor defaults
  // or other graph, and requests real Recorder statistics for that period.
  const range=c.locator(".range-history-chart"),consumption=c.locator(".consumption-history-chart");
  await range.locator('button[data-chart-period="3m"]').click();
  await range.locator(".range-data-point").first().waitFor();
  assert.equal(await range.locator('button[data-chart-period="3m"]').getAttribute("aria-pressed"),"true");
  assert.equal(await consumption.locator('button[data-chart-period="30d"]').getAttribute("aria-pressed"),"true");
  await consumption.locator('button[data-chart-period="9m"]').click();
  await consumption.locator(".consumption-data-point").first().waitFor();
  assert.equal(await consumption.locator('button[data-chart-period="9m"]').getAttribute("aria-pressed"),"true");
  await page.evaluate(()=>{const card=document.querySelector("ev-charge-tracker-card");card.hass={...card._testV4Hass,states:{...card._testV4Hass.states,"sensor.soc":{state:"69",attributes:{unit_of_measurement:"%"},last_updated:new Date().toISOString()}}};});
  const selections=await c.evaluate(el=>({range:el.config.range_history_period,consumption:el.config.consumption_history_period,requested:el._testV4Requests.map(req=>({range:req.statistic_ids.includes("sensor.range"),days:Math.round((Date.parse(req.end_time)-Date.parse(req.start_time))/86400000)}))}));
  assert.equal(selections.range,"30d");assert.equal(selections.consumption,undefined);
  assert.ok(selections.requested.some(x=>x.range&&x.days===92));
  assert.ok(selections.requested.some(x=>!x.range&&x.days===282));
  assert.equal(await range.locator('button[data-chart-period="3m"]').getAttribute("aria-pressed"),"true");
  assert.equal(await consumption.locator('button[data-chart-period="9m"]').getAttribute("aria-pressed"),"true");
  // Select a real point and confirm same-time readings are synchronized.
  const power=c.locator('[data-curve-series="power_kw"] svg');
  await power.scrollIntoViewIfNeeded();
  await power.focus();await power.press("Home");await power.press("ArrowRight");
  const sync=await c.evaluate(el=>[...el.shadowRoot.querySelectorAll(".curve-series")].map(e=>({value:e.querySelector(".curve-series-value").textContent,guide:!e.querySelector(".curve-sync-guide").hasAttribute("hidden")})));
  assert.match(sync[0].value,/60\s*%/);assert.match(sync[1].value,/4,1|4\.1/);assert.match(sync[2].value,/2,33|2\.33/);
  assert.equal(sync.filter(x=>x.guide).length,2);
  await power.press("Escape");
  assert.equal(await c.locator(".curve-sync-guide:visible").count(),0);
});


test("battery health source and sensitivity remain readable on mobile and desktop",async t=>{
  const page=await startBrowser(t,1353);
  const c=page.locator("ev-charge-tracker-card");
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card");
    card.setConfig({name:"Sample EV",display_mode:"complete",entities:{status:"sensor.ct_idle",history:"sensor.ct_history",battery_health_soh:"sensor.soh",battery_health_capacity:"sensor.capacity",battery_health_degradation:"sensor.loss",battery_health_confidence:"sensor.confidence"}});
    card.hass={locale:{language:"es-ES"},states:{
      "sensor.ct_idle":{state:"idle",attributes:{}},"sensor.ct_history":{state:"0",attributes:{sessions:[]}},
      "sensor.soh":{state:"88.8",attributes:{method:"charger_assumption",soh_range_pct:[77,101],capacity_range_kwh:[63,83],nominal_within_range:true,efficiency_assumption:0.8,dispersion_pct:2,sample_span_days:30}},
      "sensor.capacity":{state:"72.7",attributes:{}},"sensor.loss":{state:"9.2",attributes:{}},"sensor.confidence":{state:"low",attributes:{}}
    }};
  });
  for (const width of [320,390,500,900]) {
    await page.evaluate(width=>document.getElementById("host").style.setProperty("--fixture-card-width",width+"px"),width);
    await c.locator(".battery-health .chart-info summary").click();
    const result=await c.evaluate(el=>{
      const r=el.shadowRoot, p=r.querySelector(".battery-health");
      return {text:p.innerText, open:p.querySelector("details").open, overflow:p.scrollWidth-p.clientWidth};
    });
    assert.match(result.text,/SOH orientativo/);
    assert.match(result.text,/Rango orientativo/);
    assert.match(result.text,/No es un intervalo de confianza estadístico/);
    assert.ok(result.open);
    assert.ok(result.overflow<=1,width+"px: "+JSON.stringify(result));
    await c.locator(".battery-health .chart-info summary").click();
  }
});

test("DC forecast source and pause remain legible on desktop and phone",async t=>{
  const page=await startBrowser(t,1353);
  const c=page.locator("ev-charge-tracker-card");
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card");
    const now=new Date().toISOString(), started=new Date(Date.now()-600000).toISOString();
    card.setConfig({name:"Sample EV",display_mode:"complete",battery_reference_capacity_kwh:81.9,battery_charging_efficiency:.9,soc_target:80,entities:{status:"sensor.ct_status",history:"sensor.ct_history"}});
    const row={status:"completed",location_type:"public",charging_type:"dc",dc_forecast_bands:{"60":20,"65":30,"70":60,"75":90}};
    const current={status:"charging",location_type:"public",charging_type:"dc",started_at:started,public_vehicle_cable_connected:true,public_live_soc_pct:60,public_live_soc_at:now,public_live_power_kw:140,public_live_power_at:now};
    card.hass={locale:{language:"es-ES"},states:{
      "sensor.ct_status":{state:"charging",attributes:{}},
      "sensor.ct_history":{state:"2",attributes:{current_session:current,sessions:[{...row,session_id:"a"},{...row,session_id:"b"}]}}
    }};
  });
  for (const width of [320,390,500,900]) {
    await page.evaluate(width=>document.getElementById("host").style.setProperty("--fixture-card-width",width+"px"),width);
    const result=await c.evaluate(el=>{
      const r=el.shadowRoot, p=r.querySelector(".live-countdown"), box=r.querySelector(".soc-progress-wrap");
      return {text:p.innerText,overflow:box.scrollWidth-box.clientWidth};
    });
    assert.match(result.text,/17 min restantes/);
    assert.match(result.text,/Curva DC histórica/);
    assert.ok(result.overflow<=1,width+"px: "+JSON.stringify(result));
  }
  await c.evaluate(el=>{
    const states=structuredClone(el._hass.states);
    states["sensor.ct_status"].state="paused";
    states["sensor.ct_history"].attributes.current_session.status="paused";
    el.hass={...el._hass,states};
  });
  assert.match(await c.locator(".live-countdown").innerText(),/En pausa/);
});

test("energy provenance, independent range and local dates remain readable on mobile and desktop",async t=>{
  const page=await startBrowser(t,1353);
  const c=page.locator("ev-charge-tracker-card");
  await page.evaluate(()=>{
    const card=document.querySelector("ev-charge-tracker-card");
    card.setConfig({display_mode:"complete",show_range_history:true,show_consumption_history:true,range_history_period:"all",consumption_history_period:"all",consumption_energy_basis:"vehicle",
      entities:{status:"sensor.state",history:"sensor.history",range:"sensor.range",range_estimated:"sensor.projection",consumption_total_energy:"sensor.energy",consumption_total_mileage:"sensor.odo"}});
    const base={status:"completed",ended_at:"2026-07-02T00:00:00Z",currency:"EUR",energy_valid:true};
    const rows=[{...base,session_id:"ticket",started_at:"2026-07-01T00:00:00Z",location_type:"public",charging_type:"dc",public_receipt_energy_kwh:28.49,energy_kwh:11,public_cost_eur:10},
      {...base,session_id:"ota",started_at:"2026-06-30T00:00:00Z",location_type:"public",charging_type:"ac",energy_kwh:9}];
    const sensor=(v,u,attrs={})=>({state:String(v),attributes:{unit_of_measurement:u,...attrs}});
    card.hass={config:{time_zone:"Europe/Madrid"},locale:{language:"es-ES"},states:{
      "sensor.state":sensor("idle",""),"sensor.history":sensor(2,"",{sessions:rows,latest_session:rows[0]}),
      "sensor.range":sensor(300,"km"),"sensor.projection":sensor(400,"km",{projection_status:"retained",consumption_range_km:390,consumption_range_basis:"vehicle_average",consumption_capacity_kwh:81.9,consumption_kwh_per_100km:21,consumption_observed_at:"2026-07-01T08:00:00+02:00"}),
      "sensor.energy":sensor(110,"kWh"),"sensor.odo":sensor(1050,"km")
    }};
    const dates=["2026-05-31T22:00:00Z","2026-06-30T22:00:00Z"];
    card._rangeHistory={"sensor.range":dates.map((start,i)=>({start,mean:250+i*50})),"sensor.projection":dates.map(start=>({start,mean:400}))};
    card._consumptionHistory={"sensor.energy":dates.map((start,i)=>({start,state:100+10*i})),"sensor.odo":dates.map((start,i)=>({start,state:1000+50*i}))};
    card._render();
  });
  for (const width of [320,390,500,900]) {
    await page.evaluate(width=>document.getElementById("host").style.setProperty("--fixture-card-width",width+"px"),width);
    const result=await c.evaluate(el=>{
      const r=el.shadowRoot, p=r.querySelector(".analytics-overview");
      return {text:p.innerText,overflow:p.scrollWidth-p.clientWidth};
    });
    assert.match(result.text,/Cargador\/ticket completo: 1\/2/);
    assert.match(result.text,/Sólo telemetría: 9 kWh/);
    assert.ok(result.overflow<=1,width+"px: "+JSON.stringify(result));
  }
  await c.locator('[data-info-key="range-history"] summary').click();
  assert.match(await c.locator('[data-info-key="range-history"]').innerText(),/390 km al 100%/);
  const point=c.locator(".range-data-point[data-time='"+Date.parse("2026-06-30T22:00:00Z")+"']").first();
  await point.focus();
  assert.match(await c.locator(".range-history-chart .range-chart-tooltip").innerText(),/01 jul 2026|1 jul 2026/);
});
