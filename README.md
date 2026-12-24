# ChargeTrack

**EV Management Platform for Home Assistant**

ChargeTrack centralizes EV charging sessions, energy, battery state of charge (SOC), mileage, costs, tariffs and history. It works with Home Assistant entities and is independent of vehicle and charger brands.

**Current release:** 0.2.25.

## Features

- Map your own Home Assistant sensors for vehicle, charger, energy, power, SOC, range and odometer.
- Track charging sessions, energy, costs, tariff periods and historical records.\n- Analyze charging curves across state of charge (SOC), charging power and delivered energy.\n- Estimate charging speed in SOC percentage points per hour and added driving range per hour.\n- Monitor vampire drain during parked periods and distinguish standby consumption from charging activity.\n- Compare AC input energy with estimated or measured DC battery energy to assess charging efficiency.\n- Review monthly and yearly charging analytics, including energy, cost and session summaries.
- Recover active or pending sessions after a Home Assistant restart.
- Configure manual, sensor-based and time-of-use electricity prices.
- Use the bundled Lovelace card with responsive layouts and light/dark themes.
- Keep data local to Home Assistant; no cloud account or external image service is required.

## Installation

1. Install **ChargeTrack** from HACS as an integration.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration** and select ChargeTrack.
4. Configure the entities that provide your vehicle and charger data.
5. Add the Lovelace card as a JavaScript Module resource:

```text
/ev_charge_tracker/ev-charge-tracker-card.js
```

Add this resource once in Home Assistant. The integration serves the card JavaScript without long-lived cache headers, so future integration updates do not require changing the resource URL or incrementing a version query in Lovelace.

## Compatibility and data

- Integration domain: `ev_charge_tracker` (kept stable for existing config entries and entity IDs).
- The integration uses Home Assistant's built-in HTTP static-file support and has no additional Python package requirements.
- All telemetry is read from entities selected by the user.
- The optional usable battery capacity is only used for an informational battery-energy estimate; it does not alter charger energy, billing or session finalization.

## Development

The reference test setup uses a Leapmotor C10 and a V2C charger. This is only an example; ChargeTrack remains brand-agnostic.

Run the automated checks with the GitHub Actions validation workflow. It checks Home Assistant compatibility, Python and JavaScript syntax, Lovelace behavior, responsive browser layouts, translations, HACS packaging and regression tests.

## License

MIT.
