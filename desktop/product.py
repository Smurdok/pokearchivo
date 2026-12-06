"""Private desktop shell; no external services or arbitrary file API."""
import argparse, secrets, socket, sys, threading, time, logging, platform, subprocess
from pathlib import Path
import uvicorn
from backend.api.product import create_app
from backend.application.workspace import Workspace
from backend.adapters.catalog.snapshot import load_snapshot
from backend.adapters.recognition.visual import VisualEncoder
from backend.adapters.recognition.vision import VisionOCR
from backend.application.recognition import LocalRecognitionEngine


def load_resources(path,vision,tessdata=None):
    catalog=path/'tcgdex-catalog-v3.json'
    if not catalog.exists(): catalog=path/'tcgdex-catalog-v2.json'
    try: version,prints=load_snapshot(catalog)
    except (OSError,ValueError): return [],None
    try: ocr=VisionOCR(vision)
    except (OSError,ValueError): ocr=None
    if tessdata is not None and tessdata.is_dir():
        from backend.adapters.recognition.tesseract import FallbackOCR, TesseractOCR
        try: ocr=FallbackOCR(ocr,TesseractOCR(tessdata))
        except (OSError, ValueError, ImportError, RuntimeError):
            logging.getLogger('pokearchivo').exception('OCR alternativo no disponible')
    if ocr is None: return prints,None
    try:
        index=path/'visual-index-v4.npz'
        if not index.exists(): index=path/'visual-index-v3.npz'
        if not index.exists(): index=path/'visual-index-expanded.npz'
        if not index.exists(): index=path/'visual-index-30th.npz'
        if not index.is_file(): raise ValueError('Índice visual opcional no instalado')
        encoder=VisualEncoder(path/'dinov2s-ft-v1.onnx')
        engine=LocalRecognitionEngine(prints,version,encoder,index,ocr)
    except (OSError,ValueError,RuntimeError):
        # The local catalog and printed OCR remain useful even without
        # a visual model/index; missing images must not disable recognition.
        engine=LocalRecognitionEngine(prints,version,None,None,ocr)
    return prints,engine


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--resources',type=Path); parser.add_argument('--collection',type=Path); parser.add_argument('--self-test',action='store_true'); parser.add_argument('--prepare-resources',action='store_true'); parser.add_argument('--check-resources',action='store_true'); parser.add_argument('--visual-model',action='store_true'); parser.add_argument('--ui-smoke',action='store_true',help=argparse.SUPPRESS); args=parser.parse_args()
    root=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1])); assets=root/'frontend'
    if getattr(sys,'frozen',False):
        adjacent=Path(sys.executable).resolve().parents[3]/'PokeArchivo-resources'
        default_resources=adjacent  # No fallback to another installation's resources.
    else: default_resources=root/'build/PokeArchivo-resources'
    resources=args.resources or default_resources
    from backend.application.public_resources import prepare,status
    if args.prepare_resources:
        try: prepare(resources,visual_model=args.visual_model)
        except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError) as e:
            print(f'No se pudieron preparar los recursos: {e}',file=sys.stderr); raise SystemExit(1)
        return
    checked=status(resources)
    if args.check_resources:
        for name,ok in checked.items(): print(f'{name}: {"OK" if ok else "Falta o no coincide"}')
        raise SystemExit(0 if all(checked.values()) else 1)
    if getattr(sys,'frozen',False) and not all(checked.values()) and not args.self_test and not args.ui_smoke:
        from AppKit import NSApplication, NSAlert, NSWorkspace, NSAlertFirstButtonReturn
        from Foundation import NSURL
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        alert=NSAlert.alloc().init()
        alert.setMessageText_('Configura los recursos de PokéArchivo')
        alert.setInformativeText_('Primera apertura: prepara el catálogo público y, si usas Intel, los datos OCR. No se envían cartas ni se modifica ninguna colección. Después vuelve a abrir la app.')
        alert.addButtonWithTitle_('Preparar recursos'); alert.addButtonWithTitle_('Salir')
        if alert.runModal()==NSAlertFirstButtonReturn:
            command=Path(sys.executable).resolve().parents[3]/'Preparar_recursos.command'
            if command.is_file(): NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(command)))
        return
    probe='pdf-probe-intel' if platform.machine()=='x86_64' else 'pdf-probe'
    vision=root/'vision_probe' if getattr(sys,'frozen',False) else root/'build'/probe/'vision_probe'
    prints,engine=load_resources(resources,vision,resources/'tessdata-intel'); workspace=Workspace(prints,engine)
    if args.collection: workspace.select(args.collection)
    if args.self_test:
        import openpyxl, tempfile
        from PIL import Image, ImageDraw, ImageFont
        from backend.adapters.recognition.tesseract import FallbackOCR
        assert assets.joinpath('index.html').is_file() and engine is not None
        with tempfile.TemporaryDirectory(prefix='poke-ocr-selftest-') as folder:
            sample=Path(folder)/'ocr.png'
            image=Image.new('RGB',(800,1120),'white')
            draw=ImageDraw.Draw(image); font=ImageFont.load_default(size=45)
            draw.text((50,70),'Pikachu',font=font,fill='black')
            draw.text((50,1000),'OBF EN 144/197',font=font,fill='black')
            image.save(sample)
            def check_ocr(reader):
                raw=reader.read_regions(sample)
                assert 'pikachu' in ' '.join(raw['header']).lower(), 'OCR header check failed'
                assert '144/197' in ''.join(raw['footer']+raw['footer_detail']).replace(' ',''), 'OCR identifier check failed'
            check_ocr(engine.ocr)
            fallback=isinstance(engine.ocr,FallbackOCR)
            if platform.machine()=='x86_64' and getattr(sys,'frozen',False):
                assert fallback, 'Intel OCR fallback missing'
            if fallback: check_ocr(FallbackOCR(None,engine.ocr.fallback))
        print(f'catalog={len(prints)} recognition=True references={len(engine.keys)} xlsx={openpyxl.__version__} ocr=OK fallback={fallback}'); workspace.close(); return
    from AppKit import NSApplication, NSWindow, NSMakeRect, NSBackingStoreBuffered, NSOpenPanel, NSModalResponseOK, NSWorkspace, NSPasteboardTypeFileURL, NSPasteboardURLReadingFileURLsOnlyKey, NSDragOperationCopy, NSDragOperationNone
    from Foundation import NSURL, NSURLRequest, NSObject, NSUserDefaults
    from WebKit import WKWebView, WKWebViewConfiguration, WKWebsiteDataStore
    from PyObjCTools.AppHelper import callAfter,callLater
    logger=logging.getLogger('pokearchivo'); logger.setLevel(logging.INFO)
    defaults=NSUserDefaults.standardUserDefaults()
    if not args.ui_smoke:
        try:
            from logging.handlers import RotatingFileHandler
            folder=Path.home()/'Library/Logs/PokeArchivo'; folder.mkdir(parents=True,exist_ok=True)
            handler=RotatingFileHandler(folder/'app.log',maxBytes=256_000,backupCount=2,encoding='utf-8'); handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s')); logger.addHandler(handler)
        except OSError: pass
        if not workspace.inventory:
            previous=defaults.stringForKey_('PokeArchivoLastCollection')
            if previous and (Path(previous)/'inventory.sqlite3').is_file():
                try: workspace.select(Path(previous))
                except (OSError,ValueError,RuntimeError): logger.warning('No se pudo reabrir la colección reciente')
    def remember(path):
        if not args.ui_smoke: defaults.setObject_forKey_(str(path),'PokeArchivoLastCollection')
    if workspace.inventory: remember(workspace.inventory.root)
    logger.info('Inicio de aplicación; colección disponible=%s',bool(workspace.inventory))
    def picker(directory):
        result=[]; done=threading.Event()
        def show():
            try:
                panel=NSOpenPanel.openPanel(); panel.setCanChooseDirectories_(directory); panel.setCanChooseFiles_(not directory); panel.setAllowsMultipleSelection_(not directory); panel.setCanCreateDirectories_(directory)
                if panel.runModal()==NSModalResponseOK: result.extend(Path(u.path()) for u in panel.URLs())
            finally: done.set()
        callAfter(show); done.wait(); return result
    sock=socket.socket(); sock.bind(('127.0.0.1',0)); host=f'127.0.0.1:{sock.getsockname()[1]}'; token=secrets.token_urlsafe(32)
    selected=[]
    def reveal(path): callAfter(lambda:NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_isDirectory_(str(path),True)))
    from backend.application.expansion_logos import ExpansionLogos
    logos=ExpansionLogos(prints,Path.home()/'Library/Caches/PokeArchivo/expansion-logos')
    api=create_app(workspace,host,assets,picker,token,selected=selected,reveal=reveal,on_collection=remember,logos=logos)
    server=uvicorn.Server(uvicorn.Config(api,log_level='warning',lifespan='off',ws='none',access_log=False)); thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True); thread.start()
    try:
        for _ in range(100):
            if server.started: break
            time.sleep(.05)
        if not server.started: raise RuntimeError('Servidor local no disponible')
        class Delegate(NSObject):
            def applicationShouldTerminateAfterLastWindowClosed_(self,application): return True
            def applicationWillTerminate_(self,notification): logger.info('Cierre de aplicación solicitado por macOS')
        app=NSApplication.sharedApplication(); delegate=Delegate.alloc().init(); app.setDelegate_(delegate); app.setActivationPolicy_(0)
        rect=NSMakeRect(0,0,1180,780); window=NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(rect,15,NSBackingStoreBuffered,False)
        class CardWebView(WKWebView):
            def draggingEntered_(self,sender):
                return NSDragOperationCopy if workspace.inventory and not (workspace.worker and workspace.worker.is_alive()) else NSDragOperationNone
            def performDragOperation_(self,sender):
                urls=sender.draggingPasteboard().readObjectsForClasses_options_([NSURL],{NSPasteboardURLReadingFileURLsOnlyKey:True}) or []
                paths=[Path(u.path()) for u in urls if u.isFileURL() and u.path()]
                if not workspace.inventory or (workspace.worker and workspace.worker.is_alive()) or not paths or len(paths)>1000: return False
                if any(not p.is_file() or p.suffix.lower() not in {'.pdf','.png','.jpg','.jpeg','.tif','.tiff'} for p in paths): return False
                if any(p.suffix.lower()=='.pdf' for p in paths) and len(paths)!=1: return False
                selected[:]=paths
                self.evaluateJavaScript_completionHandler_('refresh().then(()=>navigate("import"))',None)
                return True
        config=WKWebViewConfiguration.alloc().init(); config.setWebsiteDataStore_(WKWebsiteDataStore.nonPersistentDataStore())
        web=CardWebView.alloc().initWithFrame_configuration_(rect,config); web.registerForDraggedTypes_([NSPasteboardTypeFileURL]); web.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(f'http://{host}/launch/{token}')))
        window.setContentView_(web); window.setTitle_('PokéArchivo'); window.center(); window.makeKeyAndOrderFront_(None); app.activateIgnoringOtherApps_(True)
        if args.ui_smoke:
            # Explicit developer-only read-only test of the actual packaged WebView.
            attempts=[0]
            def check_ui():
                attempts[0]+=1
                def complete(result,error):
                    if result=='Configuración' and not error:
                        def verified(value,err):
                            print('UI_SMOKE_OK: WKWebView y diagnóstico visibles' if value and not err else 'UI_SMOKE_FAILED: diagnóstico no visible',flush=True)
                            workspace.close(); app.terminate_(None)
                        web.evaluateJavaScript_completionHandler_('Array.from(document.querySelectorAll("button")).some(b=>b.textContent==="Verificar colección")',verified)
                    elif result=='Inicio' and not error:
                        web.evaluateJavaScript_completionHandler_('document.querySelector("nav button[data-view=settings]").click()',None); callLater(.25,check_ui)
                    elif attempts[0]>=40:
                        print('UI_SMOKE_FAILED: ventana no lista',flush=True); workspace.close(); app.terminate_(None)
                    else: callLater(.25,check_ui)
                web.evaluateJavaScript_completionHandler_('document.querySelector("#title")?.textContent || ""',complete)
            callLater(.25,check_ui)
        app.run()
    finally:
        workspace.close(); server.should_exit=True; thread.join(timeout=5)
        logger.info('Proceso finalizado')

if __name__=='__main__': main()
