"""Match the physical identifiers printed on a card, independently of image coverage.

An image index is necessarily incomplete. A printed set code, collector number
and compatible name can identify a physical print even when no reference image
has been downloaded. Every decision here is a proposal for human bulk approval.
"""
from collections import defaultdict
import math
import re
import unicodedata


LANGUAGES = ('en', 'es', 'es-mx', 'ja')
RECOGNITION_VERSION = 'printed-identity-v2'
MARKERS = {
    'EN': 'en', 'ES': 'es', 'JA': 'ja', 'JP': 'ja',
    'FR': 'fr', 'DE': 'de', 'IT': 'it', 'PT': 'pt', 'KO': 'ko',
    'ZH': 'zh', 'CN': 'zh', 'TW': 'zh', 'TH': 'th', 'ID': 'id',
}
FAMILY_LANGUAGES = {'en': {'en'}, 'es': {'es', 'es-mx'}, 'ja': {'ja'}}
MARKER_PATTERN = '|'.join(MARKERS)
FOOTER_REGIONS = ('footer', 'footer_detail')
# Only known formats that actually print a standalone collector number.
# A missing slash/denominator on an ordinary expansion is not equivalent.
STANDALONE_SETS = {'sve', 'mee', 'svp', 'mep'}
ENERGY_SETS = {'sve', 'mee'}
CONFUSABLES = str.maketrans({
    'А': 'A', 'В': 'B', 'С': 'C', 'Е': 'E', 'Н': 'H', 'І': 'I',
    'К': 'K', 'М': 'M', 'О': 'O', 'Р': 'P', 'Т': 'T', 'Х': 'X',
    'а': 'a', 'с': 'c', 'е': 'e', 'о': 'o', 'р': 'p', 'х': 'x',
    'Α': 'A', 'Β': 'B', 'Ε': 'E', 'Η': 'H', 'Ι': 'I', 'Κ': 'K',
    'Μ': 'M', 'Ν': 'N', 'Ο': 'O', 'Ρ': 'P', 'Τ': 'T', 'Χ': 'X',
})
RATIO = re.compile(r'(?<![A-Z0-9])([A-Z]{0,6}\d{1,4}[A-Z]{0,2})\s*/\s*([A-Z]{0,6}\d{1,4})(?![A-Z0-9])')
BARE_NUMBER = re.compile(r'^\s*([A-Z]{0,6}\d{1,4}[A-Z]{0,2})\s*[\W_]*$')
# A previously unknown code may mean a set absent from the local catalog.
# Require uppercase text in a short code line, not "when"/"then" in prose.
UNKNOWN_MARKER = re.compile(r'^(?:[A-Z]\s+)?[\W_]*([A-Z0-9]{2,6}?)\s*(' + MARKER_PATTERN + r')(?=$|\W)')
RULE_SUFFIX = re.compile(r'\s+(ex|gx|vmax|vstar|v|lv\.x)$', re.I)


def physical_print(card):
    return card.series_id.casefold() != 'tcgp'


def identifier_text(value):
    return unicodedata.normalize('NFKC', value).translate(CONFUSABLES)


def collector_key(value):
    """Keep meaningful prefixes and suffixes; normalize only numeric padding."""
    value = identifier_text(str(value)).upper()
    match = re.fullmatch(r'([A-Z]*)(\d+)([A-Z]*)', value)
    if not match:
        return value
    prefix, number, suffix = match.groups()
    return prefix + str(int(number)) + suffix


def name_key(value):
    value = unicodedata.normalize('NFKC', value).casefold().replace('’', "'")
    # Latin accents may be omitted by OCR. Do not remove Japanese dakuten.
    value = ''.join(
        ''.join(x for x in unicodedata.normalize('NFD', c) if not unicodedata.combining(x))
        if 'LATIN' in unicodedata.name(c, '') else c
        for c in value
    )
    return ' '.join(value.strip(' \t•·,').split())


def catalog_name_keys(value):
    key = name_key(value)
    suffix = RULE_SUFFIX.search(key)
    # Stylized ex/GX/V logos are sometimes joined to the name by OCR.
    return {key, key[:suffix.start()] + suffix[1]} if suffix else {key}


def region_lines(raw, region):
    lines = raw.get(region, [])
    return [x.strip() for x in lines if isinstance(x, str) and x.strip()]


def ratios_in(line):
    return {(collector_key(a), collector_key(b)) for a, b in RATIO.findall(identifier_text(line).upper())}


def header_keys(lines):
    # Apple Vision sometimes splits the stylized suffix ("ex") into a new line.
    cleaned = []
    for line in lines:
        key = name_key(line)
        key = re.sub(r'^(?:basic|basico|basica|stage\s*[12]|fase\s*[12]|trainer|entrenador)\s+', '', key)
        key = re.sub(r'\s+(?:hp|ps)\s*\d+.*$', '', key)
        cleaned.append(key)
    result = set(cleaned)
    for a, b in zip(cleaned, cleaned[1:]):
        if b in {'ex', 'gx', 'v', 'vmax', 'vstar', 'lv.x'}:
            result.add(a + ' ' + b)
    return result


LEXICAL_TERMS = {
    'en': (
        'basic', 'stage', 'trainer', 'energy', 'weakness', 'resistance', 'retreat',
        'evolves from', 'ability', 'item', 'supporter', 'pokemon tool',
        'your opponent', 'your turn', 'draw cards', 'draw a card', 'flip a coin',
        'knocked out', 'prize cards', 'damage', 'your deck', 'your hand',
    ),
    'es': (
        'basico', 'basica', 'fase', 'entrenador', 'energia', 'debilidad', 'resistencia',
        'retirada', 'retirada de', 'evoluciona de', 'habilidad', 'objeto', 'partidario',
        'herramienta pokemon', 'tu rival', 'tu oponente', 'tu turno', 'roba',
        'lanza una moneda', 'fuera de combate', 'cartas de premio', 'dano',
        'tu baraja', 'tu mano',
    ),
}
COMMON_WORDS = {
    'en': set('the your from with this has are when during each one them and you have of in to is it their its can may will for on that as at not'.split()),
    'es': set('el la los las de del por para con una un que su sus tu tus puedes tiene puede esta este se al y como entre sobre cuando durante cada si mas'.split()),
}
HEADER_ROLE = re.compile(r'\b(?:basic|basico|basica|stage|fase|trainer|entrenador|energy|energia|hp\s*\d+|ps\s*\d+)\b|たね|進化|エネルギー')
FOOTER_ROLES = ('weakness', 'resistance', 'retreat', 'debilidad', 'resistencia', 'retirada', '弱点', '抵抗力', 'にげる')


def lexical_language(raw):
    """Use actual game text, not a Pokémon name shared by several languages."""
    content = name_key(' '.join(
        line for region in ('header', 'body', 'footer')
        for line in region_lines(raw, region)
        if not ('©' in line or re.match(r'^(?:illus|ilust)\.', line, re.I))
    ))
    words = set(re.findall(r'[a-z]+', content))
    hits = {
        lang: [term for term in terms if re.search(r'(?<![a-z])' + re.escape(term) + r'(?![a-z])', content)]
        for lang, terms in LEXICAL_TERMS.items()
    }
    common = {lang: words & vocab for lang, vocab in COMMON_WORDS.items()}
    scores = {lang: len(hits[lang]) * 3 + len(common[lang]) for lang in hits}
    credible = set()
    for lang in hits:
        other = 'es' if lang == 'en' else 'en'
        sufficient = (len(hits[lang]) >= 2 or
                      (len(hits[lang]) >= 1 and len(common[lang]) >= 3) or
                      len(common[lang]) >= 6)
        if sufficient and scores[lang] >= 2 * scores[other] + 2:
            credible.add(lang)
    # Hiragana in running text distinguishes Japanese from Latin set codes or a
    # single Katakana Pokémon/illustrator name.
    kana = len(re.findall(r'[ぁ-ゖ]', content))
    japanese_terms = [s for s in ('弱点', '抵抗力', 'にげる', 'たね', '進化', 'ワザ', 'エネルギー') if s in content]
    if kana >= 6 or len(japanese_terms) >= 2:
        credible.add('ja')
    if japanese_terms:
        hits['ja'] = japanese_terms
    return (next(iter(credible)) if len(credible) == 1 else None), hits


class TextMatcher:
    def __init__(self, prints):
        self.catalog = {(p.provider_id, p.language): p for p in prints if physical_print(p)}
        self.by_name = defaultdict(list)
        self.by_code_number = defaultdict(list)
        self.codes = set()
        for p in self.catalog.values():
            for key in catalog_name_keys(p.name):
                self.by_name[key].append(p)
            if p.code:
                code = identifier_text(p.code).upper()
                self.codes.add(code)
                self.by_code_number[(code, collector_key(p.local_id))].append(p)
        codes = '|'.join(re.escape(c) for c in sorted(self.codes, key=lambda c: (-len(c), c)))
        self.marker_re = re.compile(r'(?<![A-Z0-9])(' + codes + r')\s*(' + MARKER_PATTERN + r')(?![A-Z0-9])') if codes else None
        self.code_re = re.compile(r'(?<![A-Z0-9])(' + codes + r')(?![A-Z0-9])') if codes else None

    @staticmethod
    def _bare_after_marker(lines, index, end):
        # Accept only the isolated number directly after the marker, or the
        # next line. Never confuse a year, HP or another arbitrary digit.
        tail = lines[index][end:].lstrip(' )]:·•-')
        match = BARE_NUMBER.fullmatch(tail)
        if not match and not tail and index + 1 < len(lines):
            match = BARE_NUMBER.fullmatch(lines[index + 1])
        return collector_key(match[1]) if match else None

    def _footer(self, raw):
        ratios = defaultdict(set)
        bare = defaultdict(set)
        markers = defaultdict(set)
        explicit_codes = set()
        nearby_codes = set()
        code_regions = defaultdict(set)
        unknown_codes = defaultdict(set)
        for region in FOOTER_REGIONS:
            original = [identifier_text(line) for line in region_lines(raw, region)]
            lines = [line.upper() for line in original]
            for index, line in enumerate(lines):
                for ratio in ratios_in(line):
                    ratios[ratio].add(region)
                matches = []
                for match in self.marker_re.finditer(line) if self.marker_re else ():
                    prefix = line[:match.start()].strip(' []()·•-_*')
                    # Codes are in a short printed identifier, sometimes
                    # preceded by a regulation letter. Ordinary words such
                    # as "made" (MA+DE), "flies" and "foes" are not codes.
                    if prefix and not re.fullmatch(r'[A-Z0-9]', prefix):
                        continue
                    near = any(ratios_in(x) or BARE_NUMBER.fullmatch(x)
                               for x in lines[max(0, index - 1):index + 4])
                    if near or self._bare_after_marker(lines, index, match.end()):
                        matches.append(match)
                for match in matches:
                    code, marker = match.groups()
                    explicit_codes.add(code)
                    code_regions[code].add(region)
                    markers[code].add(marker)
                    number = self._bare_after_marker(lines, index, match.end())
                    if number is not None:
                        bare[(code, number)].add(region)
                # A code whose language marker was unreadable is still
                # useful next to a collector number. Restrict the search to
                # a small identifier line or a line that contains the ratio.
                if self.code_re and not matches:
                    for match in self.code_re.finditer(line):
                        code = match[1]
                        prefix = line[:match.start()].strip(' []()·•-_*')
                        suffix = line[match.end():].strip(' []()·•-_*')
                        near = any(ratios_in(x) for x in lines[max(0, index - 1):index + 3])
                        short = (not prefix or re.fullmatch(r'[A-Z]', prefix)) and len(suffix) <= 5
                        # Two-letter abbreviations frequently occur in prose
                        # and historically were not printed as set codes.
                        if len(code) >= 3 and near and (short or ratios_in(line)):
                            nearby_codes.add(code)
                            code_regions[code].add(region)
                generic = UNKNOWN_MARKER.match(original[index])
                if generic and not matches and generic[1] not in self.codes:
                    tail = original[index][generic.end():]
                    if (ratios_in(tail) or
                        (not tail.strip(' []()·•') and index + 1 < len(lines)
                         and (ratios_in(lines[index + 1]) or BARE_NUMBER.fullmatch(lines[index + 1])))):
                        unknown_codes[generic[1]].add(region)
        # Strong code+language observations take priority over a weak standalone
        # substring in the descriptive prose.
        codes = explicit_codes or nearby_codes
        return ratios, bare, codes, markers, unknown_codes, code_regions

    def inspect(self, raw, *, languages=LANGUAGES, declared=None):
        headers = region_lines(raw, 'header')
        names = header_keys(headers)
        ratios, bare, codes, markers, unknown, code_regions = self._footer(raw)
        lexical, terms = lexical_language(raw)
        families = {MARKERS[m] for code in codes for m in markers[code]}
        printed_family = next(iter(families)) if len(families) == 1 else None
        observed = printed_family or lexical
        language_conflict = (len(families) > 1 or
                             bool(printed_family and lexical and printed_family != lexical))
        observed_languages = FAMILY_LANGUAGES.get(observed, set()) if observed else set(languages)
        declared_conflict = bool(declared and observed and declared not in observed_languages)
        # A declared language can clarify an unreadable marker or Spanish
        # locale, never override incompatible printed/readable text.
        allowed = set(languages) & observed_languages
        if declared and not declared_conflict and not language_conflict:
            allowed &= {declared}
        source = 'printed' if printed_family else 'text' if lexical else 'declared' if declared else None
        if observed == 'es' and declared in FAMILY_LANGUAGES['es']:
            source = 'declared'

        pool = set()
        for name in names:
            pool.update(self.by_name.get(name, ()))
        for code in codes:
            for number, _ in ratios:
                pool.update(self.by_code_number.get((code, number), ()))
            for (bare_code, number) in bare:
                if bare_code == code:
                    pool.update(self.by_code_number.get((code, number), ()))
        rules = name_key(' '.join(region_lines(raw, 'footer') + region_lines(raw, 'body')))
        header_text = name_key(' '.join(headers))
        candidates = []
        for p in pool:
            if p.language not in allowed:
                continue
            code = identifier_text(p.code).upper() if p.code else None
            number = collector_key(p.local_id)
            total = str(p.total) if p.total is not None else None
            exact_name = bool(catalog_name_keys(p.name) & names)
            suffix = RULE_SUFFIX.search(name_key(p.name))
            partial = bool(suffix and name_key(p.name)[:suffix.start()] in names and
                           re.search(r'\b' + re.escape(suffix[1]) + r'\s+rule\b|\bregla\b.{0,50}\b' + re.escape(suffix[1]) + r'\b', rules))
            energy = p.expansion_id in ENERGY_SETS and bool(re.search(r'\bbasic energy\b|\benergia basica\b|基本エネルギー', header_text))
            ratio_sources = ratios.get((number, total), set())
            bare_sources = bare.get((code, number), set()) if p.expansion_id in STANDALONE_SETS else set()
            number_seen = any(n == number for n, _ in ratios) or bool(bare_sources)
            code_seen = bool(code and code in codes)
            signals = {
                'name': exact_name, 'name_partial': partial, 'energy_label': energy,
                'number': number_seen, 'printed_total': bool(ratio_sources),
                'number_without_total': bool(bare_sources), 'code': code_seen,
                'number_repeated': set(FOOTER_REGIONS) <= (ratio_sources | bare_sources),
                'language': bool(observed or declared),
            }
            score = (4 * exact_name + 3 * (partial or energy) + 5 * number_seen +
                     4 * bool(ratio_sources) + 8 * code_seen + 2 * signals['number_repeated'])
            candidates.append({
                'provider_id': p.provider_id, 'expansion_id': p.expansion_id,
                'expansion_name': p.expansion_name, 'collector_number': p.local_id,
                'language': p.language, 'name': p.name, 'signals': signals,
                'rank_score': score,
            })
        candidates.sort(key=lambda c: (-c['rank_score'], c['provider_id'], c['language']))

        header_has_name = bool(names & self.by_name.keys())
        header_role = header_has_name or bool(HEADER_ROLE.search(header_text))
        footer_text = name_key(' '.join(region_lines(raw, 'footer')))
        footer_role = bool(ratios or bare) or sum(term in footer_text for term in FOOTER_ROLES) >= 2
        # Orientation is about spatial placement of text, not presence of an
        # image in the reference index. The number belongs in the lower area.
        upright = bool(header_role and footer_role and
                       not any(ratios_in(line) for line in headers) and
                       sum(term in header_text for term in FOOTER_ROLES) < 2)
        evidence = {
            'codes': sorted(codes), 'unknown_codes': sorted(unknown),
            'code_regions': {code: sorted(code_regions[code]) for code in sorted(codes)},
            'unknown_code_regions': {code: sorted(regions) for code, regions in sorted(unknown.items())},
            'markers': {code: sorted(markers[code]) for code in sorted(codes) if markers[code]},
            'numbers': [{'number': n, 'total': d, 'regions': sorted(sources)} for (n, d), sources in sorted(ratios.items())],
            'standalone_numbers': [{'code': c, 'number': n, 'regions': sorted(sources)} for (c, n), sources in sorted(bare.items())],
            'language': {'family': observed, 'source': source, 'terms': terms,
                         'conflict': language_conflict or declared_conflict,
                         'possible': sorted(allowed)},
            'upright': upright,
        }
        return candidates, evidence

    def _number_conflict(self, candidate, evidence):
        """Two readable but incompatible collector numbers deserve review."""
        p = self.catalog[(candidate['provider_id'], candidate['language'])]
        number = collector_key(p.local_id)
        if candidate['signals']['printed_total']:
            observations = [row for row in evidence['numbers'] if row['total'] == str(p.total)]
        else:
            observations = [row for row in evidence['standalone_numbers'] if row['code'] == p.code]
        correct = {region for row in observations if row['number'] == number for region in row['regions']}
        other = {region for row in observations if row['number'] != number for region in row['regions']}
        return bool(correct and (other - correct))

    @staticmethod
    def _visual_status(candidate, visual, covered_ids):
        identity = candidate['provider_id']
        valid = [v for v in visual if isinstance(v.get('cosine'), (int, float)) and math.isfinite(v['cosine'])]
        top = valid[0] if valid else None
        own = max((v['cosine'] for v in valid if v['provider_id'] == identity), default=None)
        supported = bool(own is not None and own >= .82 and top and top['provider_id'] == identity)
        if covered_ids is not None and identity not in covered_ids:
            # An unrelated nearest neighbour cannot contradict an unindexed
            # print, even when the artwork happens to be similar.
            return 'not_indexed', own, False
        conflict = bool(top and top['provider_id'] != identity and top['cosine'] >= .90 and
                        (own is None or top['cosine'] - own >= .08))
        return ('conflict' if conflict else 'corroborated' if supported else 'unconfirmed'), own, conflict

    def resolve(self, raw, *, visual=(), covered_ids=None, languages=LANGUAGES, declared=None):
        candidates, evidence = self.inspect(raw, languages=languages, declared=declared)
        result = {'candidates': candidates, 'evidence': evidence, 'choice': None, 'method': None}

        def review(reason):
            return {**result, 'reason': reason}

        if evidence['unknown_codes'] and not evidence['codes']:
            return review('Código de expansión no presente en el catálogo')
        if len(evidence['codes']) > 1:
            return review('Lecturas de código de expansión en conflicto')
        if evidence['language']['conflict']:
            return review('El idioma impreso, el texto o el idioma declarado no coinciden')
        if evidence['language']['family'] and not evidence['language']['possible']:
            return review('Idioma impreso no disponible en el catálogo')
        direct = []
        fallback = []
        for c in candidates:
            s = c['signals']
            named = s['name'] or s['name_partial'] or s['energy_label']
            if not named or not s['number']:
                continue
            if s['code'] and (s['printed_total'] or s['number_without_total']):
                direct.append(c)
            elif not evidence['codes'] and s['name'] and s['printed_total']:
                fallback.append(c)
        eligible = direct or fallback
        if not eligible:
            if evidence['codes']:
                return review('Código, número y nombre/total no corroboran una misma impresión')
            if not candidates:
                return review('No se encontró una impresión compatible con el texto')
            return review('Falta una coincidencia de nombre, número y total')
        if len({c['provider_id'] for c in eligible}) != 1:
            return review('Varias impresiones tienen la misma evidencia')
        if not evidence['language']['source'] or len({c['language'] for c in eligible}) != 1:
            return review('Idioma de la impresión por confirmar')
        choice = eligible[0]
        if self._number_conflict(choice, evidence):
            return review('Lecturas del número de colección en conflicto')
        visual_status, cosine, conflict = self._visual_status(choice, visual, covered_ids)
        if conflict:
            return review('El texto y la referencia visual de la impresión se contradicen')
        if evidence['unknown_codes']:
            # An unreadable code in the general footer can be recovered by
            # the dedicated corner pass, but only if the number, name and
            # an actual reference of this exact print also corroborate it.
            code=evidence['codes'][0]
            unknown_regions={region for regions in evidence['unknown_code_regions'].values() for region in regions}
            if not (direct and choice['signals']['name'] and choice['signals']['number_repeated']
                    and 'footer_detail' in evidence['code_regions'][code]
                    and 'footer_detail' not in unknown_regions and visual_status=='corroborated'):
                return review('Una lectura contiene un código de expansión desconocido')
        if direct:
            method = 'printed_energy' if choice['signals']['energy_label'] else 'printed_identifier'
            reason = 'Código, número e idioma impresos corroboran la impresión' if evidence['language']['source'] == 'printed' else 'Código, número y texto corroboran la impresión'
        elif choice['signals']['number_repeated']:
            method = 'repeated_text'
            reason = 'Nombre, número y total únicos; número corroborado en dos lecturas'
        elif visual_status == 'corroborated':
            method = 'visual_corroborated'
            reason = 'Nombre, número y total coinciden con la referencia visual'
        else:
            return review('Identificador sin código: falta otra lectura o una referencia visual compatible')
        return {**result, 'choice': choice, 'method': method, 'reason': reason,
                'visual_status': visual_status, 'visual_cosine': cosine}
