# ChargeTrack

**EV Management Platform for Home Assistant.**

ChargeTrack brings your electric vehicle's charging sessions, energy, battery state of charge (SOC), mileage, costs, tariffs and history together in one platform. It is designed to work with existing Home Assistant entities, independently of vehicle and charger brands.

**Project status:** Beta 18 is being rebuilt from the exact published Beta 13 release. The functional changes are under review, and the dashboard is moving to a simpler presentation based on bundled vehicle renders and small animated GIFs for connection and charging states. No beta is considered safe to install until CI, regression tests and Home Assistant compatibility checks pass.

## ChargeTrack identity

- Product name: **ChargeTrack**.
- Tagline: **EV Management Platform**.
- Visual identity: minimalist open circular arc and lightning bolt.
- Brand colors: Apple-inspired blue, green, white and neutral grays.
- Dark and light Home Assistant icon variants are included in `custom_components/ev_charge_tracker/brand/`; auxiliary logo artwork is stored in `custom_components/ev_charge_tracker/frontend/branding-assets/`.
- The internal Home Assistant domain remains `ev_charge_tracker` to preserve existing installations, config entries, entity IDs and stored history.

## Design principles

- Brand-agnostic: no hard-coded vehicle, charger, integration or entity IDs.
- User-mapped sensors: select Home Assistant entities by semantic role.
- Explicit units: validate and normalize compatible units; never guess silently.
- Reliable sessions: handle unavailable entities, stale readings, counter resets and Home Assistant restarts.
- Persistent history: completed sessions remain available if source entities are renamed or removed.
- Multi-vehicle and multi-charger support.

## Documentation

- [Brand identity and assets](docs/branding.md)
- [Functional specification and sensor contract](docs/functional-specification.md)
- [Lovelace dashboard design](docs/dashboard-design.md)
- [Implementation roadmap and status](docs/roadmap.md)
- [Beta validation checklist](docs/beta-checklist.md)
- [Vehicle image sourcing and licensing](docs/vehicle-image-sourcing.md)
- [Beta 6 plan](docs/beta-6-plan.md)

## Vehicle gallery and dashboard

Add the Lovelace resource as a **JavaScript Module**:

```text
/ev_charge_tracker/ev-charge-tracker-card.js?v=0.1.0-beta.18
```

The version query is a cache-busting value; update it when installing a newer beta so the browser requests the new card file.

- The selector lists only vehicles with a bundled render, plus **Vehículo genérico**.
- Vehicle renders are fixed local assets; state indicators use bundled GIFs for disconnected, connected, charging, completed, error and unavailable.
- Personal image upload, external image search and charge-port position editing are not part of the Beta 18 interface.
- The dashboard retains battery, range, odometer, charging state, latest session, cost and history.
- The static vehicle and GIF assets are served locally by Home Assistant; no third-party image service is needed.

## Development

The first reference setup is a Leapmotor C10 with a V2C charger. It is a test environment only; the core design remains generic. The internal integration domain and Lovelace element type intentionally remain stable across the rebrand.

## License

MIT.
