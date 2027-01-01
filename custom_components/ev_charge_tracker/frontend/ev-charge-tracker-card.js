/* ChargeTrack Lovelace card
 * Copyright (c) ChargeTrack contributors. MIT.
 */
const CARD_VERSION = "0.2.52";
// Share historical statistics between card instances so duplicated dashboards do not multiply Recorder queries.
const CHARGETRACK_CONSUMPTION_HISTORY_SHARED = new WeakMap();
const CHARGETRACK_CONSUMPTION_HISTORY_TTL = 1800000;
const CHARGETRACK_CONSUMPTION_MIN_DISTANCE_KM = 20;
const CHARGETRACK_CONSUMPTION_ROLLING_DAYS = 7;
const CHARGETRACK_CONSUMPTION_HISTORY_MAX_AGE = 21600000;
const CHARGETRACK_CONSUMPTION_HISTORY_MAX_ENTRIES = 24;
function chargeTrackTimeZone(hass) {
  const zone=hass?.config?.time_zone || "UTC";
  try { new Intl.DateTimeFormat("en",{timeZone:zone}); return zone; }
  catch { return "UTC"; }
}
function chargeTrackCalendar(hass) {
  const formatter=new Intl.DateTimeFormat("en-CA",{timeZone:chargeTrackTimeZone(hass),year:"numeric",month:"2-digit",day:"2-digit"});
  return value=>{
    const time=typeof value==="number"?value:Date.parse(value||"");
    if(!Number.isFinite(time))return "";
    const parts=Object.fromEntries(formatter.formatToParts(new Date(time)).map(part=>[part.type,part.value]));
    return parts.year+"-"+parts.month+"-"+parts.day;
  };
}
function chargeTrackConsecutive(a,b,monthly) {
  if(!a||!b)return false;
  if(monthly){
    const index=key=>Number(key.slice(0,4))*12+Number(key.slice(5,7));
    return index(b)===index(a)+1;
  }
  return Date.parse(b+"T00:00:00Z")-Date.parse(a+"T00:00:00Z")===86400000;
}
function chargeTrackBucketRows(rows,calendar,monthly) {
  const map=new Map();
  for(const row of Array.isArray(rows)?rows:[]){
    const time=typeof row?.start==="number"?row.start:Date.parse(row?.start||"");
    const day=calendar(time);
    if(!day)continue;
    const key=monthly?day.slice(0,7)+"-01":day;
    if(!map.has(key)||time>=map.get(key).time)map.set(key,{...row,time});
  }
  return map;
}
function chargeTrackHistoryKey(hass,period,ids) {
  return [period,...ids,...(hass?.config?.time_zone?["tz:"+chargeTrackTimeZone(hass)]:[])].join("|");
}
function chargeTrackConsumptionPer100Km(value,unit) {
  if(typeof value!=="number"||!Number.isFinite(value)||value<=0)return null;
  if(["kwh/100km","kwh/100kilometer","kwh/100kilometers","kwh/100kilometre","kwh/100kilometres"].includes(unit))return value;
  if(["wh/100km","wh/100kilometer","wh/100kilometers","wh/100kilometre","wh/100kilometres"].includes(unit))return value/1000;
  if(unit==="wh/km")return value/10;
  if(unit==="km/kwh")return 100/value;
  if(unit==="mi/kwh")return 100/(value*1.609344);
  if(unit==="kwh/100mi")return value/1.609344;
  return null;
}
function chargeTrackSeriesSegments(rows,valueKey,monthly) {
  const out=[];let segment=[];
  for(const row of rows){
    if(row[valueKey]===null||row[valueKey]===undefined||!Number.isFinite(row[valueKey])){
      if(segment.length)out.push(segment);segment=[];continue;
    }
    if(segment.length&&!chargeTrackConsecutive(segment.at(-1).day,row.day,monthly)){
      out.push(segment);segment=[];
    }
    segment.push(row);
  }
  if(segment.length)out.push(segment);
  return out;
}
function chargeTrackConsumptionHistoryCache(hass) {
  if (!hass || (typeof hass !== "object" && typeof hass !== "function")) return null;
  let cache = CHARGETRACK_CONSUMPTION_HISTORY_SHARED.get(hass);
  if (!cache) { cache = new Map(); CHARGETRACK_CONSUMPTION_HISTORY_SHARED.set(hass, cache); }
  const now = Date.now();
  for (const [key, entry] of cache) if (!entry.promise && now - (entry.updatedAt || entry.startedAt || 0) > CHARGETRACK_CONSUMPTION_HISTORY_MAX_AGE) cache.delete(key);
  while (cache.size > CHARGETRACK_CONSUMPTION_HISTORY_MAX_ENTRIES) {
    const oldestKey = cache.keys().next().value;
    if (oldestKey === undefined) break;
    cache.delete(oldestKey);
  }
  return cache;
}
const CHARGETRACK_LAYOUT_PROFILES = Object.freeze({
  // Match Home Assistant visibility breakpoints: mobile, tablet (768px), desktop (1024px), wide (1280px).
  // The approved mobile/iPhone composition is intentionally unchanged.
  phone: Object.freeze({ carSize: 100, carX: 12, carY: 0, chargerSize: 43, chargerX: -17, chargerY: 88, stageHeight: 160, stageZoom: 100 }),
  narrowDesktop: Object.freeze({ carSize: 100, carX: 0, carY: 0, chargerSize: 48, chargerX: -110, chargerY: 15, stageHeight: 160, stageZoom: 100 }),
  tablet: Object.freeze({ carSize: 100, carX: 92, carY: 0, chargerSize: 70, chargerX: -122, chargerY: -1, stageHeight: 161, stageZoom: 100 }),
  desktop: Object.freeze({ carSize: 98, carX: 35, carY: -1, chargerSize: 70, chargerX: -74, chargerY: -10, stageHeight: 207, stageZoom: 85 }),
  wide: Object.freeze({ carSize: 98, carX: 21, carY: -1, chargerSize: 70, chargerX: -82, chargerY: -10, stageHeight: 207, stageZoom: 86 }),
});
if (typeof window !== "undefined") window.ChargeTrackLayoutProfiles = CHARGETRACK_LAYOUT_PROFILES;
// A linked card has one authoritative profile. The YAML may contain a
// legacy snapshot, but no entity (including an unavailable/cleared one) can
// override the profile after a successful synchronization.
function chargeTrackApplyProfile(config, profile) {
  const { battery_capacity_kwh, charging_efficiency, soc_target_manual, soc_target, ...visualAndOtherConfig } = config;
  return {
    ...visualAndOtherConfig,
    profile_entry_id: profile.entry_id,
    profile_manual_override: false,
    profile_can_edit_history: profile.can_edit_history !== false,
    entities: { ...(profile.entities || {}) },
    vehicle_visual: config.vehicle_visual_override
      ? (config.vehicle_visual || {})
      : { ...(profile.vehicle_visual || {}) },
    battery_reference_capacity_kwh: profile.battery_reference_capacity_kwh ?? 0,
    battery_charging_efficiency: profile.battery_charging_efficiency ?? 0.90,
    consumption_energy_basis: profile.consumption_energy_basis ?? "unspecified",
  };
}
function chargeTrackMedian(values) {
  const ordered = values.filter(Number.isFinite).sort((a,b) => a-b);
  if (!ordered.length) return null;
  const mid = Math.floor(ordered.length/2);
  return ordered.length%2 ? ordered[mid] : (ordered[mid-1]+ordered[mid])/2;
}
function chargeTrackRecentPower(samples, now) {
  const points = new Map();
  for (const sample of Array.isArray(samples) ? samples : []) {
    const at = Date.parse(sample?.at || ""), p = sample?.power_kw;
    if (Number.isFinite(at) && now-at >= 0 && now-at <= 600000 && typeof p === "number" && Number.isFinite(p) && p >= 0 && p <= 1000)
      points.set(at, Math.min(points.get(at) ?? p, p));
  }
  const sorted = [...points].sort((a,b)=>a[0]-b[0]);
  if (sorted.length < 2 || now-sorted.at(-1)[0] > 180000 || sorted.at(-1)[1] <= 0.05) return null;
  let weighted = 0, elapsed = 0;
  // Only the current uninterrupted run can inform live power.
  for (let i=sorted.length-1; i>0; i--) {
    const [b,pb] = sorted[i], [a,pa] = sorted[i-1], gap=b-a;
    if (gap<=0 || gap>180000 || Math.min(pa,pb)<=0.05) break;
    weighted += (pa+pb)/2*gap;
    elapsed += gap;
  }
  return elapsed >= 30000 ? weighted/elapsed : null;
}
function chargeTrackSessionPower(item, mode) {
  const valid = value => typeof value === "number" && Number.isFinite(value) && value > 0.05 && value <= 1000;
  const seconds = item.effective_duration_seconds;
  if (mode !== "sensor" && item.duration_basis === "effective" && typeof seconds === "number" && seconds >= 60 &&
      item.energy_valid === true && item.energy_meter_complete === true && valid(item.energy_kwh*3600/seconds))
    return item.energy_kwh*3600/seconds;
  // A legacy elapsed-time estimate is never equivalent to effective time.
  if (item.average_power_source !== "sensor" || !valid(item.average_power_kw)) return null;
  if (typeof item.average_power_covered_seconds === "number" && typeof seconds === "number" &&
      seconds > 0 && item.average_power_covered_seconds/seconds < 0.25) return null;
  return item.average_power_kw;
}
function chargeTrackDcForecast(history, start, target, fallbackMinutes) {
  if (target <= start || !Number.isFinite(start) || !Number.isFinite(target)) return null;
  const seen = new Set(), rows = [];
  for (const row of history) {
    const key = row?.session_id || row?.started_at;
    if (!key || seen.has(key) || row.status !== "completed" || row.location_type !== "public" || row.charging_type !== "dc") continue;
    seen.add(key);
    if (row.dc_forecast_bands && typeof row.dc_forecast_bands === "object") rows.push(row);
    if (rows.length >= 8) break;
  }
  let seconds=0, covered=0;
  const fallbackRate=Number.isFinite(fallbackMinutes) ? fallbackMinutes*60/(target-start) : null;
  for (let low=0; low<100; low+=5) {
    const span=Math.min(target,low+5)-Math.max(start,low);
    if (span<=0) continue;
    const rates=rows.map(row=>row.dc_forecast_bands[String(low)]).filter(rate=>typeof rate==="number"&&Number.isFinite(rate)&&rate>=3&&rate<=600);
    // Compare independent sessions; sparse or wildly inconsistent evidence
    // falls back rather than presenting a false learned taper.
    if (rates.length>=2 && Math.max(...rates)/Math.min(...rates)<=2.5) {
      // Do not predict a faster pace than the observed/estimated current
      // pace. A slower charger or cold battery can invalidate a prior curve.
      seconds+=span*Math.max(chargeTrackMedian(rates), fallbackRate ?? 0);
      covered+=span;
    } else if (fallbackRate!==null) seconds+=span*fallbackRate;
    else return null;
  }
  return covered>0 ? {minutes:seconds/60, coverage:covered/(target-start)} : null;
}
const STATE_SCENE_BASE = "/ev_charge_tracker/state-scenes/";
// A document-level FontFace also works inside the card's shadow root.
// Register once per module, outside the live rendering cycle.
if (typeof FontFace === "function" && typeof document !== "undefined" && document.fonts) {
  const turbo = new FontFace("ChargeTrack Turbo", 'url("/ev_charge_tracker/pixel-art/chargetrack-turbo.ttf") format("truetype")', { display: "swap" });
  document.fonts.add(turbo);
}
class EVChargeTrackerCard extends HTMLElement {
  setConfig(config) {
    // Home Assistant calls setConfig with the stub while the user is still
    // configuring the card. Keep incomplete configurations editable.
    const previousId = this.config?.profile_entry_id;
    const supplied = { ...config, entities: { ...(config?.entities || {}) } };
    const entryId = supplied.profile_entry_id;
    // Do not display a linked card's obsolete YAML before the authoritative
    // profile is loaded. On later setConfig calls reuse the verified profile.
    if (entryId) {
      const known = this._resolvedProfile?.entry_id === entryId;
      this.config = chargeTrackApplyProfile(supplied, known
        ? this._resolvedProfile : { entry_id: entryId, entities: {} });
      if (!known) { this._resolvedProfile = null; this._profileAvailability = "loading"; }
    } else {
      this.config = supplied;
      this._resolvedProfile = null;
      this._profileAvailability = null;
    }
    if (previousId !== entryId) this._profileSyncAt = 0;
    // Keep an on-card selection over ordinary telemetry/config refreshes, but
    // use the configured defaults for a different profile or changed defaults.
    const periodIdentity = JSON.stringify([entryId, supplied.range_history_period, supplied.consumption_history_period]);
    if (this._periodConfigIdentity !== periodIdentity) {
      this._periodConfigIdentity = periodIdentity;
      this._rangePeriodOverride = null;
      this._consumptionPeriodOverride = null;
    }
    // A configuration change can affect layout, data sources and rendering.
    this._lastRenderedEntityStates = null;
    this._lastRenderedTheme = null;
    this._lastRenderedLanguage = null;
    this._render();
    this._ensureTelemetryRefreshTimer();
    if (this._hass) this._syncSelectedProfile();
  }

  set hass(hass) {
    const shouldRender = this._shouldRenderForHass(hass);
    this._hass = hass;
    // Home Assistant may publish unrelated entity updates very frequently.
    // Only rebuild the card when one of its configured sources, theme or
    // language has changed; profile synchronization remains independent.
    if (this.config && shouldRender) this._render();
    this._syncSelectedProfile();
    // Only cards with live telemetry need a clock-driven freshness refresh.
    this._ensureTelemetryRefreshTimer();
    if (this.config?.profile_entry_id && !this._profileSyncTimer && typeof window?.setInterval === "function") {
      this._profileSyncTimer = window.setInterval(() => this._syncSelectedProfile(true), 30000);
    }
  }

  _hasTimeDependentTelemetry() {
    const entities = this.config?.entities || {};
    return Boolean(entities.current_soc || entities.odometer || entities.range || entities.soc_target);
  }

  _ensureTelemetryRefreshTimer() {
    const needsRefresh = Boolean(this._hass && this._hasTimeDependentTelemetry());
    if (needsRefresh && !this._telemetryRefreshTimer && typeof window?.setInterval === "function") {
      this._telemetryRefreshTimer = window.setInterval(() => {
        if (this.isConnected && this.config) this._render();
      }, 60000);
    } else if (!needsRefresh && this._telemetryRefreshTimer && typeof window?.clearInterval === "function") {
      window.clearInterval(this._telemetryRefreshTimer);
      this._telemetryRefreshTimer = null;
    }
  }

  _shouldRenderForHass(hass) {
    if (!hass || !this.config) return true;
    const entityIds = [...new Set(Object.values(this.config.entities || {}).filter(value => typeof value === "string" && value.includes(".")))];
    const nextStates = entityIds.map(entityId => hass.states?.[entityId]);
    const theme = hass.themes?.darkMode ?? null;
    const language = hass.locale?.language ?? hass.language ?? null;
    const previousStates = this._lastRenderedEntityStates;
    const changed = !previousStates ||
      previousStates.length !== nextStates.length ||
      nextStates.some((state, index) => state !== previousStates[index]) ||
      theme !== this._lastRenderedTheme ||
      language !== this._lastRenderedLanguage;
    if (changed) {
      this._lastRenderedEntityStates = nextStates;
      this._lastRenderedTheme = theme;
      this._lastRenderedLanguage = language;
    }
    return changed;
  }

  disconnectedCallback() {
    this._renderListeners?.abort();
    this._renderListeners = null;
    this._lastRenderedEntityStates = null;
    if (this._telemetryRefreshTimer && typeof window?.clearInterval === "function") {
      window.clearInterval(this._telemetryRefreshTimer);
      this._telemetryRefreshTimer = null;
    }
    if (this._profileSyncTimer && typeof window?.clearInterval === "function") {
      window.clearInterval(this._profileSyncTimer);
      this._profileSyncTimer = null;
    }
    if (this._rangeHistoryRetryTimer && typeof window?.clearTimeout === "function") {
      window.clearTimeout(this._rangeHistoryRetryTimer);
      this._rangeHistoryRetryTimer = null;
    }
    if (this._consumptionHistoryRefreshTimer && typeof window?.clearTimeout === "function") {
      window.clearTimeout(this._consumptionHistoryRefreshTimer);
      this._consumptionHistoryRefreshTimer = null;
    }
    // A disconnected Lovelace card must not keep stale in-flight history work.
    this._consumptionHistoryLoading = null;
    this._consumptionHistoryKey = null;
  }

  async _syncSelectedProfile(force = false) {
    const entryId = this.config?.profile_entry_id;
    if (!entryId || !this._hass || typeof this._hass.callWS !== "function" || this._profileSyncPromise) return;
    if (!force && this._profileSyncAt && Date.now() - this._profileSyncAt < 30000) return;
    this._profileSyncAt = Date.now();
    this._profileSyncPromise = this._hass.callWS({ type: "ev_charge_tracker/profiles" }).then(result => {
      if (!Array.isArray(result?.profiles) || !this.config || this.config.profile_entry_id !== entryId) return;
      const profile = result.profiles.find(item => item.entry_id === entryId);
      const previous = this.config;
      const previousAvailability = this._profileAvailability;
      this._profileAvailability = profile ? "available" : "missing";
      this._resolvedProfile = profile || { entry_id: entryId, entities: {} };
      // Do not mix a deleted/missing profile with stale YAML, or silently
      // switch to another vehicle. A transport failure retains the last
      // known snapshot, while an authoritative missing profile clears it.
      const next = chargeTrackApplyProfile(previous, this._resolvedProfile);
      const previousBatteryCapacity = Number(previous.battery_reference_capacity_kwh ?? 0);
      const previousChargingEfficiency = Number(previous.battery_charging_efficiency ?? 0.90);
      const configurationChanged =
        previousAvailability !== this._profileAvailability ||
        next.profile_can_edit_history !== previous.profile_can_edit_history ||
        JSON.stringify(next.entities) !== JSON.stringify(previous.entities) ||
        JSON.stringify(next.vehicle_visual || {}) !== JSON.stringify(previous.vehicle_visual || {}) ||
        Number(next.battery_reference_capacity_kwh) !== previousBatteryCapacity ||
        Number(next.battery_charging_efficiency) !== previousChargingEfficiency ||
        ["battery_capacity_kwh", "charging_efficiency", "soc_target_manual", "soc_target"].some(key => key in previous);
      this.config = next;
      this._ensureTelemetryRefreshTimer();
      // Profile polling is periodic; avoid rebuilding the card when the
      // server returns the same entity and vehicle-visual configuration.
      if (configurationChanged) {
        this._lastRenderedEntityStates = null;
        this._render();
      }
    }).catch(() => {
      // Only a previously verified snapshot is retained during network errors.
      if (this.config?.profile_entry_id === entryId && !this._resolvedProfile) {
        this._profileAvailability = "offline";
        this._render();
      }
    }).finally(() => {
      this._profileSyncPromise = null;
      // A user may switch profiles while the previous request is in flight.
      if (this.config?.profile_entry_id && this.config.profile_entry_id !== entryId) {
        this._profileSyncAt = 0;
        this._syncSelectedProfile(true);
      }
    });
  }

  setDesignPreviewSettings(settings = {}) {
    const stage = this.shadowRoot?.querySelector(".vehicle-stage");
    if (!stage) return false;
    const profile = { ...CHARGETRACK_LAYOUT_PROFILES.phone, ...settings };
    const number = (key, fallback) => Number.isFinite(Number(profile[key])) ? Number(profile[key]) : fallback;
    stage.style.setProperty("--ct-stage-height", number("stageHeight", 190) + "px");
    stage.style.setProperty("--ct-stage-zoom", String(number("stageZoom", 100) / 100));
    stage.style.setProperty("--ct-stage-bottom-gap", (number("stageHeight", 190) * (number("stageZoom", 100) / 100 - 1)) + "px");
    stage.style.setProperty("--ct-car-size", String(number("carSize", 100) / 100));
    stage.style.setProperty("--ct-car-x", number("carX", 0) + "px");
    stage.style.setProperty("--ct-car-y", number("carY", 0) + "px");
    stage.style.setProperty("--ct-charger-size", String(number("chargerSize", 100) / 100));
    stage.style.setProperty("--ct-charger-x", number("chargerX", 0) + "px");
    stage.style.setProperty("--ct-charger-y", number("chargerY", 0) + "px");
    stage.dataset.designPreview = "true";
    return true;
  }

  getCardSize() { return 5; }

  _state(entityId) {
    return entityId && this._hass ? this._hass.states[entityId] : undefined;
  }

  _value(entityId, fallback = "—") {
    const state = this._state(entityId);
    if (!state || ["unknown", "unavailable", "none"].includes(state.state)) return fallback;
    return state.state;
  }

  _attr(entityId, key, fallback = undefined) {
    const state = this._state(entityId);
    return state && state.attributes && state.attributes[key] !== undefined ? state.attributes[key] : fallback;
  }

  _number(entityId) {
    const value = Number(this._value(entityId, NaN));
    return Number.isFinite(value) ? value : null;
  }

  _fmt(value, digits = 1, fixed = false) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
    return new Intl.NumberFormat(this._hass?.locale?.language || this._hass?.language || "es-ES", {
      minimumFractionDigits: fixed ? digits : 0,
      maximumFractionDigits: digits,
    }).format(Number(value));
  }

  _date(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "—";
    return new Intl.DateTimeFormat(this._hass?.locale?.language || this._hass?.language || "es-ES", {
      day: "2-digit", month: "short", year: "numeric", timeZone:chargeTrackTimeZone(this._hass),
      hour: "2-digit", minute: "2-digit",
    }).format(date);
  }

  _duration(minutes) {
    if (minutes === null) return "—";
    const total = Math.max(0, Math.round(minutes));
    const hours = Math.floor(total / 60);
    const mins = total % 60;
    return hours ? `${hours} h ${mins} min` : `${mins} min`;
  }

  _socRing(value, label) {
    const valid = value !== null && value >= 0 && value <= 100;
    const pct = valid ? value : 0;
    return `<div class="soc">
      <div class="ring" style="--pct:${pct}"><span>${valid ? this._fmt(value, 1, true) + "%" : "—"}</span></div>
      <div class="soc-label">${label}</div>
    </div>`;
  }

  // Home Assistant may use either the document or a shadow-DOM dashboard
  // as its scrolling surface. Preserve the reading position only when the
  // visible top of that surface is inside this card, never other cards.
  _captureReadingPosition() {
    if (!this.isConnected || typeof this.getBoundingClientRect !== "function" || typeof getComputedStyle !== "function") return null;
    let cardRect=null;
    const docScroller=this.ownerDocument?.scrollingElement;
    let container=null,viewportTop=0;
    let parent=this.parentElement || this.getRootNode()?.host;
    while(parent && parent!==docScroller){
      if(parent.scrollTop>0 && parent.scrollHeight>parent.clientHeight+1 && /^(auto|scroll|overlay)$/.test(getComputedStyle(parent).overflowY)){
        cardRect??=this.getBoundingClientRect();
        const top=parent.getBoundingClientRect().top+parent.clientTop;
        if(cardRect.top<top+1 && cardRect.bottom>top+1){container=parent;viewportTop=top;break;}
      }
      parent=parent.parentElement || parent.getRootNode()?.host;
    }
    if(!container && docScroller?.scrollTop>0){cardRect??=this.getBoundingClientRect();if(cardRect.top<1&&cardRect.bottom>1)container=docScroller;}
    if(!container)return null;
    const keyOf=element=>{
      const editor=element.matches?.(".row")?element.querySelector(".history-editor"):null;
      return editor?.dataset.editorKey ? "row:"+editor.dataset.editorKey : (element.getAttribute("aria-label") || element.classList[0] || element.tagName);
    };
    const candidates=[...this.shadowRoot.querySelectorAll(".wrap > *, .row")];
    const probe=viewportTop+12;
    let anchor=null, best=-Infinity;
    for(const element of candidates){
      const rect=element.getBoundingClientRect();
      if(rect.top<=probe&&rect.bottom>probe&&rect.top>=best){anchor=element;best=rect.top;}
    }
    const key=anchor?keyOf(anchor):null;
    return {container,scrollTop:container.scrollTop,anchor,key,keyOf,
      occurrence:anchor?candidates.filter(element=>keyOf(element)===key).indexOf(anchor):-1,anchorTop:best};
  }

  _restoreReadingPosition(snapshot) {
    if(!snapshot||!snapshot.container.isConnected)return;
    const {container,key,keyOf,occurrence,anchorTop}=snapshot;
    const anchor=snapshot.anchor?.isConnected ? snapshot.anchor : key?[...this.shadowRoot.querySelectorAll(".wrap > *, .row")].filter(element=>keyOf(element)===key)[occurrence]:null;
    const target=anchor?container.scrollTop+anchor.getBoundingClientRect().top-anchorTop:snapshot.scrollTop;
    const bounded=Math.max(0,Math.min(container.scrollHeight-container.clientHeight,target));
    // Synchronous restoration: never override later user-driven scrolling.
    if(Math.abs(container.scrollTop-bounded)>1)container.scrollTop=bounded;
  }

  // Keep the HA custom card and its scrolling descendants mounted. Compare
  // against the previous *generated* template, not runtime tooltip/field
  // markup, so unchanged sections do not lose their focus, animation or state.
  _applyCardMarkup(markup) {
    markup=chargeTrackMarkup(markup,this._hass);
    const doc = this.ownerDocument;
    if (!doc?.createElement || !this.shadowRoot.querySelector) {
      this.shadowRoot.innerHTML = markup;
      return;
    }
    if (this._lastCardMarkup === markup && this.shadowRoot.querySelector(".wrap")) return;
    const template = doc.createElement("template");
    template.innerHTML = markup;
    const next = template.content;
    const nextWrap = next.querySelector(".wrap");
    const wrap = this.shadowRoot.querySelector(".wrap");
    const previous = this._renderedTemplate;
    const previousWrap = previous?.querySelector(".wrap");
    if (!wrap || !previousWrap || !nextWrap) {
      this.shadowRoot.innerHTML = markup;
      this._renderedTemplate = next;
      this._lastCardMarkup = markup;
      return;
    }

    const compatible = (a,b) => a && b && a.nodeType === b.nodeType && a.nodeName === b.nodeName;
    const syncAttributes = (live,before,after) => {
      for (const attr of before.attributes) if (!after.hasAttribute(attr.name)) live.removeAttribute(attr.name);
      for (const attr of after.attributes) {
        if (before.getAttribute(attr.name) !== attr.value) live.setAttribute(attr.name,attr.value);
      }
    };
    const patch = (live,before,after) => {
      if (before.isEqualNode(after)) return;
      if (!compatible(live,after) || !compatible(before,after)) {
        live.replaceWith(after.cloneNode(true));
        return;
      }
      if (live.nodeType !== 1) {
        if (live.nodeValue !== after.nodeValue) live.nodeValue = after.nodeValue;
        return;
      }
      syncAttributes(live,before,after);
      // The form's rendered value may change after a ticket is saved. Avoid
      // replacing an active input or disturbing an unfinished decimal entry.
      if (live.localName === "input" && before.getAttribute("value") !== after.getAttribute("value") && live.value !== after.value) live.value = after.value;
      const b = [...before.childNodes], a = [...after.childNodes], l = [...live.childNodes];
      if (b.length === a.length && l.length === b.length && a.every((node,i) => compatible(b[i],node) && compatible(l[i],node))) {
        a.forEach((node,i) => patch(l[i],b[i],node));
      } else {
        // Only this changed subtree is substituted, never the card or wrap.
        live.replaceChildren(...a.map(node => node.cloneNode(true)));
      }
      if (live.localName === "select" && before.value !== after.value && live.value !== after.value) live.value = after.value;
    };
    const keyOf = element => {
      const sessionKey = element.matches(".row") ? element.querySelector(".history-editor")?.dataset.editorKey : null;
      return sessionKey ? "row:"+sessionKey : element.tagName+":"+(element.getAttribute("aria-label") || element.classList[0] || "");
    };
    const keyed = parent => {
      const occurrences = new Map();
      return [...parent.children].map(element => {
        const base = keyOf(element), n = occurrences.get(base) || 0;
        occurrences.set(base,n+1);
        return [base+":"+n,element];
      });
    };
    // Top-level sections are keyed by role (history by profile/session), not
    // by their index. Inserting a new panel cannot remount the later panels.
    const before = new Map(keyed(previousWrap));
    const existing = new Map(keyed(wrap));
    const existingKeys = new Map([...existing].map(([key,node])=>[node,key]));
    const desired = keyed(nextWrap);
    const wanted = new Set(desired.map(([key]) => key));
    syncAttributes(wrap,previousWrap,nextWrap);
    if(wrap.parentElement && previousWrap.parentElement && nextWrap.parentElement) syncAttributes(wrap.parentElement,previousWrap.parentElement,nextWrap.parentElement);
    const style = this.shadowRoot.querySelector("style");
    const previousStyle = previous.querySelector("style"), nextStyle = next.querySelector("style");
    if (style && previousStyle && nextStyle && !previousStyle.isEqualNode(nextStyle)) patch(style,previousStyle,nextStyle);
    let cursor = wrap.firstElementChild;
    for (const [key,newNode] of desired) {
      let live = existing.get(key);
      if (live && before.has(key) && compatible(live,newNode)) {
        patch(live,before.get(key),newNode);
      } else {
        live = newNode.cloneNode(true);
      }
      // Obsolete preceding sections can be removed without moving unchanged
      // ones across the DOM, keeping their focus and native scroll anchors.
      while (cursor && cursor !== live && !wanted.has(existingKeys.get(cursor))) {
        const obsolete = cursor;
        cursor = cursor.nextElementSibling;
        obsolete.remove();
      }
      if (live !== cursor) wrap.insertBefore(live,cursor);
      cursor = live.nextElementSibling;
    }
    for (const [key,node] of existing) if (!wanted.has(key) && node.parentElement===wrap) node.remove();
    this._renderedTemplate = next;
    this._lastCardMarkup = markup;
  }

  _listenRender(target,event,listener,options = {}) {
    target.addEventListener(event,listener,this._renderListeners ? {...options,signal:this._renderListeners.signal} : options);
  }

  _chartInfo(key, label, content) {
    return `<details class="chart-info" data-info-key="${this._escape(key)}" ${this._openChartInfo?.has(key) ? "open" : ""}><summary aria-label="${this._escape(label)}" title="Información"><span aria-hidden="true">i</span></summary><div class="chart-info-popup">${content}</div></details>`;
  }

  _render() {
    if (!this.config || !this._hass) return;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._openChartInfo = new Set([...this.shadowRoot.querySelectorAll(".chart-info[open]")].map(el=>el.dataset.infoKey));
    const openHistoryEditors = new Set([...this.shadowRoot.querySelectorAll(".history-editor[open]")].map(el => el.dataset.editorKey));
    const activeEditor = this.shadowRoot.activeElement;
    const focusedInfoKey=activeEditor?.matches?.(".chart-info summary") ? activeEditor.closest(".chart-info")?.dataset.infoKey : null;
    const focusedChartPeriod = activeEditor?.matches?.("button[data-chart-kind][data-chart-period]") ? {...activeEditor.dataset} : null;
    const editingField = activeEditor?.matches?.(".public-cost-input,.public-receipt-input") ? {
      className: activeEditor.className, sessionId: activeEditor.dataset.sessionId,
      editorKey: activeEditor.closest(".history-editor")?.dataset.editorKey,
      selectionStart: activeEditor.selectionStart, selectionEnd: activeEditor.selectionEnd,
    } : null;
    const e = this.config.entities || {};
    const statusState = this._state(e.status);
    const status = !e.status
      ? "not_configured"
      : (!statusState || ["unknown", "unavailable", "none"].includes(statusState.state)
        ? "unavailable"
        : statusState.state);
    const statusLabels = {
      idle: "En espera", charging: "Cargando", paused: "Sesión pausada", stop: "Carga detenida",
      pending_finalization: "Carga detenida · Confirmando fin", completed: "Completada",
      needs_attention: "Revisar datos", not_configured: this.config.profile_entry_id
        ? (this._profileAvailability === "missing" ? "Perfil no disponible" : this._profileAvailability === "offline" ? "Sin conexión con el perfil" : this._profileAvailability === "loading" ? "Sincronizando perfil" : "Estado sin configurar")
        : "Estado sin configurar",
      unavailable: "Estado no disponible",
    };
    const charging = status === "charging";
    const current = this._attr(e.history, "current_session", null);
    const publicSession = current?.location_type === "public";
    const statusWarning = status === "needs_attention";
    const energyRecord = current || this._attr(e.history, "latest_session", null);
    const publicEnergyRecord = energyRecord?.location_type === "public";
    const energy = publicEnergyRecord && energyRecord.energy_valid === false ? null : this._number(e.energy);
    // SOC-derived net battery gain is a distinct informational estimate, not
    // metered charger energy, nor a replacement for the OTA accumulator.
    const estimatedPublicEnergy = record => record?.location_type === "public"
      && typeof record.public_estimated_battery_energy_kwh === "number"
      && Number.isFinite(record.public_estimated_battery_energy_kwh)
      && record.public_estimated_battery_energy_kwh > 0
      && ["in_progress", "final", "partial"].includes(record.public_estimated_battery_energy_status)
      ? record.public_estimated_battery_energy_kwh : null;
    const estimateLabel = record => record?.public_estimated_battery_energy_status === "partial"
      ? "ESTIMACIÓN BATERÍA · ÚLTIMO SOC" : "ENERGÍA BATERÍA ESTIMADA · SOC";
    const publicEstimate = estimatedPublicEnergy(energyRecord);
    const publicEstimateFallback = publicEnergyRecord && energy === null && publicEstimate !== null;
    const estimateDescription = record => {
      const capacity = record?.public_estimate_capacity_kwh;
      const at = record?.public_estimated_battery_energy_at;
      return "Capacidad de referencia × incremento del SOC" +
        (typeof capacity === "number" && capacity > 0 ? " · " + this._fmt(capacity,1) + " kWh" : "") +
        (Number.isFinite(Date.parse(at || "")) ? " · Última lectura: " + this._date(at) : "") +
        ". No es energía medida por el cargador.";
    };

    // A public session uses only the vehicle-side power reported by the integration.
    const publicLivePowerTime = Date.parse(current?.public_live_power_at || "");
    const publicLivePowerAgeMs = Date.now() - publicLivePowerTime;
    const publicLivePowerFresh = !Number.isFinite(publicLivePowerTime) || (publicLivePowerAgeMs >= 0 && publicLivePowerAgeMs <= 600000);
    const chargingPower = publicSession
      ? (publicLivePowerFresh && typeof current.public_live_power_kw === "number" && Number.isFinite(current.public_live_power_kw) ? current.public_live_power_kw : null)
      : this._number(e.power);
    const chargingPowerUnit = publicSession ? "kw" : String(this._attr(e.power, "unit_of_measurement", "") || "").trim().toLowerCase();
    const chargingPowerKw = ["paused", "stop", "pending_finalization"].includes(status)
      ? 0
      : (chargingPower !== null && chargingPower > 0
        ? (["w", "watt", "watts"].includes(chargingPowerUnit) ? chargingPower / 1000
          : ["kw", "kilowatt", "kilowatts"].includes(chargingPowerUnit) ? chargingPower : null)
        : null);
    const cost = this._number(e.cost);
    const rawKnownCost = this._attr(e.cost, "known_cost", null);
    const knownCost = rawKnownCost === null || rawKnownCost === undefined ? null : Number(rawKnownCost);
    const hasKnownCost = knownCost !== null && Number.isFinite(knownCost);
    const socStart = this._number(e.soc_start);
    const socEnd = this._number(e.soc_end);
    const increase = this._number(e.soc_increase);
    const publicNumber = value => typeof value === "number" && Number.isFinite(value) ? value : null;
    const currentSoc = publicSession ? publicNumber(current.public_live_soc_pct ?? current.public_display_soc_pct) : this._number(e.current_soc);
    // Accept sensor entities and adjustable Home Assistant helpers as target SOC sources.
    const targetSocEntity = typeof e.soc_target === "string" && /^(sensor|input_number|number)\./.test(e.soc_target)
      ? e.soc_target : null;
    const manualTargetRaw = e.soc_target_manual ?? this.config.soc_target_manual ?? this.config.soc_target;
    const hasManualTarget = !targetSocEntity && manualTargetRaw !== null && manualTargetRaw !== undefined && manualTargetRaw !== "";
    const manualTarget = hasManualTarget ? Number(manualTargetRaw) : null;
    const targetSocConfigured = Boolean(targetSocEntity && this._state(targetSocEntity)) || hasManualTarget;
    const targetSoc = targetSocEntity ? this._number(targetSocEntity) : manualTarget;
    const targetUnit = String(this._attr(targetSocEntity, "unit_of_measurement", "") || "").trim();
    const odometer = this._number(e.odometer);
    const odometerUnit = this._attr(e.odometer, "unit_of_measurement", "km") || "km";
    const rangeValue = publicSession ? publicNumber(current.public_live_range_km ?? current.public_display_range_km) : this._number(e.range);
    const rangeUnit = publicSession ? "km" : (this._attr(e.range, "unit_of_measurement", "km") || "km");
    const timestampAgeMinutes = value => {
      const timestamp = Date.parse(value || "");
      if (!Number.isFinite(timestamp)) return null;
      const age = (Date.now() - timestamp) / 60000;
      return age < 0 ? null : age;
    };
    const sourceTimestamp = entityId => {
      const state = this._state(entityId);
      if (!state || ["unknown", "unavailable", "none"].includes(state.state)) return null;
      return state.last_reported || state.last_updated || state.last_changed || null;
    };
    const implausibleFuture = timestamp => {
      const at = Date.parse(timestamp || "");
      return Number.isFinite(at) && at - Date.now() > 5 * 60000;
    };
    const socAt = publicSession ? (current.public_live_soc_at ?? current.public_display_soc_at) : sourceTimestamp(e.current_soc);
    const odometerAt = sourceTimestamp(e.odometer);
    const rangeAt = publicSession ? (current.public_live_range_at ?? current.public_display_range_at) : sourceTimestamp(e.range);
    const targetAt = sourceTimestamp(targetSocEntity);
    const socAgeMinutes = timestampAgeMinutes(socAt);
    const odometerAgeMinutes = timestampAgeMinutes(odometerAt);
    const rangeAgeMinutes = timestampAgeMinutes(rangeAt);
    const targetAgeMinutes = timestampAgeMinutes(targetAt);
    const policy = this._attr(e.history, "forecast_freshness", {}) || {};
    const socFreshMinutes = (Number(policy.soc_seconds) > 0 ? Number(policy.soc_seconds) : 600) / 60;
    const targetFreshMinutes = (Number(policy.target_seconds) > 0 ? Number(policy.target_seconds) : 300) / 60;
    const socUnit = publicSession ? "%" : String(this._attr(e.current_soc, "unit_of_measurement", "") || "").trim();
    const socRestored = !publicSession && this._attr(e.current_soc, "restored", false) === true;
    const validSocValue = currentSoc !== null && currentSoc >= 0 && currentSoc <= 100 && ["", "%"].includes(socUnit) && !implausibleFuture(socAt);
    const validSoc = validSocValue && !socRestored && socAgeMinutes !== null && socAgeMinutes <= socFreshMinutes;
    const validOdometer = odometer !== null && odometer >= 0 && !implausibleFuture(odometerAt);
    const validRange = rangeValue !== null && rangeValue >= 0 && !implausibleFuture(rangeAt);
    const validTargetSoc = targetSocConfigured && targetSoc !== null && Number.isFinite(targetSoc) &&
      targetSoc >= 0 && targetSoc <= 100 && ["", "%"].includes(targetUnit) && !implausibleFuture(targetAt);
    // A local input_number or manual setting is not expiring telemetry.
    // Other target sources may be old yet valid for an explicitly approximate forecast.
    const targetIsStable = hasManualTarget || Boolean(targetSocEntity?.startsWith("input_number."));
    const targetRestored = this._attr(targetSocEntity, "restored", false) === true;
    const targetIsFresh = validTargetSoc && (targetIsStable || (!targetRestored && targetAgeMinutes !== null && targetAgeMinutes <= targetFreshMinutes));
    const ageText = age => age === null ? "antigüedad desconocida" : age >= 1440 ? "hace " + Math.floor(age / 1440) + " d" : "hace " + this._duration(age);
    const hasRangeSensor = publicSession ? Boolean(current.public_range_configured) : Boolean(e.range);
    const primaryAges = [validSocValue ? socAgeMinutes : null, validOdometer ? odometerAgeMinutes : null].filter(age => age !== null);
    const telemetryAgeMinutes = primaryAges.length ? Math.max(...primaryAges) : null;
    const freshnessParts = [];
    if (publicSession || e.current_soc) freshnessParts.push(!validSocValue ? "Batería no disponible" : validSoc ? "Batería actualizada" : (socAgeMinutes === null ? "Batería · " : "Batería antigua · ") + ageText(socAgeMinutes));
    if (e.odometer) freshnessParts.push(!validOdometer ? "Odómetro no disponible" : odometerAgeMinutes !== null && odometerAgeMinutes <= 15 ? "Odómetro actualizado" : "Odómetro antiguo · " + ageText(odometerAgeMinutes));
    if (targetSocEntity && validTargetSoc && !targetIsFresh) freshnessParts.push((targetAgeMinutes === null ? "Objetivo · " : "Objetivo antiguo · ") + ageText(targetAgeMinutes));
    const telemetryFreshness = freshnessParts.join(" · ") || "Sin telemetría configurada";
    const telemetryHasWarning = freshnessParts.some(part => part.includes("no disponible") || part.includes("antiguo") || part.includes("antigua") || part.includes("antigüedad desconocida"));
    const hasLiveTelemetry = publicSession || Boolean(e.current_soc || e.odometer || e.range || targetSocEntity);
    const displayMode = ["compact", "balanced", "complete"].includes(this.config.display_mode) ? this.config.display_mode : "balanced";
    const {rangePeriod,consumptionPeriod} = this._selectedChartPeriods();
    const showRangeHistory = this.config.show_range_history !== false;
    const showConsumptionHistory = this.config.show_consumption_history === true;
    if (displayMode !== "compact" && showRangeHistory && e.range) this._loadRangeHistory(e, rangePeriod);
    if (displayMode !== "compact" && showConsumptionHistory) this._loadConsumptionHistory(e, consumptionPeriod);
    else {
      this._clearConsumptionHistoryRefresh();
      this._consumptionHistoryKey = null;
      this._consumptionHistoryLoading = null;
      this._consumptionHistoryCacheKey = null;
    }

    const themeMode = ["auto", "light", "dark"].includes(this.config.theme_mode) ? this.config.theme_mode : "auto";
    const durationSensor = this._number(e.duration);
    const history = this._attr(e.history, "sessions", []);
    // Bind write controls to the history entity that supplied the displayed
    // sessions, not an unrelated or obsolete profile configuration. Older
    // backends still support the explicitly mapped legacy entity metadata.
    const historyOwner = this._attr(e.history, "profile_entry_id", null);
    const historyProfileId = typeof historyOwner === "string" && historyOwner
      ? historyOwner
      : (typeof e.profile_entry_id === "string" && e.profile_entry_id ? e.profile_entry_id : null);
    const canEditHistory = this.config.profile_can_edit_history !== false;
    const analytics = this._attr(e.history, "charging_analytics", {}) || {};
    const analyticsMonthly = analytics.monthly && typeof analytics.monthly === "object" ? Object.entries(analytics.monthly).sort((a,b) => a[0].localeCompare(b[0])) : [];
    const analyticsYearly = analytics.yearly && typeof analytics.yearly === "object" ? Object.entries(analytics.yearly).sort((a,b) => a[0].localeCompare(b[0])) : [];
    const chargingBreakdown = analytics.charging_breakdown && typeof analytics.charging_breakdown === "object" ? analytics.charging_breakdown : {};
    const comparisons = Array.isArray(analytics.session_comparisons) ? analytics.session_comparisons : [];

    const batteryHealthSoh = this._number(e.battery_health_soh);
    const socRate = this._number(e.soc_rate);
    const rangeRate = this._number(e.range_rate);
    const vampireDrain = this._attr(e.history, "vampire_drain", {}) || {};
    const vampireDrainValue = this._number(e.vampire_drain);
    const vampireDrainStatus = vampireDrain.status || "not_configured";
    const vampireDrainNoDetectable = vampireDrainStatus === "no_detectable_drain";
    const vampireDrainRefreshing = Boolean(vampireDrain.observation_status);

    const batteryHealthCapacity = this._number(e.battery_health_capacity);
    const batteryHealthDegradation = this._number(e.battery_health_degradation);
    const batteryHealthSamples = this._number(e.battery_health_samples) ?? 0;
    const batteryHealthTotalSessions = Number(this._attr(e.battery_health_samples, "total_sessions", batteryHealthSamples)) || 0;
    const batteryHealthRejected = this._attr(e.battery_health_samples, "rejected_sessions", {}) || {};
    const batteryHealthCapacityAboveReference = Boolean(this._attr(e.battery_health_capacity, "capacity_above_reference", false));
    const batteryHealthReferenceCapacity = this._number(this._attr(e.battery_health_capacity, "reference_capacity_kwh"));
    const batteryHealthConfidence = this._value(e.battery_health_confidence, "insufficient");
    const health = this._state(e.battery_health_soh)?.attributes || {};
    const healthMethod = health.method;
    const healthBms = healthMethod === "bms_reported";
    const healthAssumed = ["charger_assumption","legacy_charger_assumption"].includes(healthMethod);
    const validHealthRange = value => Array.isArray(value) && value.length===2 && value.every(v=>typeof v==="number"&&Number.isFinite(v)) && value[0]<=value[1];
    const healthSohRange = validHealthRange(health.soh_range_pct) ? health.soh_range_pct : null;
    const healthCapacityRange = validHealthRange(health.capacity_range_kwh) ? health.capacity_range_kwh : null;
    const healthConfidenceLabel = healthBms ? "BMS · Última lectura" : batteryHealthConfidence === "insufficient" ? "Recopilando datos" : batteryHealthConfidence === "low" ? "Confianza baja" : batteryHealthConfidence === "medium" ? "Confianza media" : "Confianza alta";
    const healthMethodLabel = healthBms ? "Dato comunicado por el BMS" : healthAssumed ? "Estimación orientativa · eficiencia supuesta" : healthMethod === "direct_battery_energy" ? "Estimación por energía medida en batería" : "Estimación de capacidad";

    const rangeChartMarkup = displayMode !== "compact" && showRangeHistory && e.range ? this._rangeChartMarkup(e, rangePeriod, history, validRange ? rangeValue : null, rangeUnit) : "";
    const consumptionChartMarkup = displayMode !== "compact" && showConsumptionHistory ? this._consumptionChartMarkup(e, consumptionPeriod) : "";
    const latest = this._attr(e.history, "latest_session", null);
    const currency = this._attr(e.cost, "currency", this._state(e.cost)?.attributes?.unit_of_measurement || "EUR");
    // Session SOC values are persisted numbers, not Home Assistant entity IDs.
    const latestSocStartValue = latest?.soc_start == null ? null : Number(latest.soc_start);
    const latestSocEndValue = latest?.soc_end == null ? null : Number(latest.soc_end);
    const latestSocStart = Number.isFinite(latestSocStartValue) && latestSocStartValue >= 0 && latestSocStartValue <= 100 ? latestSocStartValue : null;
    const latestSocEnd = Number.isFinite(latestSocEndValue) && latestSocEndValue >= 0 && latestSocEndValue <= 100 ? latestSocEndValue : null;
    const nonnegative = value => value == null || value === "" || !Number.isFinite(Number(value)) || Number(value) < 0 ? null : Number(value);
    const publicReceiptEnergy = item => item?.location_type === "public" && item.status === "completed" && item.ended_at
      && typeof item.public_receipt_energy_kwh === "number" && Number.isFinite(item.public_receipt_energy_kwh)
      && item.public_receipt_energy_kwh > 0 ? item.public_receipt_energy_kwh : null;
    const validPublicMeter = item => item?.location_type === "public" && item.energy_input_valid === true && item.energy_measurement_point_verified === true
      && item.measurement_quality === "validated" && nonnegative(item.energy_input_kwh) > 0;
    const rawSessionEnergy = item => item?.energy_valid === false ? null : nonnegative(item?.energy_kwh);
    const deliveredEnergy = item => validPublicMeter(item) ? nonnegative(item.energy_input_kwh) : publicReceiptEnergy(item);
    const reportedEnergy = item => deliveredEnergy(item) ?? rawSessionEnergy(item);
    const energySourceLabel = item => validPublicMeter(item) ? "Contador del cargador" :
      publicReceiptEnergy(item) !== null ? "Ticket del cargador" :
      item?.location_type === "public" ? "Telemetría del vehículo" : item?.energy_meter_complete===false?"Contador parcial":"Energía";
    const energyKind=item=>{
      if(reportedEnergy(item)===null)return "missing";
      if(deliveredEnergy(item)!==null)return "charger_complete";
      if(item.location_type==="public")return "vehicle_telemetry";
      if(item.location_type!=="domestic")return "unclassified";
      return item.energy_meter_complete===true?"charger_complete":item.energy_meter_complete===false?"charger_partial":"charger_legacy";
    };
    const energyCoverageLabels={charger_complete:"Cargador/ticket completo",charger_legacy:"Contador sin confirmar cobertura",charger_partial:"Contador parcial",vehicle_telemetry:"Sólo telemetría del vehículo",unclassified:"Origen sin clasificar",missing:"Sin energía registrada"};
    const emptyEnergyCoverage=()=>Object.fromEntries(Object.keys(energyCoverageLabels).map(key=>[key,{sessions:0,energy_kwh:null}]));
    const summarizeEnergy=items=>{
      const coverage=emptyEnergyCoverage();
      for(const row of items){const bucket=coverage[energyKind(row)],value=reportedEnergy(row);bucket.sessions++;if(value!==null)bucket.energy_kwh=(bucket.energy_kwh??0)+value;}
      return coverage;
    };
    const mergeCoverage=groups=>{
      const result=emptyEnergyCoverage();
      for(const group of groups)for(const key of Object.keys(result)){
        const value=group?.[key];if(!value)continue;
        result[key].sessions+=Number(value.sessions)||0;
        if(value.energy_kwh!=null&&Number.isFinite(Number(value.energy_kwh)))result[key].energy_kwh=(result[key].energy_kwh??0)+Number(value.energy_kwh);
      }
      return result;
    };
    const parseDecimalInput = raw => raw === "" ? null :
      /^[0-9]+(?:[.,][0-9]+)?$/.test(raw) ? Number(raw.replace(",", ".")) : NaN;
    const latestIsPublic = latest?.location_type === "public";
    const latestFinalCost = nonnegative(latestIsPublic ? latest.public_cost_eur : latest?.cost);
    const latestKnownCost = latestIsPublic ? null : nonnegative(latest?.known_cost);
    const latestEnergy = reportedEnergy(latest);
    const latestDelivered = deliveredEnergy(latest);
    const latestRawEnergy = rawSessionEnergy(latest);
    const latestEstimate = estimatedPublicEnergy(latest);
    const latestEstimateFallback = latestEnergy === null && latestEstimate !== null;
    const latestDisplayCost = Number.isFinite(latestFinalCost) ? latestFinalCost : Number.isFinite(latestKnownCost) ? latestKnownCost : null;
    const latestCostLabel = Number.isFinite(latestFinalCost) ? "COSTE CONSOLIDADO" : Number.isFinite(latestKnownCost) ? "COSTE PARCIAL" : "COSTE NO DISPONIBLE";
    const latestCurrencyLabel = latestIsPublic || currency === "EUR" ? "€" : String(currency || "EUR");

    const record = current || latest || {};
    const durationLabelFor = basis => basis === "effective" ? "Tiempo efectivo" :
      basis === "effective_partial" ? "Tiempo efectivo registrado" :
      "Tiempo de sesión";
    const durationBasis = record.duration_basis || this._attr(e.duration, "duration_basis", null);
    const totalSessionMinutes = nonnegative(record.session_elapsed_seconds) !== null ?
      nonnegative(record.session_elapsed_seconds) / 60 : nonnegative(this._attr(e.duration,"tiempo_total_min",null));
    // Backend seconds are authoritative for linked profiles; legacy duration
    // entities already publish minutes. Do not mix the two unit conventions.
    const displayedDuration = nonnegative(record.duration_seconds) !== null ?
      nonnegative(record.duration_seconds) / 60 : durationSensor;
    const effectiveDisplay = durationBasis === "effective" || durationBasis === "effective_partial";
    const durationDetails = effectiveDisplay && totalSessionMinutes !== null ?
      `<div class="row-sub">Tiempo de sesión (incluidas pausas): ${this._duration(totalSessionMinutes)}${durationBasis === "effective_partial" ? " · Registro parcial del tiempo efectivo" : ""}</div>` : "";
    const currentPaused = current?.status === "paused" || current?.status === "stop";
    const currentStopped = current?.status === "stop";
    const manualFinalizeState = this._state(e.manual_finalize);
    const manualFinalizeMode = this._attr(e.history, "finalization_mode", null) === "manual";
    const showManualFinalize = Boolean(
      status === "pending_finalization" &&
      manualFinalizeMode &&
      e.manual_finalize &&
      manualFinalizeState
    );
    const canManualFinalize = Boolean(
      showManualFinalize &&
      !["unavailable", "none"].includes(String(manualFinalizeState.state).toLowerCase())
    );
    const costStatus = this._attr(e.cost, "cost_status", record.cost_status || "unknown");
    const tariffEstimated = this._attr(e.cost, "tariff_estimated", record.tariff_estimated || false);
    const tariffBreakdown = this._attr(e.cost, "tariff_breakdown", record.tariff_breakdown || {});
    const tariffEntries = tariffBreakdown && typeof tariffBreakdown === "object" ? Object.entries(tariffBreakdown) : [];
    const sessionPrice = this._attr(e.cost, "price_per_kwh", record.price_per_kwh);
    const hasTariffData = Boolean(
      tariffEntries.length ||
      (sessionPrice !== null && sessionPrice !== undefined && Number.isFinite(Number(sessionPrice)) && Number(sessionPrice) >= 0) ||
      tariffEstimated
    );
    const priceSource = this._attr(e.cost, "price_source", record.price_source);
    const tariffPriceValues = tariffEntries.map(([, value]) => Number(value?.price_per_kwh)).filter(value => Number.isFinite(value) && value >= 0);
    const currencyLabel = currency === "EUR" ? "€" : currency;
    const tariffPriceLabel = tariffPriceValues.length === 1
      ? this._fmt(tariffPriceValues[0],3) + " " + currencyLabel + "/kWh"
      : tariffPriceValues.length > 1
        ? this._fmt(Math.min(...tariffPriceValues),3) + "–" + this._fmt(Math.max(...tariffPriceValues),3) + " " + currencyLabel + "/kWh"
        : sessionPrice !== null && sessionPrice !== undefined && Number.isFinite(Number(sessionPrice))
          ? this._fmt(Number(sessionPrice),3) + " " + currencyLabel + "/kWh"
          : tariffEstimated ? "Estimado" : "—";
    const tariffNameLabel = tariffEntries.length === 1
      ? tariffEntries[0][0]
      : tariffEntries.length > 1 ? "Varios periodos" : tariffEstimated ? "Precio estimado" : priceSource === "manual" ? "Precio fijo" : priceSource === "sensor" ? "Precio del sensor" : hasTariffData ? "Tarifa aplicada" : "Tarifa no disponible";
    const categorizedEfficiency = record.categorized_energy_efficiency || this._attr(e.history, "categorized_energy_efficiency", {}) || {};
    const hasCategorizedResult = Boolean(
      categorizedEfficiency &&
      typeof categorizedEfficiency === "object" &&
      categorizedEfficiency.status &&
      categorizedEfficiency.status !== "no_session"
    );
    const hasCategorizedEfficiency = Boolean(categorizedEfficiency.category);
    const showCategorizedState = hasCategorizedResult || record.location_type === "public";
    const legacyEfficiency = this._attr(e.history, "energy_efficiency", record.energy_efficiency || {}) || {};
    const energyEfficiency = hasCategorizedResult ? {
      ...categorizedEfficiency,
      ac_energy_kwh: categorizedEfficiency.input_energy_kwh,
      dc_energy_kwh: categorizedEfficiency.battery_energy_kwh,
    } : record.location_type === "public" ? {status:"unknown_category"} : legacyEfficiency;
    const energyEfficiencyStatus = energyEfficiency.status || "no_session";
    const efficiencyValuesAvailable = ["available", "in_progress"].includes(energyEfficiencyStatus);
    const manualReceiptEfficiency = energyEfficiency.input_energy_method === "manual_public_charger_receipt";
    const categoryLabel = ({domestic_ac:"DOMÉSTICA · AC",domestic_dc:"DOMÉSTICA · DC",public_ac:"PÚBLICA · AC",public_dc:"PÚBLICA · DC"})[energyEfficiency.category] || "CARGA";
    const energyEfficiencyMarkup = displayMode !== "compact" && energyEfficiencyStatus !== "no_session"
      ? `<section class="energy-efficiency" aria-label="Eficiencia energética por categoría">
          <div class="energy-efficiency-head"><strong>Eficiencia de carga · ${hasCategorizedEfficiency ? categoryLabel : showCategorizedState ? "SIN CLASIFICAR" : "AC/DC"}</strong><span>${energyEfficiencyStatus === "available" ? (manualReceiptEfficiency ? (energyEfficiency.estimated === false ? "TICKET MANUAL · MEDIDA" : "TICKET MANUAL · ESTIMADA") : energyEfficiency.estimated === false ? "MEDICIÓN DIRECTA" : "ESTIMACIÓN POR SOC") : energyEfficiencyStatus === "in_progress" ? "EN CURSO" : energyEfficiencyStatus === "unknown_category" ? "TIPO DE CARGA NO CLASIFICADO" : energyEfficiencyStatus === "capacity_not_configured" ? "CONFIGURA CAPACIDAD" : energyEfficiencyStatus === "inconsistent_energy" ? "DATOS INCONSISTENTES" : energyEfficiencyStatus === "below_resolution" ? "RESOLUCIÓN INSUFICIENTE" : energyEfficiencyStatus === "missing_input_energy" ? "ESPERANDO CONTADOR DEL CARGADOR" : energyEfficiencyStatus === "incomplete_measurement" ? "MEDICIÓN INCOMPLETA" : energyEfficiencyStatus === "unknown_measurement_point" ? "PUNTO DE MEDIDA NO VALIDADO" : energyEfficiencyStatus === "missing_ac_energy" ? "ESPERANDO ENERGÍA AC" : energyEfficiencyStatus === "provisional_soc" ? "SOC PROVISIONAL" : energyEfficiencyStatus === "missing_soc" ? "ESPERANDO SOC" : "SIN DATOS"}</span></div>
          ${efficiencyValuesAvailable ? `<div class="energy-efficiency-grid">
            <div class="energy-efficiency-item"><strong>${energyEfficiency.ac_energy_kwh == null ? "—" : this._fmt(energyEfficiency.ac_energy_kwh,2) + " kWh"}</strong><span>${manualReceiptEfficiency ? "ENERGÍA DE ENTRADA · TICKET MANUAL" : "ENERGÍA DE ENTRADA · CARGADOR"}</span></div>
            <div class="energy-efficiency-item"><strong>${energyEfficiency.dc_energy_kwh == null ? "—" : this._fmt(energyEfficiency.dc_energy_kwh,2) + " kWh"}</strong><span>ENERGÍA EN BATERÍA · ${energyEfficiency.estimated === false ? "MEDIDA" : "ESTIMADA"}</span></div>
            <div class="energy-efficiency-item"><strong>${energyEfficiency.losses_kwh == null ? "—" : this._fmt(energyEfficiency.losses_kwh,2) + " kWh"}</strong><span>PÉRDIDAS CALCULADAS</span></div>
            <div class="energy-efficiency-item"><strong>${energyEfficiency.efficiency_pct == null ? "—" : this._fmt(energyEfficiency.efficiency_pct,1) + "%"}</strong><span>EFICIENCIA ${energyEfficiency.estimated === false ? "MEDIDA" : "ESTIMADA"}</span></div>
          </div>` : ""}
          ${this._chartInfo("efficiency","Información sobre eficiencia de carga",(efficiencyValuesAvailable ? "" : `<div class="energy-efficiency-note">${energyEfficiencyStatus === "capacity_not_configured" ? "Configura la capacidad de referencia de la batería para estimar la energía almacenada." : energyEfficiencyStatus === "below_resolution" ? "El cambio de SOC es demasiado pequeño para estimar la energía almacenada con fiabilidad." : energyEfficiencyStatus === "inconsistent_energy" ? "La energía de batería supera la energía de entrada del cargador. Se oculta el porcentaje por inconsistencia física." : energyEfficiencyStatus === "missing_input_energy" ? "Configura un contador de salida del cargador o introduce los kWh del ticket tras consolidar la sesión. La potencia OTA del coche no sustituye esa medida." : energyEfficiencyStatus === "incomplete_measurement" ? "La medición del cargador tiene huecos o no cubre toda la sesión; no se calcula eficiencia." : energyEfficiencyStatus === "unknown_measurement_point" ? "No se ha verificado el punto físico de medida del cargador. En una carga pública consolidada puedes introducir los kWh del ticket." : energyEfficiencyStatus === "unknown_category" ? "No se puede determinar si la carga es doméstica AC, pública AC o pública DC. No se calcula una eficiencia categorizada." : energyEfficiencyStatus === "provisional_soc" ? "El SOC inicial o final aún no está corroborado; no se publica una eficiencia estimada con ese dato." : energyEfficiencyStatus === "missing_soc" ? "Se necesita SOC inicial y final para estimar la energía almacenada." : "No hay datos suficientes para calcular la eficiencia."}</div>`) + `<div class="energy-efficiency-note">${showCategorizedState ? "La energía de entrada procede del contador del lado del cargador o de los kWh del ticket introducidos manualmente. La energía de batería puede ser una lectura directa o una estimación por capacidad × variación de SOC." : "AC procede del contador del cargador. DC se estima con capacidad de referencia × variación real del SOC."} No se aplica un porcentaje fijo de pérdidas ni se presenta una estimación como lectura del BMS.</div>` + (energyEfficiency.estimated===true&&validHealthRange(energyEfficiency.soc_sensitivity_efficiency_pct)?`<p>Sensibilidad a ±1 punto de SOC, manteniendo la capacidad nominal: ${this._fmt(energyEfficiency.soc_sensitivity_efficiency_pct[0],1)}–${this._fmt(energyEfficiency.soc_sensitivity_efficiency_pct[1],1)} %. La capacidad real también puede variar.</p>`:""))}
        </section>`
      : "";
    const energyUnit = this._attr(e.energy, "unit_of_measurement", "kWh");
    const vehicle = this.config.vehicle_visual || {};
    const vehicleLabel = [vehicle.visual_brand, vehicle.visual_model].filter(Boolean).join(" ") || this.config.vehicle_name || this.config.vehicle || this.config.name || "ChargeTrack";
    const chargingCurveMarkup = displayMode !== "compact"
      ? this._chargingCurveMarkup(current || latest)
      : "";
    const vampireDrainMarkup = displayMode !== "compact" && e.parked && e.plugged
      ? `<section class="vampire-drain ${vampireDrainNoDetectable ? "is-ok" : ""}" aria-label="Consumo de batería en reposo">
          <div class="vampire-drain-head"><strong>Consumo de batería en reposo</strong><span class="vampire-drain-state">${vampireDrainRefreshing ? "ÚLTIMA ESTIMACIÓN · ACTUALIZANDO" : vampireDrainStatus === "available" ? "ESTIMACIÓN DISPONIBLE" : vampireDrainNoDetectable ? "TODO OK · SIN CONSUMO DETECTABLE" : vampireDrainStatus === "collecting" ? "RECOPILANDO DATOS" : vampireDrainStatus === "below_resolution" ? "POR DEBAJO DE RESOLUCIÓN" : vampireDrainStatus === "invalid_or_unconfigured_capacity" ? "CONFIGURA CAPACIDAD" : vampireDrainStatus === "implausible_rate" ? "DATOS INCONSISTENTES" : "SIN DATOS"}</span></div>
          ${vampireDrainStatus === "available" || vampireDrainNoDetectable ? `<div class="vampire-drain-grid">${vampireDrainValue !== null ? `<div class="vampire-drain-item"><strong>${this._fmt(vampireDrainValue ?? 0,3)} kWh</strong><span>${vampireDrainNoDetectable ? "CONSUMO DETECTABLE / DÍA" : "ENERGÍA ESTIMADA / DÍA"}</span></div>` : ""}<div class="vampire-drain-item"><strong>${this._fmt(vampireDrain.soc_percent_per_day ?? 0,2)} %</strong><span>BATERÍA / DÍA</span></div>${(vampireDrain.average_power_w !== null || vampireDrainNoDetectable) ? `<div class="vampire-drain-item"><strong>${this._fmt(vampireDrain.average_power_w ?? 0,1)} W</strong><span>POTENCIA MEDIA EQUIVALENTE</span></div>` : ""}</div>` : ""}
          ${this._chartInfo("vampire-drain","Información sobre consumo de batería en reposo",(vampireDrainStatus === "available" || vampireDrainNoDetectable ? `<div class="vampire-drain-note">Ventana observada: ${this._fmt(vampireDrain.window_hours,1)} h · ${vampireDrain.sample_count || 0} observaciones.${vampireDrainRefreshing ? ` Último valor válido conservado desde ${this._date(vampireDrain.last_valid_at)}; recopilando una nueva muestra.` : ""}</div><div class="vampire-drain-note">Últimas 24 h: ${["available","no_detectable_drain"].includes(vampireDrain.windows?.["24h"]?.status) ? this._fmt(vampireDrain.windows["24h"].energy_kwh_per_day,3) + " kWh/día · " + this._fmt(vampireDrain.windows["24h"].soc_percent_per_day,2) + " %/día" : "recopilando datos"} · 7 días: ${["available","no_detectable_drain"].includes(vampireDrain.windows?.["7d"]?.status) ? this._fmt(vampireDrain.windows["7d"].energy_kwh_per_day,3) + " kWh/día · " + this._fmt(vampireDrain.windows["7d"].soc_percent_per_day,2) + " %/día" : "recopilando datos"}.</div>` : `<div class="vampire-drain-note">${vampireDrainStatus === "collecting" ? "Necesitamos al menos 6 horas de observaciones fiables con el vehículo aparcado y desconectado." : vampireDrainStatus === "below_resolution" ? "La variación del SOC está por debajo de 0,5 puntos porcentuales. No se detecta consumo por encima de la resolución de medida." : vampireDrainStatus === "invalid_or_unconfigured_capacity" ? "Configura la capacidad de referencia de la batería para convertir la variación de SOC en kWh." : vampireDrainStatus === "implausible_rate" ? "La variación observada supera el límite de plausibilidad; se descarta para evitar mostrar un falso consumo." : "Configura un sensor binario de vehículo aparcado y otro de cable desconectado para activar el análisis."}</div>`) + `<div class="vampire-drain-note">${vampireDrainNoDetectable ? "Sin pérdida detectable con la resolución del SOC; 0 es un indicador, no una medición de ausencia de consumo." : "Estimación basada en SOC y capacidad configurada; no es una lectura directa del BMS y puede incluir temperatura o recalibración."}</div>${Number.isFinite(vampireDrain.soc_upper_percent_per_day)?`<div class="vampire-drain-note">Límite orientativo de resolución (±1 punto de SOC): hasta ${this._fmt(vampireDrain.soc_upper_percent_per_day,2)} %/día${Number.isFinite(vampireDrain.energy_upper_kwh_per_day)?" · "+this._fmt(vampireDrain.energy_upper_kwh_per_day,2)+" kWh/día":""}. No es un límite físico garantizado.</div>`:""}`)}
        </section>`
      : "";
    const diagnostic = this._attr(e.history, "diagnostic", "");
    const completedSession = Boolean(!current && status === "completed");
    // A live/paused session has no final SOC until it is committed to history.
    const displaySocEnd = current ? null : socEnd;
    const pluggedState = this._state(e.plugged);
    // The domestic wallbox is deliberately unplugged during a public charge.
    // Use the integration's tri-state vehicle cable observation instead. Older
    // backend versions may not expose it; never fall back to the wallbox then.
    const publicCable = current?.public_vehicle_cable_connected;
    const hasPluggedSensor = publicSession ? publicCable !== undefined : Boolean(e.plugged);
    const hasPluggedReading = publicSession ? typeof publicCable === "boolean" : Boolean(
      pluggedState && !["unknown", "unavailable", "none"].includes(pluggedState.state)
    );
    const pluggedValue = hasPluggedReading ? publicSession ? String(publicCable) : String(pluggedState.state).toLowerCase() : "";
    const cableConnected = ["on", "true", "1", "connected", "plugged"].includes(pluggedValue);
    const cableDisconnected = ["off", "false", "0", "disconnected", "unplugged"].includes(pluggedValue);
    const inconsistentConnection = charging && hasPluggedReading && !cableConnected;
    const lastPublicPower = publicSession ? publicNumber(current.public_display_power_kw ?? current.public_live_power_kw) : null;
    const lastPublicPowerAge = publicSession ? timestampAgeMinutes(current.public_display_power_at ?? current.public_live_power_at) : null;
    const publicTelemetryStale = Boolean(publicSession && (!hasPluggedReading || (charging && chargingPowerKw === null)) &&
      ((validSocValue && socAgeMinutes !== null && socAgeMinutes > socFreshMinutes)
        || (lastPublicPower !== null && lastPublicPowerAge !== null && lastPublicPowerAge > socFreshMinutes)));
    const publicTelemetryMissing = publicSession && charging && hasPluggedSensor && !hasPluggedReading && !publicTelemetryStale;
    const publicTelemetryUnconfirmed = publicTelemetryStale || publicTelemetryMissing;
    const publicPowerDisplayFallback = publicSession && chargingPowerKw === null && lastPublicPower !== null && lastPublicPowerAge !== null;
    const statusLabel = publicTelemetryStale ? "Telemetría desactualizada" : publicTelemetryMissing ? "Telemetría no disponible" : currentStopped ? "Carga detenida" : (currentPaused ? "Sesión pausada" : (inconsistentConnection ? "Carga activa con cable desconectado" : (hasPluggedReading && cableDisconnected ? "Cable desconectado" : (hasPluggedReading && cableConnected && !charging && status !== "pending_finalization" && !statusWarning ? "Listo para cargar · Cable conectado" : (statusLabels[status] || status)))));
    // The completed scene belongs to an active session awaiting consolidation,
    // never to the historical latest-session record. Physical cable state
    // distinguishes a completed unplug from a stopped-but-still-connected EVSE.
    const sessionPending = Boolean(current && (current.status === "pending_finalization" || status === "pending_finalization"));
    let visualState;
    if (status === "not_configured") visualState = "not_configured";
    else if (status === "unavailable" || (hasPluggedSensor && !hasPluggedReading)) visualState = "unavailable";
    else if (statusWarning || inconsistentConnection) visualState = "error";
    else if (currentStopped) visualState = "stop-connected";
    else if (currentPaused) visualState = "pause";
    else if (charging) visualState = "charging";
    else if (sessionPending) visualState = hasPluggedReading && cableDisconnected ? "completed" : "stop-connected";
    else if (hasPluggedReading && cableDisconnected) visualState = "disconnected";
    else if (hasPluggedReading && cableConnected) visualState = "connected";
    else visualState = (status === "idle" || status === "completed") ? "idle" : "unavailable";
    const visualStateLabels = {
      disconnected:"Cable desconectado", connected:"Listo para cargar · Cable conectado", idle:"En espera",
      charging:"Cargando · Flujo de energía activo", pause:"Sesión pausada",
      "stop-connected":"Carga detenida · Cable conectado", completed:"Carga finalizada",
      error: inconsistentConnection ? "Carga activa con cable desconectado" : "Estado que requiere atención",
      unavailable: publicTelemetryStale ? "Telemetría desactualizada · Sesión abierta" : hasPluggedSensor ? "Conexión no disponible" : "Conexión sin monitorizar",
      not_configured: this.config.profile_entry_id && this._profileAvailability !== "available" ? statusLabels.not_configured : "Sin configurar · Faltan sensores",
    };
    const vehicleDetails = [...new Set([vehicle.visual_trim, vehicle.visual_year, vehicle.visual_generation].filter(Boolean))].join(" · ");
    // A contradictory live charging + unplugged reading is a connection anomaly;
    // needs_attention is a charger/data error. Keep their artwork distinct.
    const sceneName = visualState === "error" ? (inconsistentConnection ? "needs_attention" : "Error") : visualState;
    const effectiveTheme = themeMode === "auto" ? (this._hass?.themes?.darkMode ? "dark" : "light") : themeMode;
    const sceneGifNames = {
      idle: "idle.gif",
      connected: "cargador_esperando_ochentero_waiting_doc_v2.gif",
      charging: "coche_carga_fondo_transparente.gif",
      pause: "cargador_error_ochentero_pause_arcade.gif",
      "stop-connected": "cargador_error_ochentero_stop_arcade.gif",
      completed: "carga_completa_ochentera_charged_solid.gif",
      unavailable: "unavailable.gif",
      not_configured: "not_configured.gif",
      needs_attention: "alerta_anomalia_ochentera.gif",
      Error: "cargador_error_ochentero.gif",
      disconnected: "idle.gif",
    };
    const sceneUrl = "/ev_charge_tracker/pixel-art/" + sceneGifNames[sceneName] + "?v=" + CARD_VERSION;
    const vehicleMarkup = '<div class="vehicle-visual"><div class="vehicle-stage state-' + visualState + '">' +
      '<img class="state-scene-image" src="' + sceneUrl + '" alt="' + this._escape(vehicleLabel + " · " + chargeTrackText(visualStateLabels[visualState],this._hass)) + '" loading="eager">' +
      '</div></div>';

    const title = this.config.name || vehicleLabel || this.config.vehicle || "ChargeTrack";
    const start = this._date(record.started_at);
    const end = this._date(record.ended_at || record.completed_at);
    const needsHistory = displayMode !== "compact";
    const maxHistory = Math.min(50, Math.max(1, Math.trunc(Number(this.config.max_history) || 8)));
    const allSessions = needsHistory && Array.isArray(history) ? history : [];
    const seenHistory=new Set();
    const completedSessions=allSessions.filter(item=>{
      if(!item||item.status&&item.status!=="completed")return false;
      const key=item.session_id;
      if(key&&seenHistory.has(key))return false;
      if(key)seenHistory.add(key);
      return true;
    });
    // Keep the period/category selections local to this card and profile.
    const historyIdentity = String(historyProfileId || e.history || "");
    if (this._historyIdentity !== historyIdentity) {
      this._historyIdentity=historyIdentity;
      this._analyticsPeriod="all";this._analyticsMetric="energy";
      this._analyticsMonth=null;this._analyticsYear=null;
      this._historyPeriod="all";this._historyType="all";this._historyVisible=maxHistory;
    }
    if(this._historyPageSize!==maxHistory){this._historyPageSize=maxHistory;this._historyVisible=maxHistory;}
    const categoryOf = item => ["domestic","public"].includes(item.location_type) ?
      item.location_type+"_"+(["ac","dc"].includes(item.charging_type) ? item.charging_type : "unknown") : "unknown";
    const categoryLabels = {domestic_ac:"Doméstica AC",domestic_dc:"Doméstica DC",domestic_unknown:"Doméstica · tipo pendiente",public_ac:"Pública AC",public_dc:"Pública DC",public_unknown:"Pública · tipo pendiente",unknown:"Sin clasificar"};
    const categorySymbols = {domestic_ac:"⌂",domestic_dc:"⚡",domestic_unknown:"?",public_ac:"AC",public_dc:"⚡",public_unknown:"?",unknown:"?"};
    const categoryClass = key => "kind-"+key;
    const calendar=chargeTrackCalendar(this._hass);
    const dateKeys=new Map();
    const dateKey=item=>{
      const ms=Date.parse(item?.started_at||"");
      if(!Number.isFinite(ms))return "";
      if(!dateKeys.has(ms))dateKeys.set(ms,calendar(ms));
      return dateKeys.get(ms);
    };
    const months=[...new Set([...analyticsMonthly.map(([key])=>key),...completedSessions.map(item=>dateKey(item).slice(0,7)).filter(Boolean)])].sort().reverse();
    const years=[...new Set([...analyticsYearly.map(([key])=>key),...months.map(key=>key.slice(0,4))])].sort().reverse();
    const monthName=key=>{
      const ms=Date.parse(key+"-01T12:00:00Z");
      return Number.isFinite(ms) ? new Intl.DateTimeFormat(this._hass?.locale?.language || this._hass?.language || "es-ES",{month:"short",year:"numeric",timeZone:"UTC"}).format(new Date(ms)) : key;
    };
    const periodLabel=key=>key==="all"?"Todo el histórico":key.length===7?monthName(key):key;
    const belongsTo=(item,key)=>key==="all"||dateKey(item).slice(0,key.length)===key;
    if (!months.includes(this._analyticsMonth))this._analyticsMonth=months[0]||null;
    if (!years.includes(this._analyticsYear))this._analyticsYear=years[0]||null;
    if(this._analyticsPeriod==="month"&&!this._analyticsMonth||this._analyticsPeriod==="year"&&!this._analyticsYear)this._analyticsPeriod="all";
    if(this._historyPeriod!=="all"&&![...months,...years].includes(this._historyPeriod))this._historyPeriod="all";
    const scopeKey=this._analyticsPeriod==="month"?this._analyticsMonth:this._analyticsPeriod==="year"?this._analyticsYear:"all";
    const scopeSessions=completedSessions.filter(item=>belongsTo(item,scopeKey));
    const filteredRows=completedSessions.filter(item=>belongsTo(item,this._historyPeriod||"all")&&(this._historyType==="all"||!this._historyType||categoryOf(item)===this._historyType));
    const rows=needsHistory?filteredRows.slice(0,Math.max(maxHistory,this._historyVisible||maxHistory)):[];
    const comparisonsByStart = new Map();
    for(const entry of comparisons) {
      const key=Date.parse(entry.started_at||"");
      if(Number.isFinite(key))comparisonsByStart.set(key,comparisonsByStart.has(key)?null:entry);
    }
    const matchingComparison = item => {
      const matches=comparisonsByStart.get(Date.parse(item.started_at||""));
      return matches && (!matches.location_type || matches.location_type===item.location_type) && (!matches.charging_type || matches.charging_type===item.charging_type) ? matches : null;
    };
    const durationBasisFor = item => item.duration_basis || matchingComparison(item)?.duration_basis || "session_elapsed";
    const sessionDuration = item => {
      const seconds=nonnegative(item.duration_seconds);
      if(seconds!==null)return seconds/60;
      const comparison=nonnegative(matchingComparison(item)?.duration_seconds);
      if(comparison!==null)return comparison/60;
      const start=Date.parse(item.started_at||""),end=Date.parse(item.ended_at||"");
      return Number.isFinite(start)&&Number.isFinite(end)&&end>=start?(end-start)/60000:null;
    };
    const sessionEfficiency = item => {
      const category=categoryOf(item),categorized=item.categorized_energy_efficiency;
      if((item.soc_start_quality==="provisional"||item.soc_end_quality==="provisional")&&categorized?.estimated!==false)return null;
      // Use independently validated category values; legacy percentages are
      // permitted for domestic AC only, never inferred for a public charge.
      let pct=null,input=null,battery=null;
      if(categorized?.status==="available"&&categorized.category===category){
        pct=nonnegative(categorized.efficiency_pct);
        input=nonnegative(categorized.input_energy_kwh);
        battery=nonnegative(categorized.battery_energy_kwh);
      }else if(category==="domestic_ac"&&!categorized?.status){
        pct=nonnegative(item.energy_efficiency?.efficiency_pct);
        input=nonnegative(item.energy_input_kwh??item.energy_kwh);
        battery=nonnegative(item.energy_efficiency?.dc_energy_kwh);
      }
      const cmp=matchingComparison(item);
      if(pct===null&&cmp?.efficiency_category===category&&(!categorized?.status||categorized.status==="available")){
        pct=nonnegative(cmp.efficiency_pct);
        input=nonnegative(cmp.efficiency_input_energy_kwh);
        battery=nonnegative(cmp.efficiency_battery_energy_kwh);
      }
      if(!(pct>0&&pct<=100))return null;
      const paired=input>0&&battery>0&&battery<=input;
      return {pct,input:paired?input:null,battery:paired?battery:null,estimated:categorized?.status==="available"?(categorized.estimated??null):(item.energy_efficiency?.estimated??(cmp?.efficiency_basis==="estimated"?true:cmp?.efficiency_basis==="measured"?false:null))};
    };
    const weightedEfficiency = items => {
      const values=items.map(sessionEfficiency).filter(Boolean);
      const pairs=values.filter(x=>x.input!==null&&x.battery!==null);
      return pairs.length ? 100*pairs.reduce((sum,x)=>sum+x.battery,0)/pairs.reduce((sum,x)=>sum+x.input,0) : values.length===1?values[0].pct:null;
    };
    // A public manual price is always EUR and independent of domestic tariffs.
    // Never mix currencies or divide a public price by vehicle-side OTA energy.
    const historyCostCurrency = item => item.location_type === "public" ? "EUR" : (typeof item.currency==="string"&&item.currency.trim()&&item.currency.trim().length<=12?item.currency.trim().toUpperCase():"UNKNOWN");
    const historyCost = item => item.location_type === "public" ? nonnegative(item.public_cost_eur) : nonnegative(item.cost ?? item.known_cost);
    const historyCostPartial = item => item.location_type !== "public" && (item.cost_status === "partial" || (item.cost == null && item.known_cost != null));
    const summarize = (items,code=currency) => {
      const energies=items.map(reportedEnergy).filter(v=>v!==null);
      const energy=energies.reduce((sum,v)=>sum+v,0);
      const known=items.filter(item=>historyCostCurrency(item)===code&&historyCost(item)!==null);
      const full=known.filter(item=>item.location_type==="public"||item.cost!=null&&item.cost_status!=="partial"&&item.cost_status!=="unknown");
      const fullSet=new Set(full);const partial=known.filter(item=>!fullSet.has(item));
      const total=full.reduce((sum,item)=>sum+historyCost(item),0);
      const partialTotal=partial.reduce((sum,item)=>sum+historyCost(item),0);
      const pairs=full.map(item=>({cost:historyCost(item),energy:item.location_type==="public"?deliveredEnergy(item):item.location_type!=="domestic"||item.energy_valid===false||item.energy_meter_complete===false?null:nonnegative(item.energy_kwh)})).filter(pair=>pair.energy!==null&&pair.energy>0);
      const pricedEnergy=pairs.reduce((sum,pair)=>sum+pair.energy,0);
      const effectiveDurations=items.filter(item=>durationBasisFor(item)==="effective").map(sessionDuration).filter(v=>v!==null);
      const legacyDurations=items.filter(item=>durationBasisFor(item)==="session_elapsed").map(sessionDuration).filter(v=>v!==null);
      const durations=effectiveDurations.length?effectiveDurations:legacyDurations;
      const publicKnown=items.filter(item=>item.location_type==="public"&&historyCost(item)!==null);
      const otherKnown=known.filter(item=>item.location_type!=="public");
      return {count:items.length,energy,coverage:summarizeEnergy(items),estimatedCostCount:known.filter(item=>item.tariff_estimated===true).length,energyCount:energies.length,energyAverage:energies.length?energy/energies.length:null,
        knownCount:known.length,total:full.length?total:null,partial:partial.length?partialTotal:null,cost:known.length?total+partialTotal:null,
        priceAverage:pricedEnergy>0?pairs.reduce((sum,pair)=>sum+pair.cost,0)/pricedEnergy:null,pricedCount:pairs.length,
        publicCost:publicKnown.length?publicKnown.reduce((sum,item)=>sum+historyCost(item),0):null,
        otherCost:otherKnown.length?otherKnown.reduce((sum,item)=>sum+historyCost(item),0):null,
        mixed:items.some(item=>historyCost(item)!==null&&historyCostCurrency(item)!==code),
        unknownCurrencyCount:items.filter(item=>historyCost(item)!==null&&historyCostCurrency(item)==="UNKNOWN").length,
        currencies:[...new Set(items.filter(item=>historyCost(item)!==null&&historyCostCurrency(item)!=="UNKNOWN").map(historyCostCurrency))].map(code=>({code,value:items.filter(i=>historyCost(i)!==null&&historyCostCurrency(i)===code).reduce((sum,i)=>sum+historyCost(i),0)})),
        hasTelemetry:items.some(item=>item.location_type==="public"&&deliveredEnergy(item)===null&&rawSessionEnergy(item)!==null),
        durationAverage:durations.length?durations.reduce((sum,v)=>sum+v,0)/durations.length:null,
        durationAverageBasis:effectiveDurations.length?"effective":legacyDurations.length?"session_elapsed":"unavailable",durationCount:durations.length};
    };
    const scope = summarize(scopeSessions);
    const currentCalendar=calendar(Date.now()), currentMonth=Number(currentCalendar.slice(0,4))*12+Number(currentCalendar.slice(5,7))-1;
    const lastSixMonths=Array.from({length:6},(_,i)=>{const index=currentMonth-i;return Math.floor(index/12)+"-"+String(index%12+1).padStart(2,"0");});
    const recentSixSummary=summarize(completedSessions.filter(item=>lastSixMonths.includes(dateKey(item).slice(0,7))));
    const money=(value,code=currency)=>value===null||value===undefined?"—":this._fmt(value,2)+" "+this._escape(code==="EUR"?"€":code==="UNKNOWN"?"(divisa no registrada)":code);
    const metric=(value,unit,digits=1)=>value===null||value===undefined?"—":this._fmt(value,digits)+" "+unit;
    const pct=value=>value===null||value===undefined?"—":this._fmt(value,1)+"%";
    const selectedAnalytics=scopeKey==="all"?null:scopeKey.length===7?analytics.monthly?.[scopeKey]:analytics.yearly?.[scopeKey];
    // Modern session records provide full detail. Support old statistics-only
    // snapshots without silently mixing independent money amounts or inventing
    // missing records; the raw sessions remain the source of editable rows.
    const backendOnly=scopeSessions.length===0&&Boolean(scopeKey==="all"?(analyticsMonthly.length||analyticsYearly.length||analytics.session_count||Object.keys(chargingBreakdown).length):selectedAnalytics);
    const backendBuckets=scopeKey==="all"?(analyticsYearly.length?analyticsYearly:analyticsMonthly):selectedAnalytics?[[scopeKey,selectedAnalytics]]:[];
    const backendCosts=buckets=>{
      const totals=new Map();let knownCount=0,unknownCurrencyCount=0;
      const add=(code,value,count)=>{
        if(code==="UNKNOWN"){unknownCurrencyCount+=count||0;return;}
        if(value==null||!Number.isFinite(Number(value))||!count)return;
        totals.set(code,(totals.get(code)||0)+Number(value));
        if(code===currency)knownCount+=count;
      };
      for(const [,bucket] of buckets){
        if(bucket.currency_breakdown&&Object.keys(bucket.currency_breakdown).length){
          for(const [code,row] of Object.entries(bucket.currency_breakdown))add(code,row.known_cost,Number(row.known_cost_sessions)||0);
        }else if(bucket.currency&&bucket.known_cost!=null)add(bucket.currency,bucket.known_cost,Number(bucket.cost_complete_sessions)||1);
        add("EUR",bucket.public_cost_eur,Number(bucket.public_cost_sessions)||0);
      }
      return {cost:totals.get(currency)??null,knownCount,unknownCurrencyCount,currencies:[...totals].map(([code,value])=>({code,value})),mixed:[...totals.keys()].some(code=>code!==currency)||unknownCurrencyCount>0};
    };
    if(backendOnly){
      Object.assign(scope,backendCosts(backendBuckets));
      scope.count=backendBuckets.length?backendBuckets.reduce((sum,[,v])=>sum+(Number(v.sessions)||0),0):Number(analytics.session_count)||0;
      const validEnergy=backendBuckets.map(([,v])=>nonnegative(v.energy_kwh)).filter(v=>v!==null);
      scope.energy=validEnergy.length?validEnergy.reduce((sum,v)=>sum+v,0):null;
      scope.energyCount=backendBuckets.reduce((sum,[,v])=>sum+(Number(v.energy_sessions)||0),0);
      scope.coverage=mergeCoverage(backendBuckets.map(([,v])=>v.energy_coverage));
      if(!backendBuckets.some(([,v])=>v.energy_coverage))scope.coverage=null;
      const matched=backendBuckets.map(([,v])=>v.complete_cost_pairs_by_currency?.[currency]).filter(Boolean);
      const pairedEnergy=matched.reduce((sum,v)=>sum+(nonnegative(v.energy_kwh)??0),0);
      scope.priceAverage=pairedEnergy>0?matched.reduce((sum,v)=>sum+(nonnegative(v.cost)??0),0)/pairedEnergy:null;
      scope.pricedCount=matched.reduce((sum,v)=>sum+(Number(v.sessions)||0),0);
      scope.publicCost=backendBuckets.some(([,v])=>v.public_cost_eur!=null)?backendBuckets.reduce((sum,[,v])=>sum+(nonnegative(v.public_cost_eur)??0),0):null;
    }
    const coverageMarkup=coverage=>coverage?Object.entries(coverage).filter(([,v])=>v.sessions>0).map(([key,v])=>`<div><span>${energyCoverageLabels[key]} · ${v.sessions}</span><strong>${v.energy_kwh==null?"—":metric(v.energy_kwh,"kWh",1)}</strong></div>`).join(""):"";
    const mixedEnergy=coverage=>!coverage||Object.entries(coverage).some(([key,v])=>key!=="charger_complete"&&v.sessions>0);
    const coverageText=coverage=>coverage?`Cargador/ticket completo: ${coverage.charger_complete.sessions}/${scope.count} cargas${coverage.charger_complete.energy_kwh==null?"":" · "+metric(coverage.charger_complete.energy_kwh,"kWh",1)}${coverage.vehicle_telemetry.sessions?" · Sólo telemetría: "+metric(coverage.vehicle_telemetry.energy_kwh,"kWh",1):""}${coverage.charger_partial.sessions?" · Contador parcial: "+metric(coverage.charger_partial.energy_kwh,"kWh",1):""}${coverage.missing.sessions?" · Sin dato: "+coverage.missing.sessions:""}`:"Cobertura por origen no conservada en estas estadísticas";
    const periodButtons = [["month","Mes"],["year","Año"],["all","Total"]].map(([key,label])=>`<button type="button" class="period-choice" data-analytics-period="${key}" aria-pressed="${this._analyticsPeriod===key}" ${key==="month"&&!months.length||key==="year"&&!years.length?"disabled":""}>${label}</button>`).join("");
    const periodSelect = scopeKey==="all"?"":`<label class="period-select-label">Periodo <select class="analytics-bucket-select" aria-label="Periodo de análisis">${(this._analyticsPeriod==="month"?months:years).map(key=>`<option value="${this._escape(key)}" ${key===scopeKey?"selected":""}>${this._escape(periodLabel(key))}</option>`).join("")}</select></label>`;
    // A compact horizontal-bar chart, with week groups in a month, months in
    // a year and years in the full history. A tap opens the real breakdown.
    const groupMap=new Map();
    for(const item of scopeSessions){
      const day=dateKey(item);if(!day)continue;
      const key=scopeKey==="all"?day.slice(0,4):scopeKey.length===4?day.slice(0,7):day.slice(0,7)+":"+Math.ceil(Number(day.slice(8))/7);
      if(!groupMap.has(key))groupMap.set(key,[]);
      groupMap.get(key).push(item);
    }
    const groupLabel=key=>{
      if(!key.includes(":"))return periodLabel(key);
      const [month,week]=key.split(":");const w=Number(week);
      const [year,m]=month.split("-").map(Number);const days=new Date(Date.UTC(year,m,0)).getUTCDate();
      return String((w-1)*7+1)+"–"+Math.min(w*7,days)+" · "+monthName(month);
    };
    const groupItems=[...groupMap.entries()].sort((a,b)=>a[0].localeCompare(b[0])).map(([key,items])=>({key,label:groupLabel(key),stats:summarize(items),items,
      backend:key.length===4?analytics.yearly?.[key]:key.length===7?analytics.monthly?.[key]:null}));
    if(backendOnly){
      const fallback=scopeKey==="all"?analyticsYearly:scopeKey.length===4?analyticsMonthly.filter(([key])=>key.startsWith(scopeKey)):backendBuckets;
      for(const [key,item] of fallback)groupItems.push({key,label:periodLabel(key),stats:{energy:nonnegative(item.energy_kwh),coverage:item.energy_coverage||null,...backendCosts([[key,item]]),count:Number(item.sessions)||0,publicCost:nonnegative(item.public_cost_eur)},items:[],backend:item});
    }
    const graphCost=this._analyticsMetric==="cost";
    const graphValue=entry=>graphCost?entry.stats.cost:(entry.stats.energyCount||backendOnly?entry.stats.energy:null);
    const graphMax=Math.max(1,...groupItems.map(entry=>graphValue(entry)??0));
    const openPeriods = new Set([...this.shadowRoot.querySelectorAll(".period-bucket[open]")].map(el=>el.dataset.periodKey));
    const groupDetails = entry => {
      const st=entry.stats,by=entry.backend?.efficiency_by_category||{};
      const other=st.currencies?.filter(c=>c.code!==currency)||[];
      const eff=key=>by[key]&&"efficiency_pct" in by[key]?by[key].efficiency_pct:weightedEfficiency(entry.items.filter(item=>categoryOf(item)===key));
      return `<div class="period-detail-grid"><div><span>Cargas</span><strong>${st.count}</strong></div><div><span>Energía registrada</span><strong>${metric(st.energyCount||backendOnly?st.energy:null,"kWh",1)}</strong></div>${coverageMarkup(st.coverage)}<div><span>Coste conocido</span><strong>${money(st.cost)}</strong></div><div><span>Coste público conocido</span><strong>${money(st.publicCost,"EUR")}</strong></div><div><span>Otros costes conocidos</span><strong>${money(st.otherCost)}</strong></div><div><span>Coste consolidado</span><strong>${money(st.total)}</strong></div><div><span>Coste parcial conocido</span><strong>${money(st.partial)}</strong></div></div><div class="period-efficiency"><span>Eficiencia por categoría</span>${["domestic_ac","domestic_dc","public_ac","public_dc"].filter(key=>key!=="domestic_dc"||entry.items.some(item=>categoryOf(item)===key)||eff(key)!=null).map(key=>`<div><span>${categoryLabels[key]}</span><b>${pct(eff(key))}</b></div>`).join("")}</div>${other.length?`<div class="history-coverage">Otras divisas: ${other.map(item=>money(item.value,item.code)).join(" · ")}</div>`:""}${entry.backend&&!entry.items.length?`<div class="history-coverage">Otros costes conocidos de estadísticas: ${money(entry.backend.known_cost,entry.backend.currency||currency)}</div>`:""}`;
    };
    const chargingAnalyticsMarkup = needsHistory&&(completedSessions.length||backendOnly)?`<section class="history-summary analytics-overview" aria-label="Estadísticas mensuales y anuales">
      <div class="analytics-heading"><div><div class="eyebrow">Resumen y evolución</div><h3>Análisis de cargas</h3></div></div>
      <div class="period-options" role="group" aria-label="Periodo de análisis">${periodButtons}</div>${periodSelect}
      <div class="scope-label">${this._escape(periodLabel(scopeKey))}</div>
      <div class="overview-grid history-summary-stats">
        <div><span title="Suma de registros; desglose por fuente y cobertura a continuación">Energía total${mixedEnergy(scope.coverage)?" registrada":""}</span><strong>${scope.energyCount||backendOnly?metric(scope.energy,"kWh",1):"—"}</strong></div>
        <div><span>Coste total conocido</span><strong>${money(scope.cost)}</strong></div>
        <div><span>Cargas</span><strong>${scope.count}</strong></div>
        <div title="Sólo sesiones con coste completo y energía de entrada válida"><span>Coste medio</span><strong>${scope.priceAverage===null?"—":this._fmt(scope.priceAverage,3)+" "+this._escape(currencyLabel)+"/kWh"}</strong></div>
      </div>
      <small class="history-coverage">${coverageText(scope.coverage)}</small>
      <small class="history-coverage">${scope.pricedCount} de ${scope.count} cargas con coste y energía válidos${scope.knownCount<scope.count||scope.partial!==null?" · Cobertura parcial":""}</small>
      ${this._chartInfo("history-summary","Información sobre resumen del histórico",`<p>La suma registrada no es necesariamente energía completa entregada por cargadores. Cada sesión se contabiliza una sola vez; la fuente prioritaria es contador validado o ticket.</p><div class="period-detail-grid">${coverageMarkup(scope.coverage)}<div><span>Coste consolidado</span><strong>${money(scope.total)}</strong></div><div><span>Coste parcial conocido</span><strong>${money(scope.partial)}</strong></div><div><span>Media por carga</span><strong>${metric(scope.energyAverage,"kWh")}</strong></div><div><span>${scope.durationAverageBasis==="effective"?"Tiempo efectivo medio":"Tiempo de sesión medio"} · ${scope.durationCount}/${scope.count}</span><strong>${scope.durationAverage===null?"—":this._duration(scope.durationAverage)}</strong></div>${scopeKey==="all"&&recentSixSummary.energyCount?`<div><span>Energía · últimos 6 meses naturales</span><strong>${metric(recentSixSummary.energy,"kWh",1)}</strong></div>`:""}</div>${scope.currencies.some(item=>item.code!==currency)?`<p>Las sesiones en otras monedas no se suman al total: ${scope.currencies.filter(item=>item.code!==currency).map(item=>money(item.value,item.code)).join(" · ")}</p>`:""}${scope.unknownCurrencyCount?`<p>${scope.unknownCurrencyCount} cargas sin divisa registrada; sus importes individuales se conservan, no se suman.</p>`:""}<p>El coste medio incluye sólo pares de coste completo y energía de entrada válida. ${scope.estimatedCostCount||0} cargas con coste conocido tienen distribución tarifaria estimada. Las divisas desconocidas no se suman.</p>`)}
      <div class="analytics-chart-heading"><div><strong>Evolución ${scopeKey==="all"?"anual":scopeKey.length===4?"mensual":"semanal"}</strong><small>Selecciona una barra para ver el detalle</small></div><div class="period-metric" role="group" aria-label="Métrica de evolución"><button type="button" data-analytics-metric="energy" aria-pressed="${!graphCost}">kWh</button><button type="button" data-analytics-metric="cost" aria-pressed="${graphCost}">${this._escape(currencyLabel)}</button></div></div>
      <div class="period-bars">${groupItems.length?groupItems.map(entry=>{const val=graphValue(entry),key=scopeKey+":"+entry.key;return `<details class="period-bucket" data-period-key="${this._escape(key)}" ${openPeriods.has(key)?"open":""}><summary><span class="period-bar-label">${this._escape(entry.label)}</span><span class="period-bar-track"><span class="period-bar-fill ${graphCost?"cost":""}" style="width:${val===null?0:Math.min(100,val/graphMax*100)}%"></span></span><strong title="${this._escape(graphCost?money(val):metric(val,"kWh",2))}">${graphCost?money(val):metric(val,"kWh",2)}</strong></summary>${groupDetails(entry)}</details>`;}).join(""):'<div class="chart-empty">No hay periodos con fecha registrada.</div>'}</div>
      ${scopeKey==="all"&&scopeSessions.some(item=>!dateKey(item))?'<small class="history-coverage">Las cargas sin fecha válida sólo figuran en el total y en el histórico.</small>':""}
      ${this._chartInfo("charging-analytics","Información sobre análisis de cargas","<p>Selecciona Mes, Año o Total para cambiar el periodo de los dos bloques superiores según el calendario de Home Assistant. Las barras no inventan lecturas. El coste conocido puede ser parcial; el detalle muestra los importes y la eficiencia separada por tipo.</p>")}
    </section>`:"";
    const allTypeStats=key=>({domestic_ac:chargingBreakdown.domestic_ac??(backendOnly||!scopeSessions.some(item=>item.location_type==="domestic"&&categoryOf(item)!=="domestic_ac")?chargingBreakdown.domestic:null),domestic_dc:chargingBreakdown.domestic_dc,domestic_unknown:chargingBreakdown.domestic_unknown,public_ac:chargingBreakdown.public_ac,public_dc:chargingBreakdown.public_dc,public_unknown:chargingBreakdown.public_unknown})[key];
    const cachedTypeStats=new Map();
    const typeStats=key=>{
      if(cachedTypeStats.has(key))return cachedTypeStats.get(key);
      const items=scopeSessions.filter(item=>categoryOf(item)===key),st=summarize(items,key.startsWith("domestic_")?currency:"EUR"),backend=scopeKey==="all"?allTypeStats(key):null;
      const bucket=selectedAnalytics?.efficiency_by_category?.[key];
      const efficiency=backend&&("efficiency_pct" in backend||"average_efficiency_pct" in backend)?(backend.efficiency_pct??backend.average_efficiency_pct??null):bucket&&"efficiency_pct" in bucket?bucket.efficiency_pct:weightedEfficiency(items);
      const efficiencyByMethod=backend?.efficiency_by_method??bucket?.efficiency_by_method??Object.fromEntries(["measured","estimated","unknown"].map(method=>{const group=items.filter(item=>{const eff=sessionEfficiency(item);return eff&&(method==="measured"?eff.estimated===false:method==="estimated"?eff.estimated===true:eff.estimated==null);});return [method,{efficiency_pct:weightedEfficiency(group),sessions:group.length}];}));
      const stats={count:backendOnly?(backend?.sessions??null):st.count,efficiency,efficiencyByMethod,price:(backend?.complete_cost_pairs_by_currency?backend.complete_cost_pairs_by_currency[key.startsWith("domestic_")?currency:"EUR"]?.average_cost_per_kwh??null:backend?.average_cost_per_kwh_eur??st.priceAverage),publicCost:backend?.known_cost_eur??st.publicCost};
      cachedTypeStats.set(key,stats);return stats;
    };
    const comparisonKeys=["domestic_ac",...(typeStats("domestic_dc").count?["domestic_dc"]:[]),"public_ac","public_dc"];
    const classifiedCount=["domestic_ac","domestic_dc","domestic_unknown","public_ac","public_dc","public_unknown"].reduce((sum,key)=>sum+(Number(typeStats(key).count)||0),0);
    const unknownCount=scopeSessions.filter(item=>categoryOf(item)==="unknown").length;
    const publicStats=chargingBreakdown.public||{};
    const segmentedAnalyticsMarkup=needsHistory&&(scope.count||classifiedCount)?`<section class="history-summary category-overview" aria-label="Comparativa doméstica y pública">
      <div class="analytics-heading"><div><div class="eyebrow">${this._escape(periodLabel(scopeKey))}</div><h3>Doméstica y pública</h3></div><span class="count">${backendOnly&&!classifiedCount?"Sin desglose":classifiedCount+" clasificadas"}</span></div>
      <div class="charge-type-grid ${comparisonKeys.length===4?"four-types":""}">${comparisonKeys.map(key=>{const st=typeStats(key);return `<div class="charge-type-card ${categoryClass(key)}"><div class="charge-type-name"><span aria-hidden="true" class="type-symbol">${categorySymbols[key]}</span><strong>${categoryLabels[key]}</strong><small>${st.count===null?"—":st.count} ${st.count===1?"carga":"cargas"}</small></div><div class="charge-type-values"><div><span>Eficiencia${st.efficiencyByMethod.estimated?.sessions?(st.efficiencyByMethod.measured?.sessions?" mixta":" est."):""}</span><strong>${pct(st.efficiency)}</strong></div><div><span>Coste/kWh</span><strong>${st.price==null?"—":this._fmt(st.price,3)+" "+this._escape(key.startsWith("domestic_")?currencyLabel:"€")+"/kWh"}</strong></div></div></div>`;}).join("")}</div>
      <div class="category-footer"><span>Coste público conocido</span><strong>${money(scopeKey==="all"?publicStats.known_cost_eur??scope.publicCost:scope.publicCost,"EUR")}</strong></div>
      ${typeStats("domestic_unknown").count?`<div class="category-pending"><b>${typeStats("domestic_unknown").count}</b> Doméstica · tipo pendiente</div>`:""}${typeStats("public_unknown").count?`<div class="category-pending"><b>${typeStats("public_unknown").count}</b> Pública · tipo pendiente</div>`:""}${unknownCount?`<div class="category-pending"><b>${unknownCount}</b> Sin clasificar</div>`:""}
      ${this._chartInfo("charging-comparison","Información sobre cargas domésticas y públicas",`<p>La eficiencia requiere energía de entrada válida del cargador. La energía de batería se mide o se estima mediante SOC y capacidad nominal. No se combinan AC y DC. El promedio heredado pondera por energía y se desglosa aquí por fuente.</p>${comparisonKeys.map(key=>{const methods=typeStats(key).efficiencyByMethod;return `<p><b>${categoryLabels[key]}:</b> Medida ${pct(methods.measured?.efficiency_pct)} (${methods.measured?.sessions||0}) · Estimada ${pct(methods.estimated?.efficiency_pct)} (${methods.estimated?.sessions||0}) · Sin método registrado ${pct(methods.unknown?.efficiency_pct)} (${methods.unknown?.sessions||0}).</p>`;}).join("")}<p>El coste/kWh usa pares válidos de coste completo y energía. Los costes públicos se calculan con importes introducidos.${scopeKey==="all"&&publicStats.sessions_with_cost_pct!=null?" Cobertura de coste público: "+pct(publicStats.sessions_with_cost_pct)+".":""}</p>`)}
    </section>`:"";
    const historyFilterMarkup=displayMode==="complete"?`<section class="history-filter-panel" aria-label="Filtros del histórico"><div class="analytics-heading"><h3>Histórico de cargas</h3><span class="count">${filteredRows.length===completedSessions.length?(rows.length<filteredRows.length?rows.length+" de "+filteredRows.length:completedSessions.length+" registros"):filteredRows.length+" de "+completedSessions.length}</span></div>${displayMode==="complete"?`<div class="history-filters"><label>Tipo<select class="history-type-filter" aria-label="Filtrar por tipo de carga"><option value="all" ${this._historyType==="all"?"selected":""}>Todas</option>${Object.entries(categoryLabels).map(([key,label])=>`<option value="${key}" ${key===this._historyType?"selected":""}>${label}</option>`).join("")}</select></label><label>Periodo<select class="history-period-filter" aria-label="Filtrar histórico por periodo"><option value="all" ${this._historyPeriod==="all"?"selected":""}>Todos</option>${years.map(key=>`<option value="${key}" ${this._historyPeriod===key?"selected":""}>${this._escape(key)}</option>`).join("")}${months.map(key=>`<option value="${key}" ${this._historyPeriod===key?"selected":""}>${this._escape(monthName(key))}</option>`).join("")}</select></label></div>`:""}</section>`:"";
    // Only statistics that have no matching raw record are exposed read-only,
    // rather than duplicating the normal recent-history list.
    const rawStarts=new Set(completedSessions.map(item=>Date.parse(item.started_at||"")).filter(Number.isFinite));
    const orphanComparisons=comparisons.filter(item=>!rawStarts.has(Date.parse(item.started_at||""))&&belongsTo(item,this._historyPeriod||"all")&&(this._historyType==="all"||categoryOf(item)===this._historyType));
    const legacyComparisonMarkup=displayMode==="complete"&&orphanComparisons.length?`<section class="history-summary" aria-label="Sesiones sólo en estadísticas"><div class="history-coverage">${orphanComparisons.length} sesiones sólo disponibles en estadísticas; consulta los datos conservados.</div>${this._chartInfo("legacy-comparisons","Sesiones disponibles sólo en estadísticas",orphanComparisons.map(item=>`<div class="legacy-comparison"><b>${this._escape(this._date(item.started_at))}</b><span>${metric(nonnegative(item.energy_kwh),"kWh")} · ${money(nonnegative(item.public_cost_eur??item.known_cost),item.location_type==="public"?"EUR":item.currency||"UNKNOWN")} · ${durationLabelFor(item.duration_basis)}: ${item.duration_seconds==null?"—":this._duration(item.duration_seconds/60)} · SOC ${item.soc_delta==null?"—":this._fmt(item.soc_delta,1)+"%"} · Eficiencia ${pct(item.efficiency_pct)} ${categoryLabels[item.efficiency_category]||""} ${({charger_meter:"· Contador",charger_receipt:"· Ticket",vehicle_telemetry:"· Telemetría"})[item.reported_energy_source]||""}</span></div>`).join(""))}</section>`:"";
    const recentRows = needsHistory ? allSessions.slice(0, 8).slice().reverse() : [];
    const chartRows = recentRows.filter(item => reportedEnergy(item) !== null);
    const niceChartMax = value => { const safe = Math.max(0, Number(value) || 0); if (safe === 0) return 1; const magnitude = 10 ** Math.floor(Math.log10(safe)); const normalized = safe / magnitude; const step = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10; return step * magnitude; };
    const maxEnergy = niceChartMax(Math.max(0, ...chartRows.map(reportedEnergy)));
    // Cost history is independent of energy display: a known cost can still
    // be useful when the energy reading for that session is unavailable.
    const costRows = recentRows.filter(item => historyCostCurrency(item) === currency && historyCost(item) !== null);
    const maxCost = niceChartMax(Math.max(0, ...costRows.map(historyCost)));
    const trendlineMarkup = (items, valueOf, chartMax, color) => {
      const values = items.map(valueOf).filter(value => Number.isFinite(value) && value >= 0);
      if (values.length < 2) return "";
      const n = values.length;
      const meanX = (n - 1) / 2;
      const meanY = values.reduce((sum, value) => sum + value, 0) / n;
      const denominator = values.reduce((sum, _, index) => sum + (index - meanX) ** 2, 0);
      const slope = denominator ? values.reduce((sum, value, index) => sum + (index - meanX) * (value - meanY), 0) / denominator : 0;
      const intercept = meanY - slope * meanX;
      // Match the 94px bar plot exactly: 88px of data range plus
      // the same 6px top inset used by the bar height calculation.
      const y = value => 94 - (Math.max(0, Math.min(chartMax, value)) / chartMax * 88);
      return `<svg class="chart-trendline" style="--trendline-color:${color}" viewBox="0 0 100 94" preserveAspectRatio="none" aria-hidden="true"><line stroke="${color}" x1="${50 / n}" y1="${y(intercept)}" x2="${100 - 50 / n}" y2="${y(intercept + slope * (n - 1))}"/></svg>`;
    };
    const liveSession = Boolean(current || charging);
    // Prefer vehicle SOC while its source has reported within the last 10 minutes.
    // If it stops reporting, estimate battery SOC from this session's delivered
    // energy; this estimate is UI-only and never replaces the real SOC/history.
    const profileCapacity = Number(this.config.battery_reference_capacity_kwh);
    // Keep legacy card values as fallback for existing dashboards.
    const batteryCapacityKwh = Number.isFinite(profileCapacity) && profileCapacity > 0
      ? profileCapacity : Number(this.config.battery_capacity_kwh);
    const validBatteryCapacity = Number.isFinite(batteryCapacityKwh) && batteryCapacityKwh > 0 && batteryCapacityKwh <= 500;
    const chargingEfficiency = Number(this.config.battery_charging_efficiency ?? this.config.charging_efficiency ?? 0.90);
    const validChargingEfficiency = Number.isFinite(chargingEfficiency) && chargingEfficiency >= 0.70 && chargingEfficiency <= 1;
    const socIsFresh = validSoc;
    const sessionEnergyKwh = current ? Number(current.energy_kwh) : NaN;
    const validSessionEnergy = current?.energy_valid === true && Number.isFinite(sessionEnergyKwh) && sessionEnergyKwh >= 0;
    const estimatedSoc = liveSession && !publicSession && !socIsFresh && validBatteryCapacity && validChargingEfficiency &&
      socStart !== null && socStart >= 0 && socStart <= 100 && validSessionEnergy
      ? Math.min(100, socStart + (sessionEnergyKwh * chargingEfficiency / batteryCapacityKwh * 100))
      : null;
    // Historical SOC is used only while explicitly viewing a completed session.
    // In idle, the next-charge forecast must use the vehicle's current SOC, not
    // the final SOC retained in the previous session's history.
    const progressSoc = liveSession
      ? (socIsFresh ? currentSoc : estimatedSoc)
      : completedSession
        ? socEnd
        : (validSocValue ? currentSoc : null);
    const progressSocIsEstimated = liveSession && !socIsFresh && estimatedSoc !== null;
    const validSessionStartSoc = socStart !== null && Number.isFinite(socStart) && socStart >= 0 && socStart <= 100;
    const validSessionProgressSoc = progressSoc !== null && Number.isFinite(progressSoc) && progressSoc >= 0 && progressSoc <= 100;
    const sessionSocDelta = validSessionStartSoc && validSessionProgressSoc ? progressSoc - socStart : null;
    const sessionSocDeltaApproximate = progressSocIsEstimated || ["provisional","early_observation"].includes(energyRecord?.soc_start_quality) || (completedSession && record.soc_end_quality === "provisional");
    const sessionSocDeltaLabel = sessionSocDelta === null ? "—" : (sessionSocDeltaApproximate ? "≈ " : "") + (sessionSocDelta > 0 ? "+" : "") + this._fmt(sessionSocDelta,1,true);
    const targetConfirmed = validTargetSoc && targetIsFresh;
    const noChargeConfirmed = validSocValue && socIsFresh && targetConfirmed && targetSoc <= currentSoc;
    const idleTargetReachedOnLastReading = validSocValue && validTargetSoc && targetSoc <= currentSoc;
    const forecastUsesOldValues = !socIsFresh || !targetIsFresh;
    const targetAgeNote = validTargetSoc && !targetIsFresh ? "Objetivo: última lectura (" + ageText(targetAgeMinutes) + ")." : "";
    const targetProgressAvailable = validTargetSoc && progressSoc !== null && progressSoc >= 0 && progressSoc <= 100 && socStart !== null && socStart >= 0 && socStart <= 100 && targetSoc > socStart;
    const targetProgress = targetProgressAvailable ? Math.max(0, Math.min(100, (progressSoc - socStart) / (targetSoc - socStart) * 100)) : null;
    const targetProgressLabel = !targetSocConfigured
      ? ""
      : !validTargetSoc
        ? "Objetivo de batería no disponible"
        : liveSession
          ? (progressSoc !== null && progressSoc >= targetSoc ? (socIsFresh && targetConfirmed ? "Objetivo alcanzado" : "Objetivo según última lectura · pendiente de confirmar") : progressSocIsEstimated ? "Progreso estimado por energía" : "Progreso hacia el objetivo")
          : targetProgressAvailable
            ? (progressSoc >= targetSoc ? "Objetivo alcanzado" : `Progreso registrado: ${this._fmt(targetProgress,0)}% del recorrido hasta el objetivo`)
            : "Progreso registrado no disponible";

    // The target marker and fill share the physical battery's 0–100% scale.
    // Keep the relative session-progress calculation above for its existing label.
    const socTargetBar = (value, label, initial = null) => {
      const knownSoc = typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= 100;
      const goalText = validTargetSoc ? "Objetivo " + this._fmt(targetSoc,1) + "%" + (!targetIsFresh ? " · última lectura" : "") : "Objetivo no disponible";
      const scaleLabel = (knownSoc ? label + ": " + this._fmt(value,1) + "%" : "Progreso hacia el objetivo no disponible") + " · " + goalText + " · Escala de 0 a 100%";
      const marker = validTargetSoc ? `<span class="soc-progress-marker" style="--ct-soc-target:${targetSoc}%" title="${this._escape(goalText)}" aria-hidden="true"></span>` : "";
      const initialSegment = knownSoc && value > 0 && typeof initial === "number" && Number.isFinite(initial) && initial > 0 && initial <= value ? `<span class="soc-progress-initial" style="width:${initial / value * 100}%" aria-hidden="true"></span>` : "";
      return `<div class="soc-progress" role="img" aria-label="${this._escape(scaleLabel)}"><div class="soc-progress-track"><span class="soc-progress-fill" style="width:${knownSoc ? value : 0}%">${initialSegment}</span></div>${marker}</div>`;
    };

    // Actual elapsed intervals, not a vote per irregular sensor report.
    const nowMs = Date.now();
    const recentAveragePowerKw = chargeTrackRecentPower(current?.learning_power_samples?.length ? current.learning_power_samples : current?.power_samples, nowMs);
    const powerSourceMode = this._attr(e.history, "power_source_mode", "automatic");
    const historyRows = Array.isArray(history) ? history : [];
    // Idle uses the most recent classified home charging type (AC by default).
    // Unknown locations and public sessions cannot train the home model.
    const lastDomestic = historyRows.find(item => item?.status === "completed" &&
      item.location_type === "domestic" && ["ac","dc"].includes(item.charging_type));
    const domesticKind = charging && !publicSession
      ? (current?.charging_type === "dc" ? "dc" : "ac")
      : (lastDomestic?.charging_type || "ac");
    const seenHomeSessions = new Set();
    const domesticRows = historyRows.filter(item => {
      if (item?.status !== "completed" || item.location_type !== "domestic" || item.charging_type !== domesticKind) return false;
      const key = item.session_id || item.started_at;
      if (key && seenHomeSessions.has(key)) return false;
      if (key) seenHomeSessions.add(key);
      return true;
    });
    const learnedRows = domesticRows.map(item => ({ item, power: chargeTrackSessionPower(item, powerSourceMode) }))
      .filter(row => row.power !== null).slice(0, 5);
    const learnedAveragePowerKw = chargeTrackMedian(learnedRows.map(row => row.power));
    const manualPowerKw = Number(this._attr(e.history, "manual_power_kw", 7.4));
    const validManualPowerKw = Number.isFinite(manualPowerKw) && manualPowerKw > 0.05 && manualPowerKw <= 100
      ? manualPowerKw : null;
    const idlePowerKw = powerSourceMode === "manual"
      ? validManualPowerKw
      : powerSourceMode === "sensor"
        ? learnedAveragePowerKw
        : (learnedAveragePowerKw ?? validManualPowerKw);
    const idlePowerSourceLabel = powerSourceMode === "manual"
      ? "Potencia manual"
      : learnedAveragePowerKw !== null
        ? (powerSourceMode === "automatic" ? "Potencia aprendida" : "Potencia medida")
        : (powerSourceMode === "automatic" && validManualPowerKw !== null ? "Potencia manual · respaldo" : "Pendiente de aprender");
    const usableLivePower = chargingPowerKw !== null && chargingPowerKw > 0.05 && chargingPowerKw <= 1000 ? chargingPowerKw : null;
    const effectivePowerKw = publicSession
      ? (charging ? usableLivePower : null)
      : charging
      ? (powerSourceMode === "manual"
        ? validManualPowerKw
        : (recentAveragePowerKw ?? usableLivePower ?? (powerSourceMode === "automatic" ? (learnedAveragePowerKw ?? validManualPowerKw) : null)))
      : (!current ? idlePowerKw : null);
    const canForecastWhileIdle = !current && !charging && !completedSession && ["idle", "disconnected", "connected"].includes(status);
    const forecastSoc = progressSoc ?? (validSocValue ? currentSoc : null);
    const countdownEligible = (charging || canForecastWhileIdle) && forecastSoc !== null && validTargetSoc && targetSoc > forecastSoc;
    const countdownCanRun = countdownEligible && validBatteryCapacity && validChargingEfficiency && effectivePowerKw !== null && effectivePowerKw > 0.05;
    let countdownMinutes = countdownCanRun
      ? (batteryCapacityKwh * (targetSoc - forecastSoc) / 100) / (effectivePowerKw * chargingEfficiency) * 60
      : null;
    let forecastBasis = null;
    // Learn net SOC/hour only from confirmed complete home AC sessions at
    // comparable power. This avoids applying an assumed efficiency twice.
    if (countdownEligible && !publicSession && domesticKind === "ac" && powerSourceMode !== "manual" && effectivePowerKw !== null) {
      const rates = learnedRows.filter(row => (row.item.session_id || row.item.started_at) && Math.abs(row.power/effectivePowerKw-1) <= 0.15)
        .map(row => row.item.forecast_ac_soc_rate)
        .filter(rate => typeof rate === "number" && rate > 0 && rate <= 100);
      if (rates.length >= 2 && !progressSocIsEstimated) {
        countdownMinutes = (targetSoc-forecastSoc)/chargeTrackMedian(rates)*60;
        forecastBasis = "Ritmo SOC observado · " + rates.length + " cargas AC";
      }
    }
    if (countdownEligible && charging && !publicSession && socIsFresh && powerSourceMode !== "manual" &&
        forecastBasis === null && usableLivePower !== null && typeof socRate === "number" && socRate > 0 && socRate <= 100) {
      const rateAt = Date.parse(sourceTimestamp(e.soc_rate) || "");
      const boundary = (current?.state_transitions || []).at(-1)?.at || current?.started_at;
      if (Number.isFinite(rateAt) && nowMs-rateAt >= 0 && nowMs-rateAt <= 180000 && rateAt >= Date.parse(boundary || "")) {
        countdownMinutes = (targetSoc-forecastSoc)/socRate*60;
        forecastBasis = "Ritmo SOC observado · carga doméstica actual";
      }
    }
    let publicObservedRate = null;
    if (countdownEligible && publicSession && socIsFresh && usableLivePower !== null &&
        typeof socRate === "number" && socRate > 0 && socRate <= (current?.charging_type === "dc" ? 1200 : 100)) {
      const rateAt = Date.parse(sourceTimestamp(e.soc_rate) || "");
      if (Number.isFinite(rateAt) && nowMs-rateAt >= 0 && nowMs-rateAt <= 180000 && rateAt >= Date.parse(current.public_curve_segment_started_at || current.started_at || "")) {
        publicObservedRate = socRate;
        countdownMinutes = (targetSoc-forecastSoc)/publicObservedRate*60;
        forecastBasis = "Ritmo SOC observado · carga actual";
      }
    }
    // DC charging is not constant power. Use SOC bands observed in at least
    // two independent public DC sessions. Uncovered bands retain the explicitly
    // labelled constant-power approximation, never an invented taper curve.
    if (countdownEligible && publicSession && current?.charging_type === "dc" && socIsFresh && usableLivePower !== null) {
      const dc = chargeTrackDcForecast(historyRows, forecastSoc, targetSoc, countdownMinutes);
      if (dc !== null) {
        countdownMinutes = dc.minutes;
        forecastBasis = "Curva DC histórica · " + Math.round(dc.coverage*100) + "% del recorrido observado" + (dc.coverage < 0.999 ? " · resto a ritmo actual" : "") + " · adaptada al ritmo actual";
      } else if (countdownMinutes !== null) {
        forecastBasis = (publicObservedRate !== null ? "Ritmo SOC actual constante" : "Potencia actual constante") + " · puede variar al subir el SOC";
      }
    }
    if (countdownMinutes !== null && forecastBasis === null && charging && !publicSession) {
      if (powerSourceMode === "manual") forecastBasis = "Potencia manual";
      else if (recentAveragePowerKw !== null) forecastBasis = "Potencia media reciente";
      else if (usableLivePower !== null) {
        const powerAt = Date.parse(sourceTimestamp(e.power) || "");
        forecastBasis = Number.isFinite(powerAt) && nowMs-powerAt <= 180000 && nowMs>=powerAt ? "Potencia actual" : "Última potencia conocida · estimación";
      } else forecastBasis = learnedAveragePowerKw !== null ? "Potencia habitual · respaldo" : "Potencia manual · respaldo";
    }
    const forecastAvailable = countdownEligible && Number.isFinite(countdownMinutes) && countdownMinutes >= 0;
    const countdownLabel = forecastAvailable
      ? `${progressSocIsEstimated ? "Progreso estimado por energía · " : ""}⏱ ${this._duration(countdownMinutes)} restantes${progressSocIsEstimated ? " · SOC estimado" : (!charging ? " · Potencia habitual" : "")}${forecastUsesOldValues ? " · Estimación con últimas lecturas" : ""}${forecastBasis ? " · " + forecastBasis : ""}`
      : current && !charging ? "En pausa"
        : validTargetSoc && progressSoc !== null && progressSoc >= targetSoc ? (socIsFresh && targetConfirmed ? "Objetivo alcanzado" : "Objetivo según última lectura · pendiente de confirmar")
          : charging ? "Calculando tiempo restante…"
            : canForecastWhileIdle && validTargetSoc && progressSoc !== null && targetSoc > progressSoc && !learnedAveragePowerKw ? "Pendiente de aprender potencia"
              : "";

    // Preserve the decoded image node across telemetry refreshes to prevent flicker.
    const previousVehicleImage = typeof this.shadowRoot.querySelector === "function"
      ? this.shadowRoot.querySelector(".vehicle-image.custom") : null;
    const previousVehicleImageSrc = previousVehicleImage?.getAttribute?.("src") || previousVehicleImage?.src || null;
    // Keep the active animated scene node alive across Home Assistant telemetry
    // refreshes. Recreating an animated GIF <img> restarts its timeline on every
    // hass update, which looks like stutter or a frozen animation on real devices.
    const previousStateSceneImage = typeof this.shadowRoot.querySelector === "function"
      ? this.shadowRoot.querySelector(".state-scene-image") : null;
    const previousStateSceneImageSrc = previousStateSceneImage?.getAttribute?.("src") || previousStateSceneImage?.src || null;
    const previousCurvePick = this._curvePicked;
    const previousBarPick = this._barPicked;
    const readingPosition = this._captureReadingPosition();
    this._renderListeners?.abort();
    this._renderListeners = typeof AbortController === "function" ? new AbortController() : null;
    this._applyCardMarkup(`
      <style>
        :host { display:block; color:var(--primary-text-color); }
        ha-card { overflow:hidden; border-radius:var(--ha-card-border-radius, 22px); }
        .wrap { padding:20px; background:var(--ha-card-background,var(--card-background-color)); color:var(--primary-text-color); }
        .wrap[data-theme="dark"] { --primary-text-color:#f5f5f7; --secondary-text-color:#a1a1a6; --card-background-color:#1c1c1e; --secondary-background-color:#2c2c2e; --divider-color:#3a3a3c; --primary-color:#0a84ff; --success-color:#30d158; --warning-color:#ff9f0a; --ha-card-background:#1c1c1e; color-scheme:dark; }
        .wrap[data-theme="light"] { --primary-text-color:#1d1d1f; --secondary-text-color:#6e6e73; --card-background-color:#ffffff; --secondary-background-color:#f5f5f7; --divider-color:#d2d2d7; --primary-color:#007aff; --success-color:#28a745; --warning-color:#c77c00; --ha-card-background:#ffffff; color-scheme:light; }
        .top { display:flex; align-items:flex-start; justify-content:space-between; gap:12px; }
        .eyebrow { color:var(--secondary-text-color); font-size:11px; font-weight:700; letter-spacing:.13em; text-transform:uppercase; }
        h2 { margin:5px 0 0; font-size:clamp(22px,4vw,30px); font-weight:700; letter-spacing:-.04em; }
        .vehicle-subtitle{margin-top:3px;color:var(--secondary-text-color);font-size:13px}
        .range-chart-heading{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:8px}.range-current{display:flex;flex-direction:column;gap:2px}.range-current strong{font-size:clamp(20px,4vw,27px);line-height:1.05;letter-spacing:-.04em;color:#2196F3;font-variant-numeric:tabular-nums}.range-current small{font-size:10px;color:var(--secondary-text-color)}
        .status { display:inline-flex; align-items:center; gap:7px; border-radius:30px; padding:7px 11px; background:var(--secondary-background-color); color:var(--secondary-text-color); font-size:12px; white-space:nowrap; }
        .dot { width:7px; height:7px; border-radius:50%; background:var(--success-color,#43a66b); }
        .status.active .dot { background:#30d158; box-shadow:0 0 0 3px color-mix(in srgb,#30d158 18%,transparent),0 0 10px color-mix(in srgb,#30d158 70%,transparent); animation:ct-status-charge-pulse 1.15s ease-in-out infinite; }
        @keyframes ct-status-charge-pulse { 0%,100% { opacity:.48; box-shadow:0 0 0 2px color-mix(in srgb,#30d158 12%,transparent),0 0 5px color-mix(in srgb,#30d158 48%,transparent); } 50% { opacity:1; box-shadow:0 0 0 5px color-mix(in srgb,#30d158 22%,transparent),0 0 13px color-mix(in srgb,#30d158 88%,transparent); } }
        .status.warn .dot { background:var(--warning-color,#d69b32); }
.status.idle .dot{background:#8b929b}.status.connected .dot{background:#3b9cff}.status.pending .dot,.status.stopped .dot,.status.pause .dot{background:#e5a23b}.status.completed .dot{background:#3b9cff}.status.disconnected .dot{background:#8b929b}
        .vehicle-visual{margin-top:0;min-width:0;container-type:inline-size}
        .vehicle-stage{position:relative;display:block;min-width:0;width:100%;height:var(--ct-stage-height,clamp(154px,38cqi,250px));overflow:hidden;isolation:isolate;transform:scale(var(--ct-stage-zoom,1));transform-origin:top center;margin-bottom:var(--ct-stage-bottom-gap,0px);background:var(--card-background-color,transparent)}
        .state-scene-image{position:relative;z-index:0;display:block;width:100%;height:100%;object-fit:contain;object-position:center}
        /* The completed animation has a taller transparent canvas (724×362,
           visible union y=55..320). Fit the animated content inside the same
           stage without stretching/cropping characters or changing source frames. */
        .vehicle-stage.state-completed .state-scene-image{position:absolute;width:100%;max-width:calc(var(--ct-stage-height,clamp(154px,38cqi,250px))*2.7);height:auto;left:50%;top:50%;transform:translate(-50%,-51.8%)}
        /* Ambient state lighting belongs to the scene surface, never to the wallbox geometry. */
        .vehicle-stage::before,.vehicle-stage::after{content:"";position:absolute;inset:0;z-index:1;pointer-events:none;opacity:0;transition:opacity .7s cubic-bezier(.2,.8,.2,1);mix-blend-mode:screen}
        .vehicle-stage::before{background:radial-gradient(ellipse at 76% 48%,var(--ct-ambient-color) 0%,color-mix(in srgb,var(--ct-ambient-color) 24%,transparent) 28%,transparent 68%)}
        .vehicle-stage::after{background:linear-gradient(112deg,transparent 20%,color-mix(in srgb,var(--ct-ambient-color) 18%,transparent) 48%,transparent 76%);transform:translateX(-65%);opacity:0}
        .state-connected{--ct-ambient-color:#3b9cff}.state-pending_finalization{--ct-ambient-color:#ff9f0a}
        .state-error{--ct-ambient-color:#ff334f}
        .state-completed{--ct-ambient-color:#168cff}
        .state-charging{--ct-ambient-color:#30d158}
        .state-connected::before{opacity:.10;animation:ct-ambient-breathe 4.8s ease-in-out infinite}.state-pending_finalization::before{opacity:.14;animation:ct-ambient-breathe 4.2s ease-in-out infinite}
        .state-error::before{opacity:.22;animation:ct-ambient-alert 2.2s ease-in-out infinite}
        .state-completed::before{opacity:.16;animation:ct-ambient-complete 5s ease-in-out infinite}
        .state-charging::before{opacity:.12;animation:ct-ambient-charge 3.8s ease-in-out infinite}
        .state-charging::after{opacity:.08;animation:ct-ambient-sweep 6.5s cubic-bezier(.45,0,.35,1) infinite}
        
        @keyframes ct-ambient-breathe{0%,100%{opacity:.12}50%{opacity:.23}}
        @keyframes ct-ambient-alert{0%,100%{opacity:.12}50%{opacity:.28}}
        @keyframes ct-ambient-complete{0%,100%{opacity:.12}50%{opacity:.2}}
        @keyframes ct-ambient-charge{0%,100%{opacity:.18}50%{opacity:.34}}
        @keyframes ct-ambient-sweep{0%{transform:translateX(-65%);opacity:0}18%{opacity:.22}78%{opacity:.22}100%{transform:translateX(65%);opacity:0}}
        .charger-caption{position:absolute;left:2%;right:2%;bottom:4px;z-index:3;color:var(--secondary-text-color);font-size:10px;font-weight:600;line-height:1.3;text-align:center;text-shadow:0 1px 3px var(--card-background-color)}
        .state-charging .charger-caption{color:var(--success-color,#30a854)}
        .state-pending_finalization .charger-caption{color:#d98200}.state-connected .charger-caption{color:#3b9cff}
        .state-error .charger-caption{color:#ff334f}.state-completed .charger-caption{color:var(--primary-color,#168cff)}
        @media(prefers-reduced-motion:reduce){.status.active .dot{animation:none!important;opacity:1;box-shadow:0 0 0 3px color-mix(in srgb,#30d158 18%,transparent)}.state-charging .scene-energy-pulse{animation:none!important;opacity:1}.vehicle-stage::before,.vehicle-stage::after{animation:none!important;transition:none!important}.state-connected::before,.state-pending_finalization::before{opacity:.16}.state-error::before{opacity:.2}.state-completed::before{opacity:.14}.state-charging::before{opacity:.22}.state-charging::after{opacity:.12;transform:none}}
        .vehicle-telemetry{display:flex;justify-content:flex-end;gap:18px;margin:10px 4px 0;color:var(--secondary-text-color);font-size:11px}
        .vehicle-telemetry span{display:flex;gap:6px;align-items:baseline}.vehicle-telemetry small{font-size:10px}.vehicle-telemetry b{color:var(--primary-text-color);font-weight:650;font-variant-numeric:tabular-nums}
        .mode-compact .metrics .metric:nth-child(n+5),.mode-compact .dates{display:none}.mode-balanced .metrics .metric:nth-child(n+5){display:none}
        .live-hero { display:grid; grid-template-columns:minmax(0,1fr) 1px minmax(0,1fr); gap:18px; align-items:center; margin-top:16px; padding:20px; border-radius:22px; background:linear-gradient(135deg,color-mix(in srgb,var(--primary-color) 10%,var(--card-background-color)),var(--secondary-background-color) 72%); border:1px solid color-mix(in srgb,var(--primary-color) 12%,transparent); }
        .live-hero.with-range{grid-template-columns:minmax(0,1fr) 1px minmax(0,1fr) 1px minmax(0,1fr);gap:12px}
        .live-range-column{min-width:0}.live-range-column .odo-reading{font-size:clamp(20px,4vw,29px)}
        @media(max-width:520px){.range-summary{grid-template-columns:repeat(4,minmax(0,1fr));gap:9px 6px;padding:9px 7px}.range-summary-item{gap:4px}.range-summary-item i{width:6px;height:6px}.range-summary-item strong{font-size:13px}.live-hero.with-range{gap:8px;padding:12px}.live-hero.with-range .odo-reading{font-size:19px}.live-hero.with-range .live-label{font-size:8px}.live-hero.with-range .live-foot{font-size:9px}}
        .live-battery,.live-odometer { min-width:0; }
         .target-soc{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:8px;padding-top:8px;border-top:1px solid color-mix(in srgb,var(--divider-color) 75%,transparent)}
         .target-soc span{font-size:10px;font-weight:700;letter-spacing:.08em;color:var(--secondary-text-color)}
         .target-soc strong{font-size:15px;font-weight:750;color:var(--primary-color);font-variant-numeric:tabular-nums}
        .live-label { color:var(--secondary-text-color); font-size:10px; font-weight:750; letter-spacing:.14em; }
        .live-reading { margin-top:5px; font-size:clamp(34px,7vw,48px); line-height:1.05; font-weight:760; letter-spacing:-.065em; font-variant-numeric:tabular-nums; }
        .live-reading small { margin-left:3px; font-size:.48em; font-weight:650; letter-spacing:-.02em; }
        .battery-track { height:7px; margin-top:13px; overflow:hidden; border-radius:10px; background:color-mix(in srgb,var(--primary-text-color) 12%,transparent); }
        .battery-track span { display:block; height:100%; border-radius:inherit; background:var(--success-color,var(--primary-color)); transition:width .55s cubic-bezier(.2,.8,.2,1); }
        .live-divider { width:1px; height:62px; background:var(--divider-color); }
        .odo-reading { margin-top:9px; overflow-wrap:anywhere; font-size:clamp(22px,5vw,31px); line-height:1.12; font-weight:730; letter-spacing:-.055em; font-variant-numeric:tabular-nums; }
        .odo-reading small { font-size:13px; color:var(--secondary-text-color); font-weight:600; letter-spacing:0; }
        .live-foot { margin-top:9px; color:var(--secondary-text-color); font-size:10px; line-height:1.35; }
        .live-range { margin-top:8px; color:var(--secondary-text-color); font-size:11px; }
        .telemetry-freshness { display:flex; align-items:center; gap:6px; margin-top:9px; color:var(--secondary-text-color); font-size:10px; }
        .telemetry-freshness i { width:6px; height:6px; border-radius:50%; background:var(--success-color); }
        .telemetry-freshness.stale i { background:var(--warning-color); }
        .telemetry-freshness.missing i { background:var(--secondary-text-color); }
        .latest,.chart-card { border:1px solid color-mix(in srgb,var(--divider-color) 65%,transparent); }
        .section-title { font-size:11px; letter-spacing:.1em; text-transform:uppercase; font-weight:750; color:var(--secondary-text-color); }
        .history-head { margin-top:22px; padding-top:16px; border-top:1px solid var(--divider-color); }
        .latest { margin-top:20px; padding:18px; border-radius:20px; background:var(--secondary-background-color); }
        .charts { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; margin-top:18px; }
        .range-history-chart{grid-column:1/-1;margin-top:14px}.range-chart-heading{margin-bottom:7px}.range-summary{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin:2px 0 10px;padding:9px 10px;border-radius:12px;background:color-mix(in srgb,var(--card-background-color) 55%,transparent)}.range-summary-item{display:flex;align-items:center;gap:6px;min-width:0}.range-summary-item i{width:7px;height:7px;flex:none;border-radius:50%}.range-summary-item strong{min-width:0;font-size:16px;line-height:1.15;font-weight:750;font-variant-numeric:tabular-nums;white-space:nowrap}.range-summary-item strong small{font-size:9px;color:var(--secondary-text-color);font-weight:500}.consumption-summary{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.consumption-summary-item{display:flex;align-items:center;gap:7px;min-width:0;padding:8px 9px;border-radius:10px;background:var(--card-background-color)}.consumption-summary-item i{width:8px;height:8px;flex:none;border-radius:50%}.consumption-summary-item strong{min-width:0;font-size:clamp(13px,3.8vw,16px);line-height:1.2;font-weight:750;font-variant-numeric:tabular-nums;white-space:normal;overflow-wrap:anywhere}.consumption-summary-item strong small{display:block;margin-top:3px;font-size:10px;color:var(--secondary-text-color);font-weight:500}.consumption-summary-item:last-child:nth-child(odd){grid-column:1/-1}.range-chart-scroll{position:relative;width:100%;overflow-x:auto;touch-action:pan-y}.range-chart-scroll svg{display:block;width:100%;min-width:320px;height:auto}.range-chart-legend{display:flex;flex-wrap:wrap;gap:12px;margin-top:8px;font-size:11px}.range-chart-legend span{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}.consumption-history-chart .range-chart-legend{flex-wrap:nowrap;justify-content:space-between;gap:6px;font-size:clamp(8px,1.35vw,10px)}.consumption-history-chart .range-chart-legend span{gap:4px}.consumption-history-chart .range-chart-legend i{width:7px;height:7px;flex:none}.range-chart-legend i{display:inline-block;width:8px;height:8px;border-radius:50%}.range-chart-legend .charge-marker{width:2px;height:11px;border-radius:0;background:var(--warning-color)}.range-history-chart,.consumption-history-chart{position:relative}.range-chart-scroll svg{cursor:crosshair}.range-chart-tooltip{box-sizing:border-box;position:absolute;z-index:5;display:none;min-width:145px;max-width:min(280px,90%);padding:9px 11px;border:1px solid var(--divider-color);border-radius:11px;background:var(--card-background-color);box-shadow:0 5px 18px rgba(0,0,0,.16);font-size:11px;line-height:1.45;pointer-events:none}.range-chart-tooltip.visible{display:block}.range-chart-tooltip strong{display:block;margin-bottom:5px;font-size:11px}.range-tooltip-row{display:flex;justify-content:space-between;gap:8px;align-items:start}.range-tooltip-row b{flex:none;white-space:nowrap}.range-tooltip-name{display:flex;align-items:baseline;gap:5px;min-width:0;overflow-wrap:anywhere}.range-tooltip-dot{width:7px;height:7px;border-radius:50%;flex:none}.chart-info{display:block;margin-top:8px;min-width:0}.chart-info>summary{list-style:none;display:flex;margin-inline:auto;align-items:center;justify-content:center;width:25px;height:25px;box-sizing:border-box;border:1px solid var(--divider-color);border-radius:50%;color:var(--secondary-text-color);font-size:13px;font-weight:700;line-height:1;cursor:pointer;user-select:none;transition:background .18s ease,color .18s ease,border-color .18s ease}.chart-info>summary::-webkit-details-marker{display:none}.chart-info>summary:hover,.chart-info[open]>summary{background:var(--secondary-background-color);color:var(--primary-text-color);border-color:var(--primary-color)}.chart-info-popup{margin-top:7px;width:100%;box-sizing:border-box;padding:10px 12px;border:1px solid var(--divider-color);border-radius:11px;background:var(--card-background-color);color:var(--secondary-text-color);font-size:11px;line-height:1.5;text-align:left;overflow-wrap:anywhere}.chart-info-popup p{margin:5px 0}.chart-info-popup b{color:var(--primary-text-color);font-weight:650}
        .chart-card { min-width:0; padding:14px; border-radius:17px; background:var(--secondary-background-color); }
        .chart-title { display:flex; justify-content:space-between; gap:8px; align-items:baseline; font-size:12px; font-weight:700; }
        .chart-subtitle { color:var(--secondary-text-color); font-size:10px; font-weight:400; }
        .chart-plot{display:grid;grid-template-columns:34px minmax(0,1fr);gap:5px;margin-top:12px;align-items:stretch}.chart-y-axis{height:94px;display:flex;flex-direction:column;justify-content:space-between;text-align:right;color:var(--secondary-text-color);font-size:9px;font-variant-numeric:tabular-nums;padding:0 0 16px}.bars { position:relative; display:flex; align-items:flex-end; gap:6px; height:94px; margin:0; padding:0 2px; border-bottom:1px solid var(--divider-color); }
        .chart-trendline{position:absolute;inset:0;width:100%;height:100%;overflow:visible;pointer-events:none;z-index:3}.chart-trendline line{stroke:var(--trendline-color,#0a84ff);stroke-width:2.8;stroke-dasharray:5 3;stroke-linecap:round;opacity:1;vector-effect:non-scaling-stroke}
        .bar-wrap { flex:1; min-width:0;cursor:pointer;touch-action:pan-y; height:100%; display:flex; flex-direction:column; justify-content:flex-end; align-items:center; gap:5px; }
        .bar { width:min(100%,22px); min-height:3px; border-radius:6px 6px 2px 2px; background:var(--primary-color); opacity:.82; }
        .bars[data-bar-chart]{touch-action:pan-y}
        .bar-wrap:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px;border-radius:4px}
        .bar-wrap[data-selected="true"] .bar{outline:2px solid var(--primary-text-color);outline-offset:1px;opacity:1!important}
        .bar-chart-tooltip{position:absolute;z-index:5;pointer-events:none;top:0;left:0;box-sizing:border-box;max-width:100%;width:max-content;padding:7px 9px;border-radius:8px;border:1px solid var(--divider-color,#aaa);background:var(--card-background-color);color:var(--primary-text-color);box-shadow:0 2px 9px #0003;font-size:11px;line-height:1.35;overflow-wrap:anywhere;white-space:normal}
        .bar-chart-tooltip[hidden]{display:none}.bar-chart-tooltip strong,.bar-chart-tooltip span{display:block}.bar-chart-tooltip span{color:var(--secondary-text-color)}
        .bar.cost { background:var(--success-color,var(--primary-color)); }
        .bar-label { max-width:100%; overflow:hidden; color:var(--secondary-text-color); font-size:9px; white-space:nowrap; text-overflow:ellipsis; }
        .chart-empty { display:flex; align-items:center; justify-content:center; height:94px; color:var(--secondary-text-color); font-size:12px; text-align:center; }
        .chart-legend { margin-top:8px; color:var(--secondary-text-color); font-size:10px; }
        
        .section-title { font-size:12px; color:var(--secondary-text-color); font-weight:650; letter-spacing:.04em; text-transform:uppercase; }
        .rings { display:flex; justify-content:space-around; align-items:center; gap:10px; padding:18px 0 14px; transition:all .25s ease; }
        .rings.rings-live .ring{width:104px;height:104px}.rings.rings-live .ring span{font-size:25px}.rings.rings-compact .ring{width:58px;height:58px}.rings.rings-compact .ring:before{inset:5px}.rings.rings-compact .ring span{font-size:16px}.rings.rings-compact{padding:7px 0 4px;gap:8px}.rings.rings-compact .soc{gap:4px}.rings.rings-compact .soc-label{font-size:10px}
        @media(max-width:380px){.rings.rings-live .ring{width:88px;height:88px}.rings.rings-live .ring span{font-size:22px}}
        .soc { display:flex; flex-direction:column; align-items:center; gap:8px; min-width:85px; }
        .ring { width:82px; height:82px; border-radius:50%; display:grid; place-items:center; background:conic-gradient(var(--primary-color) calc(var(--pct)*1%),var(--divider-color) 0); position:relative; }
        .ring:before { content:""; position:absolute; inset:6px; border-radius:50%; background:var(--secondary-background-color); }
        .ring span { z-index:1; font-size:21px; font-weight:700; letter-spacing:-.04em; }
        .soc-label { font-size:12px; color:var(--secondary-text-color); }
        .metrics { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:9px; }
        .metric { min-width:0; padding:12px 10px; border-radius:13px; background:var(--card-background-color); }
        .metric strong { display:block; font-size:19px; font-weight:680; letter-spacing:-.04em; overflow-wrap:anywhere; }
        .metric span { display:block; margin-top:4px; color:var(--secondary-text-color); font-size:11px; }
        .dates { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-top:14px; }
        .date { font-size:12px; color:var(--secondary-text-color); line-height:1.5; }
        .date b { display:block; color:var(--primary-text-color); font-weight:550; }
        .history-head { display:flex; justify-content:space-between; align-items:center; margin:22px 0 10px; }
        .history-head h3 { margin:0; font-size:15px; font-weight:650; }
        .count { color:var(--secondary-text-color); font-size:12px; }
        .row { display:grid; grid-template-columns:minmax(0,1.4fr) minmax(0,.8fr) minmax(0,.8fr); gap:8px; align-items:center; padding:12px 2px; border-top:1px solid var(--divider-color); }
        .row-date { font-size:13px; font-weight:600; }
        .row-sub { margin-top:3px; font-size:11px; color:var(--secondary-text-color); }
        .row-value { text-align:right; font-size:13px; font-weight:600; white-space:nowrap; }
        .row-value small { display:block; margin-top:3px; color:var(--secondary-text-color); font-size:10px; font-weight:400; }
        .empty { padding:18px 4px; color:var(--secondary-text-color); font-size:13px; }
        .diagnostic { margin-top:13px; color:var(--secondary-text-color); font-size:11px; line-height:1.4; }
        @media(max-width:520px) { .charts{grid-template-columns:1fr;gap:9px}.chart-card{padding:12px}.bars{height:78px}.live-hero{gap:12px;padding:16px}.live-reading{font-size:36px}.odo-reading{font-size:23px} }
        @media(max-width:420px) { .row{grid-template-columns:minmax(0,1fr);gap:8px}.row-stats{justify-content:space-between}.row-value{text-align:left}.row-energy{grid-column:1}.wrap{padding:15px}.ring{width:72px;height:72px}.ring span{font-size:19px}.metric{padding:10px 8px}.metric strong{font-size:17px}.row{grid-template-columns:minmax(0,1.2fr) minmax(0,.8fr) minmax(0,.8fr)}.live-hero{padding:14px;gap:10px}.live-reading{font-size:31px}.odo-reading{font-size:20px}.live-label{font-size:9px} }
        .latest { margin-top:20px; padding:18px; border:1px solid color-mix(in srgb,var(--divider-color) 65%,transparent); border-radius:22px; background:linear-gradient(155deg,var(--secondary-background-color),color-mix(in srgb,var(--card-background-color) 78%,var(--secondary-background-color))); }
        .latest-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}.latest-heading .section-title{margin-bottom:5px}.session-state{font-size:10px;font-weight:700;letter-spacing:.04em;padding:5px 9px;border-radius:20px;background:color-mix(in srgb,var(--success-color) 13%,var(--card-background-color));color:var(--success-color)}.session-state.paused{background:color-mix(in srgb,var(--warning-color) 13%,var(--card-background-color));color:var(--warning-color)}
        .session-energy{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:15px 0 4px}.session-energy-reading{display:grid;gap:5px;min-width:0}.session-energy-reading strong{font-size:clamp(25px,5.8vw,38px);line-height:1;font-weight:760;letter-spacing:-.06em;font-variant-numeric:tabular-nums;white-space:nowrap}.session-energy-reading strong small{font-size:13px;letter-spacing:0;color:var(--secondary-text-color)}.session-energy-reading span{font-size:10px;color:var(--secondary-text-color);text-align:left}.session-power-reading{padding-left:12px;border-left:1px solid var(--divider-color)}
        .soc-progress-wrap{margin:12px 0 16px}.soc-progress-line{display:flex;align-items:center;gap:10px}.soc-progress{position:relative;flex:1;min-width:0;height:9px;border-radius:20px;overflow:hidden;background:var(--divider-color);margin:0}.soc-progress-fill{display:block;height:100%;border-radius:inherit;background:linear-gradient(90deg,var(--primary-color),var(--success-color));transition:width .5s ease}.soc-progress-target{flex:none;color:var(--primary-text-color);font-size:12px;font-weight:750;font-variant-numeric:tabular-nums}.soc-progress-label{margin-top:6px;color:var(--secondary-text-color);font-size:10px;font-variant-numeric:tabular-nums}.soc-progress-label.live-countdown{display:flex;justify-content:flex-end;color:var(--success-color);font-weight:700;font-size:11px}
        .session-footnote{margin-top:10px;font-size:10px;color:var(--secondary-text-color);line-height:1.4}
        .forecast-panel .latest-heading{margin-bottom:20px}.forecast-target{display:grid;gap:14px}.forecast-soc-row{display:flex;justify-content:space-between;align-items:flex-end;gap:16px}.forecast-soc-row>div{display:grid;gap:5px}.forecast-soc-row strong{font-size:clamp(28px,6vw,38px);font-weight:760;letter-spacing:-.05em;font-variant-numeric:tabular-nums}.forecast-target-value{text-align:right}.forecast-target-value strong{color:var(--success-color)}.forecast-caption{font-size:10px;font-weight:750;letter-spacing:.1em;color:var(--secondary-text-color)}.forecast-time{display:grid;gap:7px;padding-top:16px;border-top:1px solid var(--divider-color)}.forecast-time>strong{font-size:clamp(30px,7vw,42px);line-height:1.1;letter-spacing:-.05em;font-variant-numeric:tabular-nums}.forecast-time .soc-progress-label{font-size:12px;line-height:1.45}.forecast-power{font-size:11px;color:var(--secondary-text-color);font-variant-numeric:tabular-nums}.forecast-power strong{color:var(--primary-text-color);font-weight:700}
        .history-head{display:flex;justify-content:space-between;align-items:center;margin:24px 0 12px;padding-top:17px;border-top:1px solid var(--divider-color)}.history-head h3{margin:0;font-size:15px;font-weight:700}.count{font-size:11px;color:var(--secondary-text-color);padding:4px 8px;border-radius:20px;background:var(--secondary-background-color)}
        .history-summary{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;align-items:end;padding:14px 12px;margin:0 0 12px;border:1px solid color-mix(in srgb,var(--divider-color) 65%,transparent);border-radius:17px;background:var(--secondary-background-color)}
        .history-summary-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
        .history-summary-stats span{display:block;color:var(--secondary-text-color);font-size:10px;line-height:1.3}
        .history-summary-stats strong{display:block;margin-top:5px;font-size:clamp(12px,2.2vw,17px);font-weight:700;overflow-wrap:anywhere}
        
        
        .row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px 14px;align-items:center;padding:13px 14px;margin:8px 0;border:1px solid color-mix(in srgb,var(--divider-color) 65%,transparent);border-radius:15px;background:var(--secondary-background-color)}
        .row-main{min-width:0}.row-date{font-size:12px;font-weight:700}.row-sub{margin-top:4px;font-size:10px;color:var(--secondary-text-color)}
        .session-location-control{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-top:8px;font-size:10px;color:var(--secondary-text-color)}.session-location-select,.session-charging-type-select{max-width:145px;padding:5px 8px;border:1px solid var(--divider-color);border-radius:8px;background:var(--card-background-color);color:var(--primary-text-color);font:inherit}.public-cost-control{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-top:8px;font-size:10px;color:var(--secondary-text-color)}.public-cost-input,.public-receipt-input{width:88px;padding:6px 8px;border:1px solid var(--divider-color);border-radius:8px;background:var(--card-background-color);color:var(--primary-text-color);font:inherit}.public-cost-save,.public-receipt-save{padding:6px 10px;border:0;border-radius:8px;background:var(--primary-color);color:var(--text-primary-color);font:inherit;font-weight:650;cursor:pointer}.public-cost-save:disabled,.public-receipt-save:disabled{opacity:.55;cursor:default}.public-receipt-saved{font-weight:700;color:var(--primary-text-color);white-space:nowrap}.public-cost-note{flex-basis:100%;font-size:9px;opacity:.8}.row-stats{display:flex;gap:14px;justify-content:flex-end}.row-value{text-align:right;font-size:13px;font-weight:700;white-space:nowrap}.row-value small{display:block;margin-top:3px;color:var(--secondary-text-color);font-size:9px;font-weight:500}.row-energy{grid-column:1/-1;height:3px;border-radius:5px;background:var(--divider-color);overflow:hidden}.row-energy span{display:block;height:100%;background:var(--primary-color);border-radius:inherit}.cost-partial{color:var(--warning-color)!important}.history-empty{padding:24px 16px;text-align:center;border:1px dashed var(--divider-color);border-radius:15px;color:var(--secondary-text-color);font-size:12px;line-height:1.5}
        .chart-card{border-radius:19px;background:linear-gradient(155deg,var(--secondary-background-color),color-mix(in srgb,var(--card-background-color) 84%,var(--secondary-background-color)));box-shadow:inset 0 1px color-mix(in srgb,var(--primary-text-color) 4%,transparent)}
        .chart-title{font-size:12px;font-weight:750;letter-spacing:-.01em}.chart-subtitle{font-size:10px;color:var(--secondary-text-color)}
        .bars{height:94px;gap:8px;border-bottom:1px solid var(--divider-color);padding:0 4px;background:repeating-linear-gradient(to bottom,transparent 0,transparent 30px,color-mix(in srgb,var(--divider-color) 45%,transparent) 31px)}
        .bar{width:min(100%,24px);border-radius:7px 7px 3px 3px;background:linear-gradient(180deg,var(--primary-color),color-mix(in srgb,var(--primary-color) 58%,var(--secondary-background-color)));box-shadow:0 2px 8px color-mix(in srgb,var(--primary-color) 15%,transparent)}
        .bar.cost{background:linear-gradient(180deg,var(--success-color),color-mix(in srgb,var(--success-color) 55%,var(--secondary-background-color)))}
        .chart-legend{padding-top:8px;border-top:1px solid var(--divider-color);line-height:1.4}
        .latest{margin-top:12px}
        .battery-health{margin-top:14px;padding:14px;border:1px solid color-mix(in srgb,var(--primary-color) 20%,var(--divider-color));border-radius:17px;background:linear-gradient(145deg,var(--secondary-background-color),color-mix(in srgb,var(--card-background-color) 88%,var(--secondary-background-color)))}
        .battery-health-head{display:flex;align-items:center;justify-content:space-between;gap:8px}.battery-health-head strong{font-size:13px}.battery-health-state{font-size:10px;color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.04em}
        .battery-health-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:12px}.battery-health-item{min-width:0;padding:10px;border-radius:12px;background:var(--card-background-color)}.battery-health-item strong{display:block;font-size:clamp(15px,2.2vw,21px);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.battery-health-item span{display:block;margin-top:4px;font-size:9px;color:var(--secondary-text-color);line-height:1.3}.battery-health-note{margin-top:9px;font-size:10px;line-height:1.45;color:var(--secondary-text-color)}
        .charging-curve-chart{margin-top:14px;padding:15px;border-radius:18px;background:var(--card-background-color)}
        .curve-series-list{display:grid;gap:12px;margin-top:12px}
        .curve-series{display:grid;grid-template-columns:88px minmax(0,1fr) 76px;align-items:center;gap:9px;min-width:0}
        .curve-series-label{display:flex;flex-direction:column;gap:2px;font-size:11px;color:var(--secondary-text-color);font-weight:650}.curve-series-range{font-size:9px;font-weight:500;opacity:.8}
        .curve-series svg{display:block;width:100%;height:42px;overflow:visible}
        .curve-series path{fill:none;stroke:var(--curve-color);stroke-width:1.35;stroke-linecap:round;stroke-linejoin:round;vector-effect:non-scaling-stroke}
        .curve-series .curve-gap{stroke-dasharray:3 2;stroke-width:1.1;opacity:.8;vector-effect:non-scaling-stroke}
        .curve-series .curve-point{stroke:var(--card-background-color);stroke-width:.4;vector-effect:non-scaling-stroke}
        .curve-gap-note{margin-top:8px;color:var(--secondary-text-color);font-size:10px;line-height:1.35}

        .curve-series-value{text-align:right;font-size:12px;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
        .curve-axis{display:flex;justify-content:space-between;margin:5px 85px 0 97px;color:var(--secondary-text-color);font-size:9px}
        @media(max-width:520px){.curve-series{grid-template-columns:68px minmax(0,1fr) 65px;gap:6px}.curve-axis{margin-left:74px;margin-right:71px}}
        .charge-rate-strip{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0 2px}
        .charge-rate-item{display:flex;align-items:baseline;gap:6px;padding:8px 11px;border-radius:12px;background:var(--card-background-color);border:1px solid color-mix(in srgb,var(--divider-color) 65%,transparent);font-variant-numeric:tabular-nums}
        .charge-rate-item strong{font-size:15px;font-weight:750;color:var(--primary-color)}
        .charge-rate-item span{font-size:10px;color:var(--secondary-text-color);font-weight:650}
        .analytics-table{display:grid;gap:0;margin-top:8px}.analytics-row{display:grid;grid-template-columns:1.05fr .65fr .9fr 1.15fr;gap:8px;padding:8px 0;border-bottom:1px solid var(--divider-color);font-size:11px;align-items:center}.analytics-row.costs{grid-template-columns:.8fr .5fr .75fr .9fr .9fr}.analytics-row span:last-child{text-align:right}.analytics-header{font-size:9px;color:var(--secondary-text-color);font-weight:700;text-transform:uppercase}.analytics-row:not(.analytics-header) span{overflow-wrap:anywhere}.analytics-row.compare{grid-template-columns:1fr .8fr .8fr .8fr .65fr .65fr}.analytics-row.compare span:last-child small{display:block;margin-top:2px;font-size:8px;line-height:1.2;color:var(--secondary-text-color);font-weight:500}@media(max-width:520px){.analytics-row{grid-template-columns:.9fr .55fr .85fr 1.1fr;font-size:10px;gap:5px}.analytics-row.costs{grid-template-columns:.75fr .45fr .65fr .8fr .8fr;font-size:9px;gap:4px}}\n        .history-head{display:flex;justify-content:space-between;align-items:center;margin:24px 0 12px;padding-top:17px;border-top:1px solid var(--divider-color)}.history-head h3{margin:0;font-size:15px;font-weight:700}.count{font-size:11px;color:var(--secondary-text-color);padding:4px 8px;border-radius:20px;background:var(--secondary-background-color)}
        .vampire-drain{margin-top:14px;padding:14px;border:1px solid color-mix(in srgb,#d97706 24%,var(--divider-color));border-radius:17px;background:linear-gradient(145deg,var(--secondary-background-color),color-mix(in srgb,#d97706 4%,var(--card-background-color)));min-width:0}
        .vampire-drain.is-ok{border-color:color-mix(in srgb,#16a34a 38%,var(--divider-color));background:linear-gradient(145deg,var(--secondary-background-color),color-mix(in srgb,#16a34a 7%,var(--card-background-color)))}.vampire-drain.is-ok .vampire-drain-state{color:#16a34a;font-weight:750}.vampire-drain.is-ok .vampire-drain-item strong{color:#16a34a}
        .vampire-drain-head{display:flex;align-items:center;justify-content:space-between;gap:8px;min-width:0}.vampire-drain-head strong{font-size:13px;line-height:1.35}.vampire-drain-state{font-size:9px;color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.04em;text-align:right}
        .vampire-drain-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:12px}
        .vampire-drain-item{min-width:0;padding:10px;border-radius:12px;background:var(--card-background-color)}
        .vampire-drain-item strong{display:block;font-size:clamp(13px,2vw,19px);font-weight:750;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
        .vampire-drain-item span{display:block;margin-top:4px;font-size:8px;color:var(--secondary-text-color);line-height:1.35}
        .vampire-drain-note{margin-top:9px;font-size:10px;line-height:1.45;color:var(--secondary-text-color);overflow-wrap:anywhere}
        @media(max-width:520px){.vampire-drain{padding:11px}.vampire-drain-grid{gap:6px}.vampire-drain-item{padding:9px 7px}.vampire-drain-item span{font-size:8px}.vampire-drain-head{align-items:flex-start;flex-direction:column;gap:4px}.vampire-drain-state{text-align:left}}
        .energy-efficiency{margin-top:14px;padding:14px;border:1px solid color-mix(in srgb,var(--primary-color) 20%,var(--divider-color));border-radius:17px;background:linear-gradient(145deg,var(--secondary-background-color),color-mix(in srgb,var(--card-background-color) 88%,var(--secondary-background-color)))}
        .energy-efficiency-head{display:flex;align-items:center;justify-content:space-between;gap:8px}.energy-efficiency-head strong{font-size:13px}.energy-efficiency-head span{font-size:9px;color:var(--secondary-text-color);text-transform:uppercase;letter-spacing:.04em;text-align:right}
        .energy-efficiency-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-top:12px}.energy-efficiency-item{min-width:0;padding:10px;border-radius:12px;background:var(--card-background-color)}.energy-efficiency-item strong{display:block;font-size:clamp(13px,2vw,19px);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.energy-efficiency-item span{display:block;margin-top:4px;font-size:8px;color:var(--secondary-text-color);line-height:1.3}.energy-efficiency-note{margin-top:9px;font-size:10px;line-height:1.45;color:var(--secondary-text-color)}
        @media(max-width:520px){.energy-efficiency-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}.energy-efficiency-item{padding:9px 7px}.energy-efficiency-item span{font-size:8px}}

        .battery-health-warning{margin-top:9px;padding:10px 12px;border-radius:10px;border:1px solid color-mix(in srgb,#d97706 38%,var(--divider-color));background:color-mix(in srgb,#d97706 9%,var(--card-background-color));color:var(--primary-text-color);font-size:11px;line-height:1.45}
        @media(max-width:520px){.battery-health-grid{gap:6px}.battery-health-item{padding:9px 7px}.battery-health-item span{font-size:8px}}
        .manual-finalize{display:flex;flex-direction:column;gap:7px;margin-top:14px;padding:12px;border:1px solid color-mix(in srgb,var(--primary-color) 28%,var(--divider-color));border-radius:14px;background:color-mix(in srgb,var(--primary-color) 6%,var(--card-background-color))}
        .manual-finalize-button{width:100%;min-height:44px;padding:11px 16px;border:0;border-radius:12px;background:var(--primary-color);color:var(--text-primary-color,var(--primary-background-color));font-size:14px;font-weight:700;cursor:pointer}
        .manual-finalize-button:disabled{opacity:.55;cursor:wait}
        .manual-finalize span{font-size:11px;line-height:1.4;color:var(--secondary-text-color)}
        .metrics{grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
        .metric{padding:12px 9px;border-radius:16px}
        .metric strong{font-size:clamp(12px,2vw,18px);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
        .metric span{font-size:10px;line-height:1.35}
        .metric-value-row{display:flex;align-items:flex-start;gap:5px;min-width:0;flex-wrap:wrap}
        .metric-value-row strong{min-width:0;width:100%;font-size:clamp(13px,1.8vw,18px);white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere}
        .cost-badge{display:inline-flex;align-items:center;flex:none;padding:3px 6px;border-radius:20px;font-size:9px;font-style:normal;font-weight:700;line-height:1.2;background:var(--secondary-background-color);color:var(--secondary-text-color);white-space:nowrap}
        .cost-badge.provisional,.cost-badge.partial{background:color-mix(in srgb,var(--warning-color) 14%,var(--card-background-color));color:var(--warning-color)}
        .cost-badge.final{background:color-mix(in srgb,var(--success-color) 14%,var(--card-background-color));color:var(--success-color)}
        .tariff-metric strong{font-size:clamp(11px,1.8vw,16px)}
        @media(max-width:900px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.tariff-metric{grid-column:1/-1}}@media(max-width:520px){.metrics{grid-template-columns:repeat(2,minmax(0,1fr))}.metric{padding:11px 10px}.metric strong{font-size:clamp(14px,4vw,18px)}}
        .charts{margin-top:14px}
        .chart-y-axis{height:126px;padding:0 0 34px;justify-content:space-between;font-size:9px}
        .bars{height:126px;overflow:visible;align-items:flex-end}
        .bar-wrap{position:relative;overflow:visible;min-width:0}
        .bar-label{position:absolute;top:calc(100% + 6px);left:50%;width:48px;max-width:none;overflow:visible;text-overflow:clip;white-space:nowrap;transform:translateX(-2px) rotate(-40deg);transform-origin:top left;font-size:8px;line-height:1}
        .row-energy-label{grid-column:1/-1;margin-top:1px;color:var(--secondary-text-color);font-size:9px;line-height:1.2}
        .row-energy{grid-column:1/-1;height:5px;border-radius:5px;background:var(--divider-color);overflow:hidden}
        .row-energy span{display:block;height:100%;background:linear-gradient(90deg,var(--primary-color),var(--success-color));border-radius:inherit}
        @media(max-width:520px){.chart-y-axis{height:112px;padding-bottom:30px}.bars{height:112px}.bar-label{font-size:7px;width:42px}}
        .charts,.chart-card{overflow:visible}
        ha-card{display:block;width:100%;box-sizing:border-box;container-type:inline-size;container-name:chargetrack}
        .energy-efficiency-item strong,.battery-health-item strong,.vampire-drain-item strong{white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:normal;line-height:1.2}
        .last-session-metrics,.session-energy{align-items:start}
        .session-energy-reading{align-content:start}
        .last-session-telemetry{display:grid;gap:4px;padding-top:10px;margin-top:8px;border-top:1px solid var(--divider-color);font-size:10px;line-height:1.4;color:var(--secondary-text-color);overflow-wrap:anywhere}
        .forecast-progress-label{font-size:11px;color:var(--secondary-text-color);font-weight:650}
        .history-coverage{display:block;color:var(--secondary-text-color);font-size:10px;line-height:1.35;margin-top:5px}
        .row-type{font-size:11px;color:var(--primary-text-color);font-weight:600;margin-top:4px;overflow-wrap:anywhere}
        .row{align-items:start}
        .row-stats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;justify-content:end}
        .row-value{white-space:normal;overflow-wrap:normal}
        .history-editor{grid-column:1/-1;border-top:1px solid var(--divider-color);padding-top:6px;color:var(--secondary-text-color);font-size:11px}
        .history-editor summary{cursor:pointer;min-height:32px;align-content:center;font-weight:650}
        .history-editor-body{padding:4px 0}
        .public-cost-control{gap:8px;font-size:12px}
        .public-cost-input,.public-receipt-input{box-sizing:border-box;min-height:36px;font-size:13px;width:100px;max-width:100%}
        .public-cost-save,.public-receipt-save,.session-location-select,.session-charging-type-select{min-height:36px;font-size:12px}
        .analytics-row.compare span small{display:block;margin-top:3px;font-size:10px;line-height:1.25;color:var(--secondary-text-color)}
        .curve-series-list{gap:14px}
        .curve-series{grid-template-columns:minmax(0,1fr) auto;gap:5px 8px;align-items:start}
        .curve-series-label{font-size:12px}.curve-series-range{font-size:10px}
        .curve-series-value{grid-row:1;grid-column:2;font-size:13px}
        .curve-series svg{grid-column:1/-1;grid-row:2;height:60px}
        .curve-axis{margin:8px 0 0;font-size:10px;gap:6px;font-variant-numeric:tabular-nums}
        .curve-end-marker{stroke:var(--secondary-text-color);stroke-dasharray:3 3;stroke-width:1.3;vector-effect:non-scaling-stroke}
        .curve-axis-title{font-size:10px;color:var(--secondary-text-color);margin:8px 0 0}
        .curve-plot{position:relative;grid-column:1/-1;grid-row:2;min-width:0;touch-action:pan-y}
        .curve-plot svg{cursor:crosshair;touch-action:pan-y;outline-offset:3px}
        .curve-missing-region{fill:var(--secondary-text-color);opacity:.09;pointer-events:none}
        .curve-hover-line{stroke:var(--curve-color);stroke-width:1;opacity:.7;vector-effect:non-scaling-stroke;pointer-events:none}
        .curve-hover-point{fill:var(--card-background-color);stroke:var(--curve-color);stroke-width:1.4;vector-effect:non-scaling-stroke;pointer-events:none}
        .curve-selection[hidden],.curve-tooltip[hidden]{display:none}
        .curve-tooltip{position:absolute;z-index:5;pointer-events:none;bottom:calc(100% + 4px);left:0;box-sizing:border-box;max-width:100%;width:max-content;padding:7px 9px;border-radius:8px;border:1px solid var(--divider-color,#aaa);background:var(--card-background-color);color:var(--primary-text-color);box-shadow:0 2px 9px #0003;font-size:11px;line-height:1.35;overflow-wrap:anywhere;white-space:normal}
        .curve-tooltip strong,.curve-tooltip span{display:block}.curve-tooltip span{color:var(--secondary-text-color)}
        .curve-legend{display:flex;gap:6px 12px;flex-wrap:wrap;margin-top:8px;color:var(--secondary-text-color);font-size:10px;line-height:1.4}
        .curve-legend-item{display:flex;align-items:center;gap:5px}.curve-legend-end{display:inline-block;height:12px;border-left:2px dashed var(--secondary-text-color)}.curve-legend-guide{width:15px;display:inline-block;border-top:2px dashed var(--secondary-text-color)}.curve-legend-missing{width:12px;height:9px;display:inline-block;background:var(--secondary-text-color);opacity:.22;border-radius:2px}
        .curve-coverage-note{font-size:10px;line-height:1.35;color:var(--secondary-text-color);margin-top:5px}

        @container chargetrack (max-width:640px){
          .charts{grid-template-columns:minmax(0,1fr);gap:10px}
          .energy-efficiency-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
          .energy-efficiency-item strong{font-size:19px}
          .energy-efficiency-item span,.vampire-drain-item span,.battery-health-item span{font-size:10px}
          .history-summary-stats{grid-template-columns:repeat(2,minmax(0,1fr))}
          .bar-label{left:50%;width:max-content;max-width:none;text-align:center;transform:translateX(-50%);font-size:9px}
          .analytics-row.compare{font-size:11px;gap:5px}
          .chart-card{padding:14px}
        }
        @container chargetrack (max-width:420px){
          .row{grid-template-columns:minmax(0,1fr);gap:7px}
          .row-stats{justify-content:start;max-width:none}
          .row-value{text-align:left;font-size:15px}
          .analytics-row.compare:not(.analytics-header){grid-template-columns:repeat(3,minmax(0,1fr))}
          .analytics-row.compare.analytics-header{display:none}
          .analytics-row.compare:not(.analytics-header)>span::before{display:block;content:attr(data-label);font-size:9px;color:var(--secondary-text-color);font-weight:700;margin-bottom:3px}
          .analytics-row.compare span:last-child{text-align:left}
          .bar-label{font-size:9px}
          .bar-label[data-sparse="hide"]{visibility:hidden}
          .last-session-telemetry{font-size:11px}
          .curve-series svg{height:56px}
        }
        .analytics-overview,.category-overview{padding:14px;margin-top:16px}
        .analytics-heading{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:0 0 12px}.analytics-heading h3{margin:2px 0 0;font-size:16px;line-height:1.2}.analytics-heading .count{flex:none;font-size:10px}
        .period-options{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px;padding:4px;border-radius:12px;background:var(--card-background-color)}
        .period-options button,.period-metric button{border:0;border-radius:8px;background:transparent;color:var(--secondary-text-color);font:inherit;font-weight:650;font-size:12px;min-height:40px;cursor:pointer}
        .period-options button[aria-pressed=true],.period-metric button[aria-pressed=true]{background:color-mix(in srgb,var(--primary-color) 17%,var(--card-background-color));color:var(--primary-text-color);box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--primary-color) 45%,transparent)}
        .period-options button:disabled{opacity:.5;cursor:default}
        .scope-label{font-size:11px;color:var(--secondary-text-color);margin:10px 0 7px;font-weight:650}
        .overview-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.overview-grid>div{background:var(--card-background-color);border-radius:11px;padding:9px 10px;min-width:0}.overview-grid strong{font-size:18px;line-height:1.15;overflow-wrap:anywhere}.overview-grid span{font-size:10px}
        .period-select-label,.history-filters label{display:grid;gap:4px;min-width:0;color:var(--secondary-text-color);font-size:11px;font-weight:600}.period-select-label{margin-top:9px}.analytics-bucket-select,.history-filters select{box-sizing:border-box;width:100%;min-width:0;min-height:38px;border:1px solid var(--divider-color);border-radius:9px;padding:7px 8px;font:inherit;font-size:12px;background:var(--card-background-color);color:var(--primary-text-color)}
        .analytics-chart-heading{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:14px 0 7px}.analytics-chart-heading strong{font-size:13px}.analytics-chart-heading small{display:block;color:var(--secondary-text-color);font-size:10px;margin-top:3px}
        .period-metric{display:flex;flex:none;gap:2px;background:var(--card-background-color);padding:3px;border-radius:10px}.period-metric button{min-width:38px;min-height:32px}
        .period-bars{display:grid;gap:4px}.period-bucket{min-width:0;border-radius:8px;background:color-mix(in srgb,var(--card-background-color) 60%,transparent)}.period-bucket>summary{list-style:none;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr) minmax(0,.9fr) 8px;align-items:center;gap:5px;min-height:37px;padding:5px 8px;cursor:pointer;box-sizing:border-box}.period-bucket>summary::-webkit-details-marker{display:none}.period-bucket>summary::after{content:"";width:6px;height:6px;border-right:1.5px solid var(--secondary-text-color);border-bottom:1.5px solid var(--secondary-text-color);transform:rotate(-45deg)}.period-bucket[open]>summary::after{transform:rotate(45deg)}.period-bucket>summary:focus-visible{outline:2px solid var(--primary-color);outline-offset:1px}.period-bar-label{font-size:11px;overflow-wrap:anywhere}.period-bucket>summary strong{font-size:11px;text-align:right;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}.period-bar-track{height:10px;background:var(--divider-color);border-radius:5px;overflow:hidden}.period-bar-fill{display:block;background:linear-gradient(90deg,#0a84ff,var(--primary-color));height:100%;border-radius:5px}.period-bar-fill.cost{background:var(--success-color,#30d158)}.period-bucket[open]>summary{box-shadow:inset 0 -1px var(--divider-color)}
        .period-detail-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px;padding:9px 8px}.period-detail-grid span,.period-efficiency>span{display:block;font-size:10px;color:var(--secondary-text-color);line-height:1.25}.period-detail-grid strong{font-size:12px;display:block;margin-top:3px;overflow-wrap:anywhere}.period-efficiency{padding:0 8px 8px;display:grid;gap:3px;font-size:11px}.period-efficiency>div{display:flex;justify-content:space-between}
        .charge-type-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px}.charge-type-grid.four-types{grid-template-columns:repeat(2,minmax(0,1fr))}.charge-type-card{min-width:0;background:var(--card-background-color);border-radius:10px;padding:9px;border-left:3px solid var(--type-color,var(--divider-color))} .kind-domestic_ac{--type-color:#30d158}.kind-domestic_dc{--type-color:#13b9a2}.kind-public_ac{--type-color:#0a84ff}.kind-public_dc{--type-color:#e5aa3b} .kind-domestic_unknown,.kind-public_unknown,.kind-unknown{--type-color:var(--secondary-text-color)}
        .charge-type-name{display:grid;grid-template-columns:23px minmax(0,1fr);gap:2px 6px;align-items:center;min-width:0}.charge-type-name strong{font-size:12px}.charge-type-name small{font-size:10px;color:var(--secondary-text-color);grid-column:2}.type-symbol{grid-row:1/3;display:inline-grid;place-items:center;min-width:23px;height:23px;border-radius:7px;background:color-mix(in srgb,var(--type-color) 18%,var(--card-background-color));color:var(--type-color);font-size:12px;font-weight:800}.charge-type-values{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px;margin-top:8px}.charge-type-values span{display:block;font-size:10px;color:var(--secondary-text-color)}.charge-type-values strong{display:block;font-size:14px;line-height:1.2;overflow-wrap:anywhere;margin-top:3px}.category-footer{display:flex;justify-content:space-between;gap:8px;font-size:11px;padding:10px 2px 5px;color:var(--secondary-text-color)}.category-footer strong{color:var(--primary-text-color)}.category-pending{background:var(--card-background-color);border-radius:8px;padding:7px 9px;margin-top:5px;color:var(--secondary-text-color);font-size:11px}
        .history-filter-panel{margin-top:18px}.history-filters{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:7px}.row .row-type{display:inline-flex;width:fit-content;border-radius:7px;background:color-mix(in srgb,var(--type-color) 13%,var(--card-background-color));padding:3px 6px;border-left:2px solid var(--type-color);font-size:10px}
        .row-secondary-metrics{grid-column:1/-1;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;color:var(--secondary-text-color)}.row-secondary-metrics span{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px;font-size:11px}.row-secondary-metrics small{font-size:10px}.row-secondary-metrics b{color:var(--primary-text-color);font-size:12px;white-space:normal}.history-more{display:block;margin:10px auto 0;border:1px solid var(--divider-color);border-radius:9px;color:var(--primary-text-color);background:var(--card-background-color);padding:9px 14px;min-height:40px;font:inherit;font-size:12px;cursor:pointer}
        .legacy-comparison{display:grid;gap:4px;padding:6px 0;border-bottom:1px solid var(--divider-color);font-size:11px}
        @container chargetrack (max-width:640px){.charge-type-grid,.charge-type-grid.four-types{grid-template-columns:1fr}.charge-type-card{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1.5fr);gap:7px;align-items:center}.charge-type-values{margin:0}.charge-type-name{column-gap:5px}.charge-type-name small{grid-column:2}.row{grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:6px}.row-stats{gap:6px}.row-value{font-size:14px}.row-date{font-size:11px}}
        @container chargetrack (max-width:420px){.analytics-overview,.category-overview{padding:11px}.charge-type-name strong{font-size:11px}.charge-type-values strong{font-size:13px}.overview-grid strong{font-size:16px}.row{grid-template-columns:1fr}.row-main{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:2px 6px;align-items:center}.row-main .row-type{justify-self:end;margin-top:0;white-space:normal}.row-main .row-sub{grid-column:1/-1}.row{padding:10px;gap:6px}.row-stats{gap:8px}.row-value{font-size:17px}.row-energy-label{margin:0}.history-editor summary{min-height:30px}}

        /* Turbo: scope the wordmark to the header, leaving analytics labels alone. */
        .top {
          position:relative; align-items:center; flex-wrap:wrap; padding-bottom:16px;
          --turbo-logo-shadow:drop-shadow(0 1px #007aa9) drop-shadow(-1px 2px #113573);
          --turbo-title-shadow:drop-shadow(0 1px #f95121) drop-shadow(-1px 2px #8c203b) drop-shadow(-2px 2px #210f31);
        }
        .top[data-palette="light"] {
          --turbo-logo-shadow:drop-shadow(0 1px #005488) drop-shadow(0 -1px #0e6695) drop-shadow(-1px 1px #034179);
          --turbo-title-shadow:drop-shadow(0 -1px #ab491a) drop-shadow(0 1px #ce4c17) drop-shadow(-1px 2px #661835);
        }
        .top > :first-child { flex:1 1 155px; min-width:0; overflow-wrap:anywhere; }
        .top .status { max-width:100%; box-sizing:border-box; white-space:normal; overflow-wrap:anywhere; }
        .top .eyebrow,.top h2 {
          width:fit-content; max-width:100%; box-sizing:border-box; padding:0 .35em 0 .04em;
          font:normal clamp(15px,4.5cqw,23px)/1.32 "ChargeTrack Turbo",system-ui,sans-serif;
          letter-spacing:0; text-transform:none;
        }
        .top h2 { font-size:clamp(18px,5.9cqw,32px); margin-top:3px; }
        .top .eyebrow::before {
          content:""; display:inline-block; width:1.25em; height:.6em; transform:skew(-22deg); margin-right:.25em;
          background:linear-gradient(90deg,transparent,#e3ffff) right top/60% 19% no-repeat,
            linear-gradient(90deg,transparent,#6ee8ff) right center/80% 19% no-repeat,
            linear-gradient(90deg,transparent,#209aff) right bottom/100% 19% no-repeat;
        }
        .top::after {
          content:""; position:absolute; pointer-events:none; bottom:0; left:1%; width:98%; height:6px; transform:skewX(-35deg);
          background:linear-gradient(90deg,#ff6334,#ffc936 27%,transparent 67%) left bottom/89% 2px no-repeat,
            linear-gradient(90deg,#ff7934,transparent 56%) 0 1px/70% 1px no-repeat,
            repeating-linear-gradient(90deg,#62dcff 0 5px,transparent 5px 9px) right/25px 6px no-repeat,
            linear-gradient(90deg,transparent,#3dcfff) calc(100% - 30px) 50%/33% 1px no-repeat;
        }
        @supports ((-webkit-background-clip:text) or (background-clip:text)) {
          .top .eyebrow {
            background-image:linear-gradient(#82dcff 14%,#f4feff 44%,#a2edff 57%,#3397ff 59%,#9cf8ff 78%,#fff 90%);
            filter:var(--turbo-logo-shadow);
          }
          .top h2 {
            background-image:linear-gradient(#fffde1 18%,#fff893 37%,#ffe25a 52%,#ffb326 63%,#ff7233 79%,#ffd986 94%);
            filter:var(--turbo-title-shadow);
          }
          .top .eyebrow,.top h2 {
            background-size:100% 1.32em; -webkit-background-clip:text; background-clip:text; color:transparent;
          }
        }
        /* Segment the track rather than rounding the measured fill to a whole block. */
        .battery-track,.soc-progress-track {
          --blocks:linear-gradient(to right,#000 0 calc(100% - 2px),transparent calc(100% - 2px));
          -webkit-mask:var(--blocks) left / 4% 100% repeat-x;
          mask:var(--blocks) left / 4% 100% repeat-x;
          border-radius:2px;
        }
        .battery-track { -webkit-mask-size:10% 100%; mask-size:10% 100%; }
        .soc-progress { height:13px; overflow:visible; background:transparent; }
        .soc-progress-track { height:100%; overflow:hidden; background:var(--divider-color); }
        .soc-progress-marker {
          position:absolute; z-index:1; top:50%; left:clamp(2px,var(--ct-soc-target),calc(100% - 2px));
          transform:translate(-50%,-50%); width:3px; height:19px; pointer-events:none;
          background:linear-gradient(#fff6b8,#ffd33f 45%,#ff8c35);
          box-shadow:0 0 0 1px #7f380f,0 0 5px #ffb326;
        }
        .soc-progress-marker::before,.soc-progress-marker::after {
          content:""; position:absolute; left:50%; transform:translateX(-50%); width:7px; height:3px;
          background:#ffe25a; box-shadow:0 0 0 1px #7f380f;
        }
        .soc-progress-marker::before { top:0; }
        .soc-progress-marker::after { bottom:0; }
        .battery-track span,.soc-progress-fill {
          background:linear-gradient(#94f4ff 0 15%,#49ceff 15% 68%,#2594f4 68%);
        }
        .battery-health,.vampire-drain,.energy-efficiency,.chart-card { border-radius:11px; }
        .battery-health-item,.vampire-drain-item,.energy-efficiency-item {
          border-radius:6px; box-shadow:inset 0 -3px var(--divider-color);
        }
        /* V4 colour treatment: automotive blue-grey surfaces in both themes,
           subtle ambient shading at the header and raised data tiles. */
        ha-card[data-palette="light"] { box-shadow:0 10px 30px #27496624; }
        ha-card[data-palette="dark"] { box-shadow:0 10px 30px #050b16a0; }
        .wrap[data-palette="light"] {
          --ct-v4-panel:color-mix(in srgb,#e9f1f8 70%,var(--card-background-color));
          --ct-v4-stroke:color-mix(in srgb,#b8cde1 75%,var(--divider-color));
          --ct-v4-surface:color-mix(in srgb,#fff 90%,var(--card-background-color));
          --ct-v4-title:color-mix(in srgb,#10243c 82%,var(--primary-text-color));
          --ct-v4-head-glow:#91a9c5;
          --ct-v4-base:var(--ha-card-background,var(--card-background-color));
        }
        .wrap[data-palette="dark"] {
          --ct-v4-panel:color-mix(in srgb,#172c45 55%,var(--card-background-color));
          --ct-v4-stroke:color-mix(in srgb,#344d67 68%,var(--divider-color));
          --ct-v4-surface:color-mix(in srgb,#0b1727 72%,var(--card-background-color));
          --ct-v4-title:var(--primary-text-color);
          --ct-v4-head-glow:#25476c;
          --ct-v4-base:color-mix(in srgb,#0e1a2b 75%,var(--ha-card-background,var(--card-background-color)));
        }
        .wrap[data-palette] {
          background:radial-gradient(ellipse 105% 230px at 10% 0%,color-mix(in srgb,var(--ct-v4-head-glow) 56%,transparent),transparent 90%),
            var(--ct-v4-base);
          font-family:var(--primary-font-family,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif);
        }
        .wrap .vehicle-stage { background:transparent; }
        .wrap :is(.live-hero,.session-overview) { background:var(--ct-v4-panel); border-color:var(--ct-v4-stroke); }
        .wrap .live-divider,.wrap .session-overview > div + div { border-color:var(--ct-v4-stroke); background-color:transparent; }
        .wrap .live-divider { background:var(--ct-v4-stroke); }
        .wrap :is(.live-reading,.odo-reading,.session-overview > div > strong,.session-overview .metric-value-row strong) { color:var(--ct-v4-title); }
        .wrap .latest:not(.forecast-panel):not(.last-session-panel) { background:transparent; border-color:transparent; padding-inline:0; }
        .wrap .session-rings .ring:before { background:var(--ct-v4-base); z-index:0; }
        .wrap .session-rings .ring span { position:relative; z-index:2; color:var(--ct-v4-title); }
        .wrap :is(.chart-card,.battery-health,.energy-efficiency,.vampire-drain,.history-summary) {
          position:relative; border-color:var(--ct-v4-stroke); border-radius:12px;
          background:linear-gradient(145deg,var(--ct-v4-panel),color-mix(in srgb,var(--ct-v4-panel) 26%,var(--card-background-color)));
        }
        .wrap .vampire-drain.is-ok { border-color:color-mix(in srgb,#15965e 55%,var(--ct-v4-stroke)); background:linear-gradient(145deg,var(--ct-v4-panel),color-mix(in srgb,#15965e 6%,var(--card-background-color))); }
        .wrap .vampire-drain:not(.is-ok) { border-color:color-mix(in srgb,#d97706 40%,var(--ct-v4-stroke)); }
        .wrap :is(.chart-card,.battery-health,.energy-efficiency,.vampire-drain,.history-summary)::before {
          content:""; position:absolute; pointer-events:none; top:-1px; left:10px; height:2px; width:24px;
          background:linear-gradient(90deg,var(--secondary-text-color) 0 62%,transparent 62% 76%,var(--secondary-text-color) 76% 100%); opacity:.7;
        }
        .wrap :is(.battery-health-item,.vampire-drain-item,.energy-efficiency-item,.overview-grid>div,.charge-type-card) {
          background:var(--ct-v4-surface); border-radius:8px; box-shadow:0 3px 0 var(--ct-v4-stroke);
        }
        .wrap :is(.range-summary,.consumption-summary-item) { background:var(--ct-v4-surface); }
        .wrap > .row { background:var(--ct-v4-surface); border-color:var(--ct-v4-stroke); }
        @container chargetrack (min-width:470px) {
          .wrap :is(.battery-health-item strong,.vampire-drain-item strong,.energy-efficiency-item strong,.curve-series-value,.range-summary-item strong,.session-soc-delta strong) { font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; }
        }
        .wrap :is(.range-summary-item,.consumption-summary-item) i { border-radius:2px; }
        .wrap :is(.battery-health-head strong,.vampire-drain-head strong,.energy-efficiency-head strong,.chart-title) {
          color:var(--ct-v4-title); font-size:clamp(12px,3cqw,16px); font-weight:750;
        }
        .wrap .chart-subtitle { color:var(--secondary-text-color); font-weight:650; }
        .wrap .chart-info > summary { margin-inline:auto 0; border-color:var(--ct-v4-stroke); font-style:italic; }
        .wrap .curve-plot svg {
          background:repeating-linear-gradient(to bottom,transparent 0,transparent calc(25% - 1px),color-mix(in srgb,var(--ct-v4-stroke) 70%,transparent) calc(25% - 1px),color-mix(in srgb,var(--ct-v4-stroke) 70%,transparent) 25%);
        }
        .wrap .curve-series-label { color:var(--ct-v4-title); overflow-wrap:anywhere; }
        .curve-sync-guide { stroke:var(--secondary-text-color); stroke-width:1; stroke-dasharray:3 3; vector-effect:non-scaling-stroke; pointer-events:none; }
        .curve-sync-guide[hidden] { display:none; }
        @container chargetrack (min-width:470px) {
          .curve-series { grid-template-columns:minmax(0,19%) minmax(0,1fr) minmax(0,18%); gap:8px; align-items:center; }
          .curve-series-label { grid-column:1; grid-row:1; }
          .curve-plot { grid-column:2; grid-row:1; }
          .curve-series-value { grid-column:3; grid-row:1; white-space:normal; overflow-wrap:anywhere; }
          .curve-axis { margin-inline:calc(19% + 8px) calc(18% + 8px); }
        }
        .chart-period-selector { display:grid; grid-template-columns:repeat(7,minmax(0,1fr)); gap:5px; margin-top:10px; }
        .chart-period-selector button { min-width:0; min-height:36px; border:1px solid var(--ct-v4-stroke); border-radius:9px; background:var(--ct-v4-panel); color:var(--primary-text-color); font:inherit; font-size:11px; font-weight:700; cursor:pointer; padding:4px 2px; }
        .chart-period-selector button[aria-pressed=true] { border-color:var(--primary-color); background:color-mix(in srgb,var(--primary-color) 13%,var(--ct-v4-surface)); color:var(--primary-color); }
        @container chargetrack (max-width:420px) { .chart-period-selector { grid-template-columns:repeat(4,minmax(0,1fr)); gap:6px; } .chart-period-selector button { min-height:40px; } }
        /* V4 hierarchy: telemetry, scene, SOC comparison and objective, then
           the three comparable live measurements. Secondary details stay below. */
        .wrap > .telemetry-freshness + .vehicle-visual { margin-top:var(--ct-panel-gap); }
        .live-hero { text-align:center; }
        .live-hero .live-label { letter-spacing:.06em; }
        .live-hero.with-range :is(.live-reading,.odo-reading) { font-size:clamp(19px,5.7cqw,30px); line-height:1.1; }
        .live-hero.with-range :is(.live-reading,.odo-reading) small { font-size:12px; }
        .top .status.active { color:var(--success-color); background:color-mix(in srgb,var(--success-color) 12%,var(--ct-v4-base)); font-weight:700; }
        .soc-progress-wrap { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.3fr); gap:8px; align-items:start; }
        .soc-progress-wrap .soc-progress-line { grid-column:1/-1; grid-row:1; }
        .soc-progress-wrap .progress-target-heading { grid-column:1; grid-row:2; justify-content:flex-start; flex-wrap:wrap; gap:4px; padding:0; margin:0; border-top:0; }
        .soc-progress-wrap .soc-progress-label { grid-column:2; grid-row:2; text-align:right; margin:0; overflow-wrap:anywhere; }
        .live-hero .battery-track { margin-inline:auto; }
        .session-context { display:grid; justify-items:end; gap:4px; min-width:0; text-align:right; }
        .session-category { font-size:10px; font-weight:700; letter-spacing:.04em; text-transform:uppercase; color:var(--secondary-text-color); overflow-wrap:anywhere; }
        .latest[class*="mode-"] .latest-heading .section-title { font-size:clamp(15px,3.8cqw,20px); color:var(--primary-text-color); text-transform:none; letter-spacing:-.02em; }
        .rings.session-rings { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,.82fr) minmax(0,1fr); gap:8px; }
        .rings.session-rings .soc { min-width:0; width:100%; text-align:center; }
        .rings.session-rings .ring { width:min(100%,clamp(64px,21cqw,104px)); height:auto; aspect-ratio:1; }
        .rings.session-rings .ring span { font-size:clamp(16px,5.1cqw,25px); }
        .rings.session-rings .soc:first-child .ring { background:conic-gradient(#769fe3 calc(var(--pct)*1%),var(--divider-color) 0); }
        .rings.session-rings .soc:last-child .ring { background:conic-gradient(#39c4ec calc(var(--pct)*1%),var(--divider-color) 0); }
        .rings.session-rings .soc-label { overflow-wrap:anywhere; line-height:1.2; }
        .session-soc-delta { min-width:0; align-self:center; justify-self:center; box-sizing:border-box; width:min(100%,108px); border:2px solid color-mix(in srgb,var(--primary-color) 28%,var(--divider-color)); box-shadow:3px 3px 0 color-mix(in srgb,var(--divider-color) 60%,transparent); padding:9px 3px; text-align:center; }
        .session-soc-delta strong { display:block; font-size:clamp(15px,4.2cqw,24px); color:var(--primary-color); font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
        .session-soc-delta span { display:block; font-size:9px; color:var(--secondary-text-color); font-weight:700; letter-spacing:.06em; margin-top:3px; }
        .soc-progress-initial { display:block; height:100%; background:linear-gradient(#8eb9f5 0 15%,#4c83cc 15% 68%,#315f9d 68%); }
        .session-overview { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:0; margin:0; padding:0; align-items:stretch; background:var(--card-background-color); border:1px solid var(--divider-color); border-radius:12px; }
         .session-overview > div { display:flex; flex-direction:column; align-items:center; justify-content:center; min-width:0; gap:6px; padding:12px 8px; text-align:center; }
        .session-overview > div + div { border-left:1px solid var(--divider-color); }
        .session-overview > div > strong,.session-overview .metric-value-row strong { order:1; font-size:clamp(16px,4.5cqw,27px); font-weight:760; line-height:1.1; color:var(--primary-text-color); white-space:normal; overflow-wrap:anywhere; font-variant-numeric:tabular-nums; }
        .session-overview > div > strong small { font-size:11px; color:var(--secondary-text-color); }
        .session-overview > div > span { order:0; font-size:9px; font-weight:650; color:var(--secondary-text-color); text-align:center; overflow-wrap:anywhere; }
        .session-overview > div > span + span { order:2; font-weight:400; }
        .session-overview .metric-value-row { order:1; display:flex; justify-content:center; text-align:center; width:100%; gap:4px; }
        .latest[class*="mode-"] .metrics { grid-template-columns:repeat(2,minmax(0,1fr)); margin-top:var(--ct-tile-gap); }
        .latest[class*="mode-"] .metrics .tariff-metric { grid-column:auto; }
        .session-detail-grid { grid-template-areas:"start duration" "end tariff"; align-items:center; }
        .session-detail-grid .dates { display:contents; }
        .session-detail-grid .session-start { grid-area:start; }
        .session-detail-grid .session-end { grid-area:end; }
        .session-detail-grid .session-duration { grid-area:duration; }
        .latest[class*="mode-"] .session-detail-grid .tariff-metric { grid-area:tariff; }
        .session-detail-grid .metric { padding:6px 0; background:none; text-align:right; }
        .mode-compact .session-detail-grid { grid-template-areas:"duration tariff"; }
        .mode-compact .session-detail-grid .dates { display:none; }

        @container chargetrack (max-width:420px) {
          .session-overview > div { padding:9px 4px; gap:4px; }
          .session-overview > div > strong small { font-size:10px; }
          .session-overview > div > span { font-size:8px; }
          .rings.session-rings .soc-label { font-size:10px; }
          .session-soc-delta { padding:7px 2px; }
        }
        /* One spacing scale for the main panels and their data tiles.
           Keep the header/animation, status text and compact history hierarchy distinct. */
        .wrap {
          --ct-panel-gap:14px;
          --ct-tile-gap:8px;
          --ct-panel-padding:14px;
        }
        .wrap > :is(.live-hero,.latest,.battery-health,.vampire-drain,.energy-efficiency,.chart-card,.charts,.history-summary,.history-filter-panel) {
          margin-block:var(--ct-panel-gap) 0;
          margin-inline:0;
        }
        .wrap > .telemetry-freshness { margin-block:var(--ct-tile-gap) 0; }
        .wrap > .row { margin-block:var(--ct-tile-gap) 0; }
        .wrap > .charts { gap:var(--ct-panel-gap); }
        .wrap > .charts > .chart-card { margin:0; }
        .wrap :is(.chart-card,.battery-health,.vampire-drain,.energy-efficiency,.history-summary) {
          padding:var(--ct-panel-padding);
        }
        .wrap :is(.metrics,.battery-health-grid,.vampire-drain-grid,.energy-efficiency-grid,.range-summary,.overview-grid,.history-summary-stats,.charge-type-grid,.history-filters,.period-detail-grid) {
          gap:var(--ct-tile-gap);
        }
        .wrap :is(.analytics-overview,.category-overview) > :is(.analytics-heading,.scope-label,.period-select-label,.history-coverage,.chart-info,.analytics-chart-heading) {
          margin-block:0;
        }
        @container chargetrack (max-width:420px) {
          .wrap { --ct-panel-padding:12px; }
        }
        @media (forced-colors:active) {
          .top .eyebrow,.top h2 { background:none; filter:none; color:CanvasText; }
          .battery-track,.soc-progress-track { -webkit-mask:none; mask:none; background:Canvas; outline:1px solid CanvasText; }
          .soc-progress-marker,.soc-progress-marker::before,.soc-progress-marker::after { forced-color-adjust:none; background:CanvasText; box-shadow:0 0 0 1px Canvas; }
          .battery-track span,.soc-progress-fill { forced-color-adjust:none; background:Highlight; }
        }
      </style>
      <ha-card data-palette="${effectiveTheme}">
        <div class="wrap" data-theme="${themeMode}" data-palette="${effectiveTheme}">
          <div class="top" data-palette="${effectiveTheme}">
            <div><div class="eyebrow">${title === "ChargeTrack" ? "Cargas · Última carga" : "ChargeTrack"}</div><h2>${this._escape(title)}</h2>${vehicleLabel !== title || vehicleDetails ? `<div class="vehicle-subtitle">${this._escape(vehicleLabel)}${vehicleDetails ? " · " + this._escape(vehicleDetails) : ""}</div>` : ""}</div>
            <div class="status ${publicTelemetryUnconfirmed ? "warn" : charging && !inconsistentConnection ? "active" : (statusWarning || inconsistentConnection) ? "warn" : completedSession && hasPluggedReading && cableDisconnected ? "disconnected" : completedSession && hasPluggedReading && cableConnected ? "connected" : status === "idle" && !cableConnected ? "idle" : hasPluggedReading && cableDisconnected ? "disconnected" : currentPaused || status === "paused" ? "pause" : hasPluggedReading && cableConnected && !charging && status !== "pending_finalization" && !statusWarning ? "connected" : status === "pending_finalization" ? "pending" : status === "completed" ? "completed" : ""}">
              <i class="dot"></i>${this._escape(statusLabel)}
            </div>
          </div>
          ${hasLiveTelemetry ? `<section class="live-hero vehicle-telemetry ${hasRangeSensor ? "with-range" : ""}" aria-label="Telemetría actual del vehículo">
            <div class="live-battery">
              <div class="live-label">BATERÍA ACTUAL</div>
              <div class="live-reading">${validSocValue ? this._fmt(currentSoc,1) + "<small>%</small>" : "—"}</div>
              <div class="battery-track"><span style="width:${validSocValue ? currentSoc : 0}%"></span></div>
              <div class="live-foot">${validSocValue && !socIsFresh ? "Última lectura · " + this._escape(ageText(socAgeMinutes)) : ""}</div>
            </div>
            <div class="live-divider" aria-hidden="true"></div>
            ${hasRangeSensor ? `<div class="live-range-column"><div class="live-label">AUTONOMÍA</div><div class="odo-reading">${validRange ? this._fmt(rangeValue,0) : "—"} <small>${this._escape(rangeUnit)}</small></div><div class="live-foot">${validRange ? (rangeAgeMinutes !== null && rangeAgeMinutes <= socFreshMinutes ? "Indicada por el vehículo" : "Última lectura · " + this._escape(ageText(rangeAgeMinutes))) : "Autonomía no disponible"}</div></div><div class="live-divider" aria-hidden="true"></div>` : ""}
            <div class="live-odometer">
              <div class="live-label">KILOMETRAJE</div>
              <div class="odo-reading">${validOdometer ? this._fmt(odometer,0) : "—"} <small>${this._escape(odometerUnit)}</small></div>
              <div class="live-foot">${validOdometer ? "Última lectura · " + this._escape(ageText(odometerAgeMinutes)) : "Odómetro no disponible"}</div>
            </div>
          </section>
          <div class="telemetry-freshness ${telemetryAgeMinutes === null ? "missing" : (telemetryHasWarning ? "stale" : "")}"><i></i>${this._escape(telemetryFreshness)}${telemetryAgeMinutes === null || telemetryHasWarning ? "" : " · hace " + this._fmt(telemetryAgeMinutes,0) + " min"}</div>` : ""}
          ${vehicleMarkup}
          ${!current && latest?.status === "completed" && ["idle", "disconnected", "connected"].includes(status) ? `<section class="latest last-session-panel" aria-label="Última sesión consolidada">
            <div class="latest-heading">
              <div><div class="section-title">Última carga</div><div class="chart-subtitle">${this._date(latest.started_at)} · Sesión consolidada</div></div>
              <span class="session-state">GUARDADA</span>
            </div>
            <div class="rings rings-compact" aria-label="Batería de la última sesión">${this._socRing(latestSocStart, latest.soc_start_quality === "provisional" ? "Batería inicial · provisional" : latest.soc_start_quality === "early_observation" ? "Batería inicial · aproximada" : "Batería inicial")}${this._socRing(latestSocEnd, latest.soc_end_quality === "provisional" ? "Batería final · provisional" : "Batería final")}</div>
            <div class="session-energy last-session-metrics">
              <div class="session-energy-reading"><strong>${latestEstimateFallback ? "≈ " + this._fmt(latestEstimate,2) + " <small>kWh</small>" : latestEnergy === null ? "—" : this._fmt(latestEnergy,2) + " <small>kWh</small>"}</strong><span>${latestEstimateFallback ? estimateLabel(latest) : latestDelivered !== null ? energySourceLabel(latest).toUpperCase() : latestIsPublic ? "ENERGÍA REGISTRADA · VEHÍCULO" : "ENERGÍA ENTREGADA"}</span></div>
              <div class="session-energy-reading"><strong>${latestDisplayCost === null ? "—" : this._fmt(latestDisplayCost,2) + " " + this._escape(latestCurrencyLabel)}</strong><span>${latestCostLabel}</span></div>
            </div>
            ${latestEstimate !== null || (latestIsPublic && latestDelivered !== null && latestRawEnergy !== null) ? `<div class="last-session-telemetry">${latestEstimate !== null ? `<span title="${this._escape(estimateDescription(latest))}">${latestEstimateFallback ? this._escape(estimateDescription(latest)) : "≈ " + this._fmt(latestEstimate,2) + " kWh · " + estimateLabel(latest)}</span>` : ""}${latestIsPublic && latestDelivered !== null && latestRawEnergy !== null ? `<span>${this._fmt(latestRawEnergy,2)} kWh · TELEMETRÍA DEL VEHÍCULO${latest.energy_measurement_status === "partial" ? " (PARCIAL)" : ""}</span>` : ""}</div>` : ""}
            <div class="row-sub">${durationLabelFor(durationBasis)}: ${this._duration(displayedDuration)}</div>${durationDetails}
            ${!latestIsPublic && latest.domestic_transfer_end_at ? `<div class="row-sub">Fin de transferencia: ${this._date(latest.domestic_transfer_end_at)}</div><div class="row-sub">Consolidada: ${this._date(latest.completed_at || latest.ended_at)}</div>` : ""}${latestIsPublic && Number(latest.public_consolidation_delay_seconds) >= 60 ? `<div class="row-sub">Fin observado: ${this._date(latest.ended_at)}</div><div class="row-sub">Consolidada: ${this._date(latest.completed_at)}</div>` : ""}
          </section>` : ""}
          ${!current && !completedSession && ["idle", "disconnected", "connected"].includes(status) ? `<section class="latest forecast-panel" aria-label="Previsión de próxima carga">
            <div class="latest-heading">
              <div><div class="section-title">Próxima carga</div><div class="chart-subtitle">Previsión doméstica ${domesticKind.toUpperCase()} hasta tu objetivo de batería</div></div>
              <span class="session-state">${noChargeConfirmed ? "NO NECESITA CARGA" : idleTargetReachedOnLastReading ? "POR CONFIRMAR" : "EN ESPERA"}</span>
            </div>
            <div class="rings rings-compact" aria-label="Estado de batería">${this._socRing(validSocValue ? currentSoc : null, validSocValue && !socIsFresh ? "Último SOC" : "Batería actual")}${this._socRing(validTargetSoc ? targetSoc : null, validTargetSoc && !targetIsFresh ? "Último objetivo" : "Objetivo")}</div>
            ${targetSocConfigured ? `<div class="forecast-target">
              <div class="forecast-progress-label" aria-label="Batería actual ${validSocValue ? this._fmt(currentSoc,1) + "%" : "no disponible"}; objetivo ${validTargetSoc ? this._fmt(targetSoc,0) + "%" : "no disponible"}">${validSocValue && validTargetSoc ? (Math.max(0,targetSoc-currentSoc) > 0 ? "+" + this._fmt(Math.max(0,targetSoc-currentSoc),1) + " puntos hasta el objetivo" : "Objetivo alcanzado según lectura disponible") : "Progreso hacia el objetivo"}</div>
              ${socTargetBar(validSocValue ? currentSoc : null, socIsFresh ? "Batería actual" : "Último SOC")}
              <div class="forecast-time">
                <span class="forecast-caption">TIEMPO ESTIMADO DE CARGA</span>
                <strong>${forecastAvailable ? this._duration(countdownMinutes) + " restantes" : "—"}</strong>
                <span class="soc-progress-label">${this._escape(!targetSocConfigured || !validTargetSoc ? "Configura un objetivo de batería válido." : noChargeConfirmed ? "No es necesario cargar: ya has alcanzado o superado tu objetivo." : idleTargetReachedOnLastReading ? "Según la última lectura, se alcanzó el objetivo. Actualiza los datos para confirmar si necesitas cargar." : forecastAvailable ? ((forecastBasis || "Estimación según la potencia de carga indicada.") + (forecastUsesOldValues ? " · Últimas lecturas disponibles; los datos pueden haber cambiado." : "")) : !validSocValue ? "No hay una lectura válida de batería." : !validBatteryCapacity ? "Configura la capacidad útil de la batería." : !validChargingEfficiency ? "Revisa la eficiencia de carga configurada." : !idlePowerKw ? "Configura una potencia manual o espera a que ChargeTrack aprenda de una sesión válida." : "No se puede calcular la previsión con los datos actuales.")}</span>
                ${targetAgeNote ? `<span class="soc-progress-label">${this._escape(targetAgeNote)}</span>` : ""}
                <span class="forecast-power">${idlePowerSourceLabel}: <strong>${idlePowerKw !== null ? this._fmt(idlePowerKw,2,true) + " kW" : "Pendiente de configurar"}</strong></span>
              </div>
            ` : `<div class="forecast-time"><span class="forecast-caption">TIEMPO ESTIMADO DE CARGA</span><strong>—</strong><span class="soc-progress-label">Configura un objetivo de batería para calcular el tiempo necesario.</span></div>`}
          </section>` : `          <div class="latest mode-${displayMode}">
            <div class="latest-heading">
              <div><div class="section-title">${currentPaused ? "Sesión pausada" : current ? "Sesión en curso" : "Última carga"}</div>${current?.public_end_observed_at ? '<div class="chart-subtitle">Transferencia detenida · esperando desconexión o reanudación</div>' : publicTelemetryUnconfirmed ? '<div class="chart-subtitle">Sesión abierta · esperando nueva telemetría</div>' : current && !currentPaused ? '<div class="chart-subtitle">Datos en actualización</div>' : currentPaused ? '<div class="chart-subtitle">La carga está temporalmente detenida</div>' : ""}</div>
              <div class="session-context"><span class="session-state ${currentPaused ? "paused" : ""}">${currentPaused ? "EN PAUSA" : current ? "EN CURSO" : (costStatus === "partial" ? "COSTE PARCIAL" : "RESUMEN")}</span>${current ? `<span class="session-category">${this._escape(categoryLabels[categoryOf(current)] || "Sin clasificar")}</span>` : ""}</div>
            </div>
            <div class="rings ${current ? "rings-live session-rings" : "rings-compact"}">${this._socRing(socStart, energyRecord?.soc_start_quality === "provisional" ? "Batería inicial · provisional" : energyRecord?.soc_start_quality === "early_observation" ? "Batería inicial · aproximada" : "Batería inicial")} ${current ? `<div class="session-soc-delta" aria-label="${sessionSocDelta === null ? "Aumento de batería no disponible" : this._escape(sessionSocDeltaLabel + " puntos porcentuales")}"><strong>${this._escape(sessionSocDeltaLabel)}</strong><span>PUNTOS</span></div>` : ""}${this._socRing(current ? (progressSoc ?? (validSocValue ? currentSoc : null)) : displaySocEnd, current ? (progressSoc === null && validSocValue ? "Último SOC" : progressSocIsEstimated ? "Batería estimada" : "Batería actual") : "Batería final")}</div>
            ${targetSocConfigured ? `<div class="soc-progress-wrap"><div class="target-soc progress-target-heading"><span>OBJETIVO DE CARGA</span><strong class="soc-progress-target">${validTargetSoc ? this._fmt(targetSoc,0) + "%" : "—"}</strong></div><div class="soc-progress-line">${socTargetBar(progressSoc, completedSession ? "Batería final" : progressSocIsEstimated ? "Batería estimada" : "Batería actual", validSessionStartSoc ? socStart : null)}</div><div class="soc-progress-label ${liveSession ? "live-countdown" : ""}">${this._escape(completedSession ? targetProgressLabel : ((liveSession || countdownCanRun || countdownLabel) ? countdownLabel : targetProgressLabel))}</div></div>` : ""}
            <div class="session-energy session-overview"><div class="session-power-reading"><strong>${publicPowerDisplayFallback ? this._fmt(lastPublicPower,2,true) : chargingPowerKw === null ? "—" : this._fmt(chargingPowerKw,2,true)} <small>kW</small></strong><span>${publicPowerDisplayFallback ? "ÚLTIMA POTENCIA · " + this._escape(ageText(lastPublicPowerAge)) : "POTENCIA ACTUAL"}</span></div><div class="session-energy-reading"><strong>${publicEstimateFallback ? "≈ " + this._fmt(publicEstimate,2) : energy === null ? "—" : this._fmt(energy,2)} <small>${publicEstimateFallback ? "kWh" : this._escape(energyUnit)}</small></strong><span>${publicEstimateFallback ? estimateLabel(energyRecord) : publicEnergyRecord ? "ENERGÍA REGISTRADA · VEHÍCULO" : "ENERGÍA ENTREGADA"}</span>${publicEstimate !== null ? `<span title="${this._escape(estimateDescription(energyRecord))}">${publicEstimateFallback ? this._escape(estimateDescription(energyRecord)) : "≈ " + this._fmt(publicEstimate,2) + " kWh · " + estimateLabel(energyRecord)}</span>` : ""}</div><div class="session-cost-reading">
                <div class="metric-value-row"><strong>${cost !== null ? this._fmt(cost,2) + " " + (currency === "EUR" ? "€" : currency) : (hasKnownCost ? this._fmt(knownCost,2) + " " + (currency === "EUR" ? "€" : currency) : "—")}</strong><em class="cost-badge ${record.status === "completed" && cost !== null ? "final" : hasKnownCost ? (costStatus === "partial" ? "partial" : "provisional") : "unknown"}">${record.status === "completed" && cost !== null ? "Final" : hasKnownCost ? (costStatus === "partial" ? "Parcial" : "Provisional") : "Sin cálculo"}</em></div>
                <span>Coste total</span>
              </div></div>
            ${current && !currentPaused && (socRate !== null || rangeRate !== null) ? `<div class="charge-rate-strip" aria-label="Velocidad real de carga">${socRate !== null ? `<div class="charge-rate-item"><strong>${this._fmt(socRate,1)}</strong><span>SOC/h</span></div>` : ""}${rangeRate !== null ? `<div class="charge-rate-item"><strong>${this._fmt(rangeRate,1)}</strong><span>km/h de autonomía</span></div>` : ""}</div>` : ""}
            <div class="metrics session-detail-grid">
              <div class="dates"><div class="date session-start">Inicio<b>${start}</b></div><div class="date session-end">${record.public_end_observed_at && !current ? "Fin observado" : "Fin"}<b>${current && !record.ended_at ? "En curso" : end}</b></div></div>
              <div class="metric session-duration"><strong>${this._duration(displayedDuration)}</strong><span>${durationLabelFor(durationBasis)}</span></div>
              <div class="metric tariff-metric"><strong>${tariffPriceLabel}</strong><span ${tariffEntries.length === 1 ? "data-ct-literal" : ""}>${tariffNameLabel}</span></div>
            </div>
            ${durationDetails}
            ${!current && Number(record.public_consolidation_delay_seconds) >= 60 ? `<div class="row-sub" title="El cierre se confirma al recibir la desconexión del vehículo. El tiempo efectivo no incluye pausas.">Consolidada: ${this._date(record.completed_at)}</div>` : ""}
            ${showManualFinalize ? '<div class="manual-finalize"><button class="manual-finalize-button" type="button"' + (canManualFinalize ? "" : " disabled") + '>Confirmar y guardar carga</button><span>' + (canManualFinalize ? "La carga está detenida. Confirma para guardar esta sesión en el histórico." : "Esperando señales de carga en OFF y una lectura válida de potencia igual a 0 W.") + '</span></div>' : ""}
            ${costStatus === "partial" ? '<div class="session-footnote">El importe mostrado solo incluye la parte del consumo con precio conocido; el coste final puede variar.</div>' : ""}
          </div>`}
          ${displayMode !== "compact" ? `<section class="battery-health" aria-label="Salud estimada de batería"><div class="battery-health-head"><strong>Salud de batería</strong><span class="battery-health-state">${this._escape(healthConfidenceLabel)}</span></div><div class="battery-health-grid"><div class="battery-health-item"><strong>${batteryHealthSoh === null ? "—" : (healthAssumed?"≈ ":"")+this._fmt(batteryHealthSoh,1) + "%"}</strong><span>${healthBms?"SOH del BMS":healthAssumed?"SOH orientativo":"SOH estimado"}</span></div><div class="battery-health-item"><strong>${batteryHealthCapacity === null ? "—" : this._fmt(batteryHealthCapacity,2) + " kWh"}</strong><span>Capacidad estimada</span></div><div class="battery-health-item"><strong>${batteryHealthDegradation === null ? "—" : this._fmt(batteryHealthDegradation,2) + " kWh"}</strong><span>${healthAssumed?"Diferencia orientativa":"Pérdida estimada"}</span></div></div>${healthMethod&&batteryHealthSoh!==null?`<div class="battery-health-note"><b>${this._escape(healthMethodLabel)}</b>${healthSohRange?` · Rango orientativo: ${this._fmt(healthSohRange[0],1)}–${this._fmt(healthSohRange[1],1)} %`:""}${health.nominal_within_range===true?" · La capacidad nominal está dentro del rango.":""}</div>`:""}${this._chartInfo("battery-health","Información sobre salud de batería",`<div class="battery-health-note">${batteryHealthSamples} de ${batteryHealthTotalSessions} sesiones analizadas válidas. Las estimaciones requieren al menos 3 sesiones independientes comparables. Los datos del BMS prevalecen cuando están disponibles.</div>${healthBms&&health.bms_observed_at?`<p>Última lectura BMS: ${this._escape(this._date(health.bms_observed_at))}.</p>`:""}${healthCapacityRange?`<p>Capacidad orientativa: ${this._fmt(healthCapacityRange[0],2)}–${this._fmt(healthCapacityRange[1],2)} kWh. Sensibilidad a la resolución del SOC, dispersión y, si procede, eficiencia supuesta (±10 puntos, limitada al intervalo 70–100 %). No es un intervalo de confianza estadístico.</p>`:""}${healthAssumed&&Number.isFinite(health.efficiency_assumption)?`<p>Eficiencia configurada: ${this._fmt(100*health.efficiency_assumption,0)} %. Sin energía neta medida, no se puede separar pérdida de capacidad y pérdidas de carga.</p>`:""}${Number.isFinite(health.dispersion_pct)?`<p>Dispersión robusta: ${this._fmt(health.dispersion_pct,1)} % · Periodo de muestra: ${this._fmt(health.sample_span_days,0)} días.</p>`:""}${Number.isFinite(health.relative_capacity_trend_pct)?`<p>Tendencia relativa entre grupos de muestras: ${this._fmt(health.relative_capacity_trend_pct,1)} %. Puede variar por temperatura o recalibración; no demuestra degradación irreversible.</p>`:""}${Object.keys(batteryHealthRejected).length ? `<div class="battery-health-note">Sesiones descartadas: ${Object.entries(batteryHealthRejected).map(([reason,count]) => `${Number(count)} × ${this._escape(chargeTrackHealthRejection(reason))}`).join(" · ")}</div>` : ""}`)}${batteryHealthCapacityAboveReference ? `<div class="battery-health-warning" role="status">La capacidad estimada supera la referencia configurada${batteryHealthReferenceCapacity !== null ? ` (${this._fmt(batteryHealthReferenceCapacity,2)} kWh)` : ""}. Comprueba los datos; el SoH central se limita al 100 %, pero el rango de sensibilidad no se recorta.</div>` : ""}</section>` : ""}
          ${chargingCurveMarkup}
          ${vampireDrainMarkup}
          ${energyEfficiencyMarkup}
          ${rangeChartMarkup}
          ${consumptionChartMarkup}
          ${displayMode !== "compact" ? `<div class="charts">
            <section class="chart-card" aria-label="Energía por carga">
              <div class="chart-title">Energía por carga <span class="chart-subtitle">kWh · últimas ${chartRows.length}</span></div>
              ${chartRows.length ? `<div class="chart-plot"><div class="chart-y-axis"><span>${this._fmt(maxEnergy,1)}</span><span>${this._fmt(maxEnergy*0.75,1)}</span><span>${this._fmt(maxEnergy*0.5,1)}</span><span>${this._fmt(maxEnergy*0.25,1)}</span><span>0</span></div><div class="bars" data-bar-chart="energy">${chartRows.map((item,index) => {
                const value = reportedEnergy(item);
                const sourceLabel=energySourceLabel(item)+(item.location_type === "public" && deliveredEnergy(item) === null && item.energy_measurement_status === "partial" ? " · parcial" : "");
                const height = Math.max(4, value / maxEnergy * 88);
                const label = item.started_at ? new Intl.DateTimeFormat(this._hass?.locale?.language || this._hass?.language || "es-ES", { day:"2-digit", month:"2-digit",timeZone:chargeTrackTimeZone(this._hass) }).format(new Date(item.started_at)) : "—";
                return `<div class="bar-wrap" role="button" tabindex="0" data-bar-key="${this._escape(String(historyProfileId||e.history||"")+":"+String(item.session_id || item.started_at || index))}" data-bar-date="${this._escape(this._date(item.started_at))}" data-bar-value="${this._escape(this._fmt(value,2)+" kWh")}" data-bar-source="${this._escape(sourceLabel)}" aria-label="${this._escape(label + " · " + this._fmt(value,2) + " kWh · " + sourceLabel)}"><div class="bar" style="height:${height}px"></div><span class="bar-label" data-sparse="${index === 0 || index === chartRows.length - 1 || (index % 2 === 0 && index < chartRows.length - 2) ? "show" : "hide"}">${this._escape(label)}</span></div>`;
              }).join("")}${trendlineMarkup(chartRows, reportedEnergy, maxEnergy, "#0a84ff")}<div class="bar-chart-tooltip" role="status" aria-live="polite" hidden></div></div></div>` : '<div class="chart-empty">Aún no hay datos de energía suficientes</div>'}
              ${this._chartInfo("energy-per-charge","Información sobre energía por carga",`Energía de cada sesión: contador validado o ticket; sin ellos, telemetría registrada (puede ser parcial)${chartRows.length >= 2 ? " · La línea discontinua muestra la tendencia lineal" : ""}. Toca una barra o pasa el cursor para ver su valor.`)}
            </section>
            <section class="chart-card" aria-label="Coste por carga">
              <div class="chart-title">Coste por carga <span class="chart-subtitle">${this._escape(currencyLabel)} · últimas ${costRows.length}</span></div>
              ${costRows.length ? `<div class="chart-plot"><div class="chart-y-axis"><span>${this._fmt(maxCost,2)}</span><span>${this._fmt(maxCost*0.75,2)}</span><span>${this._fmt(maxCost*0.5,2)}</span><span>${this._fmt(maxCost*0.25,2)}</span><span>0</span></div><div class="bars" data-bar-chart="cost">${costRows.map((item,index) => {
                const value = historyCost(item);
                const height = Math.max(4, value / maxCost * 88);
                const label = item.started_at ? new Intl.DateTimeFormat(this._hass?.locale?.language || this._hass?.language || "es-ES", { day:"2-digit", month:"2-digit",timeZone:chargeTrackTimeZone(this._hass) }).format(new Date(item.started_at)) : "—";
                const partial = historyCostPartial(item);
                return `<div class="bar-wrap" role="button" tabindex="0" data-bar-key="${this._escape(String(historyProfileId||e.history||"")+":"+String(item.session_id || item.started_at || index))}" data-bar-date="${this._escape(this._date(item.started_at))}" data-bar-value="${this._escape(this._fmt(value,2)+" "+currencyLabel)}" data-bar-source="${partial ? "Coste parcial" : item.location_type === "public" ? "Coste público introducido" : "Coste consolidado"}" aria-label="${this._escape(label + " · " + this._fmt(value,2) + " " + currencyLabel + (partial ? " · parcial" : ""))}"><div class="bar cost" style="height:${height}px;opacity:${partial ? ".45" : ".82"}"></div><span class="bar-label" data-sparse="${index === 0 || index === costRows.length - 1 || (index % 2 === 0 && index < costRows.length - 2) ? "show" : "hide"}">${this._escape(label)}</span></div>`;
              }).join("")}${trendlineMarkup(costRows, historyCost, maxCost, "#30d158")}<div class="bar-chart-tooltip" role="status" aria-live="polite" hidden></div></div></div>` : '<div class="chart-empty">Sin costes calculables todavía</div>'}
              ${this._chartInfo("cost-per-charge","Información sobre coste por carga",`Los costes parciales se muestran atenuados${costRows.length >= 2 ? " · La línea discontinua muestra la tendencia lineal" : ""}. Toca una barra o pasa el cursor para ver su valor.`)}
            </section>
          </div>` : ""}
          ${chargingAnalyticsMarkup}
          ${segmentedAnalyticsMarkup}
          ${historyFilterMarkup}
          ${displayMode === "complete" && rows.length ? rows.map(item => {
            const itemEnergy = reportedEnergy(item);
            const itemRawEnergy = rawSessionEnergy(item);
            const itemDelivered = deliveredEnergy(item);
            const isPublicSession = item.location_type === "public";
            const itemCost = historyCost(item);
            const energyValid = itemEnergy !== null;
            const itemEstimate = estimatedPublicEnergy(item);
            const itemEstimateFallback = !energyValid && itemEstimate !== null;
            const energyCoverage = Number(item.energy_coverage_pct);
            const energyMeasurementLabel = isPublicSession
              ? (itemRawEnergy === null
                ? "Medición no disponible"
                : (item.energy_measurement_status === "partial"
                  ? "Medición parcial" + (Number.isFinite(energyCoverage) ? " · cobertura " + this._fmt(energyCoverage,1) + "%" : "")
                  : (item.energy_measurement_status === "complete" ? "Medición completa" : "Medición no disponible")))
              : "";
            const costValid = itemCost !== null && Number.isFinite(itemCost) && itemCost >= 0;
            const socValid = item.soc_start != null && item.soc_end != null && Number.isFinite(Number(item.soc_start)) && Number.isFinite(Number(item.soc_end));
            const socDelta = socValid ? Number(item.soc_end) - Number(item.soc_start) : null;
            const socDeltaValid = socDelta !== null && Number.isFinite(socDelta) && socDelta >= 0;
            const sessionId = item.session_id || item.started_at;
            const locationType = ["domestic", "public"].includes(item.location_type) ? item.location_type : "unknown";
            const locationLabel = locationType === "domestic" ? "Doméstica" : locationType === "public" ? "Pública" : "Sin clasificar";
            const typeLabel = locationType === "unknown" ? locationLabel : locationLabel + (["ac","dc"].includes(item.charging_type) ? " · " + item.charging_type.toUpperCase() : " · Tipo pendiente");
            const itemDuration = sessionDuration(item);
            const itemEfficiency = sessionEfficiency(item);
            const itemCategory = categoryOf(item);
            const receiptKey = String(historyProfileId) + ":" + String(sessionId);
            const locationControl = canEditHistory && historyProfileId && sessionId ? `<label class="session-location-control">Ubicación · ${locationLabel}${item.location_manually_corrected ? " · Corregida manualmente" : ""}<select class="session-location-select" data-session-id="${this._escape(String(sessionId))}" data-location-type="${locationType}" aria-label="Corregir tipo de carga">${locationType === "unknown" ? '<option value="unknown" selected disabled>Sin clasificar</option>' : ""}<option value="domestic" ${locationType === "domestic" ? "selected" : ""}>Doméstica</option><option value="public" ${locationType === "public" ? "selected" : ""}>Pública</option></select></label>` : "";
            const chargingType = ["ac","dc"].includes(item.charging_type) ? item.charging_type : "unknown";
            const chargingTypeControl = canEditHistory && historyProfileId && sessionId && item.status === "completed" && item.ended_at && locationType !== "unknown"
              ? `<label class="session-location-control">Tipo AC/DC${item.charging_type_manually_corrected ? " · Corregido manualmente" : ""}<select class="session-charging-type-select" data-session-id="${this._escape(String(sessionId))}" data-charging-type="${chargingType}" aria-label="Corregir tipo AC/DC"><option value="unknown" ${chargingType === "unknown" ? "selected" : ""}>Tipo pendiente</option><option value="ac" ${chargingType === "ac" ? "selected" : ""}>AC</option><option value="dc" ${chargingType === "dc" ? "selected" : ""}>DC</option></select></label>` : "";
            const publicCostControl = canEditHistory && historyProfileId && sessionId && isPublicSession
              ? `<div class="public-cost-control"><label for="public-cost-${this._escape(String(sessionId))}">Coste público (€)</label><input id="public-cost-${this._escape(String(sessionId))}" class="public-cost-input" type="text" inputmode="decimal" placeholder="Pendiente" value="${this._escape(String(this._publicCostDrafts?.get(receiptKey) ?? item.public_cost_eur ?? ""))}" data-session-id="${this._escape(String(sessionId))}" aria-label="Coste de esta carga pública en euros"><button class="public-cost-save" type="button" data-session-id="${this._escape(String(sessionId))}">Guardar</button><span class="public-cost-note">Importe opcional; déjalo vacío y guarda para borrar el coste.</span></div>`
              : "";
            const savedReceiptEnergy = publicReceiptEnergy(item);
            const receiptValue = this._publicReceiptDrafts?.get(receiptKey) ?? savedReceiptEnergy ?? "";
            const publicReceiptControl = canEditHistory && historyProfileId && sessionId && isPublicSession && item.status === "completed" && item.ended_at
              ? `<div class="public-cost-control public-receipt-control"><label for="public-receipt-${this._escape(String(sessionId))}">Energía entregada (kWh)</label><span class="public-receipt-saved" role="status">${savedReceiptEnergy === null ? "Sin ticket guardado" : "Guardado: " + this._fmt(savedReceiptEnergy,2) + " kWh"}</span><input id="public-receipt-${this._escape(String(sessionId))}" class="public-receipt-input" type="text" inputmode="decimal" placeholder="Ticket" value="${this._escape(String(receiptValue))}" data-session-id="${this._escape(String(sessionId))}" aria-label="Energía entregada por el cargador según ticket"><button class="public-receipt-save" type="button" data-session-id="${this._escape(String(sessionId))}">Guardar kWh</button><span class="public-cost-note">Ticket opcional; vacío y guardar lo elimina. ${validPublicMeter(item) ? "Se prioriza el contador validado." : "Se utiliza en el histórico, estadísticas y coste/kWh; eficiencia si hay SOC inicial y final."}</span></div>`
              : "";
            return `
            <div class="row">
              <div class="row-main"><div class="row-date">${this._date(item.started_at)}</div><div class="row-type ${categoryClass(itemCategory)}">${this._escape(typeLabel)}${item.location_manually_corrected || item.charging_type_manually_corrected ? " · Corregida" : ""}</div><div class="row-sub">${socValid ? this._fmt(item.soc_start,1,true)+"% → "+this._fmt(item.soc_end,1,true) + "%" : "SOC no registrado"}${item.soc_start_quality === "provisional" || item.soc_end_quality === "provisional" ? " · SOC provisional" : item.soc_start_quality === "early_observation" ? " · SOC inicial aproximado" : ""}</div></div>
              <div class="row-stats"><div class="row-value">${energyValid ? this._fmt(itemEnergy,2)+" kWh" : itemEstimateFallback ? "≈ "+this._fmt(itemEstimate,2)+" kWh" : "—"}<small>${itemEstimateFallback ? "Est. batería" : energySourceLabel(item)}</small></div><div class="row-value">${costValid ? this._fmt(itemCost,2)+" "+this._escape(historyCostCurrency(item) === "EUR" ? "€" : historyCostCurrency(item)==="UNKNOWN"?"(divisa no registrada)":historyCostCurrency(item)) : "—"}<small class="${historyCostPartial(item) ? "cost-partial" : ""}">${historyCostPartial(item) ? "Coste parcial" : (costValid ? "Coste" : "Sin coste")}</small></div></div>
              <div class="row-secondary-metrics"><span><small>${durationLabelFor(durationBasisFor(item))}</small><b>${itemDuration===null?"—":this._duration(itemDuration)}</b></span><span><small>Eficiencia${itemEfficiency?.estimated===true?" est.":itemEfficiency?.estimated===false?" medida":itemEfficiency?" s/m":""}</small><b>${pct(itemEfficiency?.pct)}</b></span></div>
              <div class="row-energy-label">${socDeltaValid ? "Incremento de batería · +" + this._fmt(socDelta,1,true) + "%" : "Incremento no calculable"}</div><div class="row-energy" role="img" aria-label="${socDeltaValid ? "Incremento de batería " + this._fmt(socDelta,1,true) + "%" : "Incremento de batería no disponible"}"><span style="width:${socDeltaValid ? Math.max(0,Math.min(100,socDelta)) : 0}%"></span></div>
              <details class="history-editor" data-editor-key="${this._escape(receiptKey)}" ${openHistoryEditors.has(receiptKey) ? "open" : ""}>
                <summary>${isPublicSession && historyProfileId && canEditHistory ? "Detalles y editar ticket" : "Detalles de la carga"}</summary>
                <div class="history-editor-body">
                  <div class="row-sub">${item.public_end_observed_at ? "Fin observado" : item.domestic_transfer_end_at ? "Desconexión o fin de sesión" : "Fin"}: ${this._date(item.ended_at || item.completed_at)}</div>${item.domestic_transfer_end_at ? `<div class="row-sub">Fin de transferencia: ${this._date(item.domestic_transfer_end_at)}</div><div class="row-sub">Consolidada: ${this._date(item.completed_at || item.ended_at)}</div>` : ""}${Number(item.public_consolidation_delay_seconds) >= 60 ? `<div class="row-sub">Consolidada: ${this._date(item.completed_at)}</div>` : ""}
                  ${["effective","effective_partial"].includes(durationBasisFor(item)) && nonnegative(item.session_elapsed_seconds ?? matchingComparison(item)?.session_elapsed_seconds)!==null ? `<div class="row-sub">Tiempo de sesión (incluidas pausas): ${this._duration(nonnegative(item.session_elapsed_seconds ?? matchingComparison(item)?.session_elapsed_seconds)/60)}${durationBasisFor(item)==="effective_partial"?" · Registro parcial del tiempo efectivo":""}</div>` : ""}
                  ${energyMeasurementLabel ? `<div class="row-sub energy-measurement-${item.energy_measurement_status}">${itemDelivered !== null ? "Telemetría del vehículo · " + (itemRawEnergy === null ? "" : this._fmt(itemRawEnergy,2) + " kWh · ") : ""}${energyMeasurementLabel}</div>` : ""}
                  ${itemEstimate !== null ? `<div class="row-sub" title="${this._escape(estimateDescription(item))}">≈ ${this._fmt(itemEstimate,2)} kWh · ${item.public_estimated_battery_energy_status === "partial" ? "Estimación hasta último SOC" : "Batería estimada por SOC"}</div>` : ""}
                  ${locationControl}${chargingTypeControl}${publicCostControl}${publicReceiptControl}
                </div>
              </details>
            </div>`;
          }).join("") : (displayMode === "complete" ? (orphanComparisons.length?'<div class="history-empty">Consulta las sesiones disponibles sólo en estadísticas.</div>':completedSessions.length?'<div class="history-empty">No hay cargas que coincidan con los filtros.</div>':'<div class="history-empty">Aún no hay cargas consolidadas.<br>Cuando finalice tu primera sesión, aparecerá aquí el resumen.</div>') : "")}
          ${displayMode==="complete"&&rows.length<filteredRows.length?`<button class="history-more" type="button">Mostrar más · ${rows.length} de ${filteredRows.length}</button>`:""}
          ${legacyComparisonMarkup}
          ${displayMode !== "compact" && diagnostic ? `<div class="diagnostic">${this._escape(diagnostic)}</div>` : ""}
        </div>
      </ha-card>`);
    const stateSceneImage = typeof this.shadowRoot.querySelector === "function"
      ? this.shadowRoot.querySelector(".state-scene-image") : null;
    if (previousStateSceneImage && stateSceneImage && previousStateSceneImage !== stateSceneImage &&
        previousStateSceneImageSrc === (stateSceneImage.getAttribute?.("src") || stateSceneImage.src)) {
      previousStateSceneImage.setAttribute?.("alt",stateSceneImage.getAttribute?.("alt")||"");
      stateSceneImage.replaceWith(previousStateSceneImage);
    }
    let customVehicleImage = typeof this.shadowRoot.querySelector === "function"
      ? this.shadowRoot.querySelector(".vehicle-image.custom") : null;
    if (previousVehicleImage && customVehicleImage && previousVehicleImage !== customVehicleImage &&
        previousVehicleImageSrc === (customVehicleImage.getAttribute?.("src") || customVehicleImage.src)) {
      customVehicleImage.replaceWith(previousVehicleImage);
      customVehicleImage = previousVehicleImage;
    }
    this._bindRangeChartInteractions();
    this._bindConsumptionChartInteractions();
    this._bindChartPeriodSelectors();
    if(focusedChartPeriod) {
      const button = [...this.shadowRoot.querySelectorAll("button[data-chart-kind][data-chart-period]")].find(el=>el.dataset.chartKind===focusedChartPeriod.chartKind&&el.dataset.chartPeriod===focusedChartPeriod.chartPeriod);
      if(button && this.shadowRoot.activeElement!==button) button.focus({preventScroll:true});
    }
    if(previousCurvePick?.session === this._curveSession) this._curvePicked = previousCurvePick;
    this._bindChargingCurveInteractions();
    this._barPicked=previousBarPick;
    this._bindSessionBarInteractions();
    if(focusedInfoKey){const info=[...this.shadowRoot.querySelectorAll(".chart-info")].find(el=>el.dataset.infoKey===focusedInfoKey);const summary=info?.querySelector("summary");if(summary && this.shadowRoot.activeElement!==summary) summary.focus({preventScroll:true});}
    if (editingField) {
      const field = [...this.shadowRoot.querySelectorAll(".public-cost-input,.public-receipt-input")].find(el =>
        el.className === editingField.className && el.dataset.sessionId === editingField.sessionId &&
        el.closest?.(".history-editor")?.dataset.editorKey === editingField.editorKey);
      if (field && field.closest?.(".history-editor")?.open) {
        if(this.shadowRoot.activeElement!==field) field.focus({preventScroll:true});
        field.setSelectionRange?.(editingField.selectionStart, editingField.selectionEnd);
      }
    }
    this.shadowRoot.querySelectorAll("[data-analytics-period]").forEach(button=>this._listenRender(button,"click",()=>{
      this._analyticsPeriod=button.dataset.analyticsPeriod;this._render();
    }));
    this.shadowRoot.querySelectorAll("[data-analytics-metric]").forEach(button=>this._listenRender(button,"click",()=>{
      this._analyticsMetric=button.dataset.analyticsMetric;this._render();
    }));
    const analyticsBucket=this.shadowRoot.querySelector(".analytics-bucket-select");
    if(analyticsBucket)this._listenRender(analyticsBucket,"change",()=>{
      if(this._analyticsPeriod==="month")this._analyticsMonth=analyticsBucket.value;
      else this._analyticsYear=analyticsBucket.value;
      this._render();
    });
    const historyTypeFilter=this.shadowRoot.querySelector(".history-type-filter");
    if(historyTypeFilter)this._listenRender(historyTypeFilter,"change",()=>{
      this._historyType=historyTypeFilter.value;this._historyVisible=maxHistory;this._render();
    });
    const historyPeriodFilter=this.shadowRoot.querySelector(".history-period-filter");
    if(historyPeriodFilter)this._listenRender(historyPeriodFilter,"change",()=>{
      this._historyPeriod=historyPeriodFilter.value;this._historyVisible=maxHistory;this._render();
    });
    const historyMore=this.shadowRoot.querySelector(".history-more");
    if(historyMore)this._listenRender(historyMore,"click",()=>{
      this._historyVisible=Math.max(maxHistory,this._historyVisible||maxHistory)+maxHistory;this._render();
    });
    this.shadowRoot.querySelectorAll(".public-cost-input").forEach(input => {
      this._listenRender(input,"input", () => {
        this._publicCostDrafts ??= new Map();
        this._publicCostDrafts.set(String(historyProfileId) + ":" + input.dataset.sessionId, input.value);
        input.setCustomValidity("");
      });
    });
    this.shadowRoot.querySelectorAll(".public-cost-save").forEach(button => {
      if (!this._renderListeners && button.dataset.chargeTrackBound) return;
      button.dataset.chargeTrackBound = "true";
      this._listenRender(button,"click", async () => {
        if (button.disabled || !this._hass || typeof this._hass.callWS !== "function") return;
        const sessionId = button.dataset.sessionId;
        const input = this.shadowRoot.querySelector(`.public-cost-input[data-session-id="${sessionId}"]`);
        if (!input) return;
        const raw = input.value.trim();
        const cost = parseDecimalInput(raw);
        if (cost !== null && (!Number.isFinite(cost) || cost < 0)) {
          input.setCustomValidity(chargeTrackText("Introduce un importe válido igual o superior a 0 €.",this._hass));
          input.reportValidity?.();
          return;
        }
        input.setCustomValidity("");
        button.disabled = true;
        try {
          await this._hass.callWS({
            type: "ev_charge_tracker/set_public_session_cost",
            entry_id: historyProfileId,
            session_id: sessionId,
            cost_eur: cost,
          });
          this._publicCostDrafts?.delete(String(historyProfileId) + ":" + sessionId);
          button.disabled = false;
          this._render();
        } catch (_) {
          button.disabled = false;
        }
      });
    });
    this.shadowRoot.querySelectorAll(".public-receipt-input").forEach(input => {
      this._listenRender(input,"input", () => {
        this._publicReceiptDrafts ??= new Map();
        this._publicReceiptDrafts.set(String(historyProfileId) + ":" + input.dataset.sessionId, input.value);
        input.setCustomValidity("");
      });
    });
    this.shadowRoot.querySelectorAll(".public-receipt-save").forEach(button => {
      this._listenRender(button,"click", async () => {
        if (button.disabled || !this._hass || typeof this._hass.callWS !== "function") return;
        const sessionId = button.dataset.sessionId;
        const input = button.closest?.(".public-receipt-control")?.querySelector(".public-receipt-input");
        if (!input) return;
        const raw = input.value.trim();
        const value = parseDecimalInput(raw);
        if (value !== null && (!Number.isFinite(value) || value <= 0)) {
          input.setCustomValidity(chargeTrackText("Introduce los kWh positivos del ticket o deja el campo vacío.",this._hass));
          input.reportValidity?.();
          return;
        }
        input.setCustomValidity("");
        button.disabled = true;
        try {
          await this._hass.callWS({
            type:"ev_charge_tracker/set_public_session_receipt_energy", entry_id:historyProfileId,
            session_id:sessionId, energy_kwh:value,
          });
          this._publicReceiptDrafts?.delete(String(historyProfileId) + ":" + sessionId);
          button.disabled = false;
          this._render();
        } catch (_) {
          button.disabled = false;
          input.setCustomValidity(chargeTrackText("No se ha podido guardar la energía del ticket.",this._hass));
          input.reportValidity?.();
        }
      });
    });
    this.shadowRoot.querySelectorAll(".session-location-select").forEach(select => {
      if (!this._renderListeners && select.dataset.chargeTrackBound) return;
      select.dataset.chargeTrackBound = "true";
      this._listenRender(select,"change", async () => {
        if (!this._hass || typeof this._hass.callWS !== "function") return;
        const previous = select.dataset.locationType || "";
        select.disabled = true;
        try {
          await this._hass.callWS({
            type: "ev_charge_tracker/correct_session_location",
            entry_id: historyProfileId,
            session_id: select.dataset.sessionId,
            location_type: select.value,
          });
          select.dataset.locationType = select.value;
          select.disabled = false;
          this._render();
        } catch (_) {
          select.value = previous;
          select.disabled = false;
        }
      });
    });
    this.shadowRoot.querySelectorAll(".session-charging-type-select").forEach(select => {
      if (!this._renderListeners && select.dataset.chargeTrackBound) return;
      select.dataset.chargeTrackBound = "true";
      this._listenRender(select,"change", async () => {
        if (select.disabled || !this._hass || typeof this._hass.callWS !== "function" || !historyProfileId) return;
        const previous = select.dataset.chargingType;
        const chosen = select.value;
        if (chosen === previous) return;
        select.setCustomValidity?.("");
        select.disabled = true;
        try {
          const result = await this._hass.callWS({
            type:"ev_charge_tracker/correct_session_charging_type",
            entry_id:historyProfileId, session_id:select.dataset.sessionId, charging_type:chosen,
          });
          if (result?.success !== true) throw new Error("Unconfirmed classification");
          select.dataset.chargingType = chosen;
          select.disabled = false;
          this._render();
        } catch (_) {
          select.value = previous;
          select.disabled = false;
          select.setCustomValidity?.(chargeTrackText("No se ha podido guardar el tipo AC/DC. Inténtalo de nuevo.",this._hass));
          select.reportValidity?.();
        }
      });
    });
    const manualFinalizeButton = typeof this.shadowRoot.querySelector === "function"
      ? this.shadowRoot.querySelector(".manual-finalize-button") : null;
    if (manualFinalizeButton && canManualFinalize) {
      this._listenRender(manualFinalizeButton,"click", async () => {
        if (manualFinalizeButton.disabled || !this._hass || typeof this._hass.callService !== "function" || !e.manual_finalize) return;
        manualFinalizeButton.disabled = true;
        manualFinalizeButton.textContent = chargeTrackText("Guardando carga…",this._hass);
        try {
          await this._hass.callService("button", "press", { entity_id: e.manual_finalize });
        } catch (_) {
          manualFinalizeButton.disabled = false;
          manualFinalizeButton.textContent = chargeTrackText("Reintentar confirmación",this._hass);
        }
      }, { once: true });
    }
    if (customVehicleImage && !customVehicleImage.dataset?.chargeTrackErrorHandler) {
      if (customVehicleImage.dataset) customVehicleImage.dataset.chargeTrackErrorHandler = "true";
      customVehicleImage.addEventListener("error", () => {
        customVehicleImage.replaceWith(this._createFallbackVehicle(fallbackMarkup));
      }, { once: true });
    }
    this._restoreReadingPosition(readingPosition);
  }

  _selectedChartPeriods() {
    const allowed = ["30d","3m","9m","1y","2y","3y","all"];
    const rangeDefault = allowed.includes(this.config?.range_history_period) ? this.config.range_history_period : "30d";
    const consumptionDefault = allowed.includes(this.config?.consumption_history_period) ? this.config.consumption_history_period : rangeDefault;
    return {
      rangePeriod: allowed.includes(this._rangePeriodOverride) ? this._rangePeriodOverride : rangeDefault,
      consumptionPeriod: allowed.includes(this._consumptionPeriodOverride) ? this._consumptionPeriodOverride : consumptionDefault
    };
  }
  _chartPeriodSelector(chart, period) {
    const choices = [["30d","30 d"],["3m","3 m"],["9m","9 m"],["1y","1 a"],["2y","2 a"],["3y","3 a"],["all","Todo"]];
    return '<div class="chart-period-selector" role="group" aria-label="Periodo de '+(chart === "range" ? "autonomía" : "consumo")+'">'+
      choices.map(([key,label])=>`<button type="button" data-chart-kind="${chart}" data-chart-period="${key}" aria-pressed="${key===period}">${label}</button>`).join("")+'</div>';
  }
  _bindChartPeriodSelectors() {
    for (const button of this.shadowRoot.querySelectorAll("button[data-chart-kind][data-chart-period]")) {
      this._listenRender(button,"click",()=>{
        const {chartKind,chartPeriod} = button.dataset;
        if (!["range","consumption"].includes(chartKind) || !["30d","3m","9m","1y","2y","3y","all"].includes(chartPeriod)) return;
        const selected = this._selectedChartPeriods();
        if (selected[chartKind+"Period"] === chartPeriod) return;
        if (chartKind === "range") {
          this._rangePeriodOverride = chartPeriod;
          this._rangeHistoryKey=null;this._rangeHistoryLoading=null;this._rangeHistory={};this._rangeHistoryError=false;
          if(this._rangeHistoryRetryTimer && typeof window?.clearTimeout==="function") window.clearTimeout(this._rangeHistoryRetryTimer);
          this._rangeHistoryRetryTimer=null;
        } else {
          this._consumptionPeriodOverride = chartPeriod;
          this._consumptionHistoryKey=null;this._consumptionHistoryLoading=null;this._consumptionHistoryCacheKey=null;this._consumptionHistory={};this._consumptionHistoryError=false;
          this._clearConsumptionHistoryRefresh();
        }
        this._render();
        this.shadowRoot.querySelector(`button[data-chart-kind="${chartKind}"][data-chart-period="${chartPeriod}"]`)?.focus({preventScroll:true});
      });
    }
  }

  async _loadRangeHistory(entities, period) {
    if (!this._hass || typeof this._hass.callWS !== "function") return;
    const ids = ["range", "range_estimated", "range_cltc", "range_cltc_estimated"]
      .map(key => entities[key])
      .filter((id, index, all) => id && all.indexOf(id) === index);
    if (!ids.length) return;
    const key = chargeTrackHistoryKey(this._hass,period,ids);
    if (this._rangeHistoryKey === key || this._rangeHistoryLoading === key) return;
    this._rangeHistoryCache ??= new Map();
    const cached = this._rangeHistoryCache.get(key);
    if (cached && Date.now()-cached.updatedAt<300000) {
      this._rangeHistory=cached.history;this._rangeHistoryKey=key;this._rangeHistoryError=false;this._rangeHistoryLoading=null;
      return;
    }
    this._rangeHistoryLoading = key;
    const days = {"30d":30,"3m":92,"9m":274,"1y":366,"2y":731,"3y":1096};
    const end = new Date();
    const start = period === "all"
      ? new Date("2000-01-01T00:00:00Z")
      : new Date(end.getTime() - days[period] * 86400000);
    const request = statisticId => this._hass.callWS({
      type: "recorder/statistics_during_period",
      start_time: start.toISOString(),
      end_time: end.toISOString(),
      statistic_ids: [statisticId],
      period: period === "all" ? "month" : "day",
      types: ["mean"]
    });

    try {
      // Query each entity independently: an external sensor without long-term
      // statistics must not prevent the other autonomy curves from rendering.
      const settled = await Promise.allSettled(ids.map(async id => {
        const result = await request(id);
        return [id, result?.[id] || []];
      }));
      // A slower request for an old period/profile must never overwrite a newer selection.
      if (this._rangeHistoryLoading !== key) return;

      const available = settled.filter(item => item.status === "fulfilled");
      this._rangeHistory = Object.fromEntries(available.map(item => item.value));
      if (available.length) {
        this._rangeHistoryCache.set(key,{history:this._rangeHistory,updatedAt:Date.now()});
        while(this._rangeHistoryCache.size>7) this._rangeHistoryCache.delete(this._rangeHistoryCache.keys().next().value);
      }
      this._rangeHistoryKey = key;
      this._rangeHistoryError = available.length === 0;
      this._rangeHistoryLoading = null;
      if (available.length === 0) {
        // Keep the error visible and retry later instead of caching a permanent failure.
        if (this._rangeHistoryRetryTimer && typeof window?.clearTimeout === "function") {
          window.clearTimeout(this._rangeHistoryRetryTimer);
        }
        if (typeof window?.setTimeout === "function") {
          this._rangeHistoryRetryTimer = window.setTimeout(() => {
            this._rangeHistoryRetryTimer = null;
            if (!this.isConnected || this.config?.display_mode === "compact") return;
            this._rangeHistoryKey = null;
            this._render();
          }, 30000);
        }
      } else if (this._rangeHistoryRetryTimer && typeof window?.clearTimeout === "function") {
        window.clearTimeout(this._rangeHistoryRetryTimer);
        this._rangeHistoryRetryTimer = null;
      }
      if (this.isConnected && this.config) this._render();
    } catch (error) {
      if (this._rangeHistoryLoading !== key) return;
      this._rangeHistory = {};
      this._rangeHistoryKey = key;
      this._rangeHistoryError = true;
      this._rangeHistoryLoading = null;
      if (this.isConnected && this.config) this._render();
      if (this._rangeHistoryRetryTimer && typeof window?.clearTimeout === "function") {
        window.clearTimeout(this._rangeHistoryRetryTimer);
      }
      if (typeof window?.setTimeout === "function") {
        this._rangeHistoryRetryTimer = window.setTimeout(() => {
          this._rangeHistoryRetryTimer = null;
          if (!this.isConnected || this.config?.display_mode === "compact") return;
          this._rangeHistoryKey = null;
          this._render();
        }, 30000);
      }
    } finally {
      if (this._rangeHistoryLoading === key) this._rangeHistoryLoading = null;
    }
  }

  _clearConsumptionHistoryRefresh() {
    if (this._consumptionHistoryRefreshTimer && typeof window?.clearTimeout === "function") window.clearTimeout(this._consumptionHistoryRefreshTimer);
    this._consumptionHistoryRefreshTimer = null;
  }

  _scheduleConsumptionHistoryRefresh(key, updatedAt = Date.now()) {
    this._clearConsumptionHistoryRefresh();
    if (!this.isConnected || !this.config || this.config.display_mode === "compact" || this.config.show_consumption_history !== true || typeof window?.setTimeout !== "function") return;
    const delay = Math.max(1000, CHARGETRACK_CONSUMPTION_HISTORY_TTL - (Date.now() - updatedAt));
    this._consumptionHistoryRefreshTimer = window.setTimeout(() => {
      this._consumptionHistoryRefreshTimer = null;
      if (!this.isConnected || !this.config || this.config.display_mode === "compact" || this.config.show_consumption_history !== true) return;
      const entities = this.config.entities || {};
      const ids = ["consumption_total_energy", "consumption_total_mileage", "consumption_six_week_average"].map(name => entities[name]).filter(Boolean);
      const period = this._selectedChartPeriods().consumptionPeriod;
      if (chargeTrackHistoryKey(this._hass,period,ids) !== key) return;
      this._consumptionHistoryKey = null;
      this._render();
    }, delay);
  }

  async _loadConsumptionHistory(entities, period) {
    const energyId = entities.consumption_total_energy, mileageId = entities.consumption_total_mileage;
    const averageId = entities.consumption_six_week_average || null;
    const ids = [energyId, mileageId, averageId].filter(Boolean);
    if (!energyId || !mileageId) {
      this._clearConsumptionHistoryRefresh();
      this._consumptionHistoryKey = null;
      this._consumptionHistoryLoading = null;
      return;
    }
    const hass = this._hass;
    if (!hass || typeof hass.callWS !== "function") return;
    const key = chargeTrackHistoryKey(this._hass,period,ids);
    if (this._consumptionHistoryKey === key || this._consumptionHistoryLoading === key) return;
    const cache = chargeTrackConsumptionHistoryCache(hass);
    if (!cache) return;
    const now = Date.now(), shared = cache.get(key);
    if (shared?.history && now - shared.updatedAt < CHARGETRACK_CONSUMPTION_HISTORY_TTL) {
      this._consumptionHistory = shared.history;
      this._consumptionHistoryCacheKey = key;
      this._consumptionHistoryLastUpdated = shared.updatedAt;
      this._consumptionHistoryError = shared.error === true;
      this._consumptionHistoryKey = key;
      this._consumptionHistoryLoading = null;
      this._scheduleConsumptionHistoryRefresh(key, shared.updatedAt);
      return;
    }
    this._consumptionHistoryLoading = key;
    this._clearConsumptionHistoryRefresh();
    const days = {"30d":30,"3m":92,"9m":274,"1y":366,"2y":731,"3y":1096};
    const end = new Date();
    const localMatches = this._consumptionHistoryCacheKey === key;
    const cached = shared?.history || (localMatches ? (this._consumptionHistory || {}) : {});
    const cachedAt = shared?.updatedAt || (localMatches ? this._consumptionHistoryLastUpdated : 0);
    const cacheFresh = Boolean(cachedAt && now - cachedAt < CHARGETRACK_CONSUMPTION_HISTORY_MAX_AGE);
    const start = cacheFresh ? new Date(end.getTime() - (period === "all" ? 95 : 3) * 86400000)
      : period === "all" ? new Date("2000-01-01T00:00:00Z") : new Date(end.getTime() - ((days[period] || 30)+CHARGETRACK_CONSUMPTION_ROLLING_DAYS+1) * 86400000);
    let entry = shared;
    if (!entry?.promise) {
      const pendingEntry = { startedAt: now, promise: null };
      const promise = (async () => {
        const results = await Promise.allSettled(ids.map(async id => {
          const response = await hass.callWS({
            type:"recorder/statistics_during_period", start_time:start.toISOString(), end_time:end.toISOString(),
            statistic_ids:[id], period:period === "all" ? "month" : "day", types:["state","mean","sum"]
          });
          return [id, response];
        }));
        const history = { ...cached };
        const statisticTimestamp = value => typeof value === "number" ? value : Date.parse(value);
        let failures = 0;
        for (const result of results) {
          if (result.status !== "fulfilled") { failures++; continue; }
          const [id, response] = result.value, incoming = response?.[id] || [];
          const merged = new Map((history[id] || []).map(row => [String(row.start), row]));
          for (const row of incoming) {
            if (row?.start !== null && row?.start !== undefined && Number.isFinite(statisticTimestamp(row.start))) {
              merged.set(String(row.start), row);
            }
          }
          const rangeStart = period === "all" ? null : end.getTime() - ((days[period] || 30)+CHARGETRACK_CONSUMPTION_ROLLING_DAYS+1) * 86400000;
          history[id] = [...merged.values()]
            .filter(row => rangeStart === null || statisticTimestamp(row.start) >= rangeStart)
            .sort((x, y) => statisticTimestamp(x.start) - statisticTimestamp(y.start));
        }
        const result = { history, updatedAt:Date.now(), error:failures > 0 };
        if (cache.get(key) === pendingEntry) cache.set(key, result);
        chargeTrackConsumptionHistoryCache(hass);
        return result;
      })();
      pendingEntry.promise = promise;
      entry = pendingEntry;
      cache.set(key, entry);
      chargeTrackConsumptionHistoryCache(hass);
    }
    try {
      const completed = await entry.promise;
      // The request populates shared cache even if its initiating card disconnects.
      // Home Assistant replaces the hass object on entity updates; an in-flight Recorder
      // response is still valid for this request key and must not be discarded.
      if (this._consumptionHistoryLoading !== key) return;
      const configured = this.config?.entities || {};
      const currentIds = ["consumption_total_energy", "consumption_total_mileage", "consumption_six_week_average"].map(name => configured[name]).filter(Boolean);
      const currentPeriod = this._selectedChartPeriods().consumptionPeriod;
      if (chargeTrackHistoryKey(this._hass,currentPeriod,currentIds) !== key || this.config?.show_consumption_history !== true || this.config?.display_mode === "compact") return;
      this._consumptionHistory = completed.history;
      this._consumptionHistoryCacheKey = key;
      this._consumptionHistoryLastUpdated = completed.updatedAt;
      this._consumptionHistoryError = completed.error === true;
      this._consumptionHistoryKey = key;
      this._consumptionHistoryLoading = null;
      this._scheduleConsumptionHistoryRefresh(key, completed.updatedAt);
      if (this.isConnected && this.config) this._render();
    } catch (_) {
      // A failed Recorder request must release the loading state even if HA refreshed hass.
      if (this._consumptionHistoryLoading !== key) return;
      this._consumptionHistoryError = true;
      this._consumptionHistoryLoading = null;
      this._scheduleConsumptionHistoryRefresh(key, Date.now());
      if (this.isConnected && this.config) this._render();
    }
  }

  _chargingCurveMarkup(record) {
    this._curveSeries = new Map();
    this._curveSession = record?.session_id || record?.started_at || null;
    if(this._curvePicked?.session !== this._curveSession) this._curvePicked = null;
    const isPublicRecord = record?.location_type === "public";
    const samples = Array.isArray(record?.curve_samples) ? record.curve_samples
      .filter(sample => sample && Number.isFinite(Date.parse(sample.at || "")) && (!isPublicRecord || "public_curve_segment" in sample))
      .sort((a, b) => Date.parse(a.at) - Date.parse(b.at))
      : [];
    const publicCurve = isPublicRecord && samples.some(sample => "public_curve_segment" in sample);
    if (isPublicRecord && !publicCurve) {
      return '<section class="chart-card charging-curve-chart" aria-label="Curva de carga"><div class="chart-title">Curva de carga <span class="chart-subtitle">Carga pública</span></div><div class="chart-empty">' + (record.status === "completed" ? "No hay curva pública registrada para esta sesión." : "Recopilando telemetría del vehículo para la curva pública.") + '</div>' + this._chartInfo("charging-curve","Información sobre curva de carga","<p>Las curvas públicas requieren telemetría del vehículo; no se recrean muestras ausentes.</p>") + '</section>';
    }
    if (!samples.length) return "";
    const definitions = [
      { key: "soc_pct", timeKey: "soc_at", label: "Batería", unit: "%", color: "#0a84ff", digits: 1 },
      { key: "power_kw", timeKey: "power_at", label: "Potencia", unit: "kW", color: "#30d158", digits: 2 },
      { key: "energy_kwh", timeKey: "energy_at", label: "Energía", unit: "kWh", color: "#ff9f0a", digits: 2 },
    ];
    if (publicCurve) definitions.push(
      { key: "estimated_battery_energy_kwh", timeKey: "estimated_battery_energy_at", label: "Energía batería estimada", unit: "kWh", color: "#e5aa3b", digits: 2 },
      { key: "range_km", timeKey: "range_at", label: "Autonomía indicada", unit: "km", color: "#64d2ff", digits: 1 },
      { key: "range_cltc_km", timeKey: "range_cltc_at", label: "Autonomía CLTC", unit: "km", color: "#bf5af2", digits: 1 },
    );
    const sessionStart = Date.parse(record?.started_at || "");
    const firstAt = Number.isFinite(sessionStart) ? Math.min(sessionStart, Date.parse(samples[0].at)) : Date.parse(samples[0].at);
    const observationTimes = samples.flatMap(sample => definitions.map(definition =>
      sample[definition.key] != null && sample[definition.key] !== "" && Number.isFinite(Number(sample[definition.key]))
        ? Date.parse(publicCurve ? sample[definition.timeKey] || "" : sample.at) : NaN)).filter(Number.isFinite);
    const endObservedValue = Date.parse((publicCurve ? record?.public_end_observed_at : record?.domestic_transfer_end_at || record?.ended_at) || "");
    const endObservedAt = Number.isFinite(endObservedValue) && endObservedValue >= firstAt ? endObservedValue : null;
    const lastAt = Math.max(firstAt, ...observationTimes, endObservedAt ?? firstAt);
    const span = Math.max(1, lastAt - firstAt);
    let hasSparseObservationGap = false;
    let hasSegmentBreak = false;
    const endMarkerX = endObservedAt === null ? null : ((endObservedAt-firstAt)/span*320).toFixed(1);
    let hasMissingRegion = false;
    let hasDomesticGap = false;
    const timeLabel = value => new Intl.DateTimeFormat(this._hass?.locale?.language || this._hass?.language || "es-ES", { hour: "2-digit", minute: "2-digit",timeZone:chargeTrackTimeZone(this._hass) }).format(new Date(value));
    const earliestObservation = observationTimes.length ? Math.min(...observationTimes) : firstAt;
    const endMarker = endMarkerX === null ? "" : '<line class="curve-end-marker" x1="'+endMarkerX+'" x2="'+endMarkerX+'" y1="0" y2="48"><title>Fin observado</title></line>';
    const rows = definitions.map(definition => {
      let points = samples.filter(sample => sample[definition.key] != null && sample[definition.key] !== "")
        .map(sample => ({ at: Date.parse(publicCurve ? sample[definition.timeKey] || "" : sample.at), value: Number(sample[definition.key]), sourceAt: Date.parse(sample[definition.timeKey] || ""), segment: sample.public_curve_segment ?? 0 }))
        .filter(point => Number.isFinite(point.at) && Number.isFinite(point.value));
      if (publicCurve) {
        // Repeated snapshots may contain an unchanged last report. Plot the
        // actual report only once, and never extend it beyond a missed interval.
        points = [...new Map(points.map(point => [point.at, point])).values()].sort((a,b) => a.at-b.at);
      }
      if (points.length < 1) return "";
      points.sort((a,b) => a.at - b.at);

      const values = points.map(point => point.value);
      const min = Math.min(...values), max = Math.max(...values);
      const range = max - min || 1;
      const plotPoint = point => {
        const x = Math.max(0, Math.min(320, ((point.at - firstAt) / span) * 320));
        const y = 44 - ((point.value - min) / range) * 36;
        return [x.toFixed(1),y.toFixed(1)];
      };
      const breaks = (point, previous) => !previous || point.at - previous.at > 600000 || (publicCurve && point.segment !== previous.segment);
      const path = points.map((point, index) => {
        if (index && publicCurve && point.segment !== points[index-1].segment) hasSegmentBreak = true;
        if (index && !publicCurve && point.at - points[index-1].at > 600000) hasDomesticGap = true;
        const [x,y] = plotPoint(point);
        return (breaks(point, points[index-1]) ? "M" : "L") + x + " " + y;
      }).join(" ");
      // Long report gaps in a continuous session can have a dashed visual
      // guide between observed endpoints, never a new intermediate sample.
      // Keep genuine pause/restart boundaries and measured energy gaps open.
      const gapPath = (publicCurve && definition.key !== "energy_kwh" || !publicCurve && definition.key === "soc_pct") ? points.map((point,index) => {
        const previous = points[index-1];
        if (!previous || point.segment !== previous.segment || point.at - previous.at <= 600000 || (!publicCurve && point.at - previous.at > 1800000)) return "";
        hasSparseObservationGap = true;
        const [x0,y0] = plotPoint(previous);
        const [x,y] = plotPoint(point);
        return "M"+x0+" "+y0+" L"+x+" "+y;
      }).filter(Boolean).join(" ") : "";
      const gaps = gapPath ? '<path class="curve-gap" d="'+gapPath+'" aria-label="Intervalo sin lecturas de '+definition.label+'"></path>' : "";
      // Mark actual reports, including all sparse points and gap endpoints.
      // Bound the number of DOM markers when an unusually dense session is displayed.
      const markerStride = Math.max(1,Math.ceil(points.length / 80));
      const dots = points.filter((point,index) => publicCurve ? (index % markerStride === 0 || index === points.length - 1 || breaks(point,points[index-1]) || breaks(points[index+1] || point,point)) : (points.length === 1 || (index > 0 && breaks(point,points[index-1])) || (index < points.length - 1 && breaks(points[index+1],point))))
        .map(point => { const [x,y] = plotPoint(point); return '<circle class="curve-point" cx="'+x+'" cy="'+y+'" r="1.15" fill="'+definition.color+'"></circle>'; }).join("");
      const latestValue = values[values.length - 1];
      const xFor = at => Math.max(0, Math.min(320, (at-firstAt)/span*320));
      const missing = [];
      if (points[0].at - firstAt > 60000) missing.push([firstAt, points[0].at]);
      if (lastAt - points[points.length-1].at > 60000) missing.push([points[points.length-1].at, lastAt]);
      if (missing.length) hasMissingRegion = true;
      const regions = missing.map(([a,b]) => '<rect class="curve-missing-region" x="'+xFor(a).toFixed(2)+'" y="0" width="'+(xFor(b)-xFor(a)).toFixed(2)+'" height="48" aria-label="Datos sin muestra conservada"></rect>').join("");
      this._curveSeries.set(definition.key, {definition, firstAt, span, points: points.map(point => {
        const [x,y] = plotPoint(point); return {...point,x:Number(x),y:Number(y)};
      })});
      return '<div class="curve-series" style="--curve-color:' + definition.color + '">' +
        '<span class="curve-series-label">' + definition.label + ' · ' + definition.unit +
          '<small class="curve-series-range">' + this._fmt(min, definition.digits) + '–' + this._fmt(max, definition.digits) + ' ' + definition.unit + '</small></span>' +
         '<div class="curve-plot" data-curve-series="'+definition.key+'"><svg viewBox="0 0 320 48" preserveAspectRatio="none" role="img" tabindex="0" aria-label="' + definition.label + '"><path d="' + path + '"></path>' + regions + gaps + dots + endMarker + '<line class="curve-sync-guide" y1="0" y2="48" hidden></line><g class="curve-selection" hidden><line class="curve-hover-line" y1="0" y2="48"></line><circle class="curve-hover-point" r="3"></circle></g></svg><div class="curve-tooltip" role="status" aria-live="polite" hidden></div></div>' +
        '<strong class="curve-series-value">' + this._fmt(latestValue, definition.digits) + ' ' + definition.unit + '</strong></div>';
    }).filter(Boolean);
    if (!rows.length) {
      return '<section class="chart-card charging-curve-chart" aria-label="Curva de carga"><div class="chart-title">Curva de carga <span class="chart-subtitle">Telemetría de sesión</span></div><div class="chart-empty">Recopilando datos suficientes para dibujar la curva.</div>'+this._chartInfo("charging-curve","Información sobre curva de carga","<p>Se necesitan muestras de batería, potencia o energía de la sesión.</p>")+'</section>';
    }
    const elapsedLabel = value => this._fmt(value / 60000, value < 60000 ? 1 : 0) + " min";
    const axisLabels = span >= 120000 ? [0, span / 2, span] : [0,span];
    return '<section class="chart-card charging-curve-chart" aria-label="Curva de carga multivariable">' +
       '<div class="chart-title">Curva de carga <span class="chart-subtitle">' + (publicCurve ? 'Carga pública · telemetría del vehículo' : 'Evolución durante la sesión') + '</span></div>' +
      '<div class="curve-series-list">' + rows.join("") + '</div>' +
      '<div class="curve-axis" aria-label="Tiempo transcurrido">' + axisLabels.map(value=>'<span>'+elapsedLabel(value)+'</span>').join("") + '</div>' +
      '<div class="curve-axis-title">Inicio '+timeLabel(firstAt)+' · Última observación '+timeLabel(lastAt)+(endObservedAt === null ? "" : " · Fin observado "+timeLabel(endObservedAt))+'</div>' +
      '<div class="curve-legend">'+(endObservedAt !== null ? '<span class="curve-legend-item"><i class="curve-legend-end"></i>Línea vertical discontinua: fin de carga observado</span>' : '')+(hasMissingRegion ? '<span class="curve-legend-item"><i class="curve-legend-missing"></i>Datos sin muestra conservada</span>' : '')+(hasSparseObservationGap ? '<span class="curve-legend-item"><i class="curve-legend-guide"></i>Guía entre muestras</span>' : '')+'</div>' +
      (earliestObservation-firstAt > 60000 ? '<div class="curve-coverage-note">'+(record?.status === "completed" ? 'Datos históricos no disponibles' : 'Sin lecturas registradas')+' · '+timeLabel(firstAt)+'–'+timeLabel(earliestObservation)+'. No se reconstruyen valores.</div>' : '') +
      this._chartInfo("charging-curve","Información sobre curva de carga", '<div class="curve-gap-note">Toca la gráfica o pasa el cursor para consultar la hora y el valor de cada muestra. Usa las flechas del teclado para recorrerlas.</div>' +
      (hasDomesticGap ? '<div class="curve-gap-note">Las guías discontinuas entre lecturas de batería unen muestras separadas entre 10 y 30 min; no son mediciones intermedias. Los huecos mayores o los de potencia y energía se conservan.</div>' : '') + (record?.curve_compacted ? '<div class="curve-gap-note">Curva resumida: conserva lecturas reales del inicio al final y los extremos de cada tramo.</div>' : '') + (publicCurve ? '<div class="curve-gap-note">Puntos: lecturas reales. '+(hasSparseObservationGap ? "Línea discontinua: más de 10 min sin lecturas; guía visual, no medición. " : "")+(hasSegmentBreak ? "Separación: pausa, reinicio o interrupción de telemetría. " : "")+"La energía integrada no se extrapola.</div>" : "")) +
      '</section>';
  }
  _bindSessionBarInteractions() {
    if(typeof this.shadowRoot?.querySelectorAll!=="function")return;
    let activeHide=null,restored=false;
    for(const plot of this.shadowRoot.querySelectorAll(".bars[data-bar-chart]")){
      const bars=[...plot.querySelectorAll(".bar-wrap")],tooltip=plot.querySelector(".bar-chart-tooltip"),chart=plot.dataset.barChart;
      if(!bars.length||!tooltip)continue;
      for(const bar of bars)delete bar.dataset.selected;
      tooltip.hidden=true;
      let selected=null;
      const hide=()=>{if(selected)delete selected.dataset.selected;selected=null;tooltip.hidden=true;if(this._barPicked?.chart===chart)this._barPicked=null;};
      const show=bar=>{
        if(!bar||(bar===selected&&!tooltip.hidden))return;
        if(activeHide&&activeHide!==hide)activeHide();activeHide=hide;
        if(selected)delete selected.dataset.selected;
        selected=bar;bar.dataset.selected="true";
        tooltip.innerHTML = chargeTrackMarkup(`<strong>${this._escape(bar.dataset.barValue)}</strong><span>${this._escape(bar.dataset.barDate)}</span><span>${this._escape(bar.dataset.barSource)}</span>`,this._hass);
        tooltip.hidden=false;
        const bounds=plot.getBoundingClientRect(),r=bar.getBoundingClientRect();
        tooltip.style.left=Math.max(0,Math.min(plot.clientWidth-tooltip.offsetWidth,r.left-bounds.left+r.width/2-tooltip.offsetWidth/2))+"px";
        this._barPicked={chart,key:bar.dataset.barKey};
      };
      const inspect=event=>{
        const bounds=plot.getBoundingClientRect();if(event.clientY<bounds.top||event.clientY>bounds.bottom)return;
        let bar=event.target.closest?.(".bar-wrap");
        // A touch pointer may remain implicitly captured by the first bar, so
        // inspect the bar under the current horizontal coordinate instead.
        if(event.pointerType==="touch"||!bar){bar=bars.find(candidate=>{const r=candidate.getBoundingClientRect();return event.clientX>=r.left&&event.clientX<=r.right;});}
        if(bar)show(bar);
      };
      this._listenRender(plot,"pointermove",event=>{if(event.pointerType!=="touch"||event.buttons)inspect(event);});
      this._listenRender(plot,"pointerdown",inspect);
      this._listenRender(plot,"click",event=>show(event.target.closest?.(".bar-wrap")));
      this._listenRender(plot,"pointerleave",event=>{if(event.pointerType!=="touch")hide();});
      this._listenRender(plot,"pointercancel",hide);
      this._listenRender(plot,"focusin",event=>show(event.target.closest?.(".bar-wrap")));
      this._listenRender(plot,"focusout",event=>{if(!plot.contains(event.relatedTarget))hide();});
      this._listenRender(plot,"keydown",event=>{
        if(event.key==="Escape"){hide();return;}
        const bar=event.target.closest?.(".bar-wrap");if(!bar)return;
        if(["Enter"," "].includes(event.key)){event.preventDefault();show(bar);return;}
        if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
        event.preventDefault();const index=event.key==="Home"?0:event.key==="End"?bars.length-1:Math.max(0,Math.min(bars.length-1,bars.indexOf(bar)+(event.key==="ArrowLeft"?-1:1)));
        bars[index].focus({preventScroll:true});show(bars[index]);
      });
      const picked=this._barPicked;if(picked?.chart===chart){const bar=bars.find(candidate=>candidate.dataset.barKey===picked.key);if(bar){show(bar);restored=true;}}
    }
    if(!restored)this._barPicked=null;
  }

  _bindChargingCurveInteractions() {
    if (typeof this.shadowRoot?.querySelectorAll !== "function" || !this._curveSeries) return;
    const locale = this._hass?.locale?.language || this._hass?.language || "es-ES";
    const formatTime = value => new Intl.DateTimeFormat(locale,{day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit",second:"2-digit",timeZone:chargeTrackTimeZone(this._hass)}).format(new Date(value));
    let activePlot = null;
    const plotRows = [...this.shadowRoot.querySelectorAll(".curve-plot")];
    const syncAt = (at, active) => {
      for (const plot of plotRows) {
        const series = this._curveSeries.get(plot.dataset.curveSeries), guide = plot.querySelector(".curve-sync-guide"),
          value = plot.parentElement.querySelector(".curve-series-value");
        if (!series || !guide || !value) continue;
        const {definition,points,firstAt,span} = series;
        const exact = at === null ? points[points.length-1] : points.find(point => point.at === at);
        value.textContent = exact ? this._fmt(exact.value,definition.digits) + " " + definition.unit : "—";
        value.title = chargeTrackText(at === null ? "" : exact ? "Lectura: " + formatTime(exact.at) : "Sin muestra registrada en esta serie a esa hora",this._hass);
        if (at === null || plot === active) guide.setAttribute("hidden","");
        else {
          const x = Math.max(0,Math.min(320,(at-firstAt)/span*320));
          guide.setAttribute("x1",x);guide.setAttribute("x2",x);guide.removeAttribute("hidden");
        }
      }
    };
    syncAt(null,null);
    for (const plot of plotRows) {
      const series = this._curveSeries.get(plot.dataset.curveSeries);
      const svg = plot.querySelector("svg"), tooltip = plot.querySelector(".curve-tooltip"), selection = plot.querySelector(".curve-selection");
      if (!series || !svg || !tooltip || !selection) continue;
      tooltip.hidden=true;selection.setAttribute("hidden","");
      const line = selection.querySelector("line"), dot = selection.querySelector("circle");
      const {definition,firstAt,span,points} = series;
      let selected = -1;
      const hide = () => { tooltip.hidden = true; selection.setAttribute("hidden",""); if(this._curvePicked?.series===definition.key) { this._curvePicked=null; syncAt(null,null); } };
      const place = (x) => {
        if (activePlot && activePlot !== hide) activePlot();
        activePlot = hide;
        tooltip.hidden = false;
        const width = plot.clientWidth;
        tooltip.style.left = Math.max(0,Math.min(width-tooltip.offsetWidth, x/320*width-tooltip.offsetWidth/2))+"px";
      };
      const show = index => {
        const point = points[index]; if (!point || (selected===index && !tooltip.hidden)) return;
        selected = index;
        const elapsed = this._fmt((point.at-firstAt)/60000,1);
        const source = Number.isFinite(point.sourceAt) && Math.abs(point.sourceAt-point.at)>2000 ? '<span>Último informe: '+this._escape(formatTime(point.sourceAt))+'</span>' : '';
        tooltip.innerHTML = chargeTrackMarkup('<strong>'+this._escape(definition.label)+': '+this._escape(this._fmt(point.value,definition.digits))+' '+this._escape(definition.unit)+'</strong><span>'+this._escape(formatTime(point.at))+' · '+this._escape(elapsed)+' min</span>'+source,this._hass);
        line.setAttribute("x1",point.x);line.setAttribute("x2",point.x);
        dot.setAttribute("cx",point.x);dot.setAttribute("cy",point.y);selection.removeAttribute("hidden");
        place(point.x);
        syncAt(point.at,plot);
        this._curvePicked={session:this._curveSession,series:definition.key,at:point.at};
      };
      const gap = x => { selected=-1; selection.setAttribute("hidden","");tooltip.textContent=chargeTrackText("Sin muestra conservada en este tramo",this._hass);place(x);this._curvePicked=null;syncAt(null,null); };
      const inspect = event => {
        const bounds=svg.getBoundingClientRect(); if (!bounds.width) return;
        const x=Math.max(0,Math.min(320,(event.clientX-bounds.left)/bounds.width*320));
        const at=firstAt+x/320*span;
        let lo=0, hi=points.length;
        while(lo<hi){const mid=(lo+hi)>>1;if(points[mid].at<at)lo=mid+1;else hi=mid;}
        const left=points[lo-1],right=points[lo];
        const index=!left?lo:!right?lo-1:Math.abs(left.at-at)<=Math.abs(right.at-at)?lo-1:lo;
        const distancePx=Math.abs(points[index].x-x)*bounds.width/320;
        const outside=at<points[0].at || at>points[points.length-1].at;
        const sparse=left&&right&&(right.at-left.at>600000||right.segment!==left.segment);
        if((outside||sparse)&&distancePx>8)gap(x);else show(index);
      };
      this._listenRender(svg,"pointermove",event=>{if(event.pointerType!=="touch"||event.buttons)inspect(event);});
      this._listenRender(svg,"pointerdown",inspect);
      this._listenRender(svg,"pointerleave",event=>{if(event.pointerType!=="touch")hide();});
      this._listenRender(svg,"pointercancel",hide);
      this._listenRender(svg,"focusout",hide);
      const picked=this._curvePicked;
      if(picked?.session===this._curveSession&&picked.series===definition.key){const index=points.findIndex(point=>point.at===picked.at);if(index>=0)show(index);else this._curvePicked=null;}
      this._listenRender(svg,"keydown",event=>{
        if(event.key==="Escape"){hide();selected=-1;return;}
        if(!["ArrowLeft","ArrowRight","Home","End"].includes(event.key))return;
        event.preventDefault();
        const index=event.key==="Home"?0:event.key==="End"?points.length-1:selected<0?(event.key==="ArrowLeft"?points.length-1:0):Math.max(0,Math.min(points.length-1,selected+(event.key==="ArrowLeft"?-1:1)));
        show(index);
      });
    }
  }
  _consumptionChartMarkup(entities, period) {
    const labels = {"30d":"30 días","3m":"3 meses","9m":"9 meses","1y":"1 año","2y":"2 años","3y":"3 años","all":"Todo el histórico"};
    const energyId=entities.consumption_total_energy, mileageId=entities.consumption_total_mileage, averageId=entities.consumption_six_week_average || null;
    if (!energyId || !mileageId) {
      return "<section class='chart-card consumption-history-chart'><div class='chart-title'>Evolución del consumo <span class='chart-subtitle'>"+labels[period]+"</span></div><div class='chart-empty'>Faltan datos de consumo.</div>"+this._chartPeriodSelector("consumption",period)+this._chartInfo("consumption-history","Información sobre la gráfica de consumo","<p>Configura el sensor de energía total acumulada y utiliza el odómetro ya configurado en ChargeTrack.</p>")+"</section>";
    }
    const monthly=period==="all", calendar=chargeTrackCalendar(this._hass);
    const mapFor=id=>chargeTrackBucketRows(this._consumptionHistory?.[id],calendar,monthly);
    const energyMap=mapFor(energyId), mileageMap=mapFor(mileageId), averageMap=averageId?mapFor(averageId):new Map();
    const maps=[energyMap,mileageMap,averageMap];
    const days = [...new Set(maps.flatMap(m=>[...m.keys()]))].sort();
    const configuredBasis=this._attr(entities.history,"consumption_energy_basis",this.config?.consumption_energy_basis || "unspecified");
    const basis=[entities.energy_source,entities.dc_energy].filter(Boolean).includes(energyId)?"charger":configuredBasis;
    const consumptionLabel=basis==="vehicle"?"Consumo real":basis==="charger"?"Energía de recarga / 100 km":"Consumo calculado";
    const energyUnit = String(this._attr(energyId, "unit_of_measurement", "") || "").trim().toLowerCase();
    const mileageUnit = String(this._attr(mileageId, "unit_of_measurement", "") || "").trim().toLowerCase();
    const energyFactor = ["kwh", "kw⋅h", "kilowatt-hour", "kilowatt hours"].includes(energyUnit) ? 1
      : ["wh", "w⋅h", "watt-hour", "watt hours"].includes(energyUnit) ? 0.001 : null;
    const mileageFactor = ["km", "kilometer", "kilometers", "kilometre", "kilometres"].includes(mileageUnit) ? 1
      : ["m", "meter", "meters", "metre", "metres"].includes(mileageUnit) ? 0.001 :
      ["mi","mile","miles"].includes(mileageUnit) ? 1.609344 : null;
    const averageUnit = averageId ? String(this._attr(averageId, "unit_of_measurement", "") || "").trim().toLowerCase().replace(/\s+/g, "") : "";
    // The optional average sensor must never invalidate the required energy/mileage calculation.
    const unitsValid = energyFactor !== null && mileageFactor !== null;
    let previousEnergy = null, previousMileage = null, previousDay = null, previousEnergySum=null, previousMileageSum=null;
    const numeric=value=>value===null||value===undefined||value===""||typeof value==="boolean"||!Number.isFinite(Number(value))?null:Number(value);
    const data = days.map(day=>{
      const rawEnergy=maps[0].get(day)?.state, rawMileage=maps[1].get(day)?.state;
      const energyRaw=rawEnergy===null||rawEnergy===undefined||rawEnergy===""?null:Number(rawEnergy);
      const mileageRaw=rawMileage===null||rawMileage===undefined||rawMileage===""?null:Number(rawMileage);
      const energy=unitsValid&&Number.isFinite(energyRaw)?energyRaw*energyFactor:null;
      const mileage=unitsValid&&Number.isFinite(mileageRaw)?mileageRaw*mileageFactor:null;
      const rawAverage=averageMap.get(day)?.mean ?? averageMap.get(day)?.state;
      const averageRaw=rawAverage===null||rawAverage===undefined||rawAverage===""?null:Number(rawAverage);
      const average=averageId?chargeTrackConsumptionPer100Km(averageRaw,averageUnit):null;
      let energyDelta=null, mileageDelta=null, consumption=null, km=null;
      const validCounters=Number.isFinite(energy)&&energy>=0&&Number.isFinite(mileage)&&mileage>=0;
      const consecutive=chargeTrackConsecutive(previousDay,day,monthly);
      const eSum=numeric(energyMap.get(day)?.sum), mSum=numeric(mileageMap.get(day)?.sum);
      // Recorder's cumulative sum can reveal an intra-bucket reset even
      // when the raw end-of-bucket state happens to exceed the prior state.
      const agrees=(rawDelta,sum,previous,factor)=>sum===null||previous===null||
        (sum>=previous&&Math.abs(rawDelta-(sum-previous)*factor)<=Math.max(.02,Math.abs(rawDelta)*.01));
      if(validCounters&&consecutive&&previousEnergy!==null&&previousMileage!==null&&energy>=previousEnergy&&mileage>=previousMileage&&
        agrees(energy-previousEnergy,eSum,previousEnergySum,energyFactor)&&agrees(mileage-previousMileage,mSum,previousMileageSum,mileageFactor)){
        energyDelta=energy-previousEnergy;
        mileageDelta=mileage-previousMileage;
        if(mileageDelta>0) km=mileageDelta;
      }
      if(validCounters){previousEnergy=energy;previousMileage=mileage;previousDay=day;previousEnergySum=eSum;previousMileageSum=mSum;}
      else {previousEnergy=null;previousMileage=null;previousDay=null;previousEnergySum=null;previousMileageSum=null;}
      const time=energyMap.get(day)?.time??mileageMap.get(day)?.time??averageMap.get(day)?.time;
      return {day,time,consumption,energyDelta,mileageDelta,average:Number.isFinite(average)&&average>0?average:null,km};
    });
    // Counters can report at different moments, particularly across day boundaries.
    // The energy attributed to a daily distance is not necessarily synchronous. A daily ratio can therefore explode on a short-distance day (e.g.
    // 3 kWh over 3 km). Use a distance-weighted rolling window instead.
    // Resets/missing periods break the window; never bridge them.
    const rollingIntervals = period==="all" ? 3 : CHARGETRACK_CONSUMPTION_ROLLING_DAYS;
    for(let i=0;i<data.length;i++){
      let energyTotal=0, mileageTotal=0, intervals=0;
      for(let j=i;j>=0&&intervals<rollingIntervals;j--){
        const row=data[j];
        if(row.energyDelta===null||row.mileageDelta===null) break;
        energyTotal+=row.energyDelta;
        mileageTotal+=row.mileageDelta;
        intervals++;
      }
      if(mileageTotal>=CHARGETRACK_CONSUMPTION_MIN_DISTANCE_KM){
        data[i].consumption=energyTotal/mileageTotal*100;
      }
    }
    const now=Date.now(), spans={"30d":30,"3m":92,"9m":274,"1y":366,"2y":731,"3y":1096};
    const start=period==="all"?(data[0]?.time||now):now-spans[period]*86400000, end=now;
    const firstDay=calendar(start),lastDay=calendar(now);
    const points=data.filter(p=>p.day>=firstDay&&p.day<=lastDay);
    const plotted=points.filter(p=>p.consumption!==null||p.average!==null||p.km!==null);
    const vals=points.flatMap(p=>[p.consumption,p.average]).filter(v=>v!==null);
    if(!plotted.length||!vals.length) {
      const msg=!unitsValid?"Unidades no compatibles: energía en kWh o Wh, kilometraje en km, m o mi y si está configurada, media en kWh/100 km, Wh/km o km/kWh (entre otras unidades compatibles).":(this._consumptionHistoryLoading?"Consultando estadísticas de Home Assistant…":(this._consumptionHistoryError?"No se han podido consultar las estadísticas. Se volverá a intentar automáticamente. Comprueba que los sensores obligatorios de energía y kilometraje tienen estadísticas de largo plazo; la media de seis semanas es opcional.":"La gráfica aparecerá cuando existan estadísticas de energía y kilometraje."));
      return "<section class='chart-card consumption-history-chart'><div class='chart-title'>Evolución del consumo <span class='chart-subtitle'>"+labels[period]+"</span></div><div class='chart-empty'>"+msg+"</div>"+this._chartPeriodSelector("consumption",period)+this._chartInfo("consumption-history","Información sobre la gráfica de consumo","<p>El consumo real necesita variaciones válidas del contador de energía y del kilometraje.</p>")+"</section>";
    }
    const minY=Math.max(0,Math.floor(Math.min(...vals)/2)*2), max0=Math.ceil(Math.max(...vals)/2)*2, maxY=max0>minY?max0:minY+2, maxKm=Math.max(1,...points.map(p=>p.km||0));
    const left=54,right=660,top=18,bottom=184, px=t=>left+Math.max(0,Math.min(1,(t-start)/Math.max(1,end-start)))*(right-left), py=v=>top+(maxY-v)/Math.max(1,maxY-minY)*(bottom-top), pyKm=v=>bottom-(Math.max(0,Math.min(maxKm,v))/maxKm)*(bottom-top)*.34;
    const grid=Array.from({length:5},(_,i)=>{const v=minY+(maxY-minY)*i/4,y=py(v),km=maxKm*(4-i)/4;return "<line x1='"+left+"' y1='"+y+"' x2='"+right+"' y2='"+y+"' stroke='var(--divider-color)' opacity='.55'/><text x='"+(left-9)+"' y='"+(y+3)+"' text-anchor='end' fill='var(--secondary-text-color)' font-size='10'>"+this._fmt(v,0)+"</text><text x='"+(right+8)+"' y='"+(pyKm(km)+3)+"' text-anchor='start' fill='var(--secondary-text-color)' font-size='10'>"+this._fmt(km,0)+"</text>";}).join("");
    const bars=points.filter(p=>p.km>0).map(p=>{const x=px(p.time),h=p.km/maxKm*(bottom-top)*.34,y=bottom-h;return "<g><rect x='"+(x-3.5)+"' y='"+y+"' width='7' height='"+h+"' fill='#4CAF50' opacity='.8'/><circle cx='"+x+"' cy='"+y+"' r='3.5' fill='#4CAF50' stroke='var(--card-background-color)' stroke-width='1.5'/><circle class='consumption-data-point' data-time='"+p.time+"' data-series='Kilómetros' data-value='"+this._fmt(p.km,1)+"' data-unit='km' data-color='#4CAF50' cx='"+x+"' cy='"+y+"' r='8' fill='#4CAF50' fill-opacity='.001' tabindex='0' role='button'/></g>";}).join("");
    const line=(key,name,color)=>{const rows=points.filter(p=>p[key]!==null);if(!rows.length)return "";const lines=chargeTrackSeriesSegments(points,key,monthly).filter(segment=>segment.length>1).map(segment=>"<polyline points='"+segment.map(p=>px(p.time).toFixed(1)+","+py(p[key]).toFixed(1)).join(" ")+"' fill='none' stroke='"+color+"' stroke-width='2.5' stroke-linecap='round' stroke-linejoin='round'/>").join("");const dots=rows.map(p=>"<circle cx='"+px(p.time)+"' cy='"+py(p[key])+"' r='3.5' fill='"+color+"' stroke='var(--card-background-color)' stroke-width='1.5'/><circle class='consumption-data-point' data-time='"+p.time+"' data-series='"+name+"' data-value='"+this._fmt(p[key],2)+"' data-unit='kWh/100 km' data-color='"+color+"' cx='"+px(p.time)+"' cy='"+py(p[key])+"' r='8' fill='"+color+"' fill-opacity='.001' tabindex='0' role='button'/>").join("");return lines+dots;};
    const xlabels=Array.from({length:4},(_,i)=>{const t=start+(end-start)*i/3,x=px(t),label=new Date(t).toLocaleDateString(this._hass?.locale?.language || this._hass?.language || "es-ES",{day:"2-digit",month:"short",timeZone:chargeTrackTimeZone(this._hass)});return "<text x='"+x+"' y='202' text-anchor='middle' fill='var(--secondary-text-color)' font-size='10'>"+label+"</text>";}).join("");
    const latestConsumption=[...points].reverse().find(p=>p.consumption!==null)?.consumption??null;
     const latestAverage=[...points].reverse().find(p=>p.average!==null)?.average??null;
     const latestKm=[...points].reverse().find(p=>p.km!==null)?.km??null;
     const summary=[["#2196F3",latestConsumption,"kWh/100 km"],["#FF9800",latestAverage,"kWh/100 km"],["#4CAF50",latestKm,"km"]]
       .filter(item=>item[1]!==null)
       .map(([color,value,unit])=>"<div class='consumption-summary-item'><i style='background:"+color+"' aria-hidden='true'></i><strong>"+this._fmt(value,unit==="km"?0:1)+"<small> "+unit+"</small></strong></div>").join("");
     return "<section class='chart-card consumption-history-chart'><div class='range-chart-heading'><div class='chart-title'>Evolución del consumo <span class='chart-subtitle'>"+labels[period]+" · kWh/100 km</span></div></div>"+(summary?"<div class='range-summary consumption-summary'>"+summary+"</div>":"")+"<div class='range-chart-scroll'><svg viewBox='0 0 710 216' role='img' tabindex='0' aria-label='Evolución del consumo real y kilómetros diarios'>"+grid+"<line x1='"+left+"' y1='"+bottom+"' x2='"+right+"' y2='"+bottom+"' stroke='var(--divider-color)'/>"+bars+line("consumption",consumptionLabel,"#2196F3")+(averageId?line("average","Media 6 semanas","#FF9800"):"")+xlabels+"</svg></div><div class='range-chart-tooltip consumption-chart-tooltip' role='status' aria-live='polite'></div><div class='range-chart-legend'><span><i style='background:#2196F3'></i>"+this._escape(consumptionLabel)+"</span>"+(averageId?"<span><i style='background:#FF9800'></i>Media 6 semanas</span>":"")+"<span><i style='background:#4CAF50;border-radius:1px'></i>Kilómetros (escala visual propia)</span></div>"+this._chartPeriodSelector("consumption",period)+this._chartInfo("consumption-history","Información sobre la gráfica de consumo",`<b>Qué muestra cada serie</b><p><b>${this._escape(consumptionLabel)}:</b> diferencias de energía acumulada / diferencias de kilometraje × 100, suavizado mediante una ventana móvil de 7 días (3 meses en la vista de todo el histórico). Solo se muestra cuando la ventana acumula al menos 20 km. Saltos, reinicios y huecos interrumpen la curva.</p><p>${basis==="charger"?"Energía suministrada al cargar, incluidas pérdidas; no equivale al consumo de conducción.":basis==="vehicle"?"Contador de consumo del vehículo; puede incluir climatización y otros auxiliares.":"Origen del contador sin confirmar. Selecciónalo en la integración para distinguir consumo del vehículo y energía de recarga."}</p><p><b>Media 6 semanas (opcional):</b> estadística media diaria del sensor del vehículo, si está configurado.</p><p><b>Barras verdes:</b> diferencia del kilometraje acumulado en cada periodo. Utilizan una escala visual independiente de las líneas de consumo.</p><p>Toca la gráfica o pasa el ratón por encima para consultar la lectura más cercana. Usa las flechas del teclado para recorrer las muestras.</p>`)+"</section>";
  }

  _bindConsumptionChartInteractions() {
    this._bindHistoricalChartInteractions(".consumption-history-chart", ".consumption-data-point", true);
  }

  _rangeChartMarkup(entities, period, sessions, currentRange = null, currentRangeUnit = "km") {
    const labels = {"30d":"30 días","3m":"3 meses","9m":"9 meses","1y":"1 año","2y":"2 años","3y":"3 años","all":"Todo el histórico"};
    if (!["range","range_estimated","range_cltc","range_cltc_estimated"].some(key => entities[key])) return "";

    const rangeSource=entities.range_estimated;
    const independent=this._attr(rangeSource,"consumption_range_km",null);
    const rangeBasis=this._attr(rangeSource,"consumption_range_basis",null);
    const sourceAge=this._attr(rangeSource,"source_age_seconds",null);
    const projectionState=this._attr(rangeSource,"projection_status",null);
    const projectionNote=projectionState==="retained"?"Se conserva la última pareja coherente de SOC y autonomía.":projectionState==="asynchronous"?"SOC y autonomía se han actualizado en momentos distintos; esperando una pareja coherente.":projectionState==="low_soc"?"Proyección no fiable por debajo del 5% de SOC.":projectionState==="last_reading"&&Number.isFinite(sourceAge)?"Última proyección coherente de hace "+Math.round(sourceAge/60)+" min.":"";
    const independentNote=typeof independent==="number"&&independent>0?"<p><b>Autonomía orientativa por consumo:</b> "+this._fmt(independent,0)+" km al 100% (capacidad de referencia "+this._fmt(this._attr(rangeSource,"consumption_capacity_kwh"),1)+" kWh; "+this._fmt(this._attr(rangeSource,"consumption_kwh_per_100km"),1)+" kWh/100 km · "+(rangeBasis==="vehicle_average"?"media del vehículo":"contador acumulado del vehículo") + "). Última lectura: "+this._escape(this._date(this._attr(rangeSource,"consumption_observed_at")))+". No predice condiciones futuras.</p>":"";
    const defs = [
      ["range","Autonomía restante indicada","#2196F3"],
      ["range_estimated","Proyección indicada al 100 %","#FF9800"],
      ["range_cltc","Autonomía restante en condiciones favorables","#4CAF50"],
      ["range_cltc_estimated","Autonomía en condiciones favorables al 100 %","#9C27B0"]
    ].filter(item => entities[item[0]] && this._rangeHistory?.[entities[item[0]]]);

    const calendar=chargeTrackCalendar(this._hass), monthly=period==="all";
    const rows = defs.map(item => {
      const unit=String(this._hass?.states?.[entities[item[0]]]?.attributes?.unit_of_measurement||"").trim().toLowerCase();
      const factor=["mi","mile","miles"].includes(unit)?1.609344:unit==="m"?.001:unit==="km"||!unit?1:null;
      const buckets=chargeTrackBucketRows(this._rangeHistory[entities[item[0]]],calendar,monthly);
      const points=factor===null?[]:[...buckets.entries()]
        .filter(([,p])=>p.mean!==null&&p.mean!==undefined&&p.mean!==""&&Number.isFinite(Number(p.mean)))
        .map(([day,p])=>({day,time:p.time,value:Number(p.mean)*factor}))
        .filter(p=>p.value>0).sort((a,b)=>a.time-b.time);
      return {key:item[0],name:item[1],color:item[2],points};
    });
    const all = rows.flatMap(r => r.points);
    if (!all.length) {
      const loading = this._rangeHistoryLoading ? "Consultando el histórico de Home Assistant…" : "";
      const message = this._rangeHistoryError
        ? "No se pudieron consultar las estadísticas de Home Assistant."
        : "Las curvas aparecerán cuando Home Assistant disponga de estadísticas de largo plazo.";
      return `<section class="chart-card range-history-chart"><div class="chart-title">Evolución de autonomía <span class="chart-subtitle">${labels[period]}</span></div><div class="range-current"><strong>${currentRange === null ? "—" : this._fmt(currentRange,0) + " " + this._escape(currentRangeUnit)}</strong><small>Autonomía actual indicada por el vehículo</small></div><div class="chart-empty">${loading || message}</div>${this._chartPeriodSelector("range",period)}${this._chartInfo("range-history","Información sobre la gráfica de autonomía",`<p>La autonomía se calcula a partir de las lecturas históricas disponibles; los sensores opcionales se muestran sólo si tienen datos suficientes.</p>${projectionNote?"<p>"+this._escape(projectionNote)+"</p>":""}${independentNote}`)}</section>`;
    }

    const now = Date.now();
    const days = {"30d":30,"3m":92,"9m":274,"1y":366,"2y":731,"3y":1096};
    let domainStart = period === "all" ? Math.min(...all.map(p=>p.time)) : now - days[period] * 86400000;
    let domainEnd = period === "all" ? Math.max(...all.map(p=>p.time)) : now;
    if (domainEnd - domainStart < 86400000) {
      domainStart -= 43200000;
      domainEnd += 43200000;
    }

    const visibleValues=all.filter(p=>p.time>=domainStart&&p.time<=domainEnd).map(p=>p.value);
    const scaleValues=visibleValues.length?visibleValues:all.map(p=>p.value);
    const minY = Math.max(0, Math.floor(Math.min(...scaleValues)/10)*10);
    const rawMaxY = Math.ceil(Math.max(...scaleValues)/10)*10;
    const maxY = rawMaxY > minY ? rawMaxY : minY + 10;
    const left=54, right=692, top=18, bottom=184;
    const px = t => left + (t-domainStart)/Math.max(1,domainEnd-domainStart)*(right-left);
    const py = v => top + (maxY-v)/Math.max(1,maxY-minY)*(bottom-top);

    const yGrid = Array.from({length:5},(_,i)=>{
      const value=minY+(maxY-minY)*i/4, y=py(value);
      return `<line x1="${left}" y1="${y}" x2="${right}" y2="${y}" stroke="var(--divider-color)" opacity=".55"/><text x="${left-9}" y="${y+3}" text-anchor="end" fill="var(--secondary-text-color)" font-size="10">${this._fmt(value,0)}</text>`;
    }).join("");
    const xLabels = Array.from({length:4},(_,i)=>{
      const time=domainStart+(domainEnd-domainStart)*i/3, x=px(time);
      const label=new Date(time).toLocaleDateString(this._hass?.locale?.language || this._hass?.language || "es-ES",{day:"2-digit",month:"short",timeZone:chargeTrackTimeZone(this._hass)});
      return `<line x1="${x}" y1="${bottom}" x2="${x}" y2="${bottom+4}" stroke="var(--secondary-text-color)"/><text x="${x}" y="202" text-anchor="middle" fill="var(--secondary-text-color)" font-size="10">${label}</text>`;
    }).join("");

    const markers = (Array.isArray(sessions)?sessions:[])
      .map(session=>({time:Date.parse(session.started_at||""),label:session.started_at||""}))
      .filter(item=>Number.isFinite(item.time)&&item.time>=domainStart&&item.time<=domainEnd)
      .map(item=>{
        const x=px(item.time), label=new Date(item.time).toLocaleString(this._hass?.locale?.language || this._hass?.language || "es-ES",{timeZone:chargeTrackTimeZone(this._hass)});
        return `<line x1="${x}" y1="${top}" x2="${x}" y2="${bottom}" stroke="var(--warning-color)" stroke-dasharray="3 4" opacity=".8"><title>Carga · ${label}</title></line>`;
      }).join("");

    const lines = rows.map(row=>{
      const visible=row.points.filter(p=>p.time>=domainStart&&p.time<=domainEnd);
      if(!visible.length) return "";
      const lines=chargeTrackSeriesSegments(visible,"value",monthly).filter(segment=>segment.length>1).map(segment=>`<polyline points="${segment.map(p=>px(p.time).toFixed(1)+","+py(p.value).toFixed(1)).join(" ")}" fill="none" stroke="${row.color}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>`).join("");
      const dots=visible.map(p=>{
        const x=px(p.time), y=py(p.value), date=new Date(p.time).toLocaleString(this._hass?.locale?.language || this._hass?.language || "es-ES",{timeZone:chargeTrackTimeZone(this._hass)});
        return `<g><circle cx="${x}" cy="${y}" r="2.7" fill="${row.color}" pointer-events="none"/><circle class="range-data-point" data-time="${p.time}" data-series="${this._escape(row.name)}" data-value="${this._fmt(p.value,1)}" data-color="${row.color}" cx="${x}" cy="${y}" r="9" fill="${row.color}" fill-opacity=".001" tabindex="0" role="button" aria-label="${this._escape(row.name)} · ${date}: ${this._fmt(p.value,1)} km"></circle></g>`;
      }).join("");
      return lines+dots;
    }).join("");
    const legend=rows.filter(row=>row.points.some(p=>p.time>=domainStart&&p.time<=domainEnd))
      .map(row=>`<span><i style="background:${row.color}"></i>${this._escape(row.name)}</span>`).join("");
    const chargingLegend=(Array.isArray(sessions)?sessions:[]).some(session=>{
      const t=Date.parse(session.started_at||""); return Number.isFinite(t)&&t>=domainStart&&t<=domainEnd;
    }) ? '<span><i class="charge-marker"></i>Cargas</span>' : "";

    // The compact autonomy summary intentionally shows only color + value.
    // Descriptive names remain in the chart legend and information panel.
    const summaryDefs = [
      ["range", "#2196F3"],
      ["range_estimated", "#FF9800"],
      ["range_cltc", "#4CAF50"],
      ["range_cltc_estimated", "#9C27B0"]
    ];
    const summary = summaryDefs.filter(item => entities[item[0]]).map(([key,color]) => {
      const entity = entities[key];
      const raw = this._number(entity);
      const unit = key === "range" ? currentRangeUnit : (this._attr(entity, "unit_of_measurement", "km") || "km");
      const factor = unit === "mi" || unit === "mile" ? 1.609344 : (unit === "m" ? 0.001 : 1);
      const value = raw !== null && Number.isFinite(Number(raw)) && Number(raw) > 0 ? this._fmt(Number(raw) * factor, 0) : "—";
      return `<div class="range-summary-item"><i style="background:${color}" aria-hidden="true"></i><strong>${value}<small> km</small></strong></div>`;
    }).join("");

    return `<section class="chart-card range-history-chart">
      <div class="range-chart-heading"><div class="chart-title">Evolución de autonomía <span class="chart-subtitle">${labels[period]} · km</span></div></div>
      <div class="range-summary">${summary}</div>
      <div class="range-chart-scroll">
        <svg viewBox="0 0 710 216" role="img" tabindex="0" aria-label="Evolución histórica de autonomía en kilómetros">
          ${yGrid}
          <line x1="${left}" y1="${bottom}" x2="${right}" y2="${bottom}" stroke="var(--divider-color)"/>
          ${markers}${lines}${xLabels}
        </svg>
      </div>
      <div class="range-chart-tooltip" role="status" aria-live="polite"></div>
      <div class="range-chart-legend">${legend}${chargingLegend}</div>
      ${this._chartPeriodSelector("range",period)}${this._chartInfo("range-history","Información sobre la gráfica de autonomía",`<b>Qué muestra cada línea</b>${projectionNote?"<p>"+this._escape(projectionNote)+"</p>":""}${independentNote}${rows.some(row=>row.key==="range") ? "<p><b>Autonomía indicada:</b> kilómetros que estima el vehículo con la batería actual.</p>" : ""}${rows.some(row=>row.key==="range_estimated") ? "<p><b>Proyección indicada al 100 %:</b> extrapolación de autonomía restante del vehículo ÷ SOC × 100; no es una medición independiente de autonomía real.</p>" : ""}${rows.some(row=>row.key==="range_cltc") ? "<p><b>Autonomía en condiciones favorables:</b> kilómetros restantes según la estimación optimista del vehículo.</p>" : ""}${rows.some(row=>row.key==="range_cltc_estimated") ? "<p><b>Autonomía en condiciones favorables al 100 %:</b> autonomía calculada a partir de la referencia favorable del vehículo y del SOC.</p>" : ""}${chargingLegend ? "<p><b>Marcas verticales:</b> indican cuándo comenzó una sesión de carga.</p>" : ""}<p>Toca la gráfica o pasa el ratón por encima para consultar la lectura más cercana. Usa las flechas del teclado para recorrer las muestras.</p>`)}
    </section>`;
  }
  _bindRangeChartInteractions() {
    this._bindHistoricalChartInteractions(".range-history-chart", ".range-data-point", false);
  }

  _bindHistoricalChartInteractions(chartSelector, pointSelector, dateOnly) {
    if (typeof this.shadowRoot?.querySelector !== "function") return;
    const chart = this.shadowRoot.querySelector(chartSelector);
    const svg = chart?.querySelector("svg"), tooltip = chart?.querySelector(".range-chart-tooltip");
    const viewport = chart?.querySelector(".range-chart-scroll");
    if (!svg || !tooltip || !viewport) return;
    // The incremental renderer keeps this SVG mounted but aborts all old
    // render listeners. A DOM flag alone would permanently disable inspection
    // after the first sensor update. Rebind once per render generation.
    if (!this._renderListeners && svg.dataset.interactionsBound === "true") return;
    svg.dataset.interactionsBound = "true";
    this._historicalChartSelections ||= new WeakMap();
    const groups = new Map();
    for (const point of svg.querySelectorAll(pointSelector)) {
      const time = Number(point.dataset.time), x = Number(point.getAttribute("cx"));
      if (!Number.isFinite(time) || !Number.isFinite(x)) continue;
      if (!groups.has(time)) groups.set(time, {time,x,points:[]});
      groups.get(time).points.push(point);
    }
    const dates = [...groups.values()].sort((a,b)=>a.x-b.x);
    if (!dates.length) return;
    dates.forEach((group,index)=>group.index=index);
    const priorTime = this._historicalChartSelections.get(svg);
    let selected = -1;
    const hide = () => {
      tooltip.classList.remove("visible");
      this._historicalChartSelections.delete(svg);
      selected = -1;
    };
    const show = group => {
      if (!group) return hide();
      if (selected===group.index && tooltip.classList.contains("visible")) return;
      selected = group.index;
      const options = {day:"2-digit",month:"short",year:"numeric",timeZone:chargeTrackTimeZone(this._hass),...(dateOnly?{}:{hour:"2-digit",minute:"2-digit"})};
      const date = new Intl.DateTimeFormat(this._hass?.locale?.language || this._hass?.language || "es-ES",options).format(new Date(group.time));
      const rows = group.points.map(item => '<div class="range-tooltip-row"><span class="range-tooltip-name"><i class="range-tooltip-dot" style="background:'+item.dataset.color+'"></i>'+this._escape(item.dataset.series)+'</span><b>'+this._escape(item.dataset.value)+' '+this._escape(item.dataset.unit || "km")+'</b></div>').join("");
      tooltip.innerHTML = chargeTrackMarkup('<strong>'+this._escape(date)+'</strong>'+rows,this._hass);
      tooltip.classList.add("visible");
      // The tooltip is a sibling of the horizontal scroller, so its rows
      // cannot be clipped by the very short SVG on a narrow phone.
      const rect=chart.getBoundingClientRect(), view=viewport.getBoundingClientRect(), point=group.points[0].getBoundingClientRect();
      const x=point.left+point.width/2-rect.left, y=point.top+point.height/2-rect.top;
      const tooltipWidth=tooltip.offsetWidth, tooltipHeight=tooltip.offsetHeight;
      const minLeft=view.left-rect.left+4, maxLeft=Math.max(minLeft, minLeft+viewport.clientWidth-tooltipWidth-8);
      const rightCandidate=x+12, leftCandidate=x-tooltipWidth-12;
      tooltip.style.left=Math.max(minLeft,Math.min(maxLeft,rightCandidate<=maxLeft?rightCandidate:leftCandidate))+"px";
      tooltip.style.top=Math.max(4,Math.min(Math.max(4,chart.clientHeight-tooltipHeight-4),y-tooltipHeight-8))+"px";
      this._historicalChartSelections.set(svg,group.time);
    };
    const inspect = event => {
      const target = event.target.closest?.(pointSelector);
      if (target) { show(groups.get(Number(target.dataset.time))); return; }
      // A fingertip need not hit a tiny SVG circle. Choose the closest
      // actual observation in time within the plotted observations, never
      // interpolate a value or substitute a different series' missing data.
      const bounds = svg.getBoundingClientRect();
      if (!bounds.width) return;
      const x=(event.clientX-bounds.left)*svg.viewBox.baseVal.width/bounds.width;
      const tolerance=10*svg.viewBox.baseVal.width/bounds.width;
      if(x<dates[0].x-tolerance||x>dates[dates.length-1].x+tolerance) return hide();
      let lo=0, hi=dates.length;
      while(lo<hi){const mid=(lo+hi)>>1;if(dates[mid].x<x)lo=mid+1;else hi=mid;}
      const left=dates[lo-1],right=dates[lo];
      show(!left?right:!right?left:Math.abs(left.x-x)<=Math.abs(right.x-x)?left:right);
    };
    this._listenRender(svg,"pointermove",e=>{if(e.pointerType!=="touch"||e.buttons)inspect(e);});
    this._listenRender(svg,"pointerdown",inspect);
    this._listenRender(svg,"pointerleave",e=>{if(e.pointerType!=="touch")hide();});
    this._listenRender(svg,"pointercancel",hide);
    this._listenRender(svg,"focusin",e=>{const p=e.target.closest?.(pointSelector);if(p)show(groups.get(Number(p.dataset.time)));});
    this._listenRender(svg,"focusout",e=>{if(!svg.contains(e.relatedTarget))hide();});
    this._listenRender(svg,"keydown",e=>{
      if(e.key==="Escape"){hide();return;}
      if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
      e.preventDefault();
      const index=e.key==="Home"?0:e.key==="End"?dates.length-1:selected<0?(e.key==="ArrowLeft"?dates.length-1:0):Math.max(0,Math.min(dates.length-1,selected+(e.key==="ArrowLeft"?-1:1)));
      show(dates[index]);
    });
    if(groups.has(priorTime))show(groups.get(priorTime));else hide();
  }

  _createFallbackVehicle(markup) {
    const template = document.createElement("template");
    template.innerHTML = markup;
    return template.content.firstElementChild;
  }

  _escape(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
      "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"
    })[char]);
  }

  static getConfigElement() { return document.createElement("ev-charge-tracker-card-editor"); }
  static getStubConfig() { return { name: "Mi vehículo", entities: {} }; }
}

class EVChargeTrackerCardEditor extends HTMLElement {
  constructor() {
    super();
    this._config = {};
    this._hass = null;
    this._profiles = [];

    this._built = false;
    this._manualMode = false;
  }

  setConfig(config) {
    this._config = { ...(config || {}), entities: { ...(config?.entities || {}) } };
    this._syncControls();
  }

  set hass(hass) {
    const changedLanguage=chargeTrackLanguage(this._hass)!==chargeTrackLanguage(hass);
    if(changedLanguage)this._built=false;
    this._hass = hass;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._build();
    this.shadowRoot.querySelectorAll("ha-entity-picker").forEach(picker => { picker.hass = hass; });
    this._loadProfiles(changedLanguage);
  }

  _build() {
    if (this._built) return;
    const fields = [
      ["status","Estado de carga"],["energy","Energía"],["cost","Coste"],
      ["soc_start","Batería al inicio"],["soc_end","Batería al final"],
      ["soc_increase","Aumento de batería"],["soc_rate","Velocidad SOC por hora"],["range_rate","Autonomía ganada por hora"],["vampire_drain","Batería en reposo · Consumo estimado"],["current_soc","Batería actual"],["soc_target","SOC objetivo (sensor del vehículo o cargador)"],["power","Potencia instantánea de carga (W o kW)"],
      ["odometer","Odómetro"],["range","Autonomía indicada"],["range_cltc","Autonomía CLTC (opcional)"],["plugged","Cable conectado"],["parked","Vehículo aparcado (necesario para analizar consumo en reposo)"],
      ["duration","Duración"],["history","Histórico"],["categorized_energy_efficiency","Eficiencia de carga · Categoría"],["categorized_input_energy","Energía de entrada medida · Categoría"],["battery_health_soh","Salud batería · SOH"],["battery_health_capacity","Salud batería · Capacidad"],["battery_health_degradation","Salud batería · Pérdida"],["battery_health_samples","Salud batería · Sesiones válidas"],["battery_health_confidence","Salud batería · Confianza"],["manual_finalize","Confirmar finalización manual"],
    ];
    this.shadowRoot.innerHTML = chargeTrackMarkup([
      "<style>",
      ":host{display:block;color:var(--primary-text-color)}",
      ".field{display:block;margin:14px 0}label{display:block;margin-bottom:7px;font-size:13px;font-weight:600}",
      "input,select{box-sizing:border-box;width:100%;padding:11px 12px;border:1px solid var(--divider-color);border-radius:12px;background:var(--card-background-color);color:var(--primary-text-color)}",
      "ha-entity-picker{display:block;width:100%}.hint{font-size:12px;color:var(--secondary-text-color);line-height:1.45;margin:7px 0 12px}",
      ".profile{padding:14px;border:1px solid var(--divider-color);border-radius:14px;background:var(--secondary-background-color);margin:10px 0 16px}",

      ".state-legend{margin:12px 0;padding:12px;border:1px solid var(--divider-color);border-radius:12px;background:var(--card-background-color)}@media(max-width:520px){.state-legend-grid{gap:12px}.state-legend-item{flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:4px}.state-legend-visual{margin-inline:auto;width:100%;max-width:156px}.state-legend-item{min-width:0}}.state-legend>strong{font-size:13px}.state-legend-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:10px}.state-legend-item{display:flex;align-items:center;gap:8px;min-width:0;font-size:11px;color:var(--secondary-text-color)}.scene-preview{display:block;width:112px;max-width:100%;height:auto;object-fit:contain;flex:none}.state-legend-visual{position:relative;width:156px;height:110px;flex:none;overflow:hidden}.state-legend-visual>img{display:block;width:100%;height:100%;object-fit:contain}.state-legend-effects{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:visible}.state-legend-effects path{fill:none;stroke-linecap:round;stroke-width:7;stroke-dasharray:12 22;opacity:0}.state-legend-effects .energy-particle{fill:#effff2;stroke:#00f05a;stroke-width:5;opacity:0;filter:drop-shadow(0 0 12px #00ff55)}.state-legend-visual.state-charging .energy-particle{opacity:1;animation:particle-pulse .48s ease-in-out infinite alternate}.state-legend-visual.state-charging .legend-energy-flow{stroke:#00f05a;stroke-width:13;stroke-dasharray:14 18;opacity:1;filter:drop-shadow(0 0 9px #00ff55);animation:cable-energy-flow .32s linear infinite}.state-legend-visual.state-finishing .legend-finishing-flow{stroke:#55d9e8;opacity:.9;filter:drop-shadow(0 0 4px #55d9e8);stroke-dasharray:2 14;animation:finishing-pulse 1.8s ease-in-out infinite}@keyframes cable-energy-flow{to{stroke-dashoffset:-90}}@keyframes finishing-pulse{0%,100%{opacity:.35;stroke-width:4}50%{opacity:1;stroke-width:8}}.state-legend-visual.state-unavailable>img{opacity:.42;filter:grayscale(1)}.state-legend-visual.state-not-configured>img{filter:grayscale(.85);opacity:.72}@media(prefers-reduced-motion:reduce){.state-legend-visual .legend-energy-flow,.state-legend-visual .legend-finishing-flow,.state-legend-visual .energy-particle{display:none!important}}@media(max-width:420px){.state-legend-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}",
      "button{margin:8px 8px 0 0;padding:9px 13px;border:0;border-radius:10px;background:var(--primary-color);color:var(--text-primary-color,var(--primary-background-color));font-weight:600;cursor:pointer}",
      ".secondary{background:var(--secondary-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color)}",

      ".hidden{display:none!important}#entityFields{border-top:1px solid var(--divider-color);padding-top:8px;margin-top:12px}",
      "</style>",
      "<div>",
      "<div class='profile'>",
      "<label for='profileSelect'>Perfil del vehículo y cargador</label>",
      "<select id='profileSelect'><option value=''>Selecciona un perfil…</option></select>",
      "<p id='profileHint' class='hint'>Selecciona el perfil de ChargeTrack. Los sensores se configuran únicamente en las opciones de la integración.</p>",
      "<div class='state-legend' aria-label='Leyenda de estados del cargador'><strong>Estados visuales del cargador (10)</strong><div class='state-legend-grid'><div class='state-legend-item'><div class='state-legend-visual state-error'><img src='/ev_charge_tracker/pixel-art/alerta_anomalia_ochentera.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Anomalía de conexión'></div><span>Anomalía de conexión</span></div><div class='state-legend-item'><div class='state-legend-visual state-error'><img src='/ev_charge_tracker/pixel-art/cargador_error_ochentero.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Error del cargador'></div><span>Error del cargador</span></div><div class='state-legend-item'><div class='state-legend-visual state-charging'><img src='/ev_charge_tracker/pixel-art/coche_carga_fondo_transparente.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Cargando'></div><span>Cargando</span></div><div class='state-legend-item'><div class='state-legend-visual state-connected'><img src='/ev_charge_tracker/pixel-art/cargador_esperando_ochentero_waiting_doc_v2.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Listo para cargar · Cable conectado'></div><span>Listo · Cable conectado</span></div><div class='state-legend-item'><div class='state-legend-visual state-pause'><img src='/ev_charge_tracker/pixel-art/cargador_error_ochentero_pause_arcade.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Sesión pausada'></div><span>Pausada</span></div><div class='state-legend-item'><div class='state-legend-visual state-stop-connected'><img src='/ev_charge_tracker/pixel-art/cargador_error_ochentero_stop_arcade.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Carga detenida · Cable conectado'></div><span>Detenida · Cable conectado</span></div><div class='state-legend-item'><div class='state-legend-visual state-completed'><img src='/ev_charge_tracker/pixel-art/carga_completa_ochentera_charged_solid.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Carga completada pendiente de consolidación'></div><span>Completada · Pendiente de guardar</span></div><div class='state-legend-item'><div class='state-legend-visual state-idle'><img src='/ev_charge_tracker/pixel-art/idle.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Inactivo, sin cable conectado'></div><span>Inactivo · Sin cable</span></div><div class='state-legend-item'><div class='state-legend-visual state-unavailable'><img src='/ev_charge_tracker/pixel-art/unavailable.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Estado no disponible'></div><span>No disponible</span></div><div class='state-legend-item'><div class='state-legend-visual state-not-configured'><img src='/ev_charge_tracker/pixel-art/not_configured.gif?v=" + CARD_VERSION + "\' loading=\'lazy\' alt='Sin configurar'></div><span>Sin configurar</span></div></div></div>",
      "<button id='refreshProfiles' type='button' class='secondary'>Actualizar perfiles</button>",
      "</div>",
      "<label class='field'>Nombre visible<input id='name' placeholder='Mi vehículo'></label>",
      "<label class='field'>Densidad de información<select id='display_mode'><option value='compact'>Compacto · esencial</option><option value='balanced'>Equilibrado · resumen</option><option value='complete'>Completo · histórico</option></select></label>",
      "<label class='field'>Apariencia<select id='theme_mode'><option value='auto'>Automática</option><option value='light'>Clara</option><option value='dark'>Oscura</option></select></label>",
      "<label class='field'>Mostrar gráfica de evolución de autonomía<select id='show_range_history'><option value='true'>Sí</option><option value='false'>No</option></select></label>",
      "<label class='field'>Periodo de la gráfica de autonomía<select id='range_history_period'><option value='30d'>30 días</option><option value='3m'>3 meses</option><option value='9m'>9 meses</option><option value='1y'>1 año</option><option value='2y'>2 años</option><option value='3y'>3 años</option><option value='all'>Todo el histórico</option></select></label>",
      "<label class='field'>Mostrar gráfica de evolución del consumo<select id='show_consumption_history'><option value='false'>No</option><option value='true'>Sí</option></select></label>",
       "<label class='field'>Periodo de la gráfica de consumo<select id='consumption_history_period'><option value='30d'>30 días</option><option value='3m'>3 meses</option><option value='9m'>9 meses</option><option value='1y'>1 año</option><option value='2y'>2 años</option><option value='3y'>3 años</option><option value='all'>Todo el histórico</option></select></label>",
      "<p class='hint'>Los sensores de la gráfica de consumo se configuran en ChargeTrack → Opciones → Sensores y comportamiento. Deben disponer de estadísticas de largo plazo; energía y kilometraje serán contadores acumulativos.</p>",
       "<p class='hint'>La capacidad nominal y la eficiencia de carga se configuran una sola vez en ChargeTrack → Opciones → Sensores y comportamiento. La tarjeta reutiliza esos mismos valores para la previsión y la salud de batería.</p>",
      "<button id='manualToggle' type='button' class='secondary'>Editar entidades manualmente</button>",
      "<div id='entityFields' class='hidden'>",
      fields.map(([key,label]) => "<label class='field'>" + label + "<ha-entity-picker data-key='" + key + "'" + (["soc_target", "power"].includes(key) ? "" : " allow-custom-entity") + "></ha-entity-picker></label>").join(""),
      "</div>",
      "<label class='field'>Máximo de cargas históricas<input id='max_history' type='number' min='1' max='50'></label>",
      "<p id='editorFeedback' class='hint' role='status' aria-live='polite'></p>",
      "</div>",
    ].join(""),this._hass);
    this.shadowRoot.getElementById("profileSelect").addEventListener("change", event => {
      const profile = this._profiles.find(item => item.entry_id === event.target.value);
      if (profile) this._applyProfile(profile);
    });
    this.shadowRoot.getElementById("refreshProfiles").addEventListener("click", () => this._loadProfiles(true));
    this.shadowRoot.getElementById("manualToggle").addEventListener("click", () => {
      if (this._config.profile_entry_id) return;
      this._manualMode = !this._manualMode;
      this._syncControls();
    });
    ["name","display_mode","theme_mode","range_history_period","consumption_history_period","show_range_history","show_consumption_history","max_history"].forEach(id => {
      this.shadowRoot.getElementById(id).addEventListener("change", () => this._updateSimpleConfig());
    });
    this.shadowRoot.querySelectorAll("ha-entity-picker").forEach(picker => {
      picker.addEventListener("value-changed", event => {
        if (this._config.profile_entry_id || event.detail?.value !== picker.value) return;
        const key = picker.dataset.key;
        const value = event.detail.value;
        if (key === "soc_target" && value && (!/^(sensor|input_number|number)\./.test(value) || !this._hass?.states?.[value])) {
          const feedback = this.shadowRoot.getElementById("editorFeedback");
          if (feedback) feedback.textContent = chargeTrackText("El SOC objetivo debe ser una entidad existente del vehículo o del cargador (sensor.*, input_number.* o number.*).",this._hass);
          picker.value = this._config.entities?.soc_target || "";
          return;
        }
        const feedback = this.shadowRoot.getElementById("editorFeedback");
        if (key === "soc_target" && feedback) feedback.textContent = "";
        this._updateEntity(key, value);
      });
    });
    this._built = true;
    this._syncControls();
  }

  async _loadProfiles(force = false) {
    if (!this._hass || typeof this._hass.callWS !== "function" || this._profilesLoading) return;
    if (this._profilesLoaded && !force) return;
    this._profilesLoading = true;
    try {
      const result = await this._hass.callWS({ type: "ev_charge_tracker/profiles" });
      this._profiles = Array.isArray(result?.profiles) ? result.profiles : [];
      const select = this.shadowRoot?.getElementById("profileSelect");
      const selectedId = this._config.profile_entry_id || "";
      if (select) {
        select.innerHTML = chargeTrackMarkup("<option value=''>Selecciona un perfil…</option>",this._hass) +
          this._profiles.map(p => "<option value='" + this._esc(p.entry_id) + "'>" +
            this._esc((p.vehicle_name || chargeTrackText("Vehículo",this._hass)) + " · " + (p.charger_name || chargeTrackText("Cargador",this._hass))) + "</option>").join("");
        select.value = selectedId;
      }

      // Existing linked cards migrate automatically, including YAML saved
      // with the former manual override flag. An unlinked legacy card is
      // adopted only when its history identifies an exact profile, or it is
      // a genuinely new blank card with exactly one profile.
      const selectedProfile = this._profiles.find(profile => profile.entry_id === selectedId);
      const configuredEntities = this._config.entities || {};
      const matchingHistory = !selectedId && configuredEntities.history
        ? this._profiles.filter(profile => profile.entities?.history === configuredEntities.history)
        : [];
      const newCard = !selectedId && !Object.values(configuredEntities).some(Boolean);
      const resolved = selectedProfile || (matchingHistory.length === 1 ? matchingHistory[0]
        : newCard && this._profiles.length === 1 ? this._profiles[0] : null);
      if (resolved) this._applyProfile(resolved);
      const hint = this.shadowRoot?.getElementById("profileHint");
      if (hint) hint.textContent = chargeTrackText(resolved
        ? "Entidades sincronizadas con la integración. Edita sensores en ChargeTrack → Opciones; aquí solo se configura la presentación."
        : selectedId ? "Perfil no disponible. Selecciona el perfil correcto; las entidades guardadas no se utilizan."
        : "Selecciona un perfil para sincronizar las entidades. Las tarjetas antiguas sin perfil pueden conservar sus entidades manuales.",this._hass);
      this._profilesLoaded = true;
      this._syncControls();
    } catch (_) {
      const hint = this.shadowRoot?.getElementById("profileHint");
      if (hint) hint.textContent = chargeTrackText("No se han podido cargar los perfiles; puedes seguir usando la configuración guardada.",this._hass);
    } finally {
      this._profilesLoading = false;
    }
  }

  _applyProfile(profile) {
    const next = chargeTrackApplyProfile(this._config, profile);
    this._manualMode = false;
    const changed = JSON.stringify(this._config) !== JSON.stringify(next);
    this._config = next;
    this._syncControls();
    if (changed) this._fireConfigChanged();
  }

  _syncControls() {
    if (!this.shadowRoot || !this._built) return;
    const get = id => this.shadowRoot.getElementById(id);
    get("name").value = this._config.name || "";
    get("display_mode").value = this._config.display_mode || "balanced";
    get("theme_mode").value = this._config.theme_mode || "auto";
    get("range_history_period").value = this._config.range_history_period || "30d";
    get("consumption_history_period").value = this._config.consumption_history_period || this._config.range_history_period || "30d";
    get("show_range_history").value = this._config.show_range_history === false ? "false" : "true";
    get("show_consumption_history").value = this._config.show_consumption_history === true ? "true" : "false";
    get("max_history").value = this._config.max_history || 8;
    const profileSelect = get("profileSelect");
    if (profileSelect) profileSelect.value = this._config.profile_entry_id || "";
    const linked = Boolean(this._config.profile_entry_id);
    get("entityFields").classList.toggle("hidden", linked || !this._manualMode);
    get("manualToggle").classList.toggle("hidden", linked);
    get("manualToggle").textContent = chargeTrackText(this._manualMode ? "Ocultar entidades manuales" : "Editar entidades manualmente",this._hass);
    this.shadowRoot.querySelectorAll("ha-entity-picker").forEach(picker => {
      picker.disabled = linked;
      picker.value = this._config.entities?.[picker.dataset.key] || "";
      picker.hass = this._hass;
      if (picker.dataset.key === "soc_target") picker.includeDomains = ["sensor", "input_number", "number"];
      if (picker.dataset.key === "power") picker.includeDomains = ["sensor"];
    });
  }

  _updateSimpleConfig() {
    const next = { ...this._config };
    ["name","display_mode","theme_mode","range_history_period","consumption_history_period","show_range_history","show_consumption_history","max_history"].forEach(id => {
      const value = this.shadowRoot.getElementById(id).value;
      if (value === "") delete next[id];
      else if (id === "range_history_period" || id === "consumption_history_period") next[id] = ["30d","3m","9m","1y","2y","3y","all"].includes(value) ? value : "30d";
      else if (id === "show_range_history") next[id] = value !== "false";
      else if (id === "show_consumption_history") next[id] = value === "true";
      else if (id === "max_history") next[id] = Math.min(50, Math.max(1, Number(value) || 8));
      else next[id] = value;
    });
    this._config = next;
    this._fireConfigChanged();
  }

  _updateEntity(key, value) {
    if (this._config.profile_entry_id) return;
    const entities = { ...(this._config.entities || {}) };
    if (value) entities[key] = value;
    else delete entities[key];
    this._config = { ...this._config, entities, profile_manual_override: true };
    this._fireConfigChanged();
  }

  _fireConfigChanged() {
    this.dispatchEvent(new CustomEvent("config-changed", {
      detail: { config: this._config }, bubbles: true, composed: true,
    }));
  }

  _esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, c => ({
      "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"
    }[c]));
  }
}
// Display-only localization. Keep original state codes, entity IDs, data-*
// arguments, user-entered names and the charging model unchanged. Spanish
// strings remain the source messages; unsupported HA languages use English.
function chargeTrackLanguage(hass) {
  const language = hass?.locale?.language || hass?.language;
  return !language || String(language).toLowerCase().split(/[-_]/)[0] === "es" ? "es" : "en";
}
const CT_HEALTH_REJECTION_LABELS = Object.freeze({
  "registro_no_valido": "Registro no válido",
  "sesion_no_completada": "Sesión no completada",
  "soc_no_confirmado": "SOC no confirmado",
  "soc_inicial_ausente": "SOC inicial ausente",
  "soc_final_ausente": "SOC final ausente",
  "soc_fuera_de_rango": "SOC fuera de rango",
  "incremento_soc_fuera_de_rango": "Incremento del SOC fuera de rango",
  "fechas_no_validas": "Fechas no válidas",
  "duracion_fuera_de_rango": "Duración fuera de rango",
  "energia_inconsistente": "Energía inconsistente",
  "energia_bateria_independiente_ausente": "Energía independiente de batería ausente",
  "punto_medida_no_verificado": "Punto de medida no verificado",
  "energia_no_validada": "Energía no validada",
  "eficiencia_no_valida": "Eficiencia no válida",
  "energia_ausente_o_no_numerica": "Energía ausente o no numérica",
  "energia_fuera_de_rango": "Energía fuera de rango",
  "capacidad_fuera_de_rango": "Capacidad fuera de rango",
  "sesion_duplicada": "Sesión duplicada",
  "metodo_no_comparable_o_limite": "Método no comparable o límite de muestras",
});
function chargeTrackHealthRejection(reason) {
  const key=String(reason);
  return Object.hasOwn(CT_HEALTH_REJECTION_LABELS,key) ? CT_HEALTH_REJECTION_LABELS[key] : key.replaceAll("_"," ");
}
const CT_EN_LABELS = [
  // Complete dynamic messages; preserve semantics and avoid word-by-word mixtures.
  ["Registro no válido", "Invalid record"],
  ["Sesión no completada", "Session not completed"],
  ["SOC no confirmado", "SOC not confirmed"],
  ["SOC inicial ausente", "Initial SOC missing"],
  ["SOC final ausente", "Final SOC missing"],
  ["SOC fuera de rango", "SOC out of range"],
  ["Incremento del SOC fuera de rango", "SOC increase out of range"],
  ["Fechas no válidas", "Invalid dates"],
  ["Duración fuera de rango", "Duration out of range"],
  ["Energía inconsistente", "Inconsistent energy"],
  ["Energía independiente de batería ausente", "Independent battery energy missing"],
  ["Punto de medida no verificado", "Measurement point unverified"],
  ["Energía no validada", "Energy not validated"],
  ["Eficiencia no válida", "Invalid efficiency"],
  ["Energía ausente o no numérica", "Energy missing or non-numeric"],
  ["Energía fuera de rango", "Energy out of range"],
  ["Capacidad fuera de rango", "Capacity out of range"],
  ["Sesión duplicada", "Duplicate session"],
  ["Método no comparable o límite de muestras", "Non-comparable method or sample limit"],
  ["Previsión doméstica AC hasta tu objetivo de batería", "Home AC charging forecast to your battery target"],
  ["Previsión doméstica DC hasta tu objetivo de batería", "Home DC charging forecast to your battery target"],
  ["Últimas lecturas disponibles; los datos pueden haber cambiado.", "Last available readings; the data may have changed."],
  ["ENERGÍA EN BATERÍA ·", "BATTERY ENERGY ·"],
  ["Evolución", "Trend"],
  ["sesiones sólo disponibles en estadísticas; consulta los datos conservados.", "sessions are only available in statistics; see the retained data."],
  ["El importe mostrado solo incluye la parte del consumo con precio conocido; el coste final puede variar.", "The amount shown includes only energy with a known price; the final cost may vary."],
  ["Las curvas públicas requieren telemetría del vehículo; no se recrean muestras ausentes.", "Public charging curves require vehicle telemetry; missing samples are not reconstructed."],
  ["Intervalo sin lecturas de", "Interval with no readings for"],
  ["Periodo de autonomía", "Range period"],
  ["Periodo de consumo", "Consumption period"],
  ["No se han podido consultar las estadísticas. Se volverá a intentar automáticamente. Comprueba que los sensores obligatorios de energía y kilometraje tienen estadísticas de largo plazo; la media de seis semanas es opcional.", "Statistics could not be retrieved. The card will retry automatically. Check that the required energy and odometer sensors have long-term statistics; the six-week average is optional."],
  ["SOC y autonomía se han actualizado en momentos distintos; esperando una pareja coherente.", "SOC and range were updated at different times; waiting for a consistent pair of readings."],
  ["La autonomía se calcula a partir de las lecturas históricas disponibles; los sensores opcionales se muestran sólo si tienen datos suficientes.", "Range is calculated from available historical readings; optional sensors are displayed only when enough data is available."],
  ["Esperando una nueva carga", "Waiting for a new charge"],
  ["Telemetría recuperada", "Telemetry recovered"],
  ["Sesión recuperada tras reiniciar Home Assistant", "Session recovered after restarting Home Assistant"],
  ["Carga detectada al iniciar Home Assistant", "Charge detected at Home Assistant startup"],
  ["Lectura no disponible:", "Reading unavailable:"],
  ["Carga reanudada según el cargador", "Charging resumed according to the charger"],
  ["Carga pública detectada", "Public charge detected"],
  ["Carga pública consolidada", "Public charge finalized"],
  ["Sesión iniciada", "Session started"],
  ["Carga terminada; pendiente de consolidación", "Charging ended; awaiting finalization"],
  ["Referencia inicial de energía establecida", "Initial energy reference established"],
  ["Contador reiniciado; nueva referencia establecida", "Meter reset; new reference established"],
  ["Unidad de energía no compatible:", "Unsupported energy unit:"],
  ["sin unidad", "no unit"],
  ["Tarifas no válidas: tramo no contabilizado", "Invalid tariffs: interval not accounted for"],
  ["Energía detectada durante pausa sin intervalo tarifario atribuible", "Energy detected during a pause with no attributable tariff interval"],
  ["Precio dinámico no disponible para parte de la energía", "Dynamic price unavailable for part of the energy"],
  ["Intervalo o energía no válidos.", "Invalid interval or energy."],
  ["No hay tarifa configurada para", "No tariff configured for"],
  ["El número de periodos debe ser 1, 2 o 3.", "The number of periods must be 1, 2 or 3."],
  ["El precio debe ser un número finito no negativo.", "The price must be a finite non-negative number."],
  ["Sesión pendiente; se conserva hasta odómetro y SOC válidos", "Session pending; retained until valid odometer and SOC readings are available"],
  ["Fin del cargador detectado; comprobando señales de seguridad", "Charger completion detected; checking safety signals"],
  ["Potencia activa; sesión mantenida en curso", "Power is active; keeping the session in progress"],
  ["Sesión pendiente; esperando una nueva señal del cargador", "Session pending; waiting for a new charger signal"],
  ["Carga reanudada; se conserva la sesión", "Charging resumed; retaining the session"],
  ["Recuperación tras reinicio: el cargador doméstico no ofreció un estado válido en 5 minutos", "Recovery after restart: the home charger did not report a valid state within 5 minutes"],
  ["Recuperación tras reinicio; esperando un estado válido del cargador doméstico", "Recovery after restart; waiting for a valid home charger state"],
  ["Recuperación tras reinicio; esperando una marca temporal válida del cargador doméstico", "Recovery after restart; waiting for a valid home charger timestamp"],
  ["Recuperación tras reinicio; esperando 30 s de estado del cargador doméstico sin cambios", "Recovery after restart; waiting for 30 s of an unchanged home charger state"],
  ["Sesión recuperada; el cargador doméstico continúa indicando carga activa", "Session recovered; the home charger still reports active charging"],
  ["Recuperación tras reinicio; comprobando desconexión física del cable", "Recovery after restart; checking physical cable disconnection"],
  ["Carga activa según el cargador doméstico", "Home charger reports active charging"],
  ["Esperando fin de carga o desconexión física del cable", "Waiting for charging to end or the cable to be disconnected"],
  ["Sesión pendiente; hora de fin no válida", "Session pending; invalid end time"],
  ["Fin de carga doméstica detectado; sesión pendiente de consolidación: esperando", "Home charging ended; session awaiting finalization: waiting for"],
  ["odómetro aumentado y SOC válido", "odometer increase and valid SOC"],
  ["odómetro aumentado", "odometer increase"],
  ["SOC válido", "valid SOC"],
  ["Carga pendiente de confirmación manual", "Charge awaiting manual confirmation"],
  ["Recuperación tras reinicio; esperando 30 s de lecturas estables del EVSE", "Recovery after restart; waiting for 30 s of stable EVSE readings"],
  ["Potencia activa detectada; la sesión continúa", "Active power detected; the session continues"],
  ["Esperando la señal de fin del cargador", "Waiting for the charger completion signal"],
  ["Fin del cargador detectado; esperando una lectura OFF válida", "Charger completion detected; waiting for a valid OFF reading"],
  ["Otra señal de carga no está confirmada OFF; se mantiene la sesión", "Another charging signal is not confirmed OFF; retaining the session"],
  ["Potencia activa detectada; se mantiene la sesión", "Active power detected; retaining the session"],
  ["Fin del cargador detectado; validando estabilidad", "Charger completion detected; checking stability"],
  ["Fin del cargador detectado; esperando una lectura válida de energía", "Charger completion detected; waiting for a valid energy reading"],
  ["Energía todavía activa o contador actualizándose; esperando estabilidad", "Energy is still active or the meter is updating; waiting for stability"],
  ["Última carga consolidada", "Last charge finalized"],
  ["Confirmación manual bloqueada: actividad de carga no descartada; falta confirmar que todas las señales están OFF", "Manual confirmation blocked: charging activity has not been ruled out; all signals must be confirmed OFF"],
  ["Información", "Information"],
  ["En espera", "Idle"],
  ["Cargando", "Charging"],
  ["Sesión pausada", "Session paused"],
  ["Carga detenida", "Charging stopped"],
  ["Carga detenida · Confirmando fin", "Charging stopped · Confirming end"],
  ["Revisar datos", "Check data"],
  ["Perfil no disponible", "Profile unavailable"],
  ["Sin conexión con el perfil", "Profile offline"],
  ["Sincronizando perfil", "Syncing profile"],
  ["Estado sin configurar", "Status not configured"],
  ["Estado no disponible", "Status unavailable"],
  ["Completada", "Completed"],
  ["ESTIMACIÓN BATERÍA · ÚLTIMO SOC", "BATTERY ESTIMATE · LAST SOC"],
  ["ENERGÍA BATERÍA ESTIMADA · SOC", "ESTIMATED BATTERY ENERGY · SOC"],
  ["Capacidad de referencia × incremento del SOC", "Reference capacity × SOC increase"],
  ["Última lectura", "Last reading"],
  ["antigüedad desconocida", "unknown age"],
  ["Batería no disponible", "Battery unavailable"],
  ["Batería actualizada", "Battery updated"],
  ["Batería antigua", "Stale battery"],
  ["Odómetro no disponible", "Odometer unavailable"],
  ["Odómetro actualizado", "Odometer updated"],
  ["Odómetro antiguo", "Stale odometer"],
  ["Objetivo antiguo", "Stale target"],
  ["Sin telemetría configurada", "No telemetry configured"],
  ["no disponible", "unavailable"],
  ["BMS · Última lectura", "BMS · Last reading"],
  ["Recopilando datos", "Collecting data"],
  ["Confianza baja", "Low confidence"],
  ["Confianza media", "Medium confidence"],
  ["Confianza alta", "High confidence"],
  ["Dato comunicado por el BMS", "BMS-reported value"],
  ["Estimación orientativa · eficiencia supuesta", "Indicative estimate · assumed efficiency"],
  ["Estimación por energía medida en batería", "Estimate from measured battery energy"],
  ["Estimación de capacidad", "Capacity estimate"],
  ["Contador del cargador", "Charger meter"],
  ["Ticket del cargador", "Charger receipt"],
  ["Telemetría del vehículo", "Vehicle telemetry"],
  ["Contador parcial", "Partial meter"],
  ["Cargador/ticket completo", "Complete charger/receipt"],
  ["Contador sin confirmar cobertura", "Meter coverage unconfirmed"],
  ["Sólo telemetría del vehículo", "Vehicle telemetry only"],
  ["Solo telemetría del vehículo", "Vehicle telemetry only"],
  ["Origen sin clasificar", "Unclassified source"],
  ["Sin energía registrada", "No energy recorded"],
  ["COSTE CONSOLIDADO", "FINAL COST"],
  ["COSTE PARCIAL", "PARTIAL COST"],
  ["COSTE NO DISPONIBLE", "COST UNAVAILABLE"],
  ["Tiempo efectivo", "Active charge time"],
  ["Tiempo efectivo registrado", "Recorded active charge time"],
  ["Tiempo de sesión", "Session time"],
  ["Tiempo de sesión (incluidas pausas)", "Session time (including pauses)"],
  ["Registro parcial del tiempo efectivo", "Partial active-time recording"],
  ["Varios periodos", "Multiple periods"],
  ["Precio estimado", "Estimated price"],
  ["Precio fijo", "Fixed price"],
  ["Precio del sensor", "Sensor price"],
  ["Tarifa aplicada", "Tariff applied"],
  ["Tarifa no disponible", "Tariff unavailable"],
  ["DOMÉSTICA · AC", "HOME · AC"],
  ["DOMÉSTICA · DC", "HOME · DC"],
  ["PÚBLICA · AC", "PUBLIC · AC"],
  ["PÚBLICA · DC", "PUBLIC · DC"],
  ["SIN CLASIFICAR", "UNCLASSIFIED"],
  ["TICKET MANUAL · MEDIDA", "MANUAL RECEIPT · MEASURED"],
  ["TICKET MANUAL · ESTIMADA", "MANUAL RECEIPT · ESTIMATED"],
  ["MEDICIÓN DIRECTA", "DIRECT MEASUREMENT"],
  ["ESTIMACIÓN POR SOC", "SOC ESTIMATE"],
  ["EN CURSO", "IN PROGRESS"],
  ["TIPO DE CARGA NO CLASIFICADO", "UNCLASSIFIED CHARGE TYPE"],
  ["CONFIGURA CAPACIDAD", "CONFIGURE CAPACITY"],
  ["DATOS INCONSISTENTES", "INCONSISTENT DATA"],
  ["RESOLUCIÓN INSUFICIENTE", "INSUFFICIENT RESOLUTION"],
  ["ESPERANDO CONTADOR DEL CARGADOR", "WAITING FOR CHARGER METER"],
  ["MEDICIÓN INCOMPLETA", "INCOMPLETE MEASUREMENT"],
  ["PUNTO DE MEDIDA NO VALIDADO", "MEASUREMENT POINT NOT VERIFIED"],
  ["ESPERANDO ENERGÍA AC", "WAITING FOR AC ENERGY"],
  ["SOC PROVISIONAL", "PROVISIONAL SOC"],
  ["ESPERANDO SOC", "WAITING FOR SOC"],
  ["SIN DATOS", "NO DATA"],
  ["ENERGÍA DE ENTRADA · TICKET MANUAL", "INPUT ENERGY · MANUAL RECEIPT"],
  ["ENERGÍA DE ENTRADA · CARGADOR", "INPUT ENERGY · CHARGER"],
  ["ENERGÍA EN BATERÍA · MEDIDA", "BATTERY ENERGY · MEASURED"],
  ["ENERGÍA EN BATERÍA · ESTIMADA", "BATTERY ENERGY · ESTIMATED"],
  ["PÉRDIDAS CALCULADAS", "CALCULATED LOSSES"],
  ["Eficiencia energética por categoría", "Energy efficiency by category"],
  ["Información sobre eficiencia de carga", "About charging efficiency"],
  ["Configura la capacidad de referencia de la batería para estimar la energía almacenada.", "Configure the reference battery capacity to estimate stored energy."],
  ["El cambio de SOC es demasiado pequeño para estimar la energía almacenada con fiabilidad.", "The SOC change is too small to estimate stored energy reliably."],
  ["La energía de batería supera la energía de entrada del cargador. Se oculta el porcentaje por inconsistencia física.", "Battery energy exceeds charger input energy. The percentage is hidden because the readings are physically inconsistent."],
  ["Configura un contador de salida del cargador o introduce los kWh del ticket tras consolidar la sesión. La potencia OTA del coche no sustituye esa medida.", "Configure a charger-output meter or enter receipt kWh after finalization. Vehicle OTA power is not a substitute."],
  ["La medición del cargador tiene huecos o no cubre toda la sesión; no se calcula eficiencia.", "The charger meter has gaps or incomplete session coverage; efficiency cannot be calculated."],
  ["No se ha verificado el punto físico de medida del cargador. En una carga pública consolidada puedes introducir los kWh del ticket.", "The charger measurement point has not been verified. For a completed public charge, you can enter receipt kWh."],
  ["No se puede determinar si la carga es doméstica AC, pública AC o pública DC. No se calcula una eficiencia categorizada.", "The charging category cannot be determined. Category efficiency cannot be calculated."],
  ["El SOC inicial o final aún no está corroborado; no se publica una eficiencia estimada con ese dato.", "Initial or final SOC is not yet confirmed; estimated efficiency is not published."],
  ["Se necesita SOC inicial y final para estimar la energía almacenada.", "Initial and final SOC are needed to estimate stored energy."],
  ["No hay datos suficientes para calcular la eficiencia.", "Insufficient data to calculate efficiency."],
  ["La energía de entrada procede del contador del lado del cargador o de los kWh del ticket introducidos manualmente. La energía de batería puede ser una lectura directa o una estimación por capacidad × variación de SOC.", "Input energy comes from the charger-side meter or manually entered receipt kWh. Battery energy is a direct reading or estimated from capacity × SOC change."],
  ["AC procede del contador del cargador. DC se estima con capacidad de referencia × variación real del SOC.", "AC energy comes from the charger meter. DC energy is estimated using reference capacity × actual SOC change."],
  ["No se aplica un porcentaje fijo de pérdidas ni se presenta una estimación como lectura del BMS.", "No fixed loss rate is applied, and estimates are not presented as BMS readings."],
  ["Sensibilidad a ±1 punto de SOC, manteniendo la capacidad nominal:", "Sensitivity to ±1 SOC point with nominal capacity:"],
  ["La capacidad real también puede variar.", "Actual capacity may also vary."],
  ["ÚLTIMA ESTIMACIÓN · ACTUALIZANDO", "LAST ESTIMATE · UPDATING"],
  ["ESTIMACIÓN DISPONIBLE", "ESTIMATE AVAILABLE"],
  ["TODO OK · SIN CONSUMO DETECTABLE", "ALL OK · NO DETECTABLE DRAIN"],
  ["POR DEBAJO DE RESOLUCIÓN", "BELOW RESOLUTION"],
  ["CONSUMO DETECTABLE / DÍA", "DETECTABLE DRAIN / DAY"],
  ["ENERGÍA ESTIMADA / DÍA", "ESTIMATED ENERGY / DAY"],
  ["POTENCIA MEDIA EQUIVALENTE", "EQUIVALENT AVG. POWER"],
  ["BATERÍA / DÍA", "BATTERY / DAY"],
  ["Información sobre consumo de batería en reposo", "About parked battery drain"],
  ["Ventana observada:", "Observed window:"],
  ["observaciones", "observations"],
  ["Último valor válido conservado desde", "Last valid reading retained since"],
  ["recopilando una nueva muestra", "collecting a new sample"],
  ["Últimas 24 h:", "Last 24 h:"],
  ["7 días:", "7 days:"],
  ["kWh/día", "kWh/day"],
  ["%/día", "%/day"],
  ["Necesitamos al menos 6 horas de observaciones fiables con el vehículo aparcado y desconectado.", "At least 6 hours of reliable parked, unplugged observations are required."],
  ["La variación del SOC está por debajo de 0,5 puntos porcentuales. No se detecta consumo por encima de la resolución de medida.", "SOC variation is below 0.5 percentage points. No drain above measurement resolution is detected."],
  ["Configura la capacidad de referencia de la batería para convertir la variación de SOC en kWh.", "Configure the reference battery capacity to convert SOC variation into kWh."],
  ["La variación observada supera el límite de plausibilidad; se descarta para evitar mostrar un falso consumo.", "The observed variation exceeds the plausibility limit; it is discarded to avoid reporting false drain."],
  ["Configura un sensor binario de vehículo aparcado y otro de cable desconectado para activar el análisis.", "Configure a parked binary sensor and a disconnected-cable sensor to enable analysis."],
  ["Sin pérdida detectable con la resolución del SOC; 0 es un indicador, no una medición de ausencia de consumo.", "No detectable loss at SOC resolution; 0 is an indicator, not proof of no drain."],
  ["Estimación basada en SOC y capacidad configurada; no es una lectura directa del BMS y puede incluir temperatura o recalibración.", "Estimate based on SOC and configured capacity; not a direct BMS reading and may include temperature or recalibration effects."],
  ["Límite orientativo de resolución (±1 punto de SOC): hasta", "Indicative resolution limit (±1 SOC point): up to"],
  ["No es un límite físico garantizado.", "This is not a guaranteed physical limit."],
  ["Consumo de batería en reposo", "Parked battery drain"],
  ["Telemetría desactualizada", "Telemetry is stale"],
  ["Telemetría no disponible", "Telemetry unavailable"],
  ["Carga activa con cable desconectado", "Active charge with cable disconnected"],
  ["Cable desconectado", "Cable disconnected"],
  ["Listo para cargar · Cable conectado", "Ready to charge · Cable connected"],
  ["Cargando · Flujo de energía activo", "Charging · Energy transfer active"],
  ["Carga detenida · Cable conectado", "Charging stopped · Cable connected"],
  ["Carga finalizada", "Charge finished"],
  ["Estado que requiere atención", "State needs attention"],
  ["Telemetría desactualizada · Sesión abierta", "Stale telemetry · Session open"],
  ["Conexión no disponible", "Connection unavailable"],
  ["Conexión sin monitorizar", "Connection not monitored"],
  ["Sin configurar · Faltan sensores", "Not configured · Missing sensors"],
  ["Doméstica AC", "Home AC"],
  ["Doméstica DC", "Home DC"],
  ["Doméstica · tipo pendiente", "Home · type pending"],
  ["Pública AC", "Public AC"],
  ["Pública DC", "Public DC"],
  ["Pública · tipo pendiente", "Public · type pending"],
  ["Doméstica y pública", "Home and public"],
  ["Todo el histórico", "All history"],
  ["divisa no registrada", "currency not recorded"],
  ["Sólo telemetría", "Telemetry only"],
  ["Sin dato", "No data"],
  ["Cobertura por origen no conservada en estas estadísticas", "Source coverage was not retained in these statistics"],
  ["Periodo de análisis", "Analysis period"],
  ["Energía registrada", "Recorded energy"],
  ["Coste conocido", "Known cost"],
  ["Coste público conocido", "Known public cost"],
  ["Otros costes conocidos", "Other known costs"],
  ["Coste consolidado", "Final cost"],
  ["Coste parcial conocido", "Known partial cost"],
  ["Eficiencia por categoría", "Efficiency by category"],
  ["Cobertura parcial", "Partial coverage"],
  ["Información sobre resumen del histórico", "About the history summary"],
  ["Tiempo efectivo medio", "Average active charge time"],
  ["Tiempo de sesión medio", "Average session time"],
  ["Energía · últimos 6 meses naturales", "Energy · last 6 calendar months"],
  ["Media por carga", "Average per charge"],
  ["No hay periodos con fecha registrada.", "No periods with a recorded date."],
  ["Las cargas sin fecha válida sólo figuran en el total y en el histórico.", "Charges without a valid date appear only in totals and history."],
  ["Información sobre análisis de cargas", "About charge analytics"],
  ["Estadísticas mensuales y anuales", "Monthly and annual statistics"],
  ["Resumen y evolución", "Summary and trends"],
  ["Análisis de cargas", "Charging analytics"],
  ["Coste total conocido", "Total known cost"],
  ["Sólo sesiones con coste completo y energía de entrada válida", "Only sessions with full cost and valid input energy"],
  ["Coste medio", "Average cost"],
  ["cargas con coste y energía válidos", "charges with valid cost and energy"],
  ["Métrica de evolución", "Trend metric"],
  ["Selecciona una barra para ver el detalle", "Select a bar for details"],
  ["Evolución anual", "Annual trend"],
  ["Evolución mensual", "Monthly trend"],
  ["Evolución semanal", "Weekly trend"],
  ["Sin desglose", "No breakdown"],
  ["Coste/kWh", "Cost/kWh"],
  ["Información sobre cargas domésticas y públicas", "About home and public charges"],
  ["Sin método registrado", "Method not recorded"],
  ["Cobertura de coste público:", "Public cost coverage:"],
  ["La eficiencia requiere energía de entrada válida del cargador. La energía de batería se mide o se estima mediante SOC y capacidad nominal. No se combinan AC y DC. El promedio heredado pondera por energía y se desglosa aquí por fuente.", "Efficiency requires valid charger input energy. Battery energy is measured or estimated with SOC and nominal capacity. AC and DC are not combined. The legacy average is energy-weighted and broken down by source here."],
  ["Comparativa doméstica y pública", "Home and public comparison"],
  ["Filtrar por tipo de carga", "Filter by charge type"],
  ["Filtrar histórico por periodo", "Filter history by period"],
  ["Filtros del histórico", "History filters"],
  ["Histórico de cargas", "Charging history"],
  ["Sesiones disponibles sólo en estadísticas", "Sessions available only in statistics"],
  ["Sesiones sólo en estadísticas", "Sessions only in statistics"],
  ["Objetivo: última lectura", "Target: last reading"],
  ["Objetivo de batería no disponible", "Battery target unavailable"],
  ["Objetivo alcanzado", "Target reached"],
  ["Objetivo según última lectura · pendiente de confirmar", "Target based on last reading · unconfirmed"],
  ["Progreso estimado por energía", "Energy-based progress estimate"],
  ["Progreso hacia el objetivo", "Progress to target"],
  ["Progreso registrado:", "Recorded progress:"],
  ["del recorrido hasta el objetivo", "of the progress to target"],
  ["Progreso registrado no disponible", "Recorded progress unavailable"],
  ["última lectura", "last reading"],
  ["Objetivo no disponible", "Target unavailable"],
  ["Progreso hacia el objetivo no disponible", "Target progress unavailable"],
  ["Escala de 0 a 100%", "Scale from 0 to 100%"],
  ["Potencia manual", "Manual power"],
  ["Potencia aprendida", "Learned power"],
  ["Potencia medida", "Measured power"],
  ["Potencia manual · respaldo", "Manual power · fallback"],
  ["Pendiente de aprender", "Waiting for learning"],
  ["Ritmo SOC observado", "Observed SOC rate"],
  ["cargas AC", "AC charges"],
  ["carga doméstica actual", "current home charge"],
  ["carga actual", "current charge"],
  ["Curva DC histórica", "Historical DC curve"],
  ["del recorrido observado", "of the observed progress"],
  ["resto a ritmo actual", "remainder at current rate"],
  ["adaptada al ritmo actual", "adjusted to current rate"],
  ["Ritmo SOC actual constante", "Constant current SOC rate"],
  ["Potencia actual constante", "Constant current power"],
  ["puede variar al subir el SOC", "may vary as SOC rises"],
  ["Potencia media reciente", "Recent average power"],
  ["Potencia actual", "Current power"],
  ["Última potencia conocida · estimación", "Last known power · estimate"],
  ["Potencia habitual · respaldo", "Typical power · fallback"],
  ["SOC estimado", "Estimated SOC"],
  ["Potencia habitual", "Typical power"],
  ["Estimación con últimas lecturas", "Estimate using last readings"],
  ["En pausa", "Paused"],
  ["Calculando tiempo restante…", "Estimating time remaining…"],
  ["Pendiente de aprender potencia", "Waiting to learn power"],
  ["Cargas · Última carga", "Charges · Last charge"],
  ["Indicada por el vehículo", "Vehicle-reported"],
  ["Autonomía no disponible", "Range unavailable"],
  ["AUTONOMÍA", "RANGE"],
  ["Telemetría actual del vehículo", "Current vehicle telemetry"],
  ["BATERÍA ACTUAL", "CURRENT BATTERY"],
  ["KILOMETRAJE", "ODOMETER"],
  ["Batería inicial · provisional", "Initial SOC · provisional"],
  ["Batería inicial · aproximada", "Initial SOC · approximate"],
  ["Batería inicial", "Initial battery"],
  ["Batería final · provisional", "Final SOC · provisional"],
  ["Batería final", "Final battery"],
  ["ENERGÍA REGISTRADA · VEHÍCULO", "RECORDED ENERGY · VEHICLE"],
  ["ENERGÍA ENTREGADA", "DELIVERED ENERGY"],
  ["TELEMETRÍA DEL VEHÍCULO", "VEHICLE TELEMETRY"],
  ["Última sesión consolidada", "Last finalized session"],
  ["Última carga", "Last charge"],
  ["Batería de la última sesión", "Last session battery"],
  ["GUARDADA", "SAVED"],
  ["NO NECESITA CARGA", "NO CHARGE NEEDED"],
  ["POR CONFIRMAR", "UNCONFIRMED"],
  ["EN ESPERA", "IDLE"],
  ["Último SOC", "Last SOC"],
  ["Batería actual", "Current battery"],
  ["Último objetivo", "Last target"],
  ["puntos hasta el objetivo", "points to target"],
  ["Objetivo alcanzado según lectura disponible", "Target reached based on available reading"],
  ["Configura un objetivo de batería válido.", "Configure a valid battery target."],
  ["No es necesario cargar: ya has alcanzado o superado tu objetivo.", "No charge needed: you have reached or exceeded your target."],
  ["Según la última lectura, se alcanzó el objetivo. Actualiza los datos para confirmar si necesitas cargar.", "The last reading indicates the target was reached. Refresh data to confirm whether charging is needed."],
  ["Estimación según la potencia de carga indicada.", "Estimate based on the displayed charging power."],
  ["No hay una lectura válida de batería.", "No valid battery reading is available."],
  ["Configura la capacidad útil de la batería.", "Configure the usable battery capacity."],
  ["Revisa la eficiencia de carga configurada.", "Check the configured charging efficiency."],
  ["Configura una potencia manual o espera a que ChargeTrack aprenda de una sesión válida.", "Set manual power or wait for ChargeTrack to learn from a valid session."],
  ["No se puede calcular la previsión con los datos actuales.", "The forecast cannot be calculated with the current data."],
  ["Pendiente de configurar", "Not configured yet"],
  ["TIEMPO ESTIMADO DE CARGA", "ESTIMATED CHARGING TIME"],
  ["Configura un objetivo de batería para calcular el tiempo necesario.", "Configure a battery target to calculate charging time."],
  ["Previsión de próxima carga", "Next charge forecast"],
  ["Próxima carga", "Next charge"],
  ["Estado de batería", "Battery state"],
  ["Sesión en curso", "Session in progress"],
  ["Transferencia detenida · esperando desconexión o reanudación", "Transfer stopped · waiting for unplug or resume"],
  ["Sesión abierta · esperando nueva telemetría", "Session open · waiting for fresh telemetry"],
  ["Datos en actualización", "Updating data"],
  ["La carga está temporalmente detenida", "Charging is temporarily paused"],
  ["EN PAUSA", "PAUSED"],
  ["RESUMEN", "SUMMARY"],
  ["Aumento de batería no disponible", "Battery increase unavailable"],
  ["puntos porcentuales", "percentage points"],
  ["PUNTOS", "POINTS"],
  ["Batería estimada", "Estimated battery"],
  ["OBJETIVO DE CARGA", "CHARGE TARGET"],
  ["ÚLTIMA POTENCIA", "LAST POWER"],
  ["POTENCIA ACTUAL", "CURRENT POWER"],
  ["Sin cálculo", "Not calculated"],
  ["km/h de autonomía", "km/h of gained range"],
  ["Velocidad real de carga", "Actual charging rate"],
  ["Fin observado", "Observed end"],
  ["En curso", "In progress"],
  ["El cierre se confirma al recibir la desconexión del vehículo. El tiempo efectivo no incluye pausas.", "Completion is confirmed when vehicle disconnect is reported. Active time excludes pauses."],
  ["Confirmar y guardar carga", "Confirm and save charge"],
  ["La carga está detenida. Confirma para guardar esta sesión en el histórico.", "Charging has stopped. Confirm to save this session in history."],
  ["Esperando señales de carga en OFF y una lectura válida de potencia igual a 0 W.", "Waiting for charge state OFF and a valid power reading equal to 0 W."],
  ["Coste total", "Total cost"],
  ["Inicio", "Start"],
  ["Fin", "End"],
  ["SOH del BMS", "BMS SOH"],
  ["SOH orientativo", "Indicative SOH"],
  ["SOH estimado", "Estimated SOH"],
  ["Diferencia orientativa", "Indicative difference"],
  ["Pérdida estimada", "Estimated loss"],
  ["Rango orientativo:", "Indicative range:"],
  ["La capacidad nominal está dentro del rango.", "Nominal capacity is within the range."],
  ["Información sobre salud de batería", "About battery health"],
  ["Periodo de muestra:", "Sample period:"],
  ["Salud estimada de batería", "Estimated battery health"],
  ["Salud de batería", "Battery health"],
  ["Capacidad estimada", "Estimated capacity"],
  ["Aún no hay datos de energía suficientes", "Insufficient energy data yet"],
  ["Información sobre energía por carga", "About energy per charge"],
  ["La línea discontinua muestra la tendencia lineal", "The dashed line shows the linear trend"],
  ["Coste parcial", "Partial cost"],
  ["Coste público introducido", "Entered public cost"],
  ["Sin costes calculables todavía", "No calculable costs yet"],
  ["Información sobre coste por carga", "About cost per charge"],
  ["Los costes parciales se muestran atenuados", "Partial costs are shown faded"],
  ["Energía por carga", "Energy per charge"],
  ["Coste por carga", "Cost per charge"],
  ["últimas", "last"],
  ["Medición no disponible", "Measurement unavailable"],
  ["Medición parcial", "Partial measurement"],
  ["cobertura", "coverage"],
  ["Medición completa", "Complete measurement"],
  ["Doméstica", "Home"],
  ["Pública", "Public"],
  ["Tipo pendiente", "Type pending"],
  ["Corregida manualmente", "Manually corrected"],
  ["Corregir tipo de carga", "Correct charge location"],
  ["Corregido manualmente", "Manually corrected"],
  ["Corregir tipo AC/DC", "Correct AC/DC type"],
  ["Coste público (€)", "Public cost (€)"],
  ["Coste de esta carga pública en euros", "Cost of this public charge in euros"],
  ["Sin ticket guardado", "No saved receipt"],
  ["Se prioriza el contador validado.", "A validated meter takes priority."],
  ["Energía entregada (kWh)", "Delivered energy (kWh)"],
  ["Energía entregada por el cargador según ticket", "Charger-delivered energy from receipt"],
  ["Guardar kWh", "Save kWh"],
  ["Corregida", "Corrected"],
  ["SOC no registrado", "SOC not recorded"],
  ["SOC inicial aproximado", "Approximate initial SOC"],
  ["Est. batería", "Battery est."],
  ["Sin coste", "No cost"],
  ["Incremento de batería", "Battery increase"],
  ["Incremento no calculable", "Increase unavailable"],
  ["Incremento de batería no disponible", "Battery increase unavailable"],
  ["Detalles y editar ticket", "Details and edit receipt"],
  ["Detalles de la carga", "Charge details"],
  ["Desconexión o fin de sesión", "Disconnect or session end"],
  ["Fin de transferencia", "Transfer end"],
  ["Consolidada", "Finalized"],
  ["Estimación hasta último SOC", "Estimate through last SOC"],
  ["Batería estimada por SOC", "Battery estimate from SOC"],
  ["Consulta las sesiones disponibles sólo en estadísticas.", "View sessions available only in statistics."],
  ["No hay cargas que coincidan con los filtros.", "No charges match the selected filters."],
  ["Aún no hay cargas consolidadas.", "No finalized charges yet."],
  ["Cuando finalice tu primera sesión, aparecerá aquí el resumen.", "When your first session finishes, its summary will appear here."],
  ["Mostrar más", "Show more"],
  ["Introduce un importe válido igual o superior a 0 €.", "Enter a valid amount of at least €0."],
  ["Introduce los kWh positivos del ticket o deja el campo vacío.", "Enter positive receipt kWh or leave the field blank."],
  ["No se ha podido guardar la energía del ticket.", "Could not save receipt energy."],
  ["No se ha podido guardar el tipo AC/DC. Inténtalo de nuevo.", "Could not save AC/DC type. Try again."],
  ["Guardando carga…", "Saving charge…"],
  ["Reintentar confirmación", "Retry confirmation"],
  ["Todo", "All"],
  ["Periodo de autonomía", "Range period"],
  ["Periodo de consumo", "Consumption period"],
  ["Curva de carga", "Charging curve"],
  ["Carga pública", "Public charge"],
  ["No hay curva pública registrada para esta sesión.", "No public charging curve was recorded for this session."],
  ["Recopilando telemetría del vehículo para la curva pública.", "Collecting vehicle telemetry for the public charging curve."],
  ["Información sobre curva de carga", "About the charging curve"],
  ["Energía batería estimada", "Estimated battery energy"],
  ["Autonomía indicada", "Indicated range"],
  ["Autonomía CLTC", "CLTC range"],
  ["Datos sin muestra conservada", "Data without retained samples"],
  ["Telemetría de sesión", "Session telemetry"],
  ["Recopilando datos suficientes para dibujar la curva.", "Collecting sufficient data to plot the curve."],
  ["Se necesitan muestras de batería, potencia o energía de la sesión.", "Session battery, power or energy samples are required."],
  ["Curva de carga multivariable", "Multi-series charging curve"],
  ["Carga pública · telemetría del vehículo", "Public charge · vehicle telemetry"],
  ["Evolución durante la sesión", "Session progress"],
  ["Tiempo transcurrido", "Elapsed time"],
  ["Última observación", "Last observation"],
  ["Línea vertical discontinua: fin de carga observado", "Vertical dashed line: observed charge end"],
  ["Guía entre muestras", "Guide between samples"],
  ["Datos históricos no disponibles", "Historical data unavailable"],
  ["Sin lecturas registradas", "No recorded readings"],
  ["No se reconstruyen valores.", "Values are not reconstructed."],
  ["Toca la gráfica o pasa el cursor para consultar la hora y el valor de cada muestra. Usa las flechas del teclado para recorrerlas.", "Tap or hover over the graph to view each sample’s time and value. Use the keyboard arrows to explore."],
  ["Las guías discontinuas entre lecturas de batería unen muestras separadas entre 10 y 30 min; no son mediciones intermedias. Los huecos mayores o los de potencia y energía se conservan.", "Dashed guides connect SOC readings 10–30 minutes apart; they are not intermediate measurements. Larger gaps and power/energy gaps are preserved."],
  ["Curva resumida: conserva lecturas reales del inicio al final y los extremos de cada tramo.", "Compacted curve: retains real observations from start to finish and segment endpoints."],
  ["Puntos: lecturas reales.", "Points: actual readings."],
  ["Línea discontinua: más de 10 min sin lecturas; guía visual, no medición.", "Dashed line: over 10 min without readings; visual guide, not measurement."],
  ["Separación: pausa, reinicio o interrupción de telemetría.", "Break: pause, restart or telemetry interruption."],
  ["La energía integrada no se extrapola.", "Integrated energy is not extrapolated."],
  ["Sin muestra registrada en esta serie a esa hora", "No sample recorded in this series at that time"],
  ["Sin muestra conservada en este tramo", "No retained sample in this segment"],
  ["Último informe:", "Last report:"],
  ["30 días", "30 days"],
  ["3 meses", "3 months"],
  ["9 meses", "9 months"],
  ["1 año", "1 year"],
  ["2 años", "2 years"],
  ["3 años", "3 years"],
  ["1 a", "1 y"],
  ["2 a", "2 y"],
  ["3 a", "3 y"],
  ["Evolución del consumo", "Consumption history"],
  ["Faltan datos de consumo.", "Consumption data missing."],
  ["Información sobre la gráfica de consumo", "About the consumption graph"],
  ["Configura el sensor de energía total acumulada y utiliza el odómetro ya configurado en ChargeTrack.", "Configure the accumulated energy sensor and use the odometer already configured in ChargeTrack."],
  ["Consumo real", "Driving consumption"],
  ["Energía de recarga / 100 km", "Charging input / 100 km"],
  ["Consumo calculado", "Calculated consumption"],
  ["Unidades no compatibles: energía en kWh o Wh, kilometraje en km, m o mi y si está configurada, media en kWh/100 km, Wh/km o km/kWh (entre otras unidades compatibles).", "Incompatible units: energy in kWh or Wh, mileage in km, m or mi, and if configured, average in kWh/100 km, Wh/km or km/kWh (among other compatible units)."],
  ["Consultando estadísticas de Home Assistant…", "Loading Home Assistant statistics…"],
  ["La gráfica aparecerá cuando existan estadísticas de energía y kilometraje.", "The graph will appear when energy and mileage statistics are available."],
  ["El consumo real necesita variaciones válidas del contador de energía y del kilometraje.", "Driving consumption requires valid increments in energy and mileage."],
  ["Evolución del consumo real y kilómetros diarios", "Driving consumption history and daily distance"],
  ["Media 6 semanas", "6-week average"],
  ["Kilómetros (escala visual propia)", "Distance (separate visual scale)"],
  ["Origen del contador sin confirmar. Selecciónalo en la integración para distinguir consumo del vehículo y energía de recarga.", "Meter source unconfirmed. Select it in the integration to distinguish vehicle consumption from charging input."],
  ["Qué muestra cada serie", "What each series shows"],
  ["diferencias de energía acumulada / diferencias de kilometraje × 100, suavizado mediante una ventana móvil de 7 días (3 meses en la vista de todo el histórico). Solo se muestra cuando la ventana acumula al menos 20 km. Saltos, reinicios y huecos interrumpen la curva.", "accumulated energy difference / mileage difference × 100, smoothed with a 7-day rolling window (3 months in all-history view). Shown only when the window covers at least 20 km. Jumps, resets and gaps break the curve."],
  ["Media 6 semanas (opcional):", "6-week average (optional):"],
  ["estadística media diaria del sensor del vehículo, si está configurado.", "daily mean statistics of the vehicle sensor, if configured."],
  ["Barras verdes:", "Green bars:"],
  ["diferencia del kilometraje acumulado en cada periodo. Utilizan una escala visual independiente de las líneas de consumo.", "accumulated mileage difference in each period. They use a visual scale independent of consumption lines."],
  ["Toca la gráfica o pasa el ratón por encima para consultar la lectura más cercana. Usa las flechas del teclado para recorrer las muestras.", "Tap or hover over the graph to inspect the nearest reading. Use keyboard arrows to move between samples."],
  ["Se conserva la última pareja coherente de SOC y autonomía.", "The last coherent SOC and range pair is retained."],
  ["Proyección no fiable por debajo del 5% de SOC.", "Projection unreliable below 5% SOC."],
  ["Última proyección coherente de hace", "Last coherent projection from"],
  ["Autonomía orientativa por consumo:", "Indicative consumption-based range:"],
  ["km al 100% (capacidad de referencia", "km at 100% (reference capacity"],
  ["media del vehículo", "vehicle average"],
  ["contador acumulado del vehículo", "cumulative vehicle meter"],
  ["Autonomía restante indicada", "Indicated remaining range"],
  ["Proyección indicada al 100 %", "Indicated projection at 100%"],
  ["Autonomía restante en condiciones favorables", "Favorable-condition remaining range"],
  ["Autonomía en condiciones favorables al 100 %", "Favorable-condition range at 100%"],
  ["Consultando el histórico de Home Assistant…", "Loading Home Assistant history…"],
  ["No se pudieron consultar las estadísticas de Home Assistant.", "Could not retrieve Home Assistant statistics."],
  ["Las curvas aparecerán cuando Home Assistant disponga de estadísticas de largo plazo.", "Curves will appear when Home Assistant has long-term statistics."],
  ["Información sobre la gráfica de autonomía", "About the range graph"],
  ["Evolución de autonomía", "Range history"],
  ["Autonomía actual indicada por el vehículo", "Current vehicle-indicated range"],
  ["kilómetros que estima el vehículo con la batería actual.", "distance estimated by the vehicle with its current battery."],
  ["Autonomía en condiciones favorables", "Favorable-condition range"],
  ["kilómetros restantes según la estimación optimista del vehículo.", "remaining distance according to the vehicle’s optimistic estimate."],
  ["autonomía calculada a partir de la referencia favorable del vehículo y del SOC.", "range calculated from the vehicle’s favorable estimate and SOC."],
  ["Marcas verticales:", "Vertical markers:"],
  ["indican cuándo comenzó una sesión de carga.", "indicate when a charging session started."],
  ["Qué muestra cada línea", "What each line shows"],
  ["Evolución histórica de autonomía en kilómetros", "Range history in kilometers"],
  ["Mi vehículo", "My vehicle"],
  ["Estado de carga", "Charging status"],
  ["Batería al inicio", "Initial battery"],
  ["Batería al final", "Final battery"],
  ["Aumento de batería", "Battery increase"],
  ["Velocidad SOC por hora", "SOC rate per hour"],
  ["Autonomía ganada por hora", "Range gained per hour"],
  ["Batería en reposo · Consumo estimado", "Parked battery · Estimated drain"],
  ["SOC objetivo (sensor del vehículo o cargador)", "Target SOC (vehicle or charger sensor)"],
  ["Potencia instantánea de carga (W o kW)", "Instantaneous charging power (W or kW)"],
  ["Autonomía CLTC (opcional)", "CLTC range (optional)"],
  ["Cable conectado", "Cable connected"],
  ["Vehículo aparcado (necesario para analizar consumo en reposo)", "Vehicle parked (required for parked drain analysis)"],
  ["Duración", "Duration"],
  ["Eficiencia de carga · Categoría", "Charging efficiency · Category"],
  ["Energía de entrada medida · Categoría", "Measured input energy · Category"],
  ["Salud batería · SOH", "Battery health · SOH"],
  ["Salud batería · Capacidad", "Battery health · Capacity"],
  ["Salud batería · Pérdida", "Battery health · Loss"],
  ["Salud batería · Sesiones válidas", "Battery health · Valid sessions"],
  ["Salud batería · Confianza", "Battery health · Confidence"],
  ["Confirmar finalización manual", "Confirm manual finalization"],
  ["Perfil del vehículo y cargador", "Vehicle and charger profile"],
  ["Selecciona un perfil…", "Select a profile…"],
  ["Selecciona el perfil de ChargeTrack. Los sensores se configuran únicamente en las opciones de la integración.", "Select the ChargeTrack profile. Sensors are configured only in the integration options."],
  ["Leyenda de estados del cargador", "Charger state legend"],
  ["Estados visuales del cargador (10)", "Visual charger states (10)"],
  ["Anomalía de conexión", "Connection anomaly"],
  ["Error del cargador", "Charger error"],
  ["Listo · Cable conectado", "Ready · Cable connected"],
  ["Detenida · Cable conectado", "Stopped · Cable connected"],
  ["Carga completada pendiente de consolidación", "Charge completed, awaiting finalization"],
  ["Completada · Pendiente de guardar", "Completed · Awaiting save"],
  ["Inactivo, sin cable conectado", "Idle, cable disconnected"],
  ["Inactivo · Sin cable", "Idle · Unplugged"],
  ["Sin configurar", "Not configured"],
  ["Actualizar perfiles", "Refresh profiles"],
  ["Nombre visible", "Display name"],
  ["Densidad de información", "Display density"],
  ["Compacto · esencial", "Compact · essentials"],
  ["Equilibrado · resumen", "Balanced · overview"],
  ["Completo · histórico", "Complete · history"],
  ["Automática", "Automatic"],
  ["Clara", "Light"],
  ["Oscura", "Dark"],
  ["Mostrar gráfica de evolución de autonomía", "Show range history graph"],
  ["Periodo de la gráfica de autonomía", "Range history period"],
  ["Mostrar gráfica de evolución del consumo", "Show consumption history graph"],
  ["Periodo de la gráfica de consumo", "Consumption history period"],
  ["Los sensores de la gráfica de consumo se configuran en ChargeTrack → Opciones → Sensores y comportamiento. Deben disponer de estadísticas de largo plazo; energía y kilometraje serán contadores acumulativos.", "Consumption graph sensors are configured in ChargeTrack → Options → Sensors and behavior. They must have long-term statistics; energy and odometer must be cumulative counters."],
  ["La capacidad nominal y la eficiencia de carga se configuran una sola vez en ChargeTrack → Opciones → Sensores y comportamiento. La tarjeta reutiliza esos mismos valores para la previsión y la salud de batería.", "Nominal capacity and charging efficiency are configured once in ChargeTrack → Options → Sensors and behavior. The card reuses these values for forecasts and battery health."],
  ["Editar entidades manualmente", "Edit entities manually"],
  ["Máximo de cargas históricas", "Maximum historical charges"],
  ["El SOC objetivo debe ser una entidad existente del vehículo o del cargador (sensor.*, input_number.* o number.*).", "Target SOC must be an existing vehicle or charger entity (sensor.*, input_number.* or number.*)."],
  ["Entidades sincronizadas con la integración. Edita sensores en ChargeTrack → Opciones; aquí solo se configura la presentación.", "Entities synced with the integration. Edit sensors in ChargeTrack → Options; configure presentation only here."],
  ["Perfil no disponible. Selecciona el perfil correcto; las entidades guardadas no se utilizan.", "Profile unavailable. Select the correct profile; saved entities are not used."],
  ["Selecciona un perfil para sincronizar las entidades. Las tarjetas antiguas sin perfil pueden conservar sus entidades manuales.", "Select a profile to synchronize entities. Older unlinked cards may keep manual entities."],
  ["No se han podido cargar los perfiles; puedes seguir usando la configuración guardada.", "Could not load profiles; you can keep using the saved configuration."],
  ["Ocultar entidades manuales", "Hide manual entities"],
  ["Resumen de carga, batería, coste e histórico de vehículo eléctrico.", "EV charging, battery, cost and history overview."],
  ["Importe opcional; déjalo vacío y guarda para borrar el coste.", "Optional amount; leave blank and save to clear the cost."],
  ["Ticket opcional; vacío y guardar lo elimina.", "Optional receipt; leave blank and save to clear it."],
  ["Se utiliza en el histórico, estadísticas y coste/kWh; eficiencia si hay SOC inicial y final.", "Used in history, statistics and cost/kWh; efficiency requires initial and final SOC."],
  ["Toca una barra o pasa el cursor para ver su valor.", "Tap or hover over a bar to see its value."],
  ["Energía de cada sesión: contador validado o ticket; sin ellos, telemetría registrada (puede ser parcial)", "Energy per session: validated meter or receipt; otherwise recorded telemetry (may be partial)"],
  ["La capacidad real también puede variar.", "Actual capacity may also vary."],
  ["Rango orientativo de resolución", "Indicative resolution range"],
  ["No es un intervalo de confianza estadístico", "Not a statistical confidence interval"],
  ["Sin método", "not specified"],
  ["GUARDADO", "SAVED"],
  ["Guardado:", "Saved:"],
  ["Guardar", "Save"],
  ["Pendiente", "Pending"],
  ["Parcial", "Partial"],
  ["Final", "Final"],
  ["Provisional", "Provisional"],
  ["Medida", "Measured"],
  ["Estimada", "Estimated"],
  ["estimado", "estimated"],
  ["estimadas", "estimated"],
  ["Medido", "Measured"],
  ["Corregido", "Corrected"],
  ["Tiempo", "Time"],
  ["Coste", "Cost"],
  ["Energía", "Energy"],
  ["Potencia", "Power"],
  ["Batería", "Battery"],
  ["Autonomía", "Range"],
  ["Kilometraje", "Odometer"],
  ["Kilómetros", "Distance"],
  ["Odómetro", "Odometer"],
  ["Vehículo", "Vehicle"],
  ["Cargador", "Charger"],
  ["Eficiencia", "Efficiency"],
  ["Carga", "Charge"],
  ["Cargas", "Charges"],
  ["Histórico", "History"],
  ["Año", "Year"],
  ["Mes", "Month"],
  ["Tipo", "Type"],
  ["Periodo", "Period"],
  ["Ubicación", "Location"],
  ["Cuenta", "Account"],
  ["Todas", "All"],
  ["Sí", "Yes"],
  ["No", "No"],
  ["Detalle", "Details"],
  ["Pausada", "Paused"],
  ["Detenida", "Stopped"],
  ["Inactivo", "Idle"],
  ["Listo", "Ready"],
  ["Pérdidas", "Losses"],
  ["sesiones", "sessions"],
  ["sesión", "session"],
  ["registros", "records"],
  ["cargas", "charges"],
  ["carga", "charge"],
  ["estimación", "estimate"],
  ["consumo", "consumption"],
  ["media", "average"],
  ["lecturas", "readings"],
  ["muestras", "samples"],
  ["muestra", "sample"],
  ["días", "days"],
  ["día", "day"],
  ["meses", "months"],
  ["años", "years"],
  ["año", "year"],
  ["puntos", "points"],
  ["cobertura", "coverage"],
  ["Contador", "Meter"],
  ["Ticket", "Receipt"],
  ["Telemetría", "Telemetry"],
  ["Tarifa", "Tariff"],
  ["histórico", "history"],
  ["Total", "Total"],
  ["restantes", "remaining"],
  ["clasificadas", "classified"],
  ["Energía total registrada", "Total recorded energy"],
  ["Energía total", "Total energy"],
  ["Eficiencia de carga", "Charging efficiency"],
  ["Diferencia entre energía medida y estimada", "Difference between measured and estimated energy"],
  ["Todos", "All"],
  ["Suma de registros; desglose por fuente y cobertura a continuación", "Sum of records; source and coverage breakdown below"],
  ["La suma registrada no es necesariamente energía completa entregada por cargadores. Cada sesión se contabiliza una sola vez; la fuente prioritaria es contador validado o ticket.", "Recorded energy is not necessarily complete charger-delivered energy. Each session is counted once; a validated meter or receipt takes priority."],
  ["Las sesiones en otras monedas no se suman al total:", "Sessions in other currencies are not added to the total:"],
  ["cargas sin divisa registrada; sus importes individuales se conservan, no se suman.", "charges without a recorded currency; their individual amounts are retained, not added."],
  ["El coste medio incluye sólo pares de coste completo y energía de entrada válida.", "Average cost includes only pairs of complete cost and valid input energy."],
  ["cargas con coste conocido tienen distribución tarifaria estimada.", "charges with known cost use estimated tariff allocation."],
  ["Las divisas desconocidas no se suman.", "Unknown currencies are not added together."],
  ["Otras divisas:", "Other currencies:"],
  ["Otros costes conocidos de estadísticas:", "Other known costs from statistics:"],
  ["Selecciona Mes, Año o Total para cambiar el periodo de los dos bloques superiores según el calendario de Home Assistant. Las barras no inventan lecturas. El coste conocido puede ser parcial; el detalle muestra los importes y la eficiencia separada por tipo.", "Choose Month, Year or Total to change both summary panels according to the Home Assistant calendar. Bar charts do not create readings. Known cost may be partial; details show amounts and efficiency by type."],
  ["El coste/kWh usa pares válidos de coste completo y energía. Los costes públicos se calculan con importes introducidos.", "Cost/kWh uses valid pairs of complete cost and energy. Public costs use entered amounts."],
  ["extrapolación de autonomía restante del vehículo ÷ SOC × 100; no es una medición independiente de autonomía real.", "extrapolation of vehicle-indicated remaining range ÷ SOC × 100; not an independent measurement of actual range."],
  ["Lectura:", "Reading:"],
  ["Eficiencia mixta", "Mixed efficiency"],
  ["Cargas con coste conocido", "Charges with known cost"],
  ["sesiones analizadas válidas. Las estimaciones requieren al menos 3 sesiones independientes comparables. Los datos del BMS prevalecen cuando están disponibles.", "valid sessions analyzed. Estimates require at least 3 independent comparable sessions. BMS readings take priority when available."],
  ["Última lectura BMS:", "Last BMS reading:"],
  ["Capacidad orientativa:", "Indicative capacity:"],
  ["Sensibilidad a la resolución del SOC, dispersión y, si procede, eficiencia supuesta (±10 puntos, limitada al intervalo 70–100 %).", "Sensitivity to SOC resolution, dispersion and, where applicable, assumed efficiency (±10 points, bounded to 70–100%)."],
  ["Eficiencia configurada:", "Configured efficiency:"],
  ["Sin energía neta medida, no se puede separar pérdida de capacidad y pérdidas de carga.", "Without measured net battery energy, capacity loss cannot be separated from charging losses."],
  ["Dispersión robusta:", "Robust dispersion:"],
  ["Tendencia relativa entre grupos de muestras:", "Relative trend between sample groups:"],
  ["Puede variar por temperatura o recalibración; no demuestra degradación irreversible.", "May vary with temperature or recalibration; it does not prove irreversible degradation."],
  ["Sesiones descartadas:", "Excluded sessions:"],
  ["La capacidad estimada supera la referencia configurada", "The estimated capacity exceeds the configured reference"],
  ["Comprueba los datos; el SoH central se limita al 100 %, pero el rango de sensibilidad no se recorta.", "Check the data; central SoH is capped at 100%, but the sensitivity range is not truncated."],
  ["Contador de consumo del vehículo; puede incluir climatización y otros auxiliares.", "Vehicle consumption meter; may include climate control and other auxiliary loads."],
  ["Energía suministrada al cargar, incluidas pérdidas; no equivale al consumo de conducción.", "Energy delivered during charging, including losses; it is not driving consumption."],
  ["EFICIENCIA ESTIMADA", "ESTIMATED EFFICIENCY"],
  ["EFICIENCIA MEDIDA", "MEASURED EFFICIENCY"],
  ["Eficiencia estimada", "Estimated efficiency"],
  ["Eficiencia medida", "Measured efficiency"],
  ["Objetivo", "Target"],
  ["Consumido", "Consumed"],
  ["Mixta", "Mixed"],
  ["restos", "remainder"],
  ["Sin método registrado", "Method not recorded"],
  ["Estimación orientativa", "Indicative estimate"],
  ["Ahorrado", "Saved"]
];
const CT_EN_EXACT = new Map(CT_EN_LABELS);
const CT_EN_ENTRIES = new Map();
for (const [es,en] of CT_EN_LABELS) {
  const key=es.toLocaleLowerCase("es");
  const isUpper=es!==key&&es===es.toLocaleUpperCase("es");
  // Prefer mixed-case prose for case-insensitive matches. All-uppercase
  // labels still use their exact translation, including acronyms.
  if (!CT_EN_ENTRIES.has(key)||!isUpper) CT_EN_ENTRIES.set(key,en);
}
const CT_EN_PATTERN = new RegExp(
  "(?<![\\p{L}\\p{N}_])(?:"+[...CT_EN_ENTRIES.keys()].sort((a,b)=>b.length-a.length)
    .map(s=>s.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")).join("|")+")(?![\\p{L}\\p{N}_])","giu");
function chargeTrackText(text, hass) {
  if (chargeTrackLanguage(hass)!=="en" || typeof text!=="string" || !text) return text;
  // Dynamic number/date phrases: numbers have already been formatted for HA's
  // locale. Only translate natural-language connectors, not stored values.
  const protectedValues=[];
  const masked=text.replace(/\b(?:sensor|binary_sensor|number|input_number|button|switch|device_tracker)\.[a-z0-9_]+\b|https?:\/\/[^\s]+/gi,match=>{protectedValues.push(match);return "\uE000"+(protectedValues.length-1)+"\uE001";});
  const value = masked.replace(/hace (\d+(?:[.,]\d+)?)\s*(min|h)\b/gi,"$1 $2 ago")
    .replace(/(\d+)\s+de\s+(\d+)/gi,"$1 of $2");
  const translated=value.replace(CT_EN_PATTERN,matched=>{
    const exact=CT_EN_EXACT.get(matched);
    if(exact!==undefined) return exact;
    let result=CT_EN_ENTRIES.get(matched.toLocaleLowerCase("es"));
    if (!result) return matched;
    const cased=/\p{Lu}/u.test(matched);
    if(cased && matched===matched.toLocaleUpperCase("es") && matched!==matched.toLocaleLowerCase("es")) return result.toUpperCase();
    if(/^[a-záéíóúñü]/u.test(matched)&&/^[A-Z]/.test(result)) result=result[0].toLowerCase()+result.slice(1);
    if(/^[A-ZÁÉÍÓÚÑÜ]/u.test(matched)&&/^[a-z]/.test(result)) result=result[0].toUpperCase()+result.slice(1);
    return result;
  });
  return translated.replace(/\uE000(\d+)\uE001/g,(all,index)=>protectedValues[Number(index)]??all);
}
function chargeTrackMarkup(markup,hass) {
  if (chargeTrackLanguage(hass)!=="en" || typeof markup!=="string") return markup;
  // Translate only rendered text and explicitly user-visible attributes.
  // Never apply replacements to CSS, identifiers, href/src, value, data-*
  // arguments, or user-supplied names. Retain markup structure and escaping.
  const parts=markup.match(/<style\b[^>]*>[\s\S]*?<\/style\s*>|<!--[\s\S]*?-->|<(?:"[^"]*"|'[^']*'|[^'">])*>|[^<]+|</gi)||[];
  let literalDepth=0;
  let literalTag="";
  return parts.map(part=>{
    if(/^<style\b|^<!--/i.test(part)) return part;
    if(part.startsWith("<")){
      if(literalDepth){
        if(new RegExp("^</"+literalTag+"\\s*>","i").test(part)) literalDepth=0;
        return part;
      }
      const userText=part.match(/^<(h2)\b/i)||part.match(/^<(\w+)\b[^>]*\bdata-ct-literal(?:\s|=|>)/i)||part.match(/^<(div)\b[^>]*class=["']vehicle-subtitle["']/i);
      if(userText){literalDepth=1;literalTag=userText[1];return part;}
      return part.replace(/\b(aria-label|alt|title|placeholder)=(["'])(.*?)\2/gi,(all,key,quote,val)=>{
        // The scene alt was localized at its source, before concatenating the
        // vehicle's user-entered name. A separator can occur in either string.
        if(key.toLowerCase()==="alt"&&/class=["']state-scene-image["']/.test(part)) return all;
        // Apostrophes introduced in a single-quoted attribute must be escaped.
        const translated=chargeTrackText(val,hass).replace(quote==="'"?/'/g:/"/g,quote==="'"?"&#39;":"&quot;");
        return key+"="+quote+translated+quote;
      });
    }
    return literalDepth?part:chargeTrackText(part,hass);
  }).join("");
}


if (typeof customElements.get !== "function" || !customElements.get("ev-charge-tracker-card"))
  customElements.define("ev-charge-tracker-card", EVChargeTrackerCard);
if (typeof customElements.get !== "function" || !customElements.get("ev-charge-tracker-card-editor"))
  customElements.define("ev-charge-tracker-card-editor", EVChargeTrackerCardEditor);
window.customCards = window.customCards || [];
if (!window.customCards.some(card => card.type === "ev-charge-tracker-card")) window.customCards.push({
  type: "ev-charge-tracker-card",
  name: "ChargeTrack",
  description: "EV charging, battery, cost and history · Resumen de cargas, batería, coste e histórico.",
  preview: true,
  version: CARD_VERSION,
});
