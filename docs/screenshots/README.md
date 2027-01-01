# Dashboard screenshots / Capturas del dashboard

All feature illustrations are screenshots of the bundled ChargeTrack card in a real Chromium browser, using a synthetic `Demo EV` profile and fictional sensor readings. They are **not** screenshots from a user's Home Assistant instance. Version 0.2.50 screenshots are generated separately from the actual English and Spanish card renderer in the `en/` and `es/` folders. No text is altered in an image editor.

[English guide](../user-guide-en.md) · [Manual en español](../user-guide-es.md)

To regenerate the feature screenshots at the current repository version:

```sh
npm install --no-save playwright
npx playwright install chromium
CHARGETRACK_SCREENSHOT_LANGUAGE=en node scripts/capture-doc-screenshots.mjs
CHARGETRACK_SCREENSHOT_LANGUAGE=es node scripts/capture-doc-screenshots.mjs
```

Use `CHROMIUM_EXECUTABLE_PATH` when a compatible Chromium binary is already installed. No real HA credentials, device IDs or network connections to a household are needed. The script runs only a local fixture server and loads the repository's own card/assets. The two older overview screenshots were captured from the visual regression fixtures in v0.2.49.
