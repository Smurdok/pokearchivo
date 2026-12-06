"""Retain previous verified embeddings; add references and lower-region pHash."""
import argparse,json
from pathlib import Path
from hashlib import sha256
import numpy as np
from backend.adapters.recognition.visual import VisualEncoder,load_index,save_index,perceptual_hash

def main():
    p=argparse.ArgumentParser(); p.add_argument('base',type=Path); p.add_argument('output',type=Path); p.add_argument('folders',nargs='+',type=Path); args=p.parse_args()
    encoder=VisualEncoder(Path('build/PokeArchivo-resources/dinov2s-ft-v1.onnx')); records={}; version=None
    for folder in args.folders:
        manifest=json.loads((folder/'references.json').read_text()); version=version or manifest['catalog_version']
        if manifest['catalog_version']!=version: raise ValueError('Versiones de catálogo distintas')
        for r in manifest['records']:
            path=folder/r['file']; key=(r['provider_id'],r['language'])
            if sha256(path.read_bytes()).hexdigest()!=r['sha256']: raise ValueError('Referencia alterada')
            records[key]=path
    matrix,keys=load_index(args.base,encoder.version,version); previous=dict(zip(map(tuple,keys),matrix)); vectors=[]; hashes=[]; footers=[]
    for key,path in records.items():
        vectors.append(previous[key] if key in previous else encoder.embed(path)); hashes.append(perceptual_hash(path)); footers.append(perceptual_hash(path,footer=True))
    if not set(previous)<=set(records): raise ValueError('Faltan referencias anteriores')
    save_index(args.output,np.stack(vectors),list(records),encoder.version,version,hashes=np.stack(hashes),footer_hashes=np.stack(footers)); print('references',len(records))

if __name__=='__main__': main()
