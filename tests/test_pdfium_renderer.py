import tempfile
import unittest
from pathlib import Path

from PIL import Image

from backend.adapters.pdf.renderer import render_pdf


class PDFiumRendererTests(unittest.TestCase):
    def test_render_preserves_order_and_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.pdf"
            pages = [Image.new("RGB", (72, 144), color) for color in ("red", "blue")]
            pages[0].save(source, save_all=True, append_images=pages[1:], resolution=72)
            original = source.read_bytes()
            target = root / "rendered"
            result = render_pdf(source, target, dpi=300)
            self.assertEqual([p.ordinal for p in result], [1, 2])
            for page, channel in zip(result, (0, 2)):
                with Image.open(page.path) as image:
                    self.assertEqual(image.size, (300, 600))
                    for point in ((5, 5), (295, 595)):
                        self.assertGreater(image.convert("RGB").getpixel(point)[channel], 220)
            self.assertEqual(source.read_bytes(), original)
            existing = result[0].path.read_bytes()
            with self.assertRaises(FileExistsError):
                render_pdf(source, target)
            self.assertEqual(result[0].path.read_bytes(), existing)

    def test_limits_and_invalid_pdf_do_not_create_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.pdf"
            target = root / "rendered"
            Image.new("RGB", (72, 144)).save(source, resolution=72)
            with self.assertRaises(ValueError):
                render_pdf(source, target, max_pixels=100)
            self.assertFalse(target.exists())
            source.write_bytes(b"not a PDF")
            with self.assertRaises(ValueError):
                render_pdf(source, target)
            self.assertFalse(target.exists())
