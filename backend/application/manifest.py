import json
import os
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4
from backend.persistence.import_registry import fingerprint


def save_request(target, mode, sources, dpi=None):
    with (target/'request.json').open('x',encoding='utf-8') as stream:
        json.dump({'mode':mode,'sources':sources,'dpi':dpi},stream)
        stream.flush(); os.fsync(stream.fileno())


def write_manifest(target: Path, batch, sources, pages, preview):
    data = {'version':1, 'batch':asdict(batch), 'sources':sources,
            'pages':[{'ordinal':p.ordinal,'path':str(p.path.relative_to(target)), 'sha256':fingerprint(p.path)[0], 'width':p.width,'height':p.height,
                      'source':str(p.source) if hasattr(p,'source') else sources[0]['path'], 'frame':getattr(p,'frame',p.ordinal-1),'storage':getattr(p,'storage','rendered_png')} for p in pages],
            'sides':list(preview.sides),'pairs':[asdict(p) for p in preview.pairs],
            'thumbnails':[str(p.relative_to(target)) for p in preview.thumbnails], 'thumbnail_hashes':[fingerprint(p)[0] for p in preview.thumbnails], 'crop_proposals':preview.crop_proposals,
            'suggested_backs':preview.suggested_backs}
    path = target/'manifest.json'
    temp = target/f'.manifest-{uuid4()}.tmp'
    with temp.open('x',encoding='utf-8') as stream:
        json.dump(data,stream,ensure_ascii=False)
        stream.flush(); os.fsync(stream.fileno())
    os.replace(temp,path)
    return path
