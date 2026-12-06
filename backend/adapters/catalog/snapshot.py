"""Read-only extraction from the pinned TCGdex TS data; no TS execution."""
from dataclasses import dataclass, asdict
import ast
import json
import re
from pathlib import Path

LANGUAGES = {'en','es','es-mx','ja'}
STRING = r'''("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')'''


@dataclass(frozen=True)
class Print:
    expansion_id: str
    local_id: str
    language: str
    name: str
    expansion_name: str
    code: str | None
    total: int | None
    series_id: str

    @property
    def provider_id(self):
        return f'{self.expansion_id}-{self.local_id}'


def literal(pattern,text):
    match=re.search(pattern+STRING,text,re.M)
    if match:
        try: return ast.literal_eval(match.group(1))
        except (SyntaxError,ValueError): return None
    return None


def top_id(text):
    # Localized name maps can contain Indonesian `id` before the structural ID.
    lines=sorted(re.findall(r'^[ \t]+id:\s*[^\r\n]+',text,re.M),key=lambda line:len(line)-len(line.lstrip()))
    return literal(r'^\s*id:\s*',lines[0]) if lines else None


def parse_names(text):
    match=re.search(r'^\s{1,8}name:\s*\{([^{}]*)\}',text,re.M)
    if not match: return {}
    result={}
    for lang in LANGUAGES:
        name=literal(r'(?:^|[\s,])[\'\"]?'+re.escape(lang)+r'[\'\"]?\s*:\s*',match[1])
        if name: result[lang]=name
    return result


def extract(root: Path):
    prints=[]; skipped=0
    for folder in ('data','data-asia'):
        for card_path in sorted((root/folder).glob('*/*/*.ts')):
            set_path=card_path.parent.with_name(card_path.parent.name+'.ts')
            series_path=card_path.parent.parent.with_name(card_path.parent.parent.name+'.ts')
            if not set_path.is_file() or not series_path.is_file():
                skipped+=1; continue
            card=card_path.read_text(encoding='utf-8'); set_text=set_path.read_text(encoding='utf-8')
            if not re.search(r'\bset\s*:\s*Set\b',card):
                skipped+=1; continue
            sid=top_id(set_text)
            series=top_id(series_path.read_text(encoding='utf-8'))
            names=parse_names(card); set_names=parse_names(set_text)
            total_match=re.search(r'cardCount:\s*\{[^}]*?official:\s*(\d+)',set_text,re.S)
            code_match=re.search(r'abbreviations:\s*\{([^}]*)\}',set_text,re.S)
            code=literal(r'official:\s*',code_match[1]) if code_match else None
            if not sid or not series or not names:
                skipped+=1; continue
            for lang,name in names.items():
                if lang not in set_names: continue
                prints.append(Print(sid,card_path.stem,lang,name,set_names[lang],code,int(total_match[1]) if total_match else None,series))
    return prints,skipped


def save_snapshot(path, prints, version):
    with Path(path).open('x',encoding='utf-8') as stream:
        json.dump({'version':version,'prints':[asdict(p) for p in prints]},stream,ensure_ascii=False)


def load_snapshot(path):
    with Path(path).open(encoding='utf-8') as stream: data=json.load(stream)
    return data['version'],[Print(**p) for p in data['prints']]
