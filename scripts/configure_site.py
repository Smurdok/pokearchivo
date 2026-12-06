"""Set confirmed GitHub repository links. No publication, network operation or invented URLs."""
import argparse,re
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument("repository",help="OWNER/REPOSITORY");p.add_argument("--downloads",action="store_true",help="Only after validating actual release");p.add_argument("--index",action="store_true",help="Only after approval of indexing");a=p.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+",a.repository): raise ValueError("Formato OWNER/REPOSITORY")
    base="https://github.com/"+a.repository
    # This is the verified public beta. Future release assets must be verified before changing it.
    release="v0.1.0-beta.1"
    for name in ("index.html","en.html"):
        path=Path(__file__).resolve().parents[1]/"site"/name
        s=path.read_text(encoding="utf-8")
        # Replace one dedicated marker; leave the draft compatibility limits intact.
        es=name=="index.html"
        links=f'<a class="button" href="{base}">{"Código fuente" if es else "Source code"}</a> '
        if a.downloads: links+=f'<a class="button" href="{base}/releases">{"Descargas beta" if es else "Beta downloads"}</a>'
        s=re.sub(r"<!-- GITHUB_LINKS_BEGIN -->.*?<!-- GITHUB_LINKS_END -->",f"<!-- GITHUB_LINKS_BEGIN -->{links}<!-- GITHUB_LINKS_END -->",s,flags=re.S)
        if a.downloads:
            changes = {
                "Existen paquetes de prueba privados. La descarga general se habilitará cuando se complete la validación y la revisión de distribución.": "Descarga la beta para tu arquitectura o compila tu propia versión desde GitHub. Cada instalación prepara sus propios recursos públicos.",
                "La beta aún no está abierta al público.</strong> Esta página es un borrador local, sin enlaces de descarga públicos.": "Beta de prueba.</strong> Extrae el ZIP y ejecuta Preparar_recursos.command para descargar los recursos independientes. Consulta los requisitos y limitaciones antes de instalar.",
                "Borrador local · No publicado.": "Beta · Consulta el estado de cada arquitectura.",
                "Private test packages exist. General downloads will open after validation and distribution review.": "Download the beta for your architecture or build your own version from GitHub. Every installation prepares its own public resources.",
                "The beta is not yet open to the public.</strong> This is a local draft without public download links.": "Test beta.</strong> Extract the ZIP and run Preparar_recursos.command to download independent resources. Check the requirements and limitations before installing.",
                "Local draft · Not published.": "Beta · Check each architecture's status.",
                "Compilación Intel disponible para validadores privados.": "Compilación Intel disponible como beta pública.",
                "Kit técnico privado para Neo. Se validará primero la compatibilidad de la versión ARM64.": "La versión ARM64 es candidata para Neo; aún requiere prueba física.",
                "Este borrador no incluye formularios": "Este sitio no incluye formularios",
                "antes de una beta pública sigue pendiente": "sigue pendiente",
                "Intel build available for private testing.": "Intel build available as a public beta.",
                "Private technical kit for Neo. The ARM64 version is subject to device testing.": "The ARM64 version is a candidate for Neo, pending physical device testing.",
                "This draft contains no forms": "This site contains no forms",
                "before public beta remains pending": "remains pending",
            }
            for old,new in changes.items(): s=s.replace(old,new)
            # Explicit links to the two uploaded ZIP assets; Neo reuses only the ARM64 candidate.
            s=re.sub(r'<a class="button" data-asset="[^\"]+" href="[^\"]+">[^<]+</a>', '', s)
            def add_download(match):
                card=match.group(0)
                arch="x86_64" if '<span class="chip">x86_64</span>' in card else "arm64"
                neo="MacBook Neo" in card
                label=("Probar beta ARM64" if neo else "Descargar ZIP") if es else ("Try ARM64 beta" if neo else "Download ZIP")
                asset=f"PokeArchivo-{release}-macos-{arch}.zip"
                return card.replace('</article>', f'<a class="button" data-asset="{arch}" href="{base}/releases/download/{release}/{asset}">{label}</a></article>')
            s=re.sub(r'<article class="package">.*?</article>', add_download, s, flags=re.S)
        if a.index: s=s.replace('content="noindex, nofollow"','content="index, follow"')
        path.write_text(s,encoding="utf-8")
    print("SITE_CONFIGURED — revisa los textos de estado antes de publicar")

if __name__=="__main__": main()
