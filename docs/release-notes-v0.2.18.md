# ChargeTrack v0.2.18

## 📊 Mejoras en el histórico de consumo

- Corregido el bloqueo de la gráfica de evolución del consumo cuando Home Assistant actualiza sus datos mientras se consulta el histórico.
- Mejorada la gestión de errores de Recorder para evitar que la tarjeta permanezca indefinidamente en «Consultando estadísticas de Home Assistant…».
- La carga del histórico se libera correctamente cuando una consulta falla, permitiendo nuevos intentos.
- Preservada la protección frente a respuestas de consultas antiguas o sustituidas.

## 🛡️ Validación y estabilidad

- Añadidas pruebas de regresión para cambios de estado de Home Assistant durante consultas de Recorder.
- Corregido un bloqueo en el test de regresión que podía dejar promesas pendientes.
- CI de integración completada correctamente tras la fusión en `main`.
- Cambios acotados al comportamiento de la gráfica de consumo, sin modificar la lógica de sesiones, SOC, energía, costes ni persistencia.

**Versión:** `0.2.18`
