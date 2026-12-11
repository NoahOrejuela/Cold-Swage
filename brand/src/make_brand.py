"""Fletch brand assets: a black mark and wordmark on white, drawn as pure geometry (no font needed for the logo).

    python brand/src/make_brand.py [OUT_DIR]     (from the repository root; default OUT_DIR is brand/)

Needs rsvg-convert (librsvg), Pillow and fontTools, plus Inter Display Bold (set FLETCH_BRAND_FONT to its path if
it is not found). These are only for regenerating artwork: Fletch itself has no dependencies.

Writes SVG masters and PNG renders (via rsvg-convert), favicons, a GitHub social preview and a brand sheet.
The logo: a square tile holding an arrow at 45 degrees with three pairs of fletching vanes (skills in a quiver; the operator draws one).
The wordmark: "fletch" in Inter Display Bold, converted to paths so it renders the same without the font.
Orange is the accent: the arrowhead, and rules and markers in layouts."""

import shutil
import subprocess
import sys
from pathlib import Path

INK, PAPER, ACCENT = "#000000", "#FFFFFF", "#FF6A13"  # orange: accents only, never text or large areas
import os
def _find_font():
    if os.environ.get("FLETCH_BRAND_FONT"):
        return os.environ["FLETCH_BRAND_FONT"]
    for d in ("/usr/share/fonts", "/usr/local/share/fonts", os.path.expanduser("~/.local/share/fonts"),
              os.path.expanduser("~/Library/Fonts"), "/Library/Fonts", r"C:\Windows\Fonts",
              os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts")):
        for p in Path(d).rglob("InterDisplay-Bold.*") if Path(d).is_dir() else []:
            return str(p)
    raise SystemExit("Inter Display Bold not found: install Inter (rsms.me/inter) or set FLETCH_BRAND_FONT")


FONT = _find_font()  # Inter, SIL Open Font License; outlined to paths
WORD = "fletch"
OVERLAP = 0.01  # letters overlap by this share of the word's height: touching, fused, no seam
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent


# -- geometry --------------------------------------------------------------------------------------------------------

import math


def poly(points):
    return "M" + " L".join(f"{x:.2f},{y:.2f}" for x, y in points) + " Z"


def mark_paths(vanes=3, shaft=7.0, simple=False):
    """The arrow drawn horizontally in a 100x100 box, pointing right; rotated -45 degrees on output."""
    cy, half = 50.0, shaft / 2
    tail, head_base, tip = 8.0, 72.0, 94.0
    head_half = 15.0 if not simple else 18.0
    parts = [([(tail + (4 if simple else 0), cy - half), (head_base + 1, cy - half),
                   (head_base + 1, cy + half), (tail + (4 if simple else 0), cy + half)]),
             [(head_base, cy - head_half), (tip, cy), (head_base, cy + head_half)]]
    pitch, width, sweep, height = (11.0, 7.0, 7.0, 13.0) if not simple else (16.0, 10.0, 8.0, 15.0)
    for i in range(vanes):
        x0 = tail + 2 + i * pitch
        for sign in (-1, 1):  # upper and lower vane: a parallelogram swept back toward the tail
            y_root, y_tip = cy + sign * half, cy + sign * (half + height)
            parts.append([(x0 + sweep, y_root), (x0 + sweep + width, y_root), (x0 + width, y_tip), (x0, y_tip)])
    return parts


def mark_svg_group(x, y, size, fill=INK, head=ACCENT, **kw):
    """The arrow rotated 45 degrees and scaled so it exactly fills a size x size box, centred."""
    c, s_ = math.cos(math.radians(-45)), math.sin(math.radians(-45))
    shapes = [[(50 + (px - 50) * c - (py - 50) * s_, 50 + (px - 50) * s_ + (py - 50) * c) for px, py in shape]
              for shape in mark_paths(**kw)]
    xs = [p[0] for sh in shapes for p in sh]
    ys = [p[1] for sh in shapes for p in sh]
    k = size / max(max(xs) - min(xs), max(ys) - min(ys))
    ox = x + (size - (max(xs) - min(xs)) * k) / 2 - min(xs) * k
    oy = y + (size - (max(ys) - min(ys)) * k) / 2 - min(ys) * k
    paths = [poly([(ox + px * k, oy + py * k) for px, py in sh]) for sh in shapes]
    body = " ".join(p for i, p in enumerate(paths) if i != 1)  # shape 1 is the arrowhead
    return f'<path d="{body}" fill="{fill}"/><path d="{paths[1]}" fill="{head or fill}"/>'


def _profile(path_d, top, width):
    """Leftmost and rightmost ink per row of a glyph, from a rasterised render (font units)."""
    import io
    from PIL import Image
    scale = 0.5  # pixels per font unit: rows every 2 units are plenty for spacing
    w, h = int(width * scale) + 4, int(top * scale) + 4
    doc = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">'
           f'<path transform="scale({scale})" d="{path_d}" fill="#000"/></svg>')
    png = subprocess.run(["rsvg-convert"], input=doc.encode(), capture_output=True, check=True).stdout
    im = Image.open(io.BytesIO(png)).convert("LA")
    px, rows = im.load(), {}
    for y in range(h):
        xs = [x for x in range(w) if px[x, y][1] > 127]
        if xs:
            rows[y] = (xs[0] / scale, xs[-1] / scale)
    return rows


def _glyphs():
    """Outlines of WORD from the font, as SVG path data in font units (y down). Letters are spaced so that each
    pair's ink just meets and overlaps by OVERLAP, fusing the word into one shape."""
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.ttLib import TTFont
    font = TTFont(FONT)
    gs, cmap, hmtx = font.getGlyphSet(), font.getBestCmap(), font["hmtx"]
    bounds = BoundsPen(gs)
    gs[cmap[ord("l")]].draw(bounds)
    top = bounds.bounds[3]  # ascender of l: the word's height (fletch has no descenders)
    shapes = []
    for c in WORD:
        name = cmap[ord(c)]
        pen = SVGPathPen(gs)
        gs[name].draw(TransformPen(pen, (1, 0, 0, -1, 0, top)))
        b = BoundsPen(gs)
        gs[name].draw(b)
        shapes.append((pen.getCommands(), b.bounds, _profile(pen.getCommands(), top, hmtx[name][0] + 200)))
    out, x, origins = [], 0.0, []
    for i, (d, b, prof) in enumerate(shapes):
        if i:
            prev_d, prev_b, prev_prof = shapes[i - 1]
            shared = set(prof) & set(prev_prof)
            reach = max(prev_prof[y][1] - prof[y][0] for y in shared)  # where they would first touch
            x = origins[-1] + reach - OVERLAP * top
        origins.append(x)
        out.append(f'<g transform="translate({x:.1f},0)"><path d="{d}"/></g>')
    left = shapes[0][1][0]
    right = origins[-1] + shapes[-1][1][2]
    return "".join(out), top, left, right


GLYPHS, WORD_TOP, WORD_LEFT, WORD_RIGHT = _glyphs()


def word_width(height=100.0):
    return (WORD_RIGHT - WORD_LEFT) * height / WORD_TOP


def wordmark_group(x, y, height):
    """The word, its ink box starting at (x, y), `height` tall (top of the l to the baseline)."""
    k = height / WORD_TOP
    return (f'<g transform="translate({x - WORD_LEFT * k:g},{y:g}) scale({k:g})" fill="{INK}">{GLYPHS}</g>')


def tile_group(x, y, size, style="solid"):
    """The square logo. solid: black square, white arrow. outline: black frame, black arrow. Arrowhead orange."""
    small, tiny = size <= 48, size <= 20
    pad = size * (0.06 if tiny else 0.13 if small else 0.18)
    kw = dict(vanes=1 if tiny else 2, shaft=18 if tiny else 12, simple=True) if small else {}
    if style == "solid":
        return (f'<rect x="{x:g}" y="{y:g}" width="{size:g}" height="{size:g}" fill="{INK}"/>'
                + mark_svg_group(x + pad, y + pad, size - 2 * pad, fill=PAPER, **kw))
    t = max(1.0, size * (0.07 if small else 0.055))
    return (f'<rect x="{x + t / 2:g}" y="{y + t / 2:g}" width="{size - t:g}" height="{size - t:g}" fill="none" '
            f'stroke="{INK}" stroke-width="{t:g}"/>' + mark_svg_group(x + pad, y + pad, size - 2 * pad, **kw))


def svg(w, h, body, bg=True):
    back = f'<rect width="{w:g}" height="{h:g}" fill="{PAPER}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}" height="{h:g}" viewBox="0 0 {w:g} {h:g}">'
            f'{back}{body}</svg>\n')


# -- assets ----------------------------------------------------------------------------------------------------------

def mark(size=512, pad=0.08, **kw):
    inner = size * (1 - 2 * pad)
    return svg(size, size, mark_svg_group(size * pad, size * pad, inner, **kw))


def icon(size=512, style="solid"):
    return svg(size, size, tile_group(0, 0, size, style))


def wordmark(cap=100, pad=40):
    w = word_width(cap)
    return svg(w + 2 * pad, cap + 2 * pad, wordmark_group(pad, pad, cap))


def logo_square(size=1000, style="solid"):
    """Tile above the wordmark, inside a square."""
    ww = size * 0.62
    cap = ww / word_width() * 100
    t = size * 0.5
    gap = size * 0.08
    top = (size - (t + gap + cap)) / 2
    return svg(size, size, tile_group((size - t) / 2, top, t, style) + wordmark_group((size - ww) / 2, top + t + gap, cap))


def social(w=1280, h=640):
    t, cap = 230, 70
    ww = word_width(cap)
    top = 110
    tag = "Skill-based defensive security harness for self-hosted models"
    top = 90
    body = (tile_group((w - t) / 2, top, t) + wordmark_group((w - ww) / 2, top + t + 36, cap) +
            f'<rect x="{w / 2 - 28:g}" y="{top + t + 36 + cap + 30:g}" width="56" height="4" fill="{ACCENT}"/>' +
            f'<text x="{w / 2:g}" y="{top + t + 36 + cap + 82:g}" text-anchor="middle" '
            f'font-family="Inter, DejaVu Sans, sans-serif" font-size="28" fill="{INK}">{tag}</text>')
    return svg(w, h, body)


def sheet():
    w, h = 1600, 1000
    f = 'font-family="Inter, DejaVu Sans, sans-serif"'
    parts = [f'<text x="80" y="110" {f} font-size="44" font-weight="600" fill="{INK}">Fletch brand</text>',
             f'<text x="80" y="155" {f} font-size="22" fill="{INK}">Square logo, black on white, orange accent.</text>',
             f'<rect x="80" y="190" width="1440" height="2" fill="{INK}"/>',
             f'<rect x="80" y="186" width="120" height="6" fill="{ACCENT}"/>']
    svg_logo = logo_square(560)
    parts.append(f'<g transform="translate(60,230)">{svg_logo.split(">", 1)[1].rsplit("</svg>", 1)[0]}</g>')
    parts += [tile_group(720, 280, 240), tile_group(1000, 280, 240, "outline"),
              f'<text x="840" y="560" text-anchor="middle" {f} font-size="18" fill="{INK}">Primary</text>',
              f'<text x="1120" y="560" text-anchor="middle" {f} font-size="18" fill="{INK}">Outline</text>']
    x = 720
    for size in (128, 64, 48, 32, 16):
        parts.append(tile_group(x, 720 - size / 2 + 20, size))
        parts.append(f'<text x="{x + size / 2:g}" y="860" text-anchor="middle" {f} font-size="18" fill="{INK}">{size}px</text>')
        x += size + 48
    for i, (colour, label) in enumerate(((INK, "Ink #000000"), (PAPER, "Paper #FFFFFF"), (ACCENT, "Accent #FF6A13"))):
        name, hexv = label.split(" ")
        parts += [f'<rect x="{1290 + i * 80:g}" y="640" width="64" height="64" fill="{colour}" stroke="{INK}" '
                  f'stroke-width="{0 if colour != PAPER else 2}"/>',
                  f'<text x="{1290 + i * 80:g}" y="728" {f} font-size="14" fill="{INK}">{name}</text>',
                  f'<text x="{1290 + i * 80:g}" y="746" {f} font-size="13" fill="{INK}">{hexv}</text>']
    return svg(w, h, "".join(parts))


GUIDE = """# Fletch brand

Black on white, nothing else. Everything here is generated by `src/make_brand.py` and `src/make_boards.py`; edit the code, not the files.

| File | Use |
|---|---|
| `fletch-logo.svg` | Primary logo: the icon above the name, in a square |
| `fletch-icon.svg` | The icon alone: avatars, app icon, GitHub organisation picture |
| `fletch-logo-outline.svg`, `fletch-icon-outline.svg` | Lighter version: black frame and arrow instead of a filled square |
| `fletch-mark.svg` | The bare arrow, for places that already have a frame |
| `fletch-wordmark.svg` | The name alone, where the icon already appears |
| `favicon.ico`, `favicon-*.png`, `apple-touch-icon.png` | Browsers and shortcuts (simplified arrow at 48px and below) |
| `social-preview.png` | GitHub repository social preview (Settings > General > Social preview), 1280x640 |
| `brand-sheet.png` | Everything on one page |
| `moodboards/` | Patterns, product surfaces, objects and the visual system, for inspiration |

**The icon.** A black square holding a white arrow at 45 degrees with three pairs of fletching vanes: the skills in the quiver, and the one the
operator lets the harness draw. At 48px and below it drops to two heavier vane pairs so it stays legible.

**The wordmark.** "fletch" in lowercase Inter Display Bold, converted to outlines, so it renders identically with
no font installed.

**The accent.** Orange `#FF6A13` marks the arrowhead and small details in layouts (rules, markers). It is never used
for text, backgrounds or large areas, so the brand stays black on white.

**Visual system.** Temperament is counted in vanes (low one, medium two, high three with an orange head).
Verdicts: malicious filled orange, suspicious outlined orange, benign outlined black, unknown grey. Orange marks the
one thing that needs attention on a surface: a failure, an attribution, the active item, the cursor.

**Regenerating.** From the repository root: `python brand/src/make_brand.py` (logos, favicons, social preview, this
file) and `python brand/src/make_boards.py` (mood boards). They need `rsvg-convert`, Pillow, fontTools and Inter
Display Bold (`FLETCH_BRAND_FONT` points at it if it is not found). Fletch itself does not need any of these.

**Rules.** Ink `#000000` on paper `#FFFFFF`, with the orange accent only where it already appears. Keep clear space around the logo of at least a quarter of the icon's width. Do not rotate, recolour, outline, stretch or add effects. Smallest sizes: the mark at 16px
(use the favicon files), the square logo at 96px.
"""


def main():
    OUT.mkdir(parents=True, exist_ok=True)  # files are overwritten in place; nothing else in OUT is touched
    files = {"fletch-logo.svg": logo_square(), "fletch-logo-outline.svg": logo_square(style="outline"),
             "fletch-icon.svg": icon(), "fletch-icon-outline.svg": icon(style="outline"),
             "fletch-mark.svg": mark(), "fletch-wordmark.svg": wordmark(),
             "social-preview.svg": social(), "brand-sheet.svg": sheet()}
    for name, text in files.items():
        (OUT / name).write_text(text, encoding="utf-8")
    renders = {"fletch-logo.svg": 1024, "fletch-logo-outline.svg": 1024, "fletch-icon.svg": 1024,
               "fletch-icon-outline.svg": 1024, "fletch-mark.svg": 1024, "fletch-wordmark.svg": 1200,
               "social-preview.svg": 1280, "brand-sheet.svg": 1600}
    for name, wpx in renders.items():
        subprocess.run(["rsvg-convert", "-w", str(wpx), "-o", str(OUT / name.replace(".svg", ".png")),
                        str(OUT / name)], check=True)
    for size in (16, 32, 48, 180, 512):  # pixel-exact tiles, drawn at each size (not scaled down from one)
        tmp = OUT / f"_icon{size}.svg"
        tmp.write_text(icon(size), encoding="utf-8")
        out = OUT / ("apple-touch-icon.png" if size == 180 else f"favicon-{size}.png")
        subprocess.run(["rsvg-convert", "-w", str(size), "-h", str(size), "-o", str(out), str(tmp)], check=True)
        tmp.unlink()
    from PIL import Image
    icons = [Image.open(OUT / f"favicon-{s}.png").convert("RGBA") for s in (16, 32, 48)]
    icons[2].save(OUT / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)], append_images=icons[:2])
    (OUT / "README.md").write_text(GUIDE, encoding="utf-8")
    print("\n".join(sorted(p.name for p in OUT.iterdir())))


if __name__ == "__main__":
    main()
