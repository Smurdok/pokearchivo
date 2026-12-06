"""Durable specimen inventory. Source scans and staging remain untouched."""
import json, os, re, shutil, unicodedata
import sys, ctypes
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from uuid import UUID, uuid4, uuid5
from functools import lru_cache

from backend.persistence.import_registry import ImportRegistry, fingerprint


def slug(value):
    value=unicodedata.normalize('NFKC',str(value))
    return (re.sub(r'[^\w.-]+','_',value).strip('._')[:80] or 'sin_nombre')


def clone_scan(source,target):
    """APFS copy-on-write; independent inode, never hard-link a staging image."""
    if sys.platform!='darwin' or source.suffix.lower() not in {'.jpg','.jpeg'}: return False
    try:
        clone=ctypes.CDLL(None,use_errno=True).clonefile
        clone.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_int]; clone.restype=ctypes.c_int
        return clone(os.fsencode(source),os.fsencode(target),0)==0
    except (AttributeError,OSError): return False


@lru_cache(maxsize=16)
def _manifest_data(path,signature):
    # Immutable render manifests; DB edits are overlaid on a separate dictionary.
    return json.loads(path.read_text())


class Inventory:
    def __init__(self, root):
        self.registry=ImportRegistry(Path(root)); self.root=self.registry.root
        with closing(self.registry._connect()) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS specimens (
                id TEXT PRIMARY KEY, batch_id TEXT NOT NULL REFERENCES import_batches(id),
                front_page INTEGER NOT NULL, back_page INTEGER, print_json TEXT,
                front TEXT NOT NULL, back TEXT, operation TEXT NOT NULL,
                state TEXT NOT NULL, UNIQUE(batch_id,front_page))''')
            db.execute('''CREATE TABLE IF NOT EXISTS recognition_results (
                batch_id TEXT NOT NULL, front_page INTEGER NOT NULL, result TEXT NOT NULL,
                PRIMARY KEY(batch_id,front_page))''')
            db.execute('''CREATE TABLE IF NOT EXISTS pair_reviews (batch_id TEXT PRIMARY KEY, pairs TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS page_edits (batch_id TEXT, ordinal INTEGER, edit TEXT NOT NULL, PRIMARY KEY(batch_id,ordinal))''')
            db.execute('''CREATE TABLE IF NOT EXISTS reclass_operations (id TEXT PRIMARY KEY, specimen_id TEXT NOT NULL, print_json TEXT, files TEXT NOT NULL, state TEXT NOT NULL)''')

    def safe(self, relative):
        if Path(relative).is_absolute(): raise ValueError('Ruta de colección inválida')
        path=self.root/relative
        if not path.resolve().is_relative_to(self.root) or path.resolve()!=path:
            raise ValueError('Ruta de colección inválida')
        return path

    def batches(self):
        with closing(self.registry._connect()) as db:
            batches=[dict(r) for r in db.execute('SELECT id,name,mode,status,created_at FROM import_batches ORDER BY created_at DESC')]
            for batch in batches:
                batch['total']=None; batch['saved']=0; batch['recognized']=0
                if batch['status'] in {'preview_ready','completed','completed_with_review'}:
                    try: _,data=self.manifest(batch['id'])
                    except (OSError,ValueError): continue
                    batch['total']=len(data['pairs'])
                    batch['saved']=db.execute("SELECT count(*) FROM specimens WHERE batch_id=? AND state IN ('saved','trash')",(batch['id'],)).fetchone()[0]
                    batch['recognized']=db.execute('SELECT count(*) FROM recognition_results WHERE batch_id=?',(batch['id'],)).fetchone()[0]
            return batches

    def manifest(self, batch_id):
        if str(UUID(batch_id))!=batch_id: raise ValueError('Lote inválido')
        stage=self.safe(f'.staging/{batch_id}')
        candidates=[stage/'manifest.json', *stage.glob('attempt-*/manifest.json')]
        paths=[p for p in candidates if p.is_file() and p.resolve()==p]
        if not paths: raise ValueError('Lote sin previsualización')
        path=max(paths,key=lambda p:p.stat().st_mtime_ns)
        stat=path.stat(); data=dict(_manifest_data(path,(stat.st_ino,stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns)))
        if data['batch']['id']!=batch_id: raise ValueError('Manifest incompatible')
        with closing(self.registry._connect()) as db:
            review=db.execute('SELECT pairs FROM pair_reviews WHERE batch_id=?',(batch_id,)).fetchone()
        if review: data['pairs']=json.loads(review[0])
        return path,data

    def revise(self,batch_id,assignments):
        from backend.application.review import revise_pairs
        from backend.domain.imports import Side,Mode
        _,data=self.manifest(batch_id)
        sides=[Side.UNKNOWN]*len(data['pages'])
        for front,back in assignments:
            if not isinstance(front,int) or not 1<=front<=len(sides): raise ValueError('Frente inválido')
            sides[front-1]=Side.FRONT
            if back is not None:
                if not isinstance(back,int) or not 1<=back<=len(sides): raise ValueError('Reverso inválido')
                sides[back-1]=Side.BACK
        pairs=revise_pairs(tuple(sides),assignments,Mode(data['batch']['mode']))
        with closing(self.registry._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM specimens WHERE batch_id=?',(batch_id,)).fetchone(): raise ValueError('No se pueden reasociar páginas tras guardar ejemplares')
            db.execute('INSERT OR REPLACE INTO pair_reviews VALUES (?,?)',(batch_id,json.dumps([asdict(p) for p in pairs])))
            db.execute('DELETE FROM recognition_results WHERE batch_id=?',(batch_id,))

    def page(self,batch_id,ordinal):
        manifest,data=self.manifest(batch_id)
        record=next((p for p in data['pages'] if p['ordinal']==ordinal),None)
        if record is None: raise ValueError('Página inexistente')
        path=self.safe((manifest.parent/record['path']).relative_to(self.root))
        if fingerprint(path)[0]!=record['sha256']: raise ValueError('Página alterada')
        return path,record['sha256']

    def save_recognition(self,batch_id,front,result):
        result=dict(result)
        if result.get('rotation_applied'):
            from backend.adapters.images.orientation import rotate_png
            source,digest=self.edited_page(batch_id,front)
            angle=result['rotation_applied']
            target=self.safe(f'.staging/{batch_id}/normalized/{front}-{uuid4()}.png')
            target.parent.mkdir(parents=True,exist_ok=True)
            rotate_png(source,target,angle)
            if fingerprint(source)[0]!=digest: raise ValueError('Página original alterada')
            result['normalized_front']={'path':str(target.relative_to(self.root)),'sha256':fingerprint(target)[0],'source_sha256':digest,'angle':angle}
        with closing(self.registry._connect()) as db, db:
            db.execute('INSERT OR REPLACE INTO recognition_results VALUES (?,?,?)',(batch_id,front,json.dumps(result,ensure_ascii=False)))

    def edited_page(self,batch_id,ordinal):
        source,digest=self.page(batch_id,ordinal)
        with closing(self.registry._connect()) as db:
            row=db.execute('SELECT edit FROM page_edits WHERE batch_id=? AND ordinal=?',(batch_id,ordinal)).fetchone()
        if not row: return source,digest
        edit=json.loads(row[0]); path=self.safe(edit['path'])
        if edit['original_sha256']!=digest or fingerprint(path)[0]!=edit['sha256']: raise ValueError('Edición alterada')
        return path,edit['sha256']

    def edit_page(self,batch_id,ordinal,angle=0,crop=None,reset=False):
        from PIL import Image
        _,data=self.manifest(batch_id)
        pair=next((p for p in data['pairs'] if ordinal in (p['front'],p['back'])),None)
        if not pair: raise ValueError('Página sin asociación')
        with closing(self.registry._connect()) as db:
            if db.execute('SELECT 1 FROM specimens WHERE batch_id=? AND front_page=?',(batch_id,pair['front'])).fetchone(): raise ValueError('El ejemplar ya fue guardado o tiene una operación pendiente')
        if angle not in (0,90,180,270): raise ValueError('Giro inválido')
        original,original_digest=self.page(batch_id,ordinal)
        edit=None
        if not reset:
            source,_=self.display_page(batch_id,ordinal)
            target=self.safe(f'.staging/{batch_id}/normalized/{ordinal}-manual-{uuid4()}.png'); target.parent.mkdir(parents=True,exist_ok=True)
            with Image.open(source) as im:
                image=im.copy(); width,height=image.size
                if crop is not None:
                    l,t,r,b=crop
                    if not (0<=l<r<=100 and 0<=t<b<=100 and r-l>=20 and b-t>=20): raise ValueError('Recorte inválido')
                    image=image.crop((round(width*l/100),round(height*t/100),round(width*r/100),round(height*b/100)))
                if angle: image=image.transpose({90:Image.Transpose.ROTATE_90,180:Image.Transpose.ROTATE_180,270:Image.Transpose.ROTATE_270}[angle])
                with target.open('xb') as stream: image.save(stream,format='PNG')
            edit={'path':str(target.relative_to(self.root)),'sha256':fingerprint(target)[0],'original_sha256':original_digest}
        with closing(self.registry._connect()) as db, db:
            if edit: db.execute('INSERT OR REPLACE INTO page_edits VALUES (?,?,?)',(batch_id,ordinal,json.dumps(edit)))
            else: db.execute('DELETE FROM page_edits WHERE batch_id=? AND ordinal=?',(batch_id,ordinal))
            if ordinal==pair['front']: db.execute('DELETE FROM recognition_results WHERE batch_id=? AND front_page=?',(batch_id,ordinal))

    def display_page(self,batch_id,ordinal):
        source,digest=self.edited_page(batch_id,ordinal)
        with closing(self.registry._connect()) as db:
            row=db.execute('SELECT result FROM recognition_results WHERE batch_id=? AND front_page=?',(batch_id,ordinal)).fetchone()
        result=json.loads(row[0]) if row else {}
        angle=result.get('rotation_applied')
        if not angle: return source,digest
        derived=result.get('normalized_front',{})
        if derived.get('source_sha256')!=digest or derived.get('angle')!=angle: raise ValueError('Giro sin verificar')
        path=self.safe(derived['path'])
        if fingerprint(path)[0]!=derived['sha256']: raise ValueError('Imagen corregida alterada')
        return path,derived['sha256']

    def thumbnail(self,batch_id,ordinal):
        manifest,data=self.manifest(batch_id)
        index=next((n for n,p in enumerate(data['pages']) if p['ordinal']==ordinal),None)
        if index is None: raise ValueError('Página inexistente')
        with closing(self.registry._connect()) as db:
            edited=db.execute('SELECT 1 FROM page_edits WHERE batch_id=? AND ordinal=?',(batch_id,ordinal)).fetchone()
            rec=db.execute('SELECT result FROM recognition_results WHERE batch_id=? AND front_page=?',(batch_id,ordinal)).fetchone()
        if edited or (rec and json.loads(rec[0]).get('rotation_applied')): return self.display_page(batch_id,ordinal)[0]
        thumbs=data.get('thumbnails',[]); hashes=data.get('thumbnail_hashes',[])
        if index>=len(thumbs) or index>=len(hashes): return self.page(batch_id,ordinal)[0]
        path=self.safe((manifest.parent/thumbs[index]).relative_to(self.root))
        if not path.is_file() or fingerprint(path)[0]!=hashes[index]: return self.page(batch_id,ordinal)[0]
        return path

    def review(self,batch_id):
        _,data=self.manifest(batch_id)
        with closing(self.registry._connect()) as db:
            results={r['front_page']:json.loads(r['result']) for r in db.execute('SELECT * FROM recognition_results WHERE batch_id=?',(batch_id,))}
            saved={r['front_page']:json.loads(r['print_json']) if r['print_json'] else None for r in db.execute("SELECT front_page,print_json FROM specimens WHERE batch_id=? AND state IN ('saved','trash')",(batch_id,))}
        return [{**p,'recognition':results.get(p['front']), 'saved':p['front'] in saved,'saved_print':saved.get(p['front'])} for p in data['pairs']]

    def _row(self,row):
        result=dict(row); result['print']=json.loads(result.pop('print_json')) if result['print_json'] else None
        result.pop('print_json',None); result.pop('operation',None); return result

    def list(self,trash=False):
        with closing(self.registry._connect()) as db:
            return [self._row(r) for r in db.execute('SELECT * FROM specimens WHERE state=? ORDER BY id',('trash' if trash else 'saved',))]

    def get(self,ident):
        with closing(self.registry._connect()) as db:
            row=db.execute("SELECT * FROM specimens WHERE id=? AND state='saved'",(ident,)).fetchone()
        return self._row(row) if row else None

    def audit(self,progress=None,cancel=None):
        from backend.application.control import check_cancel
        errors=[]; checked=0
        with closing(self.registry._connect()) as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok': errors.append({'kind':'database'})
            if db.execute('PRAGMA foreign_key_check').fetchone(): errors.append({'kind':'foreign_keys'})
            rows=db.execute("SELECT id,front,back,operation,state FROM specimens ORDER BY id").fetchall()
            pending=db.execute("SELECT count(*) FROM reclass_operations WHERE state!='done'").fetchone()[0]
        if pending: errors.append({'kind':'pending_reclassification','count':pending})
        for n,row in enumerate(rows,1):
            check_cancel(cancel)
            if row['state']=='prepared': errors.append({'kind':'pending_specimen','id':row['id']}); continue
            try: expected=json.loads(row['operation'])
            except (ValueError,TypeError): errors.append({'kind':'journal','id':row['id']}); continue
            for i,side in enumerate(('front','back')):
                if not row[side]: continue
                checked+=1
                try:
                    if fingerprint(self.safe(row[side]))[0]!=expected[i]['sha256']: raise ValueError('Huella distinta')
                except (OSError,ValueError,IndexError,KeyError,TypeError): errors.append({'kind':'image','id':row['id'],'side':side})
            if progress: progress(n,len(rows))
        return {'specimens':len(rows),'checked':checked,'errors':errors}

    def trash(self,ident,restore=False):
        with closing(self.registry._connect()) as db, db:
            if db.execute("SELECT 1 FROM reclass_operations WHERE specimen_id=? AND state!='done'",(ident,)).fetchone(): raise ValueError('Operación pendiente de recuperación')
            if db.execute('UPDATE specimens SET state=? WHERE id=? AND state=?',('saved' if restore else 'trash',ident,'trash' if restore else 'saved')).rowcount!=1: raise ValueError('Ejemplar no disponible')

    def reclassify(self,ident,card):
        with closing(self.registry._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE'); row=db.execute("SELECT * FROM specimens WHERE id=? AND state='saved'",(ident,)).fetchone()
            if not row: raise ValueError('Ejemplar inexistente')
            if db.execute("SELECT 1 FROM reclass_operations WHERE specimen_id=? AND state!='done'",(ident,)).fetchone(): raise ValueError('Operación pendiente de recuperación')
            folder=f'02_Expansiones/{slug(card.expansion_id)}__{slug(card.expansion_name)}' if card else '03_Pendientes_de_identificar'
            name=f'{slug(card.local_id)}_{slug(card.name)}_{ident}' if card else ident
            files=[]
            for side,suffix in [('front','frente'),('back','reverso')]:
                if row[side]: files.append({'source':row[side],'target':f'{folder}/{name}_{suffix}{Path(row[side]).suffix.lower()}','sha256':fingerprint(self.safe(row[side]))[0]})
            op=str(uuid4()); db.execute('INSERT INTO reclass_operations VALUES (?,?,?,?,?)',(op,ident,json.dumps(asdict(card),ensure_ascii=False) if card else None,json.dumps(files),'prepared'))
        return self.finish_reclass(op)

    def finish_reclass(self,op):
        with closing(self.registry._connect()) as db:
            row=db.execute('SELECT * FROM reclass_operations WHERE id=?',(op,)).fetchone()
        if not row: raise ValueError('Operación inexistente')
        files=json.loads(row['files'])
        if row['state']=='prepared':
            for f in files: self.copy_verified(f)
            with closing(self.registry._connect()) as db, db:
                db.execute('UPDATE specimens SET print_json=?,front=?,back=? WHERE id=?',(row['print_json'],files[0]['target'],files[1]['target'] if len(files)>1 else None,row['specimen_id']))
                if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='specimen_details'").fetchone():
                    db.execute("UPDATE specimen_details SET variant='unknown' WHERE id=?",(row['specimen_id'],))
                db.execute("UPDATE reclass_operations SET state='committed' WHERE id=?",(op,))
        if row['state']!='done':
            for f in files:
                if f['source']==f['target']: continue
                source=self.safe(f['source']); target=self.safe(f['target']); archive=self.safe(f'.history/{op}/{source.name}')
                if fingerprint(target)[0]!=f['sha256']: raise ValueError('Destino alterado')
                if source.exists():
                    if fingerprint(source)[0]!=f['sha256']: raise ValueError('Origen alterado')
                    archive.parent.mkdir(parents=True,exist_ok=True)
                    if archive.exists(): raise ValueError('Colisión en historial')
                    source.rename(archive)
                elif not archive.is_file() or fingerprint(archive)[0]!=f['sha256']:
                    raise ValueError('Historial de reclasificación incompleto')
            with closing(self.registry._connect()) as db, db: db.execute("UPDATE reclass_operations SET state='done' WHERE id=?",(op,))
        return self.get(row['specimen_id'])

    def confirm(self,batch_id,front,card,*,variant='unknown'):
        from backend.application.valuation import VARIANTS
        if variant not in VARIANTS: raise ValueError('Acabado inválido')
        _,data=self.manifest(batch_id)
        pair=next((p for p in data['pairs'] if p['front']==front),None)
        if not pair or (data['batch']['mode']=='alternating' and pair['back'] is None): raise ValueError('Pareja incompleta')
        ident=str(uuid5(UUID(batch_id),str(front)))
        print_json=json.dumps(asdict(card),ensure_ascii=False) if card else None
        folder=f'02_Expansiones/{slug(card.expansion_id)}__{slug(card.expansion_name)}' if card else '03_Pendientes_de_identificar'
        name=f'{slug(card.local_id)}_{slug(card.name)}_{ident}' if card else ident
        files=[]
        for side,ordinal in [('frente',front),('reverso',pair['back'])]:
            if ordinal is None: continue
            path,digest=self.display_page(batch_id,ordinal)
            files.append({'source':str(path.relative_to(self.root)),'target':f'{folder}/{name}_{side}{path.suffix.lower()}','sha256':digest})
        with closing(self.registry._connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute('SELECT * FROM specimens WHERE id=?',(ident,)).fetchone()
            if row:
                if row['state']=='trash': raise ValueError('Ejemplar en papelera; restáuralo desde Mis cartas')
                if row['print_json']!=print_json: raise ValueError('Ejemplar ya registrado; requiere reclasificación')
            else:
                db.execute('INSERT INTO specimens VALUES (?,?,?,?,?,?,?,?,?)',(ident,batch_id,front,pair['back'],print_json,files[0]['target'],files[1]['target'] if len(files)>1 else None,json.dumps(files),'prepared'))
                if variant!='unknown':
                    db.execute('''CREATE TABLE IF NOT EXISTS specimen_details (id TEXT PRIMARY KEY REFERENCES specimens(id), variant TEXT NOT NULL, condition TEXT NOT NULL, notes TEXT NOT NULL, manual_mxn TEXT)''')
                    db.execute('INSERT INTO specimen_details VALUES (?,?,?,?,?)',(ident,variant,'unknown','',None))
        result=self.finish(ident)
        self.update_batch_status(batch_id)
        return result

    def update_batch_status(self,batch_id):
        _,data=self.manifest(batch_id)
        with closing(self.registry._connect()) as db:
            rows=db.execute("SELECT print_json FROM specimens WHERE batch_id=? AND state IN ('saved','trash')",(batch_id,)).fetchall()
        if len(rows)==len(data['pairs']): self.registry.set_status(batch_id,'completed_with_review' if any(r[0] is None for r in rows) else 'completed')

    def finish(self,ident):
        with closing(self.registry._connect()) as db:
            row=db.execute('SELECT * FROM specimens WHERE id=?',(ident,)).fetchone()
        if not row: raise ValueError('Ejemplar inexistente')
        if row['state']=='saved': return self._row(row)
        for file in json.loads(row['operation']): self.copy_verified(file)
        with closing(self.registry._connect()) as db, db:
            db.execute("UPDATE specimens SET state='saved' WHERE id=?",(ident,))
            return self._row(db.execute('SELECT * FROM specimens WHERE id=?',(ident,)).fetchone())

    def copy_verified(self,file):
        source=self.safe(file['source']); target=self.safe(file['target'])
        if fingerprint(source)[0]!=file['sha256']: raise ValueError('Staging alterado')
        target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():
            temp=target.parent/f'.{uuid4()}.part'
            created=False
            try:
                if clone_scan(source,temp):
                    created=True
                    with temp.open('rb') as dst: os.fsync(dst.fileno())
                else:
                    with source.open('rb') as src,temp.open('xb') as dst:
                        created=True; shutil.copyfileobj(src,dst); dst.flush(); os.fsync(dst.fileno())
                if fingerprint(temp)[0]!=file['sha256']: raise ValueError('Copia alterada')
                os.link(temp,target)
            finally:
                if created: temp.unlink(missing_ok=True)
        if fingerprint(target)[0]!=file['sha256']: raise ValueError('Colisión de archivo')

    def reconcile(self):
        with closing(self.registry._connect()) as db:
            ids=[r[0] for r in db.execute("SELECT id FROM specimens WHERE state='prepared'")]
        errors=[]
        for ident in ids:
            try:
                result=self.finish(ident); self.update_batch_status(result['batch_id'])
            except (OSError,ValueError): errors.append(ident)
        with closing(self.registry._connect()) as db: ops=[r[0] for r in db.execute("SELECT id FROM reclass_operations WHERE state!='done'")]
        for op in ops:
            try: self.finish_reclass(op)
            except (OSError,ValueError): errors.append(op)
        # A process can stop between the specimen commit and the batch status update.
        for batch in self.batches():
            if batch['status'] in {'preview_ready','completed','completed_with_review'} and batch['total'] is not None and batch['saved']==batch['total']:
                try: self.update_batch_status(batch['id'])
                except (OSError,ValueError): errors.append(batch['id'])
        return errors
