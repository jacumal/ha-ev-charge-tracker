# Changelog

## 0.2.52 — Automatic Lovelace resource updates

- Serve and register the bundled card at a unique release-versioned path, preventing outdated JavaScript from being reused by browsers or reverse proxies.
- Migrate only existing UI-managed ChargeTrack JavaScript resources automatically to the matching release path, preserving resource IDs and all other resources.
- Keep the original URL available for compatibility. YAML-managed resources are never modified. The charging engine, profiles and stored history remain unchanged.

## 0.2.51 — Complete dynamic localization

- Complete English translations for charging forecasts, stale telemetry, session diagnostics, recovery, tariff errors and missing chart data.
- Preserve Spanish labels, user values, entity IDs and charging/accounting behavior.
- Regression checks for dynamic messages and language fallback across charging states.

## 0.2.50 — Bilingual Lovelace experience

- English/Spanish card and editor display based on Home Assistant language, keeping all entities and commands unchanged.
- Language-specific dashboard screenshots and interactive demo.
- Global project showcase, local-first and brand-independent positioning.

## 0.2.49 — Marketplace readiness

- Native Home Assistant Marketplace install/setup links and a guided card setup; automatic registration when the frontend is loaded, without duplicating existing Lovelace resources.
- Entity-permission filtering and profile-specific authorization for edits to charging history and ticket values.
- Shareable diagnostics using only allow-listed statuses, counts and configuration-presence flags.
- Public support, security and contribution guidance, improved onboarding, recurring compatibility checks and strict Marketplace validation.
- Existing integrations, profile IDs, historical sessions, charging calculations and state semantics preserved.

## 0.2.48 — Evidence-aware analytics

Battery SoH and charging efficiency distinguish measurement and estimation; forecast power uses effective transfer time and comparable observed AC/DC data; analytics align Home Assistant calendar boundaries and separate complete/partial energy, costs and telemetry. Historical readings remain unchanged.

## 0.2.47

Confirm final domestic SOC against physical transfer completion instead of delayed unplug/consolidation.

## Earlier releases

See the [published release history](https://github.com/jacumal/ha-ev-charge-tracker/releases).
