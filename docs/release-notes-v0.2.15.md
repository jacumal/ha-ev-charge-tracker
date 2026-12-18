# ChargeTrack v0.2.15 release notes

## Home Assistant 2026.12 compatibility and profile configuration

- Fix the profile options flow for current Home Assistant entity-selector serialization.
- Allow optional entity selectors to be cleared reliably, persisting explicit empty selections.
- Preserve optional sensor assignments when saving a partial profile update.
- Add regression coverage for clearing optional entities and retaining omitted sensor selections.
- Synchronize the integration manifest, Lovelace card, README and version assertion at v0.2.15.

## Validation

- Home Assistant Core 2026.12.2 compatibility checks.
- Python compilation and unit tests.
- Lovelace JavaScript syntax and behavior tests.
- Chromium responsive layout tests.
- HACS and hassfest validation.
