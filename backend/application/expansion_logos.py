"""Decorative TCGdex set artwork, fetched locally and cached; no user scans sent."""
from io import BytesIO
from pathlib import Path
from threading import Lock
from time import monotonic
from urllib.parse import urlparse
from urllib.request import build_opener, Request
import re,os,sys,subprocess,tempfile
from PIL import Image
from backend.application.valuation import fetch_native,NoRedirect

ID=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,80}$')
MAX_BYTES=1_000_000

def image_bytes(url):
    if sys.platform=='darwin':
        r=subprocess.run(['/usr/bin/curl','--disable','--proto','=https','--fail','--silent','--connect-timeout','3','--max-time','6','--max-filesize',str(MAX_BYTES),url],capture_output=True,timeout=8,check=True)
        return r.stdout
    with build_opener(NoRedirect()).open(Request(url,headers={'Accept':'image/webp'}),timeout=6) as response: return response.read(MAX_BYTES+1)

class ExpansionLogos:
    def __init__(self,prints,cache,metadata=fetch_native,download=image_bytes):
        self.languages={}; self.cache=Path(cache); self.metadata=metadata; self.download=download
        for p in prints:
            if ID.fullmatch(p.expansion_id) and p.language in {'en','es','es-mx','ja'}:
                self.languages.setdefault(p.expansion_id,set()).add(p.language)
        self.guard=Lock(); self.locks={}; self.failed={}

    def get(self,ident):
        if ident not in self.languages: return None
        with self.guard: lock=self.locks.setdefault(ident,Lock())
        with lock:
            target=self.cache/(ident+'.png')
            try:
                if target.is_file() and target.stat().st_size<=MAX_BYTES:
                    value=target.read_bytes()
                    if len(value)<=MAX_BYTES: return value
                if self.failed.get(ident,0)>monotonic(): return None
                language=next(l for l in ('en','es','es-mx','ja') if l in self.languages[ident]); data=self.metadata(f'https://api.tcgdex.net/v2/{language}/sets/{ident}')
                if not isinstance(data,dict) or data.get('id')!=ident: raise ValueError('Set incompatible')
                for key in ('logo','symbol'):
                    value=data.get(key)
                    if not isinstance(value,str): continue
                    parsed=urlparse(value)
                    if parsed.scheme!='https' or parsed.netloc!='assets.tcgdex.net' or parsed.query or parsed.fragment or not re.fullmatch(r'/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/'+re.escape(ident)+r'/'+key,parsed.path): continue
                    try:
                        raw=self.download(value+'.webp')
                        if len(raw)>MAX_BYTES: raise ValueError('Imagen demasiado grande')
                        with Image.open(BytesIO(raw)) as source:
                            if source.width*source.height>4_000_000: raise ValueError('Imagen demasiado grande')
                            image=source.convert('RGBA'); image.thumbnail((300,160),Image.Resampling.LANCZOS); output=BytesIO(); image.save(output,format='PNG',optimize=True)
                        result=output.getvalue(); self.cache.mkdir(parents=True,exist_ok=True)
                        with tempfile.NamedTemporaryFile(dir=self.cache,delete=False) as handle:
                            handle.write(result); temp=Path(handle.name)
                        try: os.replace(temp,target)
                        finally: temp.unlink(missing_ok=True)
                        return result
                    except (OSError,ValueError,subprocess.SubprocessError,Image.DecompressionBombError): continue
            except (OSError,ValueError,subprocess.SubprocessError,TypeError): pass
            self.failed[ident]=monotonic()+1800
            return None
