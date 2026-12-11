Animated GIF illustrations used by the Lovelace card for its visual connection and charging states:

- `Cable_desconectado.png` — cable disconnected (static, no alert animation).
- `coche_carga_fondo_transparente.gif` — actively charging (transparent background).
- `cargador_esperando_ochentero.gif` — cable connected and ready / pending finalization.
- `carga_completa_ochentera.gif` — charging session completed.
- `cargador_error_ochentero.gif` — error or inconsistent connection state.
- `idle.gif` — configured, available, but not charging and no cable connected.
- `unavailable.gif` — connection or sensor state unavailable.
- `not_configured.gif` — required sensors are not configured.

The card maps `connected` and `pending_finalization` to the pending animation. The legacy `cargador_cargando_ochentero.gif` has been superseded by `coche_carga_fondo_transparente.gif`.
