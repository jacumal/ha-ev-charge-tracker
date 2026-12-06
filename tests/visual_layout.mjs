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
const profiles = [
  { width: 390, name: "phone", height: "190px", carX: "12px", chargerX: "-17px", chargerY: "88px", chargerSize: ".43" },
  { width: 768, name: "tablet", height: "191px", carX: "92px", chargerX: "-122px", chargerY: "-1px", chargerSize: ".7" },
  { width: 1024, name: "desktop", height: "237px", carX: "35px", chargerX: "-74px", chargerY: "-10px", chargerSize: ".7" },
  { width: 1280, name: "wide", height: "237px", carX: "21px", chargerX: "-82px", chargerY: "-10px", chargerSize: ".7" },
];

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

test("ChargeTrack renders the four approved profiles at real browser viewport widths", async t => {
  await mkdir(artifacts, { recursive: true });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  const browser = await chromium.launch({ headless: true });
  t.after(async () => {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  });

  for (const profile of profiles) {
    const page = await browser.newPage({ viewport: { width: profile.width, height: 900 }, deviceScaleFactor: 1 });
    await page.goto(`http://127.0.0.1:${address.port}/`, { waitUntil: "networkidle" });
    await page.locator("ev-charge-tracker-card").waitFor();
    await page.waitForFunction(() => {
      const card = document.querySelector("ev-charge-tracker-card");
      return Boolean(card?.shadowRoot?.querySelector(".vehicle-stage"));
    });
    const result = await page.evaluate(() => {
      const card = document.querySelector("ev-charge-tracker-card");
      const root = card.shadowRoot;
      const stage = root.querySelector(".vehicle-stage");
      const car = root.querySelector(".vehicle-art");
      const charger = root.querySelector(".charger-artwork");
      const style = getComputedStyle(stage);
      const rect = element => {
        const r = element.getBoundingClientRect();
        return { x:r.x, y:r.y, width:r.width, height:r.height, right:r.right, bottom:r.bottom };
      };
      return {
        version: window.ChargeTrackLayoutProfiles ? "profiles-loaded" : "missing",
        vars: {
          height: style.getPropertyValue("--ct-stage-height").trim(),
          carX: style.getPropertyValue("--ct-car-x").trim(),
          chargerX: style.getPropertyValue("--ct-charger-x").trim(),
          chargerY: style.getPropertyValue("--ct-charger-y").trim(),
          chargerSize: style.getPropertyValue("--ct-charger-size").trim(),
        },
        rects: { card:rect(card), stage:rect(stage), car:rect(car), charger:rect(charger) },
        scrollWidth: document.documentElement.scrollWidth,
        viewportWidth: window.innerWidth,
        images: [...root.querySelectorAll("img")].map(img => ({src:img.currentSrc,loaded:img.complete && img.naturalWidth>0})),
      };
    });
    assert.equal(result.version, "profiles-loaded", "shared layout profiles must be registered");
    assert.deepEqual(result.vars, {
      height:profile.height, carX:profile.carX, chargerX:profile.chargerX,
      chargerY:profile.chargerY, chargerSize:profile.chargerSize,
    }, `${profile.name} CSS profile must be selected by the real viewport`);
    for (const key of ["stage","car","charger"]) {
      assert.ok(result.rects[key].width > 0 && result.rects[key].height > 0, `${profile.name}: ${key} must have rendered dimensions`);
    }
    assert.ok(result.scrollWidth <= result.viewportWidth, `${profile.name}: page must not overflow horizontally`);
    assert.ok(result.images.some(image => image.loaded && image.src.includes("Leapmotor-C10.png")), `${profile.name}: bundled Leapmotor C10 image must load`);
    await page.screenshot({ path:join(artifacts, `beta-19-19-${profile.name}-${profile.width}px.png`), fullPage:true });
    await page.close();
    console.log(`Validated ${profile.name} at ${profile.width}px`, JSON.stringify(result.rects));
  }
});

test("actual card CSS selects the correct profile at every breakpoint boundary", async t => {
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  const browser = await chromium.launch({ headless:true });
  t.after(async () => {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  });
  const page = await browser.newPage({ viewport:{width:767,height:900} });
  await page.goto(`http://127.0.0.1:${address.port}/`, { waitUntil:"networkidle" });
  await page.waitForFunction(() => Boolean(document.querySelector("ev-charge-tracker-card")?.shadowRoot?.querySelector(".vehicle-stage")));
  for (const [width, expected] of [[767,"190px"],[768,"191px"],[1023,"191px"],[1024,"237px"],[1279,"237px"],[1280,"237px"]]) {
    await page.setViewportSize({width,height:900});
    const value = await page.locator("ev-charge-tracker-card").evaluate(el =>
      getComputedStyle(el.shadowRoot.querySelector(".vehicle-stage")).getPropertyValue("--ct-stage-height").trim()
    );
    assert.equal(value, expected, `actual ChargeTrack card at ${width}px must select ${expected}`);
  }
});
