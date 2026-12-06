"""Lossless right-angle corrections of rendered PNGs, not source edits."""
from PIL import Image

ANGLES=(90,180,270)

def rotate_png(source,target,angle):
    if angle not in ANGLES: raise ValueError('Giro no admitido')
    rotations={90:Image.Transpose.ROTATE_90,180:Image.Transpose.ROTATE_180,270:Image.Transpose.ROTATE_270}
    with Image.open(source) as im, target.open('xb') as out:
        im.transpose(rotations[angle]).save(out,format='PNG')
