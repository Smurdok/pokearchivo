import tempfile, unittest
from unittest.mock import patch
from pathlib import Path
from PIL import Image
from backend.application.image_import import prepare_images
from backend.domain.imports import Mode
from backend.adapters.catalog.snapshot import Print
from backend.persistence.inventory import Inventory
from backend.persistence.backup import create_backup,restore_backup


class InventoryTests(unittest.TestCase):
    def test_move_and_rename_collection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); source=root/'original.png'
            Image.new('RGB',(60,80),'red').save(source)
            old=root/'coleccion'; batch=prepare_images([source],old,Mode.FRONT_ONLY)
            inventory=Inventory(old)
            saved=inventory.confirm(batch.batch.id,1,None)
            destination=root/'otro lugar'/'Mi colección Pokémon'
            destination.parent.mkdir(); old.rename(destination)
            moved=Inventory(destination)
            self.assertEqual(moved.list()[0]['id'],saved['id'])
            self.assertTrue((destination/saved['front']).is_file())
            self.assertFalse(moved.audit()['errors'])
            self.assertTrue(source.is_file())

    def test_distinct_specimens_and_idempotent_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); sources=[]
            for i in range(2):
                p=root/f'{i}.png'; Image.new('RGB',(60,80),'red').save(p); sources.append(p)
            batch=prepare_images(sources,root/'a',Mode.FRONT_ONLY)
            inventory=Inventory(root/'a'); card=Print('set','001','en','Pikachu','Expansion',None,100,'s')
            first=inventory.confirm(batch.batch.id,1,card); second=inventory.confirm(batch.batch.id,2,card)
            self.assertNotEqual(first['id'],second['id']); self.assertEqual(inventory.confirm(batch.batch.id,1,card)['id'],first['id'])
            self.assertEqual(len(inventory.list()),2); self.assertEqual(len(Inventory(root/'b').list()),0)
            self.assertTrue((root/'a'/first['front']).is_file()); self.assertIsNone(first['back'])
            self.assertTrue(all(p.exists() for p in sources))
            other=Print('other','002','en','Raichu','New Expansion',None,100,'s')
            changed=inventory.reclassify(first['id'],other)
            self.assertEqual(changed['id'],first['id']); self.assertIn('other__New_Expansion',changed['front'])
            self.assertFalse((root/'a'/first['front']).exists()); self.assertTrue((root/'a'/changed['front']).is_file())
            inventory.trash(first['id']); self.assertEqual(len(inventory.list()),1); self.assertEqual(len(inventory.list(trash=True)),1)
            inventory.trash(first['id'],restore=True); self.assertEqual(len(inventory.list()),2)
            archive=create_backup(inventory); restored=restore_backup(archive,root/'restored')
            self.assertEqual(len(Inventory(restored).list()),2)
            self.assertTrue((restored/changed['front']).is_file())
            with self.assertRaises(ValueError): restore_backup(archive,root/'a')

    def test_alternating_missing_back_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p=root/'1.png'; Image.new('RGB',(60,80),'red').save(p)
            result=prepare_images([p],root/'a',Mode.ALTERNATING)
            with self.assertRaises(ValueError): Inventory(root/'a').confirm(result.batch.id,1,None)

    def test_reconcile_prepared_operation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); p=root/'1.png'; Image.new('RGB',(60,80),'red').save(p)
            result=prepare_images([p],root/'a',Mode.FRONT_ONLY); inventory=Inventory(root/'a')
            with patch.object(inventory,'copy_verified',side_effect=OSError('simulated')):
                with self.assertRaises(OSError): inventory.confirm(result.batch.id,1,None)
            self.assertEqual(inventory.list(),[])
            fresh=Inventory(root/'a'); self.assertEqual(fresh.reconcile(),[]); self.assertEqual(len(fresh.list()),1)
