import test from "node:test";
import assert from "node:assert/strict";
import {createServer} from "node:http";
import {readFile,mkdir} from "node:fs/promises";
import {resolve,join,extname} from "node:path";
import {fileURLToPath} from "node:url";
import {chromium} from "playwright";
const root=fileURLToPath(new URL("../",import.meta.url));
const types={".html":"text/html",".js":"text/javascript",".gif":"image/gif",".png":"image/png",".ttf":"font/ttf",".svg":"image/svg+xml"};
test("Public-facing static demo works on desktop and phone with synthetic read-only data",async t=>{
  const server=createServer(async(req,res)=>{
    try{
      const path=decodeURIComponent(new URL(req.url,"http://127.0.0.1").pathname);
      const file=resolve(root,"."+path+(path.endsWith("/")?"index.html":""));
      if(!file.startsWith(root))throw Error("path");
      res.setHeader("Content-Type",types[extname(file)]||"application/octet-stream");res.end(await readFile(file));
    }catch{res.writeHead(404);res.end();}
  });
  await new Promise(r=>server.listen(0,"127.0.0.1",r));
  const url="http://127.0.0.1:"+server.address().port+"/";
  let browser;t.after(async()=>{await browser?.close();await new Promise(r=>server.close(r));});
  browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_EXECUTABLE_PATH?{executablePath:process.env.CHROMIUM_EXECUTABLE_PATH}:{})});
  for(const width of [1280,390]){
    const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390,locale:width===390?"es-ES":"de-DE"});
    const errors=[],external=[];
    page.on("pageerror",error=>errors.push(String(error)));
    page.on("request",req=>{if(!req.url().startsWith(url)&&!req.url().startsWith("blob:"))external.push(req.url());});
    await page.goto(url+"demo/",{waitUntil:"networkidle"});
    const card=page.locator("ev-charge-tracker-card");
    await card.locator(".state-scene-image").waitFor();
    await card.locator(".range-data-point").first().waitFor();
    await card.locator(".consumption-data-point").first().waitFor();
    // Native browser Spanish is selected on mobile; any other locale uses English.
    const expectedLanguage=width===390?"es":"en";
    assert.equal(await page.locator("html").getAttribute("lang"),expectedLanguage);
    assert.match(await card.locator(".wrap").innerText(),expectedLanguage==="es"?/BATERÍA ACTUAL/:/CURRENT BATTERY/i);
    await page.locator("#en").click();
    for(const [scenario,visual] of [["home","charging"],["public","charging"],["paused","pause"],["completed","completed"],["idle","disconnected"]]){
      await page.locator('[data-scenario="'+scenario+'"]').click();
      await page.waitForFunction(expected=>{
        const el=document.querySelector("ev-charge-tracker-card")?.shadowRoot?.querySelector(".vehicle-stage");
        return el?.classList.contains("state-"+expected)&&el.querySelector("img")?.naturalWidth>0;
      },visual);
      const result=await card.evaluate(el=>({historyControls:el.shadowRoot.querySelectorAll(".public-cost-input,.session-location-select,.session-charging-type-select,.public-receipt-input").length,
        overflow:document.documentElement.scrollWidth>innerWidth||el.shadowRoot.querySelector(".wrap").scrollWidth>el.shadowRoot.querySelector(".wrap").clientWidth+1,text:el.shadowRoot.querySelector(".wrap").innerText}));
      assert.equal(result.historyControls,0);
      assert.equal(result.overflow,false);
      if(scenario==="public"){assert.match(result.text,/PUBLIC DC/i);assert.match(result.text,/67\s*%/);assert.doesNotMatch(result.text,/Battery unavailable/);}
    }
    // Reproduce slow vehicle reports and a retained diagnostic from the real HA
    // scenario using only the demo's synthetic entities.
    await card.evaluate(el=>{
      const h=el._hass;
      const old=new Date(Date.now()-22*60000).toISOString();
      const states={...h.states};
      for(const id of ["sensor.demo_soc","sensor.demo_target","sensor.demo_odometer"]){
        states[id]={...states[id],last_updated:old,last_reported:old};
      }
      states["sensor.demo_history"]={...states["sensor.demo_history"],attributes:{...states["sensor.demo_history"].attributes,
        diagnostic:"Fin de carga doméstica detectado; sesión pendiente de consolidación: esperando odómetro aumentado"}};
      el.hass={...h,states};
    });
    const englishText=await card.locator(".wrap").innerText();
    assert.match(englishText,/Home AC charging forecast to your battery target/);
    assert.match(englishText,/Last available readings; the data may have changed/);
    assert.match(englishText,/Home charging ended; session awaiting finalization: waiting for odometer increase/);
    assert.doesNotMatch(englishText,/Previsión home|hasta tu target|End de charge|consolidación/);
    await page.locator("#dark").click();await page.locator("#es").click();
    assert.equal(await card.locator(".wrap").getAttribute("data-theme"),"dark");
    assert.equal(await page.locator("html").getAttribute("lang"),"es");
    assert.match(await page.locator("#heading").innerText(),/Conoce cada recarga/);
    assert.match(await card.locator(".wrap").innerText(),/BATERÍA ACTUAL/);
    // The configuration editor follows the same HA locale and retains profile state.
    const editorText=await page.evaluate(async()=>{
      const editor=document.createElement("ev-charge-tracker-card-editor");
      editor.setConfig({name:"Demo",entities:{}});editor.hass={locale:{language:"en-US"},states:{},callWS:async()=>({profiles:[]})};
      const en=editor.shadowRoot.innerText||editor.shadowRoot.textContent;editor.hass={locale:{language:"es-ES"},states:{},callWS:async()=>({profiles:[]})};
      const es=editor.shadowRoot.innerText||editor.shadowRoot.textContent;return {en,es};
    });
    assert.match(editorText.en,/Vehicle and charger profile/);assert.match(editorText.es,/Perfil del vehículo y cargador/);
    const range=card.locator(".range-history-chart");
    await range.locator('button[data-chart-period="3m"]').click();
    assert.equal(await range.locator('button[data-chart-period="3m"]').getAttribute("aria-pressed"),"true");
    assert.equal(external.length,0,external.join(","));
    assert.deepEqual(errors,[]);
    if(process.env.CAPTURE_DEMO_PREVIEW){
      await page.locator('[data-scenario="public"]').click();
      if(width===1280){
        await page.locator("#en").click();await page.locator("#light").click();
        await page.evaluate(()=>window.scrollTo(0,0));
        await mkdir(join(root,"docs/marketing"),{recursive:true});
        await page.screenshot({path:join(root,"docs/marketing/demo-preview.jpg"),type:"jpeg",quality:86});
        await page.locator("#es").click();
        await page.screenshot({path:join(root,"docs/marketing/demo-preview-es.jpg"),type:"jpeg",quality:86});
      }
    }
    await page.close();
  }
});
