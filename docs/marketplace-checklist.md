# Marketplace readiness — release checklist

## Repository
- [x] Public GitHub repository; MIT recognized by GitHub; issues enabled; description, README, manifest, integration-local brand icons.
- [ ] Repository topics in GitHub About: home-assistant, hacs, electric-vehicle, ev-charging, energy-management (repository settings, not a source file).
- [ ] Latest release's strict HACS/action validation and hassfest both successful with no ignored checks.
- [ ] Published stable release after passing CI, validated tag/package/version, verified clean Marketplace installation and update.
- [ ] Public distribution rights for graphic/font assets confirmed by maintainer. See [asset review](asset-provenance.md). AI generation and absence of a watermark alone do not establish redistribution permission.
- [ ] Review UX with independent users/vehicles where feasible; automated synthetic scenarios are not third-party hardware certifications.
- [ ] After owner explicitly authorizes: submit the integration to hacs/default in alphabetical order, complete its PR template with honest CI/release links.

Official references: [catalog](https://contributors.home-assistant.io/marketplace/guides/catalog/), [validation](https://contributors.home-assistant.io/marketplace/reference/validation/), [custom integration](https://contributors.home-assistant.io/marketplace/guides/integrations/).

No new code should override another Core integration or require a vendor login. Do not lower HA's supported minimum without testing. Retain the existing domain and stable resource URL.
