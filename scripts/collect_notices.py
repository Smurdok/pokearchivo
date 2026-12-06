"""Collect exact available license files from the build environment. Not legal certification."""
from pathlib import Path
from importlib.metadata import distributions
import argparse
import re
import shutil
import sys

def main():
    parser=argparse.ArgumentParser(); parser.add_argument("output",type=Path); args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    rows=[]
    for dist in sorted(distributions(),key=lambda d:d.metadata.get("Name","").lower()):
        name=dist.metadata.get("Name","unknown")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+",name): continue
        target=args.output/name
        copied=0
        for f in dist.files or ():
            p=Path(str(f))
            if p.is_absolute() or ".." in p.parts or "__pycache__" in p.parts: continue
            if p.suffix.lower() in {".py",".pyc",".so",".dylib",".pyd"}: continue
            in_license_dir="licenses" in (x.lower() for x in p.parts) and p.suffix.lower() in {"",".txt",".md",".rst",".html"}
            named_notice=re.match(r"^(licen[cs]e|notice|copying|copyright|third.party.notices)([._-]|$)",p.name,re.I)
            if not in_license_dir and not named_notice: continue
            src=Path(dist.locate_file(f))
            if src.is_symlink() or not src.is_file(): continue
            dest=target/p; dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(src,dest); copied+=1
        rows.append(f"{name} {dist.version}: {copied} archivos de aviso disponibles")
    for candidate in (Path(sys.base_prefix)/"LICENSE.txt",Path(sys.base_prefix)/"LICENSE"):
        if candidate.is_file(): shutil.copy2(candidate,args.output/"Python-LICENSE.txt"); break
    (args.output/"INVENTARIO.txt").write_text("\n".join(rows)+"\nRevisión de obligaciones y avisos nativos pendiente; no es certificación.\n",encoding="utf-8")
    print("NOTICES_STAGED",len(rows))

if __name__=="__main__": main()
