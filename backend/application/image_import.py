from dataclasses import dataclass, replace
from pathlib import Path
from hashlib import sha256
import json
import shutil
from backend.adapters.images.ingestion import render_images, natural_key
from backend.application.preview import make_preview
from backend.application.manifest import write_manifest, save_request
from backend.application.control import ImportCancelled
from backend.persistence.import_registry import ImportRegistry, fingerprint


@dataclass(frozen=True)
class PreparedImages:
    batch: object
    pages: tuple
    preview: object
    manifest: Path


def prepare_images(sources, collection, mode, *, preserve_order=False, allow_repeat=False, max_bytes=500_000_000, cancel=None):
    paths = [Path(p).resolve(strict=True) for p in sources]
    if not preserve_order:
        paths.sort(key=natural_key)
    if not paths or len(paths)>1000 or len(set(paths)) != len(paths) or any(not p.is_file() for p in paths):
        raise ValueError('Archivos inválidos o repetidos')
    if sum(p.stat().st_size for p in paths) > max_bytes:
        raise ValueError('Límite de bytes excedido')
    records=[]
    for p in paths:
        h,n=fingerprint(p); records.append({'path':str(p),'sha256':h,'size':n})
    size = sum(r['size'] for r in records)
    identity = sha256(('images-v1:'+json.dumps(sorted((r['sha256'],r['size']) for r in records))).encode()).hexdigest()
    registry = ImportRegistry(collection)
    if shutil.disk_usage(registry.root).free < max(size*4, 16_000_000):
        raise ValueError('Espacio insuficiente para staging')
    batch = registry.register_identity(identity,size,'Conjunto de imágenes','',mode,allow_repeat=allow_repeat)
    stage = registry.root/'.staging'; stage.mkdir(exist_ok=True)
    if stage.is_symlink():
        raise ValueError('Staging inválido')
    target = stage/batch.id; target.mkdir(exist_ok=False)
    save_request(target,mode,records)
    registry.set_status(batch.id,'running')
    try:
        pages = render_images(paths,target/'pages',preserve_order=True,cancel=cancel)
        if any(fingerprint(Path(r['path'])) != (r['sha256'],r['size']) for r in records):
            raise ValueError('Una fuente cambió durante la importación')
        preview = make_preview(pages,mode,target/'thumbnails',cancel=cancel)
        batch = replace(batch,status='preview_ready')
        manifest = write_manifest(target,batch,records,pages,preview)
        registry.set_status(batch.id,'preview_ready')
        return PreparedImages(batch,tuple(pages),preview,manifest)
    except ImportCancelled:
        registry.set_status(batch.id,'cancelled')
        raise
    except Exception:
        registry.set_status(batch.id,'failed')
        raise
