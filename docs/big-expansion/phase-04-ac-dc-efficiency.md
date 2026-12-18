# BIG-EXPANSION · Fase 4: eficiencia AC/DC y pérdidas energéticas

## Objetivo

Comparar la energía medida en el lado del cargador (AC) con la energía almacenada en la batería (DC), exponer la eficiencia de la sesión y estimar las pérdidas. La integración no debe aplicar un porcentaje fijo de eficiencia ni presentar una estimación como una medición directa.

## Fuentes y método

- Energía AC: contador de energía de sesión ya configurado en el perfil y medido por el cargador/EVSE, normalizado a kWh.
- Energía DC: estimación mediante capacidad de referencia configurada × variación observada del SOC durante la sesión.
- SOC: sensor de batería ya configurado, con SOC inicial congelado y SOC final únicamente al consolidar la sesión.
- Capacidad: valor de referencia opcional configurado por el usuario; no se presupone una capacidad ni una marca de vehículo.

La estimación DC se calcula como:

`E_DC = capacidad_referencia × (SOC_final − SOC_inicial) / 100`

`eficiencia = E_DC / E_AC × 100`

`pérdidas = E_AC − E_DC`

No se utiliza `battery_charging_efficiency` ni el 90 % histórico de la estimación de SOH para este cálculo.

## Calidad y estados

- No se calcula sin energía AC válida, SOC inicial/final válidos y capacidad de referencia positiva.
- Se exige una variación de SOC mínima de 0,5 puntos porcentuales.
- Si la energía DC estimada supera la energía AC medida, el resultado se marca como inconsistente y no se publican eficiencia ni pérdidas negativas.
- Durante la sesión se muestra una estimación provisional usando la última observación de SOC; el SOC final de la sesión permanece sin consolidar.
- Tras consolidar, el resultado queda asociado a la sesión del histórico.
- La cifra DC, la eficiencia y las pérdidas se identifican explícitamente como estimaciones basadas en SOC y capacidad; pueden verse afectadas por resolución del SOC, temperatura, capacidad de referencia y comportamiento del BMS.

## Home Assistant y Lovelace

Nuevos sensores nativos:
- Energía DC almacenada estimada (kWh).
- Pérdidas energéticas estimadas (kWh).
- Eficiencia de carga AC/DC estimada (%).

La energía AC medida se sigue exponiendo mediante el sensor existente de energía de carga. El histórico incluye el objeto `energy_efficiency` por sesión y la tarjeta muestra el desglose AC, DC, pérdidas y eficiencia en los modos equilibrado y completo, con diseño responsive.

## Límites de esta entrega

Esta implementación usa el método SOC × capacidad como estimación DC. No existe todavía un mapping configurable para un contador DC/BMS directo; si se incorpora más adelante, deberá tener semántica explícita de energía de sesión o contador acumulativo y prioridad sobre la estimación, sin cambiar la máquina de estados ni la energía AC autoritativa.

## Validación

Pruebas unitarias de cálculo, ausencia de datos, resolución mínima y resultados físicamente inconsistentes; pruebas de sensores nativos y renderizado Lovelace; CI completa y revisión de regresiones antes de cerrar la fase.
