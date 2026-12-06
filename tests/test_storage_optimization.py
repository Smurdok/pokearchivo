import io,tempfile,unittest
from pathlib import Path
from PIL import Image
import pypdfium2 as pdfium
from backend.application.pdf_import import prepare_pdf
from backend.domain.imports import Mode
from backend.persistence.inventory import Inventory
from backend.persistence.import_registry import fingerprint
from backend.adapters.catalog.snapshot import Print
from backend.persistence.backup import create_backup,restore_backup

class StorageTests(unittest.TestCase):
    def test_embedded_jpeg_preserved_through_archive_and_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'scan.pdf'; Image.new('RGB',(750,1050),'blue').save(source,resolution=300,quality=92)
            with pdfium.PdfDocument(source) as doc:
                page=doc[0]; stream=io.BytesIO(); list(page.get_objects())[0].extract(stream); raw=stream.getvalue(); page.close()
            before=fingerprint(source); prepared=prepare_pdf(source,root/'collection',Mode.FRONT_ONLY); inv=Inventory(root/'collection'); bid=prepared.batch.id
            page=prepared.pages[0]; self.assertEqual(page.storage,'embedded_jpeg'); self.assertEqual(page.path.read_bytes(),raw)
            self.assertEqual(inv.registry.find_source(source).id,bid)
            row=inv.confirm(bid,1,None); saved=inv.root/row['front']; self.assertEqual(saved.suffix,'.jpg'); self.assertEqual(saved.read_bytes(),raw); self.assertNotEqual(saved.stat().st_ino,page.path.stat().st_ino)
            card=Print('set','001','en','Example','Test',None,100,'s'); row=inv.reclassify(row['id'],card); self.assertEqual((inv.root/row['front']).read_bytes(),raw)
            restored=Inventory(restore_backup(create_backup(inv),root/'restored')); self.assertEqual(restored.audit()['errors'],[])
            self.assertEqual(fingerprint(source),before)
