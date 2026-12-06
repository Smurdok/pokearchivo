"""Single desktop worker; UI polls actual durable batch state."""
import fcntl,logging,errno,json,unicodedata
import threading
from pathlib import Path
from backend.persistence.inventory import Inventory
from backend.persistence.import_registry import DuplicateSource
from backend.application.pdf_import import prepare_pdf
from backend.application.image_import import prepare_images
from backend.application.recovery import retry_stopped
from backend.application.control import ImportCancelled
from backend.application.batch_review import BatchPlanner


class Workspace:
    def __init__(self, prints, engine=None):
        self.prints=prints; self.engine=engine; self.inventory=None; self.lock=None
        self.planner=BatchPlanner(prints,matcher=getattr(engine,'matcher',None),
                                  indexed_ids=getattr(engine,'indexed_ids',None))
        self.guard=threading.RLock(); self.worker=None; self.cancel=threading.Event(); self.job=None

    def select(self,root):
        with self.guard:
            if self.worker and self.worker.is_alive(): raise ValueError('Espera a que termine el proceso')
            root=Path(root).resolve(); root.mkdir(parents=True,exist_ok=True)
            if self.inventory and self.inventory.root==root: return
            if not (root/'inventory.sqlite3').exists() and any(p.name not in {'.DS_Store','.pokearchivo.lock'} for p in root.iterdir()):
                raise ValueError('Elige una carpeta vacía o una colección existente de PokéArchivo')
            if (root/'.pokearchivo.lock').is_symlink(): raise ValueError('Archivo de bloqueo inválido')
            lock=(root/'.pokearchivo.lock').open('a')
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                inventory=Inventory(root)
                for batch in inventory.batches():
                    if batch['status']=='running':
                        # A complete manifest may have reached disk just before the status commit.
                        try:
                            _,data=inventory.manifest(batch['id']); registered=inventory.registry.get(batch['id'])
                            if data['batch']['sha256']!=registered.sha256 or data['batch']['mode']!=registered.mode or not data['pages']: raise ValueError('Lote incompatible')
                            for page in data['pages']: inventory.page(batch['id'],page['ordinal'])
                            inventory.registry.set_status(batch['id'],'preview_ready')
                        except (OSError,ValueError,KeyError,TypeError): inventory.registry.set_status(batch['id'],'failed')
                errors=inventory.reconcile()
            except BlockingIOError:
                lock.close(); raise ValueError('La colección está abierta en otra instancia de PokéArchivo') from None
            except Exception:
                lock.close(); raise
            if self.lock: self.lock.close()
            self.lock=lock; self.inventory=inventory; self.job={'status':'error','message':'Hay operaciones pendientes de recuperar'} if errors else None

    def relocate(self,name,parent=None):
        """Rename/move the entire active collection, retaining its exclusive lock."""
        with self.guard:
            if not self.inventory: raise ValueError('Selecciona una colección')
            if self.worker and self.worker.is_alive(): raise ValueError('Espera a que termine el proceso')
            name=name.strip()
            if not name or name.startswith('.') or any(c in '/\\:' or unicodedata.category(c)=='Cc' for c in name) or len(name.encode('utf-8'))>255:
                raise ValueError('Escribe un nombre de carpeta válido')
            inventory=self.inventory; old=inventory.root
            parent=Path(parent).resolve(strict=True) if parent is not None else old.parent
            if not parent.is_dir() or parent==old or parent.is_relative_to(old):
                raise ValueError('Elige una ubicación fuera de la colección actual')
            target=parent/name
            if target==old: return old
            if target.exists() or target.is_symlink():
                raise ValueError('Ya existe una carpeta con ese nombre. Elige otro nombre o ubicación.')
            if old.stat().st_dev!=parent.stat().st_dev:
                raise ValueError('Elige una carpeta del mismo disco. Para otro disco, utiliza un respaldo y restauración.')
            # Interrupted imports need their original source paths for retry.
            for batch in inventory.batches():
                if batch['status'] not in {'queued','running','failed','cancelled'}: continue
                source_paths=[inventory.registry.get(batch['id']).source_path]
                request=inventory.safe(f".staging/{batch['id']}/request.json")
                if request.is_file():
                    source_paths.extend(r['path'] for r in json.loads(request.read_text())['sources'])
                if any(p and Path(p).resolve().is_relative_to(old) for p in source_paths):
                    raise ValueError('Hay una importación interrumpida con fuentes dentro de la colección. Termínala antes de moverla.')
            # Reserve a new empty directory so an existing collection cannot be
            # overwritten. The same-volume rename moves the whole tree atomically.
            target.mkdir(exist_ok=False)
            try:
                old.rename(target)
            except OSError as exc:
                target.rmdir()
                if exc.errno==errno.EXDEV: raise ValueError('Elige una ubicación en el mismo disco') from exc
                raise
            inventory.root=target; inventory.registry.root=target; inventory.registry.db=target/'inventory.sqlite3'
            return target

    def start(self,paths,mode,allow_repeat=False,batch_id=None):
        with self.guard:
            if not self.inventory: raise ValueError('Selecciona una colección')
            if self.worker and self.worker.is_alive(): raise ValueError('Ya hay un proceso en curso')
            inv=self.inventory; self.cancel.clear(); self.job={'status':'running','stage':'Preparando páginas','done':0,'total':None}
            def run():
                try:
                    if batch_id:
                        retry_stopped(inv.root,batch_id,cancel=self.cancel.is_set); bid=batch_id
                    elif len(paths)==1 and paths[0].suffix.lower()=='.pdf':
                        bid=prepare_pdf(paths[0],inv.root,mode,allow_repeat=allow_repeat,cancel=self.cancel.is_set).batch.id
                    else:
                        bid=prepare_images(paths,inv.root,mode,allow_repeat=allow_repeat,cancel=self.cancel.is_set).batch.id
                    self.recognize(inv,bid)
                except DuplicateSource as e: self.job={'status':'duplicate','batch_id':e.existing.id,'message':str(e)}
                except ImportCancelled: self.job={'status':'cancelled','message':'Importación cancelada; fuentes intactas'}
                except Exception as e: self.job={'status':'error','message':str(e) if isinstance(e,ValueError) else 'No se pudo procesar el lote. Revisa archivos y permisos.'}
            self.worker=threading.Thread(target=run,daemon=True); self.worker.start()

    def start_audit(self):
        with self.guard:
            if not self.inventory or (self.worker and self.worker.is_alive()): raise ValueError('Espera a que termine el proceso')
            inv=self.inventory; self.cancel.clear(); self.job={'kind':'audit','status':'running','stage':'Verificando colección','done':0,'total':None}
            def progress(done,total): self.job={'kind':'audit','status':'running','stage':'Verificando colección','done':done,'total':total}
            def run():
                try:
                    result=inv.audit(progress,self.cancel.is_set); count=len(result['errors'])
                    self.job={'kind':'audit','status':'partial' if count else 'ready','stage':'Verificación completada','done':result['specimens'],'total':result['specimens'],'message':f"{result['checked']} imágenes verificadas; {count} incidencias. No se modificaron archivos.", 'audit':result}
                except ImportCancelled: self.job={'kind':'audit','status':'cancelled','message':'Verificación detenida'}
                except Exception: self.job={'kind':'audit','status':'error','message':'No se pudo comprobar la colección'}
            self.worker=threading.Thread(target=run,daemon=True); self.worker.start()

    def recognize(self,inv,bid,force=False):
        pairs=inv.review(bid); total=len(pairs); preserved=0
        for i,pair in enumerate(pairs):
            self.job={'status':'running','stage':'Reconociendo cartas','done':i,'total':total,'batch_id':bid}
            if self.cancel.is_set(): raise ImportCancelled()
            cached=pair['recognition']
            if pair['saved']: continue
            if cached and not self.engine: continue
            if cached and not force and self.engine and (
                cached.get('recognition_version')==getattr(self.engine,'recognition_version',None)
                and cached.get('index_fingerprint')==getattr(self.engine,'index_fingerprint',None)
                and cached.get('index_version')==getattr(self.engine,'catalog_version',None)
                and not cached.get('rotation_proposal') and not cached.get('orientation_uncertain')
                and cached.get('status')!='error'
            ): continue
            if self.engine:
                try: result=self.engine.identify(inv.edited_page(bid,pair['front'])[0])
                except Exception: result={'status':'error','candidates':[],'warnings':['Reconocimiento no disponible; busca manualmente']}
            else: result={'status':'unidentified','candidates':[],'warnings':['Motor no disponible; busca manualmente']}
            if cached and (result.get('status')=='error' or
                           ('OCR no disponible' in result.get('warnings',[]) and not result.get('ocr_raw'))):
                # A failed retry must not erase the user's earlier proposals.
                preserved+=1
                continue
            inv.save_recognition(bid,pair['front'],result)
        self.job={'status':'partial' if preserved else 'ready','batch_id':bid,'done':total,'total':total}
        if preserved:
            self.job.update(stage='Reanálisis parcial',message=f'{preserved} cartas no se pudieron releer; se conservaron sus propuestas anteriores.')

    def resume_recognition(self,bid,force=False):
        with self.guard:
            if not self.inventory or (self.worker and self.worker.is_alive()): raise ValueError('Proceso activo o colección no seleccionada')
            if not self.engine: raise ValueError('Motor de reconocimiento local no disponible')
            inv=self.inventory; inv.manifest(bid); self.cancel.clear()
            self.job={'status':'running','stage':'Reconociendo cartas','batch_id':bid}
            def run():
                try: self.recognize(inv,bid,force=force)
                except ImportCancelled: self.job={'status':'cancelled','batch_id':bid,'message':'Reconocimiento detenido'}
                except Exception: self.job={'status':'error','batch_id':bid,'message':'No se pudo continuar el reconocimiento'}
            self.worker=threading.Thread(target=run,daemon=True); self.worker.start()

    def batch_plan(self,bid,language=None):
        if not self.inventory: raise ValueError('Selecciona una colección')
        return self.planner.plan(self.inventory.review(bid),language)

    def refresh_prices(self,force=False,specimen_id=None,excel=False,expansion=None,refresh=True):
        from backend.application.valuation import Valuation,ERROR_LABELS,PRICE_PARSER_VERSION,now
        import json
        from datetime import datetime,timedelta
        from backend.application.export import export_collection
        with self.guard:
            if not self.inventory or (self.worker and self.worker.is_alive()): raise ValueError('Espera a que termine el proceso')
            inv=self.inventory; service=Valuation(inv)
            rows=[r for r in service.report()['rows'] if (expansion is None or (r['print'] or {}).get('expansion_id')==expansion) and (specimen_id is None or r['id']==specimen_id)]
            if specimen_id is not None and (not rows or not rows[0]['print']): raise ValueError('Identifica primero el ejemplar')
            if excel and not rows: raise ValueError('No hay cartas guardadas para exportar')
            keys=sorted({(r['provider_id'],r['print']['language']) for r in rows if r['print']}) if refresh else []
            kind='excel' if excel else 'prices'; started=now().isoformat()
            self.cancel.clear(); self.job={'kind':kind,'status':'running','stage':'Consultando TCGdex' if refresh else 'Preparando Excel','done':0,'total':len(keys)}
            def run():
                done=errors=consecutive=references=missing=reused=0; reason=None
                try:
                    for identity,language in keys:
                        if self.cancel.is_set(): break
                        entry=service.cache_entry(identity,language)
                        fresh=bool(not force and entry and not entry['error'] and entry['quotes']!='{}' and entry['fetched'] and now()-datetime.fromisoformat(entry['fetched'])<timedelta(hours=24) and all(q.get('parser_version')==PRICE_PARSER_VERSION for q in json.loads(entry['quotes']).values()))
                        if fresh: reused+=1; ok=True
                        else: ok=service.refresh_card(identity,language); entry=service.cache_entry(identity,language)
                        done+=1
                        if ok:
                            consecutive=0
                            if entry and entry['quotes']!='{}': references+=1
                            else: missing+=1
                        else:
                            errors+=1; code=entry['error'] if entry else 'local'; reason=ERROR_LABELS.get(code,'No se pudo consultar el proveedor')
                            consecutive=consecutive+1 if code in {'network','timeout','server','local'} else 0
                            if code in {'tls','rate_limit'} or consecutive>=3: break
                        self.job={'kind':kind,'status':'running','stage':'Consultando referencias de precio','done':done,'total':len(keys),'references':references,'missing':missing,'errors':errors,'reused':reused}
                        if not fresh and self.cancel.wait(.3): break
                except Exception:
                    reason='No se pudo completar la consulta local'; errors+=1
                status='cancelled' if self.cancel.is_set() else 'ready' if done==len(keys) and not errors else 'partial'
                message=f'{references} impresiones con referencias; {missing} sin datos; {errors} fallidas; {len(keys)-done} pendientes; {reused} reutilizadas.'+(f' {reason}.' if reason else '')+' Se conserva la caché previa ante fallos.' if refresh else 'Exportación con datos de caché local; no se consultó el proveedor.'
                summary={'started':started if refresh else None,'message':message,'status':status}
                final={'kind':kind,'status':status,'stage':'Precios actualizados' if status=='ready' else 'Consulta de precios detenida','done':done,'total':len(keys),'references':references,'missing':missing,'errors':errors,'reused':reused,'reason':reason,'message':message}
                if excel and not self.cancel.is_set():
                    try:
                        def progress(n,total):
                            self.job={**final,'status':'running','stage':'Generando Excel con imágenes','done':n,'total':total}
                        progress(0,len(rows))
                        path=export_collection(inv,'xlsx','tcgplayer',expansion,refresh_summary=summary,cancel=self.cancel.is_set,progress=progress)
                        final.update(stage='Excel generado' if status=='ready' else 'Excel generado con consultas pendientes',name=path.name,message=f'{path.name} · {message}',exported=True)
                    except ImportCancelled:
                        final.update(status='cancelled',stage='Exportación cancelada',message='No se publicó ningún Excel.')
                    except Exception:
                        logging.getLogger('pokearchivo').exception('Error al generar Excel')
                        final.update(status='error',stage='No se pudo generar Excel',message='Revisa el espacio y permisos de la carpeta de exportaciones. Los precios consultados se conservan.')
                self.job=final
                logging.getLogger('pokearchivo').info('Precios: estado=%s consultadas=%d total=%d errores=%d',status,done,len(keys),errors)
            self.worker=threading.Thread(target=run,daemon=True); self.worker.start()

    def export_excel(self,refresh=True,expansion=None):
        self.refresh_prices(force=refresh,excel=True,expansion=expansion,refresh=refresh)

    def start_bulk(self,bid,selection,*,verified=False,language=None):
        """Validate the displayed suggestions again under the collection lock."""
        from backend.application.valuation import VARIANTS
        with self.guard:
            if not self.inventory or (self.worker and self.worker.is_alive()): raise ValueError('Espera a que termine el proceso')
            if not verified or not selection: raise ValueError('Confirma los ejemplares seleccionados')
            inv=self.inventory
            plan=self.batch_plan(bid,language)
            eligible={p['front']:p for p in plan['items'] if p['state']=='suggested'}
            tasks=[]; seen=set()
            for choice in selection:
                front=choice['front']; pair=eligible.get(front); suggestion=pair['suggestion'] if pair else None
                if front in seen or not suggestion or choice.get('back')!=pair['back'] or (choice['provider_id'],choice['language'])!=(suggestion['provider_id'],suggestion['language']):
                    raise ValueError('La selección cambió o contiene una carta que requiere revisión. Actualiza el lote.')
                seen.add(front)
                variant=choice.get('variant','unknown')
                if variant not in VARIANTS: raise ValueError('Acabado inválido')
                tasks.append((front,self.planner.catalog[(choice['provider_id'],choice['language'])],variant))
            self.cancel.clear(); self.job={'kind':'bulk','status':'running','stage':'Guardando cartas','batch_id':bid,'done':0,'total':len(tasks),'saved':0}
            def run():
                saved=0; failures=[]; done=0
                for front,card,variant in tasks:
                    if self.cancel.is_set(): break
                    try:
                        inv.confirm(bid,front,card,variant=variant); saved+=1
                    except (OSError,ValueError): failures.append(front)
                    except Exception: failures.append(front)
                    done+=1; self.job={'kind':'bulk','status':'running','stage':'Guardando cartas','batch_id':bid,'done':done,'total':len(tasks),'saved':saved}
                self.job={'kind':'bulk','status':'ready' if done==len(tasks) and not failures else 'partial','batch_id':bid,'done':done,'total':len(tasks),'saved':saved,'failures':failures,'message':f'{saved} cartas guardadas. Las restantes no se confirmaron.'}
            self.worker=threading.Thread(target=run,daemon=True); self.worker.start()

    def close(self):
        self.cancel.set()
        if self.worker: self.worker.join(timeout=65)
        if self.lock and not (self.worker and self.worker.is_alive()): self.lock.close()
