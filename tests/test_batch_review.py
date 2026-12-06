import tempfile
import unittest
from pathlib import Path
from PIL import Image
from backend.adapters.catalog.snapshot import Print
from backend.application.batch_review import BatchPlanner
from backend.application.workspace import Workspace
from backend.application.image_import import prepare_images
from backend.domain.imports import Mode


def evidence(footer='ABC EN 001/100', visual_id='a-001', rotation=0):
    return {'status':'review','ocr_raw':{'header':['Pikachu'],'footer':[footer]},
            'visual_candidates':[{'provider_id':visual_id,'language':'en','cosine':.95}],
            'rotation_proposal':rotation,'agreement':True}


class BatchReviewTests(unittest.TestCase):
    def setUp(self):
        self.en=Print('a','001','en','Pikachu','First','ABC',100,'s')
        self.es=Print('a','001','es','Pikachu','First','ABC',100,'s')
        self.mx=Print('a','001','es-mx','Pikachu','First','ABC',100,'s')
        self.other=Print('b','001','en','Pikachu','Second','DEF',120,'s')
        self.planner=BatchPlanner([self.en,self.es,self.mx,self.other])

    def item(self,rec=None,**extra):
        return {'front':1,'back':2,'status':'unverified','saved':False,'recognition':rec or evidence(),**extra}

    def test_explicit_language_and_signals(self):
        self.assertEqual(self.planner.suggest(self.item())['suggestion']['language'],'en')
        self.assertEqual(self.planner.suggest(self.item(evidence('ABCEN 001/100')))['state'],'suggested')
        self.assertEqual(self.planner.suggest(self.item(evidence('ABC ES 001/100')))['state'],'attention')
        self.assertEqual(self.planner.suggest(self.item(evidence('ABC ES 001/100')),'es-mx')['suggestion']['language'],'es-mx')
        self.assertEqual(self.planner.suggest(self.item(evidence('001/100')))['state'],'attention')
        self.assertEqual(self.planner.suggest(self.item(evidence('001/100')),'en')['state'],'suggested')

    def test_conflicts_and_anomalies_are_not_preselected(self):
        self.assertEqual(self.planner.suggest(self.item(evidence(visual_id='b-001')))['state'],'attention')
        self.assertEqual(self.planner.suggest(self.item(evidence(rotation=180)))['state'],'attention')
        self.assertEqual(self.planner.suggest(self.item(),'es')['state'],'attention')
        self.assertEqual(self.planner.suggest(self.item(status='review'))['state'],'attention')
        self.assertEqual(self.planner.suggest(self.item(saved=True))['state'],'saved')
        tied=BatchPlanner([self.en,Print('b','001','en','Pikachu','Other','DEF',100,'s')])
        self.assertEqual(tied.suggest(self.item(evidence('001/100')),'en')['state'],'attention')

    def test_batch_save_validates_selection_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); sources=[]
            for n in range(4):
                p=root/f'{n}.png'; Image.new('RGB',(60,80),'red').save(p); sources.append(p)
            workspace=Workspace([self.en,self.es,self.other]); workspace.select(root/'collection')
            prepared=prepare_images(sources,workspace.inventory.root,Mode.ALTERNATING); bid=prepared.batch.id
            for front in (1,3): workspace.inventory.save_recognition(bid,front,evidence())
            plan=workspace.batch_plan(bid); self.assertEqual(plan['counts']['suggested'],2)
            selection=[{'front':1,'back':2,'provider_id':'a-001','language':'en'},{'front':3,'back':4,'provider_id':'b-001','language':'en'}]
            with self.assertRaises(ValueError): workspace.start_bulk(bid,selection,verified=True)
            self.assertEqual(len(workspace.inventory.list()),0)
            selection[1]['provider_id']='a-001'
            selection[1]['back']=2
            with self.assertRaises(ValueError): workspace.start_bulk(bid,selection,verified=True)
            selection[1]['back']=4
            with self.assertRaises(ValueError): workspace.start_bulk(bid,selection,verified=False)
            workspace.start_bulk(bid,selection,verified=True); workspace.worker.join(5)
            self.assertEqual(len(workspace.inventory.list()),2)
            self.assertEqual(workspace.batch_plan(bid)['counts']['saved'],2)
            self.assertEqual(workspace.job['saved'],2)
            with self.assertRaises(ValueError): workspace.start_bulk(bid,selection,verified=True)
            self.assertEqual(len(workspace.inventory.list()),2); workspace.close()
