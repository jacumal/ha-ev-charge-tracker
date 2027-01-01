<div align="center">

<img src="https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/main/custom_components/ev_charge_tracker/brand/icon.png" width="180" alt="ChargeTrack">

# ChargeTrack

**EV Management Platform for Home Assistant**

Made in Spain 🇪🇸 · Built for the worldwide Home Assistant community

**English** · [Español](README.es.md)

<!-- ha-marketplace:exclude-start -->
[![Install ChargeTrack](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jacumal&repository=ha-ev-charge-tracker&category=integration)
[![Validation](https://github.com/jacumal/ha-ev-charge-tracker/actions/workflows/validate.yml/badge.svg)](https://github.com/jacumal/ha-ev-charge-tracker/actions/workflows/validate.yml)
[![Latest release](https://img.shields.io/github/v/release/jacumal/ha-ev-charge-tracker?style=flat-square&label=release)](https://github.com/jacumal/ha-ev-charge-tracker/releases)
[![License](https://img.shields.io/github/license/jacumal/ha-ev-charge-tracker?style=flat-square)](LICENSE)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-Custom%20Integration-41BDF5?style=flat-square&logo=home-assistant&logoColor=white)](https://www.home-assistant.io/)
<!-- ha-marketplace:exclude-end -->

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=000000)](https://www.buymeacoffee.com/jacumal)

</div>

---

[![ChargeTrack — Know every charge](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/marketing/hero-en.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/marketing/hero-en.jpg)

[Install](#get-started) · [Explore dashboard](#explore-chargetrack) · [Try the local interactive demo](demo/README.md) · [User guide](docs/user-guide-en.md)

## Know every charge.

**ChargeTrack is your EV charging command center for Home Assistant.** Bring your electric vehicle and charger telemetry into one dashboard, to understand energy, real charging cost, range and battery trends — at home and on the road.

- ⚡ **Every charge, one view:** home and public AC/DC, charging curves, sessions, pauses, targets and effective duration.
- 💡 **Understand your data, not just totals:** per-charge cost, tariffs, efficiency, trends and estimates that distinguish measurements from uncertainty.
- 🔌 **Brand-independent:** map the entities you already have in Home Assistant. No new account or ChargeTrack subscription.
- 🏠 **Local-first:** ChargeTrack records stay in HA; it does not send charging commands to your car or require GPS.
- 🌍 **Built for the global community:** map sensors by role, choose units/currency, and use the card, setup and documentation in English or Spanish.

**One installation. Two components.** The integration and Lovelace card are bundled together. Compatibility and advanced features depend on the telemetry available from your vehicle/charger integrations.

> **Try before installing:** [local interactive demo](demo/README.md). Explore the actual dashboard with a fictional EV, five charging scenarios and light/dark themes. No HA account or charging commands. A public GitHub Pages demo has not yet been activated.

## Explore ChargeTrack

**One installation. Two components.** The integration and Lovelace card are bundled together. Every screenshot in this tour opens at full size; expand “Show sensors, calculation and configuration” for details.

[🔋 Live charging](#1-live-charging) · [⚡ Charging curve](#2-charging-curve) · [💶 Energy and cost](#3-energy-and-cost) · [🩺 Battery health](#4-battery-health) · [📊 Charging efficiency](#5-charging-efficiency) · [🌙 Parked battery drain](#6-parked-battery-drain) · [🛣️ Range and consumption](#7-range-and-consumption) · [📈 Session history and analytics](#8-session-history-and-analytics) · [📱 Designed for every screen](#9-designed-for-every-screen)

[Installation](#get-started) · [Full user guide](docs/user-guide-en.md)

Screenshots are rendered from the actual card using fictional test data, not a customer's home. The card, setup flow and documentation are available in English and Spanish. The card follows Home Assistant's language; other languages fall back to English.

### 1. Live charging

🔋 One glance: battery, range, odometer, cable, charging power, energy, cost, effective time and a target marker on the absolute 0–100% bar.

[![Live session and target](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dashboard-live.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dashboard-live.jpg)

*Live session and target · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dashboard-live.jpg)*

<details>
<summary><strong>Show sensors, calculation and configuration</strong></summary>

Choose the home charge state and energy meter, vehicle SOC, optional target and power. Configure usable battery capacity for estimates. The charging state comes from telemetry; a connected cable is not necessarily charging.

[Detailed guide to this feature](docs/user-guide-en.md#2-live-charging-and-target) · [Session detection and finalization](docs/user-guide-en.md#3-session-detection-and-finalization)

</details>

[↑ Back to dashboard tour](#explore-chargetrack)

---

### 2. Charging curve

⚡ Track actual battery, power and delivered energy over elapsed time. Inspect each observation by touch, cursor or keyboard; gaps in telemetry remain visible.

[![SOC, power and energy curve](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charge-curve.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charge-curve.jpg)

*SOC, power and energy curve · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charge-curve.jpg)*

<details>
<summary><strong>Show sensors, calculation and configuration</strong></summary>

Use SOC and home charger power/energy, or independent vehicle public telemetry. Missing data are not reconstructed as new measurements; public vehicle energy is not a charger-output meter.

[Detailed guide to this feature](docs/user-guide-en.md#5-charging-curve)

</details>

[↑ Back to dashboard tour](#explore-chargetrack)

---

### 3. Energy and cost

💶 See the energy and price of each charge at home and in public, with useful trend lines, source coverage and known versus partial cost.

[![Energy and cost by session](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/energy-cost.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/energy-cost.jpg)

*Energy and cost by session · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/energy-cost.jpg)*

<details>
<summary><strong>Show sensors, calculation and configuration</strong></summary>

Map the charger energy counter and set a manual price, sensor price or tariff periods. Public energy and costs can be entered from a receipt after consolidation; the original measurements are retained.

[Detailed guide to this feature](docs/user-guide-en.md#4-energy-and-cost)

</details>

[↑ Back to dashboard tour](#explore-chargetrack)

---

### 4. Battery health

🩺 See BMS-reported SoH when available, or a qualified capacity estimate from comparable sessions. Confidence and sensitivity are shown rather than treating an estimate as a diagnosis.

[![Battery health, estimated capacity and confidence](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/battery-health.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/battery-health.jpg)

*Battery health, estimated capacity and confidence · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/battery-health.jpg)*

<details>
<summary><strong>Show sensors, calculation and configuration</strong></summary>

Optional BMS SoH sensor; alternatively usable reference capacity, confirmed SOC endpoints, and independent battery energy or a comparable domestic AC meter with configured efficiency. At least three eligible samples for an estimate.

[Detailed guide to this feature](docs/user-guide-en.md#6-battery-health-soh)

</details>

[↑ Back to dashboard tour](#explore-chargetrack)

---

### 5. Charging efficiency

📊 Compare charger-delivered energy with energy stored in the battery, distinguishing measured from estimated and home/public AC/DC.

[![Input, battery energy, losses and efficiency](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charging-efficiency.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charging-efficiency.jpg)

*Input, battery energy, losses and efficiency · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/charging-efficiency.jpg)*

<details>
<summary><strong>Show sensors, calculation and configuration</strong></summary>

A verified charger meter or saved public ticket is the input. Battery-side counter is optional; use confirmed SOC and usable capacity for a labelled estimate. Incompatible or partial data produce no misleading percentage.

[Detailed guide to this feature](docs/user-guide-en.md#7-charging-efficiency)

</details>

[↑ Back to dashboard tour](#explore-chargetrack)

---

### 6. Parked battery drain

🌙 Find out whether battery level changes while the vehicle is parked and unplugged. Read daily kWh, percentage and equivalent power.

[![Parked drain estimate](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/parked-drain.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/parked-drain.jpg)

*Parked drain estimate · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/parked-drain.jpg)*

<details>
<summary><strong>Show sensors, calculation and configuration</strong></summary>

Parked binary sensor, known unplugged state, SOC and usable reference capacity. Collect at least six reliable hours. No detectable loss is a sensor-resolution statement, not guaranteed zero consumption.

[Detailed guide to this feature](docs/user-guide-en.md#8-parked-battery-drain)

</details>

[↑ Back to dashboard tour](#explore-chargetrack)

---

### 7. Range and consumption

🛣️ Explore how indicated range and real driving consumption evolve, with independent 30-day to all-time views. Tap a point to check its date and value.

[![Range history with period selector](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/range-history.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/range-history.jpg)

*Range history with period selector · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/range-history.jpg)*

[![Driving consumption and distance](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/consumption-history.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/consumption-history.jpg)

*Driving consumption and distance · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/consumption-history.jpg)*

<details>
<summary><strong>Show sensors, calculation and configuration</strong></summary>

Vehicle-reported range and SOC for the range series; accumulated driving energy and odometer for consumption. Recorder statistics must be available. Charging input is not driving consumption.

[Detailed guide to this feature](docs/user-guide-en.md#9-range-and-range-history) · [Consumption and mileage](docs/user-guide-en.md#10-consumption-and-mileage)

</details>

[↑ Back to dashboard tour](#explore-chargetrack)

---

### 8. Session history and analytics

📈 Analyze month, year and all-time data, compare four charging categories, filter past sessions and edit a public receipt when authorized.

[![Month, year and all-time analytics](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/analytics-periods.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/analytics-periods.jpg)

*Month, year and all-time analytics · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/analytics-periods.jpg)*

[![Home and public AC/DC comparison](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/category-comparison.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/category-comparison.jpg)

*Home and public AC/DC comparison · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/category-comparison.jpg)*

[![Expandable session and receipt editor](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/session-editing.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/session-editing.jpg)

*Expandable session and receipt editor · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/session-editing.jpg)*

<details>
<summary><strong>Show sensors, calculation and configuration</strong></summary>

The history is generated by ChargeTrack from completed sessions. Costs and energy are matched without double counting; the user may correct location, AC/DC, public receipt and price. Read-only users cannot edit.

[Detailed guide to this feature](docs/user-guide-en.md#11-history-statistics-and-comparison)

</details>

[↑ Back to dashboard tour](#explore-chargetrack)

---

### 9. Designed for every screen

📱 Light, dark and automatic theme; compact, balanced and complete views. Information icons and interactive charts keep essential data visible without clutter.

[![Dark mobile dashboard](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dark-mobile-comparison.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dark-mobile-comparison.jpg)

*Dark mobile dashboard · [Open full-size image](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/en/dark-mobile-comparison.jpg)*

<details>
<summary><strong>Show sensors, calculation and configuration</strong></summary>

Add the bundled card to Lovelace and choose the existing profile. Theme, layout and chart periods are configurable on the card; sensor mappings belong to the integration.

[Detailed guide to this feature](docs/user-guide-en.md#12-display-troubleshooting-and-privacy)

</details>

[↑ Back to dashboard tour](#explore-chargetrack)

---

## Get started

<!-- ha-marketplace:exclude-start -->
1. Open **Settings → Marketplace → Add from link**. Use `https://github.com/jacumal/ha-ev-charge-tracker` as an Integration (or a Custom repository in compatible HACS). ChargeTrack is not yet a default catalog listing.
2. Install the latest compatible release and restart HA if requested.
<!-- ha-marketplace:exclude-end -->
3. Open **Settings → Devices & services → Add integration → ChargeTrack** ([open configuration](https://my.home-assistant.io/redirect/config_flow_start/?domain=ev_charge_tracker)).
4. Name the vehicle and charger, select your sensors, choose session/cumulative energy and a finalization mode.
5. On your dashboard add the **ChargeTrack** card, then select the configured profile. The integration registers the current Lovelace release automatically and updates existing UI-managed ChargeTrack resources. No manual version changes are required; restart HA after an update when requested and refresh the browser.

**Minimum tested Home Assistant Core:** 2026.12.2. Existing profiles, entities and history survive ordinary version upgrades; keep a HA backup before updating.

## ❓ Frequently asked questions

<details>
<summary><strong>Do I need to install a separate Lovelace card?</strong></summary>

No. The card is included and registers and updates automatically when the frontend is active. Add it from the card selector and select your profile. See the quick start if you previously configured a Lovelace resource in YAML.

</details>
<details>
<summary><strong>Does it work with any vehicle and charger?</strong></summary>

The project is brand-independent, but requires compatible HA entities. Map available sensors by function; advanced panels can remain without data when evidence is unavailable.

</details>
<details>
<summary><strong>Why does a public session remain paused?</strong></summary>

Slow vehicle telemetry or an unconfirmed cable can delay completion. Missing information is not treated as a confirmed disconnection. Check the age of the vehicle's reports.

</details>
<details>
<summary><strong>Are SoH and efficiency real measurements?</strong></summary>

It depends on the source. Direct BMS SoH or independent energy readings are identified as measured; SOC-derived estimates are labelled with limitations.

</details>
<details>
<summary><strong>Where is my data stored?</strong></summary>

In Home Assistant. ChargeTrack itself requires no external account or GPS and does not send start/stop charging commands. Your existing telemetry integrations may use their own cloud services.

</details>

## Documentation

| English | Español |
| --- | --- |
| [Quick start](docs/quick-start-en.md) | [Guía rápida](docs/quick-start-es.md) |
| [Illustrated user guide: all functions and sensor mapping](docs/user-guide-en.md) | [Manual ilustrado: funciones y configuración de sensores](docs/user-guide-es.md) |

- [Technical reference](docs/technical-reference-en.md): detailed algorithms and evidence/coverage rules.
- [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Report a problem](https://github.com/jacumal/ha-ev-charge-tracker/issues/new/choose).
- Support: download the redacted diagnostic summary from the integration menu; review it before posting an issue. Do not share credentials, identifiers or private session records.

ChargeTrack is independent of Home Assistant and vehicle/charger brands. The integration code is MIT; see the [graphic and font provenance review](docs/asset-provenance.md) for asset-specific limitations. A local-first design with no external service required by ChargeTrack itself; your existing telemetry integration may use a cloud provider.\n\n## 🤝 Community

Using ChargeTrack with another EV or charger? Share your experience, feature ideas or issues on [GitHub Issues](https://github.com/jacumal/ha-ev-charge-tracker/issues). Help others by describing integration and entity types, without posting private IDs or personal data. [Contribution guide](CONTRIBUTING.md). If ChargeTrack helps, a GitHub star makes it easier for others to discover.

## ☕ Support the project\n\nIf ChargeTrack helps you, you can buy me a coffee to support maintenance, documentation and new features. Support is entirely optional.\n\n[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Support%20the%20project-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=000000)](https://www.buymeacoffee.com/jacumal)\n