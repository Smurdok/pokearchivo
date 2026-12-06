"""Original PokéArchivo icon, derived from the app's existing stacked-card mark."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter

def build():
    root=Path(__file__).resolve().parents[1]; target=root/'build'; target.mkdir(exist_ok=True)
    canvas=Image.new('RGBA',(1024,1024)); d=ImageDraw.Draw(canvas)
    d.rounded_rectangle((76,76,948,948),radius=202,fill='#224b39')
    d.rounded_rectangle((94,94,930,930),radius=184,fill='#326c4d',outline='#4d8262',width=3)
    # Three recognizably distinct archival cards, readable at Dock size.
    for angle,offset,color in ((-18,(-116,12),'#a5c9aa'),(16,(116,12),'#d2dfc7'),(0,(0,-8),'#f5f4e7')):
        card=Image.new('RGBA',(450,600)); draw=ImageDraw.Draw(card)
        draw.rounded_rectangle((7,7,443,593),radius=43,fill=color,outline='#183b2c',width=12)
        if angle==0:
            draw.rounded_rectangle((42,44,408,431),radius=30,fill='#326c4d')
            draw.rounded_rectangle((117,119,333,347),radius=23,outline='#f5f4e7',width=15)
            draw.rounded_rectangle((151,156,299,310),radius=16,fill='#82b58b')
            draw.rounded_rectangle((66,475,384,498),radius=11,fill='#326c4d')
            draw.rounded_rectangle((66,524,268,544),radius=10,fill='#c2a65e')
        rotated=card.rotate(angle,resample=Image.Resampling.BICUBIC,expand=True)
        x=(1024-rotated.width)//2+offset[0]; y=(1024-rotated.height)//2+offset[1]
        canvas.alpha_composite(rotated,(x,y))
    canvas.save(target/'PokeArchivo-icon.png'); canvas.save(target/'PokeArchivo.icns',format='ICNS')

if __name__=='__main__': build()
