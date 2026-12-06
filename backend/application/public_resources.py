"""Prepare independent public metadata on the user's Mac. No collection input."""
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path, PurePosixPath
import json
import os
import platform
import subprocess
import tarfile
import tempfile
from backend.adapters.catalog.snapshot import extract

CATALOG_COMMIT = "f4c5c759a18d154fba6de71d96c49a56eac73602"
CATALOG_URL = f"https://codeload.github.com/tcgdex/cards-database/tar.gz/{CATALOG_COMMIT}"
CATALOG_NAME = "tcgdex-catalog-v3.json"
CATALOG_HASH = "ef3f341a5f423e06dac85958b8cab2800ade0e00394db74016e9be781d655ade"
CATALOG_COUNT = 56194
MODEL_URL = "https://github.com/TBLgGamin/pokeum/releases/download/v2.0.1/dinov2s-ft-v1.onnx"
MODEL_NAME = "dinov2s-ft-v1.onnx"
MODEL_HASH = "a9d4ddb5f5df122cda7c833b1d5617ac75b044df42ef2671374ebf30475bce7c"
TESSDATA_URL = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/"
TESSDATA = {
    "LICENSE": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "eng.traineddata": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "jpn.traineddata": "1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d",
    "spa.traineddata": "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464",
}


def digest(data):
    return sha256(data).hexdigest()


def file_hash(path):
    if not path.is_file() or path.is_symlink():
        return None
    h=sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):
            h.update(block)
    return h.hexdigest()


def canonical_catalog(prints):
    rows=sorted(prints,key=lambda x:(x.expansion_id,x.local_id,x.language,x.name,x.expansion_name,x.code or "",x.total or 0,x.series_id))
    return json.dumps({"version":CATALOG_COMMIT,"prints":[asdict(p) for p in rows]},
                      ensure_ascii=False,separators=(",",":")).encode("utf-8")


def extract_metadata(archive, target):
    """Read only regular TS metadata; never execute TS or extract general archive paths."""
    count=total=0
    with tarfile.open(archive,"r:gz") as src:
        for member in src:
            count+=1
            if count>150000: raise ValueError("Archivo de catálogo demasiado grande")
            path=PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts: raise ValueError("Ruta de archivo no válida")
            parts=path.parts[1:]
            if len(parts) not in (2,3,4) or parts[0] not in ("data","data-asia") or not parts[-1].endswith(".ts"):
                continue
            if not member.isfile() or member.size>1024*1024: raise ValueError("Metadato no válido")
            total+=member.size
            if total>256*1024*1024: raise ValueError("Catálogo descomprimido demasiado grande")
            dest=target.joinpath(*parts)
            dest.parent.mkdir(parents=True,exist_ok=True)
            stream=src.extractfile(member)
            if stream is None: raise ValueError("Metadato ausente")
            with stream, dest.open("xb") as out:
                out.write(stream.read())


def install_verified(path, payload, expected):
    if digest(payload)!=expected: raise ValueError(f"Huella inesperada: {path.name}")
    if path.exists() or path.is_symlink():
        if file_hash(path)==expected: return
        raise ValueError(f"Ya existe {path.name} con contenido distinto; usa otra carpeta de recursos")
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.parent.is_symlink(): raise ValueError("Carpeta de recursos enlazada")
    with tempfile.TemporaryDirectory(prefix=".prepare-",dir=path.parent) as tmp:
        staged=Path(tmp)/path.name
        staged.write_bytes(payload)
        os.link(staged,path)  # atomic no-overwrite, including concurrent setup


def download(url, path, maximum):
    # macOS includes curl. TLS verification is never disabled; no credentials
    # or local filenames are sent to the provider.
    subprocess.run(["/usr/bin/curl","--fail","--location","--silent","--show-error",
                    "--proto","=https","--proto-redir","=https","--connect-timeout","20",
                    "--max-time","300","--max-filesize",str(maximum),"--output",str(path),url],check=True)
    if not path.is_file() or path.stat().st_size>maximum: raise ValueError("Descarga fuera de los límites")


def ensure_root(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError("Elige una carpeta de recursos normal")
    if any((path/name).exists() for name in ("inventory.sqlite3",".pokearchivo.lock","02_Expansiones","05_Respaldos")):
        raise ValueError("La carpeta elegida es una colección; no se modifica")
    path.mkdir(parents=True,exist_ok=True)


def status(path, arch=None):
    arch=arch or platform.machine()
    result={CATALOG_NAME:file_hash(path/CATALOG_NAME)==CATALOG_HASH}
    if arch=="x86_64":
        result.update({f"tessdata-intel/{k}":file_hash(path/"tessdata-intel"/k)==v for k,v in TESSDATA.items()})
    return result


def prepare(path, *, arch=None, visual_model=False, downloader=download):
    arch=arch or platform.machine()
    if arch not in ("arm64","x86_64"): raise ValueError("Arquitectura macOS no admitida")
    path=Path(path).absolute(); ensure_root(path)
    with tempfile.TemporaryDirectory(prefix=".download-",dir=path) as temp:
        tmp=Path(temp)
        if file_hash(path/CATALOG_NAME)!=CATALOG_HASH:
            if (path/CATALOG_NAME).exists() or (path/CATALOG_NAME).is_symlink():
                raise ValueError("Catálogo existente distinto; usa una carpeta nueva")
            print("Descargando metadatos del catálogo TCGdex (versión fijada)…",flush=True)
            archive=tmp/"catalog.tar.gz"
            downloader(CATALOG_URL,archive,160*1024*1024)
            tree=tmp/"metadata"; tree.mkdir()
            extract_metadata(archive,tree)
            prints,_=extract(tree)
            if len(prints)!=CATALOG_COUNT: raise ValueError("Cantidad de impresiones distinta de la versión fijada")
            install_verified(path/CATALOG_NAME,canonical_catalog(prints),CATALOG_HASH)
        if arch=="x86_64":
            for name,expected in TESSDATA.items():
                target=path/"tessdata-intel"/name
                if file_hash(target)==expected: continue
                if target.exists() or target.is_symlink(): raise ValueError(f"Recurso existente distinto: {name}")
                print(f"Descargando OCR Intel: {name}",flush=True)
                staged=tmp/name
                downloader(TESSDATA_URL+name,staged,16*1024*1024)
                install_verified(target,staged.read_bytes(),expected)
        if visual_model and file_hash(path/MODEL_NAME)!=MODEL_HASH:
            if (path/MODEL_NAME).exists() or (path/MODEL_NAME).is_symlink(): raise ValueError("Modelo existente distinto")
            print("Descargando el modelo visual opcional de Pokeum...",flush=True)
            staged=tmp/MODEL_NAME
            downloader(MODEL_URL,staged,128*1024*1024)
            install_verified(path/MODEL_NAME,staged.read_bytes(),MODEL_HASH)
    result=status(path,arch)
    if not all(result.values()): raise ValueError("Revisión de recursos incompleta")
    print("RESOURCES_OK: catálogo y OCR requerido comprobados; no se descargaron imágenes de cartas.",flush=True)
    return result
