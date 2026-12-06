"""Portable collection snapshot, with bounded embedded thumbnails."""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from PIL import Image as PILImage, ImageOps
from openpyxl import Workbook
from openpyxl.drawing.image import Image
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, TwoCellAnchor
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU
from backend.application.control import check_cancel
from backend.application.export import safe_cell
from backend.application.valuation import MARKETS, money

LABELS={'tcgplayer':'TCGPlayer','cardmarket':'Cardmarket'}
STATES={'priced':'Variante elegida','reference':'Referencia de variante única','stale':'Precio anterior','reference_stale':'Referencia anterior','unknown_variant':'Variante sin confirmar','variant_unavailable':'Sin precio para acabado elegido','no_price':'Sin precio compatible','not_downloaded':'Sin consulta','error':'Consulta fallida'}
MARKET_FIELDS=['Precio','MXN estimado','Estado','Variante cotizada','Métrica','Fecha fuente','Consulta UTC','Último intento UTC','Consulta del export','Incidencia','Desde (variantes)','Hasta (variantes)']
BASE_HEADERS=['Frente','Reverso','Nombre','Expansión','Código','Número','Idioma','Variante física','Condición']+[
    f'{LABELS[m]} {MARKETS[m]} · {field}' for m in MARKETS for field in MARKET_FIELDS
]+['Valor personal MXN','Notas','Importación','UUID']+[f'{LABELS[m]} · {field}' for m in MARKETS for field in ('Desde variantes MXN','Hasta variantes MXN')]
# The two market prices are adjacent; detailed provenance is farther right.
CORE=list(range(9))+[9,21,10,22,11,23,19,20,31,32]
ORDER=CORE+[i for i in range(len(BASE_HEADERS)) if i not in CORE]
HEADERS=[BASE_HEADERS[i] for i in ORDER]


def numeric(value):
    return money(value) if value is not None else None


def append(sheet,values):
    sheet.append([safe_cell(v) for v in values])


def table_style(sheet,widths,freeze='C2'):
    sheet.sheet_view.showGridLines=False
    sheet.freeze_panes=freeze
    sheet.auto_filter.ref=sheet.dimensions
    sheet.row_dimensions[1].height=32
    for cell in sheet[1]:
        cell.font=Font(name='Helvetica Neue',bold=True,color='FFFFFF',size=10)
        cell.fill=PatternFill('solid',fgColor='245746')
        cell.alignment=Alignment(vertical='center',wrap_text=True)
    for i,width in enumerate(widths,1): sheet.column_dimensions[get_column_letter(i)].width=width
    body_font=Font(name='Helvetica Neue',size=10,color='24382B')
    body_alignment=Alignment(vertical='center',wrap_text=True)
    alternating=PatternFill('solid',fgColor='F0F5F1')
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.font=body_font
            cell.alignment=body_alignment
            if row[0].row%2==0: cell.fill=alternating


def thumbnail(inventory,path,sheet,row,col):
    if not path:
        sheet.cell(row,col,'Sin reverso'); return
    try:
        with PILImage.open(inventory.safe(path)) as original:
            image=ImageOps.exif_transpose(original).convert('RGB')
            image.thumbnail((144,196),PILImage.Resampling.LANCZOS)
            stream=BytesIO(); image.save(stream,format='JPEG',quality=80,optimize=True); stream.seek(0)
        drawing=Image(stream)
        # Move and size with the row, including filtering/sorting in Excel.
        x=(154-drawing.width)//2; y=(204-drawing.height)//2
        drawing.anchor=TwoCellAnchor(editAs='twoCell',
            _from=AnchorMarker(col=col-1,row=row-1,colOff=pixels_to_EMU(x),rowOff=pixels_to_EMU(y)),
            to=AnchorMarker(col=col-1,row=row-1,colOff=pixels_to_EMU(x+drawing.width),rowOff=pixels_to_EMU(y+drawing.height)))
        sheet.add_image(drawing)
    except (OSError,ValueError):
        sheet.cell(row,col,'Imagen no disponible')


def market_cells(p,started):
    q=p['quote'] or p['catalog_reference'] or {}
    options=p['available_quotes']
    basis=q or (options[0] if options else {})
    fetched=basis.get('fetched')
    status=STATES.get(p['status'],p['status'])
    if q and q.get('stale') and p['catalog_reference']: status='Referencia anterior (variante sin confirmar)'
    if not q and options and any(x.get('stale') for x in options): status+=' · variantes anteriores'
    fresh='No solicitada' if not started else ('Actualizada' if q else 'Variantes actualizadas') if fetched and fetched>=started and not basis.get('stale') else ('Anterior' if q else 'Variantes anteriores') if basis else 'Sin referencia'
    amounts=[money(x['amount']) for x in options]
    return [numeric(q.get('amount')),numeric(p['mxn']),status,q.get('variant'),q.get('metric'),basis.get('provider_updated'),fetched,p['last_attempt'],fresh,p['price_error'],min(amounts) if amounts else None,max(amounts) if amounts else None]


def write_excel(inventory,rows,report,target,*,refresh_summary=None,cancel=None,progress=None):
    book=Workbook(); sheet=book.active; sheet.title='Colección'
    sheet.append(HEADERS)
    summary=book.create_sheet('Resumen')
    alternatives=book.create_sheet('Variantes de precio')
    alternatives.append(['Nombre','Expansión','Número','Idioma','Mercado','Variante','Precio','Moneda','Métrica','Fecha fuente','Consulta UTC','Antigüedad','Alcance','MXN estimado','Fecha FX','Fuente FX'])
    batch_names={b['id']:b['name'] for b in inventory.batches()}
    started=(refresh_summary or {}).get('started')
    groups=defaultdict(lambda: {'count':0,'markets':{m:{'count':0,'stale':0,'total':Decimal(0)} for m in MARKETS}})
    seen=set()
    rows=sorted(rows,key=lambda r:((r['print'] or {}).get('expansion_name',''),(r['print'] or {}).get('local_id',''),r['id']))
    for idx,r in enumerate(rows,2):
        check_cancel(cancel)
        p=r['print'] or {}; name=p.get('name','Sin identificar'); expansion=p.get('expansion_name','Sin identificar')
        values=[None,None,name,expansion,p.get('code'),p.get('local_id'),p.get('language'),r['variant'],r['condition']]
        for m in MARKETS:
            market=r['prices'][m]; values+=market_cells(market,started)
            for q in market['available_quotes']:
                key=(r['provider_id'],p.get('language'),m,q['variant'])
                if key in seen: continue
                seen.add(key); append(alternatives,[name,expansion,p.get('local_id'),p.get('language'),LABELS[m],q['variant'],numeric(q['amount']),q['currency'],q['metric'],q.get('provider_updated'),q.get('fetched'),'Anterior' if q.get('stale') else 'Consultada',q.get('scope'),numeric(q.get('mxn')),market.get('fx_effective'),market.get('fx_source')])
        values+=[numeric(r['manual_mxn']),r['notes'],batch_names.get(r['batch_id']),r['id']]
        values += [numeric(r['prices'][m][key]) for m in MARKETS for key in ('mxn_min','mxn_max')]
        append(sheet,[values[i] for i in ORDER])
        sheet.row_dimensions[idx].height=153
        thumbnail(inventory,r['front'],sheet,idx,1); thumbnail(inventory,r['back'],sheet,idx,2)
        for key in (None,(p.get('expansion_id'),expansion)):
            group=groups[key]; group['count']+=1
            for m in MARKETS:
                view=r['prices'][m]; q=view['quote'] or view['catalog_reference']
                if not q: continue
                stat=group['markets'][m]; stat['count']+=1; stat['total']+=money(q['amount']); stat['stale']+=int(q.get('stale',False))
        if progress: progress(idx-1,len(rows))
    widths=[23,23,30,27,12,12,12,17,15]+[18,18,27,16,16,20,27,27,22,35,18,18]*2+[21,42,28,39]+[24]*4
    table_style(sheet,[widths[i] for i in ORDER],freeze='D2')
    price_columns=[ORDER.index(i) for i in (9,10,19,20,21,22,31,32,33,37,38,39,40)]
    for row in sheet.iter_rows(min_row=2):
        for col in price_columns: row[col].number_format='#,##0.00##'
        for col in (ORDER.index(i) for i in (9,10,21,22)):
            if row[col].value is not None: row[col].font=Font(name='Helvetica Neue',size=10,bold=True,color='245746')
    table_style(alternatives,[30,27,12,12,17,17,15,12,16,20,27,15,52,19,18,25])
    for row in alternatives.iter_rows(min_row=2): row[6].number_format=row[13].number_format='#,##0.00##'
    summary.append(['PokéArchivo · Foto de la colección','Datos guardados al exportar (no es una cotización en vivo)'])
    append(summary,['Exportado UTC',datetime.now(timezone.utc).isoformat(timespec='seconds')])
    append(summary,['Actualización previa', (refresh_summary or {}).get('message','No solicitada; datos de caché local')])
    append(summary,['Inicio de consulta UTC',started])
    append(summary,['Fuentes','TCGdex · TCGPlayer USD y Cardmarket EUR. Nunca se suman mercados.'])
    append(summary,['Alcance','Precios orientativos; idioma y condición del listing no verificados. Desde / hasta muestra el rango de variantes disponibles, no se suma en la valoración.'])
    for m,currency in MARKETS.items():
        fx=report['fx'].get(currency,{})
        append(summary,[f'FX {currency} → MXN',numeric(fx.get('rate')),fx.get('effective'),fx.get('source','Sin referencia')])
    summary.append([])
    start_row=summary.max_row+1
    summary.append(['Expansión','Ejemplares','Mercado','Moneda','Con referencia','Sin referencia','Desactualizadas','Total orientativo','MXN estimado'])
    for key in [None]+sorted((k for k in groups if k is not None),key=lambda k:k[1]):
        group=groups[key]
        for m in MARKETS:
            stat=group['markets'][m]
            fx=report['fx'].get(MARKETS[m]); total=stat['total'] if stat['count'] else None
            mxn=(total*money(fx['rate'])).quantize(Decimal('.01'),rounding=ROUND_HALF_UP) if total is not None and fx else None
            append(summary,[key[1] if key else 'TOTAL COLECCIÓN',group['count'],LABELS[m],MARKETS[m],stat['count'],group['count']-stat['count'],stat['stale'],total,mxn])
    for n in range(1,7): summary.merge_cells(start_row=n,start_column=2,end_row=n,end_column=9)
    table_style(summary,[36,16,22,24,18,18,18,22,22],freeze=f'A{start_row+1}')
    summary.auto_filter.ref=f'A{start_row}:I{summary.max_row}'
    for c in summary[start_row]:
        c.font=Font(name='Helvetica Neue',bold=True,color='FFFFFF',size=10); c.fill=PatternFill('solid',fgColor='245746')
    for n in range(2,9): summary.row_dimensions[n].height=32
    for row in summary.iter_rows(min_row=start_row+1): 
        for col in (8,9): row[col-1].number_format='#,##0.00##'
    check_cancel(cancel)
    with target.open('xb') as stream: book.save(stream)
    book.close()
