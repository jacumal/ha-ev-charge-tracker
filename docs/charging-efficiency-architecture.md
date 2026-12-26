# Charging efficiency architecture

## Scope

ChargeTrack reports three independent efficiency categories:

- `domestic_ac`: domestic AC energy measured at the V2C wallbox output (confirmed by the user as energy delivered to the vehicle).
- `public_ac`: public AC energy measured at the AC charger output or another explicitly identified charger-side point.
- `public_dc`: public DC energy measured at the DC charger output.

Location (`domestic` / `public`), connector type (`ac` / `dc`) and measurement point are separate dimensions. A session must not be assigned to an efficiency category when any required dimension is unknown.

## Energy model

Every eligible session stores:

- `efficiency_category`
- `energy_input_kwh`: energy at the declared input measurement point.
- `energy_input_source_entity` and `energy_input_method`.
- `energy_measurement_point`: controlled value describing the physical meter boundary.
- `battery_energy_kwh`: energy stored in the battery, measured directly when a trustworthy source exists, otherwise estimated from SOC delta and reference capacity.
- `battery_energy_method`, `capacity_reference_kwh`, `soc_start`, `soc_end`.
- `efficiency_pct`, `losses_kwh`, `efficiency_status`, and `measurement_quality`.

The legacy `energy_kwh`, `dc_energy_kwh` and `energy_efficiency` fields remain readable for backwards compatibility. New fields are additive; historical records are not backfilled with invented values.

## Calculation

`battery_energy_kwh = reference_capacity_kwh * (soc_end - soc_start) / 100`

`efficiency_pct = battery_energy_kwh / energy_input_kwh * 100`

`losses_kwh = energy_input_kwh - battery_energy_kwh`

The calculation is withheld when input energy, SOC endpoints, capacity, category or measurement boundary is missing or invalid. A result above 100% is an inconsistency, not a value to clamp. A provisional active-session result is marked `in_progress`; only a consolidated session is `available`.

## Category boundaries

| Category | Input energy | Required measurement boundary |
|---|---|---|
| Domestic AC | V2C cumulative/session counter delta | AC energy delivered by the V2C wallbox to the vehicle (confirmed measurement boundary) |
| Public AC | Validated public charger AC energy counter | AC output of public charger |
| Public DC | Validated public charger DC energy counter | DC output of public charger |

Vehicle-reported power (including the current Leapmotor OTA power stream) must not be assumed to be charger-output energy. It remains available for session telemetry and power analytics, but is explicitly excluded from `energy_input_kwh` and public efficiency until a charger-side meter is configured and its physical boundary is verified. Public AC sessions can therefore be correctly classified as AC while their efficiency remains unavailable; classification alone does not establish a valid input-energy meter. This prevents mixing charger conversion losses with vehicle-side losses.

## Public telemetry quality

Vehicle-side public power integration uses strictly increasing observation timestamps, trapezoidal integration and the existing maximum-gap rule to provide a separate telemetry estimate. It stores covered seconds, elapsed seconds, coverage percentage and gap count. A partial interval is never extrapolated; duplicate or out-of-order reports contribute no energy. This estimate is not a charger-side input meter and must not be used as the denominator for public AC/DC efficiency or public charger cost per kWh. Public efficiency currently requires a validated charger-side energy counter.

## Aggregation

Each category has independent totals. Aggregate efficiency is energy-weighted:

`sum(battery_energy_kwh) / sum(energy_input_kwh) * 100`

Only valid, comparable sessions within the same category are included. Do not combine domestic AC, public AC and public DC into a single headline efficiency.

## Home Assistant and Lovelace

Expose category-specific efficiency, input energy, battery energy, losses, valid-session count and measurement quality. Per-session history must identify category, measurement point, measured/estimated provenance and validation status. The Lovelace surface must distinguish unavailable, provisional, partial and consolidated results.

## Regression gates

- V2C counter reset / session counter behavior and cumulative counter deltas.
- Public AC and DC with complete, partial and discontinuous telemetry.
- Unknown AC/DC classification and unknown measurement point.
- Missing/stale SOC endpoints and capacity, including explicit acceptance of fresh 0% SOC as a valid endpoint.
- SOC resolution and physically inconsistent energy.
- HA restart during active public and domestic sessions, including paused-session restoration.
- Public cable disconnect confirmation with optional AC/DC cable sensors; unknown, unavailable and stale values must fail safe.
- Idempotent finalization and no duplicate energy in history.
- Legacy history compatibility and unchanged charging cost/session lifecycle.
