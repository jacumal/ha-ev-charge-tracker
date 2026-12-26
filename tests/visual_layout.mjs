import test from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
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

async function startBrowser(t, viewportWidth = 1664) {
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: viewportWidth, height: 1000 }, deviceScaleFactor: 1 });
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
  for (const width of [320,390,590,768,1024,1280]) {
    // Exercise actual viewport breakpoints, not a narrow card in a desktop viewport.
    await page.setViewportSize({width,height:1000});
    await page.evaluate(() => document.getElementById("host").style.setProperty("--fixture-card-width", "100%"));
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
        vampireValues:[...root.querySelectorAll(".vampire-drain-item strong")].map(el=>({text:el.textContent,clientWidth:el.clientWidth,scrollWidth:el.scrollWidth})),
        efficiencyGridColumns:getComputedStyle(root.querySelector(".energy-efficiency-grid")).gridTemplateColumns.split(" ").length,
        efficiencyValues:[...root.querySelectorAll(".energy-efficiency-item strong")].map(el=>({text:el.textContent,clientWidth:el.clientWidth,scrollWidth:el.scrollWidth})),
        rateText:root.querySelector(".charge-rate-strip")?.textContent || ""
      };
    });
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
    assert.notEqual(result.vampireFontSize,"16px",`card ${width}px: Vampire Drain title must use component typography`);
    assert.equal(result.efficiencyGridColumns,width <= 520 ? 2 : 4,`viewport ${width}px: AC/DC metrics must use responsive columns`);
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
