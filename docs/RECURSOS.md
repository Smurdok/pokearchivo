# Recursos independientes

La app no incluye ni busca recursos de otra instalación. Cada usuario genera los suyos, en un directorio separado de su colección.

| Recurso | Origen fijado | Verificación | Obligatorio |
|---|---|---|---|
| `tcgdex-catalog-v3.json` | TCGdex commit f4c5c759a18d154fba6de71d96c49a56eac73602 | SHA-256 ef3f341a5f423e06dac85958b8cab2800ade0e00394db74016e9be781d655ade, serialización canónica, 56.194 entradas | Sí |
| `tessdata-intel/{eng,spa,jpn}.traineddata` y LICENSE | Tesseract tessdata_fast 4.1.0 | SHA-256 individual en `backend/application/public_resources.py` | Solo Intel |
| `dinov2s-ft-v1.onnx` | Pokeum v2.0.1 | SHA-256 a9d4ddb5f5df122cda7c833b1d5617ac75b044df42ef2671374ebf30475bce7c | No, opcional |
| `visual-index-v4.npz` | Construcción independiente con referencias autorizadas | Versión de modelo y catálogo, huellas y validación del índice | No |

La descarga predeterminada usa HTTPS con TLS verificado. El archivo de fuente de TCGdex se procesa en temporal; se extraen únicamente metadatos TypeScript sin ejecutar código y se genera un JSON. El temporal se elimina; no se conservan ilustraciones. Nunca se envía información de la colección a estas fuentes. La actualización de versión exige revisar fuente, licencia, hash y prueba.

La app compilada usa la carpeta `PokeArchivo-resources/` junto a ella. El clon de desarrollo usa `build/PokeArchivo-resources/`. No uses la carpeta de una colección como destino.

### Índice visual opcional de desarrollo

El motor de identificación por datos impresos funciona sin índice visual. Se conserva el adaptador visual para experimentos autorizados, pero no se publica ningún índice ni referencia derivada del desarrollador. Solo si tienes derecho a usar las imágenes de referencia, puedes solicitar `--visual-model`. El modelo por sí solo no activa el índice.

El código `scripts/visual_reference.py` es una herramienta opcional que solicita una selección acotada de referencias al proveedor por IDs de catálogo; respeta los derechos y condiciones del proveedor antes de ejecutarla. No uses tu biblioteca privada como corpus de referencia publicado. Los scripts de construcción de índice reciben carpetas con manifest de referencias y verifican huellas. Los archivos generados se mantienen en build/ y fuera del repo. No redistribuir las referencias ni el índice sin revisar derechos.

Consulta THIRD_PARTY_NOTICES.md. 

Ejemplo opcional (sustituye `30th` y el idioma por la expansión autorizada, y usa una carpeta nueva por selección):

```sh
sh scripts/prepare_resources.sh --visual-model
.venv/bin/python -m scripts.visual_reference build/PokeArchivo-resources/tcgdex-catalog-v3.json build/reference-authorized --expansion 30th --language en --limit 32
.venv/bin/python -m scripts.build_visual_index build/PokeArchivo-resources/visual-index-v4.npz build/reference-authorized
```

Para una app ya compilada, el índice construido de forma independiente y su modelo compatible pueden colocarse en su carpeta `PokeArchivo-resources/`. El instalador básico no incluye ninguno de los dos. La descarga opcional del modelo también puede solicitarse con `PokeArchivo.app/Contents/MacOS/PokeArchivo --prepare-resources --visual-model` desde la carpeta de la app. No se ha validado la cobertura de un índice nuevo en esta beta.
