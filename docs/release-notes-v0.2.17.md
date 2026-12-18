# ChargeTrack v0.2.17

## Mejoras del histórico y las gráficas
- Añade la fecha y hora de finalización de cada carga consolidada en el histórico, manteniendo la fecha de inicio y el resumen SOC.
- Añade escala vertical derecha para los kilómetros en la gráfica de evolución del consumo.
- Añade marcadores visibles en cada punto de las series de consumo real, media de seis semanas y kilómetros para facilitar la lectura de los datos.

## Configuración
- Añade un selector de periodo independiente para la gráfica de evolución del consumo en el editor de Lovelace.
- Corrige el tratamiento de selectores opcionales de sensores: al borrar una entidad, un payload que omite el campo ya no recupera el valor anterior.
- Evita que las entidades opcionales borradas reaparezcan como sugerencias heredadas de la configuración anterior. Se mantienen los sensores necesarios para el método de finalización seleccionado.

## Validación
- Pruebas de regresión para la persistencia de selectores opcionales.
- Validación de sintaxis Python y JavaScript, pruebas de comportamiento y pruebas visuales responsive.
- Versiones de integración y tarjeta sincronizadas en v0.2.17.
