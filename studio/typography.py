"""Local typefaces shared by the Windows application and the self-contained HTML."""

import base64
from pathlib import Path

FONTS = Path(__file__).with_name("fonts")
FACES = (
    ("Barlow Semi Condensed", 600, "BarlowSemiCondensed-SemiBold.ttf"),
    ("IBM Plex Sans", 400, "IBMPlexSans-Regular.ttf"),
    ("IBM Plex Mono", 400, "IBMPlexMono-Regular.ttf"),
)


def font_faces():
    """Include the original, unmodified fonts with their redistribution notices."""
    rules = []
    for license_name in ("OFL-Barlow.txt", "OFL-Plex.txt"):
        notice = (FONTS / license_name).read_text(encoding="utf-8")
        rules.append(f"/* {notice} */")
    for family, weight, filename in FACES:
        encoded = base64.b64encode((FONTS / filename).read_bytes()).decode("ascii")
        rules.append(
            f"@font-face{{font-family:'{family}';font-weight:{weight};font-display:swap;"
            f"src:url(data:font/ttf;base64,{encoded}) format('truetype')}}"
        )
    return "\n".join(rules) + "\n"
