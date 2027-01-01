# ChargeTrack — illustrated user guide

[Home](../README.md) · [Español](user-guide-es.md) · [Quick start](quick-start-en.md) · [Technical reference](technical-reference-en.md)

Made in Spain, for the worldwide Home Assistant community. This guide describes version 0.2.50. Every image is a screenshot of the real bundled Lovelace card rendered in a browser with **synthetic test entities** (not a household or manufacturer's account). The screenshots use the actual English card labels. The card and configuration flow support English and Spanish; the card follows the language of Home Assistant and falls back to English for other languages.

## 1. Installation and sensor mapping

Install ChargeTrack as an integration using the [quick start](quick-start-en.md). Create a separate profile for each supported vehicle/charger pairing. Add the bundled card to Lovelace and select the profile. The integration is the authoritative source of input entities: do not re-enter them in YAML on a linked card. Layout, theme, chart periods and presentation remain card settings.

Open **Settings → Devices & services → ChargeTrack → Configure**. The first setup requires the vehicle and charger names, home charging binary sensor and delivered-energy meter, an energy counter type, power mode, price mode and session finalization mode. The table shows the other options. Entity IDs are examples, not required names.

| Input role | Example entity | Unit/state | When required |
| --- | --- | --- | --- |
| Home charging state | `binary_sensor.evse_charging` | on/off (actual transfer) | Initial setup |
| Charger-delivered energy | `sensor.evse_session_energy` | kWh or Wh | Initial setup |
| Home cable | `binary_sensor.evse_connected` | on/off | Recommended; required for reliable public discrimination when tracking home charging |
| Home instantaneous power | `sensor.evse_power` | W or kW | Sensor-only power mode; recommended for a curve |
| Vehicle charging confirmation | `binary_sensor.ev_charging` | on/off | Optional corroboration |
| Vehicle SOC | `sensor.ev_battery` | 0–100 % | Odometer closure; SOC/forecast/health/range/drain |
| SOC target | `sensor.ev_charge_limit` | 0–100 % | Optional, manual target available |
| Odometer | `sensor.ev_odometer` | total km or mi | Odometer closure; consumption history |
| Vehicle public charging | `binary_sensor.ev_public_charging` | on/off | Public tracking if available |
| Vehicle general/AC cable, dedicated DC cable | `binary_sensor.ev_charge_cable`, `binary_sensor.ev_dc_cable` | on/off | At least one configured vehicle cable signal for automatic public disconnect; both recommended for AC/DC |
| Vehicle public SOC/power | `sensor.ev_battery`, `sensor.ev_charge_power` | %, W/kW | Public SOC and power curve; public forecast |
| Public battery voltage/current | `sensor.ev_charge_voltage`, `sensor.ev_charge_current` | V, A (compatible scaled units supported) | Optional alternative to public power |
| Public charger meter | `sensor.public_delivered_energy` | kWh/Wh | Optional; ticket alternative for delivered energy |
| Vehicle range / favorable range | `sensor.ev_range`, `sensor.ev_range_favorable` | km/mi | Optional; range chart and projections |
| Accumulated driving energy | `sensor.ev_driving_energy` | kWh/Wh | Consumption chart with odometer |
| Vehicle average consumption | `sensor.ev_average_consumption` | kWh/100 km | Optional reference trend/range |
| BMS SoH | `sensor.ev_battery_soh` | % | Optional direct source |
| Battery-side energy | `sensor.ev_battery_energy_received` | kWh/Wh | Optional **independent** net battery energy measurement |
| Vehicle parked | `binary_sensor.ev_parked` | on/off | Parked-drain analysis |
| Electricity price | `sensor.electricity_price` | currency/kWh | Sensor price or tariff price mode; manual price available |

A session meter resets for each charge. A cumulative meter increases across charges; ChargeTrack counts the difference rather than the lifetime total. Choose the correct measurement point: home charger, public charger or net battery; do not use the same physical counter for both the input and battery-side measurement. Never map a domestic sensor as public charger telemetry. A binary sensor that is unavailable/unknown is not an OFF confirmation. Different models are supported only if their HA integrations expose suitable data.

## 2. Live charging and target

[![Live charging card with real SOC observations, target bar, power, energy and cost](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dashboard-live.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dashboard-live.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dashboard-live.jpg)

**What it shows:** current battery, autonomy, odometer, cable/charging status, initial SOC, current/final SOC, change in percentage points, target marker, power, session energy, known cost and effective duration. The ten retro visual states are derived from telemetry; a connected cable is not necessarily charging.

**Inputs:** home charging/cable and energy, vehicle SOC; optional target, range, odometer, power sensor and secondary charging confirmation. For public charging use vehicle public SOC, power/voltage/current and cable signals. Configure usable reference capacity for the battery energy and time estimates.

**How it calculates:** increase = current/final SOC − initial SOC, in percentage points. The bar is always 0–100%; its vertical marker is the target, independent of the fill. Time to target uses remaining SOC, usable capacity, power and the relevant efficiency or actual observed SOC rate. Home power can be manual, live sensor or learned from comparable completed home sessions using effective charging time. Public AC uses fresh observed SOC rate when available; DC may learn slowdown at different SOC bands from distinct, comparable sessions. Estimates are not guarantees; stale readings retain their age and cannot falsely confirm target reached.

## 3. Session detection and finalization

**What it shows:** home/public location, AC/DC subtype, transfer start, pause, observed transfer end, and final consolidation. The history keeps sessions after restarts.

**Inputs:** home charging state, delivered-energy meter and preferably home cable; independent public vehicle charging/cable and SOC roles. For the odometer mode, both vehicle SOC and total odometer are required. Dedicated DC cable ON takes precedence; general cable may stay ON during DC. Missing home cable evidence must not be interpreted as a known public location.

**Choose the mode:**
- **By odometer:** the end indication and movement of the vehicle confirm consolidation.
- **By charger:** the charger end condition triggers consolidation (home).
- **Manual:** the session waits until you confirm finalization; available via the profile button.
- Public sessions use vehicle-side end/disconnect evidence, not the home charger signal; delayed reports can keep them paused until confirmed.

Effective time only accumulates during energy transfer; total session time includes pauses and waiting. A slow or provisional initial/final SOC can be resolved using corroborated observations near the physical transfer end. Historical values remain labelled if resolution is impossible. Do not force completion while actually charging.

## 4. Energy and cost

[![Energy and cost by previous charge, with trend lines](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/energy-cost.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/energy-cost.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/energy-cost.jpg)

**Inputs:** charger-side kWh/Wh, session/cumulative mode; manual price, electricity price sensor or tariff periods. Public delivered-energy meter or ticket (optional). Public cost is manually editable after completion.

**How it calculates:** measured charger increments sum to session energy. Home cost = sum of attributable energy increments × applicable price. Define tariff time periods and days, and set a fixed or sensor-based price per period. Pauses and unobserved power gaps are not silently charged at an invented tariff; incomplete cost is marked partial. Units and currency are configurable. Different currencies are not added together.

For public charging, validated charger kWh takes priority, then saved charger receipt; otherwise vehicle telemetry remains separate and can be partial. SOC-derived net battery energy (reference capacity × SOC change / 100) is an estimate, never a second charger-energy total. No double counting, and no reliable charger cost/kWh without a compatible energy basis.

Touch/hover a bar or use the keyboard to see original session value, date and source. Expand the information icon for interpretation.

## 5. Charging curve

[![Charging curve with SOC, power and accumulated energy on a common elapsed-minute axis](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charge-curve.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charge-curve.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charge-curve.jpg)

**Inputs:** vehicle SOC and valid telemetry timestamps, home charger power/energy or public vehicle power/energy observations (voltage × current when compatible). If only some measurements exist, corresponding series remain incomplete.

The horizontal axis is elapsed time, not the number of reports. The series show observed SOC (%), power (kW) and accumulated energy (kWh). Touch, hover or keyboard navigation expose actual samples. Short or bounded gaps may have explicitly marked visual guides; longer data gaps, pauses and restarts are distinguished, not reconstructed as new measurements. The observed end marker is separate from consolidation. Public power integration cannot fill intervals without reliable adjacent samples.

## 6. Battery health (SoH)

[![Battery health estimated SoH, capacity, loss and confidence](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/battery-health.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/battery-health.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/battery-health.jpg)

**Inputs:** optional direct vehicle **BMS SoH** (%). For estimates configure the nominal usable battery capacity (kWh), confirmed initial/final SOC, independent net battery energy or a comparable domestic AC charger-energy measurement with a configured efficiency assumption.

**How it calculates:** BMS-reported SoH takes priority if valid. Otherwise effective capacity is estimated from net battery energy / (SOC increase / 100). With a charger measurement only, net energy is estimated using a configured efficiency assumption (70–100%). SoH = estimated capacity / nominal capacity × 100. Loss = nominal minus estimated capacity, when interpretable. Only qualified comparable sessions contribute; at least three eligible samples are required for an estimate. Sources, sample count, confidence and sensitivity bounds distinguish direct measurement from estimates. Public OTA telemetry, incomplete meters, provisional SOC, tiny SOC changes and duplicate sessions cannot establish capacity. The range shown is a sensitivity range, not a statistical confidence interval or proof of permanent degradation.

## 7. Charging efficiency

[![Public DC efficiency with charger input, battery energy, estimated losses and efficiency](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charging-efficiency.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charging-efficiency.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charging-efficiency.jpg)

**Inputs:** reliable charger-side energy for the relevant session (home charger or public charger meter/ticket). For battery energy, use an independent net battery-side counter when available; otherwise confirmed SOC endpoints and usable reference capacity. Configure the physical boundaries correctly; public vehicle OTA power is not a charger-output meter.

Efficiency = (battery energy / charger-delivered energy) × 100. Loss = delivered energy − battery energy. The card labels measured vs SOC-based estimates; inconsistent or incomplete measurements do not generate a misleading efficiency. Sessions are grouped independently by home AC, home DC, public AC and public DC. Unknown type remains pending; history averages are energy-weighted and do not mix incompatible measurement methods.

## 8. Parked battery drain

[![Parked battery drain estimate in kWh/day, percentage/day and equivalent average power](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/parked-drain.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/parked-drain.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/parked-drain.jpg)

**Inputs:** vehicle parked binary sensor, known unplugged cable, reliable SOC and configured usable battery capacity. The vehicle must not be charging. Configure alert threshold and cooldown if desired.

After at least six hours of reliable parked, disconnected observations, the tracker estimates SOC loss per day; energy/day = (SOC loss per day / 100) × reference capacity. Equivalent average power = kWh/day × 1000 / 24. A retained valid estimate remains visible while collecting a new window; the 24-hour and seven-day windows are labelled. Zero/no detectable drain means no decline above sensor resolution, not true physical zero. Temperature/recalibration may affect SOC; reversals and gaps break continuity.

## 9. Range and range history

[![Range history and independent period selector](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/range-history.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/range-history.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/range-history.jpg)

**Inputs:** vehicle-reported remaining range, actual SOC, optionally favorable-condition/CLTC range. Configure nominal usable capacity and a valid vehicle-side average consumption for the separate consumption-based reference.

The full-SOC projection extrapolates the vehicle's own range: reported range ÷ SOC fraction, rejecting SOC below 5% and incompatible report times. The independent reference range is usable capacity ÷ vehicle consumption × 100 (km for kWh/100 km). It is not a manufacturer guarantee and does not feed estimated SoH back into itself. Home Assistant Recorder statistics provide history; use the 30-day, 3/9-month, 1/2/3-year or all-time selector. Cursor, touch and keyboard inspect dates and actual values in HA's timezone.

## 10. Consumption and mileage

[![Driving consumption chart with distance bars and period buttons](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/consumption-history.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/consumption-history.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/consumption-history.jpg)

**Inputs:** cumulative vehicle **driving** energy (kWh/Wh) and total odometer (km or mi); optionally the vehicle's own average consumption. Enable Recorder statistics for the source entities, and choose the correct consumption energy basis in the integration.

Consumption = 100 × energy difference / distance difference (kWh/100 km). A charging input counter represents energy including charging losses, not driving consumption; it is labelled accordingly. The chart uses consecutive compatible statistics and a rolling distance-weighted window; resets, missing days and inconsistent sums break the series. Time periods are independent from autonomy and shown in HA local time. No driving route or location is required.

## 11. History, statistics and comparison

[![Month, year and all-time summary and trends](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/analytics-periods.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/analytics-periods.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/analytics-periods.jpg)

[![Home and public AC/DC comparison](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/category-comparison.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/category-comparison.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/category-comparison.jpg)

**Inputs:** completed sessions and valid energy/cost records; optional usable capacity, confirmed SOC and validated energy boundaries for efficiency. This section reads tracker-generated history, not a second set of raw sensor mappings.

Select month, year or all retained sessions to compare totals, averages and trends, then filter the unified history by period and type. Coverage distinguishes complete meters/tickets, legacy, partial or vehicle-only telemetry and unavailable energy. Known costs, partial costs and matched valid energy/cost pairs are separate; an average cost per kWh only uses matched pairs in the same currency. Categories with no credible data show a dash.

[![Completed public session with manual location, AC/DC, cost and energy receipt inputs](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/session-editing.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/session-editing.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/session-editing.jpg)

In a completed session, expand **Charge details / Details and edit receipt**. Authorized users can correct the location and AC/DC subtype independently, record actual public cost, and enter the kWh shown on a public receipt. Decimal comma or point is accepted. Blank + save clears the manual entry; it does not delete the session. A valid charger meter takes precedence over ticket energy. Changes keep raw recorded observations intact and update statistics consistently. Read-only users cannot edit the history.

## 12. Display, troubleshooting and privacy

[![Dark mobile appearance of charging category comparison](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dark-mobile-comparison.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dark-mobile-comparison.jpg)

[Open full-size screenshot](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dark-mobile-comparison.jpg)

Choose complete, balanced or compact display, light/dark/auto theme and chart periods in the card settings. The profile remains the single source for sensors. The information icons expand explanations; values appear on touch, hover or keyboard. Missing sources are labelled; adding sensors later unlocks features without needing a new profile.

- **No card?** Reload the browser; ensure the integration is loaded and the correct profile selected. Automatic registration also migrates older UI-managed ChargeTrack resources. If you configured the module manually in YAML, remove that old duplicate once.
- **Incorrect charge type?** Check independent home and vehicle cable signals and the age of reports; correct a completed history entry when necessary.
- **Session paused after unplugging?** Check actual vehicle cable/charging states; allow cloud telemetry to catch up. Optional public telemetry refresh is off by default, bounded to 3–15 minutes and backed off on failures; enable only if the provider supports on-demand updates.
- **No graphs?** Confirm units, historical source availability and Recorder statistics. SOC, power and energy can have different update rates.
- **No SoH/efficiency?** Read the panel's evidence message; verify usable capacity, independently measured energy and SOC quality. No value is preferable to a false precision.
- **Support:** from integration menu, download diagnostics. It contains a privacy-preserving summary of configuration roles, normalized states and counts, not raw sessions or identifiers. Review before sharing. [Open an issue](https://github.com/jacumal/ha-ev-charge-tracker/issues/new/choose).
- **Privacy:** data is stored in HA. ChargeTrack does not require GPS or control your car. Optional refresh requests use existing HA entities only. The underlying vehicle/charger integrations may use their own cloud services.

For deeper algorithm details, see the [technical reference](technical-reference-en.md). This project gives informational estimates, not a battery diagnostic certification or billing instrument.
