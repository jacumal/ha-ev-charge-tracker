# ChargeTrack — manual ilustrado de usuario

[Inicio](../README.es.md) · [English](user-guide-en.md) · [Guía rápida](quick-start-es.md) · [Referencia técnica (inglés)](technical-reference-en.md)

Desarrollado en España, para la comunidad mundial de Home Assistant. Este manual describe la versión 0.2.50. Todas las imágenes son capturas de la tarjeta Lovelace real en un navegador con **entidades y datos sintéticos** del entorno de pruebas; no proceden de cuentas de fabricantes ni de una vivienda. Las capturas utilizan los textos reales en español. La tarjeta y los menús de configuración están disponibles en español e inglés; la tarjeta sigue el idioma de HA.

## 1. Instalación y configuración de sensores

Instala ChargeTrack como integración siguiendo la [guía rápida](quick-start-es.md). Crea un perfil independiente para cada pareja vehículo/cargador compatible. Añade la tarjeta incluida a Lovelace y selecciona el perfil. La integración es la fuente de configuración de entidades: no vuelvas a introducirlas en YAML si la tarjeta está vinculada. La distribución, el tema, los periodos de gráficas y la presentación se ajustan en la tarjeta.

En **Ajustes → Dispositivos y servicios → ChargeTrack → Configurar** encontrarás todos los apartados. El alta inicial requiere los nombres del vehículo y cargador, sensor binario de carga doméstica, contador de energía entregada, tipo de contador, modo de potencia, modo de precio y finalización. La tabla incluye las demás opciones. Los IDs de entidades son ejemplos, no nombres obligatorios.

| Función del sensor | Entidad de ejemplo | Unidad/estado | Cuándo es necesario |
| --- | --- | --- | --- |
| Estado carga doméstica | `binary_sensor.evse_charging` | on/off (transferencia real) | Alta inicial |
| Energía entregada por cargador | `sensor.evse_session_energy` | kWh o Wh | Alta inicial |
| Cable doméstico | `binary_sensor.evse_connected` | on/off | Recomendado; necesario para distinguir pública de doméstica con fiabilidad |
| Potencia instantánea doméstica | `sensor.evse_power` | W o kW | Modo potencia por sensor; recomendado para curva |
| Confirmación de carga del vehículo | `binary_sensor.ev_charging` | on/off | Corroboración opcional |
| SOC del vehículo | `sensor.ev_battery` | 0–100 % | Modo odómetro; SOC/previsión/salud/autonomía/reposo |
| Objetivo de carga | `sensor.ev_charge_limit` | 0–100 % | Opcional; objetivo manual disponible |
| Odómetro | `sensor.ev_odometer` | km o mi acumulados | Modo odómetro y consumo |
| Estado de carga pública del vehículo | `binary_sensor.ev_public_charging` | on/off | Seguimiento público si está disponible |
| Cable general/AC del vehículo y cable DC específico | `binary_sensor.ev_charge_cable`, `binary_sensor.ev_dc_cable` | on/off | Mínimo una señal de cable para desconexión pública automática; ambas recomendadas para AC/DC |
| SOC/potencia públicos del vehículo | `sensor.ev_battery`, `sensor.ev_charge_power` | %, W/kW | Curva SOC/potencia y previsión pública |
| Tensión/corriente de batería pública | `sensor.ev_charge_voltage`, `sensor.ev_charge_current` | V, A (unidades escaladas compatibles) | Alternativa opcional a potencia pública |
| Contador del cargador público | `sensor.public_delivered_energy` | kWh/Wh | Opcional; ticket como alternativa |
| Autonomía indicada / favorable | `sensor.ev_range`, `sensor.ev_range_favorable` | km/mi | Opcional; gráficas y proyecciones |
| Energía acumulada de conducción | `sensor.ev_driving_energy` | kWh/Wh | Curva de consumo junto al odómetro |
| Consumo medio del vehículo | `sensor.ev_average_consumption` | kWh/100 km | Tendencia/referencia opcional |
| SoH del BMS | `sensor.ev_battery_soh` | % | Fuente directa opcional |
| Energía en batería | `sensor.ev_battery_energy_received` | kWh/Wh | Medición **independiente** neta de batería, opcional |
| Vehículo aparcado | `binary_sensor.ev_parked` | on/off | Consumo en reposo |
| Precio de electricidad | `sensor.electricity_price` | moneda/kWh | Modo precio por sensor/tarifa; precio manual disponible |

Un contador de sesión se reinicia en cada carga. Un contador acumulativo crece entre cargas: ChargeTrack toma su diferencia, no el total de vida. Elige el punto físico de medida (cargador doméstico, público o batería). No uses el mismo contador como entrada y energía neta en batería. No asignes sensores domésticos como telemetría del cargador público. Un sensor binario desconocido/no disponible no confirma un OFF. La compatibilidad con cada modelo depende de que su integración de HA ofrezca datos adecuados.

## 2. Carga en directo y objetivo

[![Tarjeta de carga en directo con SOC, objetivo, potencia, energía y coste](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dashboard-live.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dashboard-live.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dashboard-live.jpg)

**Qué muestra:** batería actual, autonomía, odómetro, estado de conexión/carga, SOC inicial y actual/final, incremento en puntos porcentuales, marcador del objetivo, potencia, energía de sesión, coste conocido y duración efectiva. Los diez estados visuales retro se derivan de la telemetría; un cable conectado no significa necesariamente que se esté cargando.

**Sensores:** estado/cable doméstico y energía, SOC del vehículo; objetivo, autonomía, odómetro, potencia y confirmación secundaria opcionales. En pública se usan SOC, potencia/tensión/corriente y cables del vehículo. Configura la capacidad útil de referencia para estimar energía y tiempo.

**Cálculo:** incremento = SOC actual/final − SOC inicial (puntos porcentuales). La barra representa siempre 0–100%; la línea vertical marca el objetivo independientemente del relleno. El tiempo restante utiliza SOC pendiente, capacidad útil, potencia y eficiencia aplicable o ritmo de SOC observado. La potencia doméstica puede ser manual, medida o aprendida de sesiones domésticas comparables según tiempo efectivo. AC pública puede utilizar ritmo SOC reciente; DC puede aprender la caída de potencia según bandas de SOC a partir de sesiones independientes y comparables. Las previsiones no son garantías; las lecturas antiguas conservan su antigüedad y no confirman falsamente un objetivo alcanzado.

## 3. Detección y consolidación de sesiones

**Qué muestra:** ubicación doméstica/pública, tipo AC/DC, inicio de transferencia, pausa, fin observado y consolidación definitiva. El histórico se conserva tras reinicios.

**Sensores:** estado doméstico, contador entregado y preferiblemente cable doméstico; roles públicos independientes de carga/cable/SOC del vehículo. En modo por odómetro son obligatorios el SOC y odómetro acumulado. El cable DC específico ON tiene prioridad: el cable general puede seguir ON durante DC. No se interpreta la ausencia de evidencia del cable doméstico como confirmación de carga pública.

**Modos de cierre:**
- **Por odómetro:** la señal de fin y el movimiento del vehículo corroboran la consolidación.
- **Por cargador:** la condición de fin del cargador provoca consolidación (doméstica).
- **Manual:** la sesión espera confirmación mediante el botón del perfil.
- Las sesiones públicas utilizan evidencia de fin/desconexión del vehículo, no del cargador doméstico; los retrasos de telemetría pueden mantenerlas en pausa hasta confirmación.

El tiempo efectivo solo se acumula durante transferencia; el tiempo total de sesión incluye pausas y esperas. Un SOC inicial/final provisional o lento puede resolverse mediante observaciones corroboradas próximas al fin físico. Si no es posible, se mantiene etiquetado. No fuerces el cierre mientras la carga siga activa.

## 4. Energía y coste

[![Energía y coste por carga con líneas de tendencia](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/energy-cost.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/energy-cost.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/energy-cost.jpg)

**Sensores:** energía del cargador en kWh/Wh, modo sesión/acumulado; precio manual, sensor de precio o periodos tarifarios. Contador del cargador público o ticket (opcional). El coste público se puede editar después de consolidar.

**Cálculo:** se suman los incrementos de energía medidos por el cargador. Coste doméstico = suma de incrementos de energía atribuibles × precio aplicable. Define horarios y días de cada periodo tarifario y precio fijo o por sensor. Pausas y huecos de potencia no se valoran silenciosamente con una tarifa inventada; se identifica el coste parcial. Unidades y moneda configurables. No se suman monedas diferentes.

En pública tiene prioridad un contador validado del cargador, seguido del ticket guardado. Sin ambos, se conserva la telemetría del vehículo separada y potencialmente parcial. Energía neta estimada de batería = capacidad × variación SOC / 100; no es un segundo total de energía del cargador. No se duplica energía ni se calcula un coste/kWh de cargador fiable sin una base energética compatible.

Toca, sitúa el cursor o usa el teclado en una barra para ver valor, fecha y fuente. Despliega el icono de información para interpretar la gráfica.

## 5. Curva de carga

[![Curva de SOC, potencia y energía acumulada en un eje de minutos](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charge-curve.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charge-curve.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charge-curve.jpg)

**Sensores:** SOC del vehículo y antigüedad real de telemetría; potencia/energía doméstica o públicas del vehículo (tensión × corriente si son compatibles). Si faltan mediciones, las series correspondientes quedan incompletas.

El eje horizontal mide tiempo transcurrido, no cantidad de informes. Las series muestran SOC (%), potencia (kW) y energía acumulada (kWh) observados. Al tocar, pasar el cursor o navegar con teclado se consultan muestras reales. Los huecos acotados pueden enlazarse mediante guías visuales explícitas; huecos largos, pausas y reinicios se distinguen sin reconstruir datos ficticios. El marcador del fin observado es independiente de la consolidación. La integración de potencia pública no rellena intervalos sin observaciones adyacentes fiables.

## 6. Salud de batería (SoH)

[![Salud de batería: SOH, capacidad, pérdida y confianza estimados](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/battery-health.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/battery-health.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/battery-health.jpg)

**Sensores:** opcional **SoH directo del BMS** (%). Para estimaciones, capacidad nominal útil de batería (kWh), SOC inicial/final confirmado, energía neta de batería independiente o medición doméstica AC comparable y eficiencia configurada.

**Cálculo:** el SoH del BMS tiene prioridad si es válido. En su ausencia, capacidad efectiva = energía neta de batería ÷ (incremento SOC / 100). Si solo se dispone de contador del cargador, se estima energía neta con la eficiencia configurada (70–100%). SoH = capacidad estimada / nominal × 100. Pérdida = nominal menos estimada cuando es interpretable. Se consideran solo sesiones comparables cualificadas; hacen falta al menos tres muestras elegibles para estimar. Fuente, número de muestras, confianza y rango de sensibilidad distinguen lectura directa y estimación. Telemetría pública OTA, contador incompleto, SOC provisional, variaciones pequeñas y duplicados no establecen capacidad. El rango mostrado es orientativo de sensibilidad, no un intervalo de confianza estadístico ni prueba de degradación permanente.

## 7. Eficiencia de carga

[![Eficiencia pública DC: entrada, batería, pérdidas y porcentaje estimado](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charging-efficiency.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charging-efficiency.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/charging-efficiency.jpg)

**Sensores:** energía fiable entregada por el cargador en esa sesión (contador doméstico, contador público o ticket). Para batería, contador neto independiente si existe; si no, SOC inicial/final confirmado y capacidad útil de referencia. No confundas puntos de medida; potencia OTA pública del vehículo no sustituye al contador de salida del cargador.

Eficiencia = (energía en batería / energía entregada por cargador) × 100. Pérdidas = energía entregada − energía en batería. Se distingue medida y estimación por SOC; medidas incompletas o inconsistentes no producen eficiencia engañosa. Las categorías doméstica AC, doméstica DC, pública AC y pública DC son independientes. Un tipo desconocido queda pendiente; las medias históricas se ponderan por energía y no mezclan métodos incompatibles.

## 8. Consumo de batería en reposo

[![Estimación de consumo en reposo: kWh/día, porcentaje/día y potencia media equivalente](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/parked-drain.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/parked-drain.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/parked-drain.jpg)

**Sensores:** vehículo aparcado (binario), cable desconectado conocido, SOC fiable y capacidad útil configurada. No debe estar cargando. Opcionalmente configura umbral y tiempo mínimo entre avisos.

Tras al menos seis horas de observaciones fiables con vehículo aparcado y desconectado, se estima pérdida SOC/día. Energía/día = (SOC perdido por día / 100) × capacidad de referencia. Potencia media equivalente = kWh/día × 1000 / 24. Se mantiene la última estimación válida mientras se recopila otra; ventanas de 24 h y 7 días identificadas. Cero/sin consumo detectable significa ausencia de caída por encima de resolución, no pérdidas físicas nulas. Temperatura o recalibración pueden alterar SOC; reversión y huecos rompen continuidad.

## 9. Autonomía y evolución

[![Evolución de autonomía y selector de periodos](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/range-history.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/range-history.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/range-history.jpg)

**Sensores:** autonomía restante indicada por el vehículo, SOC real y, opcionalmente, autonomía favorable/CLTC. Configura capacidad nominal útil y consumo medio válido del vehículo para la referencia separada por consumo.

La proyección al 100% extrapola autonomía indicada ÷ fracción SOC, descartando SOC inferior al 5% y fechas incompatibles. Referencia independiente = capacidad útil ÷ consumo del vehículo × 100 (km para kWh/100 km). No es una garantía del fabricante ni utiliza retroalimentación del SoH estimado. Las estadísticas de Recorder de HA proporcionan el histórico. Selecciona 30 días, 3/9 meses, 1/2/3 años o todo. Cursor, dedo y teclado consultan valores reales y fechas en horario local HA.

## 10. Consumo y kilometraje

[![Evolución del consumo con barras de distancia y selector de periodos](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/consumption-history.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/consumption-history.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/consumption-history.jpg)

**Sensores:** energía acumulada de **conducción** del vehículo (kWh/Wh) y odómetro acumulado (km o mi); opcional consumo medio del fabricante. Habilita estadísticas Recorder de las entidades y elige la procedencia energética adecuada en la integración.

Consumo = 100 × diferencia de energía / diferencia de distancia (kWh/100 km). Un contador de recarga incluye pérdidas de carga y no mide consumo de conducción; se etiqueta como tal. La gráfica usa estadísticas consecutivas compatibles y una ventana móvil ponderada por distancia; reinicios de contador, huecos y sumas incoherentes rompen la serie. Periodos independientes de autonomía y en hora local de HA. No requiere ruta ni ubicación GPS.

## 11. Histórico, estadísticas y comparativa

[![Resumen y tendencias de mes, año y total](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/analytics-periods.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/analytics-periods.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/analytics-periods.jpg)

[![Comparativa doméstica/pública AC/DC](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/category-comparison.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/category-comparison.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/category-comparison.jpg)

**Sensores:** sesiones consolidadas y registros válidos de energía/coste; capacidad útil, SOC corroborado y límites de medida validados para eficiencia si se dispone. Usa el histórico generado por ChargeTrack, sin duplicar configuraciones de sensores.

Selecciona mes, año o todas las sesiones conservadas para comparar totales, medias y tendencias. Filtra el histórico unificado por periodo y tipo. La cobertura separa contador/ticket completo, legado, medición parcial o solo telemetría y energía no disponible. Costes conocidos, parciales y pares válidos energía/coste se distinguen; coste medio/kWh solo usa pares compatibles de la misma moneda. Una categoría sin evidencia suficiente muestra un guion.

[![Sesión pública consolidada con edición de ubicación, AC/DC, coste y kWh de ticket](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/session-editing.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/session-editing.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/session-editing.jpg)

En una sesión consolidada despliega **Detalles de la carga / editar ticket**. Los usuarios autorizados pueden corregir ubicación y tipo AC/DC independientemente, imputar coste real público y kWh del ticket. Se admite coma o punto decimal. Vacía y guarda para eliminar el dato manual, no la sesión. Contador validado tiene prioridad sobre ticket. Los cambios conservan observaciones originales y actualizan estadísticas de forma coherente. Los usuarios de solo lectura no pueden editar el histórico.

## 12. Presentación, incidencias y privacidad

[![Comparativa de categorías en móvil con tema oscuro](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dark-mobile-comparison.jpg)](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dark-mobile-comparison.jpg)

[Abrir captura a tamaño completo](https://raw.githubusercontent.com/jacumal/ha-ev-charge-tracker/524e482b5c7b425df574e6ff26845f3db5026cb3/docs/screenshots/es/dark-mobile-comparison.jpg)

Elige vista completa, equilibrada o compacta, tema claro/oscuro/automático y periodos en la configuración de tarjeta. El perfil sigue siendo la única fuente de sensores. Los iconos de información expanden explicaciones; los valores aparecen al tocar, usar cursor o teclado. Fuentes ausentes se indican; añadir sensores desbloquea funciones sin crear otro perfil.

- **¿No aparece la tarjeta?** Recarga el navegador, verifica integración y perfil. El registro automático también actualiza los recursos antiguos gestionados desde la interfaz. Si configuraste el módulo manualmente en YAML, elimina ese duplicado antiguo una única vez.
- **¿Tipo de carga equivocado?** Comprueba señales independientes de cable de casa y vehículo y edad de informes; corrige la sesión consolidada si procede.
- **¿Pausa tras desconectar?** Comprueba estado real de carga/cables del vehículo; permite que llegue la telemetría de nube. Actualización pública opcional desactivada por defecto, acotada a 3–15 minutos y con espera tras fallos; actívala solo si el proveedor admite actualización bajo demanda.
- **¿Gráficas sin datos?** Verifica unidades, historial de fuentes y estadísticas Recorder. SOC, potencia y energía pueden actualizarse a ritmos distintos.
- **¿Sin SoH/eficiencia?** Lee el mensaje de evidencia de cada apartado; revisa capacidad, energía independiente y calidad de SOC. Mejor no dar valor que falsa precisión.
- **Soporte:** descarga diagnósticos desde menú de integración. Contienen resumen anonimizado de funciones configuradas, estados normalizados y recuentos, no sesiones crudas o identificadores. Revisa antes de adjuntar. [Abrir incidencia](https://github.com/jacumal/ha-ev-charge-tracker/issues/new/choose).
- **Privacidad:** los datos se guardan en HA. ChargeTrack no exige GPS ni controla el coche. La actualización opcional pide datos a entidades HA existentes; las integraciones de vehículo/cargador pueden depender de servicios en nube propios.

Para ampliar los detalles de los algoritmos, consulta la [referencia técnica en inglés](technical-reference-en.md). Las estimaciones son informativas, no una certificación de batería ni un instrumento de facturación.
