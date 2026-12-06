import tempfile, unittest
from pathlib import Path
from PIL import Image
from backend.application.image_import import prepare_images
from backend.domain.imports import Mode
from backend.persistence.inventory import Inventory
from backend.persistence.import_registry import fingerprint


class ManualEditTests(unittest.TestCase):
    def test_edit_reset_and_confirm_both_sides(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); front=root/'01.png'; back=root/'02.png'
            Image.new('RGB',(60,80),'red').save(front); Image.new('RGB',(60,80),'blue').save(back)
            inv=Inventory(root/'col'); bid=prepare_images([front,back],inv.root,Mode.ALTERNATING).batch.id
            original,sha=inv.page(bid,1); source_back,back_sha=inv.page(bid,2)
            inv.save_recognition(bid,1,{'status':'review','candidates':[]})
            inv.edit_page(bid,1,angle=90,crop=(10,10,90,90)); self.assertIsNone(inv.review(bid)[0]['recognition'])
            edited,_=inv.display_page(bid,1)
            with Image.open(edited) as im: self.assertEqual(im.size,(64,48))
            inv.edit_page(bid,1,reset=True); self.assertEqual(inv.display_page(bid,1)[0],original)
            inv.edit_page(bid,2,angle=180); corrected,_=inv.display_page(bid,2)
            specimen=inv.confirm(bid,1,None)
            self.assertEqual(fingerprint(inv.root/specimen['back']),fingerprint(corrected))
            self.assertEqual(fingerprint(original)[0],sha); self.assertEqual(fingerprint(source_back)[0],back_sha)
            with self.assertRaises(ValueError): inv.edit_page(bid,1,angle=180)
