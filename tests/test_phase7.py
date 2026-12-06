import os, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from PIL import Image
from backend.adapters.catalog.snapshot import Print
from backend.application.image_import import prepare_images
from backend.application.workspace import Workspace
from backend.domain.imports import Mode
from backend.persistence.inventory import Inventory
from backend.persistence.backup import create_backup, restore_backup
from backend.persistence.import_registry import fingerprint


class Phase7Tests(unittest.TestCase):
    def fixture(self,root):
        paths=[]
        for n,color in enumerate(('red','blue')):
            path=root/f'{n:02}.png'; Image.new('RGB',(60,80),color).save(path); paths.append(path)
        inv=Inventory(root/'collection'); bid=prepare_images(paths,inv.root,Mode.ALTERNATING).batch.id
        return inv,bid,paths

    def test_valid_preview_survives_status_commit_interruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            inv,bid,_=self.fixture(Path(tmp)); inv.registry.set_status(bid,'running')
            w=Workspace([]); w.select(inv.root)
            try: self.assertEqual(w.inventory.batches()[0]['status'],'preview_ready')
            finally: w.close()

    def test_collection_lock_prevents_two_writers(self):
        with tempfile.TemporaryDirectory() as tmp:
            inv,_,_=self.fixture(Path(tmp)); a=Workspace([]); b=Workspace([]); a.select(inv.root)
            try:
                with self.assertRaisesRegex(ValueError,'otra instancia'): b.select(inv.root)
            finally: a.close()
            b.select(inv.root); b.close()

    def test_real_abrupt_exit_after_first_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            inv,bid,paths=self.fixture(Path(tmp)); before=[fingerprint(p) for p in paths]
            # Child exits after a real durable first copy, before the second or final database commit.
            code='''import os,sys\nfrom backend.persistence.inventory import Inventory\nfrom backend.adapters.catalog.snapshot import Print\ni=Inventory(sys.argv[1]); original=i.copy_verified\ndef interrupted(record):\n    original(record); os._exit(73)\ni.copy_verified=interrupted\ni.confirm(sys.argv[2],1,Print("set","001","en","Pikachu","Set",None,100,"s"))'''
            result=subprocess.run([sys.executable,'-c',code,str(inv.root),bid],check=False,timeout=15)
            self.assertEqual(result.returncode,73); self.assertEqual(inv.list(),[])
            w=Workspace([]); w.select(inv.root)
            try:
                self.assertEqual(len(w.inventory.list()),1); self.assertEqual(w.inventory.batches()[0]['status'],'completed')
                row=w.inventory.list()[0]; self.assertEqual(fingerprint(inv.root/row['front'])[0],inv.page(bid,1)[1]); self.assertEqual(fingerprint(inv.root/row['back'])[0],inv.page(bid,2)[1])
                self.assertEqual(w.inventory.reconcile(),[]); self.assertEqual(len(w.inventory.list()),1); self.assertEqual(before,[fingerprint(p) for p in paths])
            finally: w.close()

    def test_real_abrupt_exit_during_reclassification_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            inv,bid,_=self.fixture(Path(tmp)); card=Print('old','001','en','Pikachu','Old set',None,100,'s'); row=inv.confirm(bid,1,card)
            code='''import os,sys\nfrom pathlib import Path\nfrom backend.persistence.inventory import Inventory\nfrom backend.adapters.catalog.snapshot import Print\ni=Inventory(sys.argv[1]); original=Path.rename\ndef interrupted(self,target):\n    result=original(self,target); os._exit(74)\nPath.rename=interrupted\ni.reclassify(sys.argv[2],Print("new","002","en","Raichu","New set",None,100,"s"))'''
            process=subprocess.run([sys.executable,'-c',code,str(inv.root),row['id']],check=False,timeout=15)
            self.assertEqual(process.returncode,74); w=Workspace([]); w.select(inv.root)
            try:
                self.assertEqual(len(w.inventory.list()),1); changed=w.inventory.get(row['id']); self.assertEqual(changed['print']['expansion_id'],'new')
                self.assertEqual(w.inventory.audit()['errors'],[]); self.assertEqual(len(list((inv.root/'.history').rglob('*.png'))),2)
                self.assertEqual(w.inventory.reconcile(),[])
            finally: w.close()

    def test_batch_status_reconciled_after_completed_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            inv,bid,_=self.fixture(Path(tmp))
            with patch.object(inv,'update_batch_status',side_effect=OSError('simulated')):
                with self.assertRaises(OSError): inv.confirm(bid,1,None)
            self.assertEqual(inv.batches()[0]['status'],'preview_ready')
            inv.reconcile(); self.assertEqual(inv.batches()[0]['status'],'completed_with_review')

    def test_disk_write_failure_recoverable(self):
        with tempfile.TemporaryDirectory() as tmp:
            inv,bid,paths=self.fixture(Path(tmp)); before=[fingerprint(p) for p in paths]
            with patch('backend.persistence.inventory.shutil.copyfileobj',side_effect=OSError(28,'Sin espacio')):
                with self.assertRaises(OSError): inv.confirm(bid,1,None)
            self.assertEqual(list(inv.root.rglob('*.part')),[]); self.assertEqual(inv.list(),[])
            self.assertEqual(inv.reconcile(),[]); self.assertEqual(len(inv.list()),1); self.assertEqual(before,[fingerprint(p) for p in paths])

    def test_integrity_check_detects_corrupted_owned_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            inv,bid,_=self.fixture(Path(tmp)); row=inv.confirm(bid,1,None)
            self.assertEqual(inv.audit()['errors'],[])
            (inv.root/row['front']).write_bytes(b'corrupted test fixture')
            result=inv.audit(); self.assertEqual(result['checked'],2); self.assertTrue(result['errors'])

    def test_failed_restore_leaves_destination_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); inv,bid,_=self.fixture(root); inv.confirm(bid,1,None); archive=create_backup(inv); dest=root/'dest'; dest.mkdir()
            with patch('backend.persistence.backup.shutil.copyfileobj',side_effect=OSError(28,'Sin espacio')):
                with self.assertRaises(OSError): restore_backup(archive,dest)
            self.assertEqual(list(dest.iterdir()),[])
            restore_backup(archive,dest); self.assertEqual(len(Inventory(dest).list()),1)
