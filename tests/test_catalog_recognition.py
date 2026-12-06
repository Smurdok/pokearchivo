import unittest
from backend.adapters.catalog.snapshot import Print, parse_names, top_id
from backend.application.recognition import rank_ocr


class CatalogTests(unittest.TestCase):
    def test_distinguishes_print_and_never_auto_accepts(self):
        cards=[Print('a','001','en','Pikachu','First','ABC',100,'s'),Print('b','001','en','Pikachu','Second','DEF',120,'s')]
        result=rank_ocr(cards,['Pikachu'],['ABC EN 001/100'])
        self.assertEqual(result['candidates'][0]['expansion_id'],'a')
        self.assertEqual(result['status'],'review')
        self.assertEqual(rank_ocr(cards,['Unknown'],['999/999'])['status'],'unidentified')
        self.assertEqual(rank_ocr(cards,['ABC EN 001/100'],['Pikachu'])['rotation_proposal'],180)

    def test_parse_names_does_not_take_attack_names(self):
        data='const card: Card = {\n\tname: {\n\t\ten: "Pikachu",\n\t\tja: "ピカチュウ"\n\t},\n\tattacks: [{name: {en: "Thunder"}}]\n}'
        self.assertEqual(parse_names(data),{'en':'Pikachu','ja':'ピカチュウ'})

    def test_structural_series_id_not_localized_indonesian_name(self):
        data='const serie: Serie = {\n\tname: {\n\t\tid: "Scarlet & Violet"\n\t},\n\tid: "SV"\n}'
        self.assertEqual(top_id(data),'SV')
