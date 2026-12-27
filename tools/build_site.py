"""Build the static pages and discovery files for the public site, without modifying the offline application."""

import argparse
import hashlib
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.build_web import ROOT, build
from tools.site_pages import HELP_STYLE, discovery_files, guide, metadata, navigation

# The offline download reconstructs the original shell with the first style and script.
# Put the navigation styles in a separate block. No hosted links belong in that download.
SITE_STYLE = """<style>
header .actions{white-space:nowrap}
.demo-link{display:inline-flex;align-items:center;gap:7px;min-height:34px;padding:6px 12px;
  color:var(--ink);border:1px solid #546065;border-radius:5px;text-decoration:none}
.demo-link:hover{background:#374144;border-color:#789096}
.demo-link svg{width:13px;height:13px}
footer a{color:var(--sub);text-decoration:none}
footer a:hover{color:white;text-decoration:underline}
@media(max-width:1100px){
  header{flex-wrap:wrap;gap:6px;padding:10px 14px 0}
  nav{order:3;flex:0 0 100%;justify-content:space-between}
  nav button{flex:1}
}
@media(max-width:680px){
  header{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
  header .actions{display:contents}
  header .privacy{justify-self:end}
  header .demo-link{padding-inline:6px;justify-content:center}
  header nav{grid-column:1/-1}
}
</style>"""

DEMO_LINK = """<a class="demo-link" href="/demo.html" target="_blank" rel="noopener noreferrer"
      title="Open five synthetic examples in a new tab">Try the demo<svg viewBox="0 0 16 16"
      fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">
      <path d="M3 13 13 3M4 3h9v9"/></svg></a>"""
SOURCE_LINK = """<a href="https://github.com/victormar1/ReadPlate" target="_blank"
  rel="noopener noreferrer">Source &amp; guides</a>"""


def hosted(standalone: str) -> str:
    """Add the two entry points to the visible shell only. Preserve the script and its hash."""
    shell, marker, code = standalone.partition("<script>")
    if not marker:
        raise ValueError("Missing Web script")
    for old, new in (
        ('<meta name="robots" content="noindex,nofollow">\n', ""),
        ('<title>ReadPlate Web</title>\n<link rel="icon" href="data:,">', metadata("/")),
        ("</head>", SITE_STYLE + HELP_STYLE + "\n</head>"),
        ("<p>Starting the local engine…</p>", "<h1>ReadPlate Web</h1><p>Starting the local engine…</p>"),
        ("</footer>", "</footer>\n" + navigation()),
        (
            '<button data-do="open" class="primary">Open files</button>',
            DEMO_LINK + '\n    <button data-do="open" class="primary">Open your files</button>',
        ),
        ('<button data-do="offline">', SOURCE_LINK + '<button data-do="offline">'),
    ):
        if shell.count(old) != 1:
            raise ValueError("The Web shell changed. Review the hosted navigation.")
        shell = shell.replace(old, new)
    return shell + marker + code


def hosted_demo(standalone: str) -> str:
    """Keep the original demo script intact, including its content security policy."""
    shell, marker, code = standalone.partition("<script>")
    title = "<title>ReadPlate · Synthetic demo</title>"
    if not marker or shell.count(title) != 1 or shell.count("</head>") != 1:
        raise ValueError("The demo shell changed. Review the hosted navigation.")
    shell = shell.replace(title, metadata("/demo.html")).replace("</head>", HELP_STYLE + "</head>")
    shell = shell.replace(
        '<div id="app"></div>',
        '<div id="app"><noscript><h1>ReadPlate demo</h1>'
        "<p>Enable JavaScript to interact with the examples or read the guides below.</p></noscript></div>",
    )
    return shell + navigation(demo=True) + "\n" + marker + code


def write_site(folder: Path, standalone: str) -> None:
    pages = {
        "index.html": hosted(standalone).encode("utf-8"),
        "demo.html": hosted_demo((ROOT / "docs" / "demo.html").read_text(encoding="utf-8")).encode(),
        "guide.html": guide("en").encode(),
        "fr.html": guide("fr").encode(),
        **discovery_files(),
    }
    folder.mkdir(parents=True, exist_ok=False)
    for name, data in pages.items():
        (folder / name).write_bytes(data)
        print(f"{hashlib.sha256(data).hexdigest()}  {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New directory for the public site.")
    args = parser.parse_args()
    write_site(args.out, build())


if __name__ == "__main__":
    main()
