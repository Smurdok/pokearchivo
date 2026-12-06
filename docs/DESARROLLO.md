# Desarrollo y arquitectura

El shell macOS (PyObjC + WKWebView) sirve una API FastAPI/Uvicorn ligada a loopback, con token por sesión. La UI HTML/CSS/JS llama a casos de uso Python. El motor PDFium/Pillow conserva páginas y propone pares; OCR lee nombre/código/número/idioma. El catálogo público está aislado del inventario. SQLite y el journal guardan datos por colección. La valoración consulta TCGdex y Frankfurter/BCE cuando corresponde. El entorno completo está fijado por locks de wheels.

## Recorrido del usuario

1. Elegir una carpeta nueva o abrir su propia colección.
2. Importar PDF de una carta por página o imágenes ordenadas; elegir frente/reverso o solo frentes.
3. Revisar las coincidencias y resolver dudas; aprobar en bloque cuando corresponda.
4. Consultar galería, expansión, ficha, exportar Excel/CSV/ZIP o respaldar/restaurar.

La fuente original permanece intacta. SHA-256 detecta reimportación exacta por colección; no equivale a deduplicación de ejemplares. La impresión es distinta del ejemplar físico. No se guardan identificaciones sin aprobación.

## Módulos

- `backend/application/workspace.py`: coordinación de jobs.
- `backend/application/{recognition,text_evidence,batch_review}.py`: evidencia impresa, candidatos y decisión.
- `backend/adapters/catalog/snapshot.py`: extracción de metadatos.
- `backend/application/public_resources.py`: preparación inicial independiente.
- `backend/persistence/`: inventario, integridad, restauración.
- `backend/api/product.py`: controles locales.
- `desktop/product.py`: ventana, CLI y selector.

## Validación

Ejecuta las pruebas de unittest con fixtures sintéticos. Verifica sin modificar originales, sin desplazar parejas, y sin mezclar colecciones. Compila nativamente arm64 o Intel; CI de macOS no sustituye una prueba en hardware real. No se afirma precisión general ni ausencia verificada de tráfico.

El build produce una app sin recursos derivados del desarrollador. Para ejecutar el autodiagnóstico, usa los recursos creados por tu propio script. Si falla OCR por aislamiento, repite la comprobación en sesión macOS normal sin cambiar protecciones. No habilitar reconocimiento desatendido.

## Cómo utilizar un agente

Ejemplo: “Lee AGENTS.md y README.md. Verifica mi arquitectura, instala las dependencias fijadas y prepara los recursos solo desde fuentes públicas. Ejecuta tests y compila. Usa una colección temporal sintética. No subas mi colección ni archivos personales. Documenta cualquier fallo y no declares éxito sin verificar”.

## Futuro

Ampliar cobertura de eras, idiomas y casos desconocidos mediante evaluación independiente; corregir problemas de extracción, recuperación y accesibilidad con regresiones. Mantener el reconocimiento, renderizado y persistencia desacoplados. Los forks pueden elegir identificador de bundle con POKE_BUNDLE_ID durante build.
