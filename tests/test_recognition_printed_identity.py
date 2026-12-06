import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from backend.adapters.catalog.snapshot import Print
from backend.adapters.recognition.visual import save_index
from backend.application.batch_review import BatchPlanner
from backend.application.image_import import prepare_images
from backend.application.recognition import LocalRecognitionEngine, rank_ocr
from backend.application.text_evidence import RECOGNITION_VERSION
from backend.application.workspace import Workspace
from backend.domain.imports import Mode
from backend.persistence.import_registry import fingerprint


class PrintedIdentityTests(unittest.TestCase):
    def setUp(self):
        self.prints = [
            Print('sv03', '086', 'en', 'Espeon', 'Obsidian Flames', 'OBF', 197, 'sv'),
            Print('sv03', '086', 'es', 'Espeon', 'Llamas Obsidianas', 'OBF', 197, 'sv'),
            Print('sv03', '144', 'en', 'Bronzor', 'Obsidian Flames', 'OBF', 197, 'sv'),
            Print('sv03', '047', 'en', 'Sharpedo', 'Obsidian Flames', 'OBF', 197, 'sv'),
            Print('sv04', '086', 'en', 'Espeon', 'Paradox Rift', 'PAR', 182, 'sv'),
            Print('sv04', '119', 'en', 'Nickit', 'Paradox Rift', 'PAR', 182, 'sv'),
            Print('30th', '090', 'en', 'Gengar ex', 'Celebration', '30C', 128, 'me'),
            Print('30th', '132', 'en', 'Articuno', 'Celebration', '30C', 128, 'me'),
            Print('30th-c', '132', 'en', 'Articuno', 'Companion', '30C', 30, 'me'),
            Print('sve', '002', 'es', 'Energía Fuego', 'Energías básicas', 'SVE', 24, 'sv'),
            Print('sve', '002', 'en', 'Fire Energy', 'Basic Energies', 'SVE', 24, 'sv'),
            Print('sve', '003', 'en', 'Water Energy', 'Basic Energies', 'SVE', 24, 'sv'),
            Print('A3', '086', 'en', 'Espeon', 'Digital set', None, 197, 'tcgp'),
        ]
        self.planner = BatchPlanner(self.prints)

    def pair(self, header, footer, detail=(), body=(), **extra):
        return {
            'front': 1, 'back': 2, 'status': 'unverified', 'saved': False,
            'recognition': {
                'status': 'review', 'rotation_proposal': 0,
                'ocr_raw': {'header': list(header), 'footer': list(footer),
                            'footer_detail': list(detail), 'body': list(body)},
                'visual_candidates': [{'provider_id': 'sv04-086', 'language': 'en', 'cosine': .62}],
                'visual_covered_ids': [], **extra,
            },
        }

    def suggested(self, pair, identity, language='en', declared=None):
        result = self.planner.suggest(pair, declared)
        self.assertEqual(result['state'], 'suggested', result)
        self.assertEqual((result['suggestion']['provider_id'], result['suggestion']['language']),
                         (identity, language))
        return result['suggestion']

    def test_printed_code_and_language_not_blocked_by_missing_visual_reference(self):
        pair = self.pair(['STAGE 1', 'Espeon', 'HP 110'],
                         ['weakness', 'G OBF EN', '086/197', 'resistance', 'retreat'])
        choice = self.suggested(pair, 'sv03-086')
        self.assertEqual(choice['language_source'], 'printed')
        # The old engine mislabelled orientation solely because the image was not indexed.
        pair['recognition']['orientation_uncertain'] = True
        self.suggested(pair, 'sv03-086')

    def test_concatenated_markers_and_secrets(self):
        self.suggested(self.pair(['BASIC', 'Espeon'], ['OBFEN', '086/197']), 'sv03-086')
        self.suggested(self.pair(['BASIC', 'Articuno'], ['J 30СEN) 132/128 ★']), '30th-132')
        self.suggested(self.pair(['BASIC', 'Articuno'], ['J 30C EN 132/30']), '30th-c-132')

    def test_prose_is_not_a_set_language_marker(self):
        planner = BatchPlanner(self.prints + [
            Print('ex9', '01', 'en', 'Other', 'Emerald', 'MA', 100, 'ex'),
            Print('base3', '01', 'en', 'Other', 'Fossil', 'FO', 100, 'base'),
            Print('sv', '01', 'es', 'Other', 'Other', 'FLI', 100, 'sv'),
        ])
        pair = self.pair(['Articuno'], ['30C EN 132/128', 'wings are made of ice', 'flies over foes'])
        self.assertEqual(planner.suggest(pair)['state'], 'suggested')

    def test_language_from_actual_card_text_and_repeated_number(self):
        pair = self.pair(['BASIC', 'Bronzor', 'HP 70'],
                         ['weakness', '144/197', 'resistance', 'retreat'],
                         ['144/197'],
                         ['Draw cards until you have the same number of cards in your hand as your opponent.'])
        choice = self.suggested(pair, 'sv03-144')
        self.assertEqual(choice['language_source'], 'text')
        result = rank_ocr(self.prints, ['STAGE 1', 'Espeon'], ['weakness','resistance','retreat','086/197'],
                          body=['During your turn, you may draw a card.'])
        self.assertEqual(result['candidates'][0]['language'], 'en')
        self.assertNotIn('es', [c['language'] for c in result['candidates']])
        self.assertNotIn('A3-086', [c['provider_id'] for c in result['candidates']])

    def test_basic_energy_without_slash_total(self):
        pair = self.pair(['Basic Energy', 'Basic & Energy', 'ENERGY'],
                         ['SVEEN', '002', '©2023 Pokémon'],
                         ['SVE EN 002'])
        choice = self.suggested(pair, 'sve-002')
        self.assertFalse(choice['signals']['printed_total'])
        self.assertTrue(choice['signals']['number'])
        self.assertTrue(choice['signals']['energy_label'])

    def test_partial_ex_name_with_printed_rule(self):
        pair = self.pair(['STAGE 2', 'Gengar', 'HP280'],
                         ['30C EN 090/128', 'Pokémon ex rule', 'retreat'])
        choice = self.suggested(pair, '30th-090')
        self.assertTrue(choice['signals']['name_partial'])
        self.assertTrue(self.suggested(self.pair(['GengareX'], ['30C EN 090/128']), '30th-090')['signals']['name'])

    def test_recover_unknown_ocr_code_only_with_corroboration(self):
        pair = self.pair(['Espeon'], ['XYZ EN 086/197'], ['OBF EN 086/197'],
                         visual_covered_ids=['sv03-086'],
                         visual_candidates=[{'provider_id': 'sv03-086', 'language': 'en', 'cosine': .95}])
        self.suggested(pair, 'sv03-086')
        pair['recognition']['visual_covered_ids'] = []
        self.assertEqual(self.planner.suggest(pair)['state'], 'attention')

    def test_spanish_game_text_and_japanese_language(self):
        pair = self.pair(['BÁSICO', 'Espeon'], ['086/197', 'debilidad', 'resistencia', 'retirada'],
                         ['086/197'], ['Durante tu turno, roba una carta de tu baraja.'])
        self.suggested(pair, 'sv03-086', language='es')
        japanese = Print('SVX','003','ja','ピカチュウ','セット','SVX',100,'SV')
        plan = BatchPlanner([japanese]).suggest(self.pair(['たね','ピカチュウ'], ['003/100','弱点','にげる'],
                                                       ['003/100'], ['自分の山札を1枚引く。']))
        self.assertEqual(plan['suggestion']['language'], 'ja')

    def test_conflicts_and_unknown_codes_still_require_review(self):
        cases = [
            self.pair(['Espeon'], ['PAR EN 086/197']),
            self.pair(['Espeon'], ['OBF ES 086/197'], body=['weakness', 'resistance', 'retreat']),
            self.pair(['Espeon'], ['OBF EN 086/197'], ['PAR EN 086/182']),
            self.pair(['Espeon'], ['OBF EN 047/197']),
            self.pair(['Espeon'], ['XYZ EN 086/197'], ['XYZ EN 086/197']),
            self.pair(['Espeon'], ['OBF EN 086']),
            self.pair(['Espeon'], ['OBF EN 086/197'], ['OBF EN 047/197']),
        ]
        for pair in cases:
            with self.subTest(pair=pair):
                self.assertEqual(self.planner.suggest(pair)['state'], 'attention')
        self.assertEqual(self.planner.suggest(self.pair(['Espeon'], ['OBF EN 086/197']), 'es')['state'], 'attention')

    def test_strong_indexed_contradiction_is_not_ignored(self):
        pair = self.pair(['Espeon'], ['OBF EN 086/197'],
                         visual_covered_ids=['sv03-086'],
                         visual_candidates=[{'provider_id': 'sv04-086', 'language': 'en', 'cosine': .97},
                                            {'provider_id': 'sv03-086', 'language': 'en', 'cosine': .55}])
        self.assertEqual(self.planner.suggest(pair)['state'], 'attention')

    def test_ocr_only_engine_recognizes_upright_and_rotated_without_reference(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            index = folder / 'index.npz'
            matrix = np.eye(384, dtype=np.float32)[:1]
            save_index(index, matrix, [('sv04-086', 'en')], 'model', 'catalog')

            class Encoder:
                version = 'model'
                def embed(self, path):
                    return matrix[0]  # Index contains only a different print.

            class OCR:
                def read_regions(self, path):
                    with Image.open(path) as im:
                        upright = im.height > im.width and im.getpixel((0, 0)) == (255, 0, 0)
                    if upright:
                        return {'header': ['Espeon', 'HP 110'], 'footer': ['OBFEN', '086/197'],
                                'footer_detail': ['OBF EN 086/197'], 'body': ['weakness resistance retreat']}
                    return {'header': ['OBF EN 086/197'], 'footer': ['Espeon']}

            engine = LocalRecognitionEngine(self.prints, 'catalog', Encoder(), index, OCR())
            upright = Image.new('RGB', (60, 80), 'white')
            upright.putpixel((0, 0), (255, 0, 0))
            for angle, transform in [(0, None), (180, Image.Transpose.ROTATE_180),
                                     (90, Image.Transpose.ROTATE_270), (270, Image.Transpose.ROTATE_90)]:
                path = folder / f'card-{angle}.png'
                (upright.transpose(transform) if transform else upright).save(path)
                result = engine.identify(path)
                self.assertFalse(result['orientation_uncertain'], result)
                self.assertEqual(result['rotation_applied'], angle)
                self.assertEqual(result['candidates'][0]['provider_id'], 'sv03-086')
                self.assertEqual(result['candidates'][0]['language'], 'en')
                self.suggested({'front': 1, 'back': 2, 'status': 'unverified',
                                'saved': False, 'recognition': result}, 'sv03-086')
            ocr_only = LocalRecognitionEngine(self.prints, 'catalog', None, None, OCR())
            self.assertEqual(ocr_only.identify(folder / 'card-0.png')['candidates'][0]['provider_id'], 'sv03-086')

    def test_retry_only_pending_and_invalidate_old_recognition_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            paths = [folder / f'{n}.png' for n in (1, 2)]
            for path in paths:
                Image.new('RGB', (60, 80), 'red').save(path)

            class OCR:
                def read_regions(self, path):
                    return {'header': ['Espeon'], 'footer': ['OBF EN 086/197'],
                            'footer_detail': ['OBF EN 086/197']}

            engine = LocalRecognitionEngine(self.prints, 'catalog', None, None, OCR())
            workspace = Workspace(self.prints, engine)
            workspace.select(folder / 'collection')
            try:
                inv = workspace.inventory
                bid = prepare_images(paths, inv.root, Mode.FRONT_ONLY).batch.id
                old = self.pair(['Espeon'], ['OBF EN 086/197'], orientation_uncertain=True)['recognition']
                for n in (1, 2):
                    inv.save_recognition(bid, n, old)
                inv.confirm(bid, 1, self.prints[0])
                saved = inv.list()
                before = [fingerprint(inv.page(bid, n)[0]) for n in (1, 2)]
                self.assertEqual(workspace.batch_plan(bid)['outdated'], 1)
                workspace.resume_recognition(bid)
                workspace.worker.join(5)
                self.assertEqual(workspace.job['status'], 'ready')
                self.assertEqual(inv.list(), saved)
                self.assertEqual(inv.review(bid)[0]['recognition'], old)
                self.assertEqual(inv.review(bid)[1]['recognition']['recognition_version'], RECOGNITION_VERSION)
                plan = workspace.batch_plan(bid)
                self.assertEqual(plan['outdated'], 0)
                self.assertEqual(plan['counts']['suggested'], 1)
                self.assertEqual([fingerprint(inv.page(bid, n)[0]) for n in (1, 2)], before)
                self.assertEqual(len(inv.list()), 1)
                previous=inv.review(bid)[1]['recognition']
                class FailingOCR:
                    def read_regions(self, path):
                        raise OSError('OCR no disponible')
                engine.ocr=FailingOCR()
                workspace.resume_recognition(bid)
                workspace.worker.join(5)
                self.assertEqual(workspace.job['status'], 'ready')
                self.assertEqual(inv.review(bid)[1]['recognition'], previous)
                workspace.resume_recognition(bid,force=True)
                workspace.worker.join(5)
                self.assertEqual(workspace.job['status'], 'partial')
                self.assertEqual(inv.review(bid)[1]['recognition'], previous)
            finally:
                workspace.close()


if __name__ == '__main__':
    unittest.main()
