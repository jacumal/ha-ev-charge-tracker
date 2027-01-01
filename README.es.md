<div align="center">
  <img src="custom_components/ev_charge_tracker/brand/icon.png" width="100" alt="Icono de ChargeTrack">
  <h1>ChargeTrack</h1>
  <p><strong>Plataforma de gestión de vehículos eléctricos para Home Assistant</strong></p>
  <p>Desarrollado en España 🇪🇸 · Para toda la comunidad de Home Assistant</p>
  <p><a href="README.md">English</a> · <strong>Español</strong></p>
</div>

<!-- ha-marketplace:exclude-start -->
[![Instalar ChargeTrack en Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jacumal&repository=ha-ev-charge-tracker&category=integration)
[![Validación](https://github.com/jacumal/ha-ev-charge-tracker/actions/workflows/validate.yml/badge.svg)](https://github.com/jacumal/ha-ev-charge-tracker/actions/workflows/validate.yml)
[![Versión](https://img.shields.io/github/v/release/jacumal/ha-ev-charge-tracker)](https://github.com/jacumal/ha-ev-charge-tracker/releases)
<!-- ha-marketplace:exclude-end -->

ChargeTrack combina los sensores de tu vehículo eléctrico y cargador en una integración de Home Assistant y una tarjeta Lovelace adaptable. Monitoriza cargas domésticas y públicas AC/DC, consulta sesiones y costes y analiza salud de batería, eficiencia, autonomía y consumo, sin depender de un fabricante concreto.

**Qué necesita:** entidades de Home Assistant de tu vehículo y/o cargador. ChargeTrack lee los sensores seleccionados; no se conecta directamente a cuentas de fabricantes, no sustituye la integración del cargador ni controla la carga. Las funciones avanzadas son opcionales y dependen de las mediciones disponibles.

## Explora la tarjeta

| Carga en directo | Histórico y comparativa |
| --- | --- |
| ![Carga en directo, objetivo, potencia, energía y coste](docs/screenshots/dashboard-live.jpg) | ![Comparativa de categorías e histórico de cargas](docs/screenshots/history-and-comparison.jpg) |

Capturas de la tarjeta real con datos sintéticos del entorno de pruebas. Los menús de configuración y la documentación están disponibles en español e inglés.

## Funciones y cómo configurarlas

| Función | Qué muestra | Manual |
| --- | --- | --- |
| Estado y objetivo | Conexión, estado, SOC, objetivo y tiempo estimado | [Carga en directo](docs/user-guide-es.md#2-carga-en-directo-y-objetivo) |
| Registro de sesiones | Doméstica/pública y AC/DC, inicio/fin, duración efectiva | [Sesiones](docs/user-guide-es.md#3-detección-y-consolidación-de-sesiones) |
| Energía y coste | Contador o ticket, tarifas y cobertura de fuentes | [Energía y coste](docs/user-guide-es.md#4-energía-y-coste) |
| Curva de carga | Observaciones reales de SOC, potencia y energía | [Curva de carga](docs/user-guide-es.md#5-curva-de-carga) |
| Salud de batería | SoH del BMS o estimaciones de capacidad cualificadas | [Salud de batería](docs/user-guide-es.md#6-salud-de-batería-soh) |
| Eficiencia de carga | Energía de entrada frente a batería, medida o estimada | [Eficiencia](docs/user-guide-es.md#7-eficiencia-de-carga) |
| Consumo en reposo | Estimación con vehículo aparcado, desconectado y sin cargar | [Consumo en reposo](docs/user-guide-es.md#8-consumo-de-batería-en-reposo) |
| Autonomía y consumo | Periodos independientes y fuentes fiables | [Autonomía](docs/user-guide-es.md#9-autonomía-y-evolución) · [Consumo](docs/user-guide-es.md#10-consumo-y-kilometraje) |
| Histórico y estadísticas | Mes/año/total, comparativa por categoría y edición de tickets | [Estadísticas](docs/user-guide-es.md#11-histórico-estadísticas-y-comparativa) |

## Primeros pasos

<!-- ha-marketplace:exclude-start -->
1. Abre **Ajustes → Marketplace → Añadir desde enlace**. Introduce `https://github.com/jacumal/ha-ev-charge-tracker` como Integración (o Repositorio personalizado en HACS compatible). ChargeTrack aún no está en el catálogo por defecto.
2. Instala la última versión compatible y reinicia HA si te lo solicita.
<!-- ha-marketplace:exclude-end -->
3. En **Ajustes → Dispositivos y servicios → Añadir integración → ChargeTrack** ([abrir configuración](https://my.home-assistant.io/redirect/config_flow_start/?domain=ev_charge_tracker)).
4. Nombra vehículo y cargador, selecciona sensores, el tipo de contador y el modo de cierre.
5. Añade la tarjeta **ChargeTrack** al dashboard y selecciona el perfil configurado. La integración registra Lovelace automáticamente cuando el frontend de HA está activo. Se mantiene la ruta estable para instalaciones anteriores: `/ev_charge_tracker/ev-charge-tracker-card.js`. Evita duplicar el recurso.

**Home Assistant Core mínimo validado:** 2026.12.2. Los perfiles, entidades e histórico se conservan en las actualizaciones normales; haz una copia de seguridad de HA antes de actualizar.

## Documentación

| Español | English |
| --- | --- |
| [Guía rápida](docs/quick-start-es.md) | [Quick start](docs/quick-start-en.md) |
| [Manual ilustrado: funciones y configuración de sensores](docs/user-guide-es.md) | [Illustrated user guide: all functions and sensor mapping](docs/user-guide-en.md) |

- [Referencia técnica (inglés)](docs/technical-reference-en.md): reglas detalladas de algoritmos y calidad/cobertura.
- [Cambios de versión](CHANGELOG.md) · [Contribuir](CONTRIBUTING.md) · [Seguridad](SECURITY.md) · [Informar de una incidencia](https://github.com/jacumal/ha-ev-charge-tracker/issues/new/choose).
- Soporte: descarga el resumen de diagnósticos anonimizado desde el menú de integración y revísalo antes de adjuntarlo. No compartas credenciales, identificadores ni registros privados.

ChargeTrack es independiente de Home Assistant y las marcas de vehículos/cargadores. El código de la integración usa licencia MIT; consulta la [revisión de procedencia gráfica y tipográfica](docs/asset-provenance.md). ChargeTrack funciona localmente sin servicio externo propio; tus integraciones de telemetría pueden utilizar servicios en la nube.
