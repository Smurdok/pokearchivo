"""Verified local snapshots; restoration only to a new empty directory."""
import hashlib,json,sqlite3,tempfile,zipfile,shutil,os,re
from contextlib import closing
from pathlib import Path,PurePosixPath
from uuid import uuid4
from datetime import datetime,timezone
from backend.persistence.import_registry import fingerprint

FOLDERS={'.staging','.history','02_Expansiones','03_Pendientes_de_identificar'}

def create_backup(inventory):
    root=inventory.root; target=inventory.safe('05_Respaldos'); target.mkdir(exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S'); archive=target/f'PokeArchivo-{stamp}-{uuid4().hex[:8]}.zip'
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        db=Path(tmp)/'inventory.sqlite3'
        with closing(sqlite3.connect(inventory.registry.db)) as source,closing(sqlite3.connect(db)) as dest: source.backup(dest)
        files=[(db,'inventory.sqlite3')]
        for name in FOLDERS:
            folder=inventory.safe(name)
            if folder.exists():
                for path in folder.rglob('*'):
                    if path.is_symlink(): raise ValueError('No se respaldan enlaces simbólicos')
                    if path.is_file(): files.append((path,str(path.relative_to(root))))
        records=[]
        partial=Path(tmp)/'backup.zip'
        with zipfile.ZipFile(partial,'x',compression=zipfile.ZIP_STORED,allowZip64=True) as z:
            for path,name in files:
                digest,size=fingerprint(path); z.write(path,name); records.append({'path':name,'sha256':digest,'size':size})
            z.writestr('backup-manifest.json',json.dumps({'version':1,'files':records}))
        verify_backup(partial)
        os.link(partial,archive)
    return archive

def verify_backup(archive):
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist())>200_000: raise ValueError('Respaldo demasiado grande')
        try:
            manifest_info=z.getinfo('backup-manifest.json')
            if manifest_info.file_size>32_000_000 or manifest_info.compress_type!=zipfile.ZIP_STORED: raise ValueError('Manifest no admitido')
            manifest=json.loads(z.read('backup-manifest.json')); records=manifest['files']
            names=[r['path'] for r in records]
            if not isinstance(records,list) or not all(isinstance(n,str) for n in names): raise ValueError('Manifest inválido')
            if manifest['version']!=1 or len(names)!=len(set(names)) or len(z.namelist())!=len(set(z.namelist())) or set(z.namelist())!=set(names)|{'backup-manifest.json'}: raise ValueError('Manifest inválido')
        except (KeyError,TypeError,AttributeError): raise ValueError('Manifest inválido') from None
        total=0
        for r in records:
            path=PurePosixPath(r['path'])
            if not path.parts or str(path)!=r['path'] or path.is_absolute() or '..' in path.parts or '\\' in str(path) or (str(path)!='inventory.sqlite3' and (len(path.parts)<2 or path.parts[0] not in FOLDERS)): raise ValueError('Ruta inválida en respaldo')
            info=z.getinfo(r['path']); total+=info.file_size
            if info.is_dir() or info.compress_type!=zipfile.ZIP_STORED or type(r.get('size')) is not int or info.file_size!=r['size'] or not isinstance(r.get('sha256'),str) or not re.fullmatch('[0-9a-f]{64}',r['sha256']): raise ValueError('Tamaño, formato o huella incorrectos')
            digest=hashlib.sha256()
            with z.open(info) as f:
                for chunk in iter(lambda:f.read(1024*1024),b''): digest.update(chunk)
            if digest.hexdigest()!=r['sha256']: raise ValueError('Respaldo alterado')
        if 'inventory.sqlite3' not in {r['path'] for r in records}: raise ValueError('Base ausente')
        return records,total

def restore_backup(archive,destination):
    given=Path(destination)
    if given.is_symlink(): raise ValueError('Destino inválido')
    destination=given.resolve(); destination.mkdir(parents=True,exist_ok=True)
    if any(destination.iterdir()): raise ValueError('La restauración requiere una carpeta nueva y vacía')
    records,total=verify_backup(archive)
    if shutil.disk_usage(destination).free<total: raise ValueError('Espacio insuficiente')
    # Prepare in a private sibling directory; publish only a verified complete restore.
    with tempfile.TemporaryDirectory(prefix='.pokearchivo-restore-',dir=destination.parent) as tmp:
        stage=Path(tmp)/'collection'; stage.mkdir()
        with zipfile.ZipFile(archive) as z:
            for r in records:
                path=stage/r['path']; path.parent.mkdir(parents=True,exist_ok=True)
                with z.open(r['path']) as source,path.open('xb') as target: shutil.copyfileobj(source,target)
                if fingerprint(path)!=(r['sha256'],r['size']): raise ValueError('Restauración incompleta')
        with closing(sqlite3.connect((stage/'inventory.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
            if db.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or db.execute('PRAGMA foreign_key_check').fetchone(): raise ValueError('Base restaurada inválida')
            if db.execute('PRAGMA user_version').fetchone()[0]!=1: raise ValueError('Versión de respaldo incompatible')
        if destination.is_symlink() or any(destination.iterdir()): raise ValueError('Destino dejó de estar vacío')
        os.replace(stage,destination)
    return destination
