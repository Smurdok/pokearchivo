"""Explicit retry of a stopped batch, preserving previous staging attempts."""
import json
from dataclasses import replace
from pathlib import Path
from uuid import UUID, uuid4
from backend.persistence.import_registry import ImportRegistry, fingerprint
from backend.adapters.pdf.renderer import render_pdf
from backend.adapters.images.ingestion import render_images
from backend.application.preview import make_preview
from backend.application.manifest import write_manifest, save_request
from backend.application.control import ImportCancelled


def retry_stopped(collection, batch_id, *, cancel=None):
    if str(UUID(batch_id))!=batch_id: raise ValueError('ID inválido')
    registry=ImportRegistry(collection); batch=registry.get(batch_id)
    if batch.status not in {'cancelled','failed','queued'}:
        raise ValueError('Solo reintentar lotes detenidos; recuperación de running requiere lease de fase 4')
    stage=registry.root/'.staging'/batch_id
    if stage.resolve()!=stage: raise ValueError('Staging inválido')
    request_path=stage/'request.json'
    if not request_path.exists():
        # PDF sources were registered before the request file was written.
        if not batch.source_path or Path(batch.source_path).suffix.lower()!='.pdf': raise ValueError('Este lote se interrumpió antes de registrar sus imágenes. Selecciona las fuentes de nuevo y permite repetir la importación.')
        source=Path(batch.source_path)
        if fingerprint(source)!=(batch.sha256,batch.byte_count): raise ValueError('Una fuente cambió; no reanudar')
        stage.mkdir(parents=True,exist_ok=True); save_request(stage,batch.mode,[{'path':str(source),'sha256':batch.sha256,'size':batch.byte_count}],300)
    if request_path.is_symlink(): raise ValueError('Solicitud de importación inválida')
    request=json.loads(request_path.read_text()); records=request['sources']
    paths=[Path(r['path']) for r in records]
    def verify():
        if any(fingerprint(p)!=(r['sha256'],r['size']) for p,r in zip(paths,records)):
            raise ValueError('Una fuente cambió; no reanudar')
    verify(); target=stage/f'attempt-{uuid4()}'; target.mkdir(exist_ok=False)
    registry.set_status(batch_id,'running')
    try:
        if request['dpi'] is not None:
            pages=render_pdf(paths[0],target/'pages',dpi=request['dpi'],cancel=cancel)
        else: pages=render_images(paths,target/'pages',preserve_order=True,cancel=cancel)
        verify(); preview=make_preview(pages,batch.mode,target/'thumbnails',cancel=cancel)
        manifest=write_manifest(target,replace(batch,status='preview_ready'),records,pages,preview)
        registry.set_status(batch_id,'preview_ready'); return manifest
    except ImportCancelled:
        registry.set_status(batch_id,'cancelled'); raise
    except Exception:
        registry.set_status(batch_id,'failed'); raise
