from pathlib import Path
from dataclasses import asdict
from copy import deepcopy
import secrets
import sqlite3,zipfile
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, Response, RedirectResponse
from pydantic import BaseModel, Field
from backend.domain.imports import Mode
from backend.application.recognition import normalized
from backend.persistence.backup import create_backup,restore_backup
from backend.application.valuation import Valuation
from backend.application.export import export_collection


class Start(BaseModel):
    mode: Mode
    repeat: bool=False

class Choice(BaseModel):
    provider_id: str|None=None
    language: str|None=None
    verified: bool=False
    variant: str='unknown'

class PairReview(BaseModel):
    pairs: list[tuple[int,int|None]]=Field(max_length=1000)

class BulkItem(BaseModel):
    front: int
    back: int|None
    provider_id: str
    language: str
    variant: str='unknown'

class BulkApproval(BaseModel):
    items: list[BulkItem]=Field(max_length=1000)
    verified: bool=False
    language: str|None=None

class Details(BaseModel):
    variant: str='unknown'
    condition: str='unknown'
    notes: str=Field(default='',max_length=4000)
    manual_mxn: str|None=None

class FX(BaseModel):
    currency: str
    rate: str
    effective: str

class Export(BaseModel):
    kind: str
    market: str='tcgplayer'
    expansion: str|None=None

class ExcelExport(BaseModel):
    refresh: bool=True
    expansion: str|None=None

class PageEdit(BaseModel):
    angle: int=0
    crop: tuple[float,float,float,float]|None=None
    reset: bool=False

class RelocateCollection(BaseModel):
    name: str=Field(max_length=255)
    move: bool=False


def create_app(workspace,host,assets,picker,token,selected=None,reveal=None,on_collection=None,logos=None):
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None); selected=[] if selected is None else selected
    @app.middleware('http')
    async def guard(request:Request,call_next):
        if request.headers.get('host')!=host: return Response(status_code=403)
        if request.url.path!=f'/launch/{token}' and not secrets.compare_digest(request.cookies.get('session','').encode(),token.encode()): return Response(status_code=403)
        if request.method not in ('GET','HEAD') and request.headers.get('origin')!=f'http://{host}': return Response(status_code=403)
        length=request.headers.get('content-length')
        if length is not None and (not length.isdecimal() or int(length)>2_000_000): return Response(status_code=413)
        response=await call_next(request)
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; object-src 'none'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
        response.headers['Cache-Control']='private, max-age=86400' if request.url.path.startswith('/api/expansion-logo/') and response.status_code==200 else 'no-store'; response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        return response
    @app.get('/launch/{key}')
    def launch(key:str):
        if not secrets.compare_digest(key.encode(),token.encode()): raise HTTPException(403)
        r=RedirectResponse('/'); r.set_cookie('session',token,httponly=True,samesite='strict'); return r
    @app.get('/')
    def home(): return FileResponse(assets/'index.html')
    @app.get('/assets/{name}')
    def static(name:str):
        if name not in {'app.js','style.css'}: raise HTTPException(404)
        return FileResponse(assets/name)
    @app.get('/api/expansion-logo/{ident}')
    def expansion_logo(ident:str):
        value=logos.get(ident) if logos else None
        if not value: raise HTTPException(404)
        return Response(content=value,media_type='image/png')
    def inv():
        if not workspace.inventory: raise HTTPException(409,'Selecciona una colección')
        return workspace.inventory
    def idle():
        if workspace.worker and workspace.worker.is_alive(): raise ValueError('Espera a que termine el proceso')
    @app.exception_handler(ValueError)
    async def invalid(request,exc):
        from fastapi.responses import JSONResponse
        return JSONResponse({'detail':str(exc)},status_code=400)
    @app.exception_handler(OSError)
    async def file_error(request,exc):
        from fastapi.responses import JSONResponse
        return JSONResponse({'detail':'No se pudo acceder a los archivos. Revisa el espacio y los permisos.'},status_code=409)
    @app.exception_handler(zipfile.BadZipFile)
    @app.exception_handler(sqlite3.DatabaseError)
    async def data_error(request,exc):
        from fastapi.responses import JSONResponse
        return JSONResponse({'detail':'El respaldo o la base de datos no se pudo verificar. Conserva los archivos originales.'},status_code=409)
    @app.get('/api/state')
    def state():
        i=workspace.inventory
        report=Valuation(i).report(include_markets=True) if i else None
        return {'collection':i.root.name if i else None,'collection_path':str(i.root) if i else None,'batches':i.batches() if i else [],'cards':report['rows'] if i else [],'trash':i.list(trash=True) if i else [],'valuation':{k:v for k,v in report.items() if k!='rows'} if report else None,'job':workspace.job,'selected':[p.name for p in selected],'catalog_count':len(workspace.planner.catalog),'recognition':workspace.engine is not None,'reference_count':len(workspace.engine.keys) if workspace.engine else 0}
    @app.get('/api/progress')
    def progress(): return {'job':workspace.job}
    @app.post('/api/collection')
    def collection():
        paths=picker(True)
        if paths:
            workspace.select(paths[0]); selected.clear()
            if on_collection: on_collection(workspace.inventory.root)
        return {'selected':bool(paths)}
    @app.post('/api/collection/relocate')
    def relocate_collection(body:RelocateCollection):
        inv(); idle()
        parent=None
        if body.move:
            paths=picker(True)
            if not paths: return {'changed':False}
            parent=paths[0]
        with workspace.guard:
            previous=inv().root
            path=workspace.relocate(body.name,parent)
            if path!=previous:
                selected.clear()
                if on_collection: on_collection(path)
        return {'changed':path!=previous,'name':path.name,'path':str(path)}
    @app.post('/api/select')
    def select():
        inv(); paths=picker(False)
        if paths: selected[:]=paths
        return {'files':[p.name for p in selected]}
    @app.post('/api/import')
    def start(body:Start):
        if not selected: raise ValueError('Selecciona un PDF o imágenes')
        workspace.start(list(selected),body.mode,body.repeat); return {'started':True}
    @app.get('/api/import/check')
    def check_import():
        i=inv()
        if len(selected)!=1 or selected[0].suffix.lower()!='.pdf': return {'duplicate':None}
        existing=i.registry.find_source(selected[0])
        return {'duplicate':{'id':existing.id,'name':existing.name,'status':existing.status} if existing else None}
    @app.post('/api/cancel')
    def cancel(): workspace.cancel.set(); return {'cancelled':True}
    @app.post('/api/retry/{batch_id}')
    def retry(batch_id:str): workspace.start([],Mode.ALTERNATING,batch_id=batch_id); return {'started':True}
    @app.post('/api/recognize/{batch_id}')
    def recognize(batch_id:str,force:bool=False): workspace.resume_recognition(batch_id,force=force); return {'started':True}
    @app.post('/api/page/{batch_id}/{ordinal}/edit')
    def edit_page(batch_id:str,ordinal:int,body:PageEdit):
        with workspace.guard:
            idle(); inv().edit_page(batch_id,ordinal,**body.model_dump()); return {'ok':True}
    @app.get('/api/review/{batch_id}')
    def review(batch_id:str): return inv().review(batch_id)
    @app.get('/api/review/{batch_id}/plan')
    def plan(batch_id:str,language:str|None=None):
        result=deepcopy(workspace.batch_plan(batch_id,language))
        candidates=[]
        for item in result['items']:
            if item.get('suggestion'): candidates.append(item['suggestion'])
            candidates.extend((item.get('recognition') or {}).get('candidates') or [])
        Valuation(inv()).candidate_prices(candidates)
        return result
    @app.post('/api/review/{batch_id}/bulk')
    def bulk(batch_id:str,body:BulkApproval):
        workspace.start_bulk(batch_id,[x.model_dump() for x in body.items],verified=body.verified,language=body.language)
        return {'started':True}
    @app.post('/api/review/{batch_id}/pairs')
    def revise(batch_id:str,body:PairReview):
        with workspace.guard:
            if workspace.worker and workspace.worker.is_alive(): raise ValueError('Espera a que termine el reconocimiento')
            inv().revise(batch_id,body.pairs); return {'saved':True}
    @app.get('/api/page/{batch_id}/{ordinal}')
    def page(batch_id:str,ordinal:int): return FileResponse(inv().display_page(batch_id,ordinal)[0])
    @app.get('/api/thumbnail/{batch_id}/{ordinal}')
    def thumbnail(batch_id:str,ordinal:int):
        return FileResponse(inv().thumbnail(batch_id,ordinal))
    @app.get('/api/catalog')
    def catalog(q:str='',language:str|None=None):
        query=normalized(q)
        if len(query)<2: return []
        matches=[p for p in workspace.planner.catalog.values()
                 if query in normalized(f'{p.name} {p.provider_id} {p.expansion_name} {p.code or ""} {p.local_id}')]
        if language: matches.sort(key=lambda p:p.language!=language)
        candidates=[{**asdict(p),'provider_id':p.provider_id} for p in matches[:50]]
        return Valuation(inv()).candidate_prices(candidates) if workspace.inventory else candidates
    @app.post('/api/confirm/{batch_id}/{front}')
    def confirm(batch_id:str,front:int,body:Choice):
        if not body.verified: raise ValueError('Confirma que las caras corresponden al mismo ejemplar')
        card=workspace.planner.catalog.get((body.provider_id,body.language)) if body.provider_id else None
        if body.provider_id and card is None: raise ValueError('Impresión no encontrada')
        with workspace.guard:
            if workspace.worker and workspace.worker.is_alive(): raise ValueError('Espera a que termine el proceso')
            return inv().confirm(batch_id,front,card,variant=body.variant)
    @app.post('/api/specimen/{ident}/reclassify')
    def reclassify(ident:str,body:Choice):
        card=workspace.planner.catalog.get((body.provider_id,body.language))
        if not card or not body.verified: raise ValueError('Confirma la nueva impresión')
        with workspace.guard: idle(); return inv().reclassify(ident,card)
    @app.post('/api/specimen/{ident}/trash')
    def trash(ident:str):
        with workspace.guard: idle(); inv().trash(ident)
        return {'ok':True}
    @app.post('/api/specimen/{ident}/restore')
    def restore(ident:str):
        with workspace.guard: idle(); inv().trash(ident,restore=True)
        return {'ok':True}
    @app.get('/api/valuation')
    def valuation(market:str='tcgplayer',both:bool=False): return Valuation(inv()).report(market,include_markets=both)
    @app.get('/api/specimen/{ident}/pregrade')
    def pregrade(ident:str):
        from backend.application.grading import cached_pregrade
        i=inv(); row=i.get(ident)
        if not row: raise HTTPException(404)
        return cached_pregrade(i,row)
    @app.post('/api/valuation/refresh')
    def refresh_prices(force:bool=False,specimen_id:str|None=None): workspace.refresh_prices(force=force,specimen_id=specimen_id); return {'started':True}
    @app.post('/api/valuation/fx')
    def fx(body:FX):
        with workspace.guard:
            idle(); Valuation(inv()).set_fx(**body.model_dump()); return {'ok':True}
    @app.post('/api/valuation/fx/refresh')
    def refresh_fx(force:bool=False):
        with workspace.guard:
            idle(); return Valuation(inv()).refresh_fx(force)
    @app.post('/api/specimen/{ident}/details')
    def details(ident:str,body:Details):
        with workspace.guard:
            idle(); Valuation(inv()).edit(ident,**body.model_dump()); return {'ok':True}
    @app.post('/api/export')
    def export(body:Export):
        with workspace.guard:
            idle(); path=export_collection(inv(),**body.model_dump()); return {'name':path.name}
    @app.post('/api/export/excel')
    def excel_export(body:ExcelExport):
        workspace.export_excel(refresh=body.refresh,expansion=body.expansion); return {'started':True}
    @app.post('/api/reveal/{kind}')
    def reveal_folder(kind:str):
        if kind not in {'collection','exports','expansions'} or reveal is None: raise ValueError('Carpeta no disponible')
        path=inv().root if kind=='collection' else inv().safe({'exports':'04_Exportaciones','expansions':'02_Expansiones'}[kind]); path.mkdir(exist_ok=True); reveal(path); return {'ok':True}
    @app.post('/api/reveal/specimen/{ident}')
    def reveal_specimen(ident:str):
        i=inv(); row=i.get(ident)
        if not row or reveal is None: raise ValueError('Ejemplar no disponible')
        folder=i.safe(row['front']).parent
        if not folder.is_dir(): raise ValueError('Carpeta del ejemplar no disponible')
        reveal(folder); return {'ok':True}
    @app.post('/api/backup')
    def backup():
        with workspace.guard:
            if workspace.worker and workspace.worker.is_alive(): raise ValueError('Espera a que termine el proceso')
            return {'name':create_backup(inv()).name}
    @app.post('/api/audit')
    def audit(): workspace.start_audit(); return {'started':True}
    @app.post('/api/restore-backup')
    def restore_collection():
        with workspace.guard:
            if workspace.worker and workspace.worker.is_alive(): raise ValueError('Espera a que termine el proceso')
            paths=picker(False)
            if not paths: return {'restored':False}
            if len(paths)!=1 or paths[0].suffix.lower()!='.zip': raise ValueError('Selecciona un respaldo ZIP')
            dest=picker(True)
            if not dest: return {'restored':False}
            restored=restore_backup(paths[0],dest[0]); workspace.select(restored); selected.clear()
            if on_collection: on_collection(workspace.inventory.root)
            return {'restored':True}
    @app.get('/api/specimen/{ident}/{side}')
    def specimen(ident:str,side:str):
        if side not in {'front','back'}: raise HTTPException(404)
        row=inv().get(ident)
        if not row or not row[side]: raise HTTPException(404)
        return FileResponse(inv().safe(row[side]))
    return app
