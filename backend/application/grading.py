"""Local, conservative scan assessment; not an authentication or PSA grade."""
import numpy as np
from PIL import Image, ImageOps
import json
from contextlib import closing
from threading import Lock

GRADE_METHOD='scan-centering-v1'
_grade_guard=Lock()


def blue_back_margin(side):
    """A narrow white scanner margin can be excluded only if the blue card edge aligns."""
    h,w=side.shape[:2]; middle=side[h//5:h*4//5,:max(4,int(w*.04))]
    white=np.all(middle>235,axis=2); blue=(middle[:,:,2]-middle[:,:,0]>25)&(middle[:,:,0]<120)
    if float(white[:,0].mean())<.7: return 0
    transitions=[]
    for white_row,blue_row in zip(white,blue):
        if not white_row[0]: continue
        hits=np.flatnonzero(blue_row)
        if len(hits) and hits[0]>0 and np.mean(white_row[:hits[0]])>.65: transitions.append(int(hits[0]))
    if len(transitions)<len(middle)*.75: return None
    cut=int(round(float(np.median(transitions))))
    if sum(abs(i-cut)<=3 for i in transitions)<len(middle)*.7 or cut>=middle.shape[1]-3: return None
    return cut


def border_width(side,*,outer=False,limit=.09):
    """Find an aligned colour transition across independent strips of a cropped card."""
    n=side.shape[1]; margin=int(n*.012); end=int(n*limit)
    span=side.shape[0]
    strips=(list(np.array_split(side[int(span*.12):int(span*.36)],3,axis=0))+list(np.array_split(side[int(span*.64):int(span*.88)],3,axis=0))) if outer else np.array_split(side[span//5:span*4//5],7,axis=0)
    step=max(2,round(n*.004)); profiles=[]
    for strip in strips:
        profile=np.median(strip,axis=0); smooth=np.stack([profile[i:len(profile)-step+i+1] for i in range(step)]).mean(axis=0)
        diff=np.linalg.norm(smooth[step:]-smooth[:-step],axis=1)
        low=max(1,margin-step); high=min(len(diff),end-step)
        if high<=low: continue
        profiles.append(diff)
    threshold=5 if not outer else 4
    if len(profiles)<threshold: return None
    tolerance=max(2,round(n*.004)); scored=[]
    for x in range(low,high):
        peaks=[]; strengths=[]
        for diff in profiles:
            start=max(low,x-tolerance); stop=min(high,x+tolerance+1); peak=start+int(np.argmax(diff[start:stop])); strength=float(diff[peak]); baseline=float(np.median(diff[low:high]))
            if strength>=max(15,baseline*2.0): peaks.append(peak+step); strengths.append(strength)
        if len(peaks)>=threshold: scored.append((x,float(np.median(strengths))*len(peaks),peaks))
    if not scored: return None
    strongest=max(s[1] for s in scored); adequate=[s for s in scored if s[1]>=strongest*.66]
    # Prefer the first aligned boundary, rather than an internal illustration frame.
    chosen=adequate[0]; near=[s for s in adequate if s[0]<=chosen[0]+2*tolerance]; chosen=max(near,key=lambda s:s[1]); return round(float(np.median(chosen[2])),1)


def analyze_scan(path,*,back=False):
    with Image.open(path) as source:
        im=ImageOps.exif_transpose(source).convert('RGB'); width,height=im.size
        im.thumbnail((1000,1400),Image.Resampling.LANCZOS)
        pixels=np.asarray(im,dtype=np.float32)
    h,w=pixels.shape[:2]
    result={'resolution':[width,height],'centering':None,'border_light_pixels':None,'warnings':[]}
    if min(w,h)<400 or not .63<=w/h<=.82:
        result['warnings'].append('Resolución o proporción insuficiente para medir un escaneo vertical.'); return result
    if back:
        trans=pixels.transpose(1,0,2); margins=[blue_back_margin(s) for s in (pixels,pixels[:,::-1],trans,trans[:,::-1])]
        if all(m is not None for m in margins) and any(margins):
            l,r,t,b=margins; pixels=pixels[t:h-b,l:w-r]; h,w=pixels.shape[:2]
            result['warnings'].append('Se descontó un margen blanco alineado con el borde azul únicamente para la medición.')
    # A broad uniform background or arbitrary crop can invalidate the border measurement.
    edges=[pixels[:,:max(3,w//100)],pixels[:,-max(3,w//100):],pixels[:max(3,h//100),:],pixels[-max(3,h//100):,:]]
    if any(np.mean(np.all(e>239,axis=2))>.72 for e in edges):
        result['warnings'].append('Margen claro o recorte ambiguo; no se estima centrado.'); return result
    trans=pixels.transpose(1,0,2)
    widths=[border_width(pixels),border_width(pixels[:,::-1]),border_width(trans,outer=not back,limit=.067),border_width(trans[:,::-1],outer=not back,limit=.067)]
    if all(v is not None for v in widths):
        l,r,t,b=widths
        result['centering']={'horizontal':round(max(l,r)/(l+r)*100,1),'vertical':round(max(t,b)/(t+b)*100,1),'borders':[round(l,1),round(r,1),round(t,1),round(b,1)]}
    else: result['warnings'].append('No se distinguen los cuatro límites impresos con suficiente consistencia. Diseño, giro o recorte pueden impedir medirlos.')
    if back:
        # Only a dark blue edge permits separating very light flecks from artwork.
        border=np.concatenate([pixels[h//8:-h//8,2:max(4,w//50)].reshape(-1,3),pixels[h//8:-h//8,-max(4,w//50):-2].reshape(-1,3),pixels[2:max(4,h//50),w//8:-w//8].reshape(-1,3),pixels[-max(4,h//50):-2,w//8:-w//8].reshape(-1,3)])
        blue=(border[:,2]-border[:,0]>25)&(border[:,0]<120)
        if float(blue.mean())>.75:
            result['border_light_pixels']=int(np.count_nonzero(np.all(border>190,axis=1)&(np.ptp(border,axis=1)<35)))
            if result['border_light_pixels']>0: result['warnings'].append('Puntos claros en el borde azul: inspecciona desgaste, polvo o reflejos; no son daños confirmados.')
    return result


def propose_grade(front,back=None):
    a=analyze_scan(front); b=analyze_scan(back,back=True) if back else None
    potential=None
    if a['centering'] and b and b['centering']:
        f=max(a['centering']['horizontal'],a['centering']['vertical']); r=max(b['centering']['horizontal'],b['centering']['vertical'])
        # Broad, conditional screening bands, not official grade equivalences.
        # Leave margin for measurement uncertainty; never infer surface condition.
        potential='8–10' if f<=53 and r<=73 else '6–9' if f<=63 and r<=78 else '4–8' if f<=73 and r<=88 else '1–6'
    return {'front':a,'back':b,'potential':potential,'method':GRADE_METHOD,'notice':'Estimación condicionada al centrado visible y al recorte completo. No evalúa autenticidad, microdaños ni superficie; no es una calificación certificada.'}

def cached_pregrade(inventory,row):
    """Persist only derived results; invalidate when scan metadata or method changes."""
    paths=[inventory.safe(row['front']),inventory.safe(row['back']) if row['back'] else None]
    def signature():
        return json.dumps([GRADE_METHOD]+[[str(p.relative_to(inventory.root)),p.stat().st_size,p.stat().st_mtime_ns] if p else None for p in paths])
    key=signature()
    with _grade_guard:
        with closing(inventory.registry._connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS specimen_pregrades (id TEXT PRIMARY KEY, signature TEXT NOT NULL, result TEXT NOT NULL)')
            record=db.execute('SELECT result FROM specimen_pregrades WHERE id=? AND signature=?',(row['id'],key)).fetchone()
        if record: return json.loads(record[0])
        result=propose_grade(*paths)
        if key==signature():
            with closing(inventory.registry._connect()) as db, db:
                db.execute('INSERT OR REPLACE INTO specimen_pregrades VALUES (?,?,?)',(row['id'],key,json.dumps(result,ensure_ascii=False)))
        return result
