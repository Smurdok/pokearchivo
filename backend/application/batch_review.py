"""Re-evaluate all evidence for a human-approved batch; never auto-confirm."""
from collections import Counter
from dataclasses import asdict
from backend.application.recognition import display_candidates
from backend.application.text_evidence import LANGUAGES, RECOGNITION_VERSION, TextMatcher


class BatchPlanner:
    def __init__(self, prints, matcher=None, indexed_ids=None):
        self.matcher = matcher or TextMatcher(prints)
        self.catalog = self.matcher.catalog
        self.indexed_ids = indexed_ids

    def _evaluate(self, pair, language=None):
        if language is not None and language not in LANGUAGES:
            raise ValueError('Idioma de lote inválido')

        def decision(state, reason, suggestion=None, analysis=None):
            return {'state': state, 'reason': reason, 'suggestion': suggestion}, analysis

        if pair['saved']:
            return decision('saved', 'Ya guardada')
        if pair['status'] == 'review':
            return decision('attention', 'Revisar asociación de páginas')
        rec = pair.get('recognition') or {}
        raw = rec.get('ocr_raw') or {}
        if not raw.get('header') or not (raw.get('footer') or raw.get('footer_detail')):
            return decision('attention', 'Falta evidencia de texto')
        visual = rec.get('visual_candidates') or []
        # New results explicitly describe the index coverage. For old caches,
        # the current engine can supply coverage, or leave it unknown.
        covered = set(rec['visual_covered_ids']) if 'visual_covered_ids' in rec else self.indexed_ids
        analysis = self.matcher.resolve(raw, visual=visual, covered_ids=covered, declared=language)
        # The preceding engine used lack of image coverage as an orientation
        # failure. Existing upright scans may be recovered from their cached
        # header/footer text, without trusting a rotated preview.
        uncertain = rec.get('orientation_uncertain') and (
            rec.get('recognition_version') == RECOGNITION_VERSION or not analysis['evidence']['upright'])
        if rec.get('rotation_proposal') or uncertain:
            return decision('attention', 'Orientación por comprobar', analysis=analysis)
        if not analysis['evidence']['upright']:
            return decision('attention', 'Orientación por comprobar')
        selected = analysis['choice']
        if not selected:
            return decision('attention', analysis['reason'], analysis=analysis)
        card = self.catalog[(selected['provider_id'], selected['language'])]
        return decision('suggested', analysis['reason'], {
            **asdict(card), 'provider_id':card.provider_id,
            'language_source':analysis['evidence']['language']['source'],
            'signals':selected['signals'], 'visual_cosine':analysis.get('visual_cosine'),
            'visual_status':analysis.get('visual_status'), 'match_method':analysis['method'],
        }, analysis)

    def suggest(self, pair, language=None):
        return self._evaluate(pair, language)[0]

    def plan(self, pairs, language=None):
        items=[]
        for pair in pairs:
            decision, analysis = self._evaluate(pair, language)
            item={**pair, **decision}
            rec=pair.get('recognition')
            if rec and analysis:
                item['recognition']={**rec,
                    'candidates':display_candidates(analysis,rec.get('visual_candidates') or [],self.catalog),
                    'text_evidence':analysis['evidence'],
                    'match_method':analysis['method'],'match_reason':analysis['reason']}
            items.append(item)
        counts=Counter(p['state'] for p in items)
        outdated=sum(not p['saved'] and p.get('recognition') is not None and
                     p['recognition'].get('recognition_version')!=RECOGNITION_VERSION for p in pairs)
        return {'items':items,'counts':{'total':len(items), **{k:counts[k] for k in ('saved','suggested','attention')}},
                'language':language,'outdated':outdated}
