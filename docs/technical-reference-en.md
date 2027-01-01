# ChargeTrack — technical reference (v0.2.49)

[Back to overview](../README.md) · [User guide](user-guide-en.md) · [Guía de usuario](user-guide-es.md)

**EV Management Platform for Home Assistant**

ChargeTrack centralizes EV charging sessions, energy, battery state of charge (SOC), mileage, costs, tariffs and history. It works with Home Assistant entities and is independent of vehicle and charger brands.

**Current release:** 0.2.49.

<!-- ha-marketplace:exclude-start -->
[![Install ChargeTrack in Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jacumal&repository=ha-ev-charge-tracker&category=integration)
<!-- ha-marketplace:exclude-end -->

**Documentation:** [Quick start (English)](quick-start-en.md) · [Guía rápida (español)](quick-start-es.md) · [Changelog](../CHANGELOG.md) · [Report a problem](https://github.com/jacumal/ha-ev-charge-tracker/issues/new/choose)

ChargeTrack is an independent community integration. It requires existing Home Assistant sensors; it does not connect to or control a charger or vehicle directly.

## Features

- Map your own Home Assistant sensors for vehicle, charger, energy, power, SOC, range and odometer.
- The V4-inspired Lovelace card presents telemetry before the vehicle animation, a clear SOC comparison, objective and power/energy/cost summary. Change autonomy and consumption chart periods independently from their on-card selectors without editing the saved profile.
- Track charging sessions, energy, costs, tariff periods and historical records.
- Analyze charging curves across state of charge (SOC), charging power and delivered energy. Touch a plot, hover or use the keyboard arrows to inspect real sample values and timestamps. Missing historical segments are identified without interpolation and a distinct vertical marker identifies the observed charge end.
- Estimate charging speed in SOC percentage points per hour and added driving range per hour. The battery goal bar uses an absolute 0–100% scale with a distinct marker at the configured target; the SOC fill never stretches to the target.
- Monitor vampire drain during parked periods and distinguish standby consumption from charging activity.
- Compare charging input energy with estimated or measured battery energy to assess charging efficiency.
- Keep domestic AC, public AC and public DC efficiency separate, with energy-weighted historical analytics.
- Review a period-selectable analytics dashboard (month, year or all retained sessions), expandable energy/cost bars and distinct domestic AC/DC and public AC/DC comparisons. Filter and progressively reveal the unified session history; duration, SOC, efficiency, cost coverage and receipt editing stay available without repeating the recent sessions list.
- Correct location and AC/DC subtype of a consolidated session independently; domestic DC and pending-type records are distinct categories. Manual classification never changes raw meter boundary, energy, cost, SOC or receipt values; efficiency remains unavailable without compatible independent measurements.
- The charging duration counts recorded active transfer only, freezing in pause and stop while the separate session time includes waiting. Older records without timing accounting keep their labelled elapsed duration; gaps in timing accounting are marked partial and excluded from effective-time averages.
- Recover active or pending sessions after a Home Assistant restart.
- Configure manual, sensor-based and time-of-use electricity prices.
- Use the bundled Lovelace card with responsive layouts and light/dark themes. Live updates keep the card and unchanged sections mounted, preserving the reading position and input focus. Slow domestic battery reports are linked by clearly marked visual guides for bounded 10–30 minute intervals; no readings are created for missing history. Expand the information icon on each graph to read its interpretation without cluttering the card. Energy and cost bars expose the original session value, date and source on touch, mouse or keyboard. Range and consumption charts inspect actual historical observations with the same interaction and retain their selection during live updates. Charging curves use fine strokes and smaller markers. The Turbo header uses a bundled local typeface, and the segmented battery bars preserve the precise percentages. The ten charging-state animations use the coordinated retro pixel-art artwork, with versioned assets to avoid stale cached GIFs.
- Keep data local to Home Assistant; no cloud account or external image service is required.

## Dashboard examples

Synthetic data from the automated browser test lab, not a customer's Home Assistant installation. Images reflect the localized v0.2.50 card; algorithms described here are unchanged.

| Charging curve (light) | History and comparison (light) |
| --- | --- |
| ![ChargeTrack charging curve and battery metrics](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dashboard-live.jpg) | ![ChargeTrack session history and charging category comparison](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/category-comparison.jpg) |

## Charging efficiency

ChargeTrack reports three independent efficiency categories:

| Category | Input-energy source | Notes |
|---|---|---|
| Domestic AC | Configured domestic charger energy counter | Uses the confirmed wallbox-to-vehicle output boundary. |
| Public AC | Validated public charger meter or manually entered charging receipt | Separate charger-side AC energy. |
| Public DC | Validated public charger meter or manually entered charging receipt | Separate charger-side DC energy. |

Battery-side energy is measured when a trustworthy battery-energy sensor is configured; otherwise it can be estimated from the SOC change and the configured reference battery capacity. The card identifies estimated battery energy as an estimate. For domestic sessions, a retained SOC older than five minutes is shown as provisional. An early valid report within 15 minutes, corroborated by a small measured energy intake, can correct an implausibly high starting SOC; the original observation and timestamp remain recorded. A provisional endpoint may accept a small upward SOC update within three minutes of physical completion when charging is stopped and no further odometer movement is recorded. Energy, cost, duration and history identity do not change. Unresolved provisional SOC is excluded from SOC-derived efficiencies and battery-health samples. Long curves retain their original time span using bounded original-sample compaction (no synthetic measurements).

**Vehicle OTA power is not a public charger energy meter.** It is retained for vehicle-side telemetry and power analysis, but it is not used as public input energy, public efficiency denominator or public charger cost-per-kWh. If a public charger meter is not configured or its reading is invalid, enter the actual session kWh from the charger's receipt in the completed public history row. This is a user-reported charger measurement, not an automatically validated meter. A valid configured meter takes precedence. The charger meter or saved ticket is the reported total in the session sensor, history, charts and aggregate statistics, replacing rather than adding to OTA energy. Without either, the recorded vehicle energy remains visible as telemetry (potentially partial); SOC estimates and raw curve samples remain separate. Without either input, public efficiency remains unavailable.

Public AC and public DC results are aggregated independently using energy-weighted efficiency. They are never combined into a single public AC/DC percentage. Sessions with unknown charging type or unverified measurement boundaries remain unclassified or unavailable.

### Public charging sensor setup

In the ChargeTrack profile options, open **Public charging sensors** and configure the vehicle's public charging state, SOC and any available AC/DC cable sensors. To calculate public efficiency and public cost per kWh, optionally select a charger-side energy meter and choose whether it reports session energy or a cumulative lifetime counter. Otherwise, after the session is consolidated, enter the charger's delivered kWh from its ticket beside the optional public cost. Leave blank and save to clear. The measured vehicle OTA series and SOC-based battery estimate remain unchanged; the ticket is a separate charger-side source.

A general vehicle cable signal may remain ON when the dedicated DC signal is ON. A fresh positive DC signal takes precedence; AC requires a positive general/AC signal and a negative DC signal (if configured). A known disconnected domestic charger cable need not repeatedly report OFF. Missing or unavailable domestic cable states still block automatic public detection.

During public AC and DC sessions, ChargeTrack also records the vehicle's configured SOC, power, and optional indicated/CLTC range. The public session curve uses actual source report timestamps and accumulated OTA energy only after measured intervals; missing readings and long gaps are not replaced with domestic telemetry or estimated zeros. Public SOC/range rate sensors use a fresh, uninterrupted observation window and support rapid DC charging. Curves are retained for the active and latest session and bounded in recent history.

When vehicle power reports arrive too far apart for integration (more than 10 minutes), public energy can remain unmeasured. If a valid initial and later SOC and the configured reference battery capacity are available, ChargeTrack also estimates **net battery energy gained** as capacity × positive SOC change / 100. The card displays this separately as an estimate (or as an explicitly labelled fallback when integrated energy is unavailable), including in the curve and session history. It is not charger energy, is never added to OTA-integrated energy or historical measured totals, and cannot determine charger efficiency or charging-price per kWh by itself. A missing final SOC preserves only a partial estimate up to the last observed SOC.

On the public charging curve, real observations are marked with dots. Reports in the same charging segment separated by more than ten minutes are connected by a dashed visual guide only; this does not add measurements or energy. A pause, restart or explicit telemetry discontinuity remains a broken graph, and measured energy is never bridged across gaps. The live Lovelace card receives independent session snapshots through ordinary Home Assistant state updates, with no additional telemetry polling.

Optional **vehicle data refresh** is off by default. When enabled in Public charging options, it uses the existing coordinator cycle to request `homeassistant.update_entity` for one configured stale public vehicle SOC/power sensor, no more frequently than the selected 3–15 minute interval. It does not issue vehicle control commands, create another polling timer, request data while idle/domestic or beyond the bounded public finishing window, or invent new readings. It suppresses duplicate requests in an OTA batch and across profiles sharing the same provider, backs off after failures, and suspends after three unsuccessful attempts until fresh telemetry arrives. Some providers cannot update on demand. A stale public session stays open without a green confirmed-charging indicator: the last actual power is labelled with its age, and fresh connection/charge status is needed to close it.

At least one vehicle cable-state sensor (AC or DC) must be configured for automatic public-session disconnection confirmation. Unknown, unavailable or stale cable readings do not confirm a disconnect. Domestic charger cable sensors are not used as a substitute for the vehicle's public cable state.

<!-- ha-marketplace:exclude-start -->
## Installation

1. Open **Settings → Marketplace → Add from link** with the [repository URL](https://github.com/jacumal/ha-ev-charge-tracker), category Integration. For compatible HACS installations choose Custom repositories instead. ChargeTrack is not yet a default catalog listing.
2. Install the latest compatible release. The tested minimum Core version is 2026.12.2.
<!-- ha-marketplace:exclude-end -->

## Set up after installing

1. Restart Home Assistant if requested after an update.
2. [Add ChargeTrack to Home Assistant](https://my.home-assistant.io/redirect/config_flow_start/?domain=ev_charge_tracker), or go to **Settings → Devices & services → Add integration**.
3. Choose a vehicle and charger profile and map your sensors. See the [sensor mapping guide](quick-start-en.md) or [guía en español](quick-start-es.md).
4. In your dashboard editor, add ChargeTrack and select the profile.

The integration loads its current card module automatically when Home Assistant's frontend is active. The served URL includes the installed version in its path, rather than a cache-busting query. Existing UI-managed local ChargeTrack modules are updated to the same URL with their original resource IDs; every profile uses that one module. The old stable route remains available for compatibility. YAML-managed resources are never modified: remove an old duplicate YAML module once, and let automatic registration handle future updates. No dashboard configuration or historical data needs to be recreated.

## Configure each function once

Select the vehicle/charger profile in the Lovelace editor. Linked cards now use the integration as their sole source of sensor mappings, battery capacity, efficiency and target SOC; changing a sensor in ChargeTrack automatically refreshes every card using that profile. A previously saved manual override on a linked card is automatically replaced by the current profile, including cleared or unavailable sources. Cards with no profile and unrelated legacy mappings remain usable; select the appropriate profile to migrate them. Theme, layout density, visible graphs, graph periods and history length remain independent for every card.

Open **Settings → Devices & services → ChargeTrack → Configure** to edit the functional areas shown on the card:

| Area | Configures |
| --- | --- |
| Home charging state and session | Charging and cable detection, power, delivered energy, counter type, finalization |
| Public AC and DC charging | Vehicle-side public telemetry and optional public charger energy meter |
| Battery and charging forecast | SOC, charge target, forecast power source and backup |
| Range and range history | Reported and favorable-condition range |
| Consumption and mileage | Odometer, its source unit, cumulative energy and optional average consumption |
| Battery health and efficiency | Reference battery capacity, estimated efficiency and optional battery-side energy |
| Parked battery drain | Parked sensor and alert thresholds |
| Cost and electricity tariffs | Electricity prices and tariff periods |
| Units and currency | Display units and currency |

Shared inputs (SOC, odometer, power and battery capacity) appear in only one section. Editing one group preserves all other settings and existing session history.

Valid older telemetry remains visible with its age. A forecast can use the last known SOC and target as an explicitly approximate estimate, but the card only confirms that charging is unnecessary from recent SOC and a recent or locally configured target. Old public telemetry is display-only, never used to generate new curve points, integrate energy or finalize a session.

## Compatibility and data

- Integration domain: `ev_charge_tracker` (kept stable for existing config entries and entity IDs).
- The integration uses Home Assistant's built-in HTTP static-file support and has no additional Python package requirements.
- All telemetry is read from entities selected by the user.
- The optional usable battery capacity is only used for an informational battery-energy estimate; it does not alter charger energy, billing or session finalization.

## Development

The reference test setup uses a Leapmotor C10 and a V2C charger. This is only an example; ChargeTrack remains brand-agnostic.

Run the automated checks with the GitHub Actions validation workflow. It checks Home Assistant compatibility, Python and JavaScript syntax, Lovelace behavior, responsive browser layouts, translations, HACS packaging and regression tests.

## Support, privacy and license

Use **Download diagnostics** from the integration menu to obtain a redacted diagnostic summary; review attachments before reporting. See [Security](../SECURITY.md) and [Contributing](../CONTRIBUTING.md).

The integration code is MIT. Consult the [asset-provenance review](asset-provenance.md) for graphics and fonts; the code license does not by itself establish rights in third-party visual elements. ChargeTrack is independent of Home Assistant and vehicle and charger manufacturers.


### Public charging completion

ChargeTrack records the first observed cessation (zero power or charging OFF) as provisional. A renewed charging observation clears it; a connected or unknown cable never proves completion. If optional vehicle refresh is enabled, the existing interval may request stale charging/cable signals for at most three attempts within 20 minutes of that observation, with the same provider cooldown and backoff. No new polling timer or vehicle control is used. On confirmed disconnection, the session end uses the observed cessation, while consolidation and detection of disconnection are recorded separately. Delayed reports do not extend the charging curve or replace the endpoint SOC with a later driving observation.

### Responsive session review

The card adapts to the width of its dashboard column, not just the browser window. Efficiency metrics and recent-session charts reflow when space is limited. The charge curve uses a common elapsed-minute axis based on real observations; the observed end is marked separately from delayed consolidation. The history shows a compact summary with expandable details and existing ticket editors. Known cost, consolidated cost and known partial cost remain distinct, with the energy-matched sample count for average cost per kWh; different currencies are never added together.

### Battery health and efficiency (0.2.48)

Battery health prioritizes an optional vehicle-reported BMS SoH percentage.
Without it, separate recent comparable sessions with independent net battery
energy measurements from domestic AC charger-energy estimates. The latter
assume the configured charging efficiency and remain low-confidence even with
many samples. Public vehicle-side OTA energy, incomplete/unverified charger
measurements, duplicate sessions, small SOC changes and provisional endpoints
do not establish battery capacity. Legacy records without provenance are
kept separate. The card displays the source, a sensitivity range (SOC reporting
resolution, sample dispersion and, where applicable, the assumed charging
efficiency +/- 10 percentage points limited to 70–100%), sample coverage and a
relative trend when supported. This range is not a statistical confidence
interval, nor proof of irreversible degradation. Direct readings require a
complete independent battery-side energy counter, not a charger-output
counter or SOC-derived value. The BMS source is optional and its last observation
time is retained; no additional device polling is introduced.

Efficiency continues to use the independently measured charger input (or public
ticket) and measured battery energy when available; otherwise it is explicitly
an estimate using nominal capacity and SOC change. The card and historical
statistics distinguish measured/estimated/unspecified legacy results within
each AC/DC category, preserving raw energy, cost, SOC and timestamps.

### Charging forecast and learned power (0.2.48)

Automatic home power learning prefers a complete charger counter divided by
**effective charging time**, not time spent connected or paused. A measured
power average weights actual adjacent observations by elapsed time and ignores
zero-power intervals and gaps. Sensor-only mode uses measured power; manual
mode retains the configured power. The next home charge uses the latest
classified domestic AC or DC type (AC by default), with no learning from public
or unclassified sessions. Historical elapsed-time estimates are not reused as
effective power.

When at least two comparable completed home AC sessions have confirmed SOC
endpoints, their median observed SOC gain per effective hour can inform the
forecast without applying a fixed efficiency assumption again. Public AC can
use a fresh observed SOC rate from the current uninterrupted session. Public DC
forecasting learns compact five-percentage-point SOC bands from real, distinct
SOC and power observations in uninterrupted public sessions, requiring two
independent sessions with compatible evidence per band. It does not forecast
a faster rate than the current observed/estimated pace; uncovered bands use
the explicitly labelled current-rate approximation. Manual home power and
existing fallback behaviour remain available. No extra telemetry requests,
synthetic samples or changes to recorded sessions are needed.

### Analytics, range and parked-drain evidence (0.2.48)

Calendar buckets and chart tooltips follow the Home Assistant timezone,
including local midnight and daylight-saving transitions. Consumption uses
consecutive Recorder energy and odometer differences, with an explicit
vehicle/charger/unspecified source setting in the integration. A charger
counter measures charging input (including losses), not driving consumption.
The existing rolling distance-weighted window is preserved; it breaks on
missing buckets, counter resets and inconsistent Recorder sums. A warm-up
window prevents clipped history from distorting the start of the displayed
period. No additional Recorder queries are introduced.

The existing full-SOC range sensors extrapolate the vehicle's indicated
range, not an independent consumption measurement. They now reject SOC below
5%, avoid combining asynchronous source reports and retain the last coherent
projection with its actual date where available. A separately labelled
indicative reference-capacity range uses the configured vehicle average
consumption, or an explicitly vehicle-side lifetime counter with a coherent
odometer. It does not derive capacity from its own estimated efficiency or SoH.

Energy analytics retain the historical reported total for compatibility,
while exposing distinct complete charger/ticket, legacy-unverified charger,
partial charger, vehicle telemetry, unclassified and missing-data buckets.
The same session contributes only one source to these totals. Matched cost and
energy pairs exclude partial meters, public OTA energy and unknown currencies;
individual legacy costs remain visible without inventing their currency.
For dynamic tariffs, stale power gaps use explicitly estimated time allocation
excluding known pauses. Meter increments wholly within an inactive interval
with no attributable charging time remain unpriced rather than inventing a
tariff. Meter energy and stored historical values are unchanged.

Parked drain retains its last valid estimate and the legacy zero/no-detection
sentinel, but exposes an indicative SOC-resolution bound (one percentage point
over the observed window). Restored gaps and reversals break continuity.
A zero indicates no detectable decline, not a physical zero loss.
