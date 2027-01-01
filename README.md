<div align="center">
  <img src="custom_components/ev_charge_tracker/brand/icon.png" width="100" alt="ChargeTrack icon">
  <h1>ChargeTrack</h1>
  <p><strong>EV Management Platform for Home Assistant</strong></p>
  <p>Made in Spain 🇪🇸 · Built for the worldwide Home Assistant community</p>
  <p><strong>English</strong> · <a href="README.es.md">Español</a></p>
</div>

<!-- ha-marketplace:exclude-start -->
[![Install ChargeTrack in Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jacumal&repository=ha-ev-charge-tracker&category=integration)
[![Validation](https://github.com/jacumal/ha-ev-charge-tracker/actions/workflows/validate.yml/badge.svg)](https://github.com/jacumal/ha-ev-charge-tracker/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/jacumal/ha-ev-charge-tracker)](https://github.com/jacumal/ha-ev-charge-tracker/releases)
<!-- ha-marketplace:exclude-end -->

ChargeTrack combines your EV and charger sensors into one Home Assistant integration and a responsive Lovelace card. Monitor home and public AC/DC charging, review sessions and costs, and understand battery health, efficiency, range and consumption — without tying the platform to a specific manufacturer.

**What it needs:** existing Home Assistant entities for your vehicle and/or charger. ChargeTrack reads your selected telemetry; it does not connect directly to an OEM account, replace a charger integration or control charging. Advanced features are optional and depend on the measurements you actually have.

## Explore the dashboard

| Live charging | History and comparison |
| --- | --- |
| ![Live charging, target, power, energy and cost](docs/screenshots/dashboard-live.jpg) | ![Charging category comparison and session history](docs/screenshots/history-and-comparison.jpg) |

Screenshots show the actual card rendered using synthetic test data; the current card labels are in Spanish. The setup flow and documentation are available in English and Spanish. Numeric formatting follows HA locale.

## Features and how to configure them

| Function | What it shows | Guide |
| --- | --- | --- |
| Live status & target | Connection, state, SOC, target and estimated time | [Live charging](docs/user-guide-en.md#2-live-charging-and-target) |
| Session recording | Home/public and AC/DC, start/end, effective duration | [Sessions](docs/user-guide-en.md#3-session-detection-and-finalization) |
| Energy & cost | Meter or public receipt; tariffs and source coverage | [Energy and cost](docs/user-guide-en.md#4-energy-and-cost) |
| Charging curve | Actual SOC, power and energy observations | [Charging curve](docs/user-guide-en.md#5-charging-curve) |
| Battery health | BMS SoH or qualified capacity estimates | [Battery health](docs/user-guide-en.md#6-battery-health-soh) |
| Charging efficiency | Input vs battery energy, measured or estimated | [Efficiency](docs/user-guide-en.md#7-charging-efficiency) |
| Parked battery drain | Estimation while parked, unplugged and not charging | [Parked drain](docs/user-guide-en.md#8-parked-battery-drain) |
| Range & driving consumption | Independent trend periods and reliable sensor sources | [Range](docs/user-guide-en.md#9-range-and-range-history) · [Consumption](docs/user-guide-en.md#10-consumption-and-mileage) |
| History & analytics | Month/year/all, category comparison, ticket editing | [Analytics](docs/user-guide-en.md#11-history-statistics-and-comparison) |

## Get started

<!-- ha-marketplace:exclude-start -->
1. Open **Settings → Marketplace → Add from link**. Use `https://github.com/jacumal/ha-ev-charge-tracker` as an Integration (or a Custom repository in compatible HACS). ChargeTrack is not yet a default catalog listing.
2. Install the latest compatible release and restart HA if requested.
<!-- ha-marketplace:exclude-end -->
3. Open **Settings → Devices & services → Add integration → ChargeTrack** ([open configuration](https://my.home-assistant.io/redirect/config_flow_start/?domain=ev_charge_tracker)).
4. Name the vehicle and charger, select your sensors, choose session/cumulative energy and a finalization mode.
5. On your dashboard add the **ChargeTrack** card, then select the configured profile. The integration registers Lovelace automatically when the HA frontend is active. For older manual setups the stable JavaScript resource remains `/ev_charge_tracker/ev-charge-tracker-card.js`; avoid registering it twice.

**Minimum tested Home Assistant Core:** 2026.12.2. Existing profiles, entities and history survive ordinary version upgrades; keep a HA backup before updating.

## Documentation

| English | Español |
| --- | --- |
| [Quick start](docs/quick-start-en.md) | [Guía rápida](docs/quick-start-es.md) |
| [Illustrated user guide: all functions and sensor mapping](docs/user-guide-en.md) | [Manual ilustrado: funciones y configuración de sensores](docs/user-guide-es.md) |

- [Technical reference](docs/technical-reference-en.md): detailed algorithms and evidence/coverage rules.
- [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Report a problem](https://github.com/jacumal/ha-ev-charge-tracker/issues/new/choose).
- Support: download the redacted diagnostic summary from the integration menu; review it before posting an issue. Do not share credentials, identifiers or private session records.

ChargeTrack is independent of Home Assistant and vehicle/charger brands. The integration code is MIT; see the [graphic and font provenance review](docs/asset-provenance.md) for asset-specific limitations. A local-first design with no external service required by ChargeTrack itself; your existing telemetry integration may use a cloud provider.
