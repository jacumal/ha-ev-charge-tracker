# Try ChargeTrack / Prueba ChargeTrack

A standalone, interactive preview of the bundled Lovelace card. Home AC, public DC, pause, completed and parked scenarios use fictional sensors and read-only history. Theme and the actual card's graph interactions work. No connection to Home Assistant, a car or a charger is made. The demo wrapper and real card switch between English and Spanish together.

[![Interactive demo screenshot in English](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/marketing/demo-preview.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/marketing/demo-preview.jpg)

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

[![Captura del demo en español](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/marketing/demo-preview-es.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/marketing/demo-preview-es.jpg)

Vista previa interactiva con la tarjeta real y datos ficticios. El idioma de la tarjeta y los controles cambia conjuntamente entre inglés y español. Elige carga doméstica AC, pública DC, pausa, completada o reposo, alterna tema y utiliza las gráficas. Histórico de solo lectura y sin conexión a HA/vehículo/cargador. Para probar, descarga o clona el repositorio y ejecuta el comando anterior en la raíz; abre la dirección local en tu navegador.

El demo puede alojarse en GitHub Pages si el mantenedor lo activa, pero todavía no se ha publicado allí. No se modifica la integración instalada.
