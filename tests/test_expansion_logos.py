import tempfile,unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock
from PIL import Image
from backend.adapters.catalog.snapshot import Print
from backend.application.expansion_logos import ExpansionLogos

class ExpansionLogoTests(unittest.TestCase):
    def test_cache_fallback_and_fixed_host(self):
        card=Print('sv03','001','en','Pikachu','Obsidian Flames','OBF',197,'sv'); blob=BytesIO();Image.new('RGBA',(600,320),'green').save(blob,'PNG')
        with tempfile.TemporaryDirectory() as tmp:
            metadata=MagicMock(return_value={'id':'sv03','logo':'https://untrusted.invalid/en/sv/sv03/logo','symbol':'https://assets.tcgdex.net/univ/sv/sv03/symbol'}); download=MagicMock(return_value=blob.getvalue())
            service=ExpansionLogos([card],Path(tmp),metadata,download); self.assertIsNone(service.get('../other')); result=service.get('sv03'); self.assertTrue(result)
            download.assert_called_once_with('https://assets.tcgdex.net/univ/sv/sv03/symbol.webp'); self.assertEqual(Image.open(BytesIO(result)).size,(300,160)); self.assertEqual(service.get('sv03'),result); metadata.assert_called_once()
