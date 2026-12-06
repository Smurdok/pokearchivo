"""Previsualización local: no confirma identidad ni modifica las fuentes."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, Sequence

from PIL import Image
from backend.domain.imports import Mode, Side, Page, ProposedPair, propose_pairs
from backend.adapters.images.geometry import suggest_crop
from backend.adapters.images.sides import suggest_back
from backend.application.control import check_cancel


class Rendered(Protocol):
    ordinal: int
    path: Path


@dataclass(frozen=True, slots=True)
class Preview:
    sides: tuple[Side, ...]
    pairs: tuple[ProposedPair, ...]
    thumbnails: tuple[Path, ...]
    crop_proposals: tuple = ()
    suggested_backs: tuple[int, ...] = ()


def make_preview(pages: Sequence[Rendered], mode: Mode, target: Path,
                 *, confirmed_sides: dict[int, Side] | None = None, back_references=(), cancel=None) -> Preview:
    if [p.ordinal for p in pages] != list(range(1, len(pages) + 1)):
        raise ValueError('Orden original inválido')
    confirmed_sides = confirmed_sides or {}
    if not set(confirmed_sides).issubset(range(1, len(pages) + 1)):
        raise ValueError('Página inexistente')
    target.mkdir(exist_ok=False)
    sides, thumbs, crops, backs = [], [], [], []
    for page in pages:
        check_cancel(cancel)
        with Image.open(page.path) as source:
            image = source.convert('RGB')
            # Solo marcar blanco inequívoco: no inferir frente/reverso por color.
            side = Side.BLANK if all(lo >= 250 for lo, hi in image.getextrema()) else Side.UNKNOWN
            sides.append(Side(confirmed_sides.get(page.ordinal, side)))
            image.thumbnail((220, 310))
            path = target / f'page-{page.ordinal:04d}.jpg'
            with path.open('xb') as output:
                image.save(output, format='JPEG',quality=85,optimize=True)
            thumbs.append(path)
            crops.append(suggest_crop(page.path))
            if suggest_back(page.path,back_references):
                backs.append(page.ordinal)
        check_cancel(cancel)
    # Suggestions may flag a misplaced back, but cannot confirm a pair.
    proposed = [Page(i, Side.BACK if side == Side.UNKNOWN and i in backs else side)
                for i, side in enumerate(sides, 1)]
    pairs = propose_pairs(proposed, mode)
    return Preview(tuple(sides), tuple(pairs), tuple(thumbs), tuple(crops), tuple(backs))
