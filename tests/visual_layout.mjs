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

test("Beta 19.28 ambient lighting and one-way electric mist stay integrated and responsive at common card widths", async t => {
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
      const effects = root.querySelector(".scene-effects");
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
        effects:Boolean(effects),
        electricEffectCounts:{
          halo:effects?.querySelectorAll(".scene-electric-mist-halo").length ?? 0,
          core:effects?.querySelectorAll(".scene-electric-mist-core").length ?? 0,
          filaments:effects?.querySelectorAll(".scene-electric-filament").length ?? 0,
          particles:effects?.querySelectorAll(".scene-electric-particle animateMotion").length ?? 0
        },
        chargingEffectStyles:(() => {
          stage.className = "vehicle-stage state-charging";
          const halo = effects?.querySelector(".scene-electric-mist-halo");
          const core = effects?.querySelector(".scene-electric-mist-core");
          const filament = effects?.querySelector(".scene-electric-filament");
          const particle = effects?.querySelector(".scene-electric-particle");
          return {
            haloOpacity:Number(getComputedStyle(halo).opacity),
            haloAnimation:getComputedStyle(halo).animationName,
            coreOpacity:Number(getComputedStyle(core).opacity),
            coreAnimation:getComputedStyle(core).animationName,
            filamentOpacity:Number(getComputedStyle(filament).opacity),
            filamentAnimation:getComputedStyle(filament).animationName,
            particleOpacity:Number(getComputedStyle(particle).opacity)
          };
        })(),
        states, scrollWidth:document.documentElement.scrollWidth, viewportWidth:innerWidth };
    });
    assert.ok(result.visual.width > 0 && result.stage.width > 0 && result.stage.height > 0, `card ${cardWidth}px: scene must retain dimensions`);
    assert.ok(result.sceneLoaded, `card ${cardWidth}px: complete scene image must load`);
    assert.ok(result.effects, `card ${cardWidth}px: SVG effects layer must exist`);
    assert.deepEqual(result.electricEffectCounts, { halo:1, core:1, filaments:1, particles:1 },
      `card ${cardWidth}px: electric mist halo, core, filaments and moving particles must be present`);
    assert.ok(result.chargingEffectStyles.haloOpacity > 0 && result.chargingEffectStyles.coreOpacity > 0 &&
      result.chargingEffectStyles.filamentOpacity > 0 && result.chargingEffectStyles.particleOpacity > 0,
      `card ${cardWidth}px: electric mist must be visible while charging`);
    assert.equal(result.chargingEffectStyles.haloAnimation, "ct-mist-breathe",
      `card ${cardWidth}px: electric halo must breathe during charging`);
    assert.equal(result.chargingEffectStyles.coreAnimation, "ct-energy-travel",
      `card ${cardWidth}px: electric core must travel during charging`);
    assert.equal(result.chargingEffectStyles.filamentAnimation, "ct-energy-travel",
      `card ${cardWidth}px: electric filaments must travel during charging`);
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
    await page.screenshot({ path:join(artifacts, `beta-19-28-card-${cardWidth}.png`), fullPage:true });
    console.log(`Validated Beta 19.28 ambient scene at ${cardWidth}px card width`, JSON.stringify(result.stage));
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
