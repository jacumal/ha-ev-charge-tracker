# Guía rápida de ChargeTrack

[Inicio](../README.es.md) · [English](quick-start-en.md) · [Manual ilustrado](user-guide-es.md)

ChargeTrack utiliza entidades de Home Assistant de otras integraciones. No se conecta directamente al vehículo o al cargador, ni ordena iniciar o detener una carga.

## Instalar

1. En Ajustes → Marketplace → Añadir desde enlace, introduce https://github.com/jacumal/ha-ev-charge-tracker, categoría Integración. En HACS compatible, utiliza Repositorios personalizados. La versión mínima actualmente validada de HA es 2026.12.2.
2. Ajustes → Dispositivos y servicios → Añadir integración → ChargeTrack. Reinicia HA si te lo solicita al actualizar.
3. Crea un perfil vehículo/cargador, selecciona sensores y añade la tarjeta ChargeTrack al dashboard. Selecciona el perfil. La tarjeta se registra automáticamente cuando el frontend está activo y los recursos antiguos de ChargeTrack gestionados desde la interfaz se actualizan sin crear ni eliminar entradas. Reinicia HA si te lo solicita al actualizar y recarga el navegador; no debes cambiar versiones manualmente. Si previamente añadiste el recurso en YAML, elimina esa entrada antigua una única vez para evitar duplicados en caché; ChargeTrack no edita YAML.

## Configurar sensores por función

| Función | Tipo de sensor y unidades | ¿Necesario? |
| --- | --- | --- |
| Estado carga doméstica | Sensor binario de transferencia on/off | Sí |
| Energía entregada | Contador del cargador, kWh/Wh de sesión o acumulado | Sí |
| Cable conectado | Sensor binario | Recomendado; necesario para clasificar pública |
| Potencia del cargador | W/kW | Recomendado |
| Batería y objetivo | SOC del vehículo 0–100 % | SOC obligatorio en modo odómetro; objetivo opcional |
| Odómetro | km/mi acumulados | Modo odómetro |
| Señales públicas AC/DC | Estado de carga y cable del vehículo | Para cargas públicas |
| SOC/potencia públicos | % y kW/W | Curva y previsión pública |
| Energía del cargador público | Contador independiente o ticket | Eficiencia y €/kWh públicos |
| Consumo, autonomía, BMS SoH | Sensores específicos opcionales | Analítica |

Selecciona el modo de cierre: **Por odómetro** (fin físico más movimiento), **Por cargador** (fin confirmado) o **Manual** (confirmación explícita). Elige contador de sesión si se reinicia al cargar o acumulativo si no se reinicia. No uses la potencia del cargador doméstico para identificar una carga pública.

Configura los sensores una sola vez desde las opciones de la integración. En consumo, indica si el contador corresponde al consumo del vehículo o a la energía de recarga. El SOC derivado no es una medición; la salud de batería necesita muestras comparables o un sensor BMS SoH real (opcional).

## Resultado y resolución de problemas

- Los sensores lentos pueden mantener una carga pública abierta hasta confirmar el fin; los valores antiguos válidos se señalan.
- Una sesión en pausa no suma tiempo efectivo de carga; una sesión conectada no está necesariamente cargando.
- En el histórico se puede corregir ubicación, AC/DC, energía del ticket y coste si el usuario tiene permisos de lectura y control del histórico. No se sobrescriben las mediciones originales.
- En reposo, «sin consumo detectable» no significa ausencia física de pérdidas.
- Si no aparece la tarjeta tras actualizar, recarga el navegador, verifica que ChargeTrack está cargado y revisa perfil y unidad de sensores.
- Para incidencias: Ajustes → Dispositivos y servicios → ChargeTrack → menú → Descargar diagnósticos. Revisa el resumen antes de adjuntarlo y no publiques credenciales ni datos domésticos identificables.
