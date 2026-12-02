# ChargeTrack — galería local de vehículos

Esta carpeta contiene exclusivamente los renders que pueden seleccionarse en la tarjeta, además de la imagen genérica.

## Requisitos para incorporar un vehículo
- PNG RGBA, lienzo 1200 × 675 px.
- Vista exterior frontal tres cuartos, mostrando frontal y un lateral.
- Morro orientado hacia la derecha.
- Vehículo completo, centrado y sin recortes.
- Fondo transparente real, sin damero dibujado.
- Escala homogénea: coche ocupando aproximadamente el 80–90 % del ancho y ruedas a una altura comparable.
- Puerto de carga visible cuando sea posible.
- Sin fondos fotográficos, marcas de agua ni textos.

## Selector de la tarjeta
El selector se genera únicamente a partir de las entradas de vehicle_catalog.json que apuntan a un archivo local válido. No se mantiene una lista general de marcas/modelos. Los modelos sin imagen no aparecen.

Al final del selector se muestra la opción fija **Vehículo genérico**.

## Incorporar un nuevo render
1. Añadir el PNG a esta carpeta.
2. Añadir su marca, modelo, carrocería y ruta exacta en vehicle_catalog.json.
3. Comprobar que el archivo existe, tiene transparencia y se carga en la tarjeta.
4. Añadir la información de procedencia y licencia a la documentación del proyecto.
5. Ejecutar todas las pruebas y revisar la imagen en Home Assistant antes de publicar.

## Licencias y procedencia
Los renders incluidos en el catálogo actual son recreaciones generadas mediante Google Gemini a partir de instrucciones del proyecto. No se presentan como imágenes oficiales ni se afirma que estén autorizadas por los fabricantes. La generación mediante IA no elimina posibles derechos sobre marcas, diseños industriales o elementos distintivos representados. No declarar una licencia de terceros ni asumir que la redistribución está libre de reclamaciones. Los derechos sobre el contenido generado y los derechos sobre el vehículo representado son cuestiones distintas.
