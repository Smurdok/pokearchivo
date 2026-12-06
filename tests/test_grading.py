import tempfile, unittest
from pathlib import Path
from PIL import Image, ImageDraw
from backend.application.grading import analyze_scan, propose_grade

class GradingTests(unittest.TestCase):
    def test_cached_pregrade_invalidated_by_scan_change(self):
        from backend.application.grading import cached_pregrade
        from backend.persistence.inventory import Inventory
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            inv=Inventory(Path(tmp)/'col'); path=inv.root/'scan.png'; Image.new('RGB',(640,880),'red').save(path); row={'id':'sample','front':'scan.png','back':None}
            with patch('backend.application.grading.propose_grade',return_value={'potential':None}) as compute:
                self.assertIsNone(cached_pregrade(inv,row)['potential']); cached_pregrade(inv,row); self.assertEqual(compute.call_count,1)
                Image.new('RGB',(641,880),'blue').save(path); cached_pregrade(inv,row); self.assertEqual(compute.call_count,2)
    def test_centered_and_off_center(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'scan.png'
            im=Image.new('RGB',(640,880),'#293b91'); ImageDraw.Draw(im).rectangle((32,36,607,843),fill='#e3a660'); im.save(path)
            result=analyze_scan(path,back=True)
            self.assertTrue(result['centering']); self.assertAlmostEqual(result['centering']['horizontal'],50,delta=2)
            im=Image.new('RGB',(640,880),'#293b91'); ImageDraw.Draw(im).rectangle((16,36,591,843),fill='#e3a660'); im.save(path)
            result=analyze_scan(path,back=True); self.assertAlmostEqual(result['centering']['horizontal'],75,delta=4)
            self.assertIsNone(propose_grade(path,None)['potential'])

    def test_abstention_and_visible_marks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'scan.png'; Image.new('RGB',(640,880),'#212121').save(path)
            self.assertIsNone(analyze_scan(path)['centering'])
            self.assertIsNone(propose_grade(path,path)['potential'])
            im=Image.new('RGB',(640,880),'#293b91'); d=ImageDraw.Draw(im); d.rectangle((32,36,607,843),fill='#e3a660'); d.rectangle((5,300,10,320),fill='white'); im.save(path)
            result=analyze_scan(path,back=True); self.assertGreater(result['border_light_pixels'],0)
            clean=Image.new('RGB',(640,880),'#293b91'); ImageDraw.Draw(clean).rectangle((32,36,607,843),fill='#e3a660'); padded=Image.new('RGB',(640,898),'white'); padded.paste(clean,(0,9)); padded.save(path)
            result=analyze_scan(path,back=True); self.assertIsNotNone(result['centering']); self.assertAlmostEqual(result['centering']['vertical'],50,delta=2)
