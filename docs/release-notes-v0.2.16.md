# ChargeTrack v0.2.16

## Correcciones
- Corrige la persistencia del sensor opcional «Carga completada del vehículo»: al eliminarlo desde el selector y guardar, permanece vacío al reabrir la configuración.
- Corrige las etiquetas y explicaciones de los sensores de consumo en español e inglés. El odómetro deja de aparecer como opcional; el promedio de seis semanas queda identificado como opcional.
- Suaviza el consumo histórico mediante una ventana móvil ponderada por distancia para evitar picos irreales en días con pocos kilómetros. La ventana requiere al menos 20 km y se reinicia ante huecos o reinicios de contadores.

## Validación
- Pruebas de regresión del flujo de opciones y persistencia de selectores.
- Pruebas de localización de etiquetas y descripciones.
- Pruebas de cálculo del consumo histórico, intervalos cortos, huecos y reinicios.
- Validación completa de Home Assistant, HACS y frontend responsive.
