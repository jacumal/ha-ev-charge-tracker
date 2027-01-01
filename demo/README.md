# Try ChargeTrack / Prueba ChargeTrack

A standalone, interactive preview of the bundled Lovelace card. Home AC, public DC, pause, completed and parked scenarios use fictional sensors and read-only history. Theme and the actual card's graph interactions work. No connection to Home Assistant, a car or a charger is made. The demo wrapper supports English/Spanish; the card itself currently has Spanish labels.

[![Interactive demo screenshot](../docs/marketing/demo-preview.jpg)](../docs/marketing/demo-preview.jpg)

## Run locally

Download or clone this repository. Open a terminal in its root and run:

```sh
python3 -m http.server 8000 --bind 127.0.0.1
```

Open [http://127.0.0.1:8000/demo/](http://127.0.0.1:8000/demo/) in your browser. Stop the local server with Ctrl+C. No additional libraries or credentials are required.

## Public demo (optional)

This static demo is designed to work if the maintainer enables GitHub Pages for the repository root. Deployment is not automatic, and no Pages site is claimed to be live yet. The shipped integration is unchanged. For public hosting, the maintainer should verify distribution rights for the included graphics and fonts before activation.

---

## Español

Vista previa interactiva con la tarjeta real y datos ficticios. Elige carga doméstica AC, pública DC, pausa, completada o reposo, alterna tema y utiliza las gráficas. Histórico de solo lectura y sin conexión a HA/vehículo/cargador. Para probar, descarga o clona el repositorio y ejecuta el comando anterior en la raíz; abre la dirección local en tu navegador.

El demo puede alojarse en GitHub Pages si el mantenedor lo activa, pero todavía no se ha publicado allí. No se modifica la integración instalada.
