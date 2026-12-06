"""CPU DINOv2 retrieval; preprocessing follows Pokeum MIT (see notices)."""
from pathlib import Path
from hashlib import file_digest
import numpy as np
from PIL import Image
import json


class VisualEncoder:
    def __init__(self, model: Path):
        import onnxruntime as ort
        ort.disable_telemetry_events()
        with model.open('rb') as f: self.version=file_digest(f,'sha256').hexdigest()
        options=ort.SessionOptions(); options.intra_op_num_threads=2; options.inter_op_num_threads=1
        self.session=ort.InferenceSession(str(model),options,providers=['CPUExecutionProvider'])

    def embed(self,path: Path):
        with Image.open(path) as image:
            arr=np.asarray(image.convert('RGB').resize((224,224)),dtype=np.float32)/255
        arr=(arr-np.array([.485,.456,.406],np.float32))/np.array([.229,.224,.225],np.float32)
        vector=self.session.run(None,{self.session.get_inputs()[0].name:arr.transpose(2,0,1)[None].copy()})[0].ravel()
        norm=np.linalg.norm(vector)
        if not np.isfinite(vector).all() or norm<=0: raise ValueError('Embedding inválido')
        return vector/norm


def rank_vectors(vector,matrix,keys,top_k=5):
    if len(keys)!=len(matrix): raise ValueError('Índice inconsistente')
    scores=np.asarray(matrix)@vector
    return [{'provider_id':keys[i][0],'language':keys[i][1],'cosine':float(scores[i])} for i in np.argsort(-scores,kind='stable')[:top_k]]


def perceptual_hash(path,footer=False):
    with Image.open(path) as im:
        if footer: im=im.crop((0,round(im.height*.80),im.width,im.height))
        pixels=np.asarray(im.convert('L').resize((32,32)),dtype=np.float32)
    basis=np.cos(np.pi/32*(np.arange(32)+.5)[None,:]*np.arange(8)[:,None])
    low=basis@pixels@basis.T; flat=low.ravel(); return flat>np.median(flat[1:])


def save_index(path,matrix,keys,model_version,catalog_version,hashes=None,footer_hashes=None):
    with Path(path).open('xb') as f:
        extra={'hashes':hashes} if hashes is not None else {}
        if footer_hashes is not None: extra['footer_hashes']=footer_hashes
        np.savez_compressed(f,matrix=matrix,keys=np.asarray(keys,dtype=str),metadata=json.dumps({'model':model_version,'catalog':catalog_version}),**extra)


def load_index(path,model_version,catalog_version):
    with np.load(path,allow_pickle=False) as data:
        meta=json.loads(str(data['metadata'])); matrix=data['matrix']; keys=data['keys'].tolist()
    if meta!={'model':model_version,'catalog':catalog_version} or matrix.shape!=(len(keys),384) or not np.isfinite(matrix).all():
        raise ValueError('Índice incompatible o inválido')
    return matrix,keys
