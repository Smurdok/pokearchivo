import tempfile, unittest, csv, zipfile
from unittest.mock import patch, MagicMock
from urllib.error import HTTPError
from pathlib import Path
from PIL import Image
from backend.application.image_import import prepare_images
from backend.domain.imports import Mode
from backend.adapters.catalog.snapshot import Print
from backend.persistence.inventory import Inventory
from backend.application.valuation import Valuation, parse_quotes, fetch_card
from backend.application.export import export_collection


class ValuationTests(unittest.TestCase):
    def test_mxn_for_every_variant_and_reference(self):
        from backend.application.valuation import market_view,now
        import json
        quotes={'tcgplayer:normal':{'amount':'0.25','currency':'USD','variant':'normal'},'tcgplayer:reverse':{'amount':'1.21','currency':'USD','variant':'reverse'}}
        cache={'quotes':json.dumps(quotes),'error':None,'fetched':now().isoformat(),'attempted':now().isoformat()}; rate={'USD':{'rate':'19.803907','effective':'2026-12-04','source':'BCE'}}
        view=market_view(cache,'unknown','tcgplayer','en',rate); self.assertIsNone(view['mxn']); self.assertEqual(view['mxn_min'],'4.95'); self.assertEqual(view['mxn_max'],'23.96')
        selected=market_view(cache,'reverse','tcgplayer','en',rate); self.assertEqual(selected['mxn'],'23.96'); self.assertEqual(selected['quote']['mxn'],'23.96'); self.assertEqual(selected['fx_source'],'BCE')
        absent=market_view(cache,'reverse','tcgplayer','en',{}); self.assertIsNone(absent['mxn']); self.assertIsNone(absent['mxn_min'])
        quotes['tcgplayer:normal']['amount']='0'; cache['quotes']=json.dumps(quotes); self.assertEqual(market_view(cache,'normal','tcgplayer','en',rate)['mxn'],'0.00')
    def test_automatic_fx_daily_cache_and_failure(self):
        from datetime import date
        with tempfile.TemporaryDirectory() as tmp:
            v=Valuation(Inventory(Path(tmp)/'col')); day=date.today().isoformat()
            payload=[{'base':'EUR','quote':'USD','date':day,'rate':'1.1'},{'base':'EUR','quote':'MXN','date':day,'rate':'22'}]
            fetch=MagicMock(return_value=payload)
            self.assertTrue(v.refresh_fx(fetch=fetch)['updated']); self.assertEqual(v.report()['fx']['USD']['rate'],'20.000000'); self.assertEqual(v.report()['fx']['EUR']['rate'],'22')
            self.assertFalse(v.refresh_fx(fetch=fetch)['updated']); fetch.assert_called_once()
            self.assertIn('error',v.refresh_fx(force=True,fetch=lambda _:[])); self.assertEqual(v.report()['fx']['EUR']['rate'],'22')
            v.set_fx('USD','19',day); self.assertEqual(v.report()['fx']['USD']['source'],'Manual')
    def test_shared_product_and_special_finishes(self):
        def entry(kind,product,tcg,cm,**extra):
            return {'type':kind,'size':'standard','thirdParty':{'tcgplayer':product,'cardmarket':product},'pricing':{'tcgplayer':{'unit':'USD',**tcg},'cardmarket':{'unit':'EUR','idProduct':product,**cm}},**extra}
        shared={'normal':{'productId':10,'marketPrice':.25},'reverse-holofoil':{'productId':10,'marketPrice':1.21}}
        payload={'id':'a-001','variants_detailed':[
            entry('normal',10,shared,{'avg':.11,'avg-holo':.59}),
            entry('reverse',10,shared,{'avg':.11,'avg-holo':.59}),
            entry('holo',11,{}, {'avg':34.95},stamp=['set-logo']),
            entry('reverse',12,{}, {'avg-holo':19.38},stamp=['set-logo'])]}
        q=parse_quotes(payload,'a-001')
        self.assertEqual(q['tcgplayer:normal']['amount'],'0.25')
        self.assertEqual(q['tcgplayer:reverse']['amount'],'1.21')
        self.assertEqual(q['cardmarket:reverse']['amount'],'0.59')
        self.assertEqual(q['cardmarket:holo_stamp']['amount'],'34.95')
        self.assertEqual(q['cardmarket:reverse_stamp']['amount'],'19.38')
        self.assertNotIn('cardmarket:holo',q)
        single={'id':'a-001','variants_detailed':[entry('holo',20,{}, {'avg':1.35},stamp=['30th-anniversary'])]}
        q=parse_quotes(single,'a-001'); self.assertEqual(q['cardmarket:holo']['amount'],'1.35'); self.assertTrue(q['cardmarket:holo']['catalog_single_variant'])
        energy={'id':'a-001','variants_detailed':[entry('normal',30,{}, {'avg':.02}),entry('normal',31,{}, {},stamp=['player-rewards-program']),entry('reverse',32,{}, {'avg':.42},foil='cosmos'),entry('reverse',33,{'reverse-holofoil':{'productId':33,'marketPrice':.36}},{'avg-holo':.20},foil='pokeball')]}
        q=parse_quotes(energy,'a-001'); self.assertEqual(q['cardmarket:normal']['amount'],'0.02'); self.assertEqual(q['cardmarket:reverse_cosmos']['amount'],'0.42'); self.assertEqual(q['tcgplayer:reverse_pokeball']['amount'],'0.36')
        ambiguous={'id':'a-001','variants_detailed':[entry('normal',10,shared,{'avg':.11,'avg-holo':.59}),entry('holo',10,shared,{'avg':.11,'avg-holo':.59}),entry('reverse',10,shared,{'avg':.11,'avg-holo':.59})]}
        q=parse_quotes(ambiguous,'a-001'); self.assertNotIn('cardmarket:normal',q); self.assertNotIn('cardmarket:holo',q)

    def test_bounded_retry_and_invalid_currency(self):
        response=MagicMock(); response.__enter__.return_value.read.return_value=b'{"id":"a-001"}'
        error=HTTPError('https://api.tcgdex.net/v2/en/cards/a-001',429,'limited',{'Retry-After':'1'},None)
        with patch('backend.application.valuation.sys.platform','linux'), patch('backend.application.valuation.build_opener') as opener, patch('backend.application.valuation.time.sleep'):
            opener.return_value.open.side_effect=[error,response]
            self.assertEqual(fetch_card('a-001','en')['id'],'a-001'); self.assertEqual(opener.return_value.open.call_count,2)
        with patch('backend.application.valuation.sys.platform','linux'), patch('backend.application.valuation.build_opener') as opener:
            opener.return_value.open.side_effect=HTTPError('https://api.tcgdex.net/v2/en/cards/a-001',503,'unavailable',{'Retry-After':'60'},None)
            with self.assertRaises(HTTPError): fetch_card('a-001','en')
            self.assertEqual(opener.return_value.open.call_count,1)
        self.assertEqual(parse_quotes({'id':'a-001','pricing':{'tcgplayer':{'unit':'EUR','normal':{'marketPrice':10}}}},'a-001'),{})

    def test_native_tls_and_detailed_listing_mapping(self):
        from subprocess import CompletedProcess
        with patch('backend.application.valuation.sys.platform','darwin'),patch('backend.application.valuation.subprocess.run') as run:
            run.return_value=CompletedProcess([],0,b'{"id":"a-001"}\n200',b'')
            self.assertEqual(fetch_card('a-001','en')['id'],'a-001')
            args=run.call_args.args[0]; self.assertEqual(args[:2],['/usr/bin/curl','--disable']); self.assertIn('=https',args); self.assertNotIn('-k',args); self.assertNotIn('--insecure',args)
        detailed={'id':'a-001','variants_detailed':[{'type':'normal','size':'standard','stamp':['anniversary'],'thirdParty':{'tcgplayer':123,'cardmarket':456},'pricing':{'tcgplayer':{'unit':'USD','holofoil':{'productId':123,'marketPrice':.16}},'cardmarket':{'unit':'EUR','idProduct':456,'avg':.06}}}]}
        quotes=parse_quotes(detailed,'a-001'); self.assertEqual(quotes['tcgplayer:normal']['amount'],'0.16'); self.assertEqual(quotes['tcgplayer:normal']['market_variant'],'holofoil'); self.assertTrue(quotes['tcgplayer:normal']['catalog_single_variant']); self.assertNotIn('tcgplayer:holo',quotes)
        detailed['variants_detailed'].append({**detailed['variants_detailed'][0],'thirdParty':{'tcgplayer':999}})
        self.assertNotIn('tcgplayer:normal',parse_quotes(detailed,'a-001'))

    def test_unconfirmed_catalog_reference_separate_from_confirmed_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src=root/'front.png'; Image.new('RGB',(60,80),'red').save(src)
            inv=Inventory(root/'col'); bid=prepare_images([src],inv.root,Mode.FRONT_ONLY).batch.id; card=Print('a','001','en','Pikachu','Expansion',None,100,'s'); inv.confirm(bid,1,card)
            v=Valuation(inv); payload={'id':'a-001','variants_detailed':[{'type':'normal','size':'standard','thirdParty':{'tcgplayer':123,'cardmarket':456},'pricing':{'tcgplayer':{'unit':'USD','normal':{'productId':123,'marketPrice':2.35}},'cardmarket':{'unit':'EUR','idProduct':456,'avg':.75}}}]}
            self.assertTrue(v.refresh_card('a-001','en',lambda *_:payload)); result=v.report(); self.assertEqual(result['priced'],0); self.assertIsNone(result['totals']['USD']); self.assertEqual(result['estimated_total'],'2.35'); self.assertEqual(result['estimated_count'],1); self.assertEqual(result['rows'][0]['status'],'reference'); self.assertEqual(result['rows'][0]['variant'],'unknown')
            v.set_fx('EUR','20','2026-12-01')
            row=v.report(include_markets=True)['rows'][0]; self.assertEqual(row['prices']['tcgplayer']['catalog_reference']['amount'],'2.35'); self.assertEqual(row['prices']['cardmarket']['catalog_reference']['amount'],'0.75'); self.assertEqual(row['prices']['cardmarket']['mxn'],'15.00'); self.assertIsNone(row['prices']['tcgplayer']['mxn']); self.assertIsNone(row['prices']['cardmarket']['quote'])
            report=v.report(include_markets=True); self.assertEqual(report['market_totals']['tcgplayer']['total'],'2.35'); self.assertEqual(report['expansion_prices']['a']['cardmarket']['total'],'0.75')
            candidates=v.candidate_prices([{'provider_id':'a-001','language':'en'},{'provider_id':'a-001','language':'es'}]); self.assertEqual(candidates[0]['prices']['cardmarket']['status'],'reference'); self.assertEqual(candidates[1]['prices']['cardmarket']['status'],'not_downloaded')
            v.edit(row['id'],variant='normal',condition='NM',notes=''); self.assertEqual(v.report(include_markets=True)['rows'][0]['prices']['cardmarket']['status'],'priced')
            v.refresh_card('a-001','en',lambda *_: (_ for _ in ()).throw(OSError('offline'))); self.assertEqual(v.report(include_markets=True)['rows'][0]['prices']['cardmarket']['status'],'stale')

    def test_worker_finishes_on_provider_failure_and_reuses_cache(self):
        from backend.application.workspace import Workspace
        from backend.application.valuation import ProviderError
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src=root/'front.png'; Image.new('RGB',(60,80),'red').save(src)
            w=Workspace([]); w.select(root/'col'); inv=w.inventory; bid=prepare_images([src],inv.root,Mode.FRONT_ONLY).batch.id; card=Print('a','001','en','Pikachu','Expansion',None,100,'s'); inv.confirm(bid,1,card)
            Valuation(inv).edit(inv.list()[0]['id'],variant='normal',condition='unknown',notes='')
            try:
                with patch('backend.application.valuation.sys.platform','darwin'),patch('backend.application.valuation.fetch_native',side_effect=ProviderError('tls')):
                    w.refresh_prices(); w.worker.join(5); self.assertEqual(w.job['status'],'partial'); self.assertEqual(w.job['errors'],1); self.assertIn('HTTPS',w.job['reason'])
                with patch('backend.application.valuation.sys.platform','darwin'),patch('backend.application.valuation.fetch_native',return_value={'id':'a-001','pricing':{'tcgplayer':{'unit':'USD','normal':{'marketPrice':1}}}}) as fetch:
                    w.refresh_prices(); w.worker.join(5); self.assertEqual(w.job['status'],'ready'); self.assertEqual(w.job['references'],1)
                    w.refresh_prices(); w.worker.join(5); self.assertEqual(w.job['reused'],1); self.assertEqual(fetch.call_count,1)
                    w.refresh_prices(force=True); w.worker.join(5); self.assertEqual(w.job['reused'],0); self.assertEqual(fetch.call_count,2)
                    w.export_excel(refresh=True); w.worker.join(10); self.assertEqual(w.job['status'],'ready'); self.assertTrue(w.job['exported']); self.assertEqual(fetch.call_count,3)
                    w.export_excel(refresh=False); w.worker.join(10); self.assertTrue(w.job['exported']); self.assertEqual(fetch.call_count,3)
                with patch('backend.application.valuation.sys.platform','darwin'),patch('backend.application.valuation.fetch_native',side_effect=ProviderError('network')):
                    w.export_excel(refresh=True); w.worker.join(10); self.assertEqual(w.job['status'],'partial'); self.assertTrue(w.job['exported'])
                    from openpyxl import load_workbook
                    with (inv.root/'04_Exportaciones'/w.job['name']).open('rb') as f:
                        book=load_workbook(f); sheet=book['Colección']; record=dict(zip((c.value for c in sheet[1]),(c.value for c in sheet[2])))
                        self.assertEqual(record['TCGPlayer USD · Precio'],1); self.assertEqual(record['TCGPlayer USD · Estado'],'Precio anterior'); self.assertEqual(record['TCGPlayer USD · Consulta del export'],'Anterior'); book.close()
            finally: w.close()

    def test_excel_images_both_markets_freshness_and_ambiguity(self):
        from openpyxl import load_workbook
        from datetime import datetime, timezone
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); paths=[]
            for n,c in enumerate(('red','blue','green','purple')):
                p=root/f'{n}.png'; Image.new('RGB',(741,1024),c).save(p); paths.append(p)
            inv=Inventory(root/'col'); bid=prepare_images(paths,inv.root,Mode.ALTERNATING).batch.id
            a=inv.confirm(bid,1,Print('a','001','en','Pikachu','Expansion','ABC',100,'s'))
            b=inv.confirm(bid,3,Print('a','002','en','Raichu','Expansion','ABC',100,'s'))
            v=Valuation(inv); v.edit(a['id'],variant='normal',condition='NM',notes='=1+1',manual_mxn='50')
            start=datetime.now(timezone.utc).isoformat()
            v.refresh_card('a-001','en',lambda *_:{'id':'a-001','pricing':{'tcgplayer':{'unit':'USD','normal':{'marketPrice':2.35}},'cardmarket':{'unit':'EUR','avg':.75}}})
            v.refresh_card('a-002','en',lambda *_:{'id':'a-002','pricing':{'tcgplayer':{'unit':'USD','normal':{'marketPrice':0},'holofoil':{'marketPrice':5}}}})
            v.set_fx('USD','17.5','2026-12-01')
            p=export_collection(inv,'xlsx','tcgplayer',refresh_summary={'started':start,'message':'Consulta de prueba'})
            wb=load_workbook(p); sheet=wb['Colección']
            self.assertEqual(len(sheet._images),4); self.assertTrue(all(img.width<=144 and img.height<=196 for img in sheet._images))
            first,second=[dict(zip((c.value for c in sheet[1]),(c.value for c in sheet[n]))) for n in (2,3)]
            self.assertEqual(first['TCGPlayer USD · Precio'],2.35); self.assertEqual(first['TCGPlayer USD · MXN estimado'],41.13); self.assertEqual(first['Cardmarket EUR · Precio'],.75)
            self.assertEqual(first['TCGPlayer USD · Consulta del export'],'Actualizada'); self.assertIsNone(second['TCGPlayer USD · Precio'])
            self.assertEqual(second['TCGPlayer USD · Desde (variantes)'],0); self.assertEqual(second['TCGPlayer USD · Hasta (variantes)'],5)
            self.assertEqual(second['TCGPlayer · Desde variantes MXN'],0); self.assertEqual(second['TCGPlayer · Hasta variantes MXN'],87.5)
            self.assertEqual(second['TCGPlayer USD · Consulta del export'],'Variantes actualizadas')
            self.assertEqual(first['Notas'],"'=1+1"); self.assertEqual(wb['Variantes de precio'].max_row,5)
            self.assertFalse(any(c.data_type=='f' for s in wb for row in s for c in row))
            wb.close()
            self.assertFalse(v.refresh_card('a-001','en',lambda *_:{'id':'a-001','pricing':{}}))
            self.assertEqual(next(r for r in v.report()['rows'] if r['id']==a['id'])['status'],'stale')
            from backend.application.control import ImportCancelled
            before=set((inv.root/'04_Exportaciones').iterdir())
            with self.assertRaises(ImportCancelled): export_collection(inv,'xlsx','tcgplayer',cancel=lambda:True)
            self.assertEqual(set((inv.root/'04_Exportaciones').iterdir()),before)
    def test_variants_missing_and_real_zero(self):
        payload={'id':'a-001','pricing':{'tcgplayer':{'unit':'USD','updated':'2026-12-01T00:00:00Z','normal':{'marketPrice':0},'holofoil':{'marketPrice':None},'reverse-holofoil':{'marketPrice':2.35}},'cardmarket':{'unit':'EUR','avg':1.2,'avg-holo':3.1}}}
        quotes=parse_quotes(payload,'a-001')
        self.assertEqual(quotes['tcgplayer:normal']['amount'],'0')
        self.assertEqual(quotes['tcgplayer:reverse']['amount'],'2.35')
        self.assertNotIn('tcgplayer:holo',quotes)
        self.assertNotIn('cardmarket:reverse',quotes)
        self.assertRaises(ValueError,parse_quotes,payload,'b-001')

    def test_cache_fx_separate_manual_value_and_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); src=root/'front.png'; Image.new('RGB',(60,80),'red').save(src)
            inv=Inventory(root/'col'); bid=prepare_images([src],inv.root,Mode.FRONT_ONLY).batch.id
            card=Print('a','001','en','=Pikachu','Expansion',None,100,'s'); saved=inv.confirm(bid,1,card)
            v=Valuation(inv); v.edit(saved['id'],variant='normal',condition='NM',notes='=1+1',manual_mxn='50')
            payload={'id':'a-001','pricing':{'tcgplayer':{'unit':'USD','normal':{'marketPrice':2.35}}}}
            v.refresh_card('a-001','en',lambda *_:payload)
            result=v.report('tcgplayer'); self.assertEqual(result['totals']['USD'],'2.35'); self.assertIsNone(result['mxn']); self.assertEqual(result['manual_mxn'],'50')
            v.set_fx('USD','17.5','2026-12-01'); self.assertEqual(v.report('tcgplayer')['mxn'],'41.13')
            def failure(*_): raise OSError('offline')
            v.refresh_card('a-001','en',failure); self.assertEqual(v.report('tcgplayer')['rows'][0]['status'],'stale')
            self.assertEqual(v.report('cardmarket')['priced'],0)
            for kind in ('csv','xlsx','zip'):
                target=export_collection(inv,kind,'tcgplayer'); self.assertTrue(target.is_file())
                if kind=='csv':
                    with target.open(encoding='utf-8-sig') as stream:
                        import csv
                        row=next(csv.DictReader(stream)); self.assertEqual(row['Nombre'],"'=Pikachu"); self.assertEqual(row['Referencia estimada MXN'],'41.13')
                if kind=='xlsx':
                    from openpyxl import load_workbook
                    wb=load_workbook(target); self.assertEqual(wb.active.max_row,2); self.assertFalse(any(c.data_type=='f' for row in wb.active for c in row)); wb.close()
                if kind=='zip':
                    with zipfile.ZipFile(target) as archive:
                        self.assertIn(saved['front'],archive.namelist()); self.assertIsNone(archive.testzip()); self.assertIn('41.13',archive.read('coleccion.csv').decode('utf-8-sig'))
