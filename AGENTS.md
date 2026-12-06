# PokéArchivo — instrucciones para agentes de desarrollo

Lee README.md, docs/DESARROLLO.md, docs/RECURSOS.md y THIRD_PARTY_NOTICES.md antes de cambiar código.

- Mantén la aplicación macOS local, en español y sin dependencia de servicios de pago.
- Trabaja con colecciones temporales sintéticas. No leas, copies, subas ni uses colecciones reales, PDFs, fotos, inventarios, respaldos o precios guardados para tests o demos.
- Las colecciones son independientes. SHA-256 identifica reimportación exacta por colección; nunca deduplicar ejemplares por apariencia ni sobrescribir fuentes.
- Modos explícitos: frente/reverso alternados y solo frentes. No fabricar reversos ni desplazar parejas. Reconocer impresión/idioma/expansión y abstenerse si falta evidencia. Mantener aprobación humana.
- Los recursos se obtienen por el script fijado, nunca desde una colección, otro proyecto privado o una instalación ajena. No copiar modelos, índices o catálogos al ZIP de descarga.
- Tests primero para reglas; preservar identidad, asociación, almacenamiento y recuperación. Ejecutar regresiones y registrar evidencia, fallos y limitaciones.
- Precios secundarios, sin valores inventados. No certificar autenticidad ni graduación.
- No desactivar Gatekeeper/TLS ni otras protecciones. No instalar dependencias/skills sin revisar fuente y licencia. 
- No publicar cambios, Releases o Pages sin autorización del propietario. CI no es prueba física de Intel/Neo.
