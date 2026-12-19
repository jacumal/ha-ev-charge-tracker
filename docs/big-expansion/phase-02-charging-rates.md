# BIG-EXPANSION · Fase 2: velocidad real de carga

## Objetivo

Mostrar la velocidad observada de incremento del SOC y de la autonomía indicada durante una sesión de carga, tanto como sensores nativos de Home Assistant como en la tarjeta Lovelace.

## Fuentes

- SOC: se reutiliza el sensor de batería ya configurado en el perfil.
- Autonomía: se reutiliza el sensor de autonomía indicada ya configurado. La lectura se normaliza a kilómetros.
- No se añaden entidades obligatorias ni dependencias de fabricante.

## Cálculo y fiabilidad

- La integración incorpora SOC y autonomía normalizada junto con sus marcas temporales de origen a las muestras de curva de la sesión.
- SOC/h y km/h se calculan mediante regresión lineal sobre las observaciones recientes (ventana máxima de 30 minutos); las muestras repetidas del mismo instante de origen se deduplican para evitar sobreponderar telemetría lenta.
- Se requieren al menos tres observaciones distribuidas durante cinco minutos como mínimo.
- La última observación debe ser reciente; se descartan valores ausentes, no numéricos, caducados, tasas negativas y resultados fuera de límites físicos conservadores.
- Los sensores solo publican valores durante una carga activa. En pausa, espera o sesión finalizada quedan sin valor.
- La autonomía indicada puede variar por el algoritmo del vehículo y las condiciones de conducción. km/h es una tendencia observada de la autonomía mostrada, no una medida directa de energía ni una promesa de kilómetros recuperados.

## Home Assistant y Lovelace

- Se crea el sensor `Velocidad de carga · SOC por hora` (`%/h`).
- Si el perfil tiene una entidad de autonomía configurada, se crea `Velocidad de carga · Autonomía por hora` (`km/h`).
- Ambos sensores se incorporan al descubrimiento de entidades de perfil y al editor de la tarjeta.
- Lovelace presenta los indicadores disponibles durante la carga activa, en los modos equilibrado y completo, respetando la composición compacta y responsive existente.

## Compatibilidad

- No se altera la máquina de estados, el cálculo de energía, los costes, la finalización ni el histórico.
- No se presupone capacidad de batería ni potencia específica de una marca.
- No se añade GPS ni registro de trayectos.
