"""The preview: Hellrider's own interface with made-up apps, songs and a
made-up GoXLR, to look at and click through while the real one keeps working.

It is one page with everything in it. The interface is the real one from
static/, so it is never out of date; mock.js answers in place of the program.
The page has no way out: its content policy forbids every connection, and no
Hellrider, sound device or GoXLR is involved. It opens in the browser from
Settings > System, from the Start menu (tools/boot.pyw --preview) or with

    python -m app.preview [--to FILE]

Standard library only: boot.pyw runs it without the rest of the app.
"""

import base64
import os
import re
import tempfile
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATIC = HERE.parent.parent / "static"
POLICY = ("default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; "
          "connect-src 'none'; form-action 'none'; base-uri 'none'")
BADGE = """<style>
.sample { align-self: center; flex: none; padding: 3px 9px; border: 1px solid currentColor; border-radius: 99px; font-size: 11px; font-weight: 700; white-space: nowrap; opacity: .75; }
@media (max-width: 700px) { .sample i { display: none; } }
@media (min-width: 1600px) { .sample { order: 1; } }
@media (min-width: 1600px) and (max-width: 2199px) { #brand { display: none !important; } }
@media (min-width: 1600px) and (max-width: 1749px) { #health { display: none; } }
</style><span class="sample" title="The apps, songs and faders here are made up and move nothing">Sample<i style="font-style:normal"> data</i></span>"""
ABOUT = ("A preview of Hellrider, a Windows audio mixer, music player and GoXLR controller. Every tab, button and slider "
         "works on made-up apps, songs and faders, and nothing on a PC is touched. Dark, soft rounded controls with colour themes.")


def _once(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        raise ValueError(f"static/index.html changed: {old!r} is there {text.count(old)} times")
    return text.replace(old, new)


def page(hosted: bool = False) -> str:
    """static/index.html with its scripts, styles and icon inside, and mock.js before
    them. `hosted`: for a claude.ai page, which has a content policy of its own."""
    read = lambda f: f.read_text(encoding="utf-8")
    script = lambda js: "<script>\n" + re.sub(r"</(script)", r"<\\/\1", js, flags=re.I) + "\n</script>"
    html = read(STATIC / "index.html")
    png = STATIC / "icon.png"                 # drawn at the first start (app/icon.py)
    icon = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode() if png.exists() else "data:,"
    html = _once(html, ", viewport-fit=cover", "")
    policy = "" if hosted else f'<meta http-equiv="Content-Security-Policy" content="{POLICY}">\n'
    html = _once(html, "<title>Hellrider</title>", f'{policy}<title>Hellrider preview</title>\n<meta name="claude:search" content="{ABOUT}">\n' + script("window.RECORDED = " + read(HERE / "recorded.json")) + "\n" + script(read(HERE / "mock.js")))
    html = _once(html, '<div id="brand">HELLRIDER</div>', '<div id="brand">HELLRIDER</div>\n    ' + BADGE)
    html = html.replace("/static/icon.png", icon)
    html = re.sub(r'<link rel="stylesheet" href="/static/([\w.-]+)">', lambda m: "<style>\n" + read(STATIC / m[1]) + "\n</style>", html)
    html = re.sub(r'<script src="/static/([\w.-]+)"></script>', lambda m: script(read(STATIC / m[1])), html)
    if left := re.findall(r'(?:src|href)="/[^"]*"', html):
        raise ValueError(f"the preview cannot carry {left}")
    return html


def write(to: Path | None = None, hosted: bool = False) -> Path:
    to = Path(to) if to else Path(tempfile.gettempdir()) / "Hellrider preview.html"
    to.write_text(page(hosted), encoding="utf-8", newline="\n")
    return to


def show() -> Path:
    f = write()
    if os.name == "nt":
        os.startfile(f)
    else:
        webbrowser.open(f.as_uri())
    return f
