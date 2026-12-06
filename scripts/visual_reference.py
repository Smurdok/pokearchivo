"""Download bounded public reference subset; no private data sent."""
import argparse
import json
from pathlib import Path
import time
import subprocess
import re
from PIL import Image
from io import BytesIO
from hashlib import sha256
from backend.adapters.catalog.snapshot import load_snapshot

def main():
    p=argparse.ArgumentParser(); p.add_argument('catalog',type=Path); p.add_argument('target',type=Path); p.add_argument('--limit',type=int,default=128); p.add_argument('--expansion',default='30th'); p.add_argument('--language',default='en'); args=p.parse_args()
    version,cards=load_snapshot(args.catalog); args.target.mkdir(exist_ok=True)
    selected=[c for c in cards if c.expansion_id==args.expansion and c.language==args.language][:args.limit]
    records=[]; consecutive=0
    for card in selected:
        if not all(re.fullmatch(r'[A-Za-z0-9._-]+',v) and v not in {'.','..'} for v in (card.language,card.series_id,card.expansion_id,card.local_id)): continue
        url=f'https://assets.tcgdex.net/{card.language}/{card.series_id}/{card.expansion_id}/{card.local_id}/high.png'
        path=args.target/f'{card.local_id}.png'
        try:
            if not path.exists():
                raw=subprocess.run(['curl','-fsS','--max-time','12','--max-filesize','4000000',url],check=True,capture_output=True).stdout
                if len(raw)>4_000_000: raise ValueError('Imagen demasiado grande')
                with Image.open(BytesIO(raw)) as image:
                    if image.format!='PNG' or image.width*image.height>4_000_000: raise ValueError('Formato inválido')
                    image.verify()
                with path.open('xb') as f: f.write(raw)
                time.sleep(.2)
            records.append({'provider_id':card.provider_id,'language':card.language,'file':path.name,'sha256':sha256(path.read_bytes()).hexdigest()})
            consecutive=0
        except (subprocess.CalledProcessError,ValueError,OSError) as e:
            print(card.local_id,type(e).__name__,flush=True)
            consecutive+=1
            if consecutive>=3 or (isinstance(e,subprocess.CalledProcessError) and b'429' in e.stderr): break
    with (args.target/'references.json').open('x',encoding='utf-8') as f: json.dump({'catalog_version':version,'records':records},f)
    print('references',len(records),'of',len(selected),flush=True)

if __name__=='__main__': main()
