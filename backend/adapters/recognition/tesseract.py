"""Local Intel OCR fallback, with the same region contract as Apple Vision."""
from pathlib import Path
import json
import logging
import subprocess

from PIL import Image, ImageOps, ImageFilter


class TesseractOCR:
    def __init__(self, data: Path):
        self.data = data.resolve(strict=True)
        for language in ('eng', 'spa', 'jpn'):
            if not (self.data / f'{language}.traineddata').is_file():
                raise ValueError(f'Falta el modelo OCR {language}')
        # Fail at initialization rather than silently advertising an OCR that
        # cannot load its bundled native library or its language files.
        from tesserocr import get_languages
        if not {'eng', 'spa', 'jpn'}.issubset(get_languages(str(self.data))[1]):
            raise ValueError('Modelos OCR alternativos incompletos')

    @staticmethod
    def _crop(image, left, top, right, bottom, width=1200):
        w, h = image.size
        region = image.crop((round(left*w), round(top*h), round(right*w), round(bottom*h)))
        scale = min(3.0, max(1.0, width / region.width))
        if scale > 1:
            region = region.resize((round(region.width*scale), round(region.height*scale)), Image.Resampling.LANCZOS)
        return ImageOps.autocontrast(region.convert('L'))

    def read_regions(self, image: Path):
        from tesserocr import PyTessBaseAPI, PSM, OEM

        def read(api, region, mode):
            api.SetPageSegMode(mode)
            api.SetImage(region)
            return [line.strip() for line in api.GetUTF8Text().splitlines() if line.strip()]

        with Image.open(image) as source:
            picture = source.convert('RGB')
        with PyTessBaseAPI(path=str(self.data), lang='eng+spa+jpn', oem=OEM.LSTM_ONLY) as prose, \
                PyTessBaseAPI(path=str(self.data), lang='eng', oem=OEM.LSTM_ONLY) as identifiers:
            # Tight title strip avoids interpreting artwork as text. Preserve
            # a second broader read for vintage and Japanese layouts.
            header = read(prose, self._crop(picture, .025, .018, .975, .10), PSM.SINGLE_LINE)
            header += read(prose, self._crop(picture, .16, .021, .78, .095), PSM.SINGLE_LINE)
            header += read(prose, self._crop(picture, 0, 0, 1, .20), PSM.SPARSE_TEXT)
            # Scanner halftone texture can confuse the broad multilingual
            # pass. Independently read a clean Latin name crop at native size.
            w, h = picture.size
            title = picture.convert('L').crop((round(w*.185), round(h*.025), round(w*.70), round(h*.082)))
            for variant in (ImageOps.autocontrast(title.filter(ImageFilter.GaussianBlur(.8))),
                            ImageOps.autocontrast(title).point(lambda value: 255 if value > 100 else 0)):
                header += read(identifiers, ImageOps.expand(variant, border=18, fill=255), PSM.RAW_LINE)
            footer = read(identifiers, self._crop(picture, 0, .80, 1, 1), PSM.SPARSE_TEXT)
            detail = []
            for x0, x1 in ((0, .52), (.48, 1)):
                crop = self._crop(picture, x0, .865, x1, 1)
                detail.extend(read(identifiers, crop, PSM.SPARSE_TEXT))
            # Modern collector IDs are usually printed in a single thin
            # strip immediately above the copyright. Read it independently.
            detail.extend(read(identifiers, self._crop(picture, .045, .935, .40, .975), PSM.SINGLE_LINE))
            body = read(prose, self._crop(picture, .025, .38, .95, .85), PSM.SPARSE_TEXT)
        return {'header': header, 'footer': footer, 'footer_detail': detail, 'body': body}


class FallbackOCR:
    """A failed Vision runtime switches to local OCR for this session only."""
    def __init__(self, primary, fallback):
        self.primary = primary
        self.fallback = fallback
        self.primary_failed = primary is None

    def read_regions(self, image):
        if not self.primary_failed:
            try:
                raw = self.primary.read_regions(image)
                if any(raw.values()):
                    return raw
                # A blank read can be image-specific. Retry locally but do not
                # permanently disable Vision for subsequent images.
            except (OSError, ValueError, subprocess.SubprocessError, json.JSONDecodeError):
                self.primary_failed = True
                logging.getLogger('pokearchivo').warning('Vision no disponible; se usa OCR local alternativo Intel')
        return self.fallback.read_regions(image)
