# Graphic and font provenance

This is a distribution review, not a declaration that all shipped assets are cleared. The repository's MIT code license does not establish rights for recognizable third-party visual elements. The maintainer must verify the rights of every included graphic/font before requesting public Marketplace listing.

| Files | Origin / status | Public distribution review |
|---|---|---|
| `brand/{icon,dark_icon,icon@2x,dark_icon@2x}.png`, `frontend/branding-assets/{icon,dark_icon}.svg` | ChargeTrack's own C/lightning design and generated PNGs (see [branding](branding.md)) | Verify creator authorization to distribute the mark and its source under the project license. |
| `frontend/pixel-art/*.gif` | Project-created animated pixel art; current artwork includes recognizable movie-inspired vehicle and character motifs. Ten active states and two unused variants. | **Pending**: confirm an appropriate redistribution basis, or replace with independently designed generic EV/charger imagery before catalog submission. Keep personal customization separate from public defaults. |
| `frontend/pixel-art/chargetrack-turbo.ttf` | Custom ChargeTrack display typeface created for the project. | **Pending**: confirm source glyphs, creation rights and license; do not assume any third-party font or film logo is licensed. |
| `frontend/state-scenes/*.png` | Ten legacy static scene images (light/dark variants). | **Pending**: confirm provenance/licensing or remove from distribution if no longer used. |

The earlier vehicle gallery sourcing notes are historical; the current card uses the local animated state pack. The bundled filename list and state logic are covered by asset regression tests. No external image URL is needed to render the default card.

For any new asset, record the path, creator, source, permission or license including attribution, and date reviewed. Prefer original, generic EV and charging-station artwork with no identifiable movie characters, manufacturer marks, or copied lettering. AI generation alone does not establish redistribution permission. Do not remove historical assets or rewrite releases without a separate maintainer decision.
