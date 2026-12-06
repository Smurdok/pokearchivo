"""Local OCR, printed identity and optional visual corroboration."""
import time
import unicodedata
import tempfile
from pathlib import Path
from backend.application.text_evidence import (
    LANGUAGES, RECOGNITION_VERSION, TextMatcher, ratios_in,
)


def normalized(text):
    return unicodedata.normalize('NFKC',text).casefold().strip()


def rank_ocr(prints, headers, footers, *, languages=LANGUAGES, top_k=5, check_rotation=True,
             footer_detail=None, body=None):
    """Compatibility entry point for the benchmark scripts."""
    start=time.monotonic()
    raw={'header':list(headers),'footer':list(footers),'footer_detail':list(footer_detail or []),'body':list(body or [])}
    matcher=TextMatcher(prints)
    analysis=matcher.resolve(raw,languages=languages)
    candidates=analysis['candidates']
    result={'status':'review' if candidates else 'unidentified','candidates':candidates[:top_k],
            'ocr_raw':raw,'text_evidence':analysis['evidence'],
            'duration_ms':round((time.monotonic()-start)*1000,2),
            'warnings':['La impresión propuesta requiere aprobación; no confirma variante ni autenticidad.'],
            'rotation_proposal':0}
    if check_rotation and any(ratios_in(line) for line in headers):
        reverse=matcher.resolve({'header':list(footers),'footer':list(headers)},languages=languages)
        if reverse['evidence']['upright'] and reverse['candidates'] and not analysis['evidence']['upright']:
            result.update(candidates=reverse['candidates'][:top_k],status='review',rotation_proposal=180)
            result['warnings'].append('Posible carta invertida; confirmar rotación')
    return result


def fuse_candidates(ocr_result, visual_candidates):
    """Retain OCR language ambiguity; visual agreement is evidence, not confidence."""
    visual={}
    for c in visual_candidates: visual[c['provider_id']]=max(visual.get(c['provider_id'],-2),c['cosine'])
    result=dict(ocr_result)
    candidates=[]
    for c in ocr_result['candidates']:
        candidate=dict(c); candidate['signals']=dict(c['signals'])
        candidate['signals']['visual_cosine']=visual.get(c['provider_id'])
        candidates.append(candidate)
    candidates.sort(key=lambda c:(-c['rank_score'], -(c['signals']['visual_cosine'] if c['signals']['visual_cosine'] is not None else -2)))
    result['candidates']=candidates; result['visual_candidates']=visual_candidates
    result['status']='review' if candidates or visual_candidates else 'unidentified'
    result['agreement']=bool(candidates and visual_candidates and candidates[0]['provider_id']==visual_candidates[0]['provider_id'])
    return result


def display_candidates(analysis, visual, catalog, top_k=5):
    """A single ranking for the engine and review; do not show another language
    just because its artwork happens to be in the visual index."""
    ranked=fuse_candidates({'candidates':analysis['candidates']},visual)['candidates']
    allowed=set(analysis['evidence']['language']['possible'])
    chosen=analysis.get('choice')
    if chosen:
        ranked.sort(key=lambda c: (c['provider_id'],c['language'])!=(chosen['provider_id'],chosen['language']))
    known={(c['provider_id'],c['language']) for c in ranked}
    for candidate in visual:
        key=(candidate['provider_id'],candidate['language']); p=catalog.get(key)
        if key in known or p is None or p.language not in allowed: continue
        ranked.append({'provider_id':p.provider_id,'expansion_id':p.expansion_id,'expansion_name':p.expansion_name,
                       'collector_number':p.local_id,'language':p.language,'name':p.name,
                       'signals':{'visual_cosine':candidate['cosine'],'phash_distance':candidate.get('phash_distance')},
                       'rank_score':0})
        known.add(key)
    return ranked[:top_k]


class LocalRecognitionEngine:
    """Offline OCR with an optional, explicitly bounded reference image index."""
    recognition_version=RECOGNITION_VERSION

    def __init__(self, prints, catalog_version, encoder, index_path, ocr):
        from backend.adapters.recognition.visual import load_index
        self.prints=prints; self.catalog_version=catalog_version; self.encoder=encoder; self.ocr=ocr
        self.matcher=TextMatcher(prints); self.catalog=self.matcher.catalog
        self.index_fingerprint=None; self.keys=[]; self.matrix=None; self.hashes=None; self.footer_hashes=None
        if encoder is not None and index_path is not None:
            from hashlib import file_digest
            with Path(index_path).open('rb') as stream: self.index_fingerprint=file_digest(stream,'sha256').hexdigest()
            self.matrix,self.keys=load_index(index_path,encoder.version,catalog_version)
            import numpy as np
            with np.load(index_path,allow_pickle=False) as data:
                self.hashes=data['hashes'] if 'hashes' in data else None
                self.footer_hashes=data['footer_hashes'] if 'footer_hashes' in data else None
        if self.hashes is not None and self.hashes.shape!=(len(self.keys),64): raise ValueError('Índice pHash inválido')
        if self.footer_hashes is not None and self.footer_hashes.shape!=(len(self.keys),64): raise ValueError('Índice de región inferior inválido')
        self.indexed_ids={key[0] for key in self.keys if tuple(key) in self.catalog}
        self.index_lookup={tuple(k):i for i,k in enumerate(self.keys)}

    def _identify_once(self, front_path, *, languages=LANGUAGES, top_k=5):
        from backend.adapters.recognition.visual import rank_vectors
        start=time.monotonic(); warnings=[]
        try:
            if hasattr(self.ocr,'read_regions'):
                raw=self.ocr.read_regions(front_path)
            else:
                header,footer=self.ocr.read(front_path); raw={'header':header,'footer':footer}
        except Exception:
            raw={}; warnings.append('OCR no disponible')
        analysis=self.matcher.resolve(raw,languages=languages)
        possible=set(analysis['evidence']['language']['possible'])
        allowed=[i for i,key in enumerate(self.keys) if key[1] in possible and tuple(key) in self.catalog]
        covered={self.keys[i][0] for i in allowed}
        preliminary=analysis['choice']
        visual=[]; visual_run='unavailable'
        if preliminary and preliminary['provider_id'] not in covered:
            # Text alone already identifies a unique printed card. Do not
            # waste time comparing it to unrelated reference images.
            visual_run='not_indexed'
        elif self.encoder is not None and allowed:
            try:
                ranked=rank_vectors(self.encoder.embed(front_path),self.matrix[allowed],
                                    [self.keys[i] for i in allowed],top_k*4)
                seen=set()
                for c in ranked:
                    if c['provider_id'] in seen: continue
                    seen.add(c['provider_id']); visual.append(c)
                    if len(visual)>=top_k: break
                if self.hashes is not None:
                    from backend.adapters.recognition.visual import perceptual_hash
                    import numpy as np
                    query=perceptual_hash(front_path)
                    lower=perceptual_hash(front_path,footer=True) if self.footer_hashes is not None else None
                    for c in visual:
                        index=self.index_lookup[(c['provider_id'],c['language'])]
                        c['phash_distance']=int(np.count_nonzero(query!=self.hashes[index]))
                        if lower is not None:
                            c['footer_phash_distance']=int(np.count_nonzero(lower!=self.footer_hashes[index]))
                visual_run='compared'
            except Exception:
                warnings.append('Comparación visual no disponible; se conserva la evidencia impresa.')
                visual=[]; visual_run='error'
        analysis=self.matcher.resolve(raw,visual=visual,covered_ids=covered,languages=languages)
        candidates=display_candidates(analysis,visual,self.catalog,top_k)
        text_ids={c['provider_id'] for c in analysis['candidates']}
        return {
            'status':'review' if candidates else 'unidentified','candidates':candidates,'ocr_raw':raw,
            'warnings':warnings,'rotation_proposal':0,'visual_candidates':visual,
            'visual_covered_ids':sorted(covered & text_ids),'visual_run':visual_run,
            'agreement':bool(candidates and visual and candidates[0]['provider_id']==visual[0]['provider_id']),
            'text_evidence':analysis['evidence'],'match_method':analysis['method'],'match_reason':analysis['reason'],
            'orientation_evidence':analysis['evidence']['upright'],
            'recognition_version':self.recognition_version,'model_version':self.encoder.version if self.encoder else None,
            'index_version':self.catalog_version,'index_fingerprint':self.index_fingerprint,
            'visual_margin':visual[0]['cosine']-visual[1]['cosine'] if len(visual)>1 else None,
            'duration_ms':round((time.monotonic()-start)*1000,2),
        }

    @staticmethod
    def orientation_evidence(result):
        if 'orientation_evidence' in result:
            return bool(result['orientation_evidence'])
        # Older diagnostic engines without region evidence.
        candidates=result.get('candidates',[]); visual=result.get('visual_candidates',[])
        if not candidates or not visual or not result.get('agreement'): return False
        first=candidates[0]; signals=first.get('signals',{})
        return (all(signals.get(k) for k in ('name','number','printed_total'))
                and visual[0]['cosine']>=.82
                and not any(c['rank_score']==first['rank_score'] and c['provider_id']!=first['provider_id'] for c in candidates[1:]))

    def identify(self, front_path, *, languages=LANGUAGES, top_k=5):
        from PIL import Image
        from backend.adapters.images.orientation import rotate_png, ANGLES
        start=time.monotonic(); front_path=Path(front_path)
        original=self._identify_once(front_path,languages=languages,top_k=top_k)
        with Image.open(front_path) as im: portrait=im.height>=im.width
        if portrait and self.orientation_evidence(original):
            return {**original,'orientation_checked':True,'rotation_applied':0,'orientation_uncertain':False}
        # Runtime is bounded to three additional local OCR/inference attempts.
        matches=[]; attempts=[]
        with tempfile.TemporaryDirectory(prefix='poke-orientation-') as tmp:
            for angle in ANGLES:
                # Cards are portrait; avoid candidates whose geometry remains landscape.
                if (angle==180 and not portrait) or (angle in (90,270) and portrait): continue
                path=Path(tmp)/f'rotation-{angle}.png'; rotate_png(front_path,path,angle)
                trial=self._identify_once(path,languages=languages,top_k=top_k)
                accepted=self.orientation_evidence(trial); attempts.append({'angle':angle,'corroborated':accepted})
                if accepted: matches.append((angle,trial))
        if len(matches)==1:
            angle,result=matches[0]
            result['warnings'].append(f'Frente corregido {angle}°; original preservado.')
            return {**result,'orientation_checked':True,'rotation_applied':angle,'orientation_uncertain':False,'orientation_attempts':attempts,'original_ocr':original.get('ocr_raw',{}),'duration_ms':round((time.monotonic()-start)*1000,2)}
        # Never treat a weak or conflicting orientation as a validated correction.
        original['warnings'].append('Orientación no corroborada; conservar escaneo y revisar.')
        return {**original,'orientation_checked':True,'rotation_applied':0,'orientation_uncertain':True,'orientation_attempts':attempts,'duration_ms':round((time.monotonic()-start)*1000,2)}
