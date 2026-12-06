"""Importación de imágenes y recorte explícito no destructivo."""
from dataclasses import dataclass
from pathlib import Path
import re
import shutil
from backend.application.control import check_cancel

from PIL import Image, ImageOps, UnidentifiedImageError


@dataclass(frozen=True, slots=True)
class ImagePage:
    ordinal: int
    source: Path
    frame: int
    path: Path
    width: int
    height: int
    storage: str = 'rendered_png'


def natural_key(path: Path):
    return tuple((1, int(s)) if s.isdigit() else (0, s.casefold())
                 for s in re.split(r'(\d+)', path.name)) + ((2, str(path)),)


def render_images(sources: list[Path], target: Path, *, preserve_order=False,
                  max_pages=1000, max_pixels=40_000_000, cancel=None) -> list[ImagePage]:
    ordered = list(sources) if preserve_order else sorted(sources, key=natural_key)
    if not ordered or len(set(p.resolve() for p in ordered)) != len(ordered):
        raise ValueError('Seleccione archivos distintos')
    frames = []; estimated=0
    try:
        for path in ordered:
            check_cancel(cancel)
            if path.suffix.lower() not in {'.jpg', '.jpeg', '.png', '.tif', '.tiff'}:
                raise ValueError('Formato no admitido')
            with Image.open(path) as image:
                if image.format not in {'JPEG', 'PNG', 'TIFF'}:
                    raise ValueError('Formato real no admitido')
                for frame in range(getattr(image, 'n_frames', 1)):
                    image.seek(frame)
                    if image.width * image.height > max_pixels or len(frames) >= max_pages:
                        raise ValueError('Límite de páginas o píxeles excedido')
                    frames.append((path, frame))
                    estimated+=image.width*image.height*4
        if shutil.disk_usage(target.parent).free < estimated:
            raise ValueError('Espacio insuficiente para renderizar')
        target.mkdir(exist_ok=False)
        result = []
        for ordinal, (source, frame) in enumerate(frames, 1):
            check_cancel(cancel)
            with Image.open(source) as image:
                image.seek(frame)
                if image.format=='JPEG' and image.mode=='RGB' and image.getexif().get(274,1)==1:
                    path=target/f'page-{ordinal:04d}.jpg'
                    with source.open('rb') as src,path.open('xb') as dst: shutil.copyfileobj(src,dst)
                    result.append(ImagePage(ordinal,source,frame,path,*image.size,'original_jpeg'))
                    continue
                normalized = ImageOps.exif_transpose(image).convert('RGB')
                path = target / f'page-{ordinal:04d}.png'
                with path.open('xb') as output:
                    normalized.save(output, format='PNG')
                result.append(ImagePage(ordinal, source, frame, path, *normalized.size))
        return result
    except (UnidentifiedImageError, Image.DecompressionBombError) as error:
        raise ValueError('Imagen ilegible o demasiado grande') from error


def crop_page(source: Path, target: Path, box: tuple[int, int, int, int], *, rotation=0):
    with Image.open(source) as image:
        x1, y1, x2, y2 = box
        if not (0 <= x1 < x2 <= image.width and 0 <= y1 < y2 <= image.height) or rotation not in (0, 90, 180, 270):
            raise ValueError('Recorte o rotación fuera de límites')
        cropped = image.crop(box).rotate(rotation, expand=True)
        with target.open('xb') as output:
            cropped.save(output, format='PNG')
