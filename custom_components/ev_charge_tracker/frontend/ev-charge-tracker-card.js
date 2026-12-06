/* ChargeTrack Lovelace card
 * Copyright (c) ChargeTrack contributors. MIT.
 */
const CARD_VERSION = "0.1.0-beta.19.21";
const CHARGETRACK_LAYOUT_PROFILES = Object.freeze({
  // Match Home Assistant visibility breakpoints: mobile, tablet (768px), desktop (1024px), wide (1280px).
  // The approved mobile/iPhone composition is intentionally unchanged.
  phone: Object.freeze({ carSize: 100, carX: 12, carY: 0, chargerSize: 43, chargerX: -17, chargerY: 88, stageHeight: 190, stageZoom: 100 }),
  narrowDesktop: Object.freeze({ carSize: 100, carX: 0, carY: 0, chargerSize: 48, chargerX: -110, chargerY: 15, stageHeight: 190, stageZoom: 100 }),
  tablet: Object.freeze({ carSize: 100, carX: 92, carY: 0, chargerSize: 70, chargerX: -122, chargerY: -1, stageHeight: 191, stageZoom: 100 }),
  desktop: Object.freeze({ carSize: 98, carX: 35, carY: -1, chargerSize: 70, chargerX: -74, chargerY: -10, stageHeight: 237, stageZoom: 85 }),
  wide: Object.freeze({ carSize: 98, carX: 21, carY: -1, chargerSize: 70, chargerX: -82, chargerY: -10, stageHeight: 237, stageZoom: 86 }),
});
if (typeof window !== "undefined") window.ChargeTrackLayoutProfiles = CHARGETRACK_LAYOUT_PROFILES;
const DEFAULT_C10_IMAGE_URL = "/ev_charge_tracker/vehicle-images/Leapmotor-C10.png";
const DEFAULT_GENERIC_IMAGE_URL = "/ev_charge_tracker/vehicle-images/vehicle-generic.png";
const CHARGER_IMAGE_BASE = "/ev_charge_tracker/charger-images/";
const CHARGER_IMAGES = { disconnected: CHARGER_IMAGE_BASE + "Cable_desconectado.png", idle: CHARGER_IMAGE_BASE + "Cable_en_espera.png", charging: CHARGER_IMAGE_BASE + "Cable_cargando.png", completed: CHARGER_IMAGE_BASE + "Cable_Finalizado.png", error: CHARGER_IMAGE_BASE + "Cable_aviso.png" };
class EVChargeTrackerCard extends HTMLElement {
  setConfig(config) {
    // Home Assistant calls setConfig with the stub while the user is still
    // configuring the card. Keep incomplete configurations editable.
    this.config = { ...config, entities: { ...(config?.entities || {}) } };
    this._render();
  }

  set hass(hass) {
    this._hass = hass;
    // Home Assistant may assign hass after setConfig, before the shadow root
    // exists. _render creates the root when needed, so do not guard on it.
    if (this.config) this._render();
    this._syncSelectedProfile();
    if (this.config?.profile_entry_id && !this._profileSyncTimer && typeof window?.setInterval === "function") {
      this._profileSyncTimer = window.setInterval(() => this._syncSelectedProfile(true), 30000);
    }
  }

  disconnectedCallback() {
    if (this._profileSyncTimer && typeof window?.clearInterval === "function") {
      window.clearInterval(this._profileSyncTimer);
      this._profileSyncTimer = null;
    }
  }

  async _syncSelectedProfile(force = false) {
    const entryId = this.config?.profile_entry_id;
    if (!entryId || !this._hass || typeof this._hass.callWS !== "function" || this._profileSyncPromise) return;
    if (!force && this._profileSyncAt && Date.now() - this._profileSyncAt < 30000) return;
    this._profileSyncAt = Date.now();
    this._profileSyncPromise = this._hass.callWS({ type: "ev_charge_tracker/profiles" }).then(result => {
      const profile = (result?.profiles || []).find(item => item.entry_id === entryId);
      if (!profile || !this.config || this.config.profile_entry_id !== entryId) return;
      const next = { ...this.config, entities: { ...(this.config.entities || {}) } };
      if (!next.profile_manual_override) next.entities = { ...(profile.entities || {}) };
      if (!next.vehicle_visual_override) next.vehicle_visual = profile.vehicle_visual || next.vehicle_visual || {};
      this.config = next;
      this._render();
    }).catch(() => {
      // The card keeps its last known profile configuration while HA is offline.
    }).finally(() => {
      this._profileSyncPromise = null;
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

  _validVehicleImage(value) {
    return typeof value === "string" &&
      !value.includes("..") &&
      /^\/ev_charge_tracker\/vehicle-images\/[A-Za-z0-9 _.-]+\.(png|webp)$/i.test(value);
  }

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

  _fmt(value, digits = 1) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return "—";
    return new Intl.NumberFormat(this._hass?.locale?.language || "es-ES", {
      maximumFractionDigits: digits,
    }).format(Number(value));
  }

  _date(value) {
    if (!value) return "—";
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "—";
    return new Intl.DateTimeFormat(this._hass?.locale?.language || "es-ES", {
      day: "2-digit", month: "short", year: "numeric",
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
      <div class="ring" style="--pct:${pct}"><span>${valid ? this._fmt(value, 0) + "%" : "—"}</span></div>
      <div class="soc-label">${label}</div>
    </div>`;
  }

  _render() {
    if (!this.config || !this._hass) return;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    const e = this.config.entities || {};
    const statusState = this._state(e.status);
    const status = !e.status
      ? "not_configured"
      : (!statusState || ["unknown", "unavailable", "none"].includes(statusState.state)
        ? "unavailable"
        : statusState.state);
    const statusLabels = {
      idle: "En espera", charging: "Cargando",
      pending_finalization: "Carga detenida · Confirmando fin", completed: "Completada",
      needs_attention: "Revisar datos", not_configured: "Estado sin configurar",
      unavailable: "Estado no disponible",
    };
    const charging = status === "charging";
    const statusWarning = status === "needs_attention";
    const energy = this._number(e.energy);
    const cost = this._number(e.cost);
    const rawKnownCost = this._attr(e.cost, "known_cost", null);
    const knownCost = rawKnownCost === null || rawKnownCost === undefined ? null : Number(rawKnownCost);
    const hasKnownCost = knownCost !== null && Number.isFinite(knownCost);
    const socStart = this._number(e.soc_start);
    const socEnd = this._number(e.soc_end);
    const increase = this._number(e.soc_increase);
    const currentSoc = this._number(e.current_soc);
    const odometer = this._number(e.odometer);
    const odometerUnit = this._attr(e.odometer, "unit_of_measurement", "km") || "km";
    const rangeValue = this._number(e.range);
    const rangeUnit = this._attr(e.range, "unit_of_measurement", "km") || "km";
    const sourceAgeMinutes = entityId => {
      const state = this._state(entityId);
      if (!state || ["unknown", "unavailable", "none"].includes(state.state)) return null;
      const timestamp = Date.parse(state.last_updated || state.last_changed || "");
      if (!Number.isFinite(timestamp)) return null;
      const age = (Date.now() - timestamp) / 60000;
      return age < -5 ? null : Math.max(0, age);
    };
    const socAgeMinutes = sourceAgeMinutes(e.current_soc);
    const odometerAgeMinutes = sourceAgeMinutes(e.odometer);
    const rangeAgeMinutes = sourceAgeMinutes(e.range);
    const validSoc = currentSoc !== null && currentSoc >= 0 && currentSoc <= 100 && socAgeMinutes !== null && socAgeMinutes <= 180;
    const validOdometer = odometer !== null && odometer >= 0 && odometerAgeMinutes !== null && odometerAgeMinutes <= 180;
    const validRange = rangeValue !== null && rangeValue >= 0 && rangeAgeMinutes !== null && rangeAgeMinutes <= 180;
    const hasRangeSensor = Boolean(e.range);
    const primaryAges = [e.current_soc ? socAgeMinutes : null, e.odometer ? odometerAgeMinutes : null].filter(age => age !== null);
    const telemetryAgeMinutes = primaryAges.length ? Math.max(...primaryAges) : null;
    const freshnessParts = [];
    if (e.current_soc) freshnessParts.push(validSoc ? (socAgeMinutes <= 15 ? "Batería actualizada" : "Batería antigua") : "Batería no disponible");
    if (e.odometer) freshnessParts.push(validOdometer ? (odometerAgeMinutes <= 15 ? "Odómetro actualizado" : "Odómetro antiguo") : "Odómetro no disponible");
    const telemetryFreshness = freshnessParts.join(" · ") || "Sin telemetría configurada";
    const hasLiveTelemetry = Boolean(e.current_soc || e.odometer || e.range);
    const displayMode = ["compact", "balanced", "complete"].includes(this.config.display_mode) ? this.config.display_mode : "balanced";
    const themeMode = ["auto", "light", "dark"].includes(this.config.theme_mode) ? this.config.theme_mode : "auto";
    const duration = this._number(e.duration);
    const history = this._attr(e.history, "sessions", []);
    const current = this._attr(e.history, "current_session", null);
    const latest = this._attr(e.history, "latest_session", null);
    const pluggedState = this._state(e.plugged);
    const hasPluggedSensor = Boolean(e.plugged);
    const hasPluggedReading = Boolean(
      pluggedState && !["unknown", "unavailable", "none"].includes(pluggedState.state)
    );
    const pluggedValue = hasPluggedReading ? String(pluggedState.state).toLowerCase() : "";
    const cableConnected = ["on", "true", "1", "connected", "plugged"].includes(pluggedValue);
    const cableDisconnected = ["off", "false", "0", "disconnected", "unplugged"].includes(pluggedValue);
    const inconsistentConnection = charging && hasPluggedReading && !cableConnected;
    const statusLabel = inconsistentConnection ? "Carga activa con cable desconectado" : (statusLabels[status] || status);
    const vehicle = this.config.vehicle_visual || {};
    const vehicleIdentityText = [vehicle.visual_brand, vehicle.visual_model, this.config.vehicle_name, this.config.vehicle, this.config.name].filter(Boolean).join(" ");
    const isLeapmotorC10 = /c10/i.test(vehicle.visual_model || vehicleIdentityText) &&
      (!vehicle.visual_brand || /leapmotor/i.test(vehicle.visual_brand));
    const selectedImage = this._validVehicleImage(vehicle.visual_image) ? vehicle.visual_image :
      (isLeapmotorC10 ? DEFAULT_C10_IMAGE_URL : DEFAULT_GENERIC_IMAGE_URL);
    const lastChargeCompleted = Boolean(
      !current && latest && (latest.status === "completed" || latest.completed_at || latest.ended_at)
    );
    const visualState = status === "not_configured" ? "not_configured" :
      status === "unavailable" ? "unavailable" :
      (statusWarning || inconsistentConnection ? "error" :
      charging ? "charging" :
      status === "pending_finalization" ? "pending_finalization" :
      ((status === "completed" || lastChargeCompleted) ? "completed" :
      (hasPluggedReading && cableConnected ? "connected" :
      (hasPluggedReading && cableDisconnected ? "disconnected" : "unavailable"))));
    const visualStateLabels = {
      disconnected: "Cable desconectado",
      connected: "Cable conectado · En espera",
      charging: "Cargando · Flujo de energía activo",
      pending_finalization: "Pendiente de confirmar · Validando fin",
      completed: "Carga finalizada · Cable conectado",
      error: inconsistentConnection ? "Carga activa con cable desconectado" : "Estado que requiere atención",
      unavailable: hasPluggedSensor ? "Conexión no disponible" : "Conexión sin monitorizar",
      not_configured: "Sin configurar · Faltan sensores",
    };
    const vehicleLabel = [vehicle.visual_brand, vehicle.visual_model].filter(Boolean).join(" ") ||
      this.config.vehicle_name || this.config.vehicle || this.config.name || "ChargeTrack";
    const vehicleDetails = [...new Set([vehicle.visual_trim, vehicle.visual_year, vehicle.visual_generation].filter(Boolean))].join(" · ");
    const fallbackMarkup = '<div class="vehicle-image fallback" role="img" aria-label="' +
      this._escape(vehicleLabel) + '"><span>Imagen no disponible</span></div>';
    const chargerImage = visualState === "charging" ? CHARGER_IMAGES.charging :
      visualState === "completed" ? CHARGER_IMAGES.completed :
      visualState === "error" ? CHARGER_IMAGES.error :
      visualState === "connected" || visualState === "pending_finalization" ? CHARGER_IMAGES.idle : CHARGER_IMAGES.disconnected;
    const vehicleMarkup = '<div class="vehicle-visual"><div class="vehicle-stage state-' + visualState + '">' +
      '<div class="charger-artwork">' +
      '<img class="charger-image-layer" src="' + chargerImage + '" alt="" aria-hidden="true" loading="eager">' +
      '<svg class="charging-effects-layer" viewBox="0 0 1700 1199" preserveAspectRatio="none" aria-hidden="true"><path class="cable-energy-flow" d="M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730"/><path class="cable-finishing-flow" d="M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730"/><circle class="energy-particle" r="13"><animateMotion dur="1.15s" repeatCount="indefinite" path="M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730"/></circle><circle class="energy-particle energy-particle-delay" r="9"><animateMotion dur="1.15s" begin="-.58s" repeatCount="indefinite" path="M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730"/></circle></svg>' +
      '</div>' +
      '<div class="charger-wallbox-layer"><img class="wallbox-image-crop" src="' + chargerImage + '" alt="" aria-hidden="true" loading="eager"></div>' +
      '<div class="charger-led-overlay"><div class="wallbox-led-effect" aria-hidden="true"></div></div>' +
      '<div class="vehicle-art"><img class="vehicle-image custom" src="' + this._escape(selectedImage) + '" alt="' + this._escape(vehicleLabel) + '" loading="lazy"></div>' +
      '<span class="charger-caption">' + this._escape(visualStateLabels[visualState]) + '</span></div></div>';
    const diagnostic = this._attr(e.history, "diagnostic", "");
    const record = current || latest || {};
    const currency = this._attr(e.cost, "currency", this._state(e.cost)?.attributes?.unit_of_measurement || "EUR");
    const costStatus = this._attr(e.cost, "cost_status", record.cost_status || "unknown");
    const tariffEstimated = this._attr(e.cost, "tariff_estimated", record.tariff_estimated || false);
    const tariffBreakdown = this._attr(e.cost, "tariff_breakdown", record.tariff_breakdown || {});
    const hasTariffData = Boolean(
      this._state(e.cost) &&
      (cost !== null || hasKnownCost || (tariffBreakdown && Object.keys(tariffBreakdown).length))
    );
    const energyUnit = this._attr(e.energy, "unit_of_measurement", "kWh");
    const title = this.config.name || vehicleLabel || this.config.vehicle || "ChargeTrack";
    const start = this._date(record.started_at);
    const end = this._date(record.ended_at || record.completed_at);
    const maxHistory = Math.min(50, Math.max(1, Math.trunc(Number(this.config.max_history) || 8)));
    const allSessions = Array.isArray(history) ? history : [];
    const rows = allSessions.slice(0, maxHistory);
    const completedSessions = allSessions;
    const totalHistoryEnergy = completedSessions.reduce((sum, item) => {
      const value = Number(item.energy_kwh);
      return item.energy_kwh != null && Number.isFinite(value) && value >= 0 ? sum + value : sum;
    }, 0);
    const fullyPricedSessions = completedSessions.filter(item =>
      item.cost != null && Number.isFinite(Number(item.cost)) && Number(item.cost) >= 0 &&
      item.cost_status !== "partial" && item.cost_status !== "unknown"
    );
    const totalHistoryCost = fullyPricedSessions.reduce((sum, item) => sum + Number(item.cost), 0);
    const pricedHistoryEnergy = fullyPricedSessions.reduce((sum, item) => {
      const value = Number(item.energy_kwh);
      return item.energy_kwh != null && Number.isFinite(value) && value > 0 ? sum + value : sum;
    }, 0);
    const averageHistoryCost = pricedHistoryEnergy > 0 ? totalHistoryCost / pricedHistoryEnergy : null;
    const historyBars = completedSessions.slice(0, 8).reverse().filter(item =>
      item.energy_kwh != null && Number.isFinite(Number(item.energy_kwh)) && Number(item.energy_kwh) >= 0
    );
    const maxHistoryBar = Math.max(1, ...historyBars.map(item => Number(item.energy_kwh)));
    const recentRows = Array.isArray(history) ? history.slice(0, 8).slice().reverse() : [];
    const chartRows = recentRows.filter(item => item.energy_kwh != null && item.energy_kwh !== "" && Number.isFinite(Number(item.energy_kwh)) && Number(item.energy_kwh) >= 0);
    const maxEnergy = Math.max(1, ...chartRows.map(item => Number(item.energy_kwh)));
    // Cost history is independent of energy display: a known cost can still
    // be useful when the energy reading for that session is unavailable.
    const costRows = recentRows.filter(item => {
      const value = item.cost ?? item.known_cost;
      return value != null && value !== "" && Number.isFinite(Number(value)) && Number(value) >= 0;
    });
    const maxCost = Math.max(1, ...costRows.map(item => Number(item.cost ?? item.known_cost)));

    // Preserve the decoded image node across telemetry refreshes to prevent flicker.
    const previousVehicleImage = typeof this.shadowRoot.querySelector === "function"
      ? this.shadowRoot.querySelector(".vehicle-image.custom") : null;
    const previousVehicleImageSrc = previousVehicleImage?.getAttribute?.("src") || previousVehicleImage?.src || null;
    this.shadowRoot.innerHTML = `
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
        .status { display:inline-flex; align-items:center; gap:7px; border-radius:30px; padding:7px 11px; background:var(--secondary-background-color); color:var(--secondary-text-color); font-size:12px; white-space:nowrap; }
        .dot { width:7px; height:7px; border-radius:50%; background:var(--success-color,#43a66b); }
        .status.active .dot { background:var(--state-active-color,var(--primary-color)); }
        .status.warn .dot { background:var(--warning-color,#d69b32); }
        .vehicle-visual{margin-top:0;min-width:0;container-type:inline-size}
        .vehicle-stage{position:relative;display:block;min-width:0;width:100%;height:var(--ct-stage-height,clamp(154px,38cqi,250px));overflow:hidden;isolation:isolate;transform:scale(var(--ct-stage-zoom,1));transform-origin:top center;margin-bottom:var(--ct-stage-bottom-gap,0px)}
        .charger-artwork{position:absolute;z-index:1;left:auto;right:0;top:0;width:auto;height:100%;aspect-ratio:1700/1199;transform:translate(var(--ct-charger-x,0px),var(--ct-charger-y,0px)) scale(var(--ct-charger-size,1));transform-origin:right top;pointer-events:none}
        .charger-image-layer,.charging-effects-layer{position:absolute;inset:0;display:block;width:100%;height:100%;object-fit:fill;pointer-events:none}
        .charger-wallbox-layer{position:absolute;z-index:5;left:auto;right:0;top:0;width:auto;height:100%;aspect-ratio:1700/1199;transform:translate(var(--ct-charger-x,0px),var(--ct-charger-y,0px)) scale(var(--ct-charger-size,1));transform-origin:right top;pointer-events:none}
        .wallbox-image-crop{position:absolute;inset:0;display:block;width:100%;height:100%;object-fit:fill;clip-path:inset(3% 14% 48% 48%)}
        .charger-led-overlay{position:absolute;z-index:6;left:auto;right:0;top:0;width:auto;height:100%;aspect-ratio:1700/1199;transform:translate(var(--ct-charger-x,0px),var(--ct-charger-y,0px)) scale(var(--ct-charger-size,1));transform-origin:right top;pointer-events:none}
        .cable-energy-flow,.cable-finishing-flow{fill:none;stroke-linecap:round;stroke-width:7;stroke-dasharray:12 22;opacity:0}.energy-particle{fill:#d7ffe0;stroke:#19ed65;stroke-width:5;opacity:0;filter:drop-shadow(0 0 12px #00ff55)}
        .state-charging .cable-energy-flow{stroke:#00f05a;stroke-width:13;stroke-dasharray:14 18;opacity:1;filter:drop-shadow(0 0 9px #00ff55);animation:cable-energy-flow .32s linear infinite}.state-charging .energy-particle{fill:#effff2;stroke:#00f05a;stroke-width:5;opacity:1;filter:drop-shadow(0 0 14px #00ff55);animation:particle-pulse .48s ease-in-out infinite alternate}
        .state-finishing .cable-finishing-flow{stroke:#55d9e8;opacity:.9;filter:drop-shadow(0 0 5px #55d9e8);stroke-dasharray:2 14;animation:finishing-pulse 1.8s ease-in-out infinite}
        .state-pending_finalization .wallbox-led-effect{background:#f0a020;box-shadow:0 0 3px 1px rgba(240,160,32,.75),0 0 7px 2px rgba(240,160,32,.28);animation:led-pulse 1.15s ease-in-out infinite}
        .state-completed .wallbox-led-effect{background:#2588ff;box-shadow:0 0 3px 1px rgba(37,136,255,.75),0 0 7px 2px rgba(37,136,255,.3);animation:completed-led-pulse 1.8s ease-in-out infinite}
        .state-unavailable .charger-artwork .charger-image-layer,.state-unavailable .charger-wallbox-layer .wallbox-image-crop{opacity:.42;filter:grayscale(1)}
        .state-not_configured .charger-artwork .charger-image-layer,.state-not_configured .charger-wallbox-layer .wallbox-image-crop{filter:grayscale(.85);opacity:.72}
        .wallbox-led-effect{position:absolute;z-index:3;left:68%;top:23%;width:1.15%;height:16%;border-radius:8px;background:transparent;pointer-events:none;mix-blend-mode:screen}
        .state-error .wallbox-led-effect{background:#ff003c;box-shadow:0 0 4px 2px #ff003c,0 0 10px 4px rgba(255,0,60,.72);animation:error-led-pulse .48s ease-in-out infinite}
        .state-not_configured .wallbox-led-effect{background:#9ca3af;opacity:.5}
        @keyframes cable-energy-flow{to{stroke-dashoffset:-90}}@keyframes particle-pulse{from{r:9;opacity:.65}to{r:17;opacity:1}}
        @keyframes finishing-pulse{0%,100%{opacity:.35;stroke-width:4}50%{opacity:1;stroke-width:8}}
        @keyframes led-pulse{0%,100%{opacity:.28;filter:brightness(.9)}50%{opacity:1;filter:brightness(1.35)}}@keyframes completed-led-pulse{0%,100%{opacity:.45;filter:brightness(.9)}50%{opacity:1;filter:brightness(1.55)}}@keyframes error-led-pulse{0%,100%{opacity:.55;filter:brightness(.85)}50%{opacity:1;filter:brightness(1.7)}}
        .vehicle-art{position:absolute;left:0;bottom:0;z-index:4;display:flex;align-items:center;justify-content:flex-start;width:calc(var(--ct-car-base-width,clamp(58%,64cqi,66%)) * var(--ct-car-size,1));height:100%;min-width:0;pointer-events:none;transform:translate(var(--ct-car-x,0px),var(--ct-car-y,0px));transform-origin:left bottom}
        .vehicle-image{display:block;width:100%;height:100%;max-height:100%;object-fit:contain;object-position:left bottom}
        .vehicle-image.fallback{display:grid;place-items:center;color:var(--secondary-text-color);font-size:12px;text-align:center}
        .vehicle-image.fallback span{padding:12px 18px;border:1px dashed var(--divider-color);border-radius:14px}
        .charger-caption{position:absolute;right:1%;bottom:3px;z-index:7;max-width:31%;color:var(--secondary-text-color);font-size:10px;font-weight:600;line-height:1.3;text-align:center;transform:translate(var(--ct-charger-x,0px),var(--ct-charger-y,0px))}
        .state-charging .charger-caption{color:var(--success-color,#30a854)}
        .state-pending_finalization .charger-caption{color:#f0a020}.state-error .charger-caption{color:#ff003c;text-shadow:0 0 5px rgba(255,0,60,.55)}
        .state-completed .charger-caption{color:var(--primary-color,#0a84ff)}
        @media(prefers-reduced-motion:reduce){.state-charging .cable-energy-flow,.state-finishing .cable-finishing-flow,.state-pending_finalization .wallbox-led-effect,.state-completed .wallbox-led-effect,.state-error .wallbox-led-effect{animation:none}.energy-particle{display:none!important}}
        @container (min-width:520px){.vehicle-stage{--ct-stage-height:clamp(190px,32cqi,230px);--ct-car-base-width:60%}.charger-caption{max-width:28%}}@container (min-width:760px){.vehicle-stage{--ct-stage-height:clamp(210px,27cqi,240px);--ct-car-base-width:64%}.charger-artwork,.charger-wallbox-layer,.charger-led-overlay{right:5%}.charger-caption{right:5%;max-width:27%}}@container (min-width:1000px){.vehicle-stage{--ct-stage-height:250px;--ct-car-base-width:56%}.charger-artwork,.charger-wallbox-layer,.charger-led-overlay{right:2%}}@media(max-width:520px){.charger-artwork,.charger-wallbox-layer,.charger-led-overlay{height:94%;top:3%;right:1%}.charger-caption{font-size:9px;max-width:28%;right:1%}}.charging-effects-layer{display:none!important}.state-pending_finalization .wallbox-led-effect,.state-completed .wallbox-led-effect,.state-error .wallbox-led-effect{animation:none!important}
        /* Beta 19.20: select the composition from the actual Lovelace card width,
           not the browser viewport. A desktop sidebar/column can be much narrower
           than the desktop screen itself. */
        @container (max-width:519px){.vehicle-stage{--ct-stage-height:190px;--ct-stage-zoom:1;--ct-stage-bottom-gap:0px;--ct-car-size:1;--ct-car-x:12px;--ct-car-y:0px;--ct-charger-size:.43;--ct-charger-x:-17px;--ct-charger-y:88px;margin-bottom:0}}
        @container (min-width:520px) and (max-width:679px){.vehicle-stage{--ct-stage-height:190px;--ct-stage-zoom:1;--ct-stage-bottom-gap:0px;--ct-car-base-width:62%;--ct-car-size:1;--ct-car-x:0px;--ct-car-y:0px;--ct-charger-size:.48;--ct-charger-x:-110px;--ct-charger-y:15px;margin-bottom:0}}
        @container (min-width:680px) and (max-width:983px){.vehicle-stage{--ct-stage-height:191px;--ct-stage-zoom:1;--ct-stage-bottom-gap:0px;--ct-car-size:1;--ct-car-x:92px;--ct-car-y:0px;--ct-charger-size:.7;--ct-charger-x:-122px;--ct-charger-y:-1px;margin-bottom:0}}
        @container (min-width:984px) and (max-width:1239px){.vehicle-stage{--ct-stage-height:237px;--ct-stage-zoom:.85;--ct-stage-bottom-gap:-35.55px;--ct-car-size:.98;--ct-car-x:35px;--ct-car-y:-1px;--ct-charger-size:.7;--ct-charger-x:-74px;--ct-charger-y:-10px}}
        @container (min-width:1240px){.vehicle-stage{--ct-stage-height:237px;--ct-stage-zoom:.86;--ct-stage-bottom-gap:-33.18px;--ct-car-size:.98;--ct-car-x:21px;--ct-car-y:-1px;--ct-charger-size:.7;--ct-charger-x:-82px;--ct-charger-y:-10px}}
        .vehicle-telemetry{display:flex;justify-content:flex-end;gap:18px;margin:10px 4px 0;color:var(--secondary-text-color);font-size:11px}
        .vehicle-telemetry span{display:flex;gap:6px;align-items:baseline}.vehicle-telemetry small{font-size:10px}.vehicle-telemetry b{color:var(--primary-text-color);font-weight:650;font-variant-numeric:tabular-nums}
        .mode-compact .metrics .metric:nth-child(n+5),.mode-compact .dates{display:none}.mode-balanced .metrics .metric:nth-child(n+5){display:none}
        .live-hero { display:grid; grid-template-columns:minmax(0,1fr) 1px minmax(0,1fr); gap:18px; align-items:center; margin-top:16px; padding:20px; border-radius:22px; background:linear-gradient(135deg,color-mix(in srgb,var(--primary-color) 10%,var(--card-background-color)),var(--secondary-background-color) 72%); border:1px solid color-mix(in srgb,var(--primary-color) 12%,transparent); }
        .live-hero.with-range{grid-template-columns:minmax(0,1fr) 1px minmax(0,1fr) 1px minmax(0,1fr);gap:12px}
        .live-range-column{min-width:0}.live-range-column .odo-reading{font-size:clamp(20px,4vw,29px)}
        @media(max-width:520px){.live-hero.with-range{gap:8px;padding:12px}.live-hero.with-range .odo-reading{font-size:19px}.live-hero.with-range .live-label{font-size:8px}.live-hero.with-range .live-foot{font-size:9px}}
        .live-battery,.live-odometer { min-width:0; }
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
        .chart-card { min-width:0; padding:14px; border-radius:17px; background:var(--secondary-background-color); }
        .chart-title { display:flex; justify-content:space-between; gap:8px; align-items:baseline; font-size:12px; font-weight:700; }
        .chart-subtitle { color:var(--secondary-text-color); font-size:10px; font-weight:400; }
        .bars { display:flex; align-items:flex-end; gap:6px; height:94px; margin-top:13px; padding:0 2px; border-bottom:1px solid var(--divider-color); }
        .bar-wrap { flex:1; min-width:0; height:100%; display:flex; flex-direction:column; justify-content:flex-end; align-items:center; gap:5px; }
        .bar { width:min(100%,22px); min-height:3px; border-radius:6px 6px 2px 2px; background:var(--primary-color); opacity:.82; }
        .bar.cost { background:var(--success-color,var(--primary-color)); }
        .bar-label { max-width:100%; overflow:hidden; color:var(--secondary-text-color); font-size:9px; white-space:nowrap; text-overflow:ellipsis; }
        .chart-empty { display:flex; align-items:center; justify-content:center; height:94px; color:var(--secondary-text-color); font-size:12px; text-align:center; }
        .chart-legend { margin-top:8px; color:var(--secondary-text-color); font-size:10px; }
        .section-title { font-size:12px; color:var(--secondary-text-color); font-weight:650; letter-spacing:.04em; text-transform:uppercase; }
        .rings { display:flex; justify-content:space-around; align-items:center; gap:10px; padding:18px 0 14px; }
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
        .latest-heading{display:flex;justify-content:space-between;align-items:flex-start;gap:12px}.latest-heading .section-title{margin-bottom:5px}.session-state{font-size:10px;font-weight:700;letter-spacing:.04em;padding:5px 9px;border-radius:20px;background:color-mix(in srgb,var(--success-color) 13%,var(--card-background-color));color:var(--success-color)}
        .session-energy{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;margin:15px 0 4px}.session-energy strong{font-size:clamp(28px,6vw,38px);line-height:1;font-weight:760;letter-spacing:-.06em;font-variant-numeric:tabular-nums}.session-energy strong small{font-size:13px;letter-spacing:0;color:var(--secondary-text-color)}.session-energy span{font-size:10px;color:var(--secondary-text-color);text-align:right}
        .soc-progress{height:9px;border-radius:20px;overflow:hidden;background:var(--divider-color);margin:12px 0 16px}.soc-progress span{display:block;height:100%;border-radius:inherit;background:linear-gradient(90deg,var(--primary-color),var(--success-color))}
        .session-footnote{margin-top:10px;font-size:10px;color:var(--secondary-text-color);line-height:1.4}
        .history-head{display:flex;justify-content:space-between;align-items:center;margin:24px 0 12px;padding-top:17px;border-top:1px solid var(--divider-color)}.history-head h3{margin:0;font-size:15px;font-weight:700}.count{font-size:11px;color:var(--secondary-text-color);padding:4px 8px;border-radius:20px;background:var(--secondary-background-color)}
        .history-summary{display:grid;grid-template-columns:minmax(0,1fr) minmax(90px,.55fr);gap:12px;align-items:end;padding:14px 12px;margin:0 0 12px;border:1px solid color-mix(in srgb,var(--divider-color) 65%,transparent);border-radius:17px;background:var(--secondary-background-color)}
        .history-summary-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
        .history-summary-stats span{display:block;color:var(--secondary-text-color);font-size:10px;line-height:1.3}
        .history-summary-stats strong{display:block;margin-top:5px;font-size:clamp(12px,2.2vw,17px);font-weight:700;overflow-wrap:anywhere}
        .history-sparkline{display:flex;align-items:end;justify-content:flex-end;gap:6px;height:62px;padding:0 2px}
        .history-sparkline i{display:block;flex:1;max-width:18px;min-width:5px;border-radius:4px 4px 1px 1px;background:color-mix(in srgb,var(--success-color) 60%,var(--card-background-color))}
        @media(max-width:520px){.history-summary{grid-template-columns:1fr}.history-sparkline{height:42px;justify-content:flex-start}.history-sparkline i{max-width:24px}}
        .row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px 14px;align-items:center;padding:13px 14px;margin:8px 0;border:1px solid color-mix(in srgb,var(--divider-color) 65%,transparent);border-radius:15px;background:var(--secondary-background-color)}
        .row-main{min-width:0}.row-date{font-size:12px;font-weight:700}.row-sub{margin-top:4px;font-size:10px;color:var(--secondary-text-color)}.row-stats{display:flex;gap:14px;justify-content:flex-end}.row-value{text-align:right;font-size:13px;font-weight:700;white-space:nowrap}.row-value small{display:block;margin-top:3px;color:var(--secondary-text-color);font-size:9px;font-weight:500}.row-energy{grid-column:1/-1;height:3px;border-radius:5px;background:var(--divider-color);overflow:hidden}.row-energy span{display:block;height:100%;background:var(--primary-color);border-radius:inherit}.cost-partial{color:var(--warning-color)!important}.history-empty{padding:24px 16px;text-align:center;border:1px dashed var(--divider-color);border-radius:15px;color:var(--secondary-text-color);font-size:12px;line-height:1.5}
        .chart-card{border-radius:19px;background:linear-gradient(155deg,var(--secondary-background-color),color-mix(in srgb,var(--card-background-color) 84%,var(--secondary-background-color)));box-shadow:inset 0 1px color-mix(in srgb,var(--primary-text-color) 4%,transparent)}
        .chart-title{font-size:12px;font-weight:750;letter-spacing:-.01em}.chart-subtitle{font-size:10px;color:var(--secondary-text-color)}
        .bars{height:104px;gap:8px;border-bottom:0;padding:8px 4px 0;background:repeating-linear-gradient(to bottom,transparent 0,transparent 24px,color-mix(in srgb,var(--divider-color) 55%,transparent) 25px)}
        .bar{width:min(100%,24px);border-radius:7px 7px 3px 3px;background:linear-gradient(180deg,var(--primary-color),color-mix(in srgb,var(--primary-color) 58%,var(--secondary-background-color)));box-shadow:0 2px 8px color-mix(in srgb,var(--primary-color) 15%,transparent)}
        .bar.cost{background:linear-gradient(180deg,var(--success-color),color-mix(in srgb,var(--success-color) 55%,var(--secondary-background-color)))}
        .chart-legend{padding-top:8px;border-top:1px solid var(--divider-color);line-height:1.4}
        .latest{margin-top:12px}
        .metrics{grid-template-columns:repeat(5,minmax(0,1fr));gap:8px}
        .metric{padding:12px 9px;border-radius:16px}
        .metric strong{font-size:clamp(14px,2.4vw,19px)}
        .metric span{font-size:10px;line-height:1.35}
        .charts{margin-top:14px}
      </style>
      <ha-card>
        <div class="wrap" data-theme="${themeMode}">
          <div class="top">
            <div><div class="eyebrow">Cargas · Última carga</div><h2>${this._escape(title)}</h2><div class="vehicle-subtitle">${this._escape(vehicleLabel)}${vehicleDetails ? " · " + this._escape(vehicleDetails) : ""}</div></div>
            <div class="status ${charging && !inconsistentConnection ? "active" : (statusWarning || inconsistentConnection) ? "warn" : ""}">
              <i class="dot"></i>${this._escape(statusLabel)}
            </div>
          </div>
          ${vehicleMarkup}
          ${hasLiveTelemetry ? `<section class="live-hero vehicle-telemetry ${hasRangeSensor ? "with-range" : ""}" aria-label="Telemetría actual del vehículo">
            <div class="live-battery">
              <div class="live-label">BATERÍA ACTUAL</div>
              <div class="live-reading">${validSoc ? this._fmt(currentSoc,1) + "<small>%</small>" : "—"}</div>
              <div class="battery-track"><span style="width:${validSoc ? currentSoc : 0}%"></span></div>
            </div>
            <div class="live-divider" aria-hidden="true"></div>
            ${hasRangeSensor ? `<div class="live-range-column"><div class="live-label">AUTONOMÍA</div><div class="odo-reading">${validRange ? this._fmt(rangeValue,0) : "—"} <small>${this._escape(rangeUnit)}</small></div><div class="live-foot">${validRange ? "Indicada por el vehículo" : "Autonomía no disponible"}</div></div><div class="live-divider" aria-hidden="true"></div>` : ""}
            <div class="live-odometer">
              <div class="live-label">KILOMETRAJE</div>
              <div class="odo-reading">${validOdometer ? this._fmt(odometer,0) : "—"} <small>${this._escape(odometerUnit)}</small></div>
              <div class="live-foot">${validOdometer ? "Lectura del vehículo" : "Odómetro no disponible"}</div>
            </div>
          </section>
          <div class="telemetry-freshness ${telemetryAgeMinutes === null ? "missing" : (freshnessParts.some(part => part.includes("no disponible") || part.includes("antiguo")) ? "stale" : "")}"><i></i>${this._escape(telemetryFreshness)}${telemetryAgeMinutes === null ? "" : " · hace " + this._fmt(telemetryAgeMinutes,0) + " min"}</div>` : ""}
          <div class="latest mode-${displayMode}">
            <div class="latest-heading">
              <div><div class="section-title">${current ? "Sesión en curso" : "Última carga"}</div><div class="chart-subtitle">${current ? "Datos en actualización" : (record.started_at ? this._date(record.started_at) : "Resumen de sesión")}</div></div>
              <span class="session-state">${current ? "EN CURSO" : (costStatus === "partial" ? "COSTE PARCIAL" : "RESUMEN")}</span>
            </div>
            <div class="session-energy"><strong>${energy === null ? "—" : this._fmt(energy,2)} <small>${this._escape(energyUnit)}</small></strong><span>ENERGÍA<br>ENTREGADA</span></div>
            <div class="rings">${this._socRing(socStart, "Batería inicial")}${this._socRing(socEnd, "Batería final")}</div>
            <div class="soc-progress" role="img" aria-label="Progreso de batería">${socStart !== null && socEnd !== null && socStart >= 0 && socStart <= 100 && socEnd >= socStart && socEnd <= 100 ? `<span style="width:${Math.max(0,Math.min(100,socEnd-socStart))}%"></span>` : ""}</div>
            <div class="metrics">
              <div class="metric"><strong>${increase === null ? "—" : "+" + this._fmt(increase,1) + " pp"}</strong><span>Aumento batería</span></div>
              <div class="metric"><strong>${this._duration(duration)}</strong><span>Duración</span></div>
              <div class="metric"><strong>${cost !== null ? this._fmt(cost,2) + " " + currency : (hasKnownCost ? this._fmt(knownCost,2) + " " + currency : "—")}</strong><span>${cost !== null ? "Coste total" : (hasKnownCost ? "Coste conocido · parcial" : "Coste no disponible")}</span></div>
              <div class="metric"><strong>${({ complete: "Completo", in_progress: "En curso", partial: "Parcial", unknown: "Sin datos" })[costStatus] || "Sin datos"}</strong><span>Estado del coste</span></div>
              <div class="metric"><strong>${!hasTariffData ? "Sin datos" : (tariffEstimated ? "Estimado" : "Precio aplicado")}</strong><span>Asignación de tarifa</span></div>
            </div>
            <div class="dates"><div class="date">Inicio<b>${start}</b></div><div class="date">Fin<b>${current && !record.ended_at ? "En curso" : end}</b></div></div>
            ${tariffBreakdown && Object.keys(tariffBreakdown).length ? `<div class="session-footnote">Desglose de tarifa: ${this._escape(Object.entries(tariffBreakdown).map(([period,value]) => period + " " + this._fmt(value?.cost,2) + " " + currency).join(" · "))}</div>` : ""}
            ${costStatus === "partial" ? '<div class="session-footnote">El importe mostrado solo incluye la parte del consumo con precio conocido; el coste final puede variar.</div>' : ""}
          </div>
          ${displayMode !== "compact" ? `<div class="charts">
            <section class="chart-card" aria-label="Energía por carga">
              <div class="chart-title">Energía por carga <span class="chart-subtitle">kWh · últimas ${chartRows.length}</span></div>
              ${chartRows.length ? `<div class="bars">${chartRows.map(item => {
                const value = Number(item.energy_kwh);
                const height = Math.max(4, value / maxEnergy * 72);
                const label = item.started_at ? new Intl.DateTimeFormat(this._hass?.locale?.language || "es-ES", { day:"2-digit", month:"short" }).format(new Date(item.started_at)) : "—";
                return `<div class="bar-wrap" title="${this._escape(this._fmt(value,2) + " kWh")}"><div class="bar" style="height:${height}px"></div><span class="bar-label">${this._escape(label)}</span></div>`;
              }).join("")}</div>` : '<div class="chart-empty">Aún no hay datos de energía suficientes</div>'}
              <div class="chart-legend">Consumo energético de cada sesión registrada</div>
            </section>
            <section class="chart-card" aria-label="Coste por carga">
              <div class="chart-title">Coste por carga <span class="chart-subtitle">${this._escape(currency)} · últimas ${costRows.length}</span></div>
              ${costRows.length ? `<div class="bars">${costRows.map(item => {
                const value = Number(item.cost ?? item.known_cost);
                const height = Math.max(4, value / maxCost * 72);
                const label = item.started_at ? new Intl.DateTimeFormat(this._hass?.locale?.language || "es-ES", { day:"2-digit", month:"short" }).format(new Date(item.started_at)) : "—";
                const partial = item.cost == null && item.known_cost != null;
                return `<div class="bar-wrap" title="${this._escape(this._fmt(value,2) + " " + currency + (partial ? " · parcial" : ""))}"><div class="bar cost" style="height:${height}px;opacity:${partial ? ".45" : ".82"}"></div><span class="bar-label">${this._escape(label)}</span></div>`;
              }).join("")}</div>` : '<div class="chart-empty">Sin costes calculables todavía</div>'}
              <div class="chart-legend">Los costes parciales se muestran atenuados</div>
            </section>
          </div>` : ""}
          ${displayMode !== "compact" ? `<div class="history-head"><h3>Histórico de cargas</h3><span class="count">${rows.length} registros</span></div>
          ${completedSessions.length ? `<section class="history-summary" aria-label="Resumen del histórico">
            <div class="history-summary-stats">
              <div><span>Energía total</span><strong>${this._fmt(totalHistoryEnergy,1)} kWh</strong></div>
              <div><span>Coste total</span><strong>${fullyPricedSessions.length ? this._fmt(totalHistoryCost,2) + " " + currency : "—"}</strong></div>
              <div><span>Coste medio</span><strong>${averageHistoryCost === null ? "—" : this._fmt(averageHistoryCost,3) + " " + currency + "/kWh"}</strong></div>
            </div>
            <div class="history-sparkline" aria-hidden="true">${historyBars.map(item => `<i style="height:${Math.max(4,Number(item.energy_kwh)/maxHistoryBar*56)}px"></i>`).join("")}</div>
          </section>` : ""}
          ${displayMode === "complete" && rows.length ? rows.map(item => {
            const itemEnergy = Number(item.energy_kwh);
            const itemCost = item.cost != null ? Number(item.cost) : (item.known_cost != null ? Number(item.known_cost) : null);
            const energyValid = item.energy_kwh != null && Number.isFinite(itemEnergy) && itemEnergy >= 0;
            const costValid = itemCost !== null && Number.isFinite(itemCost) && itemCost >= 0;
            const socValid = item.soc_start != null && item.soc_end != null && Number.isFinite(Number(item.soc_start)) && Number.isFinite(Number(item.soc_end));
            return `
            <div class="row">
              <div class="row-main"><div class="row-date">${this._date(item.started_at)}</div><div class="row-sub">${socValid ? this._fmt(item.soc_start,0)+"% → "+this._fmt(item.soc_end,0)+"%" : "Progreso de batería no disponible"}</div></div>
              <div class="row-stats"><div class="row-value">${energyValid ? this._fmt(itemEnergy,2)+" kWh" : "—"}<small>Energía</small></div><div class="row-value">${costValid ? this._fmt(itemCost,2)+" "+this._escape(item.currency || currency) : "—"}<small class="${item.cost_status === "partial" ? "cost-partial" : ""}">${item.cost_status === "partial" || (item.cost == null && item.known_cost != null) ? "Coste parcial" : (item.cost_status === "unknown" ? "Sin coste" : "Coste")}</small></div></div>
              <div class="row-energy"><span style="width:${energyValid && maxEnergy > 0 ? Math.max(0,Math.min(100,itemEnergy/maxEnergy*100)) : 0}%"></span></div>
            </div>`;
          }).join("") : (displayMode === "complete" ? '<div class="history-empty">Aún no hay cargas consolidadas.<br>Cuando finalice tu primera sesión, aparecerá aquí el resumen.</div>' : "")}
          ${diagnostic ? `<div class="diagnostic">${this._escape(diagnostic)}</div>` : ""}
        </div>` : ""}
      </ha-card>`;
    let customVehicleImage = typeof this.shadowRoot.querySelector === "function"
      ? this.shadowRoot.querySelector(".vehicle-image.custom") : null;
    if (previousVehicleImage && customVehicleImage &&
        previousVehicleImageSrc === (customVehicleImage.getAttribute?.("src") || customVehicleImage.src)) {
      customVehicleImage.replaceWith(previousVehicleImage);
      customVehicleImage = previousVehicleImage;
    }
    if (customVehicleImage && !customVehicleImage.dataset?.chargeTrackErrorHandler) {
      if (customVehicleImage.dataset) customVehicleImage.dataset.chargeTrackErrorHandler = "true";
      customVehicleImage.addEventListener("error", () => {
        customVehicleImage.replaceWith(this._createFallbackVehicle(fallbackMarkup));
      }, { once: true });
    }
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
    this._catalog = [];
    this._built = false;
    this._manualMode = false;
  }

  setConfig(config) {
    this._config = { ...(config || {}), entities: { ...(config?.entities || {}) } };
    this._syncControls();
  }

  set hass(hass) {
    this._hass = hass;
    if (!this.shadowRoot) this.attachShadow({ mode: "open" });
    this._build();
    this.shadowRoot.querySelectorAll("ha-entity-picker").forEach(picker => { picker.hass = hass; });
    this._loadProfiles();
    this._loadCatalog();
  }

  _build() {
    if (this._built) return;
    const fields = [
      ["status","Estado de carga"],["energy","Energía"],["cost","Coste"],
      ["soc_start","Batería al inicio"],["soc_end","Batería al final"],
      ["soc_increase","Aumento de batería"],["current_soc","Batería actual"],
      ["odometer","Odómetro"],["range","Autonomía"],["plugged","Cable conectado"],
      ["duration","Duración"],["history","Histórico"],
    ];
    this.shadowRoot.innerHTML = [
      "<style>",
      ":host{display:block;color:var(--primary-text-color)}",
      ".field{display:block;margin:14px 0}label{display:block;margin-bottom:7px;font-size:13px;font-weight:600}",
      "input,select{box-sizing:border-box;width:100%;padding:11px 12px;border:1px solid var(--divider-color);border-radius:12px;background:var(--card-background-color);color:var(--primary-text-color)}",
      "ha-entity-picker{display:block;width:100%}.hint{font-size:12px;color:var(--secondary-text-color);line-height:1.45;margin:7px 0 12px}",
      ".profile{padding:14px;border:1px solid var(--divider-color);border-radius:14px;background:var(--secondary-background-color);margin:10px 0 16px}",
      ".preview{display:flex;align-items:center;gap:12px;padding:10px;background:var(--card-background-color);border-radius:12px;margin:10px 0}",
      ".preview img{width:120px;height:64px;object-fit:contain}.preview small{display:block;color:var(--secondary-text-color);margin-top:4px}",
      ".state-legend{margin:12px 0;padding:12px;border:1px solid var(--divider-color);border-radius:12px;background:var(--card-background-color)}@media(max-width:520px){.state-legend-grid{gap:12px}.state-legend-item{flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:4px}.state-legend-visual{margin-inline:auto;width:100%;max-width:112px}.state-legend-item{min-width:0}}.state-legend>strong{font-size:13px}.state-legend-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-top:10px}.state-legend-item{display:flex;align-items:center;gap:8px;min-width:0;font-size:11px;color:var(--secondary-text-color)}.state-legend-visual{position:relative;width:112px;height:79px;flex:none;overflow:hidden}.state-legend-visual>img{display:block;width:100%;height:100%;object-fit:contain}.state-legend-effects{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:visible}.state-legend-effects path{fill:none;stroke-linecap:round;stroke-width:7;stroke-dasharray:12 22;opacity:0}.state-legend-effects .energy-particle{fill:#effff2;stroke:#00f05a;stroke-width:5;opacity:0;filter:drop-shadow(0 0 12px #00ff55)}.state-legend-visual.state-charging .energy-particle{opacity:1;animation:particle-pulse .48s ease-in-out infinite alternate}.state-legend-visual.state-charging .legend-energy-flow{stroke:#00f05a;stroke-width:13;stroke-dasharray:14 18;opacity:1;filter:drop-shadow(0 0 9px #00ff55);animation:cable-energy-flow .32s linear infinite}.state-legend-visual.state-finishing .legend-finishing-flow{stroke:#55d9e8;opacity:.9;filter:drop-shadow(0 0 4px #55d9e8);stroke-dasharray:2 14;animation:finishing-pulse 1.8s ease-in-out infinite}.state-legend-led{position:absolute;left:68%;top:23%;width:.9%;height:16%;border-radius:8px;background:transparent;pointer-events:none;mix-blend-mode:screen}.state-legend-visual.state-pending .state-legend-led{background:#f0a020;box-shadow:0 0 3px 1px rgba(240,160,32,.75),0 0 7px 2px rgba(240,160,32,.28);animation:led-pulse 1.15s ease-in-out infinite}.state-legend-visual.state-error .state-legend-led{background:#ff003c;box-shadow:0 0 4px 2px #ff003c,0 0 10px 4px rgba(255,0,60,.72);animation:error-led-pulse .48s ease-in-out infinite}.state-legend-visual.state-completed .state-legend-led{background:#2588ff;box-shadow:0 0 3px 1px rgba(37,136,255,.75),0 0 7px 2px rgba(37,136,255,.3);animation:completed-led-pulse 1.8s ease-in-out infinite}@keyframes cable-energy-flow{to{stroke-dashoffset:-90}}@keyframes finishing-pulse{0%,100%{opacity:.35;stroke-width:4}50%{opacity:1;stroke-width:8}}@keyframes led-pulse{0%,100%{opacity:.28;filter:brightness(.9)}50%{opacity:1;filter:brightness(1.35)}}@keyframes completed-led-pulse{0%,100%{opacity:.45;filter:brightness(.9)}50%{opacity:1;filter:brightness(1.55)}}@keyframes error-led-pulse{0%,100%{opacity:.55;filter:brightness(.85)}50%{opacity:1;filter:brightness(1.7)}}.state-legend-visual.state-unavailable>img{opacity:.42;filter:grayscale(1)}.state-legend-visual.state-not-configured>img{filter:grayscale(.85);opacity:.72}@media(prefers-reduced-motion:reduce){.state-legend-visual .legend-energy-flow,.state-legend-visual .legend-finishing-flow,.state-legend-visual .state-legend-led{animation:none!important}.state-legend-visual .energy-particle{display:none!important}}@media(max-width:420px){.state-legend-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}",
      "button{margin:8px 8px 0 0;padding:9px 13px;border:0;border-radius:10px;background:var(--primary-color);color:var(--text-primary-color,var(--primary-background-color));font-weight:600;cursor:pointer}",
      ".secondary{background:var(--secondary-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color)}",
      ".state-legend-effects{display:none!important}.state-legend-led{animation:none!important}",
      ".hidden{display:none!important}#entityFields{border-top:1px solid var(--divider-color);padding-top:8px;margin-top:12px}",
      "</style>",
      "<div>",
      "<div class='profile'>",
      "<label for='profileSelect'>Perfil del vehículo y cargador</label>",
      "<select id='profileSelect'><option value=''>Selecciona un perfil…</option></select>",
      "<p id='profileHint' class='hint'>El perfil conecta ChargeTrack con las entidades de tu vehículo y cargador.</p>",
      "<label for='vehicleSelect'>Imagen del vehículo</label>",
      "<select id='vehicleSelect'><option value='__generic__'>Vehículo genérico</option></select>",
      "<div id='vehiclePreview' class='preview'><img id='previewImage' src='/ev_charge_tracker/vehicle-images/vehicle-generic.png' alt='Vehículo'><div><strong id='previewName'>Vehículo genérico</strong><small>Imagen incluida en ChargeTrack</small></div></div>",
      "<div class='state-legend' aria-label='Leyenda de estados del cargador'><strong>Estados visuales del cargador (8)</strong><div class='state-legend-grid'><div class='state-legend-item'><div class='state-legend-visual state-disconnected'><img src='/ev_charge_tracker/charger-images/Cable_desconectado.png' alt='Cargador desconectado'><svg class='state-legend-effects' viewBox='0 0 1700 1199' preserveAspectRatio='none' aria-hidden='true'><path class='legend-energy-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><path class='legend-finishing-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><circle class='energy-particle' r='13'><animateMotion dur='1.15s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle><circle class='energy-particle energy-particle-delay' r='9'><animateMotion dur='1.15s' begin='-.58s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle></svg><span class='state-legend-led' aria-hidden='true'></span></div><span>Desconectado</span></div><div class='state-legend-item'><div class='state-legend-visual state-connected'><img src='/ev_charge_tracker/charger-images/Cable_en_espera.png' alt='Cargador conectado en espera'><svg class='state-legend-effects' viewBox='0 0 1700 1199' preserveAspectRatio='none' aria-hidden='true'><path class='legend-energy-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><path class='legend-finishing-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><circle class='energy-particle' r='13'><animateMotion dur='1.15s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle><circle class='energy-particle energy-particle-delay' r='9'><animateMotion dur='1.15s' begin='-.58s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle></svg><span class='state-legend-led' aria-hidden='true'></span></div><span>En espera · Conectado</span></div><div class='state-legend-item'><div class='state-legend-visual state-charging'><img src='/ev_charge_tracker/charger-images/Cable_cargando.png' alt='Cargador suministrando energía'><svg class='state-legend-effects' viewBox='0 0 1700 1199' preserveAspectRatio='none' aria-hidden='true'><path class='legend-energy-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><path class='legend-finishing-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><circle class='energy-particle' r='13'><animateMotion dur='1.15s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle><circle class='energy-particle energy-particle-delay' r='9'><animateMotion dur='1.15s' begin='-.58s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle></svg><span class='state-legend-led' aria-hidden='true'></span></div><span>Cargando</span></div><div class='state-legend-item'><div class='state-legend-visual state-pending'><img src='/ev_charge_tracker/charger-images/Cable_en_espera.png' alt='Pendiente de confirmar'><svg class='state-legend-effects' viewBox='0 0 1700 1199' preserveAspectRatio='none' aria-hidden='true'><path class='legend-energy-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><path class='legend-finishing-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><circle class='energy-particle' r='13'><animateMotion dur='1.15s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle><circle class='energy-particle energy-particle-delay' r='9'><animateMotion dur='1.15s' begin='-.58s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle></svg><span class='state-legend-led' aria-hidden='true'></span></div><span>Pendiente de confirmar</span></div><div class='state-legend-item'><div class='state-legend-visual state-completed'><img src='/ev_charge_tracker/charger-images/Cable_Finalizado.png' alt='Carga completada'><svg class='state-legend-effects' viewBox='0 0 1700 1199' preserveAspectRatio='none' aria-hidden='true'><path class='legend-energy-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><path class='legend-finishing-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><circle class='energy-particle' r='13'><animateMotion dur='1.15s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle><circle class='energy-particle energy-particle-delay' r='9'><animateMotion dur='1.15s' begin='-.58s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle></svg><span class='state-legend-led' aria-hidden='true'></span></div><span>Completada</span></div><div class='state-legend-item'><div class='state-legend-visual state-error'><img src='/ev_charge_tracker/charger-images/Cable_aviso.png' alt='Revisar datos'><svg class='state-legend-effects' viewBox='0 0 1700 1199' preserveAspectRatio='none' aria-hidden='true'><path class='legend-energy-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><path class='legend-finishing-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><circle class='energy-particle' r='13'><animateMotion dur='1.15s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle><circle class='energy-particle energy-particle-delay' r='9'><animateMotion dur='1.15s' begin='-.58s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle></svg><span class='state-legend-led' aria-hidden='true'></span></div><span>Revisar datos</span></div><div class='state-legend-item'><div class='state-legend-visual state-unavailable'><img src='/ev_charge_tracker/charger-images/Cable_desconectado.png' alt='Cargador no disponible'><svg class='state-legend-effects' viewBox='0 0 1700 1199' preserveAspectRatio='none' aria-hidden='true'><path class='legend-energy-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><path class='legend-finishing-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><circle class='energy-particle' r='13'><animateMotion dur='1.15s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle><circle class='energy-particle energy-particle-delay' r='9'><animateMotion dur='1.15s' begin='-.58s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle></svg><span class='state-legend-led' aria-hidden='true'></span></div><span>No disponible</span></div><div class='state-legend-item'><div class='state-legend-visual state-not-configured'><img src='/ev_charge_tracker/charger-images/Cable_desconectado.png' alt='Cargador sin configurar'><svg class='state-legend-effects' viewBox='0 0 1700 1199' preserveAspectRatio='none' aria-hidden='true'><path class='legend-energy-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><path class='legend-finishing-flow' d='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/><circle class='energy-particle' r='13'><animateMotion dur='1.15s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle><circle class='energy-particle energy-particle-delay' r='9'><animateMotion dur='1.15s' begin='-.58s' repeatCount='indefinite' path='M1160 535 C1160 665 1135 780 1060 850 C990 915 890 930 790 900 C680 870 575 800 475 755 C430 735 400 728 380 730'/></circle></svg><span class='state-legend-led' aria-hidden='true'></span></div><span>Sin configurar</span></div></div></div>",
      "<button id='refreshProfiles' type='button' class='secondary'>Actualizar perfiles</button>",
      "</div>",
      "<label class='field'>Nombre visible<input id='name' placeholder='Mi vehículo'></label>",
      "<label class='field'>Densidad de información<select id='display_mode'><option value='compact'>Compacto · esencial</option><option value='balanced'>Equilibrado · resumen</option><option value='complete'>Completo · histórico</option></select></label>",
      "<label class='field'>Apariencia<select id='theme_mode'><option value='auto'>Automática</option><option value='light'>Clara</option><option value='dark'>Oscura</option></select></label>",
      "<button id='manualToggle' type='button' class='secondary'>Editar entidades manualmente</button>",
      "<div id='entityFields' class='hidden'>",
      fields.map(([key,label]) => "<label class='field'>" + label + "<ha-entity-picker data-key='" + key + "' allow-custom-entity></ha-entity-picker></label>").join(""),
      "</div>",
      "<label class='field'>Máximo de cargas históricas<input id='max_history' type='number' min='1' max='50'></label>",
      "<p id='editorFeedback' class='hint' role='status' aria-live='polite'></p>",
      "</div>",
    ].join("");
    this.shadowRoot.getElementById("profileSelect").addEventListener("change", event => {
      const profile = this._profiles.find(item => item.entry_id === event.target.value);
      if (profile) this._applyProfile(profile);
    });
    this.shadowRoot.getElementById("vehicleSelect").addEventListener("change", event => this._selectVehicle(event.target.value));
    this.shadowRoot.getElementById("refreshProfiles").addEventListener("click", () => this._loadProfiles(true));
    this.shadowRoot.getElementById("manualToggle").addEventListener("click", () => {
      this._manualMode = !this._manualMode;
      this._syncControls();
    });
    ["name","display_mode","theme_mode","max_history"].forEach(id => {
      this.shadowRoot.getElementById(id).addEventListener("change", () => this._updateSimpleConfig());
    });
    this.shadowRoot.querySelectorAll("ha-entity-picker").forEach(picker => {
      picker.addEventListener("value-changed", event => {
        if (event.detail?.value !== picker.value) return;
        this._updateEntity(picker.dataset.key, event.detail.value);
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
      if (select) {
        const selected = this._config.profile_entry_id || "";
        select.innerHTML = "<option value=''>Selecciona un perfil…</option>" +
          this._profiles.map(p => "<option value='" + this._esc(p.entry_id) + "'>" +
            this._esc((p.vehicle_name || "Vehículo") + " · " + (p.charger_name || "Cargador")) + "</option>").join("");
        select.value = selected;
      }
      this._profilesLoaded = true;
      this._syncControls();
    } catch (_) {
      const hint = this.shadowRoot?.getElementById("profileHint");
      if (hint) hint.textContent = "No se han podido cargar los perfiles; puedes seguir usando la configuración guardada.";
    } finally {
      this._profilesLoading = false;
    }
  }

  async _loadCatalog() {
    if (!this._hass || this._catalogLoading || this._catalogLoaded) return;
    this._catalogLoading = true;
    try {
      const path = "/ev_charge_tracker/vehicle-catalog.json";
      const url = typeof this._hass.hassUrl === "function" ? this._hass.hassUrl(path) : path;
      const response = await fetch(url, { credentials: "same-origin", cache: "no-store" });
      if (!response.ok) throw new Error("HTTP " + response.status);
      const payload = await response.json();
      this._catalog = (Array.isArray(payload?.vehicles) ? payload.vehicles : []).filter(item =>
        item && typeof item.id === "string" && typeof item.brand === "string" &&
        typeof item.model === "string" && this._validBundledImage(item.image)
      );
      this._catalogLoaded = true;
      this._syncControls();
    } catch (_) {
      const hint = this.shadowRoot?.getElementById("profileHint");
      if (hint) hint.textContent = "No se pudo cargar el catálogo. Se mantendrá el vehículo genérico o la imagen ya seleccionada.";
    } finally {
      this._catalogLoading = false;
    }
  }

  _validBundledImage(value) {
    return typeof value === "string" && !value.includes("..") &&
      /^\/ev_charge_tracker\/vehicle-images\/[A-Za-z0-9 _.-]+\.(png|webp)$/i.test(value);
  }

  _applyProfile(profile) {
    const next = {
      ...this._config,
      profile_entry_id: profile.entry_id,
      profile_manual_override: false,
      vehicle_visual_override: false,
      entities: { ...(profile.entities || {}) },
      vehicle_visual: { ...(profile.vehicle_visual || {}) },
    };
    this._config = next;
    this._syncControls();
    this._fireConfigChanged();
  }

  _selectVehicle(id) {
    const selected = this._catalog.find(item => item.id === id);
    const visual = selected ? {
      visual_brand: selected.brand,
      visual_model: selected.model,
      visual_image: selected.image,
    } : {
      visual_brand: "Genérico",
      visual_model: "Vehículo",
      visual_image: "/ev_charge_tracker/vehicle-images/vehicle-generic.png",
    };
    this._config = { ...this._config, vehicle_visual: visual, vehicle_visual_override: true };
    this._syncControls();
    this._fireConfigChanged();
  }

  _syncControls() {
    if (!this.shadowRoot || !this._built) return;
    const get = id => this.shadowRoot.getElementById(id);
    get("name").value = this._config.name || "";
    get("display_mode").value = this._config.display_mode || "balanced";
    get("theme_mode").value = this._config.theme_mode || "auto";
    get("max_history").value = this._config.max_history || 8;
    const profileSelect = get("profileSelect");
    if (profileSelect) profileSelect.value = this._config.profile_entry_id || "";
    const visual = this._config.vehicle_visual || {};
    const chosen = this._catalog.find(item =>
      item.image === visual.visual_image ||
      (item.brand === visual.visual_brand && item.model === visual.visual_model)
    );
    const vehicleSelect = get("vehicleSelect");
    if (vehicleSelect) {
      const options = ["<option value='__generic__'>Vehículo genérico</option>"].concat(
        this._catalog.map(item => "<option value='" + this._esc(item.id) + "'>" +
          this._esc(item.label || (item.brand + " " + item.model)) + "</option>")
      );
      vehicleSelect.innerHTML = options.join("");
      vehicleSelect.value = chosen?.id || "__generic__";
    }
    const previewImage = get("previewImage");
    const previewName = get("previewName");
    if (previewImage) previewImage.src = chosen?.image || "/ev_charge_tracker/vehicle-images/vehicle-generic.png";
    if (previewName) previewName.textContent = chosen?.label || "Vehículo genérico";
    get("entityFields").classList.toggle("hidden", !this._manualMode);
    get("manualToggle").textContent = this._manualMode ? "Ocultar entidades manuales" : "Editar entidades manualmente";
    this.shadowRoot.querySelectorAll("ha-entity-picker").forEach(picker => {
      picker.value = this._config.entities?.[picker.dataset.key] || "";
      picker.hass = this._hass;
    });
  }

  _updateSimpleConfig() {
    const next = { ...this._config };
    ["name","display_mode","theme_mode","max_history"].forEach(id => {
      const value = this.shadowRoot.getElementById(id).value;
      if (value === "") delete next[id];
      else next[id] = id === "max_history" ? Math.min(50, Math.max(1, Number(value) || 8)) : value;
    });
    this._config = next;
    this._fireConfigChanged();
  }

  _updateEntity(key, value) {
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
customElements.define("ev-charge-tracker-card", EVChargeTrackerCard);
customElements.define("ev-charge-tracker-card-editor", EVChargeTrackerCardEditor);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "ev-charge-tracker-card",
  name: "ChargeTrack",
  description: "Resumen de carga, batería, coste e histórico de vehículo eléctrico.",
  preview: true,
  version: CARD_VERSION,
});
