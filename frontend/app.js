'use strict';

const $ = id => document.getElementById(id);
const view = $('view');
let state = {cards:[],trash:[],batches:[],selected:[]};
let screen='home', activeBatch=null, activeFront=null, batchLanguage='', reviewFilter='suggested', selectedFronts=new Set(), activePlan=null;
const reviewFinishes=new Map();
function reviewFinish(front){return reviewFinishes.get(activeBatch+':'+front)||'unknown'}
function chooseReviewFinish(front,value){reviewFinishes.set(activeBatch+':'+front,value)}
let galleryQuery='', galleryExpansion='', galleryLanguage='', galleryTrash=false, galleryPage=0,galleryBatch='';
let galleryVariant='',galleryCondition='',galleryDuplicates=false,galleryPrice='',valuationPage=0,expansionQuery='';
let importMode='alternating', importLanguage='', renderVersion=0, polling=false, busy=false, actionDepth=0;
let dismissedJob='',lastJobKey='',reviewPage=0;
let activeSpecimen=null;
const markets={tcgplayer:'TCGPlayer',cardmarket:'Cardmarket'};
const readyStatuses=['preview_ready','completed','completed_with_review'];
const langs={en:'Inglés',es:'Español', 'es-mx':'Español (México)',ja:'Japonés'};
const variants={unknown:'Sin determinar',normal:'Normal',holo:'Holo',reverse:'Reverse holo',normal_stamp:'Normal con sello',holo_stamp:'Holo con sello',reverse_stamp:'Reverse con sello',holo_cosmos:'Holo Cosmos',reverse_cosmos:'Reverse Cosmos',reverse_pokeball:'Reverse Poké Ball',reverse_masterball:'Reverse Master Ball',first:'Primera edición',first_holo:'Primera edición holo',unlimited:'Unlimited',unlimited_holo:'Unlimited holo',other:'Otra / especial'};
const conditions={unknown:'Sin evaluar',NM:'NM · Casi perfecta',LP:'LP · Poco desgaste',MP:'MP · Desgaste moderado',HP:'HP · Mucho desgaste',damaged:'Dañada'};
const priceStates={priced:'Variante elegida',stale:'Caché desactualizada',unknown_variant:'Variante sin definir',variant_unavailable:'Sin precio para el acabado elegido',no_price:'El proveedor no tiene un precio compatible',error:'Consulta fallida',reference:'Variante única del catálogo',reference_stale:'Referencia desactualizada',not_downloaded:'Sin cotización descargada'};
const labels={queued:'En espera',running:'Procesando',preview_ready:'Por clasificar',completed:'Archivado',completed_with_review:'Archivado con pendientes',failed:'Interrumpido',cancelled:'Cancelado'};

function el(tag,text,cls){const node=document.createElement(tag);if(text!==undefined&&text!==null)node.textContent=text;if(cls)node.className=cls;return node}
function add(parent,...children){parent.append(...children);return parent}
function notice(message='',error=false){const n=$('notice');n.textContent=message;n.classList.toggle('error',error);}
function button(text,fn,cls=''){const b=el('button',text,cls);b.type='button';b.onclick=async()=>{if(b.disabled)return;b.disabled=true;actionDepth++;try{await fn()}catch(e){notice(e.message,true)}finally{actionDepth--;if(b.isConnected)b.disabled=false}};return b}
let fieldCounter=0;
function field(labelText,control){const label=el('label',undefined,'field'),caption=el('span',labelText);caption.id='field-label-'+(++fieldCounter);control.setAttribute('aria-labelledby',caption.id);label.append(caption,control);return label}
function select(options,value){const s=el('select');for(const [v,t] of options){const o=el('option',t);o.value=v;s.append(o)}s.value=value;return s}
function checkbox(text,checked=false){const input=el('input');input.type='checkbox';input.checked=checked;const label=el('label',undefined,'check');label.append(input,el('span',text));return {input,label}}
function textInput(placeholder,value=''){const i=el('input');i.type='search';i.placeholder=placeholder;i.value=value;return i}
function img(src,alt,cls=''){const image=el('img',undefined,cls);image.src=src;image.alt=alt;image.loading='lazy';return image}
function expansionWatermark(print){
  if(!print)return null;const wrap=el('span',undefined,'expansion-watermark');wrap.setAttribute('aria-hidden','true');wrap.append(el('span',print.code||print.expansion_id,'expansion-fallback'));const image=img('/api/expansion-logo/'+encodeURIComponent(print.expansion_id),'','expansion-logo');image.hidden=true;image.onload=()=>{image.hidden=false;wrap.classList.add('has-logo')};image.onerror=()=>image.remove();wrap.append(image);return wrap;
}
function panel(cls=''){return add(view,el('section',undefined,'panel '+cls)).lastElementChild}
function empty(parent,title,description,action){const n=el('div',undefined,'empty');n.append(el('div','▱','empty-symbol'),el('h2',title),el('p',description));if(action)n.append(action);parent.append(n)}
function heading(title,description,action){const area=el('div',undefined,'page-heading');const block=el('div');const h=el('h1',title);h.id='title';block.append(h);if(description)block.append(el('p',description,'lead'));area.append(block);if(action)area.append(action);view.append(area)}
function tag(text,kind='neutral'){return el('span',text,'tag '+kind)}
function number(n){return Number(n||0).toLocaleString('es-MX')}
function lang(code){return langs[code]||'Idioma pendiente'}
function languageSource(source){return {printed:'código impreso',text:'texto de la carta',declared:'declarado'}[source]||'por verificar'}
function printedEvidence(e){
  if(!e)return [];
  const codes=(e.codes||[]).map(code=>[code,...(e.markers?.[code]||[])].join(' '));
  const nums=[...(e.numbers||[]).map(n=>n.number+'/'+n.total),...(e.standalone_numbers||[]).map(n=>n.number)];
  return [codes.length?'Código: '+codes.join(' / '):null,nums.length?'Número: '+[...new Set(nums)].join(' / '):null,e.language?.family&&langs[e.language.family]?'Idioma: '+lang(e.language.family)+' · '+languageSource(e.language.source):null].filter(Boolean)
}
function cardLabel(p){return p ? p.name+' · '+p.expansion_name+' · #'+(p.local_id||p.collector_number)+' · '+lang(p.language) : 'Sin identificar'}
function batchName(id){return state.batches.find(b=>b.id===id)?.name||'Importación'}
function pending(){return state.batches.reduce((n,b)=>n+Math.max(0,(b.total||0)-(b.saved||0)),0)}
function active(){return state.job?.status==='running'}
function localDay(value=new Date()){const d=new Date(value);return Number.isNaN(d.getTime())?'No informada':[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')}
function money(value,currency){return value==null?'Sin datos':new Intl.NumberFormat('es-MX',{style:'currency',currency,currencyDisplay:'code',maximumFractionDigits:2}).format(Number(value))}
function priceRef(p){return p?.quote||p?.catalog_reference}
function priceFilterMatches(c,filter){const prices=Object.values(c.prices||{}),hasRef=prices.some(p=>Boolean(priceRef(p))),hasOptions=prices.some(p=>p.available_quotes?.length);return !filter||(filter==='yes'?hasRef:filter==='needs_variant'?!hasRef&&hasOptions:filter==='missing'?!hasOptions:!hasRef)}
function finishLabel(q){return [variants[q.variant]||q.variant,Array.isArray(q.stamp)&&q.stamp.length?q.stamp.join(', '):null,q.finish_detail&&!q.variant.includes(q.finish_detail)?q.finish_detail:null].filter(Boolean).join(' · ')}
function variantRange(p,pesos=false){
  const values=(p?.available_quotes||[]).map(q=>pesos?q.mxn:q.amount).filter(v=>v!=null).map(Number).filter(Number.isFinite);
  if(!values.length)return null;
  const low=Math.min(...values),high=Math.max(...values);
  const fmt=v=>new Intl.NumberFormat('es-MX',{minimumFractionDigits:2,maximumFractionDigits:2}).format(v);
  const currency=pesos?'MXN':p.currency;return low===high?money(low,currency):currency+' '+fmt(low)+' – '+fmt(high)
}
function priceDisplay(p){const ref=priceRef(p),original=ref?money(ref.amount,ref.currency):variantRange(p),mxn=ref?(p.mxn==null?null:money(p.mxn,'MXN')):variantRange(p,true);return {primary:mxn?'≈ '+mxn:original||'Sin cotización',secondary:mxn?original:original?'MXN sin tipo de cambio':null,hasAmount:Boolean(original),isRange:!ref&&Boolean(original)}}
function totalDisplay(p){return p?.count?{primary:p.mxn!=null?'≈ '+money(p.mxn,'MXN'):money(p.total,p.currency),secondary:p.mxn!=null?money(p.total,p.currency):'MXN sin tipo de cambio'}:{primary:'Sin referencia',secondary:null}}
function priceMini(c){
  const wrap=el('span',undefined,'price-mini');
  for(const [market,label] of Object.entries(markets)){
    const p=c?.prices?.[market],ref=priceRef(p),line=el('span',undefined,'price-mini-line'),display=priceDisplay(p);
    line.append(el('span',label,'price-mini-market'),el('strong',display.primary,'price-mini-primary'));
    if(display.secondary)line.append(el('small',display.secondary,'price-mini-original'));
    const status=[display.isRange?number(p.available_quotes.length)+' acabados · no sumados':p?.catalog_reference?'Orientativo':null,ref?.stale||(!ref&&p?.available_quotes?.some(q=>q.stale))?'Anterior':null].filter(Boolean);if(status.length)line.append(el('small',status.join(' · '),'price-mini-status'));
    wrap.append(line);
  }return wrap
}
function priceDetails(c,parent,proposal=false){
  const opened=new Set([...parent.querySelectorAll('details[open]')].map(n=>n.dataset.priceDetail));
  parent.replaceChildren();parent.append(el('h2',proposal?'Precios de la impresión propuesta':'Referencias de mercado'));
  const grid=el('div',undefined,'market-grid');
  for(const [market,label] of Object.entries(markets)){
    const p=c?.prices?.[market],ref=priceRef(p),box=el('section',undefined,'market-card market-price-card'),display=priceDisplay(p);
    box.append(el('h3',label),el('strong',display.primary,display.hasAmount?'market-amount':'market-unavailable'));
    if(display.secondary)box.append(el('p',display.secondary,'market-original'));
    box.append(el('p',ref?(finishLabel(ref)+' · '+(p.catalog_reference?'Orientativo, sin confirmar':'Acabado confirmado')):p?.status==='variant_unavailable'?'Acabado sin precio · otras opciones no sumadas':display.isRange?'Rango orientativo · no incluido en el total':priceStates[p?.status]||'Sin cotización descargada','muted'));
    if(ref?.stale||(!ref&&p?.available_quotes?.some(q=>q.stale)))box.append(tag('Anterior','warn'));
    if(display.hasAmount&&p?.fx_effective)box.append(el('small','TC '+p.fx_effective,'muted'));
    if(p?.price_error)box.append(el('p',p.price_error,'reason'));
    if(p?.available_quotes?.length){const detail=el('details',undefined,'market-price-details');detail.dataset.priceDetail=market;detail.open=opened.has(market);detail.append(el('summary','Ver acabados y detalles'));const list=el('ul',undefined,'market-options');for(const q of p.available_quotes){const line=el('li');line.append(el('strong',finishLabel(q)),el('span',(q.mxn!=null?'≈ '+money(q.mxn,'MXN')+' · ':'')+money(q.amount,q.currency)+(q.stale?' · Anterior':'')));list.append(line)}detail.append(list,el('p','Fuente: TCGdex · '+(ref?.provider_updated?.slice(0,10)||'Fecha de fuente no informada')+' · Consulta: '+(ref?.fetched?localDay(ref.fetched):'Ver cotizaciones'),'muted'),el('p','Tipo de cambio: '+(p.fx_source||'No disponible')+(p.fx_effective?' · '+p.fx_effective:''),'muted'));box.append(detail)}
    grid.append(box);
  }
  const note=el('details',undefined,'market-note');note.dataset.priceDetail='note';note.open=opened.has('note');note.append(el('summary','Sobre estas referencias'),el('p',proposal?'Referencia de la propuesta, no incluida en la valoración de tu colección.':'Precios orientativos, no de venta garantizada. El idioma y la condición del listing no están verificados. Los mercados y el valor personal se mantienen separados.','muted'));parent.append(grid,note);
}
function previewFinish(c,selected){
  if(!c||!selected||selected===(c.variant||'unknown'))return c;
  const prices={};for(const [market,p] of Object.entries(c.prices||{})){
    const q=p.available_quotes?.find(q=>q.variant===selected),reference=selected==='unknown'&&p.available_quotes?.length===1&&p.available_quotes[0].catalog_single_variant?p.available_quotes[0]:null;
    prices[market]={...p,quote:q||null,catalog_reference:reference,mxn:(q||reference)?.mxn??null,status:q?(q.stale?'stale':'priced'):reference?(reference.stale?'reference_stale':'reference'):p.available_quotes?.length?(selected==='unknown'||selected==='other'?'unknown_variant':'variant_unavailable'):p.status};
  }
  return {...c,variant:selected,prices};
}
function specimenPricePreview(c){
  const panel=$('specimen-prices'),selected=$('specimen-finish')?.value;if(!panel)return;
  priceDetails(previewFinish(c,selected),panel);if(selected&&selected!==c.variant)panel.prepend(tag('Vista previa · guarda los datos para actualizar la colección','warn'));
}

async function api(path,body){
  const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};
  const response=await fetch('/api'+path,options);
  if(!response.ok){let d;try{d=await response.json()}catch{}throw Error(typeof d?.detail==='string'?d.detail:'No se pudo completar la operación.')}
  return response.json()
}
async function refresh(){
  if(polling)return;polling=true;
  try{
    const was=busy, oldJob=state.job, next=await api('/state');
    state=next;busy=active();$('collection').textContent=state.collection||'Sin colección';
    $('nav-count').textContent=pending()?number(pending()):'';
    $('choose-collection').disabled=busy;
    updateJob();
    if(activeSpecimen&&screen!=='review'){
      const card=state.cards.find(c=>c.id===activeSpecimen);if(card&&$('specimen-prices'))specimenPricePreview(card);
      document.querySelectorAll('[data-idle-only]').forEach(b=>b.disabled=busy||(b.hasAttribute('data-requires-print')&&!card?.print));
      return;
    }
    if(!busy&&(was||(state.job&&JSON.stringify(oldJob)!==JSON.stringify(state.job)))){
      notice();
      if(state.job?.batch_id&&['ready','duplicate','partial'].includes(state.job.status)){
        if(screen==='import'||(screen==='review'&&activeBatch===state.job.batch_id)){
          if(screen==='import')batchLanguage=importLanguage;
          activeBatch=readyStatuses.includes(state.batches.find(b=>b.id===state.job.batch_id)?.status)?state.job.batch_id:null;activeFront=null;activePlan=null;selectedFronts=new Set();reviewFilter='suggested';reviewPage=0;navigate('review');
        }else if(['home','cards','expansions','valuation'].includes(screen))render();
      }else if(['import','home','valuation','settings','cards','expansions'].includes(screen))render();
      else if(screen==='review'&&state.job?.kind==='prices'&&activeFront===null)render();
    }else if(!was&&busy&&screen==='import')render();
    if(oldJob?.kind==='bulk'&&state.job?.status==='partial')notice('Algunos ejemplares no se guardaron. Consulta las cartas restantes.',true);
  }finally{polling=false}
}
function navigate(destination){
  activeSpecimen=null;
  screen=destination;
  document.querySelectorAll('nav button').forEach(b=>{if(b.dataset.view===screen)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
  render();window.scrollTo(0,0)
}
function openBatch(id){activeBatch=id;activeFront=null;activePlan=null;batchLanguage='';selectedFronts=new Set();reviewFilter='suggested';reviewPage=0;navigate('review')}
function showCollection(id='',expansion=''){galleryBatch=id;galleryQuery='';galleryExpansion=expansion;galleryLanguage='';galleryTrash=false;galleryPage=0;galleryVariant='';galleryCondition='';galleryDuplicates=false;galleryPrice='';navigate('cards')}
async function chooseCollection(){
  const result=await api('/collection',{});
  if(!result.selected)return;
  activeBatch=null;activeFront=null;activePlan=null;selectedFronts=new Set();reviewFinishes.clear();gradeRequests.clear();clearGradeViews();galleryExpansion='';galleryQuery='';galleryPage=0;galleryBatch='';expansionQuery='';
  await refresh();notice();navigate('home');syncFx();
}
function updateJob(){
  const strip=$('job-strip'), j=state.job;const jobKey=JSON.stringify(j),key=jobKey+'|'+dismissedJob;if(key===lastJobKey)return;lastJobKey=key;const restoreCancel=strip.contains(document.activeElement)&&document.activeElement.textContent==='Cancelar';strip.replaceChildren();strip.hidden=!j||(j.status!=='running'&&jobKey===dismissedJob);
  if(strip.hidden)return;
  const copy=el('div',undefined,'job-copy');
  copy.append(el('strong',j.stage||(j.kind==='bulk'&&j.status==='ready'?'Cartas guardadas':j.status==='ready'?'Lote clasificado':j.status==='duplicate'?'Lote ya registrado':j.status==='partial'?'Guardado parcial':j.status==='error'?'Proceso interrumpido':'Proceso detenido')));
  if(j.message||j.total)copy.append(el('span',j.status==='running'&&j.total?number(j.done)+' de '+number(j.total):j.message||number(j.done)+' de '+number(j.total),'muted'));
  strip.append(copy);
  if(j.status==='running'){
    const bar=el('progress');bar.setAttribute('aria-label',j.stage||'Progreso del proceso');
    if(j.total){bar.max=j.total;bar.value=j.done||0}strip.append(bar,button('Cancelar',async()=>{await api('/cancel',{});notice('Se detendrá al terminar la operación en curso.')} ,'text-button'))
  }else if(j.batch_id&&['ready','duplicate','partial'].includes(j.status)){
    strip.append(button('Ver importación',()=>openBatch(j.batch_id),'secondary'))
  }else if(j.kind==='excel'&&j.exported){
    strip.append(button('Ver Excel en Finder',()=>api('/reveal/exports',{}),'secondary'))
  }
  if(j.status!=='running')strip.append(button('Cerrar aviso',()=>{dismissedJob=jobKey;updateJob()},'text-button'));
  else if(restoreCancel)strip.querySelector('button')?.focus({preventScroll:true});
}
async function pollProgress(){
  if(polling||actionDepth)return;
  const next=await api('/progress');
  if(next.job?.status==='running'){state.job=next.job;updateJob()}
  else await refresh();
}
function render(){
  clearGradeViews();const version=++renderVersion;view.replaceChildren();
  if(!state.collection&&screen!=='settings'){welcome();return}
  if(screen==='home')home();
  if(screen==='import')importView();
  if(screen==='review')reviewView(version).catch(e=>{if(version===renderVersion)notice(e.message,true)});
  if(screen==='cards')cardsView();
  if(screen==='expansions')expansionsView();
  if(screen==='valuation')valuationView(version).catch(e=>{if(version===renderVersion)notice(e.message,true)});
  if(screen==='settings')settingsView();
}
function welcome(){
  heading('Tu colección empieza aquí','Elige una carpeta privada para archivar cartas sin modificar los originales.');
  const p=panel('welcome');
  const illustration=el('div',undefined,'binder-illustration');illustration.setAttribute('aria-hidden','true');for(let i=0;i<3;i++){const card=el('span',undefined,'binder-card binder-'+i);card.append(el('span','P'));illustration.append(card)}
  const content=el('div');content.append(tag('Archivo local','good'),el('h2','Del escaneo al álbum'),el('p','Importa el PDF. PokéArchivo propone la impresión de cada carta y organiza los ejemplares en sus expansiones.'),button('Elegir carpeta de colección',chooseCollection),el('p','Puedes crear una carpeta vacía o abrir una colección existente.','muted'));p.append(content,illustration);
}
function metricRow(items){
  const row=el('div',undefined,'metric-row');for(const [value,label,detail,kind] of items){const m=el('div',undefined,'metric '+(kind||''));m.append(el('strong',typeof value==='string'?value:number(value)),el('span',label));if(detail)m.append(el('small',detail));row.append(m)}view.append(row)
}
function home(){
  heading('Inicio','Resumen de tu colección y de las importaciones que aún requieren atención.',button('＋ Importar cartas',()=>navigate('import')));
  const cards=state.cards||[], known=cards.filter(c=>c.print), unique=new Set(known.map(c=>c.print.expansion_id+'-'+c.print.local_id+'-'+c.print.language)), expansions=new Set(known.map(c=>c.print.expansion_id));
  metricRow([[cards.length,'En mi colección','Ejemplares ya guardados'],[unique.size,'Impresiones distintas'],[expansions.size,'Expansiones'],[pending(),'Por guardar','No están en la colección','attention-metric']]);
  const value=panel('continue-panel'),values=el('div');values.append(el('h2','Valor de referencia'));for(const [market,label] of Object.entries(markets)){const p=state.valuation?.market_totals?.[market],display=totalDisplay(p);values.append(el('p',label+': '+display.primary+(display.secondary?' · '+display.secondary:'')+(p?.count?' · '+number(p.count)+' de '+number(cards.length)+' ejemplares'+(p.stale?' · '+number(p.stale)+' anteriores':''):''),'muted'))}value.append(values,button('Consultar valoración',()=>navigate('valuation'),'secondary'));
  const latest=state.batches.find(b=>readyStatuses.includes(b.status)&&b.total>b.saved);
  if(latest){
    const p=panel('continue-panel');const text=el('div');text.append(tag('Retomar lote','good'),el('h2',latest.name),el('p',number(latest.total-latest.saved)+' cartas pendientes de guardar. Aprueba las coincidencias en bloque y revisa solo las dudas.'));p.append(text,button('Clasificar lote',()=>openBatch(latest.id)));
  }
  const p=panel('plain-panel');p.append(add(el('div',undefined,'section-head'),el('h2','Importaciones recientes'),button('Ver todas',()=>{activeBatch=null;navigate('review')},'text-button')));
  if(!state.batches.length)empty(p,'Todavía no hay lotes','Selecciona un PDF o imágenes de tus cartas.',button('Importar primer lote',()=>navigate('import')));
  else p.append(batchList(state.batches.slice(0,5)));
  const recent=panel('plain-panel');recent.append(add(el('div',undefined,'section-head'),el('h2','Mi colección'),button('Ver colección',()=>showCollection(),'text-button')));
  if(cards.length){const grid=el('div',undefined,'gallery');for(const c of cards.slice(-6))grid.append(specimenTile(c));recent.append(grid)}
  else empty(recent,'Tu álbum está vacío','Las cartas que guardes aparecerán aquí.');
}
function batchList(batches){
  const list=el('ul',undefined,'batch-list');
  for(const b of batches){
    const li=el('li');const icon=el('div','▤','file-icon');icon.setAttribute('aria-hidden','true');
    const meta=el('div',undefined,'batch-meta');meta.append(el('strong',b.name),el('span',b.total!==null&&b.total!==undefined?number(b.saved)+' de '+number(b.total)+' guardadas · '+number(b.total-b.saved)+' pendientes':labels[b.status]||b.status,'muted'));
    li.append(icon,meta,tag(labels[b.status]||b.status,b.status==='completed'?'good':'neutral'));
    if(readyStatuses.includes(b.status)){if(b.saved===b.total)li.append(button('Ver en mi colección',()=>showCollection(b.id),'secondary'),button('Ver importación',()=>openBatch(b.id),'text-button'));else li.append(button('Resolver y guardar',()=>openBatch(b.id),'secondary'),...(b.saved?[button('Ver guardadas',()=>showCollection(b.id),'text-button')]:[]))}
    else if(['failed','cancelled','queued'].includes(b.status))li.append(button('Reintentar',async()=>{await api('/retry/'+b.id,{});navigate('import');await refresh()},'secondary'));
    list.append(li)
  }return list
}
function importView(){
  heading('Importar y clasificar','Elige tus escaneos; el reconocimiento se realiza en esta Mac.');
  const layout=el('div',undefined,'import-layout');view.append(layout);
  const source=el('section',undefined,'panel source-panel');const format=el('section',undefined,'panel');layout.append(source,format);
  source.append(el('h2','1. Archivos de origen'));
  const drop=el('div',undefined,'file-zone');drop.append(el('div','▤','file-zone-icon'),el('strong','Arrastra escaneos desde Finder'),el('p','Un PDF por lote, o varias imágenes JPG, PNG o TIFF ordenadas por nombre.','muted'),button('Seleccionar archivos',async()=>{await api('/select',{});await refresh();render()}));
  source.append(drop);
  if(state.selected?.length){const list=el('ul',undefined,'file-list');for(const file of state.selected)list.append(el('li',file));source.append(list)}else source.append(el('p','Sin archivos seleccionados.','muted'));
  format.append(el('h2','2. Formato de escaneo'));
  const options=[['alternating','Frente y reverso','Páginas 1–2, 3–4 y siguientes.'],['front_only','Solo frentes','Cada página es un ejemplar.']];
  for(const [value,name,description] of options){
    const label=el('label',undefined,'mode-option');const radio=el('input');radio.type='radio';radio.name='mode';radio.value=value;radio.checked=importMode===value;radio.onchange=()=>{importMode=value};const desc=el('span');desc.append(el('strong',name),el('small',description));label.append(radio,desc);format.append(label)
  }
  const language=select([['','Detectar idioma automáticamente'],...Object.entries(langs)],importLanguage);language.onchange=()=>importLanguage=language.value;format.append(field('Idioma de todas las cartas (opcional)',language),el('p','El reconocimiento lee el código, número y texto de cada carta. Solo indica el idioma si quieres aclarar una duda, por ejemplo la región de español.','muted'));
  format.append(el('p','Si este PDF ya fue importado, se te avisará antes de volver a procesarlo. Las copias físicas se conservan como ejemplares distintos.','muted'));
  const start=button('Procesar y clasificar',async()=>{notice();const {duplicate}=await api('/import/check');let repeat=false;if(duplicate){repeat=await ask('Este PDF ya está registrado',duplicate.name+' · '+(labels[duplicate.status]||duplicate.status)+'. Reimportarlo creará otro lote y puede duplicar tu inventario. Cancela para conservar el lote anterior.','Reimportar de todos modos');if(!repeat){notice('No se volvió a importar el PDF. Consulta el lote anterior en Lotes.');return}}await api('/import',{mode:importMode,repeat});await refresh();render()});start.disabled=busy||!state.selected?.length;
  format.append(start);if(start.disabled)format.append(el('p',busy?'Hay un proceso en curso.':'Selecciona los archivos para continuar.','muted'));
  const info=panel('plain-panel');info.append(el('h2','Qué sucederá'),el('p','PokéArchivo prepara las parejas, propone las impresiones y separa las coincidencias de los casos dudosos. Después puedes guardar las sugerencias con una sola aprobación.'));
}
async function reviewView(version){
  if(!activeBatch){
    heading('Importaciones','Cada PDF se registra aquí. Las cartas solo aparecen en Mi colección cuando las guardas.',button('＋ Importar PDF',()=>navigate('import')));
    const p=panel('plain-panel');if(state.batches.length)p.append(batchList(state.batches));else empty(p,'Sin lotes','Importa un PDF para clasificar tus cartas.',button('Importar',()=>navigate('import')));return
  }
  const id=activeBatch;heading(batchName(id),'Revisión de una importación; no es una colección independiente.',button('Volver a importaciones',()=>{activeBatch=null;activeFront=null;activePlan=null;render()},'secondary'));
  const loading=el('p','Consultando coincidencias…','loading');view.append(loading);
  const plan=await api('/review/'+id+'/plan'+(batchLanguage?'?language='+encodeURIComponent(batchLanguage):''));
  if(version!==renderVersion||screen!=='review'||activeBatch!==id)return;
  loading.remove();
  if(activePlan===null)selectedFronts=new Set(plan.items.filter(i=>i.state==='suggested').map(i=>i.front));
  else selectedFronts=new Set([...selectedFronts].filter(n=>plan.items.some(i=>i.front===n&&i.state==='suggested')));
  activePlan=plan;
  if(activeFront!==null){const item=plan.items.find(i=>i.front===activeFront);if(item&&!item.saved){detailReview(item,plan);return}activeFront=null}
  overview(plan)
}
function overview(plan){
  const c=plan.counts;metricRow([[c.total,'Cartas en el PDF'],[c.saved,'En mi colección'],[c.suggested,'Listas para guardar','Identificadas por el motor','good-metric'],[c.attention,'Por resolver','Manual','attention-metric']]);
  if(c.saved===c.total){const success=panel('continue-panel');success.append(add(el('div'),tag('Importación completada','good'),el('h2','Todas las cartas de este PDF ya están guardadas'),el('p','Abre Mi colección para verlas junto con tus demás cartas, o filtra por este PDF.')),add(el('div',undefined,'stack'),button('Ver '+number(c.saved)+' cartas en mi colección',()=>showCollection(activeBatch)),button('Importar otro PDF',()=>navigate('import'),'secondary')));return}
  if(c.saved){const saved=panel('continue-panel');saved.append(add(el('div'),el('h2',number(c.saved)+' cartas ya están en tu colección'),el('p','Aquí solo quedan '+number(c.total-c.saved)+' por guardar.')),button('Ver guardadas de este PDF',()=>showCollection(activeBatch),'secondary'))}
  const bar=panel('review-toolbar');bar.hidden=c.saved===c.total;
  const text=el('div');text.append(el('h2','Clasificación en bloque'),el('p','El código, el número y el texto identifican las impresiones. La imagen ayuda cuando está disponible. Guarda juntas las coincidencias; revisa solo las dudas.','muted'));
  const language=select([['','Detectar automáticamente'],['en','Todas las seleccionadas: inglés'],['es','Todas las seleccionadas: español'],['es-mx','Todas las seleccionadas: español (México)'],['ja','Todas las seleccionadas: japonés']],batchLanguage);
  language.disabled=busy;language.onchange=()=>{batchLanguage=language.value;activePlan=null;render()};
  bar.append(text,field('Idioma del lote (opcional)',language));
  const retry=button('Reanalizar cartas pendientes',async()=>{await api('/recognize/'+activeBatch+'?force=true',{});activeFront=null;activePlan=null;await refresh();if(busy)render()},'secondary');retry.disabled=busy||!state.recognition;
  const retryBox=el('div',undefined,'recognition-retry');
  retryBox.append(el('p',plan.outdated?number(plan.outdated)+' cartas se analizaron con una versión anterior. Puedes volver a reconocerlas sin importar el PDF.':'Puedes volver a reconocer las pendientes sin cambiar las cartas guardadas.','muted'),retry);
  view.append(retryBox);
  const counts=el('div',undefined,'review-tabs');const tabs=[['suggested','Listas para guardar',c.suggested],['attention','Por resolver',c.attention],['all','Todas pendientes',c.total-c.saved]];
  if(reviewFilter==='suggested'&&!c.suggested&&c.attention)reviewFilter='attention';
  if(reviewFilter==='attention'&&!c.attention&&c.suggested)reviewFilter='suggested';
  for(const [value,label,count] of tabs){const b=button(label+' '+number(count),()=>{reviewFilter=value;reviewPage=0;draw();updateTabs()},'tab');b.dataset.filter=value;counts.append(b)}
  view.append(counts);function updateTabs(){counts.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.filter===reviewFilter)))}updateTabs();
  const grid=el('div',undefined,'review-gallery'),pagination=el('div',undefined,'pagination');view.append(grid,pagination);
  const footer=el('div',undefined,'bulk-dock');const total=el('strong');const detail=el('span',undefined,'muted');const save=button('Guardar cartas',async()=>{
    const items=plan.items.filter(i=>selectedFronts.has(i.front)&&i.state==='suggested').map(i=>({front:i.front,back:i.back,provider_id:i.suggestion.provider_id,language:i.suggestion.language,variant:reviewFinish(i.front)}));
    if(!items.length)return;
    const message='Guardar '+items.length+' ejemplares';
    const description='Confirmas que las parejas (frente y reverso cuando corresponda), impresiones y acabados elegidos son correctos. '+items.filter(i=>i.variant!=='unknown').length+' con acabado definido.'+(batchLanguage?' También confirmas que su idioma es '+lang(batchLanguage)+'.':'')+' Las dudas no seleccionadas quedarán pendientes.';
    if(!await ask(message,description,'Guardar '+items.length+' cartas'))return;
    await api('/review/'+activeBatch+'/bulk',{items,verified:true,language:batchLanguage||null});notice('Guardando las cartas seleccionadas…');await refresh();render()
  });
  const selectAll=button('Seleccionar todas',()=>{for(const i of plan.items)if(i.state==='suggested')selectedFronts.add(i.front);draw()},'text-button'),clear=button('Quitar selección',()=>{selectedFronts.clear();draw()},'text-button');
  const copy=el('div',undefined,'bulk-copy');copy.append(total,detail);
  footer.append(copy,selectAll,clear,save);view.insertBefore(footer,grid);footer.hidden=!c.suggested;
  const finishBar=el('div',undefined,'panel filter-bar'),batchFinish=select([['','Elegir acabado para seleccionadas'],...Object.entries(variants)],'');const applyFinish=button('Aplicar acabado a seleccionadas',()=>{if(!batchFinish.value||!selectedFronts.size)return;for(const front of selectedFronts)chooseReviewFinish(front,batchFinish.value);draw();notice('Acabado aplicado a '+number(selectedFronts.size)+' cartas seleccionadas.')},'secondary');finishBar.append(field('Acabado en bloque',batchFinish),applyFinish,el('p','Solo aplica el mismo acabado cuando lo hayas comprobado; si hay duda déjalo sin determinar.','muted'));view.insertBefore(finishBar,grid);finishBar.hidden=!c.suggested;
  function updateFooter(){const n=selectedFronts.size;total.textContent=number(n)+' seleccionadas';detail.textContent=busy?'Proceso en curso':number([...selectedFronts].filter(f=>reviewFinish(f)!=='unknown').length)+' con acabado · '+number(c.attention)+' dudas';save.textContent='Guardar '+number(n)+' cartas';save.disabled=busy||!n;selectAll.disabled=busy||!c.suggested;clear.disabled=busy||!n;applyFinish.disabled=busy||!n||!batchFinish.value;batchFinish.disabled=busy}batchFinish.onchange=updateFooter;
  function draw(){
    grid.replaceChildren();const items=plan.items.filter(i=>!i.saved&&(reviewFilter==='all'||i.state===reviewFilter));
    reviewPage=Math.min(reviewPage,Math.max(0,Math.ceil(items.length/48)-1));
    for(const item of items.slice(reviewPage*48,reviewPage*48+48)){
      const tile=el('article',undefined,'review-tile '+item.state);const picture=el('div',undefined,'pair-art');
      picture.append(img('/api/thumbnail/'+activeBatch+'/'+item.front,'Frente de página '+item.front,'front-art'));
      if(item.back)picture.append(img('/api/thumbnail/'+activeBatch+'/'+item.back,'Reverso de página '+item.back,'back-art'));
      const top=el('div',undefined,'tile-top');
      if(item.state==='suggested'){const check=checkbox('Pág. '+item.front,selectedFronts.has(item.front));check.input.disabled=busy;check.input.setAttribute('aria-label','Seleccionar '+item.suggestion.name+', frente página '+item.front);check.input.onchange=()=>{check.input.checked?selectedFronts.add(item.front):selectedFronts.delete(item.front);tile.classList.toggle('selected',check.input.checked);updateFooter()};top.append(check.label);tile.classList.toggle('selected',check.input.checked)}
      else top.append(el('span','Pág. '+item.front,'muted'));
      top.append(tag(item.state==='suggested'?'Coincide':item.state==='saved'?'Guardada':'Duda',item.state==='attention'?'warn':item.state==='saved'?'neutral':'good'));
      const candidate=item.saved?item.saved_print:item.suggestion||item.recognition?.candidates?.[0];
      const body=el('div',undefined,'tile-body');body.append(el('strong',candidate?.name||'Sin identificar'),el('p',candidate?candidate.expansion_name+' · #'+(candidate.local_id||candidate.collector_number):'Sin candidato en catálogo','muted'));
      if(item.state==='suggested'){
        const s=item.suggestion;
        body.append(el('span',lang(s.language)+' · '+languageSource(s.language_source),'muted'));
        if(s.signals?.code)body.append(el('p',s.code+' · '+s.local_id+(s.signals.printed_total?'/'+s.total:''),'recognition-id'));
      }
      if(item.state==='attention')body.append(el('p',item.reason,'reason'));
      if(candidate){const price=el('div');price.append(priceMini(previewFinish(candidate,reviewFinish(item.front))));body.append(el('p','Referencia de la propuesta','muted'),price);const finish=select(Object.entries(variants),reviewFinish(item.front));finish.disabled=busy;finish.onchange=()=>{chooseReviewFinish(item.front,finish.value);price.replaceChildren(priceMini(previewFinish(candidate,finish.value)));updateFooter()};body.append(field('Acabado · pág. '+item.front,finish))}
      if(item.recognition?.rotation_applied)body.append(tag('Giro corregido '+item.recognition.rotation_applied+'°','good'));
      tile.append(top,picture,body);
      if(!item.saved)tile.append(button(item.state==='attention'?'Resolver duda':'Ver detalle',()=>{activeFront=item.front;render()},'text-button'));
      grid.append(tile)
    }
    if(!items.length)empty(grid,reviewFilter==='attention'?'No quedan dudas':'No hay cartas en esta vista','Cambia el filtro para consultar el lote.');
    pagination.replaceChildren();pagination.hidden=items.length<=48;
    if(items.length>48){const prev=button('Anterior',()=>{reviewPage--;draw()},'secondary'),next=button('Siguiente',()=>{reviewPage++;draw()},'secondary');prev.disabled=reviewPage===0;next.disabled=(reviewPage+1)*48>=items.length;pagination.append(prev,el('span','Página '+number(reviewPage+1)+' de '+number(Math.ceil(items.length/48))+' · '+number(items.length)+' cartas'),next)}
    updateFooter()
  }
  draw();
  const tools=panel('plain-panel');tools.append(el('h2','Herramientas de lote'));
  if(plan.items.some(x=>x.saved))tools.append(el('p','Las asociaciones se bloquean tras guardar el primer ejemplar.','muted'));
  else if(!busy){
    const edit=el('details');edit.append(el('summary','Ajustar asociaciones de páginas'));const form=el('div',undefined,'stack'),fields=[];
    for(const pair of plan.items){const a=el('input'),b=el('input');for(const i of [a,b]){i.type='number';i.min='1'}a.value=pair.front;b.value=pair.back||'';form.append(add(el('div',undefined,'row'),field('Frente',a),field('Reverso (opcional)',b)));fields.push([a,b])}
    form.append(button('Guardar parejas y reconocer',async()=>{await api('/review/'+activeBatch+'/pairs',{pairs:fields.map(([a,b])=>[Number(a.value),b.value?Number(b.value):null])});await api('/recognize/'+activeBatch,{});await refresh();navigate('import')}));edit.append(form);tools.append(edit)
  }
}
function scans(frontUrl,backUrl,rotation=false){
  const container=el('div',undefined,'scans');const a=el('figure');const front=img(frontUrl,'Escaneo del frente');if(rotation)front.classList.add('rotated');a.append(front,el('figcaption',rotation?'Frente (vista girada)':'Frente'));container.append(a);
  if(backUrl){const b=el('figure');b.append(img(backUrl,'Escaneo del reverso'),el('figcaption','Reverso'));container.append(b)}
  else{const b=el('figure',undefined,'no-back');b.append(el('p','Sin reverso'));container.append(b)}return container
}
function detailReview(item,plan){
  const p=panel('detail-panel');const head=el('div',undefined,'section-head');head.append(button('Volver a clasificación',()=>{activeFront=null;render()},'text-button'),tag('Frente '+item.front,'neutral'));p.append(head);
  const remaining=plan.items.filter(i=>!i.saved);const i=remaining.findIndex(x=>x.front===item.front);
  const navigation=el('div',undefined,'row');navigation.append(button('Anterior',()=>{activeFront=remaining[(i+remaining.length-1)%remaining.length].front;render()},'secondary'),el('span',number(i+1)+' de '+number(remaining.length)),button('Siguiente',()=>{activeFront=remaining[(i+1)%remaining.length].front;render()},'secondary'));p.append(navigation);
  const layout=el('div',undefined,'detail-layout');p.append(layout);
  const visual=scans('/api/page/'+activeBatch+'/'+item.front,item.back?'/api/page/'+activeBatch+'/'+item.back:null,item.recognition?.rotation_proposal===180);
  layout.append(visual);
  const controls=el('div',undefined,'detail-controls');layout.append(controls);controls.append(el('h2','Impresión propuesta'));
  const edit=el('details');edit.append(el('summary','Corregir imagen (giro o recorte)'));const editForm=el('div',undefined,'stack');edit.append(editForm);controls.append(edit);
  const side=select([['front','Frente'],...(item.back?[['back','Reverso']]:[])],'front');editForm.append(field('Cara a corregir',side));
  const angle=select([['0','Sin giro'],['90','90° a la izquierda'],['180','180°'],['270','90° a la derecha']],'0');editForm.append(field('Giro',angle));
  const cropInputs=[['Izquierda',0],['Arriba',0],['Derecha',100],['Abajo',100]].map(([label,value])=>{const input=el('input');input.type='number';input.min='0';input.max='100';input.value=value;editForm.append(field(label+' (%)',input));return input});
  editForm.append(el('p','Los límites de recorte se expresan respecto de la imagen visible. 0, 0, 100, 100 conserva toda la imagen. El original nunca cambia.','muted'));
  const preview=el('canvas',undefined,'crop-preview');preview.width=240;preview.height=260;preview.setAttribute('role','img');preview.setAttribute('aria-label','Previsualización del recorte y giro');const previewImage=new Image();
  function drawPreview(){const ctx=preview.getContext('2d');ctx.clearRect(0,0,preview.width,preview.height);if(!previewImage.complete||!previewImage.naturalWidth)return;const [l,t,r,b]=cropInputs.map(i=>Number(i.value)/100);if(!(l>=0&&t>=0&&r<=1&&b<=1&&r-l>=.2&&b-t>=.2))return;const w=previewImage.naturalWidth*(r-l),h=previewImage.naturalHeight*(b-t),a=Number(angle.value),swap=a===90||a===270,scale=Math.min(preview.width/(swap?h:w),preview.height/(swap?w:h));ctx.save();ctx.translate(preview.width/2,preview.height/2);ctx.rotate(-a*Math.PI/180);ctx.drawImage(previewImage,l*previewImage.naturalWidth,t*previewImage.naturalHeight,w,h,-w*scale/2,-h*scale/2,w*scale,h*scale);ctx.restore()}
  function loadPreview(){previewImage.src='/api/page/'+activeBatch+'/'+(side.value==='front'?item.front:item.back)}previewImage.onload=drawPreview;side.onchange=loadPreview;angle.onchange=drawPreview;cropInputs.forEach(i=>i.oninput=drawPreview);edit.addEventListener('toggle',()=>{if(edit.open)loadPreview()});editForm.append(preview);
  async function applyEdit(reset){const ordinal=side.value==='front'?item.front:item.back;await api('/page/'+activeBatch+'/'+ordinal+'/edit',{angle:Number(angle.value),crop:cropInputs.map(i=>Number(i.value)),reset});activePlan=null;await refresh();render();notice('Imagen actualizada. Si editaste el frente, vuelve a reconocer o selecciona la impresión manualmente.')}
  const apply=button('Aplicar corrección',()=>applyEdit(false),'secondary'),reset=button('Restaurar escaneo original',()=>applyEdit(true),'text-button');apply.disabled=reset.disabled=busy;editForm.append(apply,reset);
  if(item.recognition?.rotation_applied)controls.append(tag('Giro corregido '+item.recognition.rotation_applied+'°','good'));
  if(item.state==='attention')controls.append(el('p',item.reason,'reason'));
  else if(item.suggestion)controls.append(el('p',item.reason,'muted'));
  if(item.recognition?.text_evidence){
    const evidence=el('section',undefined,'recognition-evidence');
    evidence.append(el('h3','Lectura de la carta'));
    for(const line of printedEvidence(item.recognition.text_evidence))evidence.append(el('p',line,'muted'));
    if(item.suggestion?.visual_status==='not_indexed')evidence.append(el('p','Identificada por sus datos impresos; no hay imagen de referencia de esta impresión.','muted'));
    if(item.recognition.text_evidence.language?.conflict)evidence.append(el('p','Hay lecturas de idioma incompatibles. Verifica el texto de la carta.','reason'));
    const details=el('details');details.append(el('summary','Ver el texto reconocido'));
    for(const [key,title] of [['header','Encabezado'],['footer_detail','Esquina inferior'],['footer','Pie'],['body','Texto de reglas y ataques']]){
      const lines=item.recognition.ocr_raw?.[key]||[];
      if(lines.length)details.append(el('h4',title),el('p',lines.join(' · '),'muted'));
    }
    evidence.append(details);controls.append(evidence)
  }
  const best=item.recognition?.candidates?.[0];let choice=item.suggestion||(batchLanguage&&best?item.recognition.candidates.find(c=>c.provider_id===best.provider_id&&c.language===batchLanguage):null);const list=el('div',undefined,'choices');controls.append(list);
  if(!item.recognition){const retry=button('Reconocer imagen corregida',async()=>{await api('/recognize/'+activeBatch,{});await refresh();navigate('import')},'secondary');retry.disabled=busy;controls.append(retry)}
  const finish=select(Object.entries(variants),reviewFinish(item.front));finish.disabled=busy;controls.append(field('Acabado del ejemplar',finish));
  const proposalPrices=el('section',undefined,'proposal-prices');controls.append(proposalPrices);function updatePrices(){priceDetails(previewFinish(choice||best,finish.value),proposalPrices,true)}finish.onchange=()=>{chooseReviewFinish(item.front,finish.value);updatePrices()};updatePrices();
  function populate(candidates){
    list.replaceChildren();for(const c of candidates){
      const b=button(cardLabel(c),()=>{choice=c;list.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed','false'));b.setAttribute('aria-pressed','true');updatePrices()},'choice');b.append(priceMini(c));
      b.setAttribute('aria-pressed',String(choice?.provider_id===c.provider_id&&choice?.language===c.language));list.append(b)
    }if(!candidates.length)list.append(el('p','Sin sugerencias; busca manualmente.','muted'))
  }
  populate(item.recognition?.candidates||[]);
  const search=textInput('Nombre o código de impresión');controls.append(field('Buscar en catálogo',search),button('Buscar',async()=>{const preferred=item.recognition?.text_evidence?.language?.family;populate(await api('/catalog?q='+encodeURIComponent(search.value)+(preferred?'&language='+encodeURIComponent(preferred):'')))},'secondary'));
  const confirmed=checkbox(item.back?'Confirmo que ambas caras pertenecen al mismo ejemplar':'Confirmo que es un frente');controls.append(confirmed.label);
  async function save(known){if(!confirmed.input.checked)throw Error('Confirma primero las caras.');if(known&&!choice)throw Error('Selecciona una impresión.');await api('/confirm/'+activeBatch+'/'+item.front,{provider_id:known?choice.provider_id:null,language:known?choice.language:null,variant:finish.value,verified:true});await refresh();activeFront=plan.items.find(x=>!x.saved&&x.front!==item.front&&x.state==='attention')?.front??null;notice('Ejemplar guardado en Mi colección.');render()}
  const actions=el('div',undefined,'stack');const yes=button('Confirmar y guardar',()=>save(true));yes.disabled=busy;const no=button('Guardar sin identificar',()=>save(false),'secondary');no.disabled=busy;actions.append(yes,no);controls.append(actions);
}
const gradeRequests=new Map(),gradeQueue=[];let gradeWorkers=0;
function gradeRequest(id){if(!gradeRequests.has(id)){const task=api('/specimen/'+encodeURIComponent(id)+'/pregrade').finally(()=>{if(gradeRequests.get(id)===task)gradeRequests.delete(id)});gradeRequests.set(id,task)}return gradeRequests.get(id)}
function gradeText(result){return result.potential?result.potential+'/10':result.back?'No concluyente':'Sin reverso'}
function drainGrades(){while(gradeWorkers<2&&gradeQueue.length){const node=gradeQueue.shift();if(!node.isConnected)continue;gradeWorkers++;gradeRequest(node.dataset.gradeId).then(r=>{if(node.isConnected){node.textContent=gradeText(r);node.classList.toggle('grade-estimated',Boolean(r.potential))}}).catch(()=>{if(node.isConnected)node.textContent='No disponible'}).finally(()=>{gradeWorkers--;drainGrades()})}}
const gradeObserver=new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){gradeObserver.unobserve(entry.target);gradeQueue.push(entry.target)}drainGrades()},{rootMargin:'100px'});
function clearGradeViews(){gradeObserver.disconnect();gradeQueue.length=0}
function gradeMini(c){const line=el('div',undefined,'specimen-grade'),value=el('strong','Pendiente','grade-mini-value');value.dataset.gradeId=c.id;line.append(el('span','Pregraduación propuesta'),value);value.title='Rango orientativo por centrado; no es una certificación.';gradeObserver.observe(value);return line}
function specimenTile(c){const tile=el('article',undefined,'specimen-tile');tile.append(img('/api/specimen/'+c.id+'/front',c.print?.name||'Carta sin identificar'));const copy=el('div',undefined,'specimen-copy'),meta=el('div',undefined,'specimen-meta'),mark=expansionWatermark(c.print);if(mark)meta.append(mark);meta.append(el('strong',c.print?.name||'Sin identificar'),el('p',c.print?c.print.expansion_name+' · #'+c.print.local_id:'Pendiente de identificar','muted'),el('span',lang(c.print?.language),'muted'),el('p',batchName(c.batch_id),'muted source-name'));copy.append(meta,gradeMini(c),priceMini(c));tile.append(copy,button('Ver ejemplar',()=>showSpecimen(c),'text-button'));return tile}
function expansionKey(card){return card.print?.expansion_id||'pending'}
function expansionGroups(cards){
  const groups=new Map();for(const card of cards){const id=expansionKey(card);if(!groups.has(id))groups.set(id,{name:card.print?.expansion_name||'Sin identificar',items:[]});groups.get(id).items.push(card)}
  const collator=new Intl.Collator('es-MX',{numeric:true,sensitivity:'base'});return new Map([...groups].sort(([a,x],[b,y])=>a==='pending'?1:b==='pending'?-1:collator.compare(x.name,y.name)||collator.compare(a,b)))
}
function expansionDetail(id,group){
  const context=panel('expansion-detail');const intro=el('div',undefined,'section-head');const title=el('div');title.append(el('h2',group?.name||'Expansión seleccionada'),el('p',number(group?.items.length||0)+' '+((group?.items.length||0)===1?'carta guardada':'cartas guardadas')+' · Vista filtrada de Mi colección','muted'));intro.append(title,button('Ver toda mi colección',()=>showCollection(),'text-button'));context.append(intro);
  if(id!=='pending'){
    const coverage=el('div',undefined,'expansion-detail-prices');for(const [market,label] of Object.entries(markets)){const p=state.valuation?.expansion_prices?.[id]?.[market],display=totalDisplay(p);const item=el('div');item.append(el('span',label,'muted'),el('strong',display.primary));if(display.secondary)item.append(el('small',display.secondary,'muted'));item.append(el('small',p?.count?number(p.count)+' de '+number(group?.items.length||0)+' con referencia'+(p.stale?' · '+number(p.stale)+' anteriores':''):'Sin importe compatible','muted'));coverage.append(item)}context.append(coverage);
  }
  const actions=el('div',undefined,'row');const folders=new Map((group?.items||[]).map(c=>[c.front.split('/').slice(0,-1).join('/'),c]));for(const [path,card] of folders)actions.append(button(folders.size===1?'Abrir carpeta en Finder':'Abrir '+path.split('/').pop(),()=>api('/reveal/specimen/'+card.id,{}),'secondary'));
  if(id!=='pending'&&group?.items.length){actions.append(excelButton(id),button('Exportar ZIP',async()=>{const r=await api('/export',{kind:'zip',market:'both',expansion:id});notice('Exportación creada: '+r.name)},'secondary'));actions.lastChild.disabled=busy}
  context.append(actions);
}
function cardsView(){
  const groups=expansionGroups(galleryTrash?state.trash:state.cards);
  heading('Mi colección','Aquí aparecen exclusivamente los ejemplares guardados, de todas tus importaciones.',galleryExpansion?button('Volver a expansiones',()=>navigate('expansions'),'secondary'):button('＋ Importar',()=>navigate('import')));
  if(galleryExpansion&&!galleryTrash)expansionDetail(galleryExpansion,groups.get(galleryExpansion));
  else if(!galleryExpansion){view.append(excelButton(),button('Abrir carpeta de mi colección en Finder',()=>api('/reveal/collection',{}),'secondary'))}
  if(galleryBatch){const filtered=panel('continue-panel');filtered.append(add(el('div'),el('h2','Mostrando cartas de '+batchName(galleryBatch)),el('p','Esta es una vista filtrada de tu colección, no una colección separada.')),button('Ver toda mi colección',()=>showCollection(),'secondary'))}
  const tools=el('div',undefined,'filter-bar');view.append(tools);
  const search=textInput('Buscar nombre, expansión o número',galleryQuery);
  const expansionMap=new Map([...expansionGroups([...state.cards,...state.trash])].map(([id,g])=>[id,g.name]));if(galleryExpansion&&!expansionMap.has(galleryExpansion))expansionMap.set(galleryExpansion,'Expansión seleccionada');
  const expansion=select([['','Todas las expansiones'],...expansionMap],galleryExpansion);
  const language=select([['','Todos los idiomas'],...Object.entries(langs)],galleryLanguage);const trash=checkbox('Papelera',galleryTrash);
  const variant=select([['','Todas las variantes'],...Object.entries(variants)],galleryVariant),condition=select([['','Todas las condiciones'],...Object.entries(conditions)],galleryCondition),duplicates=checkbox('Solo duplicados',galleryDuplicates),price=select([['','Todos los precios'],['yes','Con referencia'],['needs_variant','Con opciones, sin acabado cotizado'],['missing','Sin ninguna cotización'],['no','Sin estimación final']],galleryPrice);
  const origin=select([['','Todas las importaciones'],...state.batches.map(b=>[b.id,b.name+' · '+new Date(b.created_at).toLocaleDateString('es-MX')])],galleryBatch);origin.onchange=()=>{galleryBatch=origin.value;galleryPage=0;render()};
  tools.append(field('Buscar',search),field('PDF de origen',origin),field('Expansión',expansion),field('Idioma',language),field('Variante',variant),field('Condición',condition),field('Precio (cualquier mercado)',price),duplicates.label,trash.label);
  const grid=el('div',undefined,'gallery');const pages=el('div',undefined,'pagination');view.append(grid,pages);
  function draw(){
    clearGradeViews();grid.replaceChildren();pages.replaceChildren();const q=search.value.toLowerCase();const collator=new Intl.Collator('es-MX',{numeric:true,sensitivity:'base'});const counts=new Map();for(const c of state.cards){if(c.provider_id){const key=c.provider_id+'|'+c.print.language;counts.set(key,(counts.get(key)||0)+1)}}const items=(trash.input.checked?state.trash:state.cards).filter(c=>(!galleryBatch||c.batch_id===galleryBatch)&&(!expansion.value||expansionKey(c)===expansion.value)&&(!language.value||c.print?.language===language.value)&&(!variant.value||(c.variant||'unknown')===variant.value)&&(!condition.value||(c.condition||'unknown')===condition.value)&&priceFilterMatches(c,price.value)&&(!duplicates.input.checked||counts.get(c.provider_id+'|'+c.print?.language)>1)&&JSON.stringify(c.print||'Pendiente').toLowerCase().includes(q)).sort((a,b)=>collator.compare(a.print?.expansion_name||'Sin identificar',b.print?.expansion_name||'Sin identificar')||collator.compare(a.print?.local_id||'',b.print?.local_id||'')||collator.compare(a.print?.language||'',b.print?.language||''));
    if(galleryPage*48>=items.length)galleryPage=Math.max(0,Math.ceil(items.length/48)-1);
    for(const c of items.slice(galleryPage*48,galleryPage*48+48)){
      if(!trash.input.checked)grid.append(specimenTile(c));
      else{const card=el('article',undefined,'specimen-tile trash-tile');card.append(el('strong',c.print?.name||'Sin identificar'),el('p',c.print?.expansion_name||'Pendiente'),button('Restaurar',async()=>{await api('/specimen/'+c.id+'/restore',{});await refresh();draw()}));grid.append(card)}
    }
    if(!items.length)empty(grid,'No hay cartas que coincidan',trash.input.checked?'La papelera está vacía.':'Cambia los filtros o importa un lote.');
    const prev=button('Anterior',()=>{galleryPage--;draw()},'secondary'),next=button('Siguiente',()=>{galleryPage++;draw()},'secondary');prev.disabled=galleryPage===0;next.disabled=(galleryPage+1)*48>=items.length;pages.append(prev,el('span',number(items.length)+' ejemplares · Página '+number(galleryPage+1)),next)
  }
  search.oninput=()=>{galleryQuery=search.value;galleryPage=0;draw()};expansion.onchange=()=>{galleryExpansion=expansion.value;galleryPage=0;render()};language.onchange=()=>{galleryLanguage=language.value;galleryPage=0;draw()};trash.input.onchange=()=>{galleryTrash=trash.input.checked;galleryPage=0;render()};draw()
  variant.onchange=()=>{galleryVariant=variant.value;galleryPage=0;draw()};condition.onchange=()=>{galleryCondition=condition.value;galleryPage=0;draw()};duplicates.input.onchange=()=>{galleryDuplicates=duplicates.input.checked;galleryPage=0;draw()};price.onchange=()=>{galleryPrice=price.value;galleryPage=0;draw()};
}
function showSpecimen(c){
  if(!c)return;const entering=activeSpecimen!==c.id;clearGradeViews();activeSpecimen=c.id;++renderVersion;
  const from=screen;view.replaceChildren();heading(c.print?.name||'Carta pendiente',cardLabel(c.print),button(from==='valuation'?'Volver a valoración':from==='expansions'?'Volver a expansiones':from==='home'?'Volver a inicio':'Volver a mi colección',()=>navigate(from),'secondary'));
  const p=panel('detail-panel');const summary=el('div',undefined,'specimen-summary');p.append(summary);summary.append(scans('/api/specimen/'+c.id+'/front',c.back?'/api/specimen/'+c.id+'/back':null));
  const aside=el('div',undefined,'specimen-price-aside'),pricing=el('section',undefined,'specimen-prices');pricing.id='specimen-prices';priceDetails(c,pricing);summary.append(aside);aside.append(pricing);
  const update=button('Actualizar precios de esta carta',async()=>{if(busy)return;await api('/valuation/refresh?force=true&specimen_id='+encodeURIComponent(c.id),{});await refresh()},'secondary');update.disabled=busy||!c.print;update.dataset.idleOnly='';update.dataset.requiresPrint='';aside.append(update,gradeSummary(c));
  const record=panel();record.append(el('h2','Datos del ejemplar'),el('p','PDF de origen: '+batchName(c.batch_id),'muted'),add(el('div',undefined,'row'),button('Ver otras cartas de esta importación',()=>showCollection(c.batch_id),'text-button'),button('Abrir carpeta en Finder',()=>api('/reveal/specimen/'+c.id,{}),'secondary')));const variant=select(Object.entries(variants),c.variant||'unknown'),condition=select(Object.entries(conditions),c.condition||'unknown'),notes=el('textarea'),personal=el('input');notes.value=c.notes||'';notes.maxLength=4000;personal.type='number';personal.min='0';personal.step='0.01';personal.value=c.manual_mxn??'';
  variant.id='specimen-finish';variant.onchange=()=>specimenPricePreview(state.cards.find(x=>x.id===c.id)||c);
  record.append(add(el('div',undefined,'form-grid'),field('Variante',variant),field('Condición',condition),field('Valor personal MXN (opcional)',personal)),el('p','El acabado modifica la referencia de mercado; se muestran precios por variante antes de guardar. Si no existe una cotización compatible, no se usa el precio de otro acabado.','muted'),field('Notas',notes));
  const saveDetails=button('Guardar datos',async()=>{await api('/specimen/'+c.id+'/details',{variant:variant.value,condition:condition.value,notes:notes.value,manual_mxn:personal.value||null});await refresh();showSpecimen(state.cards.find(x=>x.id===c.id));notice('Datos guardados.')});saveDetails.disabled=busy;saveDetails.dataset.idleOnly='';record.append(saveDetails);
  gradingPanel(c,notes);
  const edit=panel();edit.append(el('h2','Reclasificar impresión'));
  const search=textInput('Nombre o código');const choices=el('div',undefined,'choices');edit.append(field('Buscar en catálogo',search),button('Buscar',async()=>{choices.replaceChildren();for(const candidate of await api('/catalog?q='+encodeURIComponent(search.value))){const option=button(cardLabel(candidate),async()=>{if(!await ask('Cambiar impresión',cardLabel(candidate),'Reclasificar'))return;await api('/specimen/'+c.id+'/reclassify',{provider_id:candidate.provider_id,language:candidate.language,verified:true});await refresh();showSpecimen(state.cards.find(x=>x.id===c.id))},'choice');option.append(priceMini(candidate));choices.append(option)}}),choices);
  edit.append(button('Enviar a papelera',async()=>{if(!await ask('Enviar a papelera','Puedes restaurar el ejemplar desde Mis cartas.','Enviar a papelera'))return;await api('/specimen/'+c.id+'/trash',{});await refresh();navigate('cards')},'danger-text'));if(entering)window.scrollTo(0,0)
}
function gradeSummary(c){const box=el('section',undefined,'grade-summary');box.append(el('h2','Pregraduación propuesta'));const value=el('strong','Analizando…','grade-summary-value');box.append(value,el('p','Rango por centrado · no certificado','muted'),button('Ver mediciones e inspección',()=>{const detail=$('pregrade-detail');if(detail){detail.open=true;detail.scrollIntoView({block:'start'});detail.querySelector('summary').focus()}},'secondary'));gradeRequest(c.id).then(r=>{if(value.isConnected){value.textContent=gradeText(r);if(!r.potential)value.classList.add('grade-summary-unavailable')}}).catch(()=>{if(value.isConnected)value.textContent='No disponible'});return box}
function gradingPanel(c,notes){
  const wrapper=panel('grade-inspection'),box=el('details');box.id='pregrade-detail';wrapper.append(box);box.append(el('summary','Mediciones de centrado e inspección física'),el('p','Medición local del centrado y alertas de borde visible. El resultado no es una calificación certificada ni una autenticación.','muted'));
  const auto=el('section',undefined,'price-status');auto.setAttribute('role','status');auto.append(el('p','Analizando los escaneos…','muted'));box.append(auto);
  gradeRequest(c.id).then(r=>{if(!auto.isConnected)return;auto.replaceChildren();auto.append(el('strong',r.potential?'Rango potencial por centrado: '+r.potential+'/10':'Centrado parcial o no concluyente'),el('p',r.potential?'Solo es un rango condicional si la carta está íntegra y los recortes representan los bordes reales.':'Se omite una cifra de grado cuando faltan caras o los límites impresos no son fiables.','muted'));const cards=el('div',undefined,'market-grid');for(const [key,label] of [['front','Frente'],['back','Reverso']]){const s=r[key],card=el('section',undefined,'market-card');card.append(el('h3',label));if(!s)card.append(el('p','Sin escaneo','muted'));else{card.append(el('p','Resolución: '+s.resolution.join(' × ')+' px','muted'));if(s.centering){const ratio=v=>Number(v).toFixed(1)+' / '+(100-v).toFixed(1);card.append(el('p','Horizontal: '+ratio(s.centering.horizontal)),el('p','Vertical: '+ratio(s.centering.vertical)))}else card.append(el('p','Centrado no medible','muted'));if(s.border_light_pixels!=null)card.append(el('p',s.border_light_pixels?'Puntos claros detectados en borde azul; verificar físicamente.':'Sin puntos claros detectados en la zona examinada.','muted'));for(const warning of s.warnings||[])card.append(el('p',warning,'muted'))}cards.append(card)}auto.append(cards,el('p',r.notice,'muted'));if(r.potential)auto.append(button('Añadir propuesta a notas',()=>{const text='Pregraduación propuesta por centrado (condicional): '+r.potential+'/10. No certificada; superficie y autenticidad pendientes de revisión.';if(notes.value.length+text.length+1>4000)throw Error('No hay espacio suficiente en notas.');notes.value+=(notes.value?'\n':'')+text;notice('Propuesta añadida. Guarda los datos para conservarla.')},'secondary'))}).catch(()=>{if(auto.isConnected)auto.replaceChildren(el('p','No se pudo analizar este escaneo. Usa la revisión manual.','reason'))});
  box.append(el('h3','Completar inspección física'),el('p','Evalúa ambas caras antes de enviar una carta a certificar.','muted'));
  const disclosure=el('details');disclosure.append(el('summary','Ampliar escaneos para inspeccionar'));const zoom=el('div',undefined,'grading-zoom');disclosure.append(zoom);box.append(disclosure);
  disclosure.ontoggle=()=>{if(!disclosure.open||zoom.childElementCount)return;for(const side of ['front','back']){if(side==='back'&&!c.back)continue;const figure=el('figure'),image=img('/api/specimen/'+c.id+'/'+side,side==='front'?'Frente ampliado':'Reverso ampliado'),caption=el('figcaption','Cargando resolución…');image.onload=()=>caption.textContent=(side==='front'?'Frente':'Reverso')+' · '+image.naturalWidth+' × '+image.naturalHeight+' px';figure.append(image,caption);zoom.append(figure)}};
  if(!c.back)box.append(el('p','No hay escaneo del reverso. Necesitas revisar físicamente esa cara.','reason'));
  const choices=[['','Sin revisar'],['0','Sin defectos visibles'],['1','Desgaste leve'],['2','Desgaste evidente'],['3','Daño importante']];
  const criteria=[['Centrado','Compara los bordes izquierdo/derecho y superior/inferior; omite si el diseño no permite medirlos.'],['Esquinas','Busca esquinas dobladas, blancas o redondeadas.'],['Bordes','Busca puntos blancos, astillas o desgaste.'],['Superficie','Busca rayones, manchas, abolladuras, pliegues y pérdida de brillo con luz oblicua.']];
  const grid=el('div',undefined,'form-grid'),inputs=[];for(const [label,hint] of criteria){const s=select(choices,'');inputs.push(s);grid.append(add(el('div'),field(label,s),el('p',hint,'muted')))}box.append(grid);
  const inspected=checkbox('Revisé físicamente ambas caras con luz adecuada');box.append(inspected.label);
  const result=el('div',undefined,'price-status');result.setAttribute('role','status');box.append(result);
  let summary='';const copy=button('Añadir evaluación a notas',()=>{if(!summary)return;const updated=(notes.value?'\n':'')+summary;if(notes.value.length+updated.length>4000){notice('No hay espacio suficiente en las notas.',true);return}notes.value+=updated;notes.focus();notice('Evaluación añadida a las notas. Guarda los datos para conservarla.')},'secondary');box.append(copy);
  function evaluate(){result.replaceChildren();summary='';copy.disabled=true;if(inputs.some(s=>s.value==='')||!inspected.input.checked){result.append(el('strong','Evaluación pendiente'),el('p','Completa los cuatro criterios y confirma la inspección física antes de estimar un rango. Un escaneo solo no permite descartar microdaños.','muted'));return}const values=inputs.map(s=>Number(s.value)),worst=Math.max(...values),range=['8–10','6–9','4–7','1–4'][worst],advice=['Buena candidata para una revisión profesional; verifica microdaños y centrado con precisión.','Podría ser candidata si su valor justifica la certificación; revisa los defectos leves.','Prioriza conservación y verifica los defectos antes de pagar por certificar.','No priorizar certificación por condición; conserva y revisa la autenticidad por separado.'][worst];summary='Pregradación orientativa (no certificada): '+range+'/10. '+criteria.map(([label],i)=>label+': '+choices[values[i]+1][1]).join('; ')+'. '+advice;result.append(el('strong','Rango orientativo: '+range+'/10'),el('p',advice,'muted'),el('p','Estimación conservadora de la inspección declarada, no una garantía ni un precio de carta graduada.','muted'));copy.disabled=false}
  for(const s of inputs)s.onchange=evaluate;inspected.input.onchange=evaluate;evaluate();
}
function expansionsView(){
  heading('Expansiones','Elige una expansión para consultar sus cartas guardadas.',button('Ver carpetas en Finder',()=>api('/reveal/expansions',{}),'secondary'));
  const by=expansionGroups(state.cards);const toolbar=el('div',undefined,'expansion-toolbar');const search=textInput('Nombre de expansión',expansionQuery);const summary=el('p',undefined,'expansion-result-count');summary.setAttribute('role','status');toolbar.append(field('Buscar expansión',search),summary);view.append(toolbar);
  const grid=el('div',undefined,'expansion-grid');view.append(grid);
  const normalize=value=>value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().trim();
  function draw(){grid.replaceChildren();const matches=[...by].filter(([,group])=>normalize(group.name).includes(normalize(search.value)));const identified=matches.filter(([id])=>id!=='pending').length;const total=matches.reduce((n,[,g])=>n+g.items.length,0);summary.textContent=number(identified)+' '+(identified===1?'expansión':'expansiones')+' · '+number(total)+' '+(total===1?'carta':'cartas')+(matches.some(([id])=>id==='pending')?' · Incluye sin identificar':'');
    for(const [id,group] of matches){
      const tile=el('article',undefined,'expansion-tile'),title=el('h2',group.name);title.title=group.name;const count=el('div',undefined,'expansion-count');count.append(el('strong',number(group.items.length)),el('span',group.items.length===1?'carta':'cartas'));
      const open=button('Ver expansión',()=>showCollection('',id),'secondary expansion-open');open.setAttribute('aria-label','Ver expansión: '+group.name);const mark=expansionWatermark(group.items[0]?.print);if(mark)tile.append(mark);tile.append(title,count,open);grid.append(tile)
    }
    if(!matches.length)empty(grid,by.size?'No hay expansiones que coincidan':'Sin expansiones',by.size?'Prueba con otro nombre.':'Guarda cartas de una importación para ver aquí sus expansiones.',by.size?button('Limpiar búsqueda',()=>{search.value='';expansionQuery='';draw();search.focus()},'secondary'):button('Importar cartas',()=>navigate('import')));
  }search.oninput=()=>{expansionQuery=search.value;draw()};draw();
}
function excelButton(expansion=null,refreshPrices=true){
  const b=button(refreshPrices?'Actualizar y exportar Excel':'Excel con precios guardados',async()=>{
    if(busy)return;
    await api('/export/excel',{refresh:refreshPrices,expansion});await refresh();render()
  },refreshPrices?'':'secondary');
  b.disabled=busy||!state.cards.length;return b
}
async function valuationView(version){
  const update=button(busy&&state.job?.kind==='prices'?'Consultando ambos mercados…':'Actualizar precios de ambos mercados',async()=>{await api('/valuation/refresh?force=true',{});await refresh();render()});update.disabled=busy;
  heading('Valoración','Compara TCGPlayer y Cardmarket sin cambiar de pantalla.',update);
  const loading=el('p','Consultando caché local…','loading');view.append(loading);const report=await api('/valuation?both=true');if(version!==renderVersion)return;loading.remove();
  const comparison=el('div',undefined,'valuation-comparison');view.append(comparison);
  for(const [m,label] of Object.entries(markets)){const data=report.market_totals?.[m]||{},currency=m==='tcgplayer'?'USD':'EUR',display=totalDisplay(data);const box=el('section',undefined,'panel market-overview');box.append(el('h2',label),el('strong',display.primary,'market-amount'));if(display.secondary)box.append(el('p',display.secondary,'market-original'));box.append(el('p','Estimación parcial · '+number(data.count)+' / '+number(report.rows.length)+' cartas','muted'),el('p','Con acabado confirmado: '+(data.priced_mxn!=null?money(data.priced_mxn,'MXN')+' · ':'')+money(data.priced_total,currency)+' · '+number(data.priced_count)+' cartas','muted'),el('p',number(data.available_count)+' con cotización · '+number((data.available_count||0)-(data.count||0))+' por confirmar · '+number(report.rows.length-(data.available_count||0))+' sin cotización','muted'),el('p',number(data.reference_count)+' referencias únicas sin confirmar · '+number(data.stale)+' anteriores','muted'));comparison.append(box)}
  const options=panel();options.append(el('h2','Actualización de precios'),el('p','Se consultan ambos mercados en una sola operación para cada impresión distinta. Los valores no se suman entre sí. El idioma y condición del listing no están garantizados.','muted'),el('p','Valor personal separado: '+money(report.manual_mxn,'MXN')+'. La actualización inteligente reutiliza cotizaciones consultadas hace menos de 24 horas.','muted'));
  const smart=button('Actualizar solo pendientes y vencidos',async()=>{await api('/valuation/refresh',{});await refresh();render()},'secondary');smart.disabled=busy;options.append(smart);
  const timeLabel=v=>v?new Date(v).toLocaleString('es-MX'):'Nunca';
  options.append(el('p','Última consulta con referencias: '+timeLabel(report.last_consulted)+' · Último intento: '+timeLabel(report.last_attempt),'muted'));
  if(state.job?.kind==='prices'){const j=state.job;const status=el('div',undefined,'price-status');status.setAttribute('role','status');status.append(el('strong',j.status==='running'?'Consultando TCGdex':j.stage||'Consulta terminada'),el('p',j.message||number(j.done)+' de '+number(j.total)+' impresiones consultadas',j.status==='partial'?'reason':'muted'));options.append(status)}
  const fx=panel();fx.append(el('h2','Tipo de cambio automático'),el('p','Referencia diaria BCE vía Frankfurter. Se consulta al abrir y cada 24 horas; fines de semana se conserva el último día hábil. No es una cotización bancaria en tiempo real.','muted'),button('Actualizar tipo de cambio ahora',()=>syncFx(true),'secondary'));const rates=el('div',undefined,'form-grid');for(const currency of ['USD','EUR']){const row=el('div',undefined,'stack'),rate=el('input'),date=el('input');rate.type='number';rate.min='0.000001';rate.step='any';rate.value=report.fx[currency]?.rate||'';date.type='date';date.value=report.fx[currency]?.effective||localDay();row.append(el('p',report.fx[currency]?'Fuente: '+report.fx[currency].source+' · '+report.fx[currency].effective:'Sin referencia disponible','muted'),field('MXN por 1 '+currency,rate),field('Fecha de referencia',date),button('Guardar '+currency,async()=>{await api('/valuation/fx',{currency,rate:rate.value,effective:date.value});await refresh();render()},'secondary'));rates.append(row)}fx.append(rates);
  const exports=panel();exports.append(el('h2','Exportar colección'),el('p','Todos los formatos incluyen ambos mercados separados. Excel incluye fotos propias y resumen por expansión. Actualizar y exportar consulta primero todos los precios; si hay fallos, identifica las referencias anteriores.','muted'));const actions=el('div',undefined,'row');actions.append(excelButton(),excelButton(null,false));for(const kind of ['csv','zip']){const b=button(kind.toUpperCase(),async()=>{const r=await api('/export',{kind,market:'both'});notice('Exportación creada: '+r.name)},'secondary');b.disabled=busy;actions.append(b)}actions.append(button('Abrir exportaciones en Finder',()=>api('/reveal/exports',{}),'text-button'));exports.append(actions);
  const listing=panel();listing.append(el('h2','Detalle por ejemplar'));const table=el('table',undefined,'price-table'),head=el('thead'),tr=el('tr');for(const title of ['Carta','Acabado','TCGPlayer · USD','Cardmarket · EUR']){const h=el('th',title);h.scope='col';tr.append(h)}head.append(tr);table.append(head);const body=el('tbody');table.append(body);const page=el('div',undefined,'pagination');listing.append(table,page);
  function priceCell(p){const td=el('td'),ref=priceRef(p),display=priceDisplay(p);td.append(el('strong',display.primary));if(display.secondary)td.append(el('small',display.secondary,'muted'));if(p.catalog_reference)td.append(el('small','Referencia única: '+finishLabel(ref),'muted'));else if(display.isRange)td.append(el('small','Acabados alternativos · no sumados','muted'));td.append(el('small',priceStates[p.status]||p.status,'muted'));if(ref?.stale||(!ref&&p.available_quotes?.some(q=>q.stale)))td.append(tag('Anterior','warn'));if(p.price_error)td.append(el('small',p.price_error,'reason'));return td}
  function draw(){body.replaceChildren();page.replaceChildren();for(const r of report.rows.slice(valuationPage*50,valuationPage*50+50)){const row=el('tr');row.append(add(el('td'),button(r.print?.name||'Sin identificar',()=>showSpecimen(state.cards.find(c=>c.id===r.id)),'text-button'),el('small',r.print?.expansion_name||'Pendiente','muted')),el('td',variants[r.variant]||r.variant),priceCell(r.prices.tcgplayer),priceCell(r.prices.cardmarket));body.append(row)}const prev=button('Anterior',()=>{valuationPage--;draw()},'secondary'),next=button('Siguiente',()=>{valuationPage++;draw()},'secondary');prev.disabled=valuationPage===0;next.disabled=(valuationPage+1)*50>=report.rows.length;page.append(prev,el('span','Página '+(valuationPage+1)),next)}draw();
}
function settingsView(){
  heading('Configuración','Colección, catálogo y respaldos locales.');
  const p=panel();p.append(el('h2','Mi colección'));
  if(state.collection){
    const name=el('input');name.type='text';name.value=state.collection;name.maxLength=255;name.disabled=busy;
    const path=el('p',state.collection_path,'collection-path muted');
    p.append(field('Nombre de la colección',name),el('p','Ubicación actual','muted'),path);
    async function relocate(move){
      if(!name.value.trim())throw Error('Escribe el nombre de tu colección.');
      const result=await api('/collection/relocate',{name:name.value,move});
      if(result.changed){await refresh();render();notice('Colección '+(move?'movida':'renombrada')+' correctamente.');}
    }
    const rename=button('Guardar nombre',()=>relocate(false));rename.disabled=busy;
    const move=button('Mover a otra carpeta',()=>relocate(true),'secondary');move.disabled=busy;
    p.append(add(el('div',undefined,'collection-actions'),rename,move,button('Ver en Finder',()=>api('/reveal/collection',{}),'text-button')),
      el('p','El nombre cambia también en Finder. Al moverla, selecciona la carpeta de destino; tus cartas y registros se trasladan juntos.','muted'));
  }else p.append(el('p','Sin colección activa','muted'));
  p.append(button(state.collection?'Abrir otra colección':'Elegir carpeta de colección',chooseCollection,'secondary'));
  const engine=panel();engine.append(el('h2','Reconocimiento local'),el('p',number(state.catalog_count)+' impresiones físicas e idiomas en catálogo; '+number(state.reference_count)+' referencias visuales. '+(state.recognition?'Lectura de códigos y texto disponible. Las imágenes de referencia ayudan en casos ambiguos.':'Motor OCR no disponible; clasificación manual.')),tag('Sin suscripción','good'),button('Ver colección en Finder',()=>api('/reveal/collection',{}),'text-button'));
  const backup=panel();backup.append(el('h2','Respaldos'),el('p','Se guardan en 05_Respaldos e incluyen base de datos, escaneos y staging. No se copian los PDFs externos.'));
  const diagnostics=panel();diagnostics.append(el('h2','Integridad de la colección'),el('p','Comprueba las huellas de las caras guardadas y la coherencia de la base. No cambia ni elimina archivos.','muted'));const verify=button('Verificar colección',async()=>{await api('/audit',{});await refresh()},'secondary');verify.disabled=busy||!state.collection;diagnostics.append(verify);
  if(state.job?.kind==='audit'&&state.job.audit){const result=state.job.audit;diagnostics.append(el('p',number(result.checked)+' imágenes comprobadas · '+number(result.errors.length)+' incidencias',result.errors.length?'reason':'muted'));if(result.errors.length){const list=el('ul');for(const issue of result.errors.slice(0,20))list.append(el('li',issue.kind==='image'?'Imagen '+(issue.side==='front'?'frontal':'posterior')+' del ejemplar '+issue.id:'Operación o base pendiente de revisar'));diagnostics.append(list,el('p','No se han reparado ni eliminado los archivos. Conserva el respaldo y revisa las incidencias.','muted'))}}
  const create=button('Crear respaldo',async()=>{notice('Creando respaldo…');const r=await api('/backup',{});notice('Respaldo verificado: '+r.name)});create.disabled=busy||!state.collection;
  backup.append(create,button('Restaurar en carpeta vacía',async()=>{if(!await ask('Restaurar colección','Selecciona el ZIP y después una carpeta nueva y vacía. No se sobrescribirá ninguna colección.','Continuar'))return;const r=await api('/restore-backup',{});if(r.restored){gradeRequests.clear();clearGradeViews();await refresh();navigate('home');notice('Colección restaurada.')}},'secondary'));
}
function ask(title,description,accept='Confirmar'){return new Promise(resolve=>{
  const previous=document.activeElement;const dialog=el('dialog');const h=el('h2',title);h.id='confirm-heading';dialog.setAttribute('aria-labelledby',h.id);
  const body=el('p',description);body.id='confirm-description';dialog.setAttribute('aria-describedby',body.id);
  const actions=el('div',undefined,'dialog-actions');const no=button('Cancelar',()=>dialog.close('no'),'secondary'),yes=button(accept,()=>dialog.close('yes'));actions.append(no,yes);dialog.append(h,body,actions);document.body.append(dialog);
  dialog.addEventListener('close',()=>{const accepted=dialog.returnValue==='yes';dialog.remove();resolve(accepted);setTimeout(()=>{if(previous?.isConnected)previous.focus({preventScroll:true})},0)},{once:true});
  dialog.showModal();no.focus()
})}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>{if(b.dataset.view==='review'){activeBatch=null;activeFront=null;activePlan=null}if(b.dataset.view==='cards'){showCollection();return}navigate(b.dataset.view)});
$('choose-collection').onclick=async()=>{try{await chooseCollection()}catch(e){notice(e.message,true)}};
let fxSyncing=false;
async function syncFx(force=false){if(fxSyncing||busy||!state.collection)return;fxSyncing=true;try{const r=await api('/valuation/fx/refresh?force='+force,{});if(r.updated){await refresh();if(!activeSpecimen&&!['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName)&&screen!=='review')render()}if(force)notice(r.error||'Tipos de cambio consultados.',Boolean(r.error))}catch(e){if(force)notice(e.message,true)}finally{fxSyncing=false}}
(async()=>{try{await refresh();render();syncFx()}catch(e){notice(e.message,true)}})();
setInterval(()=>syncFx(),3600000);
setInterval(()=>{if(busy&&!polling)pollProgress().catch(e=>notice(e.message,true))},1200);
