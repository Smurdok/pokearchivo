import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageDraw
from backend.adapters.images.geometry import suggest_crop
from backend.application.image_import import prepare_images
from backend.application.review import revise_pairs
from backend.domain.imports import Mode, Side
from backend.persistence.import_registry import DuplicateSource
from backend.application.control import ImportCancelled
from backend.application.recovery import retry_stopped
from backend.application.review import save_review


class Phase2Tests(unittest.TestCase):
    def test_crop_retains_border_and_abstains_on_full_card(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'scan.png'
            image = Image.new('RGB', (400, 500), 'white')
            ImageDraw.Draw(image).rectangle((100, 110, 279, 359), fill='black')
            image.save(source)
            box = suggest_crop(source)
            self.assertTrue(box[0] <= 100 and box[1] <= 110 and box[2] >= 280 and box[3] >= 360)
            image.crop((100, 110, 280, 360)).save(source)
            self.assertIsNone(suggest_crop(source))

    def test_set_duplicate_and_review_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = [root / f'{i}.png' for i in range(3)]
            for p, color in zip(paths, ('red', 'blue', 'green')):
                Image.new('RGB', (60, 80), color).save(p)
            prepared = prepare_images(paths, root / 'collection', Mode.ALTERNATING)
            self.assertEqual(len(prepared.pages), 3)
            self.assertTrue(prepared.manifest.is_file())
            with self.assertRaises(DuplicateSource):
                prepare_images(paths, root / 'collection', Mode.ALTERNATING)
            with self.assertRaises(ValueError):
                revise_pairs((Side.FRONT, Side.BACK, Side.FRONT), [(1,2),(3,2)], Mode.ALTERNATING)
            reviewed = revise_pairs((Side.FRONT, Side.BACK, Side.FRONT), [(1,2),(3,None)], Mode.ALTERNATING)
            self.assertEqual(reviewed[-1].status.value, 'review')
            self.assertTrue(save_review(prepared.manifest,(Side.FRONT,Side.BACK,Side.FRONT),[(1,2),(3,None)]).exists())

    def test_cancel_retry_same_batch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'1.png'; Image.new('RGB',(60,80),'red').save(source)
            collection=root/'collection'
            with self.assertRaises(ImportCancelled):
                prepare_images([source],collection,Mode.FRONT_ONLY,cancel=lambda:True)
            with self.assertRaises(DuplicateSource) as e:
                prepare_images([source],collection,Mode.FRONT_ONLY)
            self.assertEqual(e.exception.existing.status,'cancelled')
            self.assertTrue(retry_stopped(collection,e.exception.existing.id).is_file())
