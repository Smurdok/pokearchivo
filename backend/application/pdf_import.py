"""Prepara un lote PDF registrado; no confirma ejemplares ni impresiones."""
from dataclasses import dataclass, replace
from pathlib import Path

from backend.adapters.pdf.renderer import RenderedPage, render_pdf
from backend.application.preview import Preview, make_preview
from backend.application.manifest import write_manifest, save_request
from backend.application.control import ImportCancelled
from backend.domain.imports import Mode
from backend.persistence.import_registry import Batch, ImportRegistry, fingerprint


@dataclass(frozen=True, slots=True)
class PreparedPDF:
    batch: Batch
    pages: tuple[RenderedPage, ...]
    preview: Preview
    manifest: Path


def prepare_pdf(source: Path, collection: Path, mode: Mode, *, allow_repeat=False,
                dpi=300, cancel=None) -> PreparedPDF:
    source = source.resolve(strict=True)
    if source.suffix.lower() != '.pdf':
        raise ValueError('Seleccione un PDF')
    if source.stat().st_size>500_000_000: raise ValueError('PDF demasiado grande')
    with source.open('rb') as stream:
        if not stream.read(1024).startswith(b'%PDF-'):
            raise ValueError('Firma PDF inválida')
    registry = ImportRegistry(collection)
    batch = registry.register(source, mode, allow_repeat=allow_repeat)
    stage = registry.root / '.staging'
    stage.mkdir(exist_ok=True)
    if stage.is_symlink():
        raise ValueError('Carpeta de staging inválida')
    target = stage / batch.id
    target.mkdir(exist_ok=False)
    records=[{'path':str(source),'sha256':batch.sha256,'size':batch.byte_count}]
    save_request(target,mode,records,dpi)
    registry.set_status(batch.id,'running')
    try:
        pages = render_pdf(source, target / 'pages', dpi=dpi, cancel=cancel)
        if fingerprint(source) != (batch.sha256, batch.byte_count):
            raise ValueError('El PDF cambió durante el procesamiento')
        preview = make_preview(pages, mode, target / 'thumbnails',cancel=cancel)
        batch = replace(batch,status='preview_ready')
        manifest = write_manifest(target,batch,records,pages,preview)
        registry.set_status(batch.id,'preview_ready')
        return PreparedPDF(batch, tuple(pages), preview, manifest)
    except ImportCancelled:
        registry.set_status(batch.id,'cancelled')
        raise
    except Exception:
        registry.set_status(batch.id,'failed')
        raise
