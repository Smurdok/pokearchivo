import tempfile, unittest
from pathlib import Path
import numpy as np
from PIL import Image
from backend.adapters.recognition.visual import rank_vectors, save_index, load_index
from backend.application.recognition import LocalRecognitionEngine
from backend.adapters.catalog.snapshot import Print

class VisualIndexTests(unittest.TestCase):
    def test_index_version_and_exact_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'index.npz'; matrix=np.eye(384,dtype=np.float32)[:2]; keys=[('a-001','en'),('b-001','ja')]
            save_index(path,matrix,keys,'model','catalog')
            m,k=load_index(path,'model','catalog')
            self.assertEqual(rank_vectors(matrix[1],m,k)[0]['provider_id'],'b-001')
            with self.assertRaises(ValueError): load_index(path,'wrong','catalog')

    def test_local_recognition_fuses_without_auto_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'index.npz'; matrix=np.eye(384,dtype=np.float32)[:2]
            save_index(path,matrix,[('a-001','en'),('b-001','en')],'model','catalog')
            class Encoder:
                version='model'
                def embed(self,p): return matrix[0]
            class OCR:
                def read(self,p): return ['Pikachu'],['ABC EN 001/100']
            engine=LocalRecognitionEngine([Print('a','001','en','Pikachu','First','ABC',100,'s')],'catalog',Encoder(),path,OCR())
            image=Path(tmp)/'fake.png'; Image.new('RGB',(60,80),'red').save(image)
            result=engine.identify(image)
            self.assertTrue(result['agreement']); self.assertEqual(result['status'],'review')
