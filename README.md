# PokéArchivo

![Flujo ilustrado: importar, revisar, organizar](site/assets/flow.svg)

**Organiza tus cartas digitalizadas en tu Mac.** Una aplicación de escritorio en español, sin cuenta ni suscripción obligatoria. Importa PDF de una carta por página o imágenes, revisa sugerencias de impresión y expansión, archiva ejemplares en carpetas propias y exporta inventarios.

Proyecto independiente, no afiliado a The Pokémon Company. Beta de desarrollo, sin promesas de identificación infalible ni valoración certificada.

[Página web](https://smurdok.github.io/pokearchivo/) · [Descargar la beta](https://github.com/Smurdok/pokearchivo/releases/tag/v0.1.0-beta.1)

## Dos maneras de usarlo

| Quiero… | Qué hago |
|---|---|
| Usar la app sin programar | Descarga el ZIP de tu arquitectura en [Releases](https://github.com/Smurdok/pokearchivo/releases). Extrae la carpeta completa y abre `Preparar_recursos.command` una vez. Después abre `PokeArchivo.app`. |
| Crear mi propia versión | Clona o haz fork del repositorio, instala dependencias gratuitas, genera tus recursos y compila. Puedes hacerlo con Codex u otro agente de desarrollo. |

### Compatibilidad prevista

| Arquitectura | macOS mínimo técnico | Estado de estos paquetes |
|---|---|---|
| Apple Silicon ARM64 | 15.0 | Candidato de beta para pruebas |
| Intel x86_64 | 15.7 | Candidato de beta; requiere prueba en Intel físico |
| MacBook Neo A18 Pro | ARM64 | Usar el mismo objetivo ARM64; aceptación física pendiente |

Los paquetes están firmados ad hoc, no notarizados. No desactives las protecciones de macOS. Si hay advertencias de daño o malware, detente. Consulta [la guía de instalación](docs/INSTALACION.md) y [Apple](https://support.apple.com/es-mx/102445).

## Compilar desde un clon limpio

Requisitos de desarrollo: macOS compatible, Git, [CPython 3.12](https://www.python.org/downloads/macos/) nativo de tu arquitectura y las herramientas de línea de comandos de Xcode (`xcode-select --install` si faltan). No se requiere Node, Homebrew, Docker, cuenta de API ni suscripción.

Abre Terminal y clona el repositorio de la comunidad. También puedes copiar el enlace desde **Code → HTTPS**.

```sh
git clone https://github.com/Smurdok/pokearchivo.git
cd pokearchivo
sh scripts/setup_macos.sh
sh scripts/prepare_resources.sh
.venv/bin/python -m unittest discover -s tests -v
sh scripts/build_product.sh
```

El primer script crea el entorno virtual e instala wheels fijados por SHA-256. El segundo descarga metadatos públicos fijados y genera el catálogo local. Solo en Intel descarga también OCR inglés, español y japonés. No descarga escaneos ni usa la colección de nadie. El build compila el OCR nativo y crea `build/public-dist-<arquitectura>/PokeArchivo.app`.

Para probar la app compilada con los recursos que acabas de preparar:

```sh
ARCH=$(uname -m)
build/public-dist-$ARCH/PokeArchivo.app/Contents/MacOS/PokeArchivo --resources "$PWD/build/PokeArchivo-resources" --self-test
```

Para ejecutar desde fuente después del build (usa una colección temporal nueva):

```sh
.venv/bin/python -m desktop.product
```

Para empaquetar una distribución propia, sin incluir ningún recurso ni colección:

```sh
sh scripts/package_release.sh
```

El ZIP se genera en `build/releases/`. Su script de preparación se ejecuta con el Python incluido en la app. El destinatario no necesita instalar Python ni Xcode.

## Recursos: cada persona prepara los suyos

- Catálogo de TCGdex, versión fija y generado de forma determinista.
- Apple Vision local. En Intel, OCR alternativo Tesseract con datos verificados.
- El modelo visual Pokeum es opcional. `sh scripts/prepare_resources.sh --visual-model` lo descarga con SHA-256 fijado. De forma predeterminada **no se crea un índice visual ni se descargan ilustraciones oficiales**. El OCR impreso y la revisión manual funcionan sin índice visual. Ver [Recursos e índice opcional](docs/RECURSOS.md).

El repositorio solo incluye código, documentación y fixtures sintéticos. El catálogo se genera en `build/PokeArchivo-resources/`; los usuarios de una app compilada lo generan en `PokeArchivo-resources/` junto a la app.

## Estructura

| Ruta | Responsabilidad |
|---|---|
| `backend/domain/` | Modos y reglas |
| `backend/application/` | Casos de uso, reconocimiento, exportaciones y recursos |
| `backend/adapters/` | PDFium, imágenes, catálogo, OCR/visual |
| `backend/persistence/` | SQLite, inventario, respaldo |
| `backend/api/` | API local de la ventana |
| `desktop/` | Shell macOS, apertura y selectores |
| `frontend/` | HTML, CSS y JS de la app |
| `scripts/` | Instalación, recursos, build, empaquetado, auditoría |
| `tests/` | Pruebas con fixtures generados |
| `site/` | Web estática independiente para GitHub Pages |
| `docs/` | Guías de instalación, desarrollo y recursos |

## Contribuciones, agentes y privacidad

Lee [AGENTS.md](AGENTS.md), [CONTRIBUTING.md](CONTRIBUTING.md) y [arquitectura](docs/DESARROLLO.md). No utilices cartas reales como fixtures ni compartas rutas de colecciones, fotos, PDFs, bases SQLite, exportaciones o logs. Las imágenes se guardan en la carpeta elegida, fuera del repositorio. El reconocimiento se ejecuta localmente; la preparación inicial, precios, divisas y logos consultan proveedores externos. La auditoría de tráfico general sigue pendiente.

## Licencia

MIT para el código propio. [Avisos de terceros](THIRD_PARTY_NOTICES.md). Las marcas, cartas, recursos gráficos y pesos de terceros conservan sus propios derechos. Más información de instalación y estado en `docs/`.
