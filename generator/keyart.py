"""Key art: public-domain paintings set into the chapters.

``keyart.json`` (repo root) is the contact sheet's download — for each page
slug, the paintings picked for it, in order: ``{metid, title, artist, year,
file, museum, met}``, where ``file`` is the image's name on Wikimedia Commons
and ``metid`` its id on the sheet (the Met's object number, or a Wikidata
item). The images are public domain, so unlike the books' artwork they are
committed: ``site/images/art/ka-<id>.webp`` (1600px, the full-screen view)
and ``ka-<id>-800.webp`` (the page), made once by

    python -m generator.keyart

which also records their sizes in ``site/images/art/keyart.json``. The build
opens no network connection: a painting whose files are missing is left out.

``add_keyart`` sets a page's first painting at its top — where ``title_art``
(called by the page shell) puts the page's title over it — and the rest before
``<h2>`` headings spread evenly down the page. The byline is in the markup
but shown only in the full-screen view. js/wiki.js shows a clicked
painting full-screen with its byline (the token viewer).
"""
from __future__ import annotations

import html
import json
import re
from functools import lru_cache

FULL_W, PAGE_W = 1600, 800
MUSEUMS = {"Met": "The Metropolitan Museum of Art", "": "The Metropolitan Museum of Art"}


def _root():
    from . import REPO_ROOT
    return REPO_ROOT


def _art_dir():
    return _root() / "site" / "images" / "art"


def _name(pick: dict) -> str:
    return "ka-" + re.sub(r"[^A-Za-z0-9]+", "", str(pick["metid"]))


@lru_cache(maxsize=1)
def picks() -> dict:
    try:
        data = json.loads((_root() / "keyart.json").read_text(encoding="utf-8"))
    except OSError:
        return {}
    return {k: ([v] if isinstance(v, dict) else v) for k, v in data.items() if v and v != "none"}


@lru_cache(maxsize=1)
def sizes() -> dict:
    try:
        return json.loads((_art_dir() / "keyart.json").read_text(encoding="utf-8"))
    except OSError:
        return {}


# A title as it should read, where Wikidata's label is wrong (by sheet id).
TITLES = {"Q311243": "Wanderer above the Sea of Fog"}


def byline(pick: dict) -> str:
    """``<em>Title</em>, Artist, 1865 · Museum`` (escaped)."""
    e = html.escape
    title = TITLES.get(str(pick.get("metid"))) or pick.get("title") or "Untitled"
    parts = [f"<em>{e(title)}</em>"]
    if pick.get("artist"):
        parts.append(e(pick["artist"]))
    if pick.get("year"):
        parts.append(e(str(pick["year"])[:4]))
    museum = pick.get("museum") or ""
    return ", ".join(parts) + " · " + e(MUSEUMS.get(museum, museum))


def figure_html(pick: dict) -> str:
    name = _name(pick)
    size = sizes().get(name)
    if not size:
        return ""
    alt = ", ".join(x for x in (TITLES.get(str(pick.get("metid"))) or pick.get("title"),
                               pick.get("artist")) if x)
    return (
        '<figure class="key-art">'
        f'<img class="key-art-img" src="images/art/{name}-800.webp" '
        f'data-full="images/art/{name}.webp" alt="{html.escape(alt)}" '
        f'width="{size[0]}" height="{size[1]}" loading="lazy">'
        f"<figcaption>{byline(pick)}</figcaption></figure>\n"
    )


def popup_art(slug: str) -> str | None:
    """The page's title painting, as its hover popup's background: a path
    under ``images/``, or None."""
    for p in picks().get(slug, []):
        if _name(p) in sizes():
            return f"art/{_name(p)}-800.webp"
    return None


@lru_cache(maxsize=None)
def page_art(slug: str):
    """The page's key art at full size, for its metadata: (path under the
    site root, width, height), or None."""
    for p in picks().get(slug, []):
        f = _art_dir() / f"{_name(p)}.webp"
        if _name(p) in sizes() and f.is_file():
            from PIL import Image

            with Image.open(f) as im:
                return f"images/art/{f.name}", im.width, im.height
    return None


def add_keyart(body: str, slug: str) -> str:
    figs = [f for f in (figure_html(p) for p in picks().get(slug, [])) if f]
    if not figs:
        return body
    heads = [m.start() for m in re.finditer(r"<h2\b", body)]
    # The first opens the page; the others go before the headings nearest
    # to even steps down it.
    at = {0: [figs[0]]}
    rest = figs[1:]
    used = set()
    for i, fig in enumerate(rest, 1):
        want = len(body) * i / (len(rest) + 1)
        free = [h for h in heads if h not in used and h > 0]
        if not free:
            at.setdefault(len(body), []).append(fig)
            continue
        h = min(free, key=lambda x: abs(x - want))
        used.add(h)
        at.setdefault(h, []).append(fig)
    out, last = [], 0
    for pos in sorted(at):
        out.append(body[last:pos])
        out.extend(at[pos])
        last = pos
    out.append(body[last:])
    return "".join(out)


_TITLE_RE = re.compile(
    r'(<h1 class="page-title[^"]*"[^>]*>.*?</h1>)\s*(<figure class="key-art">.*?</figure>)\n?',
    re.S,
)


def title_art(body: str, slug: str = "", rel_prefix: str = "") -> str:
    """A page whose title is followed by a painting carries the title on it:
    both go in a ``header.title-art``, the painting behind the ``h1``.

    A page that is not built as an article (the Bestiary, Maps) never passed
    through ``add_keyart``: its key art is set under its title here."""
    if slug and 'class="key-art"' not in body and "</h1>" in body:
        for p in picks().get(slug, []):
            fig = figure_html(p)
            if fig:
                fig = fig.replace('src="images/', f'src="{rel_prefix}images/')
                at = body.index("</h1>") + len("</h1>")
                body = body[:at] + "\n" + fig + body[at:]
                break
    return _TITLE_RE.sub(r'<header class="title-art">\2\1</header>\n', body, count=1)


# A better original than the copy on Commons, where a museum serves one openly
# (by file stem). Most do not: the Tate, the Prado, the MFA and the National
# Gallery either refuse a script or publish 600px, so their paintings stay at
# the size Commons has and are never enlarged.
SOURCES = {
    "ka-10790": "https://images.metmuseum.org/CRDImages/ad/original/co.ap.95.13.1_1.jpg",
    "ka-Q20487396": "https://ids.si.edu/ids/deliveryService?id=SAAM-1978.122_2&max=2400",
}
SRC_W = 1920          # a standard Commons thumbnail size (others are throttled); kept in the cache
QUALITY = {"full": 78, "page": 76}


def _cache_dir():
    return _root() / ".cache" / "keyart"


def _source(name: str, pick: dict):
    """The painting's source image (a PIL image), from the cache, else the
    network, else — the network refusing — the copy already in the site."""
    import io
    import time
    import urllib.parse
    import urllib.request

    from PIL import Image

    Image.MAX_IMAGE_PIXELS = None
    cache = _cache_dir() / f"{name}.img"
    if not cache.is_file():
        url = SOURCES.get(name) or (
            "https://commons.wikimedia.org/wiki/Special:FilePath/"
            + urllib.parse.quote(urllib.parse.unquote(pick["file"])) + f"?width={SRC_W}")
        req = urllib.request.Request(url, headers={"User-Agent": "wiki-keyart/1.0 (static site build)"})
        for attempt in range(2):
            try:
                with urllib.request.urlopen(req, timeout=180) as r:
                    raw = r.read()
                Image.open(io.BytesIO(raw)).verify()
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_bytes(raw)
                time.sleep(2)
                break
            except Exception as err:  # rate limits, mostly
                print(f"   {name}: {err}; waiting", flush=True)
                time.sleep(8)
    if cache.is_file():
        return Image.open(cache).convert("RGB"), "source"
    for old in (_art_dir() / f"{name}.jpg", _art_dir() / f"{name}.webp"):
        if old.is_file():
            return Image.open(old).convert("RGB"), "site copy"
    return None, ""


def fetch(force: bool = False) -> None:
    """Make the paintings ``keyart.json`` names that are not here yet (all of
    them with ``--force``): WebP, 1600px for the full-screen view and 800px
    for the page — or the source's own width where that is less; a painting
    is never enlarged."""
    from PIL import Image

    art = _art_dir()
    art.mkdir(parents=True, exist_ok=True)
    dims = dict(sizes())
    wanted = {}
    for slug, plist in picks().items():
        for p in plist:
            wanted[_name(p)] = p
    total = 0
    for name, p in wanted.items():
        full, page = art / f"{name}.webp", art / f"{name}-800.webp"
        if force or not (full.is_file() and page.is_file() and name in dims):
            im, origin = _source(name, p)
            if im is None:
                print(f"  {name}: NO SOURCE — left out")
                continue
            def scaled(w):
                if im.width <= w:
                    return im
                return im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
            big, small = scaled(FULL_W), scaled(PAGE_W)
            big.save(full, "WEBP", quality=QUALITY["full"], method=6)
            small.save(page, "WEBP", quality=QUALITY["page"], method=6)
            dims[name] = [small.width, small.height]
            print(f"  {name}: {p.get('title', '')[:44]} — {big.width}px, "
                  f"{full.stat().st_size // 1024} + {page.stat().st_size // 1024} KB ({origin})", flush=True)
        total += full.stat().st_size + page.stat().st_size
    dims = {k: v for k, v in dims.items() if k in wanted}
    (art / "keyart.json").write_text(json.dumps(dims, indent=1, sort_keys=True), encoding="utf-8")
    for f in list(art.glob("ka-*.jpg")) + list(art.glob("ka-*.webp")):
        if f.suffix == ".jpg" or f.stem.removesuffix("-800") not in wanted:
            f.unlink()
    print(len(dims), "paintings,", round(total / 2**20, 1), "MB in", art)


if __name__ == "__main__":
    import sys
    fetch(force="--force" in sys.argv)
