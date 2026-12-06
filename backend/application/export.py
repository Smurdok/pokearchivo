"""Local, exclusive exports; no uploads. CSV formula injection is neutralized."""
import csv, io, json, zipfile, hashlib, tempfile, os
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone
from uuid import uuid4
from backend.application.valuation import Valuation
from backend.persistence.import_registry import fingerprint

HEADERS=['UUID','Nombre','Expansión','Número','Idioma','Variante','Condición','Notas','Mercado','Precio','Moneda','Métrica','Fecha fuente','Consulta','Estado precio','Valor personal MXN','FX MXN','Fecha FX','Frente','Reverso','Referencia variante única sin confirmar','Moneda referencia','Fuente referencia','Importación','Referencia estimada MXN','Desde variantes MXN','Hasta variantes MXN','Fuente FX']

def safe_cell(value):
    if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@','\t','\r','\n')): return "'"+value
    return value

def export_collection(inventory,kind,market,expansion=None,*,refresh_summary=None,cancel=None,progress=None):
    if kind not in {'csv','xlsx','zip'}: raise ValueError('Formato de exportación inválido')
    both=market=='both'; report=Valuation(inventory).report('tcgplayer' if both else market,include_markets=kind=='xlsx' or both); rows=[r for r in report['rows'] if expansion is None or (r['print'] or {}).get('expansion_id')==expansion]
    data=[]
    for r in rows:
        p=r['print'] or {}
        for m,priced in (r['prices'].items() if both else [(market,r)]):
            q=priced['quote'] or {}; ref=priced.get('catalog_reference') or {}; fx=report['fx'].get(priced['currency'],{})
            data.append([r['id'],p.get('name'),p.get('expansion_name'),p.get('local_id'),p.get('language'),r['variant'],r['condition'],r['notes'],m,q.get('amount'),q.get('currency'),q.get('metric'),q.get('provider_updated'),q.get('fetched'),priced['status'],r['manual_mxn'],fx.get('rate'),fx.get('effective'),r['front'],r['back'],ref.get('amount'),ref.get('currency'),ref.get('source'),r.get('batch_id'),priced['mxn'],priced['mxn_min'],priced['mxn_max'],fx.get('source')])
    folder=inventory.safe('04_Exportaciones'); folder.mkdir(exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'); target=folder/f'PokeArchivo-{stamp}-{uuid4().hex[:8]}.{kind}'
    with tempfile.TemporaryDirectory(prefix='.export-',dir=folder) as tmp:
        staged=Path(tmp)/target.name
        if kind=='xlsx':
            from backend.application.excel import write_excel
            write_excel(inventory,rows,report,staged,refresh_summary=refresh_summary,cancel=cancel,progress=progress)
        else: _write_export(inventory,kind,rows,data,staged)
        from backend.application.control import check_cancel
        check_cancel(cancel)
        os.link(staged,target)
    return target

def _write_export(inventory,kind,rows,data,target):
    def write_csv(stream):
        writer=csv.writer(stream); writer.writerow(HEADERS); writer.writerows([safe_cell(c) for c in row] for row in data)
    if kind=='csv':
        with target.open('x',encoding='utf-8-sig',newline='') as stream: write_csv(stream)
    else:
        records=[]; buffer=io.StringIO(); write_csv(buffer)
        with zipfile.ZipFile(target,'x',compression=zipfile.ZIP_STORED,allowZip64=True) as archive:
            archive.writestr('coleccion.csv',buffer.getvalue().encode('utf-8-sig'))
            for row in rows:
                for side in ('front','back'):
                    if not row[side]: continue
                    path=inventory.safe(row[side]); digest,size=fingerprint(path); archive.write(path,row[side]); records.append({'path':row[side],'sha256':digest,'size':size})
            archive.writestr('manifest.json',json.dumps({'version':1,'files':records},ensure_ascii=False))
        with zipfile.ZipFile(target) as archive:
            if archive.testzip(): raise ValueError('Exportación ZIP incompleta')
            for record in records:
                with archive.open(record['path']) as stream:
                    if hashlib.file_digest(stream,'sha256').hexdigest()!=record['sha256']: raise ValueError('Imagen exportada alterada')
