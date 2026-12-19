# BIG-EXPANSION · Fase 3: consumo de batería en reposo

## Objetivo

Estimar la pérdida de batería mientras el vehículo permanece explícitamente aparcado, desconectado del cargador y sin una sesión de carga activa. La función no pretende sustituir una lectura directa del BMS.

## Fuentes necesarias

La función solo se activa cuando el perfil tiene configurados:

- Sensor binario de vehículo aparcado (ON mientras está aparcado).
- Sensor binario de cable conectado (debe indicar OFF).
- Sensor de carga activo (debe indicar OFF; ya es obligatorio en el perfil).
- Sensor de SOC en porcentaje.
- Capacidad de referencia de batería en kWh, opcional y necesaria únicamente para convertir la variación de SOC en kWh/día y potencia equivalente.

No se deduce que el coche esté aparcado a partir de potencia cero, ausencia de movimiento, presencia en el garaje ni autonomía. Si falta cualquiera de las señales de estado o el SOC, el análisis no produce una estimación. Sin capacidad configurada se mantiene la métrica primaria en puntos de SOC/día y se omiten las métricas energéticas.

## Muestreo y protección contra falsos positivos

- Los estados binarios deben estar disponibles y ser explícitos; el SOC debe ser válido, estar en % y tener una observación de origen de menos de dos horas.
- Cada observación se toma una sola vez por marca temporal de origen del sensor SOC; los polls repetidos no duplican muestras.
- La ventana se invalida al detectar vehículo en movimiento/no aparcado, cable conectado, carga activa, telemetría desconocida/caducada o una interrupción superior a dos horas o telemetría de SOC con más de dos horas.
- Un incremento del SOC superior a 0,5 puntos porcentuales reinicia la ventana para evitar interpretar recalibraciones del BMS como consumo negativo o mezclar periodos incompatibles.
- Se requieren al menos 6 horas para el indicador agregado, al menos 22 horas para publicar la ventana de 24 h y al menos 166 horas para publicar la ventana de 7 días; cada periodo requiere una caída neta mínima de 0,5 puntos de SOC.
- Se descartan tasas superiores a 10 puntos de SOC por día y se comprueba la frescura de la última observación al restaurar Home Assistant.
- Se conservan como máximo 2.100 observaciones, con un intervalo mínimo de cinco minutos, suficiente para cubrir más de siete días.
- Los sensores binarios deben publicar estados explícitos ON/OFF. No se aplica una caducidad por antigüedad a un estado binario estable, ya que muchos sensores solo actualizan su marca temporal cuando cambia el estado; unknown/unavailable rompe la continuidad.
- Un SOC con unidad incorrecta, valor fuera de rango o timestamp ausente también rompe la continuidad: nunca se unen observaciones válidas separadas por telemetría inválida.

## Métricas

Con la caída observada del SOC y la capacidad de referencia configurada, se calculan:

- SOC perdido por día (%/día), calculado de forma independiente para las ventanas de 24 h y 7 días.
- Estado de calidad por ventana: recopilando, por debajo de resolución, tasa no plausible, capacidad sin configurar o estimación disponible.
- Energía equivalente estimada (kWh/día).
- Potencia media equivalente (W).

Cuando existe capacidad de referencia, la energía se estima como capacidad × porcentaje perdido. Sin capacidad se publica únicamente la variación porcentual. La energía no es una medida eléctrica directa: puede incluir climatización, electrónica en espera, gestión térmica, variaciones de temperatura, equilibrado y recalibración del BMS. La interfaz lo identifica como estimación y no muestra cifras hasta superar los umbrales.

## Alertas configurables

- Umbral configurable de pérdida diaria de SOC, por defecto 1,0 puntos porcentuales/día. Un valor 0 desactiva las alertas.
- Se evalúan las ventanas disponibles de 24 horas y 7 días; basta con que una supere el umbral.
- Se genera una notificación persistente de Home Assistant por perfil, identificada de forma estable para evitar duplicados.
- El intervalo mínimo entre notificaciones es configurable de 1 a 168 horas (por defecto 24) y la última notificación se persiste para sobrevivir a reinicios.
- El aviso incluye ventana, tasa estimada y umbral, y recuerda que debe verificarse la telemetría y que no es una lectura directa del BMS.

## Home Assistant y Lovelace

- Nuevo sensor «Batería en reposo · Consumo estimado», expresado en kWh/día.
- Atributos con estado de recopilación, SOC/día, potencia equivalente, duración y número de observaciones, con resultados independientes para 24 h y 7 días.
- Lovelace muestra ambos periodos y mantiene el resultado agregado anterior para no romper dashboards existentes.
- La tarjeta Lovelace muestra el panel en modos equilibrado y completo, solo cuando están configurados los sensores de aparcado y cable.
- El editor permite seleccionar el sensor de vehículo aparcado; el sensor de cable desconectado reutiliza el mapping existente. El campo se declara de forma idéntica en `strings.json` y en ambas traducciones para mantener la validación de estructura.

## Compatibilidad

- No se cambia la máquina de estados ni la lógica de sesiones, energía, costes o finalización.
- No se presupone una capacidad ni una marca de vehículo.
- No se añaden GPS ni registros de trayectos.
- La telemetría detallada de carga y el histórico existente permanecen independientes.

## Validación

Pruebas de captura, frescura, continuidad, umbral temporal, capacidad, estados de reposo y renderizado Lovelace; CI completa y revisión funcional antes de dar la fase por cerrada.
