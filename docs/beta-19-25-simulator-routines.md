# ChargeTrack Beta 19.25 — Rutinas de prueba del simulador

Este procedimiento recoge las secuencias validadas durante las pruebas de la Beta 19.24 en el LAB. Está pensado para el simulador de Home Assistant, no para controlar físicamente el Leapmotor ni el wallbox.

## Entidades conocidas del simulador

- `input_boolean.ct_simulador_cargando` → control de carga principal.
- `input_boolean.ct_simulador_confirmacion_carga` → control de la segunda confirmación.
- `input_boolean.ct_simulador_carga_completada` → señal explícita de fin de vehículo.
- `input_boolean.ct_simulador_cable_conectado` → conexión del cable.
- `binary_sensor.ct_simulador_cargando` → estado principal consumido por ChargeTrack.
- `binary_sensor.ct_simulador_confirmacion` → segunda confirmación consumida por ChargeTrack.
- `binary_sensor.ct_simulador_completada` → señal de fin consumida por ChargeTrack.
- `sensor.garaje_ct_simulador_energia_acumulada` → contador de energía acumulada (integral de Riemann).

Los sensores SOC, potencia, energía de sesión, autonomía y odómetro son entidades plantilla/ayudantes del simulador. Sus identificadores concretos deben conservarse tal como estén configurados en el LAB.

## Reglas que evitan falsos diagnósticos

1. Las dos señales de carga deben tener observaciones explícitas y recientes `on`/`off`; la integración considera caducadas las lecturas binarias con más de 300 segundos.
2. La señal de carga completada debe estar `on` y tener menos de 300 segundos cuando se utilice como motivo de finalización.
3. Para aceptar el fin del vehículo, SOC y energía también deben ser válidos y recientes, y la sesión debe tener `energy_valid: true`.
4. La potencia debe estar en cero o por debajo del umbral de carga (0,05 kW). La energía debe permanecer estable durante 120 segundos.
5. No basta con llamar a `homeassistant.update_entity` sobre una plantilla si su estado no cambia y Home Assistant no renueva su marca de observación. En el simulador, forzar una transición controlada del helper subyacente OFF→ON/OFF es lo que ha permitido renovar las marcas.
6. No reiniciar ni poner a cero el sensor acumulado de Riemann entre inicio, pausa y fin. No falsear SOC ni odómetro para provocar el cierre.

## Rutina A — Inicio de carga

1. Verificar que no existe una sesión activa anterior sin resolver. Si hay una sesión pendiente, no iniciar otra prueba encima.
2. Registrar el SOC inicial real del simulador en el helper numérico SOC. Registrar también la lectura inicial del odómetro.
3. Dejar `input_boolean.ct_simulador_carga_completada` en `off`.
4. Dejar el cable conectado: `input_boolean.ct_simulador_cable_conectado` en `on`.
5. Activar primero `input_boolean.ct_simulador_confirmacion_carga` (`on`) y después `input_boolean.ct_simulador_cargando` (`on`). Esto genera observaciones recientes para ambas señales de carga.
6. Establecer potencia de simulación por encima de 0,05 kW y hacer que el contador de energía de sesión aumente. El acumulado de Riemann debe aumentar de forma coherente.
7. Verificar en Estados que `binary_sensor.ct_simulador_confirmacion` y `binary_sensor.ct_simulador_cargando` están `on`, y que la energía de sesión empieza a crecer.
8. En ChargeTrack, comprobar que el estado pasa a «Cargando», que se crea una sola sesión y que `energy_valid` acaba en `true` tras observar un incremento real del contador.

## Rutina B — Pausa y reanudación

### Pausar

1. Llevar primero la potencia simulada a `0.0 kW`.
2. Mantener `input_boolean.ct_simulador_carga_completada` en `off`: una pausa no es un fin de vehículo.
3. Poner `input_boolean.ct_simulador_cargando` en `off`.
4. Poner `input_boolean.ct_simulador_confirmacion_carga` en `off`.
5. Comprobar que ambos sensores binarios derivados muestran `off` con marcas de observación recientes. ChargeTrack puede mostrar «Carga detenida / pendiente de confirmación»; no debe consolidar porque todavía no hay objetivo, señal de fin ni odómetro posterior al inicio.
6. No reiniciar la energía acumulada, no borrar la sesión y no marcar la carga como completada.

### Reanudar la misma sesión

1. Mantener el mismo SOC inicial y el mismo acumulado de energía; no crear un nuevo baseline.
2. Dejar la señal de carga completada en `off`.
3. Activar `input_boolean.ct_simulador_confirmacion_carga` (`on`) y después `input_boolean.ct_simulador_cargando` (`on`).
4. Volver a aplicar potencia superior a 0,05 kW y continuar incrementando el contador de energía.
5. Verificar que ChargeTrack recupera la sesión existente y que `started_at` no cambia. La energía y el coste deben continuar acumulándose en esa misma sesión.

## Rutina C — Final de carga

1. Actualizar primero la telemetría final: SOC real, odómetro y energía acumulada. Asegurarse de que el sensor SOC tiene unidad `%`, el odómetro `km` y energía `kWh`.
2. Poner la potencia simulada en `0.0 kW` y confirmar que su entidad refleja cero.
3. Poner `input_boolean.ct_simulador_cargando` en `off`.
4. Poner `input_boolean.ct_simulador_confirmacion_carga` en `off`.
5. Comprobar que los dos sensores derivados están `off` y sus observaciones tienen menos de 300 segundos.
6. Como último paso, poner `input_boolean.ct_simulador_carga_completada` en `on`. Comprobar que `binary_sensor.ct_simulador_completada` también está `on` y reciente.
7. No volver a incrementar ni resetear el contador de energía. Mantener SOC, energía y señal de finalización disponibles.
8. Esperar al menos 120 segundos desde la última muestra de energía. Durante ese periodo, la energía debe permanecer estable y la potencia en cero.
9. Confirmar en el sensor Histórico de cargas del perfil que `current_session` pasa a `null`, `latest_session.status` es `completed` y `finalization_reason` es `vehicle_complete`.

## Si no finaliza

Consultar `configured_source_diagnostics` del sensor Histórico de cargas y revisar en este orden:

1. `charging_state` y `vehicle_charging_state`: ambos `off`, `valid`, edad ≤300 s.
2. `charge_complete`: `on`, `valid`, edad ≤300 s.
3. `battery_soc`: `valid`, valor entre 0 y 100, edad ≤300 s para la comprobación de finalización.
4. `energy_counter`: `valid`, unidad compatible, edad ≤300 s.
5. `current_session.energy_valid`: `true`.
6. Potencia ≤0,05 kW y `last_energy_sample_at` con al menos 120 s de antigüedad.

No alternar repetidamente los helpers al azar. Actualizar únicamente la señal que esté caducada o inválida, renovando el helper subyacente que la alimenta. Si se ha perdido la marca de tiempo, actualizarla antes de que caduquen las otras señales, siempre respetando la ventana de 300 segundos.
