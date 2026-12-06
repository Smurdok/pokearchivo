# Instalar la beta

1. En menú Apple → Acerca de esta Mac comprueba chip y macOS. ARM64 corresponde a Apple Silicon; Intel a x86_64. MacBook Neo es ARM64, aún pendiente de aceptación física.
2. Descarga solo el ZIP de la versión publicada desde el repositorio oficial que hayas verificado. Compara SHA-256 con el archivo de sumas de la release.
3. Extrae la carpeta completa en una ubicación que puedas escribir. No separes la app ni el script.
4. Haz doble clic en `Preparar_recursos.command`: se abre Terminal y descarga metadatos públicos y, en Intel, datos OCR. No necesita Python del sistema. Si hay error de Internet, vuelve a ejecutar el script; no sobrescribe datos existentes con huella distinta.
5. Después abre `PokeArchivo.app`. Selecciona una carpeta vacía para una colección nueva. No elijas el repositorio ni el directorio de recursos.
6. Importa un PDF pequeño o imágenes, selecciona el modo, revisa las sugerencias y guarda. Conserva el PDF fuente.

La primera preparación necesita Internet. Después el reconocimiento local y la gestión de archivos funcionan con recursos instalados. Los precios, cambio de moneda y logos requieren consultas externas.

La app está firmada ad hoc, no notarizada. Sigue [la guía oficial de Apple](https://support.apple.com/es-mx/102445) para una app de origen comprobado. No desactives Gatekeeper, SIP, TLS ni políticas de seguridad. Si macOS advierte de malware o daño, detente y revisa la procedencia.

Si hay actualizaciones, haz respaldo antes de reemplazar la carpeta de aplicación; conserva la colección aparte. 
