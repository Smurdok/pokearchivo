"""Renderizado local secuencial, sin alterar la fuente ni sobrescribir caras."""

from dataclasses import dataclass
from math import ceil
from pathlib import Path

import pypdfium2 as pdfium
from backend.application.control import check_cancel
import shutil
import io
from PIL import Image, ImageChops, ImageStat


@dataclass(frozen=True, slots=True)
class RenderedPage:
    ordinal: int
    path: Path
    width: int
    height: int
    storage: str = 'rendered_png'


def original_jpeg(page, rendered):
    """Return original JPEG bytes only for a full-page, upright, matching scan.

    The preview comparison guards against masks, clipping and color transforms;
    uncertain structure or appearance falls back to the rendered lossless PNG.
    """
    try:
        objects=list(page.get_objects())
        if len(objects)!=1 or not isinstance(objects[0],pdfium.PdfImage): return None
        if page.get_rotation()!=0 or pdfium.raw.FPDFPage_GetAnnotCount(page)!=0: return None
        image=objects[0]; width,height=page.get_size(); matrix=image.get_matrix()
        if any(abs(a-b)>0.001 for a,b in zip(page.get_bbox(),(0,0,width,height))): return None
        if any(abs(a-b)>0.001 for a,b in zip(image.get_bounds(),(0,0,width,height))): return None
        if any(abs(a-b)>0.001 for a,b in zip((matrix.a,matrix.b,matrix.c,matrix.d,matrix.e,matrix.f),(width,0,0,height,0,0))): return None
        if image.get_filters()!=['DCTDecode']: return None
        w,h=image.get_px_size()
        if w*h>40_000_000 or w<rendered.width*.9 or h<rendered.height*.9 or abs(w/h-width/height)>.01: return None
        buffer=io.BytesIO(); image.extract(buffer); raw=buffer.getvalue()
        with Image.open(io.BytesIO(raw)) as extracted:
            if extracted.format!='JPEG' or extracted.mode!='RGB' or extracted.size!=(w,h) or extracted.getexif().get(274,1)!=1: return None
            size=(96,128); diff=ImageChops.difference(extracted.resize(size,Image.Resampling.LANCZOS),rendered.convert('RGB').resize(size,Image.Resampling.LANCZOS))
            if max(ImageStat.Stat(diff).mean)>2: return None
            if any(max(ImageStat.Stat(diff.crop((x,y,x+16,y+16))).mean)>6 for x in range(0,96,16) for y in range(0,128,16)): return None
        return raw,w,h
    except (OSError,ValueError,RuntimeError,AttributeError,TypeError,pdfium.PdfiumError): return None


def render_pdf(source: Path, target: Path, *, dpi: int = 300,
               max_pages: int = 1000, max_pixels: int = 40_000_000,
               max_bytes: int = 500_000_000, cancel=None) -> list[RenderedPage]:
    """Emite una imagen por página en una carpeta nueva de staging.

    Si falla una escritura, conserva el staging para diagnóstico; el llamador
    no debe considerar completado el lote hasta recibir el resultado entero.
    """
    if not 72 <= dpi <= 600 or min(max_pages, max_pixels, max_bytes) < 1:
        raise ValueError("Límites de renderizado inválidos")
    if not source.is_file() or source.stat().st_size > max_bytes:
        raise ValueError("Fuente PDF ausente o demasiado grande")
    try:
        document = pdfium.PdfDocument(source)
    except pdfium.PdfiumError as error:
        raise ValueError("PDF ilegible o protegido") from error
    scale = dpi / 72
    try:
        count = len(document)
        if not 0 < count <= max_pages:
            raise ValueError("Cantidad de páginas fuera del límite")
        estimated = 0
        for index in range(count):
            check_cancel(cancel)
            page = document[index]
            try:
                width, height = page.get_size()
                if min(width, height) <= 0 or ceil(width * scale) * ceil(height * scale) > max_pixels:
                    raise ValueError(f"Página {index + 1} excede el límite de imagen")
                estimated += ceil(width*scale)*ceil(height*scale)*4
            finally:
                page.close()
        if shutil.disk_usage(target.parent).free < estimated:
            raise ValueError('Espacio insuficiente para renderizar')
        target.mkdir(exist_ok=False)
        result = []
        for index in range(count):
            check_cancel(cancel)
            page = document[index]
            try:
                bitmap = page.render(scale=scale)
                try:
                    image = bitmap.to_pil()
                    try:
                        jpeg=original_jpeg(page,image)
                        if jpeg:
                            raw,w,h=jpeg; path=target/f'page-{index+1:04d}.jpg'
                            with path.open('xb') as output: output.write(raw)
                            result.append(RenderedPage(index+1,path,w,h,'embedded_jpeg'))
                        else:
                            path = target / f"page-{index + 1:04d}.png"
                            with path.open("xb") as output: image.save(output, format="PNG")
                            result.append(RenderedPage(index + 1, path, *image.size))
                    finally:
                        image.close()
                finally:
                    bitmap.close()
            finally:
                page.close()
        return result
    finally:
        document.close()
