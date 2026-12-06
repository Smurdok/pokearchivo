"""Explicit manual reassociation; pages cannot be reused or silently discarded."""
from backend.domain.imports import Mode, Side, ProposedPair, PairStatus
from dataclasses import asdict
import json
from pathlib import Path
from backend.persistence.import_registry import fingerprint


def revise_pairs(sides, assignments, mode):
    mode = Mode(mode)
    seen = set()
    result = []
    for front, back in assignments:
        if front is None or (mode == Mode.FRONT_ONLY and back is not None):
            raise ValueError('Pareja incompatible con el modo')
        for ordinal in (front, back):
            if ordinal is not None:
                if not isinstance(ordinal,int) or not 1 <= ordinal <= len(sides) or ordinal in seen:
                    raise ValueError('Página inexistente o repetida')
                seen.add(ordinal)
        if sides[front-1] != Side.FRONT or (back is not None and sides[back-1] != Side.BACK) or (mode == Mode.ALTERNATING and back is None):
            result.append(ProposedPair(front,back,PairStatus.REVIEW,'Cara ausente o sin confirmar'))
        else:
            result.append(ProposedPair(front,back,PairStatus.READY))
    if seen != set(range(1,len(sides)+1)):
        raise ValueError('Todas las páginas deben quedar contabilizadas')
    return tuple(result)


def save_review(manifest: Path, sides, assignments):
    data=json.loads(manifest.read_text()); root=manifest.parent.resolve()
    if len(sides)!=len(data['pages']): raise ValueError('Faltan caras')
    for page in data['pages']:
        path=(root/page['path']).resolve()
        if not path.is_relative_to(root) or fingerprint(path)[0]!=page['sha256']:
            raise ValueError('Página alterada')
    pairs=revise_pairs(tuple(Side(s) for s in sides),assignments,Mode(data['batch']['mode']))
    from uuid import uuid4
    path=root/f'review-{uuid4()}.json'
    with path.open('x',encoding='utf-8') as f:
        json.dump({'sides':list(sides),'pairs':[asdict(p) for p in pairs]},f)
    return path
