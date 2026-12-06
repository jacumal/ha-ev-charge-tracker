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
  { viewportWidth:390, cardWidth:390, containerWidth:350, name:"phone", height:"190px", carX:"12px", chargerX:"-17px", chargerY:"88px", chargerSize:".43" },
  { viewportWidth:1664, cardWidth:590, containerWidth:550, name:"narrow-desktop-card", height:"190px", carX:"0px", chargerX:"0px", chargerY:"15px", chargerSize:".48" },
  { viewportWidth:1664, cardWidth:768, containerWidth:728, name:"tablet-card", height:"191px", carX:"92px", chargerX:"-122px", chargerY:"-1px", chargerSize:".7" },
  { viewportWidth:1664, cardWidth:1024, containerWidth:984, name:"desktop-card", height:"237px", carX:"35px", chargerX:"-74px", chargerY:"-10px", chargerSize:".7" },
  { viewportWidth:1664, cardWidth:1280, containerWidth:1240, name:"wide-card", height:"237px", carX:"21px", chargerX:"-82px", chargerY:"-10px", chargerSize:".7" },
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

test("ChargeTrack selects layout from the actual card container, including a desktop screen with a 590px card", async t => {
  await mkdir(artifacts, { recursive:true });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  const browser = await chromium.launch({ headless:true });
  t.after(async () => { await browser.close(); await new Promise(resolve => server.close(resolve)); });

  for (const profile of profiles) {
    const page = await browser.newPage({ viewport:{width:profile.viewportWidth,height:1000}, deviceScaleFactor:1 });
    await page.goto(`http://127.0.0.1:${address.port}/`, { waitUntil:"networkidle" });
    await page.evaluate(width => document.getElementById("host").style.setProperty("--fixture-card-width", width + "px"), profile.cardWidth);
    await page.locator("ev-charge-tracker-card").waitFor();
    await page.waitForFunction(() => Boolean(document.querySelector("ev-charge-tracker-card")?.shadowRoot?.querySelector(".vehicle-stage")));
    const result = await page.evaluate(() => {
      const card=document.querySelector("ev-charge-tracker-card"), root=card.shadowRoot;
      const stage=root.querySelector(".vehicle-stage"), car=root.querySelector(".vehicle-art"), charger=root.querySelector(".charger-artwork");
      const style=getComputedStyle(stage);
      const rect=el=>{const r=el.getBoundingClientRect();return{x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom};};
      return {vars:{height:style.getPropertyValue("--ct-stage-height").trim(),carX:style.getPropertyValue("--ct-car-x").trim(),chargerX:style.getPropertyValue("--ct-charger-x").trim(),chargerY:style.getPropertyValue("--ct-charger-y").trim(),chargerSize:style.getPropertyValue("--ct-charger-size").trim()},rects:{card:rect(card),stage:rect(stage),car:rect(car),charger:rect(charger)},scrollWidth:document.documentElement.scrollWidth,viewportWidth:innerWidth,images:[...root.querySelectorAll("img")].map(img=>({src:img.currentSrc,loaded:img.complete&&img.naturalWidth>0}))};
    });
    assert.deepEqual(result.vars,{height:profile.height,carX:profile.carX,chargerX:profile.chargerX,chargerY:profile.chargerY,chargerSize:profile.chargerSize},`${profile.name}: profile must be selected by card container width, not viewport width`);
    for(const key of ["stage","car","charger"]) assert.ok(result.rects[key].width>0&&result.rects[key].height>0,`${profile.name}: ${key} must render`);
    assert.ok(result.scrollWidth<=result.viewportWidth,`${profile.name}: page must not overflow`);
    assert.ok(result.images.some(image=>image.loaded&&image.src.includes("Leapmotor-C10.png")),`${profile.name}: Leapmotor C10 image must load`);
    await page.screenshot({path:join(artifacts,`beta-19-20-${profile.name}-viewport-${profile.viewportWidth}-card-${profile.containerWidth}.png`),fullPage:true});
    console.log(`Validated ${profile.name}: viewport ${profile.viewportWidth}px / card ${profile.containerWidth}px`,JSON.stringify(result.rects));
    await page.close();
  }
});

test("actual card CSS selects the correct profile at every container breakpoint boundary", async t => {
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const address=server.address(),browser=await chromium.launch({headless:true});
  t.after(async()=>{await browser.close();await new Promise(resolve=>server.close(resolve));});
  const page=await browser.newPage({viewport:{width:1664,height:1000}});
  await page.goto(`http://127.0.0.1:${address.port}/`,{waitUntil:"networkidle"});
  await page.waitForFunction(()=>Boolean(document.querySelector("ev-charge-tracker-card")?.shadowRoot?.querySelector(".vehicle-stage")));
  const host=page.locator("#host"),card=page.locator("ev-charge-tracker-card");
  for(const [width,expected] of [[519,"190px"],[520,"190px"],[679,"190px"],[680,"191px"],[983,"191px"],[984,"237px"],[1239,"237px"],[1240,"237px"]]){
    await host.evaluate((el,w)=>el.style.setProperty("--fixture-card-width",(w+40)+"px"),width);
    await page.waitForTimeout(30);
    const value=await card.evaluate(el=>getComputedStyle(el.shadowRoot.querySelector(".vehicle-stage")).getPropertyValue("--ct-stage-height").trim());
    assert.equal(value,expected,`actual card at ${width}px must select ${expected}`);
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
