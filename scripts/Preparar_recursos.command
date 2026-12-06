#!/bin/sh
# This file is placed beside the application in the ZIP.
set -eu
cd "$(dirname "$0")"
echo 'PokéArchivo: preparación local del catálogo y OCR.'
echo 'No se solicitan cuentas, escaneos, colección ni claves.'
echo 'Se descargan metadatos públicos desde GitHub; Intel descarga también tessdata.'
"./PokeArchivo.app/Contents/MacOS/PokeArchivo" --prepare-resources
echo 'Listo. Abre PokeArchivo.app desde esta carpeta.'
