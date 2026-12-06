import tempfile
import unittest
from pathlib import Path
from PIL import Image
from backend.application.pdf_import import prepare_pdf
from backend.domain.imports import Mode, PairStatus
from backend.persistence.import_registry import DuplicateSource


class PDFImportFlowTests(unittest.TestCase):
    def test_real_staging_prevents_duplicate_and_keeps_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source.pdf'
            pages = [Image.new('RGB', (72, 100), c) for c in ('red', 'blue', 'green')]
            pages[0].save(source, save_all=True, append_images=pages[1:], resolution=72)
            original = source.read_bytes()
            first = prepare_pdf(source, root / 'a', Mode.ALTERNATING)
            self.assertEqual(len(first.pages), 3)
            self.assertEqual(first.preview.pairs[-1].status, PairStatus.REVIEW)
            with self.assertRaises(DuplicateSource):
                prepare_pdf(source, root / 'a', Mode.FRONT_ONLY)
            second = prepare_pdf(source, root / 'b', Mode.FRONT_ONLY)
            self.assertEqual(len(second.preview.pairs), 3)
            self.assertTrue(all(p.back is None for p in second.preview.pairs))
            self.assertEqual(source.read_bytes(), original)
