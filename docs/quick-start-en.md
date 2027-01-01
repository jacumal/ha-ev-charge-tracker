# Quick start

[Home](../README.md) · [Español](quick-start-es.md) · [Illustrated user guide](user-guide-en.md)

ChargeTrack reads entities provided by other Home Assistant integrations. It is not a driver for your EV or charger and does not start or stop charging.

## Install

1. Open Settings → Marketplace, choose Add from link, and paste https://github.com/jacumal/ha-ev-charge-tracker (category: Integration). On older compatible HACS installations, use Custom repositories. The current supported Core minimum is 2026.12.2.
2. Add ChargeTrack in Settings → Devices & services → Add integration. Restart HA if requested after update.
3. Choose a vehicle and charger profile and its sensors. Add the ChargeTrack card in your dashboard and select that profile. The integration registers the current release automatically when the frontend is enabled, and migrates older UI-managed ChargeTrack resources without deleting or adding entries. Restart HA when prompted after updating and refresh your browser; no manual version change is needed. If you previously added the resource in YAML, remove that legacy ChargeTrack entry once to avoid a cached duplicate; ChargeTrack never edits YAML.

## Map sensors by meaning

These are **examples**, not actual or required entity IDs.

| Use | Typical entity and unit | Required? |
| --- | --- | --- |
| Domestic charging | Binary sensor indicating actual transfer, on/off | Yes |
| Domestic delivered energy | Charger session or lifetime meter, kWh/Wh | Yes |
| Cable connected | Binary sensor, on/off | Recommended; needed for public classification |
| Instantaneous charger power | W/kW | Recommended |
| Vehicle battery SOC and target | %, 0–100 | SOC required for odometer mode; target optional |
| Odometer | Total km or mi | Odometer mode only |
| Public transfer and cables | Vehicle charge and AC/DC cable signals | Public tracking only |
| Public vehicle power and SOC | kW/W and % | Public live curve and forecast |
| Public charger-delivered energy | Independent charger kWh or ticket after completion | Public efficiency and €/kWh |
| Optional consumption / battery health | Driving-energy counter, range, BMS SoH, battery-side energy | Optional |

Choose the finalization mode: **By odometer** waits for physical end and movement, **By charger** uses the charger end condition, **Manual** requires confirmation. Select **Session counter** if your charger resets for each charge or **Cumulative counter** if it never does. Missing or older valid reports are distinguished from confirmed active charging.

Configure public tracking, tariffs, battery and range analytics from the integration options. Select the actual measurement source, not a sensor merely named similarly. For consumption, distinguish vehicle driving energy from charger input. Never substitute home-charger power for a public charge.

## What results mean

- Power and energy use available measurements; public vehicle telemetry can be partial.
- Ticket energy and public cost can be entered in consolidated session details by a user authorized to edit that profile's history.
- Efficiency based on SOC and capacity is an estimate; SoH needs independent comparable samples or an optional actual BMS SoH sensor. No detectable parked drain is not a guarantee of zero consumption.
- Estimates and coverage are labelled. Historical sessions remain unchanged when you change options.

## Troubleshooting

If a session stays paused after a public charge, inspect the vehicle cable/charging sensor timestamps. Slow cloud telemetry can delay confirmation. Do not force a close while the car is still charging. If the card is blank or stale, reload the dashboard, confirm the integration is loaded, choose the correct profile, and check its configured sensor units. For support use the integration menu → Download diagnostics, review the shareable summary and open a GitHub issue. Do not share private credentials, exact session records or identifying screenshots.
