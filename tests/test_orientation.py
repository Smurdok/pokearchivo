import tempfile, unittest
from pathlib import Path
from PIL import Image
from backend.application.recognition import LocalRecognitionEngine
from backend.application.image_import import prepare_images
from backend.domain.imports import Mode
from backend.persistence.inventory import Inventory
from backend.persistence.import_registry import fingerprint


class FakeEngine(LocalRecognitionEngine):
    def __init__(self, ambiguous=False): self.ambiguous=ambiguous
    def _identify_once(self,path,**kwargs):
        with Image.open(path) as image:
            match=image.height>image.width and (self.ambiguous or image.getpixel((0,0))==(255,0,0))
        candidate={'provider_id':'test-001','rank_score':6,'signals':{'name':True,'number':True,'printed_total':True}}
        return {'agreement':match,'candidates':[candidate] if match else [],'visual_candidates':[{'cosine':.95}] if match else [],'warnings':[],'ocr_raw':{},'rotation_proposal':0}


class OrientationTests(unittest.TestCase):
    def test_right_angles_and_ambiguity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'front.png'; image=Image.new('RGB',(30,50),'white'); image.putpixel((0,0),(255,0,0))
            for angle,transform in [(0,None),(90,Image.Transpose.ROTATE_270),(180,Image.Transpose.ROTATE_180),(270,Image.Transpose.ROTATE_90)]:
                (image.transpose(transform) if transform else image).save(path); before=fingerprint(path)
                result=FakeEngine().identify(path)
                self.assertEqual(result['rotation_applied'],angle); self.assertFalse(result['orientation_uncertain']); self.assertEqual(fingerprint(path),before)
            result=FakeEngine(True).identify(path)
            self.assertTrue(result['orientation_uncertain']); self.assertEqual(result['rotation_applied'],0)

    def test_persist_corrected_front_and_preserve_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); front=root/'1.png'; back=root/'2.png'
            image=Image.new('RGB',(30,50),'white'); image.putpixel((0,0),(255,0,0)); image.transpose(Image.Transpose.ROTATE_180).save(front); Image.new('RGB',(30,50),'blue').save(back)
            batch=prepare_images([front,back],root/'collection',Mode.ALTERNATING).batch.id
            inv=Inventory(root/'collection'); source,sha=inv.page(batch,1); _,back_sha=inv.page(batch,2)
            inv.save_recognition(batch,1,FakeEngine().identify(source)); corrected,_=inv.display_page(batch,1)
            self.assertNotEqual(source,corrected); self.assertEqual(fingerprint(source)[0],sha)
            with Image.open(corrected) as actual: self.assertEqual(actual.getpixel((0,0)),(255,0,0))
            saved=inv.confirm(batch,1,None)
            self.assertEqual(fingerprint(inv.root/saved['front']),fingerprint(corrected)); self.assertEqual(fingerprint(inv.root/saved['back'])[0],back_sha)
