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

test("Beta 19.22 state scene and charger effects render at common card widths", async t => {
  await mkdir(artifacts, { recursive: true });
  const page = await startBrowser(t, 1664);
  for (const cardWidth of [390, 590, 768, 1024, 1280]) {
    await page.evaluate(width => document.getElementById("host").style.setProperty("--fixture-card-width", width + "px"), cardWidth);
    await page.waitForTimeout(40);
    const result = await page.evaluate(() => {
      const card = document.querySelector("ev-charge-tracker-card");
      const root = card.shadowRoot;
      const visual = root.querySelector(".vehicle-visual");
      const stage = root.querySelector(".vehicle-stage");
      const frame = root.querySelector(".scene-frame");
      const scene = root.querySelector(".state-scene-image");
      const effects = root.querySelector(".scene-effects");
      const statusLight = root.querySelector(".scene-status-light");
      const caption = root.querySelector(".charger-caption");
      const rect = element => {
        const r = element.getBoundingClientRect();
        return { x: r.x, y: r.y, width: r.width, height: r.height, right: r.right, bottom: r.bottom };
      };
      return {
        visual: rect(visual), stage: rect(stage), frame: rect(frame), scene: rect(scene),
        sceneSrc: scene.currentSrc, sceneLoaded: scene.complete && scene.naturalWidth > 0,
        effects: Boolean(effects), statusLight: Boolean(statusLight), caption: Boolean(caption),
        scrollWidth: document.documentElement.scrollWidth, viewportWidth: innerWidth
      };
    });
    assert.ok(result.visual.width > 0 && result.stage.width > 0 && result.stage.height > 0, `card ${cardWidth}px: visual scene must have dimensions`);
    assert.ok(result.sceneLoaded && result.sceneSrc.includes("/state-scenes/disconnected_light.png"), `card ${cardWidth}px: disconnected light scene must load`);
    assert.ok(result.effects && result.statusLight && result.caption, `card ${cardWidth}px: scene effects and charger caption must exist`);
    const ledStates = await page.evaluate(() => {
      const stage = document.querySelector("ev-charge-tracker-card").shadowRoot.querySelector(".vehicle-stage");
      const led = stage.querySelector(".scene-status-light");
      const path = stage.querySelector(".scene-cable-flow");
      const svg = stage.querySelector(".scene-effects");
      const states = ["state-charging", "state-error", "state-pending_finalization", "state-connected", "state-completed"];
      return {
        preserveAspectRatio: svg.getAttribute("preserveAspectRatio"),
        cablePath: path.getAttribute("d"),
        states: states.map(state => {
          stage.className = "vehicle-stage " + state;
          const style = getComputedStyle(led);
          const pseudo = getComputedStyle(led, "::after");
          const rect = led.getBoundingClientRect();
          const frameRect = stage.querySelector(".scene-frame").getBoundingClientRect();
          return { state, maskOpacity: style.opacity, maskBackground: style.backgroundColor, animation: pseudo.animationName,
            left: rect.left - frameRect.left, top: rect.top - frameRect.top, width: rect.width, height: rect.height,
            stageWidth: frameRect.width, stageHeight: frameRect.height };
        })
      };
    });
    assert.equal(ledStates.preserveAspectRatio, "none", "SVG overlays must use the exact native scene-frame coordinates");
    assert.ok(Math.abs(result.frame.width / result.frame.height - 764 / 255) < 0.01, `card ${cardWidth}px: overlay frame must preserve the source 3:1 aspect ratio`);
    assert.match(ledStates.cablePath, /M553 115 C550 131 543 148 529 154/, "energy path must follow the visible cable");
    for (const led of ledStates.states) {
      assert.equal(led.maskOpacity, "1", `${led.state}: baked-in LED must be masked`);
      assert.notEqual(led.maskBackground, "rgba(0, 0, 0, 0)", `${led.state}: mask must cover static LED`);
      assert.equal(led.animation, "scene-led-pulse", `${led.state}: independent LED must blink`);
      assert.ok(led.left / led.stageWidth >= 0.73 && led.left / led.stageWidth <= 0.77, `${led.state}: mask must cover wallbox indicator horizontally`);
      assert.ok(led.top / led.stageHeight >= 0.27 && led.top / led.stageHeight <= 0.31, `${led.state}: mask must start over the upper LED bar`);
      assert.ok(led.height / led.stageHeight >= 0.38 && led.height / led.stageHeight <= 0.42, `${led.state}: mask must cover both vertical and lower horizontal LED bars`);
    }
    const expectedHeight = Math.max(154, Math.min(250, result.visual.width * 0.38));
    assert.ok(Math.abs(result.stage.height - expectedHeight) <= 1, `card ${cardWidth}px: stage height ${result.stage.height}px should follow container-based clamp (${expectedHeight}px)`);
    assert.ok(result.scrollWidth <= result.viewportWidth, `card ${cardWidth}px: page must not overflow horizontally`);
    await page.screenshot({ path: join(artifacts, `beta-19-22-card-${cardWidth}.png`), fullPage: true });
    console.log(`Validated Beta 19.22 scene at ${cardWidth}px card width`, JSON.stringify(result.stage));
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
