#!/usr/bin/env python3
"""Draw the mouse diagrams: tools/mouse_art.py [NAME ...]   (writes lgtech/assets/mice/*.svg)

Original vector art, MIT licensed. Coordinates are in a 400x620 frame with the
body from y=30 to y=590, measured from top-down reference photos so buttons sit
where they do on the real mouse. A point written "x,y!" is a sharp corner;
every other point is passed through smoothly.
"""
from pathlib import Path
import sys

OUT = Path(__file__).resolve().parent.parent / "lgtech" / "assets" / "mice"
DEFS = """<defs>
  <linearGradient id="shell" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3b4048"/><stop offset=".5" stop-color="#24272c"/><stop offset="1" stop-color="#121417"/></linearGradient>
  <linearGradient id="plateL" x1="0" y1="0" x2="1" y2=".9"><stop offset="0" stop-color="#4f5660"/><stop offset=".45" stop-color="#363b43"/><stop offset="1" stop-color="#23262b"/></linearGradient>
  <linearGradient id="plateR" x1="0" y1="0" x2="1" y2=".9"><stop offset="0" stop-color="#434953"/><stop offset=".5" stop-color="#2e3239"/><stop offset="1" stop-color="#1b1e22"/></linearGradient>
  <linearGradient id="palm" x1=".1" y1="0" x2=".8" y2="1"><stop offset="0" stop-color="#3a3f47"/><stop offset=".45" stop-color="#26292f"/><stop offset="1" stop-color="#141619"/></linearGradient>
  <linearGradient id="skirt" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#1b1e22"/><stop offset="1" stop-color="#2d3138"/></linearGradient>
  <linearGradient id="spine" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#16181b"/><stop offset=".5" stop-color="#23262b"/><stop offset="1" stop-color="#101214"/></linearGradient>
  <linearGradient id="gloss" x1="0" y1="0" x2="1" y2=".6"><stop offset="0" stop-color="#08090a"/><stop offset=".45" stop-color="#4a515b"/><stop offset=".55" stop-color="#15171a"/><stop offset="1" stop-color="#08090a"/></linearGradient>
  <linearGradient id="key" x1="0" y1="0" x2=".7" y2="1"><stop offset="0" stop-color="#8b95a2"/><stop offset=".5" stop-color="#5b636e"/><stop offset="1" stop-color="#3b4149"/></linearGradient>
  <linearGradient id="wheel" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#14161a"/><stop offset=".28" stop-color="#626a75"/><stop offset=".5" stop-color="#a3acb8"/><stop offset=".72" stop-color="#626a75"/><stop offset="1" stop-color="#14161a"/></linearGradient>
  <linearGradient id="round" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000" stop-opacity=".75"/><stop offset=".3" stop-color="#000" stop-opacity="0"/><stop offset=".7" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".75"/></linearGradient>
  <linearGradient id="fade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".45"/></linearGradient>
  <radialGradient id="glow"><stop offset="0" stop-color="#00b8fc" stop-opacity=".38"/><stop offset="1" stop-color="#00b8fc" stop-opacity="0"/></radialGradient>
  <pattern id="grip" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(38)"><rect width="8" height="8" fill="#1b1e22"/><path d="M0 0H8" stroke="#343a42" stroke-width="2.4"/></pattern>
  <pattern id="dots" width="13" height="16" patternUnits="userSpaceOnUse"><rect x="2" y="2" width="4" height="7" rx="2" fill="#121417"/><rect x="8.5" y="10" width="4" height="7" rx="2" fill="#121417"/></pattern>
</defs>"""


def points(text):
    out = []
    for word in text.split():
        x, y = word.rstrip("!").split(",")
        out.append((float(x), float(y), word.endswith("!")))
    return out


def path(text, close=True):
    """Catmull-Rom through the points, broken at corners."""
    p = points(text)
    n = len(p)
    d = [f"M{p[0][0]:g} {p[0][1]:g}"]
    for i in range(n if close else n - 1):
        a, b = p[i], p[(i + 1) % n]
        before = p[i - 1] if close or i else a
        after = p[(i + 2) % n] if close or i + 2 < n else b
        if a[2] and b[2]:
            d.append(f"L{b[0]:g} {b[1]:g}")
            continue
        # Limit each handle by its own segment, so uneven spacing cannot overshoot.
        size = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** .5

        def handle(p0, p1):
            run = ((p1[0] - p0[0]) ** 2 + (p1[1] - p0[1]) ** 2) ** .5 or 1
            return (p1[0] - p0[0]) / run * size / 3, (p1[1] - p0[1]) / run * size / 3
        ax, ay = (0, 0) if a[2] else handle(before, b)
        bx, by = (0, 0) if b[2] else handle(a, after)
        d.append(f"C{a[0] + ax:.1f} {a[1] + ay:.1f} {b[0] - bx:.1f} {b[1] - by:.1f} {b[0]:g} {b[1]:g}")
    return "".join(d) + ("Z" if close else "")


def body(text, fill="shell"):
    return (f'<path d="{path(text)}" fill="none" stroke="#000" stroke-width="7" opacity=".5"/>'
            f'<path d="{path(text)}" fill="url(#{fill})" stroke="#7c8694" stroke-width="1.8"/>')


def part(text, fill, rim="#69727e", width=1.1, gap=4):
    """A panel with a dark gap around it and a thin lit rim: this is what makes edges crisp."""
    d = path(text)
    return (f'<path d="{d}" fill="none" stroke="#050607" stroke-width="{gap}"/>'
            f'<path d="{d}" fill="url(#{fill})" stroke="{rim}" stroke-width="{width}"/>')


def key(text):
    return part(text, "key", "#c3ccd8", 1.2)


def flat(text, color, opacity=1):
    return f'<path d="{path(text)}" fill="{color}" opacity="{opacity}"/>'


def seam(text):
    d = path(text, False)
    return (f'<path d="{d}" fill="none" stroke="#050607" stroke-width="3.2"/>'
            f'<path d="{d}" fill="none" stroke="#7c8694" stroke-width=".9" transform="translate(.6 2)" opacity=".7"/>')


def line(text, color="#97a2b0", width=1.2, opacity=.7):
    return f'<path d="{path(text, False)}" fill="none" stroke="{color}" stroke-width="{width}" opacity="{opacity}"/>'


def box(x, y, w, h, r=6, fill="key", rim="#c3ccd8"):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="url(#{fill})" stroke="#050607" stroke-width="5"/>'
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="url(#{fill})" stroke="{rim}" stroke-width="1.2"/>')


def wheel(x, y, w, h, tread="bars", tilt=False, well=7, r=None):
    r = w * .32 if r is None else r
    out = (f'<rect x="{x - well}" y="{y - well}" width="{w + 2 * well}" height="{h + 2 * well}" rx="{r + 5}" fill="#050607" stroke="#59626d" stroke-width="1.2"/>'
           f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="url(#wheel)"/>')
    if tread == "bars":
        out += "".join(f'<path d="M{x + 1} {y + t:.1f}h{w - 2}" stroke="#17191d" stroke-width="3.4"/><path d="M{x + 2} {y + t + 2.4:.1f}h{w - 4}" stroke="#dfe6ee" stroke-width=".8" opacity=".6"/>'
                       for t in [h * (i + .5) / 8 for i in range(8)])
    elif tread == "fine":
        out += "".join(f'<path d="M{x + 3} {y + t}h{w - 6}" stroke="#1d2025" stroke-width="1.7"/>' for t in range(5, int(h) - 2, 5))
    elif tread == "twill":
        out += "".join(f'<path d="M{x + 2} {y + t + 5}L{x + w - 2} {y + t}" stroke="#1d2025" stroke-width="1.8"/>' for t in range(4, int(h) - 6, 5))
    out += f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="url(#round)"/>'
    if tilt:
        m = y + h / 2
        for tip, back in ((x - 34, x - 26), (x + w + 34, x + w + 26)):
            out += f'<path d="M{back} {m - 7}L{tip} {m}L{back} {m + 7}Z" fill="#0a0b0d" stroke="#97a2b0" stroke-width="1"/>'
    return out


def lamp(x, y, r=20, lit=True):
    """Where the light (or badge) is. A plain ring: maker logos are not ours to draw."""
    glow = f'<circle cx="{x}" cy="{y}" r="{r * 2.4}" fill="url(#glow)"/>' if lit else ""
    color = "#35c6ff" if lit else "#59626d"
    return glow + (f'<circle cx="{x}" cy="{y}" r="{r}" fill="none" stroke="#050607" stroke-width="{r * .42 + 3}"/>'
                   f'<circle cx="{x}" cy="{y}" r="{r}" fill="none" stroke="{color}" stroke-width="{r * .42}"/>')


def leds(*spots, width=5):
    return "".join(f'<path d="M{a} {b}L{c} {d}" stroke="#00b8fc" stroke-width="{width + 6}" opacity=".22"/>'
                   f'<path d="M{a} {b}L{c} {d}" stroke="#5ed3ff" stroke-width="{width}"/>' for a, b, c, d in spots)


def cable(x, top=0, bottom=72, w=22):
    ribs = "".join(f'<path d="M{x - w / 2} {y}h{w}" stroke="#050607" stroke-width="3"/>' for y in range(18, bottom - 4, 11))
    return (f'<rect x="{x - 6}" y="{top}" width="12" height="{bottom - top}" fill="#1b1e22" stroke="#4b525c"/>'
            f'<rect x="{x - w / 2}" y="12" width="{w}" height="{bottom - 12}" rx="4" fill="url(#spine)" stroke="#59626d"/>{ribs}')


# -- G502 HERO / Proteus / LIGHTSPEED ------------------------------------------------
def g502(corded=True):
    return [
        cable(222, bottom=76) if corded else "",
        # thumb wing and lower shell
        body("76,262! 58,276 46,294 41,330 37,378 39,402 49,420! 74,449 101,490 122,526 138,558 158,573 184,585 210,589! 213,580 226,575 238,580 241,589! "
             "262,586 290,572 320,546 343,512 356,480 359,447! 363,420! 360,380 356,335 352,285 352,210 348,150 338,100 320,69! 285,42 241,18! 247,72! 199,72! 197,30! 123,71! 112,78! 78,178! 76,225! 73,236!"),
        part("73,268! 57,282 48,302 43,340 40,376 41,398 50,414! 50,370 56,322 71,302!", "grip", "#59626d", 1),
        flat("50,414! 50,370 56,322 71,302! 78,318! 88,330! 98,402! 108,416! 122,446! 100,462! 74,440!", "#25292e"),
        line("56,322 50,372 50,414", "#7c8694", 1, .5),
        # right skirt
        part("321,70! 338,100 348,150 351,210 351,285 355,335 359,380 361,416! 344,408! 329,396! 331,310! 337,240 334,180 328,118!", "skirt", "#4b525c", 1),
        flat("344,408! 361,417! 357,440! 340,424!", "#0a0b0d"), line("344,410! 360,420!", "#c3ccd8", 1.6),
        # left shell under the palm
        part("108,418! 116,440 130,458 168,477 206,489! 215,497 216,520 212,586! 184,582 158,570 140,556 124,524 104,488 78,448 62,430!", "palm", "#4b525c", 1),
        # palm
        part("105,371! 207,334! 255,314! 325,327! 323,404! 344,428 357,450! 354,480 341,510 318,543 288,569 243,587! 239,540 235,512 229,490 219,481! 204,478 164,462 132,440 115,412!", "palm"),
        line("118,374! 208,343! 256,323! 316,334!"),
        flat("216,540! 236,540! 239,583! 226,575 214,583!", "#050607"),
        # primary and secondary plates
        part("123,72! 196,31! 194,90 195,170 199,250 205,301! 129,336! 115,264! 118,180 121,110!", "plateL"),
        part("242,20! 285,44 319,70! 327,118 333,180 336,240 331,308! 256,285! 257,210 254,140 249,84!", "plateR"),
        line("132,76! 190,43!"), line("250,31! 284,51 312,73!"),
        # gloss bands
        part("101,353! 205,303! 207,331! 106,368!", "gloss", "#59626d", 1), part("256,287! 331,310! 325,325! 256,312!", "gloss", "#59626d", 1),
        # spine
        part("199,73! 246,73! 250,95 256,170 257,250 254,312! 208,331! 201,250 196,180 196,110!", "spine", "#4b525c", 1),
        wheel(212, 118, 29, 80, "bars", True),
        box(213, 230, 31, 24, 4, "plateL", "#8b95a2"), '<circle cx="228.500" cy="242" r="5" fill="none" stroke="#c3ccd8" stroke-width="1.4" stroke-dasharray="6 2"/>',
        key("214,269! 244,269! 240,302! 219,306!"),
        # left button bank
        key("112,79! 121,74! 121,112 119,165! 89,157! 100,112!"), line("113,82! 91,155!", "#fff", 1, .5),
        flat("88,160! 117,168! 79,177!", "#050607"),
        key("79,180! 118,171! 116,263! 108,268!"), line("93,177! 113,264!", "#2b2f35", 1.6, 1),
        key("83,202! 74,209! 71,232! 78,222! 89,214!"),
        part("81,219! 89,216! 128,335! 102,349! 93,300!", "plateR", "#59626d", 1),
        leds((95, 288, 98, 280), (100, 308, 104, 297), (105, 331, 109, 317)),
        key("80,227! 73,237! 82,314! 90,321! 98,321! 90,276 85,227!"),
        key("88,329! 98,329! 104,374! 113,410! 108,415! 98,405! 86,338!"),
        lamp(168, 402, 20),
    ]


# -- G502 X family -------------------------------------------------------------------
def g502x():
    return [
        body("66,262! 51,270! 32,404! 41,418! 72,446 92,480 106,515 118,548 142,572 176,585 220,590 262,584 296,568 317,546! 330,528! 346,504 356,470 364,430 368,390 365,350 361,310 361,240 355,190 344,130 334,92 320,68! 312,60! 252,23! 192,35! 126,55! 106,62! 98,92 80,165! 64,250!"),
        part("65,268! 53,275! 35,402! 43,412! 62,428! 100,470! 104,430! 84,340! 78,320!", "grip", "#59626d", 1), flat("65,268! 53,275! 35,402! 41,410! 54,330!", "#0e1012"),
        part("321,72! 333,92 343,130 354,190 360,240 360,310 364,350 366,390 362,430 354,470 344,502 331,524! 311,470! 330,390 347,310 350,250 347,190 336,130!", "skirt", "#4b525c", 1),
        part("93,338! 192,305! 198,336! 258,320! 262,284! 347,254! 346,310 338,362 322,420 300,455 284,464 220,467 170,458 136,446 118,428!", "palm"),
        part("104,430! 118,448 150,466 200,476 288,475 302,488 317,538! 296,565 262,581 220,587 176,582 142,569 121,547 108,512 96,476!", "palm", "#4b525c", 1),
        line("122,440 160,460 210,470 286,469 304,484 318,532", "#97a2b0", 2.6, .6),
        part("127,57! 190,37! 191,120 192,302! 97,335! 106,250 118,140!", "plateL"),
        part("254,25! 311,62! 326,110 341,180 348,252! 262,282! 259,160!", "plateR"),
        line("136,62! 183,47!"), line("262,37! 305,66!"),
        part("194,38! 251,28! 255,130 260,240 259,316! 250,322! 206,336! 197,328! 194,180!", "spine", "#59626d", 1),
        '<path d="M212 83L237 78" stroke="#5ed3ff" stroke-width="4" opacity=".9"/>',
        wheel(211, 120, 28, 84, "twill", True),
        '<rect x="212" y="222" width="29" height="86" rx="9" fill="#050607" stroke="#59626d"/>',
        part("217,229! 236,229! 236,252! 217,260!", "plateL", "#8b95a2", 1, 2), key("217,274! 237,268! 237,298! 217,303!"),
        key("108,64 124,58! 121,100 113,154! 90,149! 98,100!"), flat("90,151! 112,158! 80,167!", "#050607"),
        key("86,168! 111,158! 104,230 97,290! 74,256! 74,232!"),
        key("66,262! 72,262! 84,300! 92,336! 80,326!"), key("84,343! 92,343! 118,424! 108,428! 100,418!"),
        key("52,262! 63,256! 62,272! 58,300! 47,300!"),
        lamp(150, 372, 21, False),
    ]


# -- G604 ----------------------------------------------------------------------------
def g604():
    return [
        body("85,222! 70,244 46,262 30,280 25,310 27,340 36,378 60,408 88,440 103,476 122,518 148,552 182,578 226,590 270,583 312,556 342,516 361,466 370,430 375,380 373,340 367,290 366,220 362,150 352,100 334,68 300,46 254,27! 230,22 206,31! 160,53 124,83 100,116!"),
        flat("72,250 48,266 32,284 28,312 30,340 38,374 62,404 90,436 106,474! 104,420! 86,290! 82,250!", "#2a2e34"),
        part("106,479! 362,440! 340,514 310,553 270,580 226,587 182,575 150,550 124,516!", "palm", "#4b525c", 1),
        part("86,288! 203,270! 252,263! 365,246! 366,290 372,340 373,380 368,428! 362,438! 106,477! 98,400 88,330!", "palm"),
        '<path d="M100 296L203 280V330H262L300 440L112 468Z" fill="url(#dots)" opacity=".9"/>',
        part("101,115! 125,84 160,55 205,33! 205,269! 86,286! 86,222! 104,212 113,196 116,130!", "plateL"),
        part("252,29! 300,48 333,70 351,102 361,150 365,244! 252,261!", "plateR"),
        line("128,92 162,64 197,46"), line("260,42 298,57 326,78"),
        part("207,31! 230,23 251,29! 252,262! 250,300 240,312 228,315 215,312 205,300 205,264!", "spine", "#59626d", 1),
        wheel(215, 122, 27, 78, "bars", True),
        '<rect x="213" y="228" width="29" height="80" rx="14" fill="#050607" stroke="#59626d"/>',
        part("217,240 228,232 238,240 238,258! 217,263!", "plateL", "#8b95a2", 1, 2), part("217,270! 238,265! 238,292 228,303 217,292!", "plateL", "#8b95a2", 1, 2),
        '<circle cx="227" cy="336" r="4" fill="#5ed3ff"/>',
        key("98,117 110,120 115,132 114,160! 87,164! 90,140!"), key("86,169! 113,165! 112,192 104,206 86,216!"),
        # two rows of three thumb buttons, front to back; upper row lies nearest the palm
        key("77,234! 86,230! 88,276! 80,278! 74,250!"), key("82,298! 90,296! 96,340! 88,343!"), key("89,362! 98,359! 108,404! 96,406!"),
        key("63,246! 72,238! 72,282! 66,284! 60,264!"), key("67,302! 77,299! 83,344! 74,346!"), key("76,366! 85,363! 93,408! 84,404!"),
        lamp(310, 315, 20, False),
    ]


# -- G402 ----------------------------------------------------------------------------
def g402():
    return [
        cable(212, bottom=68),
        body("116,84! 100,104 90,130 80,170! 74,236! 66,252 60,300 52,352 51,388 62,428 80,456 96,492 114,532 130,560 168,581 202,589! 232,589! 272,574 306,545 326,502 338,466 347,430 351,390 348,350 341,318 344,260 346,200 341,150 332,108 319,80! 285,48 232,22! 228,66! 197,66! 194,37! 150,60!"),
        part("320,82! 331,108 340,150 344,200 342,260 339,316! 326,318! 329,240 327,160!", "skirt", "#4b525c", 1),
        flat("66,254 61,300 54,352 53,386 64,426 82,454 98,490! 104,430! 84,340! 72,300!", "#24272d"),
        part("106,434! 150,466 200,494! 202,587! 168,578 132,557 116,530 98,490 84,456!", "palm", "#4b525c", 1),
        part("104,342! 196,307! 201,326! 230,326! 236,307! 336,348! 346,372 348,398 344,430 335,466 323,500 304,542 270,571 233,586! 232,506 222,492 190,474 150,450 122,430 110,400!", "palm"),
        part("86,336! 194,279! 196,303! 104,340! 104,400 118,430 150,456 200,484! 228,498! 230,570! 204,566! 203,502! 150,472 104,436 92,390!", "gloss", "#59626d", 1),
        line("120,350! 192,322!"),
        part("119,85! 150,62 192,40! 189,110 188,190 193,276! 87,334! 82,250! 102,226! 108,160!", "plateL"),
        part("234,24! 285,50 318,82! 325,160 327,240 324,318! 240,274! 243,190 239,90!", "plateR"),
        line("128,90 152,71 186,53"), line("242,36 282,57 311,84"),
        part("240,277! 324,320! 341,345! 334,344! 238,302!", "gloss", "#59626d", 1),
        part("197,67! 229,67! 238,100 242,190 238,276 234,324! 201,324! 194,276 189,190 191,110!", "spine", "#59626d", 1),
        wheel(203, 131, 25, 86, "none", False, 6, 11),
        key("115,88! 113,112 107,160! 87,166! 92,132 102,104!"), key("86,172! 105,164! 101,228! 80,234! 80,200!"),
        key("73,240! 80,238! 80,316! 74,322! 67,300 67,270!"), key("74,330! 82,328! 90,370! 97,405! 84,382!"),
        key("56,322! 67,314! 68,356! 58,372! 53,356!"),
        lamp(166, 392, 20),
    ]


# -- G900 / G903 ---------------------------------------------------------------------
def g903(corded=False):
    ribs = "".join(line(t, "#59626d", 1.4, .8) for t in (
        "66,392 72,440 84,480", "82,434 90,480 104,520", "104,466 108,510 122,560", "334,392 328,440 316,480", "318,434 310,480 296,520", "296,466 292,510 278,560"))
    return [
        cable(200, bottom=40) if corded else "",
        body("165,32! 130,52 100,74 84,98 70,130 67,150 68,240 60,300 58,330 64,372 58,420 62,456 74,494 92,526 124,563 160,582 200,590 240,582 276,563 308,526 326,494 338,456 342,420 336,372 342,330 340,300 332,240 333,150 330,130 316,98 300,74 270,52 235,32! 226,28! 174,28!"),
        part("66,326! 150,308! 164,346! 236,346! 250,308! 334,326! 326,370 334,410 336,440 320,494 296,532 262,563 200,583 138,563 104,532 80,494 64,440 66,410 74,370!", "palm"),
        ribs,
        part("164,34! 130,54 102,76 86,100 73,130 70,150 70,212! 80,270! 130,240! 158,164! 163,100!", "plateL"),
        part("236,34! 270,54 298,76 314,100 327,130 330,150 330,212! 320,270! 270,240! 242,164! 237,100!", "plateR"),
        line("108,82 134,63 156,49"), line("292,82 266,63 244,49"),
        part("80,274! 134,240! 152,304! 86,320!", "skirt", "#59626d", 1), part("320,274! 266,240! 248,304! 314,320!", "skirt", "#59626d", 1),
        *(line(t, "#c3ccd8", 1.6, .6) for t in ("98,274! 108,308!", "112,268! 122,304!", "126,264! 134,300!", "302,274! 292,308!", "288,268! 278,304!", "274,264! 266,300!")),
        part("166,33! 175,29! 225,29! 234,33! 238,160! 264,240! 246,322! 224,344! 176,344! 154,322! 136,240! 162,160!", "gloss", "#7c8694", 1),
        part("174,30! 226,30! 228,150! 236,230! 232,290! 220,326! 180,326! 168,290! 164,230! 172,150!", "spine", "#69727e", 1.2),
        wheel(186, 100, 28, 80, "bars", True),
        box(185, 198, 30, 26, 4, "plateL", "#8b95a2"), '<circle cx="200" cy="211" r="5" fill="none" stroke="#c3ccd8" stroke-width="1.4" stroke-dasharray="6 2"/>',
        key("174,246! 196,246! 196,262! 188,282! 182,282! 173,254!"), key("226,246! 204,246! 204,262! 212,282! 218,282! 227,254!"),
        leds((184, 296, 188, 320), (200, 296, 200, 320), (216, 296, 212, 320), width=6),
        key("66,214! 71,232! 84,318! 72,322! 61,322! 60,300 64,262!"), key("61,330! 71,330! 98,420! 84,408 70,384 62,352!"),
        key("334,214! 329,232! 316,318! 328,322! 339,322! 340,300 336,262!"), key("339,330! 329,330! 302,420! 316,408 330,384 338,352!"),
        lamp(200, 458, 20),
    ]


# -- G Pro Wireless, Superlight, Pro X 2 ---------------------------------------------
def gpro(sides=2, lit=False):
    outline = "200,28! 160,36 118,50 92,66 79,82! 72,92 65,115 63,150 64,240 68,310 65,350 60,390 59,425 63,465 74,506 90,535 116,562 150,581 200,590 250,581 284,562 310,535 326,506 337,465 341,425 340,390 335,350 332,310 336,240 337,150 335,115 328,92 321,82! 308,66 282,50 240,36!"
    left = [key("63,206! 69,206! 73,240 74,274! 66,276! 64,240!"), key("66,290! 74,288! 77,364! 70,370! 65,350!")]
    right = [key("337,206! 331,206! 327,240 326,274! 334,276! 336,240!"), key("334,290! 326,288! 323,364! 330,370! 335,350!")]
    return [
        body(outline),
        part("88,284! 312,284! 322,330 326,390 330,430 324,475 312,508 292,540 250,570 200,580 150,570 108,540 88,508 76,475 70,430 74,390 78,330!", "palm", "#3b414a", .8, 1),
        part("199,30! 160,38 118,52 93,68 79,84! 76,130 80,210 88,268 97,281! 199,281!", "plateL"),
        part("201,30! 240,38 282,52 307,68 321,84! 324,130 320,210 312,268 303,281! 201,281!", "plateR"),
        line("92,82 120,62 160,47 192,39"), line("208,39 240,47 280,62 306,82"),
        wheel(187, 96, 26, 84, "fine"),
        *left, *(right if sides == 2 else ()),
        "".join(f'<circle cx="200" cy="{y}" r="3.6" fill="#5ed3ff"/>' for y in ((297, 315, 333) if lit else (315,))),
        lamp(200, 452, 21, lit),
    ]


# -- G403 / G703 / G603 --------------------------------------------------------------
def g703(corded=False, lit=True):
    return [
        cable(207, bottom=40) if corded else "",
        body("181,28! 140,39 100,55 76,68 67,80! 60,96 57,120 59,165 62,200 66,290! 62,340 60,362 51,395 47,430 48,465 58,502 76,536 104,564 146,583 195,590 240,583 286,560 314,528 332,488 341,440 346,360 350,260 354,170 351,120 345,96 336,84! 326,70 295,53 232,30! 231,36! 182,36!"),
        part("66,82! 63,120 66,180 78,250 96,340 104,410! 88,450! 62,498! 52,462 50,430 54,396 63,364 66,290 60,180 60,116!", "skirt", "#4b525c", 1),
        part("337,90! 341,130 336,190 322,270 300,350 284,418! 298,456! 316,512! 330,486 338,440 343,360 347,260 351,170 348,120!", "skirt", "#4b525c", 1),
        part("86,280! 180,237! 232,237! 320,281! 302,350 286,418! 300,458! 314,514! 284,554 240,576 195,583 146,576 106,557 80,530 64,500! 90,452! 106,410! 98,340!", "palm"),
        part("180,31! 140,42 100,58 77,72 69,84! 67,120 70,180 85,277! 179,234!", "plateL"),
        part("234,33! 295,56 325,74 336,90! 339,130 334,190 321,278! 235,234!", "plateR"),
        line("80,84 104,68 142,53 172,45"), line("242,47 292,66 324,86"),
        part("183,37! 231,37! 234,120 234,240 226,266 207,278 189,266 180,240 181,120!", "spine", "#59626d", 1),
        wheel(192, 98, 30, 90, "fine", False, 6, 8), '<path d="M207 100V186" stroke="#5ed3ff" stroke-width="5"/>' if lit else "",
        key("195,223! 220,223! 219,248 207,264 196,248!"),
        key("61,182! 66,182! 72,278! 66,280! 62,240!"), key("66,298! 72,298! 80,404 76,410 66,394 63,350!"),
        lamp(194, 427, 23, lit),
    ]


# -- G102 / G203 / G Pro (wired) / G304 / G305 ---------------------------------------
def g203(corded=True, lit=True):
    end = 264 if corded else 290
    return [
        cable(205, bottom=32) if corded else "",
        body("180,28! 84,73! 74,82 66,115 60,160 54,210 51,290 53,370 56,410 64,450 80,494 104,536 138,570 172,585 204,590 238,584 272,570 304,536 330,490 346,440 354,390 357,320 355,240 350,180 344,130 338,90 324,73! 228,28!"),
        part("53,300! 180,240! 228,240! 355,300! 356,340 352,390 344,440 328,488 302,533 270,566 238,580 204,585 172,581 140,566 106,533 82,492 66,448 58,408 54,360!", "palm"),
        part("179,31! 84,76! 70,130 62,200 58,292! 178,237!", "plateL"), part("229,31! 324,76! 338,130 344,200 348,292! 229,237!", "plateR"),
        line("92,82! 172,44!"), line("236,44! 316,82!"),
        part(f"183,30! 226,30! 227,120 227,{end - 24}! 220,{end - 8} 204,{end + 2} 188,{end - 8} 181,{end - 24}! 181,120!", "spine", "#59626d", 1),
        wheel(187, 92, 34, 88, "fine", False, 3, 5), '<path d="M204 93V179" stroke="#14161a" stroke-width="3"/>',
        box(193, 209, 22, 40 if corded else 35, 10), "" if corded else '<circle cx="204" cy="264" r="4.500" fill="#5ed3ff"/>',
        key("48,212! 57,212! 55,282! 46,282! 45,250!"), key("44,302! 54,302! 55,374! 48,374 45,350!"),
        lamp(204, 508 if corded else 452, 21, lit),
    ]


# -- G302 / G303 / G303 Shroud -------------------------------------------------------
def g302(shroud=False):
    return [
        "" if shroud else cable(205, bottom=52),
        body("181,29! 140,42 108,62 90,88 76,125 64,175 54,205! 48,240 42,280 42,350 52,400 72,460 96,518 122,564 138,580! 170,588 204,590 238,588 270,578! 288,560 314,510 336,455 358,400 366,350 365,300 360,250 352,195 340,140 328,95 312,66 284,48 227,29! 226,50! 182,50!"),
        part("42,372! 52,408 72,462 96,520 120,562! 104,520! 84,460 64,405!", "grip", "#59626d", 1), part("363,372! 354,408 334,460 312,512 290,556! 304,516! 324,460 342,405!", "grip", "#59626d", 1),
        part("47,282! 180,206! 226,206! 358,282! 362,320 358,360 344,404 324,458 300,512 272,556 262,572! 204,580 146,572! 134,556 110,512 84,458 62,404 48,360 45,320!", "palm"),
        part("180,32! 140,45 110,65 92,90 78,128 66,178 50,278! 179,203!", "plateL"), part("228,32! 284,51 310,69 325,97 338,142 350,197 357,278! 228,203!", "plateR"),
        line("104,84 114,72 142,56 172,46"), line("236,46 282,62 304,80"),
        part("184,51! 224,51! 225,200 226,366! 220,378 204,385 188,378 180,366! 181,200!", "spine", "#59626d", 1),
        wheel(186, 112, 37, 86, "none", False, 4, 13), line("204,116! 204,194!", "#e8eef5", 3, .35),
        box(193, 236, 22, 66, 8), '<circle cx="204" cy="78" r="4" fill="#5ed3ff"/>' if shroud else "",
        key("52,206! 58,206! 48,282! 39,284! 42,240!"), key("37,302! 46,302! 45,340 49,378! 38,366 34,335!"),
        lamp(204, 524, 21, not shroud),
    ]


# -- G705 ----------------------------------------------------------------------------
def g705():
    return [
        body("209,25 160,31 122,50 95,78 72,116 58,155 49,190 44,236! 36,244 34,285 38,302 35,330 32,362 23,395 22,440 32,478 56,514 92,554 140,580 205,590 270,581 316,552 346,504 364,445 374,385 378,310 376,235 369,180 358,135 342,98 318,68 285,44 250,30"),
        part("44,316 60,302 130,294 210,292 290,294 354,302 372,316! 372,380 360,445 340,502 308,546 264,572 205,580 146,568 104,536 74,486 54,420 46,360!", "palm"),
line("48,352 56,420 76,480 108,526 152,556 206,567 262,556 306,528 338,482 358,420 370,340", "#00b8fc", 16, .16), line("48,352 56,420 76,480 108,526 152,556 206,567 262,556 306,528 338,482 358,420 370,340", "#5ed3ff", 5, .85),
        part("208,28! 162,34 126,54 99,81 77,119 62,157 53,196 47,262 58,280! 78,282! 160,258 178,244 183,220! 183,90! 208,86!", "plateL"),
        part("210,28! 250,33 283,47 315,70 338,100 354,137 365,181 372,236 371,262 362,278! 336,280! 260,258 243,244 237,220! 237,90! 210,86!", "plateR"),
        line("100,96 128,68 164,48 200,41"), line("218,41 250,46 280,60 308,82 328,106"),
        part("183,92! 237,92! 237,220 243,244 260,258! 300,272! 210,288! 120,272! 160,258 178,244 183,220!", "spine", "#4b525c", 1),
        wheel(193, 96, 34, 84, "fine", False, 7, 13), box(198, 204, 22, 43, 10),
        key("43,240! 52,238! 48,286! 38,292! 35,270!"), key("38,312! 48,308! 48,362! 38,366! 34,340!"),
        lamp(210, 450, 21, False),
    ]


SHAPES = {
    "g502": ("Eleven-button corded mouse", lambda: g502()), "g502-wireless": ("Eleven-button wireless mouse", lambda: g502(False)),
    "g502x": ("Eleven-button mouse with hybrid wheel", g502x), "g604": ("Thirteen-button mouse", g604), "g402": ("Eight-button mouse", g402),
    "g900": ("Ambidextrous eleven-button corded mouse", lambda: g903(True)), "g903": ("Ambidextrous eleven-button mouse", g903),
    "gpro-wireless": ("Ambidextrous wireless mouse", lambda: gpro(2, True)), "superlight": ("Lightweight wireless mouse", lambda: gpro(1)),
    "g403": ("Six-button corded mouse", lambda: g703(True)), "g703": ("Six-button wireless mouse", g703), "g603": ("Six-button wireless mouse, no lights", lambda: g703(False, False)),
    "g203": ("Compact six-button corded mouse", g203), "g305": ("Compact six-button wireless mouse", lambda: g203(False, False)),
    "g302": ("Compact six-button corded mouse, wide", g302), "g303-shroud": ("Compact wireless mouse, wide", lambda: g302(True)),
    "g705": ("Small six-button wireless mouse", g705),
}


def svg(title, parts):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 620" width="400" height="620">\n<title>{title}, top view</title>\n'
            f'<!-- Original artwork for LGTECH, MIT licensed. Generated by tools/mouse_art.py. -->\n{DEFS}\n'
            '<g stroke-linejoin="round" stroke-linecap="round">\n' + "\n".join(p for p in parts if p) + "\n</g>\n</svg>\n")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for shape in sys.argv[1:] or SHAPES:
        name, draw = SHAPES[shape]
        (OUT / f"{shape}.svg").write_text(svg(name, draw()))
