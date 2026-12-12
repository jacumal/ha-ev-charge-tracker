# ChargeTrack — imágenes de vehículos y estados

## Galería incluida

El selector de ChargeTrack muestra únicamente los modelos que tienen un render integrado en `custom_components/ev_charge_tracker/frontend/vehicle-images`, además de la opción **Vehículo genérico**. El catálogo se mantiene en `vehicle_catalog.json` y debe apuntar a archivos locales incluidos en la integración.

Para añadir otro modelo:

1. Incorporar el render del vehículo en la carpeta de imágenes.
2. Mantener el estándar visual de tamaño, orientación y transparencia.
3. Añadir una entrada al catálogo con marca, modelo, carrocería y ruta local exacta.
4. Verificar que el archivo existe y se puede decodificar.
5. Documentar autor, fuente y licencia o autorización de redistribución.

No se admiten rutas externas, URLs de Wikimedia ni imágenes personales cargadas por el usuario.

## Estándar visual

- Render exterior frontal tres cuartos, con frontal y un lateral visibles.
- Morro orientado hacia la derecha.
- Vehículo completo, sin recortes y centrado.
- Fondo transparente real (canal alfa).
- PNG con lienzo de 1200 × 675 px.
- Vehículo ocupando aproximadamente el 80–90 % del ancho, con altura de ruedas y escala comparables entre modelos.
- Sin fondos fotográficos, dameros dibujados, marcas de agua ni textos.

## Estados animados

Los indicadores de conexión y carga son GIFs locales e independientes del render fijo del vehículo. Se sirven desde `/ev_charge_tracker/state-gifs/` y cubren:

- `disconnected.gif`: cable desconectado.
- `connected.gif`: conectado, sin transferencia activa.
- `charging.gif`: carga en curso.
- `completed.gif`: carga finalizada.
- `error.gif`: estado que requiere atención o señales contradictorias.
- `unavailable.gif`: sensor ausente, desconocido o no disponible.

Los GIFs no sustituyen los sensores de Home Assistant: solo representan el estado que calcula la integración.

## Procedencia y derechos

Las imágenes de vehículos incluidas actualmente en la galería de ChargeTrack son recreaciones visuales generadas mediante inteligencia artificial con Google Gemini a partir de instrucciones del proyecto. No se han incorporado deliberadamente fotografías oficiales de fabricantes ni se afirma que las imágenes sean recursos oficiales, estén autorizadas por los fabricantes o se encuentren libres de derechos de terceros.

La generación mediante IA no implica por sí misma la adquisición de derechos sobre las marcas, los diseños industriales ni otros elementos protegidos que puedan quedar representados. Los nombres comerciales, marcas y diseños de vehículos pertenecen a sus respectivos titulares. Las imágenes se utilizan como elementos ilustrativos de la interfaz de Home Assistant; ChargeTrack no está afiliado a los fabricantes ni cuenta con su respaldo.

En el catálogo JSON, cada imagen debe identificarse con su procedencia generada por IA y con una nota que no afirme una licencia de terceros. Esta identificación aporta transparencia, pero no sustituye la revisión de derechos ni constituye una garantía de ausencia de reclamaciones. Antes de redistribuir nuevas imágenes, revisar que no incorporen logotipos, emblemas, marcas de agua ni elementos gráficos ajenos innecesarios.



Para cada render incluido, conservar:

- modelo y ruta del archivo;
- autor/creador;
- URL de origen o evidencia de creación propia;
- licencia exacta y URL de licencia, o autorización de uso;
- atribución exigida;
- fecha de incorporación y revisión.

No asumir que una licencia de un archivo 3D concede automáticamente derechos sobre marcas, diseños o elementos protegidos del vehículo. Si la procedencia o los derechos no están claros, no declarar la imagen como validada para redistribución.
