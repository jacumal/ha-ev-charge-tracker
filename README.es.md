<div align="center">

<img src="https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/main/custom_components/ev_charge_tracker/brand/icon.png" width="180" alt="ChargeTrack">

# ChargeTrack

**Plataforma de gestión de vehículos eléctricos para Home Assistant**

Desarrollado en España 🇪🇸 · Para toda la comunidad de Home Assistant

[English](README.md) · **Español**

<!-- ha-marketplace:exclude-start -->
[![Install ChargeTrack](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jacumal&repository=ha-ev-charge-tracker&category=integration)
[![Validation](https://github.com/jacumal/ha-ev-charge-tracker/actions/workflows/validate.yml/badge.svg)](https://github.com/jacumal/ha-ev-charge-tracker/actions/workflows/validate.yml)
[![Latest release](https://img.shields.io/github/v/release/jacumal/ha-ev-charge-tracker?style=flat-square&label=release)](https://github.com/jacumal/ha-ev-charge-tracker/releases)
[![License](https://img.shields.io/github/license/jacumal/ha-ev-charge-tracker?style=flat-square)](LICENSE)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-Custom%20Integration-41BDF5?style=flat-square&logo=home-assistant&logoColor=white)](https://www.home-assistant.io/)
<!-- ha-marketplace:exclude-end -->

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=000000)](https://www.buymeacoffee.com/jacumal)

</div>

---

[![ChargeTrack — Conoce cada recarga](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/marketing/hero-es.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/marketing/hero-es.jpg)

[Instalar](#primeros-pasos) · [Explorar la tarjeta](#explora-chargetrack) · [Probar demo interactiva local](demo/README.md) · [Manual de usuario](docs/user-guide-es.md)

## Conoce cada recarga.

**ChargeTrack es tu centro de control de recargas para Home Assistant.** Integra en un único dashboard la telemetría de tu vehículo eléctrico (EV) y tu cargador, para comprender la energía, el coste real, la autonomía y la evolución de tu batería, tanto en casa como en la carretera.

- ⚡ **Todas tus recargas, una sola visión:** doméstica y pública, AC y DC; curvas, sesiones, pausas, objetivos y tiempo efectivo.
- 💡 **Entiende tus datos, no solo los totales:** costes por carga, tarifas, eficiencia, tendencias y estimaciones que distinguen medida de incertidumbre.
- 🔌 **Independiente de marca:** selecciona las entidades que ya tienes en Home Assistant. Sin cuenta nueva ni suscripción a ChargeTrack.
- 🏠 **Local-first:** ChargeTrack almacena los registros en HA y no envía órdenes de carga al coche ni requiere ubicación GPS.
- 🌍 **Diseñado para la comunidad global:** sensores por función, tarjeta, configuración y documentación EN/ES, unidades y moneda configurables.

**Una instalación. Dos componentes.** La integración y la tarjeta Lovelace se distribuyen juntas. La compatibilidad y las funciones avanzadas dependen de la telemetría disponible en tus integraciones de coche/cargador.

> **Pruébalo antes de instalar:** [demo interactiva local](demo/README.md). Utiliza la tarjeta real con un vehículo ficticio, cinco escenarios de carga y temas claro/oscuro. No necesita cuenta HA ni envía comandos. La demo pública en GitHub Pages aún no está activada.

## Explora ChargeTrack

**Una instalación. Dos componentes.** La integración y su tarjeta Lovelace se distribuyen juntas. Cada captura de este recorrido se puede abrir a tamaño completo; pulsa «Ver sensores, cálculo y configuración» para desplegar la explicación.

[🔋 Carga en directo](#1-carga-en-directo) · [⚡ Curva de carga](#2-curva-de-carga) · [💶 Energía y coste](#3-energía-y-coste) · [🩺 Salud de batería](#4-salud-de-batería) · [📊 Eficiencia de carga](#5-eficiencia-de-carga) · [🌙 Consumo en reposo](#6-consumo-en-reposo) · [🛣️ Autonomía y consumo](#7-autonomía-y-consumo) · [📈 Histórico y estadísticas](#8-histórico-y-estadísticas) · [📱 Diseñado para cualquier pantalla](#9-diseñado-para-cualquier-pantalla)

[Instalación](#primeros-pasos) · [Manual completo](docs/user-guide-es.md)

Las capturas son de la tarjeta real con datos ficticios del entorno de pruebas, no de una vivienda. La tarjeta, el asistente de configuración y la documentación están disponibles en español e inglés. La tarjeta sigue el idioma de Home Assistant; para otros idiomas utiliza inglés.

### 1. Carga en directo

🔋 De un vistazo: batería, autonomía, odómetro, cable, potencia, energía, coste, tiempo efectivo y marcador de objetivo sobre la escala absoluta 0–100%.

[![Sesión en curso y objetivo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dashboard-live.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dashboard-live.jpg)

*Sesión en curso y objetivo · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dashboard-live.jpg)*

<details>
<summary><strong>Ver sensores, cálculo y configuración</strong></summary>

Selecciona estado y contador de carga doméstica, SOC del vehículo, objetivo y potencia opcionales. Configura capacidad útil para las estimaciones. Cable conectado no equivale a carga activa.

[Manual detallado de este apartado](docs/user-guide-es.md#2-carga-en-directo-y-objetivo) · [Detección y cierre](docs/user-guide-es.md#3-detección-y-consolidación-de-sesiones)

</details>

[↑ Volver al índice](#explora-chargetrack)

---

### 2. Curva de carga

⚡ Observa batería, potencia y energía entregada en el tiempo. Consulta cada muestra con el dedo, cursor o teclado; los huecos de telemetría permanecen visibles.

[![Curva de SOC, potencia y energía](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charge-curve.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charge-curve.jpg)

*Curva de SOC, potencia y energía · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charge-curve.jpg)*

<details>
<summary><strong>Ver sensores, cálculo y configuración</strong></summary>

Utiliza SOC y potencia/energía doméstica o telemetría pública independiente del vehículo. No se inventan mediciones; la energía del vehículo en pública no equivale a contador de salida.

[Manual detallado de este apartado](docs/user-guide-es.md#5-curva-de-carga)

</details>

[↑ Volver al índice](#explora-chargetrack)

---

### 3. Energía y coste

💶 Consulta energía y precio de cada carga doméstica y pública, con tendencias, cobertura de fuentes y coste conocido frente a parcial.

[![Energía y coste por sesión](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/energy-cost.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/energy-cost.jpg)

*Energía y coste por sesión · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/energy-cost.jpg)*

<details>
<summary><strong>Ver sensores, cálculo y configuración</strong></summary>

Configura contador y precio manual, sensor o periodos tarifarios. Tras consolidar una carga pública puede imputarse energía y coste del ticket conservando las mediciones originales.

[Manual detallado de este apartado](docs/user-guide-es.md#4-energía-y-coste)

</details>

[↑ Volver al índice](#explora-chargetrack)

---

### 4. Salud de batería

🩺 Consulta el SoH del BMS si existe o una estimación de capacidad a partir de sesiones comparables. Se muestra confianza y sensibilidad, sin equiparar una estimación a diagnóstico.

[![Salud, capacidad estimada y confianza](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/battery-health.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/battery-health.jpg)

*Salud, capacidad estimada y confianza · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/battery-health.jpg)*

<details>
<summary><strong>Ver sensores, cálculo y configuración</strong></summary>

Sensor BMS SoH opcional; alternativamente capacidad útil, SOC confirmado y energía neta independiente o contador AC doméstico comparable con eficiencia configurada. Mínimo tres muestras elegibles.

[Manual detallado de este apartado](docs/user-guide-es.md#6-salud-de-batería-soh)

</details>

[↑ Volver al índice](#explora-chargetrack)

---

### 5. Eficiencia de carga

📊 Compara energía entregada y almacenada en batería, distinguiendo medida y estimación, y doméstica/pública AC/DC.

[![Entrada, energía de batería, pérdidas y eficiencia](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charging-efficiency.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charging-efficiency.jpg)

*Entrada, energía de batería, pérdidas y eficiencia · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charging-efficiency.jpg)*

<details>
<summary><strong>Ver sensores, cálculo y configuración</strong></summary>

La entrada es contador validado o ticket. El contador neto de batería es opcional; SOC confirmado y capacidad útil permiten estimar. Los datos incompatibles o parciales no generan un porcentaje engañoso.

[Manual detallado de este apartado](docs/user-guide-es.md#7-eficiencia-de-carga)

</details>

[↑ Volver al índice](#explora-chargetrack)

---

### 6. Consumo en reposo

🌙 Descubre si cambia la batería mientras el coche está aparcado y desconectado. Consulta kWh/día, porcentaje y potencia equivalente.

[![Consumo estimado en reposo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/parked-drain.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/parked-drain.jpg)

*Consumo estimado en reposo · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/parked-drain.jpg)*

<details>
<summary><strong>Ver sensores, cálculo y configuración</strong></summary>

Sensor binario de aparcamiento, desconexión conocida, SOC y capacidad útil. Mínimo seis horas fiables. Sin consumo detectable no garantiza pérdida física cero.

[Manual detallado de este apartado](docs/user-guide-es.md#8-consumo-de-batería-en-reposo)

</details>

[↑ Volver al índice](#explora-chargetrack)

---

### 7. Autonomía y consumo

🛣️ Explora la evolución de autonomía indicada y consumo de conducción, con periodos independientes de 30 días a todo el histórico. Toca cada punto para consultar fecha y valor.

[![Autonomía y selector temporal](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/range-history.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/range-history.jpg)

*Autonomía y selector temporal · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/range-history.jpg)*

[![Consumo y distancia recorrida](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/consumption-history.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/consumption-history.jpg)

*Consumo y distancia recorrida · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/consumption-history.jpg)*

<details>
<summary><strong>Ver sensores, cálculo y configuración</strong></summary>

Autonomía indicada y SOC para la serie de autonomía; energía acumulada de conducción y odómetro para consumo. Se necesitan estadísticas Recorder. Energía de recarga no equivale al consumo de conducción.

[Manual detallado de este apartado](docs/user-guide-es.md#9-autonomía-y-evolución) · [Consumo y kilometraje](docs/user-guide-es.md#10-consumo-y-kilometraje)

</details>

[↑ Volver al índice](#explora-chargetrack)

---

### 8. Histórico y estadísticas

📈 Analiza mes, año y total, compara las cuatro categorías de carga, filtra sesiones anteriores y edita el ticket público con permisos.

[![Estadísticas por mes, año y total](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/analytics-periods.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/analytics-periods.jpg)

*Estadísticas por mes, año y total · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/analytics-periods.jpg)*

[![Comparativa doméstica/pública AC/DC](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/category-comparison.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/category-comparison.jpg)

*Comparativa doméstica/pública AC/DC · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/category-comparison.jpg)*

[![Detalle de sesión y editor del ticket](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/session-editing.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/session-editing.jpg)

*Detalle de sesión y editor del ticket · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/session-editing.jpg)*

<details>
<summary><strong>Ver sensores, cálculo y configuración</strong></summary>

El histórico se genera con sesiones consolidadas. Se relacionan coste y energía sin duplicidades; se puede corregir ubicación, AC/DC, ticket y coste público. No se permite editar a usuarios de solo lectura.

[Manual detallado de este apartado](docs/user-guide-es.md#11-histórico-estadísticas-y-comparativa)

</details>

[↑ Volver al índice](#explora-chargetrack)

---

### 9. Diseñado para cualquier pantalla

📱 Tema claro, oscuro y automático; vistas compacta, equilibrada y completa. Los iconos de información y las gráficas interactivas mantienen visible lo esencial sin sobrecargar la tarjeta.

[![Dashboard móvil en modo oscuro](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dark-mobile-comparison.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dark-mobile-comparison.jpg)

*Dashboard móvil en modo oscuro · [Abrir imagen a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dark-mobile-comparison.jpg)*

<details>
<summary><strong>Ver sensores, cálculo y configuración</strong></summary>

Añade la tarjeta incluida a Lovelace y selecciona perfil existente. Configura aspecto y periodos en la tarjeta, y sensores en la integración.

[Manual detallado de este apartado](docs/user-guide-es.md#12-presentación-incidencias-y-privacidad)

</details>

[↑ Volver al índice](#explora-chargetrack)

---

## Primeros pasos

<!-- ha-marketplace:exclude-start -->
1. Abre **Ajustes → Marketplace → Añadir desde enlace**. Introduce `https://github.com/jacumal/ha-ev-charge-tracker` como Integración (o Repositorio personalizado en HACS compatible). ChargeTrack aún no está en el catálogo por defecto.
2. Instala la última versión compatible y reinicia HA si te lo solicita.
<!-- ha-marketplace:exclude-end -->
3. En **Ajustes → Dispositivos y servicios → Añadir integración → ChargeTrack** ([abrir configuración](https://my.home-assistant.io/redirect/config_flow_start/?domain=ev_charge_tracker)).
4. Nombra vehículo y cargador, selecciona sensores, el tipo de contador y el modo de cierre.
5. Añade la tarjeta **ChargeTrack** al dashboard y selecciona el perfil configurado. La integración registra automáticamente la versión actual de Lovelace y actualiza los recursos ChargeTrack existentes gestionados desde la interfaz. No es necesario editar manualmente la versión; reinicia HA si te lo solicita al actualizar y recarga el navegador.

**Home Assistant Core mínimo validado:** 2026.12.2. Los perfiles, entidades e histórico se conservan en las actualizaciones normales; haz una copia de seguridad de HA antes de actualizar.

## ❓ Preguntas frecuentes

<details>
<summary><strong>¿Tengo que instalar otra tarjeta Lovelace?</strong></summary>

No. La tarjeta viene incluida y se registra y actualiza automáticamente con el frontend activo. Añádela desde el selector y selecciona el perfil. Las instalaciones con recursos definidos en YAML pueden consultar la guía rápida.

</details>
<details>
<summary><strong>¿Funciona con cualquier vehículo y cargador?</strong></summary>

Es independiente de marca, pero necesita entidades HA con datos compatibles. Configura los sensores disponibles por función; los apartados avanzados pueden quedar sin datos si falta evidencia.

</details>
<details>
<summary><strong>¿Por qué sigue pausada una sesión pública?</strong></summary>

Un sensor lento o cable no confirmado puede retrasar el cierre. La ausencia de información no se trata como desconexión. Revisa la antigüedad de las señales del vehículo.

</details>
<details>
<summary><strong>¿El SoH y eficiencia son mediciones reales?</strong></summary>

Depende de la fuente. SoH del BMS o energía independiente se identifican como medidas; las estimaciones derivadas de SOC están etiquetadas con sus limitaciones.

</details>
<details>
<summary><strong>¿Dónde se guardan mis datos?</strong></summary>

En Home Assistant. ChargeTrack no exige cuentas externas ni GPS, y no envía comandos de inicio o fin de carga. Las integraciones de telemetría pueden utilizar servicios propios.

</details>

## Documentación

| Español | English |
| --- | --- |
| [Guía rápida](docs/quick-start-es.md) | [Quick start](docs/quick-start-en.md) |
| [Manual ilustrado: funciones y configuración de sensores](docs/user-guide-es.md) | [Illustrated user guide: all functions and sensor mapping](docs/user-guide-en.md) |

- [Referencia técnica (inglés)](docs/technical-reference-en.md): reglas detalladas de algoritmos y calidad/cobertura.
- [Cambios de versión](CHANGELOG.md) · [Contribuir](CONTRIBUTING.md) · [Seguridad](SECURITY.md) · [Informar de una incidencia](https://github.com/jacumal/ha-ev-charge-tracker/issues/new/choose).
- Soporte: descarga el resumen de diagnósticos anonimizado desde el menú de integración y revísalo antes de adjuntarlo. No compartas credenciales, identificadores ni registros privados.

ChargeTrack es independiente de Home Assistant y las marcas de vehículos/cargadores. El código de la integración usa licencia MIT; consulta la [revisión de procedencia gráfica y tipográfica](docs/asset-provenance.md). ChargeTrack funciona localmente sin servicio externo propio; tus integraciones de telemetría pueden utilizar servicios en la nube.\n\n## 🤝 Comunidad

¿Utilizas ChargeTrack con otro vehículo o cargador? Comparte tu experiencia, mejoras o incidencias en [GitHub Issues](https://github.com/jacumal/ha-ev-charge-tracker/issues). Ayuda a otros usuarios indicando qué integración y qué tipos de entidades utilizas, sin publicar IDs privados ni datos personales. [Guía de contribución](CONTRIBUTING.md). Si te resulta útil, una estrella en GitHub ayuda a que otros usuarios lo encuentren.

## ☕ Apoya el proyecto\n\nSi ChargeTrack te resulta útil, puedes invitarme a un café para apoyar su mantenimiento, documentación y nuevas funciones. Es totalmente opcional.\n\n[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-Apoyar%20el%20proyecto-FFDD00?style=for-the-badge&logo=buy-me-a-coffee&logoColor=000000)](https://www.buymeacoffee.com/jacumal)\n