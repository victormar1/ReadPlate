"""Static public pages. Keep the offline Web application independent from this layer."""

import base64
import hashlib
import json
import struct
from html import escape
from pathlib import Path

from readplate import __version__

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://readplate.pubmatcher.fr"
REPO = "https://github.com/victormar1/ReadPlate"
DOCS = REPO + "/blob/main/docs"
GUIDES = {"en": "/guide/", "fr": "/fr/"}
PAGES = {
    "/": (
        "ReadPlate – BAM and CRAM viewer for publication figures",
        "View local BAM or CRAM alignments by haplotype. Check which reads sampling leaves out and export vector PDF or SVG figures in your browser, even offline.",
    ),
    "/demo.html": (
        "ReadPlate demo – Explore five synthetic read pileups",
        "Explore five synthetic alignment examples. Compare sampled and full read pileups, inspect deletion boundaries and assemble a figure without opening a BAM.",
    ),
    "/guide/": (
        "How to turn BAM or CRAM reads into a figure | ReadPlate",
        "Make a haplotype pileup from an indexed BAM or CRAM, check a 64 bp deletion against all eligible reads and export an editable figure without uploading files.",
    ),
    "/fr/": (
        "Visualiser un BAM ou un CRAM et créer une figure | ReadPlate",
        "Tracez les lectures par haplotype dans votre navigateur, vérifiez une délétion sur un exemple et exportez une figure PDF ou SVG sans envoyer vos fichiers.",
    ),
}
ICON = (ROOT / "studio" / "brand.svg").read_bytes()
FIGURE = (ROOT / "examples" / "del64" / "figure.png").read_bytes()
# Fail closed if a local render has replaced the public synthetic example.
if hashlib.sha256(FIGURE).hexdigest() != "74cf5854d86c3db218cfe63b95705a80d1b100f85febb05dc49d19f5e5cd2b01":
    raise ValueError("Review the synthetic example before changing the public figure")
WIDTH, HEIGHT = struct.unpack(">II", FIGURE[16:24])
ALT = {
    "en": "Synthetic pileup with a 64 bp deletion. Blue HP1 reads show gaps with different endpoints. Orange HP2 reads span the interval.",
    "fr": "Alignements synthétiques autour d’une délétion de 64 pb. Les interruptions des lectures bleues HP1 ont des bornes différentes. Les lectures orange HP2 couvrent l’intervalle.",
}


def metadata(path: str) -> str:
    """Only guides are translations. Give the app and the demo their own canonical URLs."""
    title, summary = PAGES[path]
    guide = path in GUIDES.values()
    lang = "fr" if path == GUIDES["fr"] else "en"
    url = ORIGIN + path
    kind = "TechArticle" if guide else "WebApplication" if path == "/" else "WebPage"
    page = {
        "@type": kind,
        "url": url,
        "name": title if path != "/" else "ReadPlate Web",
        "description": summary,
        "image": ORIGIN + "/del64.png",
        "inLanguage": lang,
        "isPartOf": {"@id": ORIGIN + "/#website"},
    }
    if path == "/":
        page.update(
            applicationCategory="UtilitiesApplication",
            applicationSubCategory="Bioinformatics",
            operatingSystem="Cross-platform",
            browserRequirements="JavaScript, Web Workers and WebAssembly",
            softwareVersion=__version__,
            isAccessibleForFree=True,
            offers={"@type": "Offer", "price": "0", "priceCurrency": "EUR"},
            license="https://www.gnu.org/licenses/gpl-3.0.html",
            softwareHelp={"@type": "CreativeWork", "url": ORIGIN + GUIDES["en"]},
            author={
                "@type": "Person",
                "name": "Victor Marin",
                "sameAs": "https://orcid.org/0009-0000-7439-192X",
            },
        )
    if guide:
        page.update(
            headline=title, about={"@type": "WebApplication", "name": "ReadPlate Web", "url": ORIGIN + "/"}
        )
    site = {
        "@type": "WebSite",
        "@id": ORIGIN + "/#website",
        "url": ORIGIN + "/",
        "name": "ReadPlate",
        "image": ORIGIN + "/readplate.svg",
        "inLanguage": ["en", "fr"],
    }
    graph = json.dumps({"@context": "https://schema.org", "@graph": [site, page]}, ensure_ascii=False)
    title, summary = escape(title), escape(summary)
    # The app and demo load no subresources. Give the browser an inline icon.
    icon = "/readplate.svg" if guide else "data:image/svg+xml;base64," + base64.b64encode(ICON).decode()
    translations = ""
    if guide:
        translations = "\n".join(
            f'<link rel="alternate" hreflang="{code}" href="{ORIGIN}{href}">'
            for code, href in {**GUIDES, "x-default": GUIDES["en"]}.items()
        )
    return f"""<title>{title}</title>
<meta name="description" content="{summary}">
<meta name="robots" content="index,follow,max-image-preview:large">
<link rel="canonical" href="{url}">
{translations}
<meta property="og:site_name" content="ReadPlate">
<meta property="og:type" content="{"article" if guide else "website"}">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{summary}">
<meta property="og:image" content="{ORIGIN}/del64.png">
<meta property="og:image:width" content="{WIDTH}">
<meta property="og:image:height" content="{HEIGHT}">
<meta property="og:image:alt" content="{ALT[lang]}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:image:alt" content="{ALT[lang]}">
<link rel="icon" type="image/svg+xml" href="{icon}">
<script type="application/ld+json">{graph}</script>"""


def navigation(demo: bool = False) -> str:
    """Publish useful, readable context outside the dynamic workspace."""
    heading, text = (
        (
            "Five synthetic read pileups",
            "Compare the displayed rows with the full counts. The first example shows how four "
            "reads with a 57 bp deletion can disappear from a sample. To read a local BAM or "
            "CRAM, open ReadPlate Web in a separate tab.",
        )
        if demo
        else (
            "BAM and CRAM figures in your browser",
            "ReadPlate groups alignments by haplotype and counts every eligible read before "
            "sampling the rows. Inspect the omitted reads, then export a vector PDF or editable "
            "SVG. Your files stay on this device. For sensitive data, verify the offline copy first.",
        )
    )
    start = '<a href="/" target="_blank" rel="noopener noreferrer">Open ReadPlate Web ↗</a>' if demo else ""
    return f"""<section class="rp-help noprint" aria-label="About ReadPlate">
  <div><h2>{heading}</h2><p>{text}</p></div>
  <div>{start}
    <a target="_blank" rel="noopener noreferrer" href="/guide/">How to make a figure ↗</a>
    <a target="_blank" rel="noopener noreferrer" href="/fr/" lang="fr">Guide en français ↗</a>
    <a target="_blank" rel="noopener noreferrer" href="{DOCS}/browser.md#get-the-file">Verify the offline app ↗</a>
  </div>
</section>"""


HELP_STYLE = """<style>
.rp-help{border-top:1px solid #485155;display:flex;align-items:center;justify-content:space-between;
  flex-wrap:wrap;gap:14px 32px;padding:24px clamp(16px,4vw,60px);background:#121719;color:#b9c5cb;
  font:14px/1.55 'IBM Plex Sans',sans-serif}
.rp-help h2{color:#f2f6f7;font:600 22px/1.2 'Barlow Semi Condensed',sans-serif;margin:0 0 6px}
.rp-help p{max-width:76ch;margin:0}
.rp-help a{display:block;color:#c2fb50;text-decoration:none;padding:3px 0}
.rp-help a:hover{text-decoration:underline}
@media print{.rp-help{display:none}}
</style>"""


def discovery_files() -> dict[str, bytes]:
    urls = "\n".join(f"  <url><loc>{ORIGIN}{path}</loc></url>" for path in PAGES)
    return {
        "robots.txt": f"User-agent: *\nAllow: /\nSitemap: {ORIGIN}/sitemap.xml\n".encode(),
        "sitemap.xml": (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{urls}\n</urlset>\n"
        ).encode(),
        "readplate.svg": ICON,
        "del64.png": FIGURE,
    }


GUIDE_STYLE = """
*{box-sizing:border-box}
body{margin:0;color:#182227;background:#f6f7f4;font:17px/1.6 system-ui,sans-serif}
h1,h2,p,figure,dl,dd{margin:0}a{color:#095e84;text-underline-offset:.2em}
a:hover{text-decoration-thickness:2px}a:focus-visible{outline:3px solid #248ed7;outline-offset:5px}
header{background:#121719;color:#f5f8fa}header a{color:inherit;text-decoration:none}
.wrap{width:min(1140px,90%);margin:auto}
nav,.brand,.links,footer .wrap{display:flex;align-items:center;gap:14px 25px;flex-wrap:wrap}
nav{padding:18px 0;border-bottom:1px solid #354044;font-size:.88rem}
nav a:hover,.links a:hover{text-decoration:underline}
.brand{font-size:1.28rem;font-weight:720;letter-spacing:-.04em;gap:10px;margin-right:auto}
.hero{padding:clamp(34px,5vw,72px) 0}
.tag,dt{font:650 .83rem/1.55 ui-monospace,Consolas,monospace;letter-spacing:.07em;color:#c2fb50}
h1,h2{line-height:1.08;letter-spacing:-.045em;text-wrap:balance}
h1{font-size:clamp(2rem,4.7vw,4.1rem);max-width:23ch;margin:15px 0 20px}
.hero p{font-size:clamp(1rem,1.55vw,1.25rem);max-width:65ch;color:#cbd5da}
.links{margin-top:27px;font-size:.97rem;font-weight:620}
.go{background:#c2fb50;color:#11171a;border-radius:5px;padding:11px 17px}
main section{display:grid;grid-template-columns:1fr 2fr;gap:5%;padding:45px 0;border-bottom:1px solid #c9d2d6}
h2{font-size:clamp(1.6rem,2.4vw,2.1rem)}
section p+p,dd+dt,li+li{margin-top:14px}
figure{margin-top:26px}figure img{display:block;width:100%;height:auto;background:white;border:1px solid #dae1e2}
figcaption{font-size:.92rem;color:#3b4d55;margin-top:12px}
dl{margin:20px 0;padding-left:22px;border-left:3px solid #287eb4}
dt{color:#125f87}ol{margin:0;padding:0 0 0 1.4em}
li{padding-left:6px}li::marker{font-weight:bold;color:#125f87}
code{font: .92em ui-monospace,Consolas,monospace;background:#e5ebe8;padding:2px 4px;overflow-wrap:anywhere}
footer .wrap{padding:32px 0 50px;font-size:.94rem}footer strong{margin-right:auto}
@media(max-width:760px){main section{display:block;padding:28px 0}h2{margin-bottom:20px}
  nav{gap:12px}body{font-size:16px}.links{gap:18px}}
@media print{header{background:white;color:black}.hero p,.tag{color:black}nav,.links{display:none}
  .hero,main section{padding:18px 0}figure,li{break-inside:avoid}}
"""

ENGLISH = f"""
<section><h2>What did the sample leave out?</h2><div>
<p>Open ReadPlate Web. It starts with a synthetic BAM at <code>syn1:1001-1360</code>.
The depth trace uses all 240 eligible alignments. The figure shows 45 rows per haplotype.
That difference matters when only a few reads show a particular gap.</p>
<figure><a href="/del64.png"><img src="/del64.png" width="{WIDTH}" height="{HEIGHT}" alt="{ALT["en"]}"></a>
<figcaption>Of 120 overlapping HP1 reads, 78 have the exact 64 bp deletion and 42 have
different boundaries. None of the 120 HP2 reads has the exact deletion. Only 90 rows appear here.</figcaption></figure>
<p>In <strong>Sampling alerts</strong>, select <strong>Browse all</strong> and filter for
<code>57D</code>. Open the result in <strong>Evidence</strong>. All four alignments with a
57 bp deletion are marked <strong>Omitted</strong>. Select <strong>Back to locus</strong> and
<strong>All rows</strong>. The four gaps appear. The depth trace stays the same.</p>
</div></section>
<section><h2>Which files do I need?</h2><div>
<p>Use a coordinate-sorted, single-sample alignment and its matching index. Choose
<strong>Open your files</strong> and select the files together.</p>
<dl><dt>BAM</dt><dd>BAM and BAI or CSI. Add the uncompressed reference FASTA and FAI to show base differences.</dd>
<dt>CRAM</dt><dd>CRAM, CRAI, the original uncompressed reference FASTA and its FAI. The decoder reads
the reference locally.</dd></dl>
<p>For sensitive data, first obtain an approved copy of the
<a href="{DOCS}/browser.md#get-the-file">offline HTML and verify its checksum</a>.
Disconnect before opening it and select <strong>Open files</strong>. The web host can see page requests.
Keep identifiers out of URLs and protect exported files.</p>
</div></section>
<section><h2>From a genomic window to a vector figure</h2><div>
<ol><li>Select <strong>Read header</strong>. Check the assembly and use the exact contig name.
Enter a 1-based region with both endpoints included. A window can cover up to 100,000 bp
and fetch up to 20,000 records. Narrow it if you reach a limit.</li>
<li>Select <strong>Analyze window</strong>. Review counts, exclusions and warnings.
The default minimum MAPQ is 20. A gap represents a deletion in the alignment (CIGAR D).
A thin grey line marks a reference skip (N).</li>
<li>To assemble several panels, choose <strong>Add to plate</strong> and set the print width in
<strong>Studio</strong>. Under <strong>Export</strong>, save a vector PDF, editable SVG or
high-resolution PNG. Keep the methods, sampling table and project JSON with the original inputs.</li></ol>
</div></section>
<section><h2>How do I read the haplotypes?</h2><div>
<p>Blue and orange correspond to existing HP1 and HP2 tags. Untagged reads stay grey.
Compare these labels only within a phase block. An optional VCF annotates the figure.
For haplotagging with a phased VCF, reference and WhatsHap, use the
<a href="{DOCS}/cli.md">installed engine</a>.</p>
<p>Report counts from all eligible alignments overlapping the target. An alignment pattern
alone cannot establish a genotype or parental origin.
Read the <a href="{DOCS}/methods.md">counting rules</a> and
<a href="{DOCS}/validation.md">validation tests</a> before interpreting a figure.</p>
</div></section>
"""

FRENCH = f"""
<section><h2>Quelles lectures manquent sur la figure ?</h2><div>
<p>ReadPlate Web s’ouvre sur un BAM synthétique à la position <code>syn1:1001-1360</code>.
La courbe de profondeur tient compte des 240 alignements retenus. La figure montre
45 lectures par haplotype. Une délétion observée sur quelques lectures peut donc passer inaperçue.</p>
<figure><a href="/del64.png"><img src="/del64.png" width="{WIDTH}" height="{HEIGHT}" alt="{ALT["fr"]}"></a>
<figcaption>Sur 120 lectures HP1 qui chevauchent la cible, 78 présentent la délétion exacte de 64 pb
et 42 ont des bornes différentes. Aucune des 120 lectures HP2 ne présente cette délétion exacte.
Seules 90 lectures sont affichées ici.</figcaption></figure>
<p>Dans <strong>Sampling alerts</strong>, choisissez <strong>Browse all</strong> et cherchez
<code>57D</code>. Ouvrez le résultat dans <strong>Evidence</strong>. Les quatre lectures avec
une délétion de 57 pb portent la mention <strong>Omitted</strong>. Cliquez sur
<strong>Back to locus</strong> puis sur <strong>All rows</strong>. Les quatre lectures apparaissent.
La courbe de profondeur reste identique.</p>
</div></section>
<section><h2>Quels fichiers ouvrir ?</h2><div>
<p>Utilisez un fichier trié par coordonnées pour un seul échantillon, avec son index.
Cliquez sur <strong>Open your files</strong> et sélectionnez les fichiers ensemble.</p>
<dl><dt>BAM</dt><dd>BAM avec BAI ou CSI. Pour afficher les différences de bases, ajoutez
la référence FASTA non compressée et son index FAI.</dd>
<dt>CRAM</dt><dd>CRAM avec CRAI, référence FASTA d’origine non compressée et son index FAI.
Le navigateur lit la référence sur votre ordinateur.</dd></dl>
<p>Pour des données sensibles, procurez-vous une copie approuvée du
<a href="{DOCS}/browser.md#get-the-file">fichier HTML autonome et vérifiez son empreinte</a>.
Coupez le réseau avant de l’ouvrir et cliquez sur <strong>Open files</strong>.
L’hébergeur peut voir les requêtes de consultation du site. Évitez tout identifiant
dans les URL et protégez vos exports.</p>
</div></section>
<section><h2>De la région génomique à la figure vectorielle</h2><div>
<ol><li>Cliquez sur <strong>Read header</strong>. Vérifiez l’assemblage et reprenez le nom
exact du contig. Les coordonnées commencent à 1 et incluent les deux bornes.
Réduisez la fenêtre si elle dépasse 100 000 pb ou si la lecture de l’index conduit à récupérer
plus de 20 000 enregistrements.</li>
<li>Lancez <strong>Analyze window</strong>. Vérifiez les effectifs, les exclusions et les alertes.
Le seuil MAPQ par défaut est de 20. Une interruption du trait représente une délétion dans
l’alignement (opération D du CIGAR). Un fin trait gris indique un saut de référence (N).</li>
<li>Pour réunir plusieurs panneaux, choisissez <strong>Add to plate</strong> et réglez la largeur
d’impression dans <strong>Studio</strong>. Dans <strong>Export</strong>, créez un PDF vectoriel,
un SVG modifiable ou un PNG haute résolution. Conservez les méthodes, le tableau d’échantillonnage
et le projet JSON avec les fichiers d’origine.</li></ol>
</div></section>
<section><h2>Comment lire les haplotypes ?</h2><div>
<p>Le bleu et l’orange correspondent aux étiquettes HP1 et HP2 existantes. Les lectures sans
étiquette restent grises. Comparez les étiquettes uniquement au sein d’un même bloc de phase.
Un VCF facultatif permet d’annoter la figure. Pour attribuer les étiquettes avec un VCF phasé,
une référence et WhatsHap, utilisez le <a href="{DOCS}/cli.md">moteur installé</a>.</p>
<p>Rapportez les effectifs de toutes les lectures retenues qui chevauchent la cible.
Le dessin seul ne permet de conclure ni au génotype ni à l’origine parentale.
Consultez les <a href="{DOCS}/methods.md">règles de comptage</a> et les
<a href="{DOCS}/validation.md">tests de validation</a>.</p>
</div></section>
"""


def guide(lang: str) -> str:
    fr = lang == "fr"
    title = (
        "Créer une figure à partir d’un BAM ou d’un CRAM" if fr else "Turn BAM or CRAM reads into a figure"
    )
    intro = (
        "Visualisez les alignements par haplotype et vérifiez les lectures absentes de la figure. "
        "Le navigateur effectue les calculs et les exports sur votre ordinateur, sans envoi de fichiers."
        if fr
        else "View alignments by haplotype and check which reads the figure leaves out. "
        "Your browser runs the analysis and exports the figure on your computer without uploading files."
    )
    other = "en" if fr else "fr"
    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src 'self'; base-uri 'none'; form-action 'none'">
{metadata(GUIDES[lang])}
<style>{GUIDE_STYLE}</style>
</head>
<body>
<header><div class="wrap">
<nav aria-label="Navigation">
<a class="brand" href="/"><img src="/readplate.svg" width="32" height="32" alt="">ReadPlate</a>
<a href="{REPO}">GitHub</a>
<a href="{GUIDES[other]}" hreflang="{other}" lang="{other}">{"English" if fr else "Français"}</a>
</nav>
<div class="hero"><div class="tag">READPLATE WEB / {"GUIDE PRATIQUE" if fr else "FIGURE GUIDE"}</div>
<h1>{title}</h1><p>{intro}</p>
<div class="links"><a class="go" href="/">{"Ouvrir ReadPlate" if fr else "Open ReadPlate"} →</a>
<a href="/demo.html">{"Explorer les cinq exemples" if fr else "Explore five examples"} ↗</a></div>
</div></div></header>
<main class="wrap">{FRENCH if fr else ENGLISH}</main>
<footer><div class="wrap"><strong>ReadPlate {__version__}</strong>
<a href="{REPO}/releases/tag/v{__version__}">{"Téléchargements" if fr else "Downloads"}</a>
<a href="{DOCS}/{"prise-en-main" if fr else "browser"}.md">Documentation</a>
<a href="{REPO}/blob/main/SECURITY.md">{"Sécurité" if fr else "Security"}</a>
<a href="{REPO}/blob/main/CITATION.cff">{"Citer ReadPlate" if fr else "Cite ReadPlate"}</a>
</div></footer>
</body>
</html>
"""
