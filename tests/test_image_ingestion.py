import tempfile
import unittest
from pathlib import Path

from PIL import Image
from backend.adapters.images.ingestion import render_images, crop_page


class ImageIngestionTests(unittest.TestCase):
    def test_natural_order_and_tiff_frames(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, color in [('10.png', 'blue'), ('2.png', 'red')]:
                Image.new('RGB', (60, 80), color).save(root / name)
            frames = [Image.new('RGB', (60, 80), color) for color in ('green', 'yellow')]
            frames[0].save(root / '1.tiff', save_all=True, append_images=frames[1:])
            pages = render_images([root / n for n in ('10.png', '2.png', '1.tiff')], root / 'out')
            self.assertEqual([(p.source.name, p.frame) for p in pages], [('1.tiff', 0), ('1.tiff', 1), ('2.png', 0), ('10.png', 0)])
            self.assertEqual([p.ordinal for p in pages], [1, 2, 3, 4])

    def test_orientation_and_non_destructive_crop(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = Image.new('RGB', (80, 60), 'red')
            exif = Image.Exif(); exif[274] = 6
            source = root / 'photo.jpg'; image.save(source, exif=exif)
            original = source.read_bytes()
            page = render_images([source], root / 'out')[0]
            self.assertEqual((page.width, page.height), (60, 80))
            dest = root / 'crop.png'
            crop_page(page.path, dest, (5, 5, 55, 75), rotation=90)
            with Image.open(dest) as cropped:
                self.assertEqual(cropped.size, (70, 50))
            with self.assertRaises(FileExistsError):
                crop_page(page.path, dest, (0, 0, 10, 10))
            self.assertEqual(source.read_bytes(), original)

    def test_invalid_input_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'bad.png'; source.write_bytes(b'invalid')
            with self.assertRaises(ValueError):
                render_images([source], root / 'out')
            self.assertFalse((root / 'out').exists())
