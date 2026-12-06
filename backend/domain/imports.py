"""Proponer parejas sin alterar el orden físico del documento."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Sequence


class Mode(StrEnum):
    ALTERNATING = "alternating"
    FRONT_ONLY = "front_only"


class Side(StrEnum):
    FRONT = "front"
    BACK = "back"
    UNKNOWN = "unknown"
    BLANK = "blank"


class PairStatus(StrEnum):
    READY = "ready"
    UNVERIFIED = "unverified"
    REVIEW = "review"


@dataclass(frozen=True, slots=True)
class Page:
    ordinal: int
    side: Side = Side.UNKNOWN


@dataclass(frozen=True, slots=True)
class ProposedPair:
    front: int
    back: int | None
    status: PairStatus
    reason: str | None = None


def propose_pairs(pages: Sequence[Page], mode: Mode) -> list[ProposedPair]:
    """Nunca eliminar páginas ni desplazar parejas tras una anomalía.

    READY significa coherencia de las caras detectadas, no reconocimiento de
    impresión ni verificación de correspondencia física.
    """
    mode = Mode(mode)
    if [page.ordinal for page in pages] != list(range(1, len(pages) + 1)):
        raise ValueError("Se requiere numeración original consecutiva desde 1")
    result: list[ProposedPair] = []
    blocked = False
    step = 1 if mode == Mode.FRONT_ONLY else 2
    for index in range(0, len(pages), step):
        front = pages[index]
        back = pages[index + 1] if step == 2 and index + 1 < len(pages) else None
        reason = None
        if front.side not in (Side.FRONT, Side.UNKNOWN):
            reason = "La página inicial no parece un frente"
        elif step == 2 and back is None:
            reason = "Falta la página de reverso"
        elif back is not None and back.side not in (Side.BACK, Side.UNKNOWN):
            reason = "La segunda página no parece un reverso"
        elif blocked:
            reason = "Revisar después de anomalía previa; se conserva el orden"

        if reason:
            status = PairStatus.REVIEW
            # En solo frentes, una anomalía no altera la relación de otras páginas.
            blocked = step == 2
        elif front.side == Side.UNKNOWN or (back and back.side == Side.UNKNOWN):
            status = PairStatus.UNVERIFIED
            reason = "Verificar cara y recorte antes de confirmar"
        else:
            status = PairStatus.READY
        result.append(ProposedPair(front.ordinal, back.ordinal if back else None, status, reason))
    return result
