"""Collection-local monetary references. Never infer finish or market value."""
import json, re, time, sys, subprocess, ssl
from contextlib import closing
from datetime import datetime, timezone, date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError

MARKETS={'tcgplayer':'USD','cardmarket':'EUR'}
PRICE_PARSER_VERSION=2
VARIANTS={'unknown','normal','holo','reverse','first','first_holo','unlimited','unlimited_holo','other','normal_stamp','holo_stamp','reverse_stamp','holo_cosmos','reverse_cosmos','reverse_pokeball','reverse_masterball'}
CONDITIONS={'unknown','NM','LP','MP','HP','damaged'}
TCG_FIELDS={'normal':'normal','holo':'holofoil','reverse':'reverse-holofoil','first':'1st-edition','first_holo':'1st-edition-holofoil','unlimited':'unlimited','unlimited_holo':'unlimited-holofoil'}


def now(): return datetime.now(timezone.utc)

def money(value):
    if isinstance(value,bool) or value is None: raise ValueError('Importe inválido')
    try: n=Decimal(str(value))
    except (InvalidOperation,ValueError): raise ValueError('Importe inválido')
    if not n.is_finite() or n<0 or n>Decimal('1000000000') or n.as_tuple().exponent < -8: raise ValueError('Importe inválido')
    return n

def amount(n): return format(n,'f')

def mxn_value(value,rate):
    return amount((money(value)*money(rate['rate'])).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)) if value is not None and rate else None

def market_view(cached,variant,market,language,fx):
    currency=MARKETS[market]
    quotes=json.loads(cached['quotes']) if cached else {}
    options=[q for key,q in quotes.items() if key.startswith(market+':')]
    quote=quotes.get(f'{market}:{variant}'); reference=None
    status='unknown_variant' if options and variant in {'unknown','other'} else 'variant_unavailable' if options else 'no_price'
    if cached and cached['error']: status='error'
    if not cached: status='not_downloaded'
    expired=bool(cached and (cached['error'] or (cached['fetched'] and now()-datetime.fromisoformat(cached['fetched'])>timedelta(hours=24))))
    rate=fx.get(currency)
    def enrich(q):
        return {**q,'fetched':cached['fetched'],'language':language,'stale':expired,'mxn':mxn_value(q['amount'],rate)}
    if quote:
        quote=enrich(quote); status='stale' if expired else 'priced'
    elif variant=='unknown' and len(options)==1 and options[0].get('catalog_single_variant'):
        reference=enrich(options[0]); status='reference_stale' if expired else 'reference'
    ref=quote or reference
    options=[enrich(q) for q in options]; pesos=[money(q['mxn']) for q in options if q['mxn'] is not None]
    return {'market':market,'currency':currency,'quote':quote,'catalog_reference':reference,'available_quotes':options,'status':status,'price_error':ERROR_LABELS.get(cached['error'],'Consulta fallida') if cached and cached['error'] else None,'last_attempt':cached['attempted'] if cached else None,'mxn':ref['mxn'] if ref else None,'mxn_min':amount(min(pesos)) if pesos else None,'mxn_max':amount(max(pesos)) if pesos else None,'fx_effective':rate['effective'] if rate else None,'fx_source':rate.get('source') if rate else None}

def quote_record(price,market,variant,raw,scope,**extra):
    updated=raw.get('updated'); updated=str(updated)[:100] if isinstance(updated,(str,int)) else None
    return {'amount':amount(money(price)),'currency':MARKETS[market],'market':market,'variant':variant,'metric':'marketPrice' if market=='tcgplayer' else 'avg','provider_updated':updated,'source':'TCGdex','scope':scope,'parser_version':PRICE_PARSER_VERSION,**extra}

def detailed_quotes(entries):
    """Map a listing ID to the catalog variant, not the marketplace finish label.

    Multiple stamps/variants with the same type are not interchangeable. Only
    a unique standard catalog variant with a matching market product ID is used.
    """
    if not isinstance(entries,list): raise ValueError('Formato de variantes incompatible')
    result={}; types={'normal':'normal','holo':'holo','reverse':'reverse','holofoil':'holo','reverse-holofoil':'reverse'}
    candidates=[(v,types.get(v.get('type'))) for v in entries if isinstance(v,dict) and v.get('size')=='standard']
    single=len(entries)==1 and len(candidates)==1 and candidates[0][1] is not None
    def finish(v,kind):
        if not kind or single: return kind
        if v.get('stamp') and v.get('foil'): return None
        if v.get('stamp'): return kind+'_stamp'
        if v.get('foil'):
            special=kind+'_'+str(v['foil'])
            return special if special in VARIANTS else None
        return kind
    mapped=[(v,kind,finish(v,kind)) for v,kind in candidates]
    counts={key:sum(k==key for _,_,k in mapped) for _,_,key in mapped if key}
    scope='Referencia por ID de variante de TCGdex; idioma y condición del listing no verificados'
    for variant,kind,key in mapped:
        if not key or counts[key]!=1: continue
        pricing=variant.get('pricing'); ids=variant.get('thirdParty')
        if not isinstance(pricing,dict) or not isinstance(ids,dict): continue
        for market,currency in MARKETS.items():
            raw=pricing.get(market); identity=ids.get(market)
            if not isinstance(raw,dict) or raw.get('unit')!=currency or not isinstance(identity,int) or isinstance(identity,bool) or identity<=0: continue
            peers=[k for v,k in candidates if isinstance(v.get('thirdParty'),dict) and v['thirdParty'].get(market)==identity]
            if market=='tcgplayer':
                matches=[(key,item) for key,item in raw.items() if isinstance(item,dict) and item.get('productId')==identity and item.get('marketPrice') is not None]
                expected=[pair for pair in matches if pair[0]==TCG_FIELDS[kind] or (kind=='reverse' and pair[0]=='reverse')]
                if len(expected)==1 and peers.count(kind)==1: label,item=expected[0]
                elif len(peers)==1 and len(matches)==1: label,item=matches[0]
                else: continue
                price=item['marketPrice']
            else:
                if raw.get('idProduct')!=identity: continue
                if kind=='reverse':
                    if peers.count('reverse')!=1: continue
                    label='avg-holo' if raw.get('avg-holo') is not None else 'avg' if len(peers)==1 else None
                else:
                    if sum(k!='reverse' for k in peers)!=1: continue
                    label='avg' if raw.get('avg') is not None else 'avg-holo' if kind=='holo' and len(peers)==1 else None
                if label is None: continue
                price=raw.get(label)
            try: result[f'{market}:{key}']=quote_record(price,market,key,raw,scope,market_variant=label,product_id=identity,catalog_single_variant=single,finish_detail=variant.get('foil'),stamp=variant.get('stamp'))
            except ValueError: continue
    return result

def parse_quotes(payload,identity):
    if not isinstance(payload,dict) or payload.get('id')!=identity: raise ValueError('Respuesta incompatible')
    if payload.get('variants_detailed'): return detailed_quotes(payload['variants_detailed'])
    pricing=payload.get('pricing') or {}
    if not isinstance(pricing,dict): raise ValueError('Formato de precios incompatible')
    result={}
    for market,currency in MARKETS.items():
        raw=pricing.get(market)
        if not isinstance(raw,dict) or raw.get('unit')!=currency: continue
        # Without detailed product identities, foil can only be mapped if the
        # catalog unequivocally identifies the two finishes or the sole finish.
        declared=payload.get('variants') or {}
        keys=TCG_FIELDS if market=='tcgplayer' else {'normal':'avg'}
        if market=='cardmarket' and isinstance(declared,dict) and not declared.get('firstEdition') and not declared.get('wPromo'):
            base=[k for k in ('normal','holo') if declared.get(k) is True]
            if len(base)==1:
                keys={base[0]:'avg'}
                if declared.get('reverse') is True: keys['reverse']='avg-holo'
        for variant,key in keys.items():
            data=raw.get(key)
            if market=='tcgplayer' and variant=='reverse' and data is None: data=raw.get('reverse')
            # Cardmarket's broad foil field cannot distinguish reverse vs holo.
            value=data.get('marketPrice') if market=='tcgplayer' and isinstance(data,dict) else data if market=='cardmarket' else None
            try: price=money(value)
            except ValueError: continue
            result[f'{market}:{variant}']=quote_record(price,market,variant,raw,'Idioma y condición del listing no verificados; referencia orientativa')
    return result


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

class ProviderError(OSError):
    def __init__(self,code): self.code=code; super().__init__(code)

ERROR_LABELS={'tls':'Certificado HTTPS no validado','network':'Proveedor sin conexión','timeout':'Tiempo de espera agotado','rate_limit':'Límite temporal del proveedor','not_found':'Impresión no disponible en el proveedor','server':'Proveedor temporalmente indisponible','http':'Respuesta HTTP inesperada','format':'Respuesta de precios incompatible','local':'Error local al consultar','no_data':'El proveedor no devolvió referencias compatibles; se conserva la consulta anterior','URLError':'No se pudo conectar al proveedor'}

def classify_error(exc):
    if isinstance(exc,ProviderError): return exc.code
    if isinstance(exc,HTTPError): return 'not_found' if exc.code==404 else 'rate_limit' if exc.code==429 else 'server' if exc.code>=500 else 'http'
    if isinstance(exc,URLError): return 'tls' if isinstance(exc.reason,ssl.SSLCertVerificationError) else 'network'
    if isinstance(exc,(TimeoutError,subprocess.TimeoutExpired)): return 'timeout'
    if isinstance(exc,(ValueError,TypeError)): return 'format'
    return 'local'

def fetch_native(url):
    # macOS's system curl uses the system trust store. No insecure flags, user
    # curl config, redirects, external shell, or arbitrary URL input.
    args=['/usr/bin/curl','--disable','--proto','=https','--silent','--show-error','--connect-timeout','4','--max-time','8','--max-filesize','2000000','--header','Accept: application/json','--user-agent','PokeArchivo/0.1','--write-out','\n%{http_code}',url]
    for attempt in range(2):
        try: result=subprocess.run(args,capture_output=True,timeout=10,check=False)
        except subprocess.TimeoutExpired: raise ProviderError('timeout') from None
        if result.returncode:
            raise ProviderError('tls' if result.returncode in (51,60,77) else 'timeout' if result.returncode==28 else 'format' if result.returncode==63 else 'network')
        data,sep,status=result.stdout.rpartition(b'\n')
        if not sep or len(data)>2_000_000 or not status.isdigit(): raise ProviderError('format')
        code=int(status)
        if code==200: return json.loads(data,parse_float=Decimal)
        if code in (500,502,503,504) and attempt==0: time.sleep(1); continue
        raise ProviderError('not_found' if code==404 else 'rate_limit' if code==429 else 'server' if code>=500 else 'http')


def fetch_card(identity,language):
    if language not in {'en','es','es-mx','ja'} or not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9_.-]{0,100}',identity): raise ValueError('Impresión no válida')
    url=f'https://api.tcgdex.net/v2/{language}/cards/{identity}'
    if sys.platform=='darwin': return fetch_native(url)
    # Default TLS and hostname validation; never bypass expired certificates.
    opener=build_opener(NoRedirect())
    for attempt in range(2):
        try:
            with opener.open(Request(url,headers={'Accept':'application/json','User-Agent':'PokeArchivo/0.1'}),timeout=8) as response:
                data=response.read(2_000_001)
                if len(data)>2_000_000: raise ValueError('Respuesta excesiva')
                return json.loads(data,parse_float=Decimal)
        except HTTPError as e:
            if attempt or e.code not in (429,500,502,503,504): raise
            retry=e.headers.get('Retry-After','0')
            if not retry.isdigit() or int(retry)>2: raise
            time.sleep(max(1,int(retry)))


class Valuation:
    def __init__(self,inventory):
        self.inv=inventory
        with closing(inventory.registry._connect()) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS specimen_details (id TEXT PRIMARY KEY REFERENCES specimens(id), variant TEXT NOT NULL, condition TEXT NOT NULL, notes TEXT NOT NULL, manual_mxn TEXT)''')
            db.execute('''CREATE TABLE IF NOT EXISTS market_cache (identity TEXT, language TEXT, quotes TEXT NOT NULL, fetched TEXT, attempted TEXT NOT NULL, error TEXT, PRIMARY KEY(identity,language))''')
            db.execute('''CREATE TABLE IF NOT EXISTS fx_manual (currency TEXT PRIMARY KEY, rate TEXT NOT NULL, effective TEXT NOT NULL)''')
            db.execute('CREATE TABLE IF NOT EXISTS fx_source (currency TEXT PRIMARY KEY, source TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS fx_sync (id INTEGER PRIMARY KEY, attempted TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS fx_sync_outcome (id INTEGER PRIMARY KEY, success INTEGER NOT NULL)')

    def edit(self,ident,*,variant,condition,notes,manual_mxn=None):
        if variant not in VARIANTS or condition not in CONDITIONS or len(notes)>4000: raise ValueError('Metadatos inválidos')
        value=amount(money(manual_mxn)) if manual_mxn not in (None,'') else None
        with closing(self.inv.registry._connect()) as db, db:
            if not db.execute("SELECT 1 FROM specimens WHERE id=? AND state='saved'",(ident,)).fetchone(): raise ValueError('Ejemplar inexistente')
            db.execute('INSERT OR REPLACE INTO specimen_details VALUES (?,?,?,?,?)',(ident,variant,condition,notes,value))

    def set_fx(self,currency,rate,effective):
        if currency not in MARKETS.values(): raise ValueError('Moneda inválida')
        value=money(rate); effective=date.fromisoformat(effective).isoformat()
        if value<=0 or effective>date.today().isoformat(): raise ValueError('Tipo de cambio o fecha inválidos')
        with closing(self.inv.registry._connect()) as db, db:
            db.execute('INSERT OR REPLACE INTO fx_manual VALUES (?,?,?)',(currency,amount(value),effective))
            db.execute('INSERT OR REPLACE INTO fx_source VALUES (?,?)',(currency,'Manual'))

    def refresh_fx(self,force=False,fetch=None):
        """One public ECB reference request; preserve both cached rates on any failure."""
        with closing(self.inv.registry._connect()) as db, db:
            previous=db.execute('SELECT attempted,success FROM fx_sync LEFT JOIN fx_sync_outcome USING(id) WHERE id=1').fetchone()
            if not force and previous and now()-datetime.fromisoformat(previous[0])<timedelta(hours=24 if previous[1] else 1): return {'updated':False}
            db.execute('INSERT OR REPLACE INTO fx_sync VALUES (1,?)',(now().isoformat(),))
            db.execute('INSERT OR REPLACE INTO fx_sync_outcome VALUES (1,0)')
        url='https://api.frankfurter.dev/v2/rates?base=EUR&quotes=USD,MXN&providers=ecb'
        try:
            if fetch: payload=fetch(url)
            elif sys.platform=='darwin': payload=fetch_native(url)
            else:
                with build_opener(NoRedirect()).open(Request(url,headers={'Accept':'application/json'}),timeout=8) as response: payload=json.loads(response.read(65536),parse_float=Decimal)
            if not isinstance(payload,list) or len(payload)!=2: raise ValueError('Respuesta incompatible')
            rows={r['quote']:r for r in payload if r['base']=='EUR'}
            usd,mxn=rows['USD'],rows['MXN']; effective=date.fromisoformat(mxn['date']).isoformat()
            if usd['date']!=effective or effective>date.today().isoformat() or (date.today()-date.fromisoformat(effective)).days>10: raise ValueError('Fecha incompatible')
            u,m=money(usd['rate']),money(mxn['rate'])
            if not 0<u<100 or not 0<m<1000: raise ValueError('Tasa incompatible')
            rates={'USD':(m/u).quantize(Decimal('.000001')),'EUR':m}
        except (OSError,ValueError,TypeError,KeyError,ArithmeticError): return {'updated':False,'error':'Tipo de cambio no disponible; se conserva el anterior.'}
        with closing(self.inv.registry._connect()) as db, db:
            for currency,rate in rates.items():
                old=db.execute('SELECT effective FROM fx_manual WHERE currency=?',(currency,)).fetchone()
                if old and old[0]>effective: continue
                db.execute('INSERT OR REPLACE INTO fx_manual VALUES (?,?,?)',(currency,amount(rate),effective))
                db.execute('INSERT OR REPLACE INTO fx_source VALUES (?,?)',(currency,'BCE · Frankfurter'))
            db.execute('INSERT OR REPLACE INTO fx_sync_outcome VALUES (1,1)')
        return {'updated':True,'effective':effective}

    def refresh_card(self,identity,language,fetch=fetch_card):
        attempted=now().isoformat()
        try:
            quotes=parse_quotes(fetch(identity,language),identity)
            # A transient empty response must not silently erase previously
            # downloaded references. Mark them as old, not refreshed.
            previous=self.cache_entry(identity,language)
            if not quotes and previous and json.loads(previous['quotes']):
                raise ProviderError('no_data')
        except (OSError,ValueError,TypeError) as exc:
            with closing(self.inv.registry._connect()) as db, db:
                db.execute('''INSERT INTO market_cache VALUES (?,?,?,NULL,?,?) ON CONFLICT(identity,language) DO UPDATE SET attempted=excluded.attempted,error=excluded.error''',(identity,language,'{}',attempted,classify_error(exc)))
            return False
        with closing(self.inv.registry._connect()) as db, db:
            db.execute('INSERT OR REPLACE INTO market_cache VALUES (?,?,?,?,?,NULL)',(identity,language,json.dumps(quotes),attempted,attempted))
        return True

    def cache_entry(self,identity,language):
        with closing(self.inv.registry._connect()) as db:
            row=db.execute('SELECT * FROM market_cache WHERE identity=? AND language=?',(identity,language)).fetchone()
        return dict(row) if row else None

    def candidate_prices(self,candidates):
        with closing(self.inv.registry._connect()) as db:
            cache={(r['identity'],r['language']):dict(r) for r in db.execute('SELECT * FROM market_cache')}
            fx={r['currency']:dict(r) for r in db.execute("SELECT f.*,COALESCE(s.source,'Manual') AS source FROM fx_manual f LEFT JOIN fx_source s USING(currency)")}
        for c in candidates:
            cached=cache.get((c.get('provider_id'),c.get('language')))
            c['prices']={m:market_view(cached,'unknown',m,c.get('language'),fx) for m in MARKETS}
        return candidates

    def report(self,market='tcgplayer',include_markets=False):
        if market not in MARKETS: raise ValueError('Mercado inválido')
        currency=MARKETS[market]
        with closing(self.inv.registry._connect()) as db:
            details={r['id']:dict(r) for r in db.execute('SELECT * FROM specimen_details')}
            cache={(r['identity'],r['language']):dict(r) for r in db.execute('SELECT * FROM market_cache')}
            fx={r['currency']:dict(r) for r in db.execute("SELECT f.*,COALESCE(s.source,'Manual') AS source FROM fx_manual f LEFT JOIN fx_source s USING(currency)")}
        rows=[]; total=Decimal(0); estimate=Decimal(0); manual=Decimal(0); priced=manual_count=stale=estimated_count=reference_count=0
        for c in self.inv.list():
            d=details.get(c['id'],{'variant':'unknown','condition':'unknown','notes':'','manual_mxn':None}); p=c['print']; identity=f"{p['expansion_id']}-{p['local_id']}" if p else None
            cached=cache.get((identity,p['language'])) if p else None
            prices={m:market_view(cached,d['variant'],m,p['language'] if p else None,fx) for m in (MARKETS if include_markets else [market])}
            current=prices[market]; quote=current['quote']; reference=current['catalog_reference']
            if quote:
                stale+=int(quote['stale']); priced+=1; total+=money(quote['amount'])
                estimate+=money(quote['amount']); estimated_count+=1
            elif reference:
                estimate+=money(reference['amount']); estimated_count+=1; reference_count+=1; stale+=int(reference['stale'])
            if d['manual_mxn'] is not None: manual+=money(d['manual_mxn']); manual_count+=1
            rows.append({**c,**d,'provider_id':identity,**current,**({'prices':prices} if include_markets else {})})
        mxn=amount((total*money(fx[currency]['rate'])).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)) if priced and currency in fx else None
        estimated_mxn=amount((estimate*money(fx[currency]['rate'])).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)) if estimated_count and currency in fx else None
        result={'market':market,'currency':currency,'rows':rows,'priced':priced,'unpriced':len(rows)-priced,'stale':stale,'totals':{currency:amount(total) if priced else None},'mxn':mxn,'estimated_total':amount(estimate) if estimated_count else None,'estimated_mxn':estimated_mxn,'estimated_count':estimated_count,'reference_count':reference_count,'manual_mxn':amount(manual) if manual_count else None,'manual_count':manual_count,'fx':fx,'ttl_hours':24}
        result['last_attempt']=max((r['last_attempt'] for r in rows if r['last_attempt']),default=None)
        result['last_consulted']=max((q['fetched'] for r in rows for q in r['available_quotes'] if q.get('fetched')),default=None)
        if include_markets:
            groups={}
            for row in rows:
                group=row['print']['expansion_id'] if row['print'] else 'pending'
                for key in (None,group):
                    sums=groups.setdefault(key,{m:{'currency':u,'total':Decimal(0),'count':0,'stale':0,'priced_total':Decimal(0),'priced_count':0,'reference_count':0,'available_count':0} for m,u in MARKETS.items()})
                    for m,p in row['prices'].items():
                        ref=p['quote'] or p['catalog_reference']
                        if p['available_quotes']: sums[m]['available_count']+=1
                        if ref:
                            sums[m]['total']+=money(ref['amount']); sums[m]['count']+=1; sums[m]['stale']+=int(ref['stale'])
                            if p['quote']: sums[m]['priced_total']+=money(ref['amount']); sums[m]['priced_count']+=1
                            else: sums[m]['reference_count']+=1
            for sums in groups.values():
                for entry in sums.values():
                    rate=fx.get(entry['currency']); entry['mxn']=mxn_value(entry['total'],rate) if entry['count'] else None; entry['priced_mxn']=mxn_value(entry['priced_total'],rate) if entry['priced_count'] else None; entry['fx_effective']=rate['effective'] if rate else None; entry['fx_source']=rate['source'] if rate else None
                    entry['total']=amount(entry['total']) if entry['count'] else None
                    entry['priced_total']=amount(entry['priced_total']) if entry['priced_count'] else None
            result['market_totals']=groups.pop(None,{})
            result['expansion_prices']=groups
        return result
