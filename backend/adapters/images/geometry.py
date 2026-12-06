"""Conservative crop proposal, never a destructive automatic edit."""
from pathlib import Path
from PIL import Image, ImageChops


def suggest_crop(path: Path):
    with Image.open(path) as source:
        image = source.convert('RGB')
        w, h = image.size
        if min(w, h) < 30:
            return None
        corners = [image.getpixel(p) for p in ((0,0),(w-1,0),(0,h-1),(w-1,h-1))]
        if any(min(c) < 245 for c in corners):
            return None
        # Only propose removing clearly white margins. Keep padding and require review.
        diff = ImageChops.difference(image, Image.new('RGB', image.size, 'white')).convert('L')
        box = diff.point(lambda p: 255 if p > 32 else 0).getbbox()
        if not box:
            return None
        x,y,r,b = box
        if min(x,y,w-r,h-b) < 12 or not .62 <= (r-x)/(b-y) <= .79:
            return None
        pad = max(8, round(max(r-x,b-y)*.04))
        return max(0,x-pad),max(0,y-pad),min(w,r+pad),min(h,b+pad)
