"""Fletch mood boards: the brand's motifs (square tile, 45-degree arrow, fletching vanes, fused wordmark, orange
point) applied to patterns, product surfaces, objects and a visual system. Uses make_brand.py's geometry.

    python brand/src/make_boards.py [OUT_DIR]    (default OUT_DIR is brand/moodboards/)"""

import math
import subprocess
import sys
from pathlib import Path

_out = sys.argv[1] if len(sys.argv) > 1 else None
sys.argv = sys.argv[:1]  # make_brand reads its own OUT_DIR from argv
sys.path.insert(0, str(Path(__file__).resolve().parent))
import make_brand as mb  # noqa: E402

INK, PAPER, ACCENT = mb.INK, mb.PAPER, mb.ACCENT
MIST, STONE = "#F2F2F0", "#D9D9D6"  # neutral surfaces for mock-ups only
W, H = 1600, 1000
SANS = 'font-family="Inter, DejaVu Sans, sans-serif"'
MONO = 'font-family="DejaVu Sans Mono, monospace"'
OUT = Path(_out) if _out else Path(__file__).resolve().parent.parent / "moodboards"


# -- primitives ------------------------------------------------------------------------------------------------------

def arrow(cx, cy, length, angle=-45, fill=INK, head=None, vanes=3, shaft=7.0):
    """The logo's arrow centred at (cx, cy), `length` long tip to tail, at any angle (degrees, 0 = pointing right)."""
    shapes = mb.mark_paths(vanes=vanes, shaft=shaft)
    k = length / 86.0  # the arrow spans x 8..94 in its 100-unit design box
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)

    def tr(px, py):
        x, y = (px - 51) * k, (py - 50) * k
        return cx + x * c - y * s, cy + x * s + y * c
    paths = [mb.poly([tr(px, py) for px, py in sh]) for sh in shapes]
    body = " ".join(p for i, p in enumerate(paths) if i != 1)
    return f'<path d="{body}" fill="{fill}"/><path d="{paths[1]}" fill="{head or fill}"/>'


def text(x, y, s, size=18, weight=400, fill=INK, anchor="start", font=SANS, extra=""):
    s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return (f'<text x="{x:g}" y="{y:g}" {font} font-size="{size:g}" font-weight="{weight}" fill="{fill}" '
            f'text-anchor="{anchor}" xml:space="preserve" {extra}>{s}</text>')


def rect(x, y, w, h, fill=INK, stroke=None, sw=2, rx=0):
    st = f' stroke="{stroke}" stroke-width="{sw:g}"' if stroke else ""
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" rx="{rx:g}" fill="{fill}"{st}/>'


def clip(id_, x, y, w, h):
    return f'<clipPath id="{id_}"><rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}"/></clipPath>'


def board(number, title, subtitle, body):
    head = (mb.tile_group(80, 60, 56) + text(160, 98, title, 34, 600) +
            text(W - 80, 98, f"{number:02d}", 34, 600, ACCENT, "end") +
            text(160, 126, subtitle, 17) + rect(80, 150, W - 160, 2) + rect(80, 147, 90, 6, ACCENT) +
            text(80, H - 36, "fletch / mood board", 13) +
            text(W - 80, H - 36, "black, white, one orange point", 13, anchor="end"))
    return mb.svg(W, H, head + body)


def caption(x, y, s):
    return text(x, y, s, 14, 500)


# -- 01 patterns -----------------------------------------------------------------------------------------------------

def board_patterns():
    b = []
    # A: a field of arrows; one is drawn (orange head)
    x0, y0, w, h = 80, 190, 460, 330
    b.append(rect(x0, y0, w, h, PAPER, INK, 2))
    for r in range(6):
        for c in range(9):
            hot = (r, c) == (3, 6)
            b.append(arrow(x0 + 36 + c * 49, y0 + 36 + r * 52, 40, head=ACCENT if hot else None))
    b.append(caption(x0, y0 + h + 28, "A  The quiver: every skill an arrow, one drawn"))
    # B: fletching vanes as a diagonal stripe texture
    x0 = 570
    b.append(f'<defs>{clip("cb", x0, y0, w, h)}</defs><g clip-path="url(#cb)">' + rect(x0, y0, w, h, INK))
    for i in range(-8, 26):
        cx = x0 + i * 30
        b.append(f'<path d="M{cx:g},{y0 + h:g} L{cx + 14:g},{y0 + h:g} L{cx + 14 + h:g},{y0:g} L{cx + h:g},{y0:g} Z" '
                 f'fill="{PAPER}"/>')
    b.append(rect(x0 + w - 60, y0, 60, h, ACCENT) + "</g>")
    b.append(caption(x0, y0 + h + 28, "B  Vane stripe: wraps, dividers, packaging"))
    # C: big crop, bleeding off the frame
    x0 = 1060
    b.append(f'<defs>{clip("cc", x0, y0, w, h)}</defs><g clip-path="url(#cc)">' + rect(x0, y0, w, h, INK) +
             arrow(x0 + 250, y0 + 200, 760, fill=PAPER, head=ACCENT) + "</g>")
    b.append(caption(x0, y0 + h + 28, "C  Crop: the mark as a backdrop, never centred"))
    # D: tile grid with one orange square
    x0, y0, h2 = 80, 580, 310
    for r in range(4):
        for c in range(13):
            hot = (r, c) == (1, 9)
            x, y = x0 + c * 72, y0 + r * 74
            b.append(rect(x, y, 62, 62, ACCENT if hot else INK) +
                     arrow(x + 31, y + 31, 44, fill=PAPER if not hot else INK,
                           head=ACCENT if not hot else PAPER))
    b.append(caption(x0, y0 + h2 + 8, "D  Tile grid: avatars, status walls, one alert"))
    # E: vane counts as a rhythm, 1 to 6
    x0 = 1060
    b.append(rect(x0, y0, w, h2 - 20, MIST))
    for i in range(1, 6):
        b.append(arrow(x0 + 200, y0 + 4 + i * 52, 110, angle=0, vanes=i, head=ACCENT if i == 3 else None))
        b.append(text(x0 + 290, y0 + 10 + i * 52, f"{i} vane{'s' if i > 1 else ''}", 14, 500, font=MONO))
    b.append(caption(x0, y0 + h2 + 8, "E  Vane count as a scale: depth, level, weight"))
    return board(1, "Patterns", "The arrow, the vane and the tile, repeated", "".join(b))


# -- 02 product surfaces ---------------------------------------------------------------------------------------------

def board_product():
    b = []
    # terminal
    x0, y0, w, h = 80, 190, 760, 470
    b.append(rect(x0, y0, w, h, INK, rx=10) + rect(x0, y0, w, 34, "#1A1A1A", rx=10) + rect(x0, y0 + 24, w, 10, "#1A1A1A"))
    for i, colour in enumerate((STONE, STONE, ACCENT)):
        b.append(f'<circle cx="{x0 + 22 + i * 20:g}" cy="{y0 + 17:g}" r="6" fill="{colour}"/>')
    b.append(text(x0 + w / 2, y0 + 22, "fletch bench --trials 3", 13, 500, STONE, "middle", MONO))
    lines = [("$ fletch bench --trials 3 --context-chars 24000", PAPER, 400),
             ("bench: 16 scenarios x 3 trials, mode staged, shadow (nothing executes)", STONE, 400),
             ("  pass flow_fruitshell #1  malicious  triage > fruitshell", PAPER, 400),
             ("  pass flow_webshell #1    malicious  triage > aspx-webshell", PAPER, 400),
             ("  FAIL dns_exfil #2        benign     triage", ACCENT, 700),
             ("  pass admin_night #1      benign     triage", PAPER, 400),
             ("", PAPER, 400),
             ("  pass 88%   TPR 92%   FPR 8%   routing 94%", PAPER, 700),
             ("  report verified 81%   reproducibility 96%", PAPER, 400),
             ("", PAPER, 400),
             ("  ARTEX: likely   2 indicators   R1:E1", ACCENT, 700)]
    for i, (s, colour, wt) in enumerate(lines):
        b.append(text(x0 + 28, y0 + 74 + i * 30, s, 16, wt, colour, font=MONO))
    b.append(rect(x0 + 28, y0 + 74 + len(lines) * 30 - 14, 10, 18, ACCENT))
    b.append(caption(x0, y0 + h + 28, "Terminal: orange only for failures, attribution and the cursor"))
    # incident report cover (A4 proportions)
    x0, y0, w, h = 900, 190, 300, 424
    b.append(rect(x0 + 8, y0 + 8, w, h, STONE) + rect(x0, y0, w, h, PAPER, INK, 1.5))
    b.append(mb.tile_group(x0 + 24, y0 + 24, 40) + text(x0 + w - 24, y0 + 50, "TLP:AMBER", 11, 600, ACCENT, "end"))
    b.append(text(x0 + 24, y0 + 150, "Incident report", 26, 700) +
             text(x0 + 24, y0 + 178, "Reverse shell on wks07", 15) + rect(x0 + 24, y0 + 196, 40, 4, ACCENT))
    for i, (k, v) in enumerate((("Incident", "IR-2026-117"), ("Severity", "High"), ("Verdict", "malicious"),
                                ("Confidence", "high"), ("Framework", "ARTEX, likely"))):
        y = y0 + 240 + i * 28
        b.append(text(x0 + 24, y, k, 11, 500, "#555") + text(x0 + w - 24, y, v, 11, 600, anchor="end") +
                 rect(x0 + 24, y + 9, w - 48, 0.8, STONE))
    b.append(arrow(x0 + w - 46, y0 + h - 34, 56, fill=STONE, head=STONE))
    b.append(caption(x0, y0 + h + 28 + 46, "Report cover"))
    # readme header
    x0, y0, w, h = 1250, 190, 270, 424
    b.append(rect(x0, y0, w, h, PAPER, INK, 1.5) + rect(x0, y0, w, 36, MIST) +
             text(x0 + 14, y0 + 23, "NoahOrejuela / Fletch", 11, 600))
    b.append(mb.tile_group(x0 + (w - 90) / 2, y0 + 64, 90))
    ww = mb.word_width(30)
    b.append(mb.wordmark_group(x0 + (w - ww) / 2, y0 + 176, 30))
    b.append(text(x0 + w / 2, y0 + 236, "Skill-based defensive security", 11, 400, anchor="middle") +
             text(x0 + w / 2, y0 + 252, "harness for self-hosted models", 11, 400, anchor="middle"))
    for i, (lab, val) in enumerate((("tests", "passing"), ("python", "3.11+"), ("deps", "none"))):
        bx = x0 + 22 + i * 78
        b.append(rect(bx, y0 + 280, 34, 18, "#555") + rect(bx + 34, y0 + 280, 38, 18, INK if i else ACCENT) +
                 text(bx + 17, y0 + 293, lab, 8, 600, PAPER, "middle") + text(bx + 53, y0 + 293, val, 8, 600, PAPER, "middle"))
    for i in range(5):
        b.append(rect(x0 + 22, y0 + 330 + i * 16, [220, 180, 205, 140, 190][i], 6, STONE))
    b.append(caption(x0, y0 + h + 28 + 46, "Repository header"))
    # docs nav strip
    x0, y0 = 80, 730
    b.append(rect(x0, y0, W - 160, 64, PAPER, INK, 1.5) + mb.tile_group(x0 + 16, y0 + 14, 36) +
             mb.wordmark_group(x0 + 66, y0 + 22, 20))
    for i, item in enumerate(("Quickstart", "Skills", "Bench", "Improve", "Reports", "Intel")):
        b.append(text(x0 + 300 + i * 130, y0 + 39, item, 15, 500 if i != 4 else 700))
    b.append(rect(x0 + 300 + 4 * 130, y0 + 50, 62, 3, ACCENT))
    b.append(rect(W - 80 - 196, y0 + 16, 180, 32, INK) + text(W - 80 - 106, y0 + 37, "pip install fletch", 12, 500, PAPER,
                                                              "middle", MONO))
    b.append(caption(x0, y0 + 96, "Docs navigation: the orange bar marks where you are"))
    return board(2, "Product surfaces", "Terminal, reports, repository, docs", "".join(b))


# -- 03 objects ------------------------------------------------------------------------------------------------------

def board_objects():
    b = [rect(80, 190, W - 160, 600, MIST)]
    # sticker sheet
    x0, y0 = 130, 240
    b.append(rect(x0, y0, 360, 460, PAPER, rx=14))
    b.append(rect(x0 + 30 - 6, y0 + 30 - 6, 172, 172, PAPER, STONE, 1.5, rx=12) + mb.tile_group(x0 + 30, y0 + 30, 160))
    b.append(f'<circle cx="{x0 + 280:g}" cy="{y0 + 90:g}" r="56" fill="{ACCENT}"/>' +
             arrow(x0 + 280, y0 + 90, 70, fill=INK, head=PAPER))
    b.append(rect(x0 + 30, y0 + 230, 300, 90, INK, rx=8) + f'<g>{mb.wordmark_group(x0 + 30 + (300 - mb.word_width(46)) / 2, y0 + 252, 46).replace(INK, PAPER)}</g>')
    b.append(rect(x0 + 30, y0 + 345, 140, 80, PAPER, INK, 3, rx=8) + text(x0 + 100, y0 + 380, "shadow", 18, 700, anchor="middle", font=MONO) +
             text(x0 + 100, y0 + 404, "mode", 18, 700, ACCENT, "middle", MONO))
    b.append(rect(x0 + 190, y0 + 345, 140, 80, ACCENT, rx=8) + text(x0 + 260, y0 + 392, "E1 E2 E3", 17, 700, INK, "middle", MONO))
    b.append(caption(x0, y0 + 500, "Sticker sheet"))
    # enamel pin
    x0, y0 = 560, 260
    b.append(f'<circle cx="{x0 + 110:g}" cy="{y0 + 110:g}" r="104" fill="{STONE}"/>')
    b.append(rect(x0 + 40, y0 + 40, 140, 140, INK, rx=8) + rect(x0 + 46, y0 + 46, 128, 128, INK, "#9a9a9a", 2, rx=6) +
             arrow(x0 + 110, y0 + 110, 100, fill=PAPER, head=ACCENT))
    b.append(caption(x0 + 30, y0 + 260, "Enamel pin"))
    # operator badge on lanyard
    x0, y0 = 850, 210
    b.append(rect(x0 + 92, y0 - 20, 16, 70, ACCENT) + rect(x0 + 80, y0 + 40, 40, 14, "#9a9a9a", rx=4))
    b.append(rect(x0, y0 + 60, 200, 300, PAPER, INK, 2, rx=12) + rect(x0, y0 + 60, 200, 92, INK, rx=12) +
             rect(x0, y0 + 130, 200, 22, INK))
    b.append(mb.tile_group(x0 + 20, y0 + 80, 52).replace(f'fill="{INK}"/>', f'fill="{INK}" stroke="{PAPER}" stroke-width="2"/>', 1))
    b.append(mb.wordmark_group(x0 + 84, y0 + 96, 22).replace(f'fill="{INK}"', f'fill="{PAPER}"'))
    b.append(rect(x0 + 60, y0 + 180, 80, 80, MIST, rx=40) + text(x0 + 100, y0 + 300, "OPERATOR", 16, 800, anchor="middle") +
             text(x0 + 100, y0 + 322, "temperament: high", 11, 500, ACCENT, "middle", MONO))
    for i in range(3):
        b.append(arrow(x0 + 70 + i * 30, y0 + 342, 26, angle=-45, vanes=3, head=ACCENT if i == 2 else None))
    b.append(caption(x0 + 40, y0 + 400, "Operator badge"))
    # business card front/back
    x0, y0 = 1130, 240
    b.append(rect(x0 + 6, y0 + 6, 320, 184, STONE, rx=6) + rect(x0, y0, 320, 184, INK, rx=6) +
             arrow(x0 + 160, y0 + 92, 150, fill=PAPER, head=ACCENT))
    y1 = y0 + 220
    b.append(rect(x0 + 6, y1 + 6, 320, 184, STONE, rx=6) + rect(x0, y1, 320, 184, PAPER, rx=6) +
             mb.tile_group(x0 + 22, y1 + 22, 34) + text(x0 + 22, y1 + 112, "Noah Orejuela", 17, 700) +
             text(x0 + 22, y1 + 134, "Red team / CTI", 12, 400) + rect(x0 + 22, y1 + 148, 28, 3, ACCENT) +
             text(x0 + 22, y1 + 168, "github.com/NoahOrejuela/Fletch", 10, 500, font=MONO))
    b.append(caption(x0, y1 + 220, "Business card, back and front"))
    return board(3, "Objects", "The tile and the arrow off the screen", "".join(b))


# -- 04 visual system ------------------------------------------------------------------------------------------------

def icon(kind, x, y, s):
    """Command icons from the same parts: square, arrow, vane."""
    w = max(2.0, s * 0.07)
    frame = rect(x + w / 2, y + w / 2, s - w, s - w, "none", INK, w)
    c = (x + s / 2, y + s / 2)
    if kind == "run":
        return frame + arrow(*c, s * 0.72, head=ACCENT)
    if kind == "bench":
        rings = "".join(f'<circle cx="{c[0]:g}" cy="{c[1]:g}" r="{s * r:g}" fill="none" stroke="{INK}" '
                        f'stroke-width="{w:g}"/>' for r in (0.36, 0.22))
        return frame + rings + f'<circle cx="{c[0]:g}" cy="{c[1]:g}" r="{s * 0.07:g}" fill="{ACCENT}"/>'
    if kind == "improve":
        return frame + arrow(c[0], c[1] + s * 0.04, s * 0.7, angle=-90, vanes=2, head=ACCENT) + \
            rect(x + s * 0.2, y + s * 0.78, s * 0.6, w, INK)
    if kind == "report":
        return (frame + "".join(rect(x + s * 0.24, y + s * (0.28 + i * 0.13), s * (0.52 if i != 3 else 0.3), w, INK)
                                for i in range(4)) + rect(x + s * 0.24, y + s * 0.8, s * 0.16, w, ACCENT))
    if kind == "intel":
        return frame + "".join(rect(x + s * (0.22 + i * 0.16), y + s * 0.24, w, s * 0.52,
                                    ACCENT if i == 2 else INK) for i in range(4))
    if kind == "audit":
        links = "".join(rect(x + s * (0.18 + i * 0.22), y + s * 0.42, s * 0.2, s * 0.16, "none",
                             ACCENT if i == 2 else INK, w) for i in range(3))
        return frame + links
    return frame


def board_system():
    b = []
    # temperament: vane count
    x0, y0 = 80, 200
    b.append(text(x0, y0, "Temperament", 20, 700) + text(x0, y0 + 24, "Vanes count the level", 14))
    for i, lvl in enumerate(("low", "medium", "high")):
        y = y0 + 70 + i * 66
        b.append(arrow(x0 + 90, y, 150, angle=0, vanes=i + 1, head=ACCENT if lvl == "high" else None) +
                 text(x0 + 200, y + 6, lvl, 18, 600, font=MONO))
    # verdict chips
    x0 = 560
    b.append(text(x0, y0, "Verdicts", 20, 700) + text(x0, y0 + 24, "Orange is reserved for what needs a person", 14))
    chips = (("malicious", ACCENT, INK, None), ("suspicious", PAPER, INK, ACCENT), ("benign", PAPER, INK, INK),
             ("unknown", MIST, "#555", STONE))
    for i, (lab, bg, fg, st) in enumerate(chips):
        y = y0 + 52 + i * 52
        b.append(rect(x0, y, 170, 38, bg, st, 2.5, rx=19) + text(x0 + 85, y + 25, lab, 15, 700, fg, "middle", MONO))
    for i, lab in enumerate(("confidence high", "needs review", "verified")):
        y = y0 + 52 + i * 52
        b.append(rect(x0 + 200, y, 190, 38, PAPER, INK, 1.5) + text(x0 + 295, y + 25, lab, 13, 600, anchor="middle", font=MONO))
    # icons
    x0 = 1060
    b.append(text(x0, y0, "Commands", 20, 700) + text(x0, y0 + 24, "Square, arrow, vane, one orange part", 14))
    for i, kind in enumerate(("run", "bench", "improve", "report", "intel", "audit")):
        x, y = x0 + (i % 3) * 150, y0 + 52 + (i // 3) * 130
        b.append(icon(kind, x, y, 76) + text(x + 38, y + 100, kind, 14, 600, anchor="middle", font=MONO))
    # type
    x0, y0 = 80, 520
    b.append(rect(x0, y0, W - 160, 2, STONE))
    b.append(text(x0, y0 + 50, "Type", 20, 700))
    b.append(mb.wordmark_group(x0, y0 + 80, 80) + text(x0, y0 + 196, "Wordmark: Inter Display Bold, letters fused", 13))
    b.append(text(x0 + 470, y0 + 120, "Evidence over assertion.", 46, 700, extra='letter-spacing="-1.2"') +
             text(x0 + 470, y0 + 160, "Headings: Inter Display, tight. Body: Inter, 16 to 18 px, regular.", 17) +
             text(x0 + 470, y0 + 196, '[E2] "DestinationIp=203.0.113.66 DestinationPort=443"', 16, 500, font=MONO) +
             text(x0 + 470, y0 + 220, "Code and evidence: monospace; record ids carry the accent only when cited.", 13))
    # dividers and markers
    x0, y0 = 80, 800
    b.append(text(x0, y0, "Markers", 20, 700))
    b.append(rect(x0, y0 + 30, 90, 6, ACCENT) + rect(x0 + 90, y0 + 32, 360, 2, INK) + text(x0 + 470, y0 + 38, "section rule", 13))
    for i in range(12):
        b.append(f'<path d="M{x0 + i * 30:g},{y0 + 90:g} l12,0 l14,-24 l-12,0 Z" fill="{ACCENT if i == 7 else INK}"/>')
    b.append(text(x0 + 470, y0 + 82, "vane divider", 13))
    b.append(rect(x0 + 760, y0 + 26, 14, 14, ACCENT) + text(x0 + 784, y0 + 38, "list marker, active item", 13) +
             rect(x0 + 760, y0 + 60, 14, 14, INK) + text(x0 + 784, y0 + 72, "list marker", 13))
    b.append(rect(x0 + 1100, y0 + 20, 340, 70, INK) + text(x0 + 1122, y0 + 63, "fletch report build", 18, 700, PAPER, font=MONO) +
             rect(x0 + 1404, y0 + 44, 12, 22, ACCENT))
    return board(4, "Visual system", "Temperament, verdicts, commands, type, markers", "".join(b))


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, fn in (("01-patterns", board_patterns), ("02-product", board_product), ("03-objects", board_objects),
                     ("04-system", board_system)):
        svg_path = OUT / f"{name}.svg"
        svg_path.write_text(fn(), encoding="utf-8")
        subprocess.run(["rsvg-convert", "-w", str(W), "-o", str(OUT / f"{name}.png"), str(svg_path)], check=True)
        svg_path.unlink()  # the PNG is the board; the SVG is regenerated on demand
    print("\n".join(sorted(p.name for p in OUT.iterdir())))


if __name__ == "__main__":
    main()
