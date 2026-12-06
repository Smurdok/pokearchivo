"""Verify archive names and resource exclusion. Does not certify embedded binary contents."""
import argparse
from pathlib import PurePosixPath
from zipfile import ZipFile

FORBIDDEN={".sqlite",".sqlite3",".db",".sqlite-wal",".sqlite-shm",".pdf",".onnx",".npz",".npy",
           ".traineddata",".safetensors",".xlsx",".csv",".pem",".key",".p12",".jpg",".jpeg",".png",".tiff",".webp",".heic"}
PRIVATE={".git",".staging",".history",".pokearchivo.lock","00_pdf_por_procesar","01_pdf_procesados",
         "02_expansiones","03_pendientes_de_identificar","04_exportaciones","05_respaldos","collections",
         "private","vendor-src","marketing-work","wheelhouse","__pycache__"}

def audit(path,binary=False):
    with ZipFile(path) as z:
        if z.testzip(): raise ValueError("CRC incorrecto")
        count=0
        for member in z.infolist():
            if member.is_dir(): continue
            name=PurePosixPath(member.filename); lower=name.name.lower()
            parts={p.lower() for p in name.parts}
            if name.is_absolute() or ".." in name.parts or PRIVATE & parts or lower.startswith("._") or "__macosx" in parts or lower==".ds_store":
                raise ValueError(f"Entrada no permitida: {name}")
            if lower.startswith(("tcgdex-catalog",".env")) or name.suffix.lower() in FORBIDDEN:
                raise ValueError(f"Recurso o dato no permitido: {name}")
            if not binary and name.suffix.lower() not in {".py",".swift",".sh",".command",".md",".txt",".sha256",".svg",".html",".css",".js",".yml",".yaml",""}:
                raise ValueError(f"Formato no permitido: {name}")
            if "PokeArchivo-resources" in name.parts and name.name!="LEEME.md":
                raise ValueError(f"El paquete trae recursos preexistentes: {name}")
            count+=1
        names=z.namelist()
        if binary and not any(s.endswith("/Preparar_recursos.command") for s in names):
            raise ValueError("Falta el preparador")
    return count

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("archive");p.add_argument("--binary",action="store_true");a=p.parse_args()
    print("PUBLIC_ARCHIVE_OK",audit(a.archive,a.binary))
