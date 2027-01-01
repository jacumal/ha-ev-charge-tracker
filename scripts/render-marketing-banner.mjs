/** Compose the repository hero from ChargeTrack's own brand + actual synthetic
 * documentation screenshots. No external images, telemetry, or AI mockups.
 * Requires Inkscape and ImageMagick; run from any directory with Node.
 */
import {readFileSync,writeFileSync,mkdirSync,mkdtempSync,rmSync} from "node:fs";
import {execFileSync} from "node:child_process";
import {fileURLToPath} from "node:url";
import {join} from "node:path";
import {tmpdir} from "node:os";
const root=fileURLToPath(new URL("../",import.meta.url));
const dir=join(root,"docs","marketing");mkdirSync(dir,{recursive:true});
const tmp=mkdtempSync(join(tmpdir(),"ct-marketing-"));
const data=(path,type)=>"data:"+type+";base64,"+readFileSync(join(root,path)).toString("base64");
const logo=data("custom_components/ev_charge_tracker/brand/dark_icon@2x.png","image/png");
const escape=s=>s.replace(/&/g,"&amp;").replace(/</g,"&lt;");
const copies={
 en:{a:"Know every",b:"charge.",lines:["Track energy, cost and battery","health in one Home Assistant","dashboard."],tags:["HOME & PUBLIC","AC / DC","LOCAL-FIRST"],footer:"One integration. One card. Your own sensors.",made:"MADE IN SPAIN · FOR THE WORLD",tLabel:"LIVE CHARGING",cLabel:"CHARGING CURVE",rLabel:"RANGE HISTORY"},
 es:{a:"Conoce cada",b:"recarga.",lines:["Monitoriza energía, coste y salud","de batería en un único dashboard","de Home Assistant."],tags:["CASA Y PÚBLICA","AC / DC","DATOS LOCALES"],footer:"Una integración. Una tarjeta. Tus sensores.",made:"HECHO EN ESPAÑA · PARA EL MUNDO",tLabel:"CARGA EN DIRECTO",cLabel:"CURVA DE CARGA",rLabel:"AUTONOMÍA"}
};
for(const [lang,p] of Object.entries(copies)){
  const live=data("docs/screenshots/"+lang+"/dashboard-live.jpg","image/jpeg");
  const curve=data("docs/screenshots/"+lang+"/charge-curve.jpg","image/jpeg");
  const range=data("docs/screenshots/"+lang+"/range-history.jpg","image/jpeg");
  const svg=`<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1280" height="680" viewBox="0 0 1280 680">
  <defs>
    <linearGradient id="bg" x2="1" y2="1"><stop stop-color="#081b31"/><stop offset="1" stop-color="#081426"/></linearGradient>
    <radialGradient id="glow"><stop stop-color="#0b69b4" stop-opacity=".36"/><stop offset="1" stop-color="#0b69b4" stop-opacity="0"/></radialGradient>
    <pattern id="grid" width="36" height="36" patternUnits="userSpaceOnUse"><path d="M36 0H0V36" fill="none" stroke="#52a9e3" stroke-opacity=".065"/></pattern>
    <clipPath id="live"><rect x="530" y="58" width="300" height="595" rx="19"/></clipPath>
    <clipPath id="curve"><rect x="856" y="58" width="388" height="300" rx="16"/></clipPath>
    <clipPath id="range"><rect x="856" y="378" width="388" height="284" rx="16"/></clipPath>
  </defs>
  <rect width="1280" height="680" rx="27" fill="url(#bg)"/>
  <rect width="1280" height="680" rx="27" fill="url(#grid)"/>
  <ellipse cx="760" cy="320" rx="730" ry="500" fill="url(#glow)"/>
  <path d="M34 620H483" stroke="#47b8ff" stroke-opacity=".18"/>
  <g font-family="DejaVu Sans,sans-serif">
  <image href="${logo}" xlink:href="${logo}" x="37" y="39" width="76" height="76"/>
  <text x="128" y="77" fill="#ecf7ff" font-size="35" font-weight="700">ChargeTrack</text>
  <text x="130" y="103" font-size="12" font-weight="700" fill="#62c1ff" letter-spacing="2">HOME ASSISTANT · EV</text>
  <rect x="38" y="154" width="94" height="5" rx="2.5" fill="#35d990"/>
  <text x="34" y="228" font-size="58" font-weight="700" letter-spacing="-2.5" fill="#f3f8ff">${escape(p.a)}</text>
  <text x="34" y="293" font-size="68" font-weight="700" letter-spacing="-2.5" fill="#51ccff">${escape(p.b)}</text>
  ${p.lines.map((l,i)=>`<text x="38" y="${353+i*35}" font-size="25" fill="#d5e6f4">${escape(l)}</text>`).join("")}
  ${p.tags.map((t,i)=>{const widths=[158,98,158],xs=[38,206,314];return `<rect x="${xs[i]}" y="481" width="${widths[i]}" height="35" rx="17.5" fill="#102f4b" stroke="#3b91ca" stroke-opacity=".7"/><text x="${xs[i]+widths[i]/2}" y="503" text-anchor="middle" fill="#8edfff" font-size="12" font-weight="700">${escape(t)}</text>`}).join("")}
  <text x="38" y="561" font-size="16.5" font-weight="600" fill="#e1f3ff">${escape(p.footer)}</text>
  <text x="38" y="648" fill="#82a8c6" font-size="12" font-weight="700" letter-spacing="1.4">${escape(p.made)}</text>
  <text x="530" y="45" fill="#9bdcff" font-size="13" letter-spacing="1.3" font-weight="700">${p.tLabel}</text>
  <text x="856" y="45" fill="#9bdcff" font-size="13" letter-spacing="1.3" font-weight="700">${p.cLabel}</text>
  </g>
  <rect x="524" y="53" width="312" height="607" rx="22" fill="#0c243a" stroke="#3e9bc9" stroke-opacity=".6"/>
  <image href="${live}" xlink:href="${live}" x="530" y="58" width="300" height="595" clip-path="url(#live)"/>
  <rect x="850" y="53" width="400" height="310" rx="20" fill="#0c243a" stroke="#3e9bc9" stroke-opacity=".6"/>
  <image href="${curve}" xlink:href="${curve}" x="856" y="58" width="388" height="300" clip-path="url(#curve)"/>
  <rect x="850" y="373" width="400" height="295" rx="20" fill="#0c243a" stroke="#3e9bc9" stroke-opacity=".6"/>
  <image href="${range}" xlink:href="${range}" x="856" y="378" width="388" height="284" clip-path="url(#range)"/>
  </svg>`;
  const src=join(tmp,lang+".svg"),png=join(tmp,lang+".png");
  writeFileSync(src,svg);execFileSync("inkscape",[src,"--export-type=png","--export-filename="+png],{stdio:"pipe"});
  execFileSync("magick",[png,"-background","#081b31","-alpha","remove","-alpha","off","-strip","-quality","90",join(dir,"hero-"+lang+".jpg")],{stdio:"pipe"});
}
rmSync(tmp,{recursive:true,force:true});
