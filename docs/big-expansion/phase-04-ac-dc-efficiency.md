# BIG-EXPANSION · Fase 4: eficiencia AC/DC y pérdidas energéticas

## Objetivo

Comparar la energía medida en el lado del cargador (AC) con la energía almacenada en la batería (DC), exponer la eficiencia de la sesión y estimar las pérdidas. ChargeTrack no debe aplicar un porcentaje fijo de eficiencia ni presentar una estimación como si fuera una medición directa.

## Fuentes y prioridad

- **Energía AC:** contador de energía de sesión ya configurado en el perfil y medido por el cargador/EVSE, normalizado a kWh.
- **Energía DC directa (opcional):** nueva entidad de sensor seleccionable en el perfil. Debe representar energía almacenada en la batería durante la carga, en Wh o kWh. Se admite modo de sesión (el contador se reinicia en cada carga) o acumulativo (contador total).
- **Estimación DC de respaldo:** si no hay una lectura DC directa válida, se estima mediante capacidad de referencia configurada × variación observada del SOC durante la sesión.
- **SOC:** sensor de batería ya configurado, con SOC inicial congelado y SOC final únicamente al consolidar la sesión.
- **Capacidad:** valor de referencia opcional configurado por el usuario; no se presupone una capacidad ni una marca de vehículo.

La lectura DC directa tiene prioridad cuando es válida. Si no está configurada o no ofrece un valor de sesión válido, se usa la estimación por SOC y capacidad.

## Fórmulas

Estimación DC:

`E_DC = capacidad_referencia × (SOC_final − SOC_inicial) / 100`

Eficiencia:

`eficiencia = E_DC / E_AC × 100`

Pérdidas:

`pérdidas = E_AC − E_DC`

No se utiliza `battery_charging_efficiency` ni el 90 % histórico de la estimación de SOH para este cálculo.

## Calidad y estados

- No se calcula sin energía AC válida.
- El método estimado requiere SOC inicial/final válidos, capacidad de referencia positiva y una variación mínima de 0,5 puntos porcentuales.
- El método directo usa el contador DC configurado y su modo de contador; los reinicios nunca producen deltas negativos.
- Si la energía DC supera la energía AC medida, el resultado se marca como inconsistente y no se publican eficiencia ni pérdidas negativas.
- Durante la sesión se muestra una estimación provisional usando la última observación de SOC o la lectura DC directa; el SOC final de la sesión permanece sin consolidar.
- Tras consolidar, el resultado queda asociado a la sesión del histórico.
- La interfaz identifica si DC es medida o estimada. La estimación SOC × capacidad puede verse afectada por resolución del SOC, temperatura, capacidad de referencia y comportamiento del BMS.

## Home Assistant y Lovelace

Nuevos sensores nativos:
- Energía DC almacenada (kWh).
- Pérdidas energéticas calculadas (kWh).
- Eficiencia de carga AC/DC (%).

La energía AC medida se sigue exponiendo mediante el sensor existente de energía de carga. El histórico incluye el objeto `energy_efficiency` por sesión y la tarjeta muestra el desglose AC, DC, pérdidas y eficiencia en los modos equilibrado y completo, con diseño responsive. El editor de perfil permite seleccionar el sensor DC y especificar si es de sesión o acumulativo.

## Compatibilidad

- No se cambia la energía AC autoritativa, los costes, la máquina de estados ni la lógica de consolidación.
- El sensor DC es opcional; sin él se utiliza el método estimado si hay capacidad y SOC suficientes.
- No se presupone una marca, química ni capacidad de batería.

## Validación

Pruebas unitarias de cálculo directo y estimado, resets del contador, ausencia de datos, resolución mínima y resultados físicamente inconsistentes; pruebas de sensores nativos, configuración y renderizado Lovelace; CI completa y revisión de regresiones antes de dar la fase por cerrada.
