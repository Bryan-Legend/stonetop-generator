"""Preview cards (Open Graph / search thumbnails) and the favicons.

Every page gets two images, drawn here from the page the build has just
written, never from artwork (the books' illustrations are © Lucie Arnoux and
are not published):

* ``cards/<code>/<slug>.png`` — 1200×630, the link preview Discord,
  Slack, Reddit and Facebook show, and Google's 16:9. A wine band carrying
  the standing stone and the edition's name, then the book and section, the
  page's title and its opening paragraphs, cut with "…" where they run out
  of room. Text is never shrunk to fit; titles are.
* ``cards/<code>/<slug>-square.png`` — 800×800, Google's 1:1, offered as
  the page's ``primaryImageOfPage``. A thumbnail is small, so it carries the
  title alone, large. Google chooses the image; it may still take the wide one.

Rendering every page in every language takes a while and the images change
only when a page's title or opening text does, so this runs under
``--cards`` only. ``cards/manifest.json`` records a hash of each
card's inputs, so a run redraws only what moved. A build without
``--cards`` still points every page at its cards when they exist
(``card_urls``), and falls back to the favicon when they do not.

Size matters here: ~3,900 pages × 2 images go into the repo and onto GitHub
Pages (1 GB cap), so the images are 48-colour PNGs (``PALETTE``) — text is
indistinguishable from full colour, and the band's gradient shows steps only
up close — squeezed by oxipng when it is installed (``pip install
pyoxipng``): ~57 KB a page for the pair, ~210 MB for the site.

Fonts: the wiki's own (``site/css/fonts``) for Latin and Cyrillic; the
system's for Japanese, Korean and Chinese (Yu Gothic, Malgun Gothic,
Microsoft YaHei / JhengHei on Windows, Noto Sans CJK elsewhere). A language
whose font is missing gets no cards, and says so.
"""
from __future__ import annotations

import hashlib
import html
import io
import json
import os
import re
from html.parser import HTMLParser
from pathlib import Path

from . import REPO_ROOT

# Bump when the design changes: every card is redrawn.
DESIGN_VERSION = 8  # 8: the logo's gold on the type, the emblem and the stone; 7: the stone at the foot in the favicon's gradient and shadow; 4: the wide card is the painting under a scrim, a JPEG; 5: the home card's scrim; 6: the square's title in the gradient

CARDS_DIR = "cards"
MANIFEST = "manifest.json"
WIDE = (1200, 630)
SQUARE = (800, 800)
SS = 2  # supersampling
# Colours per card. 16 bands the wine gradient into three stripes, 32 into
# six; 48 leaves steps only up close, at ~57 KB a page (64: ~63 KB).
PALETTE = 48

BG_PAGE = (16, 14, 14)
HEAD = (207, 190, 162)
BODY = (186, 170, 152)
MUTED = (159, 132, 117)
ANSWER = (196, 103, 127)
WINE = (93, 20, 43)
WINE_DEEP = (65, 13, 30)
# The favicon's wine is a touch brighter than the band's, to hold at 16px.
FAV_WINE = (110, 20, 44)
FAV_STONE = (244, 232, 210)

_STATE: dict = {"out": None, "enabled": False, "existing": None}


# ------------------------------------------------------------------ paths

def configure(out: Path, enabled: bool) -> None:
    """Called once per build (and per render worker) before any page."""
    _STATE["out"] = Path(out)
    _STATE["enabled"] = bool(enabled)
    _STATE["existing"] = None


def _existing() -> set[str]:
    if _STATE["existing"] is None:
        found: set[str] = set()
        root = _STATE["out"] / CARDS_DIR if _STATE["out"] else None
        if root and root.is_dir():
            for ext in ("*.png", "*.jpg"):
                for p in root.rglob(ext):
                    found.add(p.relative_to(_STATE["out"]).as_posix())
        _STATE["existing"] = found
    return _STATE["existing"]


def page_key(path: str) -> tuple[str, str]:
    """(language code, slug) of a page from its path off the wiki root."""
    path = path.strip("/")
    code, _, rest = path.rpartition("/")
    slug = rest[:-5] if rest.endswith(".html") else rest
    return code or "en", slug or "index"


def card_files(code: str, slug: str) -> dict[str, str]:
    base = f"{CARDS_DIR}/{code}/{slug}"
    # One card a page: the wide one, a painting (JPEG). The square (Google's
    # 1:1 thumbnail) was dropped 2026-12-14 — a page's key art is offered to
    # Google instead — and the next --cards run sweeps the old files.
    return {"wide": base + ".jpg"}


def card_urls(path: str, base_url: str) -> dict[str, str] | None:
    """Absolute URLs of a page's cards, or None when it has none (yet).

    Under ``--cards`` every page that can be drawn will be, after the pages
    are written; otherwise only what is already on disk counts.
    """
    if _STATE["out"] is None:
        return None
    code, slug = page_key(path)
    files = card_files(code, slug)
    if _STATE["enabled"]:
        if not language_ready(code):
            return None
    elif not all(f in _existing() for f in files.values()):
        return None
    base = base_url.rstrip("/")
    return {k: f"{base}/{v}" for k, v in files.items()}


# ------------------------------------------------------------------ fonts

_WIN_FONTS = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
_NOTO = [Path("/usr/share/fonts/opentype/noto"), Path("/usr/share/fonts/noto-cjk")]
# (bold, regular) candidates per CJK language; Noto's collection index per
# region (JP 0, KR 1, SC 2, TC 3).
_CJK = {
    "ja": ([("YuGothB.ttc", 0), ("meiryob.ttc", 0)], [("YuGothM.ttc", 0), ("meiryo.ttc", 0)], 0),
    "ko": ([("malgunbd.ttf", 0)], [("malgun.ttf", 0)], 1),
    "zh-Hans": ([("msyhbd.ttc", 0)], [("msyh.ttc", 0)], 2),
    "zh-Hant": ([("msjhbd.ttc", 0)], [("msjh.ttc", 0)], 3),
}
_SYMBOL = [("seguisym.ttf", 0)]
_FONT_CACHE: dict = {}


def _font_dir() -> Path:
    out = _STATE["out"] or (REPO_ROOT / "site")
    return Path(out) / "css" / "fonts"


def _find(cands: list[tuple[str, int]]) -> tuple[Path, int] | None:
    for name, idx in cands:
        p = _WIN_FONTS / name
        if p.is_file():
            return p, idx
    return None


def _cjk_font(code: str, bold: bool) -> tuple[Path, int] | None:
    if code not in _CJK:
        return None
    b, r, noto_idx = _CJK[code]
    hit = _find(b if bold else r)
    if hit:
        return hit
    for d in _NOTO:
        p = d / ("NotoSansCJK-Bold.ttc" if bold else "NotoSansCJK-Regular.ttc")
        if p.is_file():
            return p, noto_idx
    return None


def language_ready(code: str) -> bool:
    return code not in _CJK or (
        _cjk_font(code, True) is not None and _cjk_font(code, False) is not None
    )


class _Face:
    """One font at one size, with the set of characters it can draw."""

    def __init__(self, path: Path, size: int, index: int = 0, wght: int | None = None):
        from PIL import ImageFont

        self.font = ImageFont.truetype(str(path), size * SS, index=index)
        if wght is not None:
            try:
                self.font.set_variation_by_axes([wght])
            except Exception:  # pragma: no cover - not a variable font
                pass
        key = (str(path), index)
        if key not in _FONT_CACHE:
            from fontTools.ttLib import TTFont

            tt = TTFont(str(path), fontNumber=index, lazy=True)
            _FONT_CACHE[key] = set(tt.getBestCmap() or {})
        self.cmap = _FONT_CACHE[key]


class Chain:
    """A font with fallbacks: each character is drawn in the first face that
    has it (Awery has no em dash; nothing Latin has kana)."""

    def __init__(self, faces: list[_Face]):
        self.faces = faces

    def runs(self, s: str) -> list[tuple[_Face, str]]:
        out: list[tuple[_Face, str]] = []
        for ch in s:
            face = next((f for f in self.faces if ord(ch) in f.cmap), None)
            if face is None:
                if ch.isspace():
                    face = self.faces[0]
                else:
                    continue  # a glyph nobody has: leave it out, not a box
            if out and out[-1][0] is face:
                out[-1] = (face, out[-1][1] + ch)
            else:
                out.append((face, ch))
        return out

    def width(self, s: str) -> float:
        return sum(f.font.getlength(t) for f, t in self.runs(s)) / SS

    def draw(self, d, x: float, baseline: float, s: str, fill) -> None:
        cx = x * SS
        for f, t in self.runs(s):
            d.text((cx, baseline * SS), t, font=f.font, fill=fill, anchor="ls")
            cx += f.font.getlength(t)


def _chain(code: str, kind: str, size: int) -> Chain:
    key = (code, kind, size)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    fd = _font_dir()
    faces: list[_Face] = []
    if kind == "title":
        faces.append(_Face(fd / "awery-smallcaps.woff2", size))
        faces.append(_Face(fd / "vollkorn-variable.woff2", size, wght=600))
    elif kind == "body":
        faces.append(_Face(fd / "vollkorn-variable.woff2", size, wght=400))
    else:  # label
        faces.append(_Face(fd / "source-sans-3-latin-600-normal.woff2", size))
        faces.append(_Face(fd / "vollkorn-variable.woff2", size, wght=600))
    cjk = _cjk_font(code, kind != "body")
    if cjk:
        faces.append(_Face(cjk[0], size, index=cjk[1]))
    sym = _find(_SYMBOL)
    if sym:
        faces.append(_Face(sym[0], size, index=sym[1]))
    ch = Chain(faces)
    _FONT_CACHE[key] = ch
    return ch


# --------------------------------------------------------------- wrapping

def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (
        0x3000 <= o <= 0x9FFF or 0xAC00 <= o <= 0xD7AF or 0xF900 <= o <= 0xFAFF
        or 0xFF00 <= o <= 0xFFEF or 0x1100 <= o <= 0x11FF
    )


# Never at the start of a line / never at the end of one.
_NO_START = set("、。，．・：；？！）」』】〕》〉ー々ぁぃぅぇぉっゃゅょァィゥェォッャュョ,.;:!?)]}…%")
_NO_END = set("（「『【〔《〈([{")


def _breaks(s: str) -> list[int]:
    """Indices a line may break at: after a space, or between CJK letters."""
    out = []
    for i in range(1, len(s)):
        a, b = s[i - 1], s[i]
        if a == " ":
            out.append(i)
        elif a == "-" and i > 1 and s[i - 2].isalpha() and b.isalpha():
            out.append(i)  # after a compound's hyphen: "Dunkelwandler-" / "Umhang"
        elif (_is_cjk(a) or _is_cjk(b)) and not a.isspace() and not b.isspace():
            if b not in _NO_START and a not in _NO_END:
                out.append(i)
    out.append(len(s))
    return out


def wrap(s: str, chain: Chain, width: float) -> list[str]:
    s = " ".join(s.split())
    lines: list[str] = []
    start = 0
    while start < len(s):
        last_fit = None
        for b in _breaks(s[start:]):
            seg = s[start:start + b].strip()
            if chain.width(seg) <= width:
                last_fit = b
            else:
                break
        if last_fit is None:  # one word wider than the line: let it overflow
            last_fit = next(iter(_breaks(s[start:])))
        lines.append(s[start:start + last_fit].strip())
        start += last_fit
        while start < len(s) and s[start] == " ":
            start += 1
    return lines


def _ellipsize(line: str, chain: Chain, width: float) -> str:
    line = line.rstrip(" .,;:、。，")
    while line and chain.width(line + "…") > width:
        cut = _breaks(line)
        cut = [c for c in cut if c < len(line)]
        line = line[: cut[-1]].rstrip(" .,;:、。，") if cut else line[:-1]
    return line + "…"


def fit_title(code: str, title: str, width: float, max_lines: int, sizes) -> tuple[Chain, int, list[str]]:
    """The largest size at which the title fits ``max_lines``. A single word
    wider than the line ("Acknowledgements" on the square card) keeps
    shrinking past the listed sizes, down to half the smallest; only then is
    what does not fit cut with "…"."""
    sizes = list(sizes)
    floor = sizes[-1] // 2
    while sizes[-1] * 0.92 >= floor:
        sizes.append(int(sizes[-1] * 0.92))
    for sz in sizes:
        ch = _chain(code, "title", sz)
        lines = wrap(title, ch, width)
        if len(lines) <= max_lines and all(ch.width(l) <= width for l in lines):
            return ch, sz, lines
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _ellipsize(lines[-1], ch, width)
    lines = [l if ch.width(l) <= width else _ellipsize(l, ch, width) for l in lines]
    return ch, sz, lines


# ------------------------------------------------------------------ stone

# The standing stone from images/favicon.svg, in its own 32-unit box.
_MENHIR = [(5.6, 2.2), (10.6, 3.4), (12.6, 31.6), (8.2, 34.2), (3.4, 31.4), (4.6, 7.2)]


def menhir(x: float, y: float, h: float) -> list[tuple[float, float]]:
    pts = [(3.92 + 1.51 * px, -0.489 + 0.906 * py) for px, py in _MENHIR]
    minx = min(p[0] for p in pts)
    miny = min(p[1] for p in pts)
    k = h / (max(p[1] for p in pts) - miny)
    return [((px - minx) * k + x, (py - miny) * k + y) for px, py in pts]


def menhir_width(h: float) -> float:
    return max(p[0] for p in menhir(0, 0, h))


# ------------------------------------------------------------------ cards

def _canvas(w: int, h: int, band: int):
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (w * SS, h * SS), BG_PAGE)
    d = ImageDraw.Draw(img)
    for i in range(band * SS):
        t = i / (band * SS)
        d.line([(i, 0), (i, h * SS)],
               fill=tuple(int(a + (b - a) * t) for a, b in zip(WINE, WINE_DEEP)))
    return img, d


def _stone(d, band: int, top: float, h: float) -> None:
    d.polygon([(px * SS, py * SS) for px, py in menhir((band - menhir_width(h)) / 2, top, h)],
              fill=HEAD)


def _paint_stone(img, x: float, top: float, h: float) -> None:
    """The stone as the sidebar's title wears it — the logo's gold over a
    soft drop shadow — painted onto a card at (x, top), ``h`` tall (logical
    px)."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    pad = round(h * SS * 0.4)
    W = round(menhir_width(h) * SS) + 2 * pad
    H = round(h * SS) + 2 * pad
    shape = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shape).polygon(
        [(px * SS + pad, py * SS + pad) for px, py in menhir(0, 0, h)], fill=255)
    grad = Image.new("RGB", (1, H))
    for y in range(H):
        t = min(1.0, max(0.0, (y - pad) / (h * SS)))
        grad.putpixel((0, y), _gradient_at(GOLD, t))
    stone = grad.resize((W, H))
    shadow = ImageChops.offset(shape, 0, round(h * SS * 0.04)).filter(
        ImageFilter.GaussianBlur(h * SS * 0.05))
    at = (round(x * SS) - pad, round(top * SS) - pad)
    img.paste((0, 0, 0), at, shadow.point(lambda v: round(v * FAV_SHADOW)))
    img.paste(stone, at, shape)


def _band_label(d, code: str, lines: list[str], band: int, y: float) -> None:
    """The edition's name under the stone: the game's name, then the rest
    smaller, each shrunk to fit the band."""
    for i, (s, size) in enumerate(zip(lines, (46, 32))):
        while size > 14:
            ch = _chain(code, "title", size)
            if ch.width(s) <= band - 36:
                break
            size -= 2
        ch.draw(d, (band - ch.width(s)) / 2, y + size * 0.8, s, HEAD)
        y += size * 1.15


def _encode(img, size: tuple[int, int], colors: int = PALETTE, dither: bool = False) -> bytes:
    from PIL import Image

    img = img.resize(size, Image.LANCZOS)
    q = img.quantize(
        colors,
        method=Image.Quantize.MEDIANCUT,
        dither=Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE,
    )
    b = io.BytesIO()
    q.save(b, "PNG", optimize=True)
    data = b.getvalue()
    try:
        import oxipng

        data = oxipng.optimize_from_memory(data, level=4)
    except ImportError:
        pass
    return data


# A playbook's card carries its class's token (tokens.json "<slug>#class"),
# read off the page's title: standing at the card's right, the text column
# narrowed beside it. The figure's colours need more of the palette than the
# wine gradient does.
TOKEN_COLORS = 128
# The logo's gold, cap line to foot, as (where, colour) stops: the wordmark's,
# the headings' and the icons' in css/wiki.css (.home-wordmark .home-name,
# --head-gradient). Keep the two in step.
GOLD = (
    (0.0, (253, 244, 234)),
    (0.10, (247, 235, 224)),
    (0.28, (222, 208, 183)),
    (0.51, (204, 190, 159)),
    (0.74, (191, 174, 138)),
    (1.0, (179, 161, 118)),
)
GOLD_MID = GOLD[3][1]  # for type too small to carry the run
SQUARE_COLORS = 64


def _token(job: dict, right: float, bottom: float, h: float) -> tuple:
    """Paste the job's token, its foot at ``bottom``, its right edge at
    ``right``, ``h`` tall (logical px). Returns (img_or_None, width)."""
    path = job.get("token")
    if not path:
        return None, 0
    from PIL import Image

    try:
        t = Image.open(path).convert("RGBA")
    except OSError:
        return None, 0
    bbox = t.getbbox()
    if bbox:
        t = t.crop(bbox)
    w = h * t.width / t.height
    t = t.resize((round(w * SS), round(h * SS)), Image.LANCZOS)
    return t, w


# A major arcanum's card carries its emblem (generator/arcana.py sets the
# icon's outline into the page): at the card's right, filled with the same
# gradient as the title. Drawing an SVG outline takes PyMuPDF — the build
# already has it for the extractor; without it the card simply has no emblem.
_EMBLEM_RE = re.compile(
    r'<div class="arcana-art"><svg class="arcana-icon" viewBox="([^"]+)"[^>]*>(.*?)</svg>',
    re.S,
)


def _emblem(job: dict, size: float, stops, shadow: bool = False):
    """The job's emblem ``size`` logical px square as an RGBA image (and its
    soft shadow, for a card with a painting behind it), or (None, None)."""
    em = job.get("emblem")
    if not em:
        return None, None
    try:
        import fitz
        from PIL import Image, ImageFilter
    except ImportError:
        return None, None
    box, shapes = em
    px = round(size * SS)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{box}" width="{px}" height="{px}">'
        + "".join(f'<path fill="#000" d="{d}"/>' for d in shapes)
        + "</svg>"
    )
    try:
        doc = fitz.open(stream=svg.encode("utf-8"), filetype="svg")
        pix = doc[0].get_pixmap(alpha=True)
    except Exception:
        return None, None
    alpha = Image.frombytes("RGBA", (pix.width, pix.height), pix.samples).split()[3]
    if alpha.size != (px, px):
        alpha = alpha.resize((px, px), Image.LANCZOS)
    box_ = alpha.getbbox()
    if not box_:
        return None, None
    fill = Image.new("RGB", (px, px), GOLD_MID)
    h = box_[3] - box_[1]
    fill.paste(_gradient_column(stops, h).resize((px, h)), (0, box_[1]))
    fill.putalpha(alpha)
    dark = None
    if shadow:
        pad = 24 * SS
        dark = Image.new("RGBA", (px + 2 * pad, px + 2 * pad), (0, 0, 0, 0))
        soft = Image.new("L", dark.size, 0)
        soft.paste(alpha, (pad, pad))
        soft = soft.filter(ImageFilter.GaussianBlur(9 * SS)).point(lambda v: min(255, int(v * 1.5)))
        dark.putalpha(soft)
    return fill, dark


def _paste(img, t, x: float, y: float) -> None:
    img.paste(t, (round(x * SS), round(y * SS)), t)


WIDE_QUALITY = 62  # more of the painting shows than at first; 62 holds ~80 KB a card
CARD_BODY = (226, 218, 206)


def _encode_jpeg(img, size: tuple[int, int]) -> bytes:
    from PIL import Image

    b = io.BytesIO()
    img.resize(size, Image.LANCZOS).save(
        b, "JPEG", quality=WIDE_QUALITY, optimize=True, progressive=True
    )
    return b.getvalue()


def draw_wide(job: dict) -> bytes:
    """A page's wide card: the home page's painting under a scrim solid over
    the text column, the book · hub line, the title in the headings'
    gradient, the page's opening paragraphs, and the edition's name with the
    stone at the foot. A playbook's class token stands at the right."""
    code = job["code"]
    w, h = WIDE
    margin = 64
    tw = 700
    if job.get("art"):
        # The home card's own scrim, so every card shows as much of the painting.
        img, d = _home_canvas(job, w, h, 1.0, 245, 20, 150)
    else:  # no painting on disk: the page colour
        from PIL import Image, ImageDraw

        img = Image.new("RGB", (w * SS, h * SS), BG_PAGE)
        d = ImageDraw.Draw(img)
    x = margin
    tok, tok_w = _token(job, w - margin, h - margin, 360)
    if tok is not None:
        tok_w = min(tok_w, 300)
        _paste(img, tok, w - margin + 20 - tok_w, h - 360 - margin + 10)
    em_size = 300
    em, em_shadow = _emblem(job, em_size, GOLD, shadow=True)
    if em is not None:
        ex, ey = w - margin - 28 - em_size, (h - em_size) / 2 - 6
        if em_shadow is not None:
            _paste(img, em_shadow, ex - 24, ey - 24 + 6)
        _paste(img, em, ex, ey)
    y = margin - 8
    if job["kicker"]:
        lab = _chain(code, "label", 22)
        lab.draw(d, x, y + 18, _ellipsize_fit(job["kicker"].upper(), lab, tw), ANSWER)
    ch, sz, lines = fit_title(code, job["title"], tw, 3, (80, 72, 64, 58, 52, 46))
    y = margin + 32
    for ln in lines:
        _draw_gradient(img, ch, x, y + sz * 0.8, ln, GOLD)
        y += sz * 1.06
    y += 20

    # The edition, with the stone, along the foot.
    foot = h - margin + 14
    eh = 30
    _paint_stone(img, x, foot - eh + 2, eh)
    ed = _chain(code, "title", 26)
    ed.draw(d, x + menhir_width(eh) + 12, foot - 3, _ellipsize_fit(job["edition"], ed, tw - 40), GOLD_MID)

    cjk = code in _CJK
    size = 29 if cjk else 31
    body = _chain(code, "body", size)
    lead = size * (1.6 if cjk else 1.42)
    gap = lead * 0.45
    bottom = foot - eh - 14
    paras = job["paras"]
    done = False
    for pi, p in enumerate(paras):
        plines = wrap(p, body, tw)
        for li, ln in enumerate(plines):
            more = li < len(plines) - 1 or pi < len(paras) - 1
            if y + lead * 2 > bottom and more:
                body.draw(d, x, y + size, _ellipsize(ln, body, tw), CARD_BODY)
                done = True
                break
            body.draw(d, x, y + size, ln, CARD_BODY)
            y += lead
        if done:
            break
        y += gap
        if y + lead > bottom:
            break
    return _encode_jpeg(img, WIDE)


def _ellipsize_fit(s: str, chain: Chain, width: float) -> str:
    return s if chain.width(s) <= width else _ellipsize(s, chain, width)


def draw_square(job: dict) -> bytes:
    code = job["code"]
    n = 1200  # drawn at the wide card's scale, saved at SQUARE
    band = 230
    img, d = _canvas(n, n, band)
    mh = min(520, 520 * (band - 70) / menhir_width(520))
    _stone(d, band, (n - mh) / 2, mh)
    x, m = band + 70, 70
    tw = n - x - m
    full_w = tw
    tok, tok_w = _token(job, n - m, n - m, 440)
    if tok is not None:
        # Only the title shares the card's height with the figure; the
        # kicker above it and the edition below keep the full measure.
        _paste(img, tok, n - m + 30 - tok_w, n - m - 440 - 50)
        tw -= tok_w - 20
    em, _sh = _emblem(job, 400, GOLD)
    if em is not None:
        _paste(img, em, n - m - 400 + 20, n - m - 400 - 70)
        tw -= 400 - 60
    ch, sz, lines = fit_title(code, job["title"], tw, 4, (230, 200, 176, 156, 140, 124, 110))
    tw = full_w
    lead = sz * 1.02
    y = (n - lead * len(lines)) / 2 - 10
    if job["kicker"]:
        lab = _chain(code, "label", 40)
        lab.draw(d, x, y - 40, _ellipsize_fit(job["kicker"].upper(), lab, tw), ANSWER)
    title_top = y - sz * 0.2
    for ln in lines:
        _draw_gradient(img, ch, x, y + sz * 0.8, ln, GOLD)
        y += lead
    ed = _chain(code, "title", 48)
    ed.draw(d, x, n - m - 2, _ellipsize_fit(job["edition"], ed, tw), MUTED)
    # Only the title is dithered; a token keeps its own hard edges. (An
    # emblem carries the title's gradient, so the whole card is dithered.)
    right = (n - m - tok_w + 10) if tok is not None else n
    if em is not None:
        return _encode_weighted(img, SQUARE, TOKEN_COLORS, (GOLD,))
    return _encode_weighted(
        img, SQUARE, TOKEN_COLORS if tok is not None else SQUARE_COLORS, (GOLD,),
        dither_box=(x / n, title_top / n, right / n, (y + sz * 0.25) / n),
    )


# ------------------------------------------------------- the home page's card
#
# The home page's cards are the page's hero (generator/chrome.py,
# home_body_html): its painting — Church's Heart of the Andes, the Met, public
# domain, site/images/art/ — under a scrim that is solid where the words are,
# with the game's name, the edition and the pitch. A painting needs the whole
# palette, dithered; twenty-one languages of it are ~7 MB.
HOME_VERSION = 4  # 4: the logo's gold, and the name's bloom; 3: palette weighted toward the type's creams; 2: the name and the edition carry the headings' gradient
HOME_ART = "images/art/heart-of-the-andes.jpg"
HOME_COLORS = 256
HOME_PITCH = (241, 235, 226)


def _home_canvas(job: dict, w: int, h: int, focus: float, left: int, right: int, foot: int,
                 solid: float = 0.2):
    """The painting, covering w×h (``focus``: 0 keeps its left edge, 1 its
    right), darkened from ``left``/255 at the left edge to ``right``/255 at
    the right, and by ``foot``/255 more at the foot."""
    from PIL import Image, ImageDraw

    W, H = w * SS, h * SS
    art = Image.open(job["art"]).convert("RGB")
    k = max(W / art.width, H / art.height)
    art = art.resize((round(art.width * k) + 1, round(art.height * k) + 1), Image.LANCZOS)
    x0 = round((art.width - W) * focus)
    y0 = (art.height - H) // 2
    art = art.crop((x0, y0, x0 + W, y0 + H))
    dark = Image.new("RGB", (W, H), BG_PAGE)
    across = Image.linear_gradient("L").rotate(90, expand=True).resize((W, H))
    # Solid over the first ``solid`` of the width, where the words are, then easing off.
    across = across.point(
        lambda v: round(left + (right - left) * max(0.0, (v / 255 - solid) / (1 - solid)) ** 1.15)
    )
    img = Image.composite(dark, art, across)
    down = Image.linear_gradient("L").resize((W, H))
    down = down.point(lambda v: round(foot * max(0, (v - 150) / 105)))
    img = Image.composite(dark, img, down)
    return img, ImageDraw.Draw(img)


def _gradient_at(stops, t: float) -> tuple[int, int, int]:
    """The colour ``t`` (0 top, 1 foot) of the way down ``stops``."""
    for (t0, a), (t1, b) in zip(stops, stops[1:]):
        if t <= t1:
            k = max(0.0, (t - t0) / (t1 - t0))
            return tuple(round(p + (q - p) * k) for p, q in zip(a, b))
    return stops[-1][1]


def _gradient_column(stops, h: int):
    from PIL import Image

    col = Image.new("RGB", (1, h))
    for i in range(h):
        col.putpixel((0, i), _gradient_at(stops, i / max(1, h - 1)))
    return col


def _encode_weighted(img, size: tuple[int, int], colors: int, gradients, dither_box=None) -> bytes:
    """A palette PNG whose palette is cut from the card *plus* a strip of the
    type's gradients a third as wide. Left to itself the cut gives a cream
    gradient three or four entries (the painting, or the wine band, takes the
    rest) and it bands into stripes; this way the creams get their share, and
    the card alone is then mapped onto the palette, dithered — all of it, or
    only ``dither_box`` (left, top, right, bottom as fractions of the card):
    dither over flat colour and the wine band is noise that costs bytes."""
    from PIL import Image

    img = img.resize(size, Image.LANCZOS)
    w, h = size
    strip = w // 3
    src = Image.new("RGB", (w + strip, h))
    src.paste(img, (0, 0))
    each = strip // len(gradients)
    for i, stops in enumerate(gradients):
        src.paste(_gradient_column(stops, h).resize((each, h)), (w + i * each, 0))
    pal = src.quantize(colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q = img.quantize(palette=pal, dither=Image.Dither.FLOYDSTEINBERG)
    if dither_box:
        box = (
            max(0, int(dither_box[0] * w) - 2), max(0, int(dither_box[1] * h) - 2),
            min(w, int(dither_box[2] * w) + 3), min(h, int(dither_box[3] * h) + 3),
        )
        flat = img.quantize(palette=pal, dither=Image.Dither.NONE)
        # Only the type's own pixels: the ground inside the box, dithered,
        # is a shade off the ground outside it and shows as a rectangle.
        lit = img.crop(box).convert("L").point(lambda v: 255 if v > 34 else 0)
        flat.paste(q.crop(box), box, lit)
        q = flat
    b = io.BytesIO()
    q.save(b, "PNG", optimize=True)
    data = b.getvalue()
    try:
        import oxipng

        data = oxipng.optimize_from_memory(data, level=4)
    except ImportError:
        pass
    return data


def _encode_home(img, size: tuple[int, int]) -> bytes:
    return _encode_weighted(img, size, HOME_COLORS, (GOLD,))


def _draw_gradient(img, chain: Chain, x: float, baseline: float, s: str, stops,
                   bloom: float = 0) -> None:
    """Draw ``s`` filled with a top-to-foot gradient over its own height
    (the glyphs' box, so kana and capitals each run the whole of it).
    ``bloom``, the type's size, sets the wordmark's light behind it: two
    blurred white copies, one tight and one wide, faded out below the cap line
    (css/wiki.css, .home-name::before and ::after)."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    mask = Image.new("L", img.size, 0)
    chain.draw(ImageDraw.Draw(mask), x, baseline, s, 255)
    box = mask.getbbox()
    if not box:
        return
    h = box[3] - box[1]
    if bloom:
        fade = Image.new("L", (1, img.size[1]))
        for i in range(img.size[1]):
            fade.putpixel((0, i), round(255 * min(1.0, max(0.0, 1.35 - 1.9 * (i - box[1]) / h))))
        fade = fade.resize(img.size)
        for blur, strength in ((0.2, 0.45), (0.07, 0.4)):
            glow = mask.filter(ImageFilter.GaussianBlur(blur * bloom * SS))
            glow = ImageChops.multiply(glow, fade).point(lambda v, k=strength: round(v * k))
            img.paste((255, 255, 255), (0, 0), glow)
    col = _gradient_column(stops, h)
    fill = Image.new("RGB", img.size, GOLD_MID)
    fill.paste(col.resize((box[2] - box[0], h)), (box[0], box[1]))
    img.paste(fill, (0, 0), mask)


def draw_home_wide(job: dict) -> bytes:
    code = job["code"]
    w, h = WIDE
    img, d = _home_canvas(job, w, h, 1.0, 245, 20, 150)
    m = 72
    tw = 660
    name = job["band"][0]
    ch, sz, lines = fit_title(code, name, tw, 1, (150, 132, 116, 102, 90, 80))
    y = m + sz * 0.78
    _draw_gradient(img, ch, m, y, lines[0], GOLD, bloom=sz)
    y += 18
    if len(job["band"]) > 1:
        ed = _chain(code, "title", 40)
        y += 40
        _draw_gradient(img, ed, m + 4, y, _ellipsize_fit(job["band"][1], ed, tw), GOLD)
    y += 34
    cjk = code in _CJK
    size = 31 if cjk else 34
    body = _chain(code, "body", size)
    lead = size * (1.55 if cjk else 1.4)
    plines = wrap(job.get("pitch") or "", body, tw)
    room = max(1, int((h - m - y) // lead))
    for i, ln in enumerate(plines[:room]):
        if i == room - 1 and len(plines) > room:
            ln = _ellipsize(ln, body, tw)
        y += lead
        body.draw(d, m + 4, y, ln, HOME_PITCH)
    return _encode_jpeg(img, WIDE)


def draw_home_square(job: dict) -> bytes:
    code = job["code"]
    n = 1200
    img, d = _home_canvas(job, n, n, 0.78, 215, 110, 235)
    m = 90
    tw = n - 2 * m
    ch, sz, lines = fit_title(code, job["band"][0], tw, 1, (250, 220, 196, 176, 156, 140))
    y = n - m - 150
    _draw_gradient(img, ch, m, y, lines[0], GOLD, bloom=sz)
    if len(job["band"]) > 1:
        ed = _chain(code, "title", 76)
        _draw_gradient(img, ed, m + 6, y + 110, _ellipsize_fit(job["band"][1], ed, tw), GOLD)
    return _encode_home(img, SQUARE)


def render_job(job: dict) -> tuple[str, dict[str, bytes]]:
    if job.get("pitch") and job.get("art"):
        return job["key"], {"wide": draw_home_wide(job)}
    return job["key"], {"wide": draw_wide(job)}


# ------------------------------------------------- reading the built pages

_SKIP_CLASSES = {
    "arcana-back", "arcana-tags", "arcana-title-line", "be-note", "card-title",
    "card-excerpt", "stat-block", "index-card", "index-grid", "pb-stats",
    "page-feedback", "be-letters", "infobox", "roll-table", "value-table",
}
_SKIP_TAGS = {"table", "nav", "figure", "script", "style", "aside", "header", "footer", "ul", "ol"}
_VOID = {"br", "img", "input", "hr", "meta", "link", "wbr", "source", "col", "area"}


class _Paras(HTMLParser):
    """The page's opening paragraphs: <p> text in <main>, up to the first
    heading after one has been read, outside lists, tables and stat blocks."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack: list[bool] = []  # per open element: inside a skipped one?
        self.paras: list[str] = []
        self.cur: list[str] | None = None
        self.stop = False

    def _skipped(self) -> bool:
        return bool(self.stack) and self.stack[-1]

    def handle_starttag(self, tag, attrs):
        if self.stop:
            return
        if tag in ("h2", "h3") and self.paras and not self._skipped():
            classes = set((dict(attrs).get("class") or "").split())
            if not classes & _SKIP_CLASSES:
                self.stop = True
                return
        if tag in _VOID:
            return
        classes = set((dict(attrs).get("class") or "").split())
        skip = self._skipped() or tag in _SKIP_TAGS or bool(classes & _SKIP_CLASSES)
        self.stack.append(skip)
        if tag == "p" and not skip:
            self.cur = []

    def handle_endtag(self, tag):
        if self.stop or tag in _VOID:
            return
        if tag == "p" and self.cur is not None:
            text = " ".join("".join(self.cur).split())
            if len(text) > 1:
                self.paras.append(text)
            self.cur = None
            if sum(len(p) for p in self.paras) > 1400:
                self.stop = True
        if self.stack:
            self.stack.pop()

    def handle_data(self, data):
        if self.cur is not None and not self._skipped():
            self.cur.append(data)


def opening_paragraphs(page_html: str) -> list[str]:
    i = page_html.find("<main")
    j = page_html.find("</main>", i)
    if i < 0:
        return []
    p = _Paras()
    p.feed(page_html[i: j if j > 0 else None])
    # A paragraph that introduces a list the card does not show ("…can
    # suffer:") is left out.
    return [t for t in p.paras if not t.rstrip().endswith((":", "："))]


_JSONLD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


def _jsonld(page_html: str) -> list[dict]:
    m = _JSONLD_RE.search(page_html)
    if not m:
        return []
    try:
        data = json.loads(m.group(1))
    except ValueError:
        return []
    return data.get("@graph", [data]) if isinstance(data, dict) else []


def _ui(code: str) -> dict:
    if code == "en":
        return {}
    try:
        return json.loads((REPO_ROOT / "i18n" / "ui" / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def band_lines(edition: str, game: str) -> list[str]:
    """"Stonetop Web Edition" → ["Stonetop", "Web Edition"]; "石顶网页版" →
    ["石顶", "网页版"]. The game's name leads, the rest goes under it."""
    if game and edition.startswith(game):
        rest = edition[len(game):].strip(" ,-・·、")
        if rest:
            if not _is_cjk(rest[0]):
                rest = rest[0].upper() + rest[1:]
            return [game, rest]
    return [edition]


_TOKEN_RE = re.compile(
    r'<h1[^>]*>\s*<span class="class-tokens[^"]*"[^>]*>\s*<img[^>]*src="[^"]*images/tokens/([^"/]+)"')


def job_for(path: Path, out: Path, ui_cache: dict) -> dict | None:
    rel = path.relative_to(out).as_posix()
    code, slug = page_key(rel)
    text = path.read_text(encoding="utf-8")
    if '<main class="content' not in text:
        return None
    graph = _jsonld(text)
    page = next((g for g in graph if g.get("@type") in ("Article", "CollectionPage")), None)
    if not page:
        return None
    title = page.get("headline") or page.get("name") or ""
    if code not in ui_cache:
        ui_cache[code] = _ui(code)
    ui = ui_cache[code]
    from .articles import BOOKS

    book_labels = {b["id"]: b["label"] for b in BOOKS}
    book_labels.update(ui.get("books") or {})
    kicker = []
    parts = page.get("isPartOf")
    if isinstance(parts, list) and parts:
        book = (parts[0].get("@id") or "").rpartition("#")[2]
        if book in book_labels:
            kicker.append(book_labels[book])
    crumbs = next((g for g in graph if g.get("@type") == "BreadcrumbList"), None)
    items = (crumbs or {}).get("itemListElement") or []
    if len(items) == 3:
        hub = items[1].get("name") or ""
        if hub and hub not in kicker:
            kicker.append(hub)
    from .chrome import EDITION_NAME, SITE_NAME

    edition = ui.get("edition") or EDITION_NAME
    game = SITE_NAME
    bt = (ui.get("book_titles") or {}).get("book1") or ""
    if " — " in bt:
        game = bt.split(" — ", 1)[1]
    tm = _TOKEN_RE.search(text)
    token = str(out / "images" / "tokens" / tm.group(1)) if tm else ""
    art = str(out / HOME_ART) if (out / HOME_ART).is_file() else ""
    # A page with key art of its own (generator/keyart.py) is painted with
    # that; the rest, and the home page, with the home page's painting.
    if slug != "index":
        from .keyart import popup_art

        own = popup_art(slug)
        if own and (out / "images" / own.replace("-800.webp", ".webp")).is_file():
            art = str(out / "images" / own.replace("-800.webp", ".webp"))
    pitch = ""
    if slug == "index" and art:
        pm = re.search(r'<p class="home-pitch">(.*?)</p>', text, re.S)
        if pm:
            pitch = html.unescape(re.sub(r"<[^>]+>", "", pm.group(1))).strip()
    emblem = None
    if slug.startswith(("major-", "minor-")):
        mm = _EMBLEM_RE.search(text)
        if mm:
            shapes = re.findall(r'<path[^>]*\sd="([^"]+)"', mm.group(2))
            if shapes:
                emblem = (mm.group(1), shapes)
    return {
        "emblem": emblem,
        "art": art,
        "pitch": pitch,
        "token": token,
        "key": f"{code}/{slug}",
        "code": code,
        "slug": slug,
        "title": html.unescape(title),
        "kicker": " · ".join(kicker),
        "paras": opening_paragraphs(text),
        "band": band_lines(edition, game),
        "edition": edition,
    }


def _digest(job: dict) -> str:
    keep = {k: job[k] for k in ("title", "kicker", "paras", "band", "edition")}
    if job.get("token"):
        keep["token"] = Path(job["token"]).name
    if job.get("art"):
        keep["home"] = [HOME_VERSION, Path(job["art"]).name, job.get("pitch")]
    if job.get("emblem"):
        keep["emblem"] = [1, hashlib.sha256("".join(job["emblem"][1]).encode()).hexdigest()[:12]]
    keep["v"] = DESIGN_VERSION
    return hashlib.sha256(json.dumps(keep, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def all_languages() -> list[str]:
    """Every translation in i18n/langs.json — the cards of a language a
    --langs run left out are kept, not swept."""
    data = json.loads((REPO_ROOT / "i18n" / "langs.json").read_text(encoding="utf-8"))
    return [t["code"] for t in data.get("targets", [])]


def build_cards(out: Path, codes: list[str], jobs_n: int = 1) -> None:
    """Draw every page's cards that changed since the last ``--cards`` run,
    and delete the cards of pages that are gone."""
    out = Path(out)
    root = out / CARDS_DIR
    mpath = root / MANIFEST
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = {}
    ui_cache: dict = {}
    jobs: list[dict] = []
    skipped_langs = []
    for code in ["en", *codes]:
        if not language_ready(code):
            skipped_langs.append(code)
            continue
        folder = out if code == "en" else out / code
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.html")):
            job = job_for(p, out, ui_cache)
            if job:
                jobs.append(job)
    if skipped_langs:
        print(f"  cards: no font for {', '.join(skipped_langs)} — those pages keep the favicon")

    todo = []
    for job in jobs:
        files = card_files(job["code"], job["slug"])
        job["digest"] = _digest(job)
        if manifest.get(job["key"]) == job["digest"] and all((out / f).is_file() for f in files.values()):
            continue
        todo.append(job)

    if todo:
        print(f"  cards: drawing {len(todo)} of {len(jobs)} pages…")
        if jobs_n > 1 and len(todo) > 8:
            from concurrent.futures import ProcessPoolExecutor

            with ProcessPoolExecutor(jobs_n, initializer=configure, initargs=(out, True)) as ex:
                results = ex.map(render_job, todo, chunksize=8)
                _store(out, todo, results, manifest)
        else:
            _store(out, todo, map(render_job, todo), manifest)
    else:
        print(f"  cards: all {len(jobs)} pages up to date")

    keep = {job["key"] for job in jobs}
    keep_files = {f for job in jobs for f in card_files(job["code"], job["slug"]).values()}
    gone = 0
    if root.is_dir():
        for ext in ("*.png", "*.jpg"):
            for p in root.rglob(ext):
                if p.relative_to(out).as_posix() not in keep_files:
                    p.unlink()
                    gone += 1
    if gone:
        print(f"  cards: removed {gone} for pages that are gone")
    manifest = {k: v for k, v in sorted(manifest.items()) if k in keep}
    root.mkdir(parents=True, exist_ok=True)
    mpath.write_text(json.dumps(manifest, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    _STATE["existing"] = None
    write_favicons(out)


def _store(out: Path, todo: list[dict], results, manifest: dict) -> None:
    by_key = {j["key"]: j for j in todo}
    for key, images in results:
        job = by_key[key]
        files = card_files(job["code"], job["slug"])
        for kind, data in images.items():
            p = out / files[kind]
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        manifest[key] = job["digest"]


# --------------------------------------------------------------- favicons

# The favicon: the standing stone alone, in the headings' gold gradient (top,
# middle at 48%, foot — --head-gradient off --head, css/wiki.css), with a soft
# drop shadow and nothing behind it. (Until 2026-12-14 it was a cream stone on
# a wine tile.)
FAV_GRADIENT = ((221, 208, 185), (207, 190, 162), (149, 137, 117))
FAV_SHADOW = 0.55  # the shadow's opacity


def _favicon(n: int, *, rounded: bool = True):
    """The stone, 85% of the icon tall so it stays inside the circle Google
    crops a favicon to. ``rounded`` False is the Apple touch icon, which may
    not be transparent: there the stone stands on the page's dark ground."""
    from PIL import Image, ImageChops, ImageDraw, ImageFilter

    m = n * 4
    h = m * 0.85
    w = menhir_width(h)
    shape = Image.new("L", (m, m), 0)
    ImageDraw.Draw(shape).polygon(menhir((m - w) / 2, (m - h) / 2 - m * 0.015, h), fill=255)
    top, bot = (m - h) / 2, (m + h) / 2
    grad = Image.new("RGB", (1, m))
    for y in range(m):
        t = min(1.0, max(0.0, (y - top) / (bot - top)))
        a, b, u = ((FAV_GRADIENT[0], FAV_GRADIENT[1], t / 0.48) if t < 0.48
                   else (FAV_GRADIENT[1], FAV_GRADIENT[2], (t - 0.48) / 0.52))
        grad.putpixel((0, y), tuple(round(a[i] + (b[i] - a[i]) * u) for i in range(3)))
    stone = grad.resize((m, m))
    stone.putalpha(shape)
    shadow = ImageChops.offset(shape, 0, round(m * 0.03)).filter(ImageFilter.GaussianBlur(m * 0.035))
    under = Image.new("RGBA", (m, m), (0, 0, 0, 0))
    under.putalpha(shadow.point(lambda v: round(v * FAV_SHADOW)))
    img = Image.new("RGBA", (m, m), (0, 0, 0, 0) if rounded else (*BG_PAGE, 255))
    img.alpha_composite(under)
    img.alpha_composite(stone)
    return img.resize((n, n), Image.LANCZOS)


def favicon_svg() -> str:
    h = 32 * 0.85
    pts = menhir(0, 0, h)
    w = max(p[0] for p in pts)
    path = " ".join(f"{x + (32 - w) / 2:.2f} {y + (32 - h) / 2 - 0.5:.2f}" for x, y in pts)
    hexs = lambda c: "#%02x%02x%02x" % c
    g = FAV_GRADIENT
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="32" height="32" '
        'role="img" aria-label="Stonetop Web Edition">\n'
        "  <title>Stonetop Web Edition</title>\n"
        "  <!-- Generated by generator/cards.py (write_favicons) — edit it there.\n"
        "       The stone is the same silhouette as .site-title::before in css/wiki.css. -->\n"
        '  <defs>\n'
        '    <linearGradient id="g" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{hexs(g[0])}"/><stop offset=".48" stop-color="{hexs(g[1])}"/>'
        f'<stop offset="1" stop-color="{hexs(g[2])}"/></linearGradient>\n'
        '    <filter id="s" x="-40%" y="-20%" width="180%" height="150%">'
        f'<feDropShadow dx="0" dy="1" stdDeviation="1.1" flood-color="#000" flood-opacity="{FAV_SHADOW}"/></filter>\n'
        '  </defs>\n'
        f'  <path fill="url(#g)" filter="url(#s)" d="M{path}z"/>\n'
        "</svg>\n"
    )


def _write_if_changed(p: Path, data: bytes) -> None:
    try:
        if p.read_bytes() == data:
            return
    except OSError:
        pass
    p.write_bytes(data)


def write_favicons(out: Path) -> None:
    """favicon.svg/.png/.ico, the 192px icon, the Apple touch icon, and a
    copy of the .ico at the root, where crawlers look first."""
    out = Path(out)
    img_dir = out / "images"

    def png(im) -> bytes:
        b = io.BytesIO()
        im.save(b, "PNG", optimize=True)
        return b.getvalue()

    _write_if_changed(img_dir / "favicon.svg", favicon_svg().encode("utf-8"))
    _write_if_changed(img_dir / "favicon.png", png(_favicon(512)))
    _write_if_changed(img_dir / "favicon-192.png", png(_favicon(192)))
    # iOS rounds the corners itself and wants no transparency.
    _write_if_changed(img_dir / "apple-touch-icon.png", png(_favicon(180, rounded=False).convert("RGB")))
    b = io.BytesIO()
    _favicon(256).save(b, "ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    _write_if_changed(img_dir / "favicon.ico", b.getvalue())
    _write_if_changed(out / "favicon.ico", b.getvalue())
