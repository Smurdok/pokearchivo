import asyncio,json,tempfile,unittest
from pathlib import Path
from PIL import Image
from backend.api.product import create_app
from backend.application.workspace import Workspace
from backend.adapters.catalog.snapshot import Print
from backend.application.image_import import prepare_images
from backend.domain.imports import Mode
from backend.application.valuation import Valuation


async def request(app,method,path,body=None,*,cookie=True,origin=True,host='127.0.0.1:12345'):
    raw=json.dumps(body).encode() if body is not None else b''; sent=False; messages=[]
    headers=[(b'host',host.encode()),(b'content-type',b'application/json')]
    if cookie: headers.append((b'cookie',b'session=test-token'))
    if origin: headers.append((b'origin',b'http://127.0.0.1:12345'))
    async def receive():
        nonlocal sent
        if not sent: sent=True; return {'type':'http.request','body':raw,'more_body':False}
        await asyncio.Future()
    async def send(message): messages.append(message)
    path,_,query=path.partition('?')
    scope={'type':'http','asgi':{'version':'3.0','spec_version':'2.4'},'http_version':'1.1','method':method,'scheme':'http','path':path,'raw_path':path.encode(),'query_string':query.encode(),'root_path':'','headers':headers,'client':('127.0.0.1',1234),'server':('127.0.0.1',12345)}
    await app(scope,receive,send)
    return messages[0]['status'],b''.join(x.get('body',b'') for x in messages if x['type']=='http.response.body')


class ProductTests(unittest.TestCase):
    def test_relocate_collection_preserves_inventory_and_remembers_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve(); source=root/'front.png'; Image.new('RGB',(60,80),'red').save(source)
            workspace=Workspace([]); workspace.select(root/'Original')
            batch=prepare_images([source],workspace.inventory.root,Mode.FRONT_ONLY).batch
            saved=workspace.inventory.confirm(batch.id,1,None)
            destination=root/'Destino'; destination.mkdir(); remembered=[]
            app=create_app(workspace,'127.0.0.1:12345',Path('frontend'),lambda directory:[destination],'test-token',on_collection=remembered.append)
            call=lambda method,path,body=None:asyncio.run(request(app,method,path,body))
            try:
                self.assertEqual(call('POST','/api/collection/relocate',{'name':'../incorrecto','move':False})[0],400)
                self.assertEqual(call('POST','/api/collection/relocate',{'name':'Renombrada','move':False})[0],200)
                self.assertEqual(workspace.inventory.root,root/'Renombrada')
                self.assertEqual(call('POST','/api/collection/relocate',{'name':'Mi colección','move':True})[0],200)
                final=destination/'Mi colección'; self.assertEqual(workspace.inventory.root,final)
                self.assertEqual(remembered[-1],final)
                self.assertEqual(workspace.inventory.list()[0]['id'],saved['id'])
                self.assertFalse(workspace.inventory.audit()['errors'])
                self.assertFalse((root/'Original').exists()); self.assertFalse((root/'Renombrada').exists())
                self.assertTrue(source.exists())
                self.assertEqual(json.loads(call('GET','/api/state')[1])['collection_path'],str(final))
                occupied=destination/'Ocupada'; occupied.mkdir(); (occupied/'keep.txt').write_text('intacto')
                self.assertEqual(call('POST','/api/collection/relocate',{'name':'Ocupada','move':False})[0],400)
                self.assertEqual((occupied/'keep.txt').read_text(),'intacto')
            finally: workspace.close()

    def test_api_workflow(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp); source=r/'front.png'; Image.new('RGB',(60,80),'red').save(source)
            card=Print('set','001','en','Pikachu','Expansion',None,100,'s'); workspace=Workspace([card]); workspace.select(r/'collection')
            revealed=[]; app=create_app(workspace,'127.0.0.1:12345',Path('frontend'),lambda directory:[source],'test-token',reveal=revealed.append)
            call=lambda method,path,body=None,**kw:asyncio.run(request(app,method,path,body,**kw))
            self.assertEqual(call('GET','/api/state',cookie=False)[0],403)
            self.assertEqual(call('POST','/api/select',{},origin=False)[0],403)
            self.assertEqual(call('GET','/api/progress',cookie=False)[0],403)
            status,raw=call('GET','/api/progress'); self.assertEqual(status,200); self.assertEqual(set(json.loads(raw)),{'job'})
            self.assertEqual(call('POST','/api/select',{})[0],200)
            self.assertEqual(call('POST','/api/import',{'mode':'front_only'})[0],200)
            workspace.worker.join(10); self.assertEqual(workspace.job['status'],'ready'); bid=workspace.job['batch_id']
            status,raw=call('GET',f'/api/review/{bid}'); self.assertEqual(status,200); self.assertEqual(len(json.loads(raw)),1)
            self.assertEqual(call('POST',f'/api/confirm/{bid}/1',{'provider_id':'set-001','language':'en'})[0],400)
            self.assertEqual(call('POST',f'/api/confirm/{bid}/1',{'provider_id':'set-001','language':'en','verified':True})[0],200)
            row=workspace.inventory.list()[0]; self.assertEqual(call('POST',f"/api/reveal/specimen/{row['id']}",{})[0],200); self.assertEqual(revealed,[workspace.inventory.safe(row['front']).parent])
            workspace.close(); self.assertEqual(len(workspace.inventory.list()),1)

    def test_bulk_api_and_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); sources=[]
            for n in range(2):
                p=root/f'{n}.png'; Image.new('RGB',(60,80),'red').save(p); sources.append(p)
            card=Print('a','001','en','Pikachu','Expansion','ABC',100,'s')
            workspace=Workspace([card]); workspace.select(root/'collection')
            batch=prepare_images(sources,workspace.inventory.root,Mode.ALTERNATING).batch
            workspace.inventory.save_recognition(batch.id,1,{'ocr_raw':{'header':['Pikachu'],'footer':['ABC EN 001/100']},'visual_candidates':[{'provider_id':'a-001','language':'en','cosine':.95}],'rotation_proposal':0})
            Valuation(workspace.inventory).refresh_card('a-001','en',lambda *_:{'id':'a-001','variants_detailed':[{'type':'normal','size':'standard','thirdParty':{'tcgplayer':123,'cardmarket':456},'pricing':{'tcgplayer':{'unit':'USD','normal':{'productId':123,'marketPrice':2.35}},'cardmarket':{'unit':'EUR','idProduct':456,'avg':.75}}}]})
            app=create_app(workspace,'127.0.0.1:12345',Path('frontend'),lambda directory:[],'test-token')
            call=lambda method,path,body=None:asyncio.run(request(app,method,path,body))
            status,raw=call('GET',f'/api/review/{batch.id}/plan'); self.assertEqual(status,200); self.assertEqual(json.loads(raw)['counts']['suggested'],1)
            self.assertEqual(json.loads(raw)['items'][0]['suggestion']['prices']['cardmarket']['catalog_reference']['amount'],'0.75')
            self.assertEqual(call('GET',f'/api/thumbnail/{batch.id}/1')[0],200)
            body={'items':[{'front':1,'back':2,'provider_id':'a-001','language':'en','variant':'normal'}],'verified':True}
            self.assertEqual(call('POST',f'/api/review/{batch.id}/bulk',body)[0],200)
            workspace.worker.join(5)
            status,raw=call('GET','/api/state'); self.assertEqual(status,200); result=json.loads(raw)
            self.assertEqual(result['batches'][0]['saved'],1); self.assertEqual(result['batches'][0]['total'],1)
            self.assertEqual(result['cards'][0]['variant'],'normal'); self.assertEqual(result['cards'][0]['prices']['tcgplayer']['quote']['amount'],'2.35'); self.assertEqual(result['cards'][0]['prices']['cardmarket']['quote']['amount'],'0.75'); self.assertEqual(result['valuation']['expansion_prices']['a']['cardmarket']['count'],1)
            status,raw=call('GET','/api/valuation?both=true'); self.assertEqual(status,200); both=json.loads(raw); self.assertEqual(both['market_totals']['cardmarket']['priced_total'],'0.75'); self.assertEqual(both['market_totals']['tcgplayer']['available_count'],1)
            status,raw=call('GET',f"/api/specimen/{result['cards'][0]['id']}/pregrade"); self.assertEqual(status,200); self.assertIsNone(json.loads(raw)['potential'])
            self.assertEqual(result['job']['saved'],1)
            self.assertEqual(call('POST','/api/export/excel',{'refresh':False,'expansion':'a'})[0],200)
            workspace.worker.join(10)
            status,raw=call('GET','/api/progress'); job=json.loads(raw)['job']
            self.assertEqual(job['status'],'ready'); self.assertTrue(job['exported'])
            from openpyxl import load_workbook
            book=load_workbook(workspace.inventory.root/'04_Exportaciones'/job['name'])
            self.assertEqual(len(book['Colección']._images),2); self.assertEqual(book['Colección']['J2'].value,2.35); self.assertEqual(book['Colección']['K2'].value,.75); book.close()
            workspace.close()
