# ChargeTrack identity and launch assets

These original layouts use the current integration logo and screenshots of the bundled Lovelace card with fictional readings in the matching English or Spanish language. They are documentation assets, not a new battery/vehicle illustration set, and do not change the integrated retro art.

- [English hero](hero-en.jpg)
- [Spanish hero](hero-es.jpg)
- [Interactive demo screenshot (English)](demo-preview.jpg)
- [Captura demo en español](demo-preview-es.jpg)
- [Try the local interactive demo](../../demo/README.md)

Regenerate the hero images with `node scripts/render-marketing-banner.mjs` (Inkscape and ImageMagick). The test suite can capture the interactive demo preview with `CAPTURE_DEMO_PREVIEW=1 node --test tests/demo_preview.mjs` after installing Playwright and Chromium.

The English hero also works as a repository social-preview candidate. Set it in GitHub **Settings → General → Social preview** if desired. Keep release, license and support links visible, and describe Marketplace status accurately: public catalog listing is not implied by a release or green CI.

## Positioning

**Know every charge.** Independent EV charging dashboard for Home Assistant: home and public AC/DC, energy, costs, efficiency, battery health, range and consumption from the user's existing sensors.

**Conoce cada recarga.** Dashboard independiente de cargas para Home Assistant: doméstica y pública AC/DC, energía, costes, eficiencia, salud de batería, autonomía y consumo con los sensores del usuario.

A public interactive website can use the static demo under `demo/` after GitHub Pages is enabled. No public deployment is configured by these documentation assets. Review graphics/fonts distribution rights before hosting.
