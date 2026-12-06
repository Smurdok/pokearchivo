"""Combine verified public reference caches, never private specimens."""
import argparse,json
from pathlib import Path
from hashlib import sha256
import numpy as np
from backend.adapters.recognition.visual import VisualEncoder,save_index,perceptual_hash

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('output',type=Path); parser.add_argument('folders',nargs='+',type=Path); args=parser.parse_args()
    encoder=VisualEncoder(Path('build/PokeArchivo-resources/dinov2s-ft-v1.onnx')); keys=[]; vectors=[]; hashes=[]; version=None
    for folder in args.folders:
        manifest=json.loads((folder/'references.json').read_text()); version=version or manifest['catalog_version']
        if version!=manifest['catalog_version']: raise ValueError('Versiones de catálogo distintas')
        for record in manifest['records']:
            key=(record['provider_id'],record['language']); path=folder/record['file']
            if key in keys: continue
            if sha256(path.read_bytes()).hexdigest()!=record['sha256']: raise ValueError('Referencia alterada')
            keys.append(key); vectors.append(encoder.embed(path)); hashes.append(perceptual_hash(path))
    save_index(args.output,np.stack(vectors),keys,encoder.version,version,hashes=np.stack(hashes)); print('references',len(keys))

if __name__=='__main__': main()
