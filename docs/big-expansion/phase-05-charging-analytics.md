# Fase 5 — estadísticas y análisis de sesiones

## Alcance
Estadísticas mensuales y anuales calculadas exclusivamente a partir de sesiones consolidadas, más una comparativa acotada de hasta 50 sesiones recientes.

## Reglas de integridad
- Las sesiones en curso, con estado distinto de `completed`, o con fecha de inicio inválida se excluyen.
- La energía agregada solo incluye sesiones con `energy_valid` y un valor numérico finito no negativo.
- La energía media por sesión usa únicamente sesiones con energía válida; el contador total de sesiones se mantiene separado.
- Las duraciones negativas, no finitas o con fechas inválidas se excluyen de la media. Se admiten fechas naive y aware normalizando la zona horaria para la resta.
- Los costes parciales se conservan como importe conocido, pero nunca se etiquetan como coste completo.
- Los costes se agrupan por código de divisa. Los totales y medias monetarias globales solo se exponen cuando el periodo contiene una única divisa; los periodos multidivisa conservan un desglose independiente por moneda.
- El coste medio por kWh usa únicamente energía a la que se ha asignado precio, nunca toda la energía de la sesión cuando parte de ella carece de precio.
- La eficiencia solo se promedia si es numérica, finita y está entre 0 y 100 %.
- Las comparativas conservan valores ausentes como `null`; no se sustituyen por cero.

## Exposición
El sensor de histórico expone `charging_analytics` con:
- `monthly`: agregación por mes natural.
- `yearly`: agregación por año natural.
- `session_comparisons`: hasta 50 sesiones, ordenadas de más reciente a más antigua.
- `session_count`: número de sesiones consolidadas válidas para análisis.

Los registros históricos enviados a Lovelace excluyen las curvas detalladas. Las curvas se exponen separadamente y se limitan/downsamplean en el payload de frontend para evitar duplicar muestras en los atributos del histórico.

## Lovelace
- Modos equilibrado y completo: resumen mensual y anual.
- Modo completo: comparativa de las 10 sesiones recientes.
- Modo compacto: no muestra el panel estadístico.
- Los importes se etiquetan con su divisa; los periodos multidivisa indican que los importes permanecen separados.
- La presentación utiliza el tema y el layout responsive de la tarjeta.

## Validación
Las pruebas cubren agregaciones, costes parciales, ausencia de métricas, sesiones inválidas/en curso, divisas mixtas, costes completos, duraciones incoherentes y límite/orden de comparativas. Las pruebas Lovelace verifican modos de visualización, estadísticas mensuales/anuales y separación de divisas.
