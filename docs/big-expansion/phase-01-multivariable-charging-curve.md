# BIG-EXPANSION · Fase 1: curva de carga multivariable

## Objetivo

Ofrecer en la tarjeta Lovelace una curva temporal de la sesión activa o de la última sesión consolidada, combinando las variables de batería y cargador que el perfil ya tenga configuradas.

## Fuentes de datos

No se añaden sensores de marca ni se requieren entidades nuevas para esta fase. Se reutilizan las asignaciones del perfil de ChargeTrack:

- SOC: entidad configurada como sensor de batería.
- Potencia: entidad de potencia instantánea ya configurada.
- Energía: contador de energía de sesión o acumulado ya configurado; el coordinador transforma el contador en energía entregada a la sesión.

Cada muestra puede contener `soc_pct`, `power_kw` y `energy_kwh`. Las variables se omiten individualmente si la entidad no existe, la unidad no es válida o la lectura está caducada. No se fabrican valores para completar una serie.

## Captura y persistencia

- Se captura una muestra al iniciar la sesión y después con una cadencia limitada por `POWER_SAMPLE_INTERVAL_SECONDS`.
- Los cambios de estado pueden provocar una muestra inmediata; al detectar el final se conserva una última observación.
- El máximo es de 1.500 muestras por sesión.
- Se conservan las curvas detalladas de las 20 sesiones consolidadas más recientes.
- Los resúmenes históricos anteriores mantienen sus datos y fechas; únicamente se descarta el detalle de curva antiguo para limitar el almacenamiento.
- Las muestras de curva son independientes de `power_samples`, que continúa dedicado a la distribución tarifaria y al aprendizaje de potencia.

## Lovelace

La tarjeta presenta tres series independientes, cuando existe información suficiente:

1. Batería (SOC, %).
2. Potencia instantánea (kW).
3. Energía entregada acumulada (kWh).

Todas comparten el eje temporal, pero cada serie utiliza su propia escala vertical. Se muestran el rango observado y el último valor para evitar comparar visualmente magnitudes con unidades diferentes. La curva aparece en los modos equilibrado y completo, y se omite en modo compacto.

La tarjeta consume `current_session` o `latest_session` desde los atributos del sensor de histórico; no requiere seleccionar manualmente entidades adicionales en el editor Lovelace.

## Compatibilidad y límites

- No se cambia la máquina de estados ni la lógica de inicio, pausa, finalización o consolidación.
- No se cambia la energía autoritativa del contador ni la lógica de costes.
- La ausencia de potencia no impide mostrar SOC o energía.
- La ausencia de SOC no impide mostrar potencia o energía.
- Los datos de sesiones históricas previas a esta mejora no se reconstruyen retroactivamente.
- No se incorpora GPS ni registro de trayectos.

## Validación

- Pruebas unitarias de captura, frescura, cadencia y retención.
- Pruebas de Lovelace para series disponibles y ausencia de telemetría.
- CI completa de Home Assistant, JavaScript, responsive y regresiones antes de considerar cerrada esta fase.
