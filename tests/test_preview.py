import tempfile
import unittest
from pathlib import Path
from PIL import Image
from backend.adapters.images.ingestion import render_images
from backend.application.preview import make_preview
from backend.domain.imports import Mode, Side, PairStatus


class PreviewTests(unittest.TestCase):
    def test_blank_keeps_positions_and_requires_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = []
            for i, color in enumerate(('red', 'white', 'blue', 'green'), 1):
                path = root / f'{i}.png'
                Image.new('RGB', (60, 80), color).save(path)
                paths.append(path)
            pages = render_images(paths, root / 'pages')
            preview = make_preview(pages, Mode.ALTERNATING, root / 'thumbs')
            self.assertEqual(preview.sides[1], Side.BLANK)
            self.assertEqual([(p.front, p.back) for p in preview.pairs], [(1, 2), (3, 4)])
            self.assertTrue(all(p.status == PairStatus.REVIEW for p in preview.pairs))
            self.assertEqual(len(preview.thumbnails), 4)
            self.assertEqual(make_preview(pages, Mode.FRONT_ONLY, root / 'thumbs2').pairs[0].back, None)
