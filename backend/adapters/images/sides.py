"""Reference-based resemblance to a manually labeled back, never identity."""
from PIL import Image
import numpy as np


def back_similarity(path, reference):
    def pixels(p):
        with Image.open(p) as im:
            return np.asarray(im.convert('RGB').resize((48,64)),dtype=np.float32)/255
    a,b=pixels(path),pixels(reference)
    return float(1-np.mean(np.abs(a-b)))


def suggest_back(path, references, threshold=.90):
    scores=[back_similarity(path,ref) for ref in references]
    return bool(scores and max(scores)>=threshold)
