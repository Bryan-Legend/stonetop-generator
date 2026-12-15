"""
Marker lines → article HTML: headings, lists, value and roll tables, stat
blocks, steading improvements, playbook sheets, page-reference linking, and the
section index that deep links resolve against.
"""

from __future__ import annotations

import html
import json
import re

from .blocks import cut_lines as block_cut_lines
from .blocks import line_marks as block_line_marks
from .tokens import token_html
from .text import (
    TAG_RE,
    strip_tags,
    BARE_PAGE_RE,
    B_OFF,
    B_ON,
    I_OFF,
    I_ON,
    CHECK_PART,
    DICE_RE,
    ENTRY_RE,
    HP_LINE_RE,
    LONE_VALUE_RE,
    MARKER_RE,
    M_B,
    M_B2,
    M_BC,
    M_BOX,
    M_C,
    M_C2,
    M_CX,
    M_CX2,
    M_E,
    M_ENDBOX,
    M_H2,
    M_H3,
    M_H4,
    M_HR,
    M_PB,
    M_CR,
    M_TAKES,
    M_BAND,
    M_ICON,
    M_Q,
    M_STATS,
    M_STEP,
    M_TH,
    M_VA,
    M_VF,
    M_VR,
    M_VT,
    M_WRITE,
    PAGE_NUMS,
    PAGE_REF_RE,
    ROLL_HEADER_DICE_ONLY,
    ROLL_HEADER_RE,
    ROLL_HEADER_REV_RE,
    TAG_WORDS,
    THREAT_MOVES_RE,
    THREAT_TYPE_ICONS,
    VALUE_ROW_RE,
    _FMT_SET,
    _cancel_fmt_seam,
    _defmt,
    _is_all_caps_label,
    _is_item_tag_line,
    _is_pure_arcana_tag_line,
    _split_leading_fmt,
    _split_trailing_fmt,
    fmt_to_html,
    is_fully_pairwise_doubled,
    is_running_header,
    is_set_off_italic,
    italic_coverage,
    looks_like_heading,
    looks_like_inline_creature,
    looks_like_roll_header,
    looks_like_tag_line,
    looks_like_value_header,
    normalize_section_key,
    normalize_text,
    parse_page_nums,
    parse_value_row,
    should_join,
    slugify_id,
    smart_title,
    split_bold_prefix,
    strip_markers,
    titlecase_label,
    titlecase_name,
    undouble_words,
)


STAT_LABEL_RE = re.compile(
    r"(^|(?<=[\s>]))("
    r"HP(?=\s*\d)|Armor|Damage|Instinct|Special [Qq]ualit(?:y|ies)|Cost|Loyalty"
    # Book II's design sidebars set an example block's labels in capitals
    # ("DAMAGE spurts of corrosive slime"), so those are labels too.
    r"|ARMOR|DAMAGE|INSTINCT|SPECIAL QUALIT(?:Y|IES)|COST|LOYALTY"
    r")\b(?!</strong>)"
)


_CAPS_LABEL_BREAK = re.compile(
    r"(?<!<br>)\s+(?=<strong>(?:DAMAGE|INSTINCT|"
    r"SPECIAL QUALIT(?:Y|IES)|COST)\b)"
)


def bold_stat_labels(html_text: str) -> str:
    """Set a stat block's labels (HP, Armor, Damage, Instinct, ...) in bold, the way
    the book prints them. The stat line is rendered de-tokenized, so the book's own
    bold runs are gone by here; the labels are found by shape instead — a capitalized
    keyword at the start of the line or after whitespace (the book breaks its lines
    wherever it likes). Case matters: "Damage" is a label, "+1d4 damage" is prose."""
    return STAT_LABEL_RE.sub(lambda m: f"{m.group(1)}<strong>{m.group(2)}</strong>", html_text)


# A translation memory (translate.TextMemory) consulted wherever text is
# emitted, so a page can be rendered from its English lines — every
# classifier seeing the text it was written for, every id English — and
# still read in another language. None while the English pages build.
_TM = None
# The language's fixed sheet vocabulary (``i18n/ui/<code>.json`` → ``sheet``):
# the words every playbook prints the same — stat names, debilities, the
# roll tooltips — translated once per language rather than once per page.
_UI: dict = {}


DICE_TITLE = "Click to roll {expr} — Shift: advantage · Ctrl: disadvantage"
STAT_ROLL_TITLE = "Roll +{stat} — Shift: advantage · Ctrl: disadvantage"
DAMAGE_ROLL_TITLE = "Roll damage — Shift: advantage · Ctrl: disadvantage"


def set_translation(
    tm, ui: dict | None = None, titles: dict[str, str] | None = None
) -> None:
    global _TM, _UI, _PAGE_WORDS, _PAGE_AFTER, _BOOK_WORDS, _TITLES
    _TM = tm
    # A page ref carries no label of its own ("(page 200)"), so the link is
    # named after the page it points at. On a translated page that name is
    # the target's own title in this language, where it has one.
    _TITLES = titles or {}
    _UI = (ui or {}).get("sheet") or {}
    # "(page 200)" is a link; a translation writes it in its own language
    # ("(página 200)"), so the language says which word carries a page
    # number. English is always understood as well.
    words = (ui or {}).get("page_words") or (ui or {}).get("page_word") or ()
    if isinstance(words, str):
        words = [words]
    _PAGE_WORDS = tuple(w for w in words if isinstance(w, str) and w.strip())
    # Japanese and Korean put the word after the number ("184ページ", "184쪽").
    after = (ui or {}).get("page_words_after") or ()
    if isinstance(after, str):
        after = [after]
    _PAGE_AFTER = tuple(w for w in after if isinstance(w, str) and w.strip())
    # "(Buch II, Seite 272)", "（第二册，page 272）", "(제2권, 272쪽)": the
    # language's own name for a book, cut around its numeral, so a reference
    # into the other book links there and not into the current one.
    stems = []
    books = (ui or {}).get("books") or {}
    for label in (books.get("book1"), books.get("book2")):
        m = _BOOK_NUMERAL_RE.search(label or "")
        if m:
            stems.append((label[: m.start()], label[m.end():]))
    _BOOK_WORDS = tuple(sorted(set(stems)))


def _page_res() -> tuple:
    """The page-ref regexes for the language being rendered: the one in
    parentheses, the bare one, and the one that carries a title."""
    hit = _PAGE_RE_CACHE.get((_PAGE_WORDS, _PAGE_AFTER))
    if hit:
        return hit
    if _PAGE_WORDS:
        alt = "(?:pages?|" + "|".join(
            re.escape(w) + "s?" for w in _PAGE_WORDS
        ) + ")"
    else:
        alt = "(?:pages?)"
    nums = "(" + PAGE_NUMS + ")"
    paren = re.compile(r"\((?:see\s+)?" + alt + r"\s+" + nums + r"\)", re.IGNORECASE)
    bare = re.compile(
        r"(?<![\w/])(?:see\s+)?" + alt + r"\s+" + nums + r"(?![\w/])",
        re.IGNORECASE,
    )
    titled = re.compile(
        r"([^\W\d_][\w\'\u2019\-]*(?:\s+[^\W\d_][\w\'\u2019\-]*){0,6})\s+"
        r"\((?:see\s+)?" + alt + r"\s+" + nums + r"\)",
        re.IGNORECASE,
    )
    after_paren = after_bare = None
    if _PAGE_AFTER:
        # "（184ページ）", "(184, 245쪽)", "184ページ": the number first, CJK
        # list marks and full-width brackets allowed.
        word = "(?:" + "|".join(re.escape(w) for w in _PAGE_AFTER) + ")"
        cjk_nums = r"(\d+(?:\s*[,、，–—~〜～-]\s*\d+)*)"
        after_paren = re.compile(r"[\(（]\s*" + cjk_nums + r"\s*" + word + r"\s*[\)）]")
        after_bare = re.compile(r"(?<![\d/])" + cjk_nums + r"\s*" + word)
    out = (paren, bare, titled, after_paren, after_bare)
    _PAGE_RE_CACHE[(_PAGE_WORDS, _PAGE_AFTER)] = out
    return out


_PAGE_WORDS: tuple = ()
_PAGE_AFTER: tuple = ()
_BOOK_WORDS: tuple = ()
# The numeral in a book's name, as the translations write it.
_BOOK_NUMERAL_RE = re.compile(r"II|I|2|1|二|一|Ⅱ|Ⅰ")
# Chinese and Japanese translators use either measure word for a volume.
_VOLUME_WORDS = {"巻": "巻|卷|册|冊", "卷": "巻|卷|册|冊", "册": "巻|卷|册|冊", "冊": "巻|卷|册|冊"}


def _book_ref_re():
    """The localized cross-book reference, or None for English."""
    if not _BOOK_WORDS:
        return None
    hit = _PAGE_RE_CACHE.get(("book", _BOOK_WORDS, _PAGE_WORDS, _PAGE_AFTER))
    if hit is not None:
        return hit
    fs = r"[\x04-\x07]*"
    alts = []
    for pre, post in _BOOK_WORDS:
        pre_re = r"\s*".join(re.escape(c) for c in pre.strip().split()) if pre.strip() else ""
        post_s = post.strip()
        post_re = _VOLUME_WORDS.get(post_s) or (re.escape(post_s) if post_s else "")
        alts.append(
            (pre_re + (fs + r"\s*" if pre_re else ""))
            + fs + r"(?P<num{}>II|I|2|1|二|一|Ⅱ|Ⅰ)".format(len(alts))
            + fs
            + (r"\s*(?:" + post_re + ")" + fs if post_re else "")
        )
    book = "(?:" + "|".join(alts) + ")"
    before = "(?:pages?|" + "|".join(re.escape(w) + "s?" for w in _PAGE_WORDS) + ")" if _PAGE_WORDS else "(?:pages?)"
    nums = r"(?P<pages>" + PAGE_NUMS + r")"
    pagepart = r"(?P<pagepart>" + before + fs + r"\s+" + fs + nums
    if _PAGE_AFTER:
        after = "(?:" + "|".join(re.escape(w) for w in _PAGE_AFTER) + ")"
        pagepart += r"|(?P<pages2>\d+(?:\s*[,、，–—~〜～-]\s*\d+)*)\s*" + after
    pagepart += ")"
    rx = re.compile(book + r"\s*[,:、，]?\s*" + fs + pagepart, re.IGNORECASE)
    _PAGE_RE_CACHE[("book", _BOOK_WORDS, _PAGE_WORDS, _PAGE_AFTER)] = rx
    return rx
_PAGE_RE_CACHE: dict = {}
_TITLES: dict[str, str] = {}


def UI(key: str, default: str, **fill: str) -> str:
    """A fixed sheet string in the language being rendered; ``{name}``
    placeholders are filled from ``fill``. A ``key`` of ``"group/word"``
    looks ``word`` up in the ``group`` table."""
    group, _, word = key.partition("/")
    val = (_UI.get(group) or {}).get(word) if word else _UI.get(key)
    out = val if isinstance(val, str) and val else default
    for name, v in fill.items():
        out = out.replace("{" + name + "}", v)
    return out


def T(s: str) -> str:
    """``s`` in the language being rendered, when a translation has it —
    and in any case without the provenance tags the lines carry."""
    if not s:
        return s
    if _TM is None:
        return strip_tags(s)
    return _TM.get(s)


def T_english(s: str) -> str:
    """The English behind a translated string, when one is being rendered —
    for an id made off text read back out of the HTML. ``s`` otherwise."""
    if _TM is None or not s:
        return s
    return _TM.reverse(s) or s


def render_rich_text(s: str, link_fn) -> str:
    """Linkify text (inline formatting sentinels become tags inside link_fn)."""
    return link_fn(s)


def book_icon_img_html(rel_path: str, *, rel_prefix: str = "") -> str:
    """HTML <img> for a book category icon (path under images/)."""
    if not rel_path:
        return ""
    src = f"{rel_prefix}images/{rel_path.lstrip('/')}"
    return (
        f'<img class="book-icon" src="{html.escape(src)}" alt="" '
        f'width="18" height="18" loading="lazy">'
    )


# The books print no category icon on a discovery or a move; the wiki gives
# each kind one of its own (images/icons/README.md), where a hazard's stands.
DISCOVERY_ICON_HTML = book_icon_img_html("icons/discovery.svg")
MOVE_ICON_HTML = book_icon_img_html("icons/move.svg")


def dice_button(expr: str) -> str:
    # Normalize en/em dashes to ASCII for the roller; keep display as written
    e = expr.lower().replace("–", "-").replace("—", "-")
    e = re.sub(r"\s*([+\-])\s*", r"\1", e)  # d10 + 3 → d10+3
    return (
        f'<button type="button" class="dice-roll" data-dice="{html.escape(e)}" '
        f'title="{html.escape(UI("dice_title", DICE_TITLE, expr=expr))}">{html.escape(expr)}</button>'
    )


def _strip_link_label_noise(label: str) -> str:
    """
    Drop list/prose glue that page-ref capture often includes:
    'or wolves', 'maybe even a kleztigr', 'and revenants'
    """
    s = label.strip()
    # Repeatedly peel leading connectors / hedges / articles
    lead = re.compile(
        r"^(?:"
        r"or|and|maybe|even|perhaps|possibly|just|like|including|"
        r"a|an|the|some|any|its|their|"
        # "…spends 1 of her crew's Loyalty (see page 464)"
        r"of|her|his|our|your|my|for|from|with|by|to|in|on|at"
        r")\s+",
        re.I,
    )
    while True:
        n = lead.sub("", s)
        if n == s:
            break
        s = n
    return s.strip(" ,;:-")


def _singular_forms(word: str) -> list[str]:
    """Every plausible English singular for the last word of a name.

    More than one reading can be plausible from the spelling alone —
    "magpies" is "magpie" + s, not "magp" + ies — so the caller tries them
    all against the sections it knows about rather than committing to one.
    """
    w = word.lower()
    out: list[str] = []

    def add(x: str) -> None:
        if x and x != w and x not in out:
            out.append(x)

    if len(w) <= 2:
        return out
    # vortices → vortex, indices → index, matrices → matrix
    if w.endswith("ices") and len(w) > 5:
        add(w[:-4] + "ex")
        add(w[:-4] + "ix")
    if w.endswith("s") and not w.endswith("ss"):
        add(w[:-1])  # the plain plural, under every other reading
    one = _singularize_word(word)
    if one:
        add(one)
    return out


def _singularize_word(word: str) -> str | None:
    """Best-effort English singular for the last word of a monster name."""
    w = word.lower()
    if len(w) <= 2:
        return None
    # wolves → wolf, knives → knife
    if w.endswith("ves") and len(w) > 4:
        return w[:-3] + "f"
    if w.endswith("ies") and len(w) > 4:
        return w[:-3] + "y"
    # boxes/churches/dishes → strip es; NOT drakes/caves (vowel + consonant + es)
    if re.search(r"(?:s|ss|sh|ch|x|z)es$", w):
        return w[:-2]
    if w.endswith("oes") and len(w) > 3:
        return w[:-2]  # heroes → hero, potatoes → potato
    if w.endswith("es") and len(w) > 3:
        # drakes → drake, bears handled via plain -s below
        return w[:-1]
    if w.endswith("s") and not w.endswith("ss") and len(w) > 2:
        return w[:-1]
    return None


def _section_match_keys(label: str) -> list[str]:
    """Generate normalized keys to match a link label to a section/monster id."""
    cleaned = _strip_link_label_noise(label)
    base = normalize_section_key(cleaned)
    if not base:
        return []
    keys: list[str] = [base]
    # Also try original without noise strip (already normalized)
    raw = normalize_section_key(label)
    if raw and raw not in keys:
        keys.append(raw)

    def add(k: str) -> None:
        k = k.strip()
        if k and k not in keys:
            keys.append(k)

    for candidate in list(keys):
        words = candidate.split()
        if not words:
            continue
        last = words[-1]
        stems = _singular_forms(last)
        for stem in stems:
            add(" ".join(words[:-1] + [stem]) if len(words) > 1 else stem)
        # pluralize if singular
        if not last.endswith("s"):
            add(" ".join(words[:-1] + [last + "s"]) if len(words) > 1 else last + "s")
        # drop trailing type words: "pack drake" ↔ "pack"
        stripped = re.sub(
            r"\s+(drake|bear|folk|spirit|ghost|wolf|boar|cougar)s?$",
            "",
            candidate,
        ).strip()
        if stripped and stripped != candidate:
            add(stripped)
        # last word alone (wolves → wolf already handled; "kleztigr")
        if len(words) > 1:
            add(last)
            for stem in stems:
                add(stem)
    # Trailing phrases: "they suffer the forest s wrath" → "forest s wrath"
    base_words = base.split()
    if len(base_words) >= 3:
        for k_len in (4, 3, 2):
            if len(base_words) > k_len:
                tail = " ".join(base_words[-k_len:])
                if len(tail) >= 8:
                    add(tail)
    return keys


# Words a reference can end on that name nothing, so they must never be
# matched against the tail or head of a section title.
_PARTIAL_STOPWORDS = {
    "them", "they", "this", "that", "these", "those", "your", "yours",
    "their", "theirs", "here", "there", "then", "than", "with", "from",
    "into", "onto", "upon", "also", "just", "only", "even", "both",
    "some", "such", "each", "every", "other", "more", "most", "none",
    "when", "what", "which", "where", "while", "they're", "it's",
}


def resolve_section_fragment(
    page: int | None,
    label: str | None,
    target_slug: str | None,
    section_index: dict | None,
) -> str | None:
    """
    Find a #fragment for a monster/section name on a target page/article.
    section_index keys:
      by_page_norm: {(page_int, norm): (slug, id)}
      by_slug_norm: {(slug, norm): id}
    """
    if not label or not section_index:
        return None
    keys = _section_match_keys(label)
    if not keys:
        return None

    by_page = section_index.get("by_page_norm") or {}
    by_slug = section_index.get("by_slug_norm") or {}

    def page_hit(key: str) -> str | None:
        # Only trust a by-page hit whose section lives on the link's target
        # article (one PDF page can map to several arcana slugs).
        entry = by_page.get((page, key))
        if entry and (target_slug is None or entry[0] == target_slug):
            return entry[1]
        return None

    for k in keys:
        if not k:
            continue
        if page is not None:
            hit = page_hit(k)
            if hit:
                return hit
        if target_slug and (target_slug, k) in by_slug:
            return by_slug[(target_slug, k)]
        # Compact form without spaces
        compact = k.replace(" ", "")
        if page is not None:
            hit = page_hit(compact)
            if hit:
                return hit
        if target_slug and (target_slug, compact) in by_slug:
            return by_slug[(target_slug, compact)]

    # A reference often carries only part of the printed name — the books
    # shorten one once it has been introduced ("Ferocedes" for the stat block
    # titled "Ferocedes Ogran"), and a label picked out of running prose can
    # start mid-name ("Together" out of "Pull Together"). Match on either end,
    # but only where exactly one section fits, so a shared word ("Fire Vortex"
    # / "Fire Elemental") never picks a side.
    if target_slug:
        # A lone word pulled out of a longer label is too thin to match on:
        # "in advance" reduces to "advance", which would claim "Advance
        # towards impending doom". A one-word label is the label itself.
        multiword = len(normalize_section_key(label).split()) > 1
        for k in keys:
            if not k or len(k) < 4:
                continue
            if multiword and " " not in k:
                continue
            if k in _PARTIAL_STOPWORDS:
                continue  # "them" is not a reference to anything
            fits = {
                sid
                for (slug_k, norm_k), sid in by_slug.items()
                if slug_k == target_slug
                and (norm_k.startswith(k + " ") or norm_k.endswith(" " + k))
            }
            if len(fits) == 1:
                return fits.pop()
    return None


class AnchorRegistry:
    """Assign unique fragment ids for headings and stat blocks on a page."""

    def __init__(self) -> None:
        self.used: set[str] = set()
        self.sections: list[dict] = []  # {id, name, norm}

    def add(self, name: str, *, caps_label: bool = False) -> str:
        """``caps_label`` marks a heading the book prints in full caps (a move).

        The name itself is retitled for display before it gets here, so the
        casing can no longer be recovered from the string — record it.
        """
        name = strip_tags(name)
        base = slugify_id(name)
        sid = base
        n = 2
        while sid in self.used:
            sid = f"{base}-{n}"
            n += 1
        self.used.add(sid)
        self.sections.append(
            {
                "id": sid,
                "name": name,
                "norm": normalize_section_key(name),
                "caps": caps_label,
            }
        )
        return sid


def _book_id_from_token(token: str) -> str | None:
    t = (token or "").strip().lower()
    if t in ("i", "1"):
        return "book1"
    if t in ("ii", "2"):
        return "book2"
    # Roman II is two I's — handle after single I
    if t == "ii" or t.replace(" ", "") == "ii":
        return "book2"
    return None


# Exact article/arcana title -> articles. The bold label in "**Title** (page N)"
# is more authoritative than the page number, which cannot disambiguate two
# articles printed on the same page (minor arcana are two cards per page, so a
# page resolves to only one of them). Populated by set_title_index().
# Values are lists because both books can hold the same title (e.g. "Threats");
# lookups prefer the article from the book being rendered.
_TITLE_INDEX: dict[str, list[dict]] = {}

# (slug, printed page) → the section that page falls in, for in-article page
# refs. Populated by set_page_sections(); see build_page_section_map().
_PAGE_SECTIONS: dict[tuple[str, int], dict] = {}


def set_page_sections(mapping: dict[tuple[str, int], dict]) -> None:
    _PAGE_SECTIONS.clear()
    _PAGE_SECTIONS.update(mapping)


def set_title_index(articles: list[dict]) -> None:
    _TITLE_INDEX.clear()
    for art in articles:
        t = (art.get("title") or "").strip()
        if not t:
            continue
        keys = [t.lower()]
        if t.lower().startswith("the "):
            keys.append(t[4:].lower())
        for key in keys:
            _TITLE_INDEX.setdefault(key, []).append(art)


def title_index_lookup(title: str, current_book: str | None = None) -> dict | None:
    """Article for an exact title, preferring the book we're rendering."""
    arts = _TITLE_INDEX.get((title or "").strip().lower())
    if not arts:
        return None
    if current_book:
        for art in arts:
            if art.get("book") == current_book:
                return art
    return arts[0]


# An index line set as a name and the page it is on, with no "page" before
# the number ("Order Followers 462", Player Moves' "Other player moves"): the
# name becomes the link and the number goes — when that page carries a
# section of that name, so a table row ending on a count is left alone.
_BARE_REF_RE = re.compile(r"(?P<name>\D*[^\W\d_]\D*?)\s+(?P<pg>\d{1,3})")


def _bare_page_ref(
    en: str, shown: str, lookup: dict, current_slug: str | None, section_index: dict | None
) -> str | None:
    m = _BARE_REF_RE.fullmatch(en)
    if not m:
        return None
    page = int(m.group("pg"))
    art = lookup.get(page)
    if not art:
        return None
    frag = resolve_section_fragment(page, m.group("name"), art["slug"], section_index)
    if not frag:
        return None
    # the translation's words, without its copy of the number
    label = re.sub(r"\s*\d{1,3}\s*$", "", _defmt(shown)).strip() or m.group("name")
    href = ("" if art["slug"] == current_slug else f'{art["slug"]}.html') + f"#{frag}"
    return (
        f'<a class="wiki-link" href="{href}" data-slug="{art["slug"]}" '
        f'data-fragment="{frag}">{html.escape(label)}</a>'
    )


def linkify_pages(
    text: str,
    lookup: dict[int, dict],
    current_slug: str | None,
    section_index: dict | None = None,
    *,
    lookups: dict[str, dict[int, dict]] | None = None,
    section_indexes: dict[str, dict] | None = None,
    current_book: str | None = None,
) -> str:
    """Escape text and turn page refs + dice into HTML.

    When text says ``Book II, page 270``, resolve against Book II's page map
    even if the current article is from Book I (and vice versa).
    """

    en_plain = _defmt(strip_tags(text)).strip()
    text = T(text)
    bare = _bare_page_ref(en_plain, text, lookup, current_slug, section_index)
    if bare is not None:
        return bare
    placeholders: list[str] = []

    def store(s: str) -> str:
        placeholders.append(s)
        return f"\x00{len(placeholders)-1}\x00"

    def resolve_lookup(book_id: str | None):
        if book_id and lookups and book_id in lookups:
            return lookups[book_id], (section_indexes or {}).get(book_id)
        return lookup, section_index

    def page_link(
        page: int,
        label: str | None = None,
        book_id: str | None = None,
    ) -> str:
        lk, sidx = resolve_lookup(book_id)
        art = lk.get(page)
        if not art:
            return html.escape(label or f"p. {page}")
        frag = resolve_section_fragment(page, label, art["slug"], sidx)
        # A label that is the cited chapter's own title names the chapter,
        # not a block in it ("The Rime Lords (page 316)" is no "Rime Lord"
        # stat block) — as the bold-name path already reads it. A block
        # named exactly as the label (the Pale Hunter's, Crinwin's) keeps it.
        if frag and label:
            plain = _defmt(label).strip()
            by_title = title_index_lookup(plain, current_book)
            if by_title and by_title["slug"] == art["slug"]:
                bare = lambda s: re.sub(r"^the-", "", s)
                if bare(slugify_id(plain)) != bare(frag):
                    frag = None
        # When the page path finds no in-article section for a distinctive
        # label, but that label uniquely names a section elsewhere, trust the
        # name over the page number. Fixes arcana discovery refs like
        # "A metal man (page 533)" where one printed page holds two arcana.
        if label and not frag:
            uniq = resolve_unique_section(label, sidx)
            if uniq and uniq[0] != art["slug"]:
                u_slug, u_sid, u_title = uniq
                if u_slug == current_slug:
                    return (
                        f'<a class="wiki-link" href="#{u_sid}" data-slug="{u_slug}" '
                        f'data-fragment="{u_sid}">'
                        f"{html.escape(label)}</a>"
                    )
                return (
                    f'<a class="wiki-link" href="{u_slug}.html#{u_sid}" '
                    f'data-slug="{u_slug}" data-fragment="{u_sid}">'
                    f"{html.escape(label)}</a>"
                )
        # Same article: in-page fragment if possible
        if art["slug"] == current_slug:
            if frag and label:
                return (
                    f'<a class="wiki-link" href="#{frag}" data-slug="{art["slug"]}" '
                    f'data-fragment="{frag}">'
                    f"{html.escape(label)}</a>"
                )
            # No label to hang the link on ("…use an adventure starter, see
            # page 22.") — name the section that page falls in, the way a
            # cross-article ref names the article it points to. Without this
            # the printed ref resolves to nothing and is dropped, leaving the
            # sentence to close on a bare ", .".
            sec = _PAGE_SECTIONS.get((art["slug"], page))
            if sec:
                # data-ref="page": the words are the section's name, standing
                # in for "page N" — not the book's text (the build's coverage
                # check reads past them).
                ref = "" if label else ' data-ref="page"'
                return (
                    f'<a class="wiki-link" href="#{sec["id"]}" '
                    f'data-slug="{art["slug"]}" data-fragment="{sec["id"]}"{ref}>'
                    f'{html.escape(label or T(sec["name"]))}</a>'
                )
            return html.escape(label) if label else f"page {page}"
        text_out = label if label else (
            _TITLES.get(art["slug"]) or art["title"]
        )
        # With no name to go on, land on the section the page falls in
        # ("on page 544 of the Homefront chapter" → Homefront#what-to-prep),
        # as an in-article ref does, rather than the top of the chapter. A
        # ref to the chapter's first page means the chapter: its top.
        if not frag and not label and page != art.get("start_page"):
            sec = _PAGE_SECTIONS.get((art["slug"], page))
            if sec:
                frag = sec["id"]
        href = f"{art['slug']}.html"
        if frag:
            href = f"{href}#{frag}"
        # A page reference with no name to hang on is set as the name of the
        # page it points to (data-ref="page": not the book's words).
        ref = "" if label else 'data-ref="page" '
        return (
            f'<a class="wiki-link" href="{href}" data-slug="{art["slug"]}" '
            f'{f"data-fragment=\"{frag}\" " if frag else ""}'
            f"{ref}>{html.escape(text_out)}</a>"
        )

    def links_for_pages(
        pages: list[int],
        label: str | None = None,
        book_id: str | None = None,
    ) -> str:
        if not pages:
            return html.escape(label) if label else ""
        if label:
            primary = page_link(pages[0], label, book_id=book_id)
            if len(pages) == 1:
                return primary
            extras = " · ".join(
                page_link(p, book_id=book_id) for p in pages[1:]
            )
            return f"{primary} ({extras})" if extras else primary
        return " · ".join(page_link(p, book_id=book_id) for p in pages)

    # A worked example sets each of its lines as an italic run of its own,
    # so a reference can straddle two ("(see page</i> <i>464)"). Runs only a
    # space apart are one run: the references below see their words whole.
    work = re.sub(I_OFF + r"(\s+)" + I_ON, r"\1", text)

    # Cross-book first: "Makers' Roads (Book II, page 270)" / "Book I, page 245"
    # Match Roman numerals carefully: Book II before Book I.
    # Book/page refs are often italicised piecemeal ("(*Book II*, page 96)"), so
    # allow inline formatting sentinels between the parts.
    _FS = r"[\x04-\x07]*"

    def repl_book_page(m: re.Match) -> str:
        full = m.group(0)
        book_id = _book_id_from_token(m.group("book"))
        if not book_id:
            return full
        if book_id != current_book and (lookups is None or book_id not in lookups):
            # Ref into a book this wiki wasn't built with. Keep the printed
            # text, but consume it so the plain page-ref passes below don't
            # link "page 549" into the wrong book.
            return store(html.escape(full))
        # Keep the printed "Book II, " lead-in and link the page part, so the
        # sentence still reads as the book prints it.
        cut = m.start("pw") - m.start()
        prefix, rest = (full[:cut], full[cut:]) if cut > 0 else ("", full)
        pages = parse_page_nums(m.group("pages"))
        # Re-emit sentinels swallowed by the linked part so bold/italic runs
        # stay balanced.
        kept = "".join(ch for ch in rest if ch in _FMT_SET)
        return store(
            html.escape(prefix)
            + links_for_pages(pages, book_id=book_id)
            + kept
        )

    work = re.sub(
        rf"Book{_FS}\s*{_FS}(?P<book>II|I|2|1){_FS}\s*[,:]?\s*{_FS}"
        rf"(?:see\s+)?(?:starting\s+on\s+)?"
        # "Book II, p. 222" (the Sites chapter's danger lists)
        rf"(?P<pw>pages?{_FS}\s+|p\.\s*){_FS}(?P<pages>{PAGE_NUMS})",
        repl_book_page,
        work,
        flags=re.IGNORECASE,
    )

    book_rx = _book_ref_re()
    if book_rx is not None:

        def repl_local_book(m: re.Match) -> str:
            full = m.group(0)
            num = next(v for k, v in m.groupdict().items() if k.startswith("num") and v)
            book_id = "book2" if num in ("II", "2", "二", "Ⅱ") else "book1"
            if book_id != current_book and (lookups is None or book_id not in lookups):
                return store(html.escape(full))
            cut = m.start("pagepart") - m.start()
            prefix, rest = full[:cut], full[cut:]
            raw = m.group("pages") or m.group("pages2") or ""
            pages = parse_page_nums(
                re.sub(r"[~〜～]", "-", re.sub(r"[、，]", ",", raw))
            )
            kept = "".join(ch for ch in rest if ch in _FMT_SET)
            return store(
                html.escape(prefix) + links_for_pages(pages, book_id=book_id) + kept
            )

        work = book_rx.sub(repl_local_book, work)

    # Bold cross-ref immediately followed by a page ref:
    # "**Mudslides** (page 376)" / "**Ghosts (**page 76)" → make the *bold*
    # text the (deep) link and drop the now-redundant "(page N)".
    def repl_bold_pageref(m: re.Match) -> str:
        out = _repl_bold_pageref(m)
        if out == m.group(0):
            return out
        # The italic opened or closed between the name and its reference
        # (see the pattern below) goes on after the link.
        tail = m.group(0)[m.end("t") - m.start():]
        return out + "".join(ch for ch in tail if ch in I_ON + I_OFF)

    def _repl_bold_pageref(m: re.Match) -> str:
        inner = m.group("t")
        pages = parse_page_nums(m.group("pg"))
        poss = m.groupdict().get("poss") or ""
        clean = _defmt(inner).strip()
        clean = re.sub(r"[\s(]+$", "", clean).strip()
        if not pages or len(clean) < 2:
            return m.group(0)
        lk, sidx = resolve_lookup(None)
        # Prefer an exact title match over the page number (which can't tell
        # apart two arcana printed on the same page).
        art_by_title = title_index_lookup(clean, current_book)
        art = art_by_title or lk.get(pages[0])
        if not art:
            return m.group(0)
        # A title-resolved article is unrelated to `pages[0]`, so don't derive an
        # in-page fragment from that page.
        frag = (
            None
            if art_by_title
            else resolve_section_fragment(pages[0], clean, art["slug"], sidx)
        )
        # `inner` may be several bold runs (a name broken over a line):
        # drop their sentinels and set the whole name in one run.
        disp_inner = re.sub(r"[]", "", inner)
        disp_inner = re.sub(r"\s+", " ", disp_inner)
        disp_inner = re.sub(r"[\s(]+$", "", disp_inner)
        # Keep possessive inside the link: "Stone Lords'"
        disp = html.escape(B_ON + disp_inner + B_OFF) + html.escape(poss)
        if art["slug"] == current_slug:
            # The bold text names the thing being referenced. Where the name
            # matched nothing, only a section that *opens* on the cited page
            # is worth linking; one that merely runs through it is a different
            # subject ("Ferocedes" is not "Star-mole").
            if not frag:
                sec = _PAGE_SECTIONS.get((art["slug"], pages[0]))
                if sec and sec.get("opens_here"):
                    frag = sec["id"]
            if frag:
                return store(
                    f'<a class="wiki-link" href="#{frag}" '
                    f'data-slug="{art["slug"]}" data-fragment="{frag}">'
                    f"{disp}</a>"
                )
            return store(disp)
        href = f'{art["slug"]}.html' + (f"#{frag}" if frag else "")
        frag_attr = f'data-fragment="{frag}" ' if frag else ""
        return store(
            f'<a class="wiki-link" href="{href}" data-slug="{art["slug"]}" '
            f"{frag_attr}>{disp}</a>"
        )

    # Allow optional possessive between bold close and the page ref:
    # "Stone Lords' (page 382)"
    work = re.sub(
        r"(?P<t>(?:\x04[^\x04\x05]*\x05\s*)*\x04[^\x04\x05]*\x05)"
        r"(?P<poss>(?:'|’)s?)?"
        r"[\s\x06\x07]*\(?[\s\x06\x07]*(?:see\s+)?"
        r"pages?\s+(?P<pg>" + PAGE_NUMS + r")\s*\)",
        repl_bold_pageref,
        work,
        flags=re.IGNORECASE,
    )

    # Same, but with the ref trailing the phrase instead of bracketing it:
    # "use an **adventure starter**, see page 22." The explicit "see" keeps
    # this off unrelated neighbours ("**Danu**, page 30" stays as printed).
    work = re.sub(
        r"(?P<t>(?:\x04[^\x04\x05]*\x05\s*)*\x04[^\x04\x05]*\x05)"
        r"(?P<poss>(?:'|’)s?)?"
        r"\s*,\s*see\s+pages?\s+(?P<pg>" + PAGE_NUMS + r")",
        repl_bold_pageref,
        work,
        flags=re.IGNORECASE,
    )

    # Title (page N[, M]) — same-book
    def repl_title_page(m: re.Match) -> str:
        title = m.group(1).strip()
        pages = parse_page_nums(m.group(2))
        # Regex may over-capture preceding words (up to 7). Prefer the resolved
        # article title when the capture ends with it, e.g.
        # "certain snow-covered meadows of the Huffel Peaks (page 236)"
        # → "certain snow-covered meadows of the " + link("Huffel Peaks").
        prefix = ""
        if pages:
            lk, _ = resolve_lookup(None)
            art = lk.get(pages[0]) if lk else None
            if art:
                at = (art.get("title") or "").strip()
                if at:
                    low = title.lower()
                    for cand in (at, at[4:] if at.lower().startswith("the ") else at):
                        c_low = cand.lower()
                        if not c_low:
                            continue
                        if low == c_low:
                            break
                        if low.endswith(c_low) and low[: -len(c_low)].endswith(" "):
                            # Keep original casing; put over-captured words back outside the link
                            prefix = title[: -len(cand)].rstrip()
                            title = title[-len(cand) :]
                            break
        # Peel list glue: "or wolves", "maybe even a kleztigr"
        cleaned = _strip_link_label_noise(title)
        if cleaned and normalize_section_key(cleaned) != normalize_section_key(
            title
        ):
            t_words = title.split()
            c_words = cleaned.split()
            n = len(c_words)
            if 0 < n <= len(t_words) and normalize_section_key(
                " ".join(t_words[-n:])
            ) == normalize_section_key(cleaned):
                head = " ".join(t_words[:-n]).strip()
                title = " ".join(t_words[-n:])
                if head:
                    prefix = (prefix + " " + head).strip() if prefix else head
        link = links_for_pages(pages, title)
        if prefix:
            return store(html.escape(prefix) + " " + link)
        return store(link)

    paren_re, bare_re, titled_re, after_paren_re, after_bare_re = _page_res()
    work = titled_re.sub(repl_title_page, work)

    def repl_paren(m: re.Match) -> str:
        pages = parse_page_nums(m.group(1))
        return store(links_for_pages(pages))

    work = paren_re.sub(repl_paren, work)

    def repl_bare(m: re.Match) -> str:
        pages = parse_page_nums(m.group(1))
        # The link carries a name, not a page number, so keep the printed
        # lead-in: "See page 87 for more on coins" → "See Coins for more…".
        lead = re.match(r"see\s+", m.group(0), re.I)
        prefix = html.escape(lead.group(0)) if lead else ""
        return store(prefix + links_for_pages(pages))

    work = bare_re.sub(repl_bare, work)

    if after_paren_re is not None:

        def repl_after(m: re.Match) -> str:
            pages = parse_page_nums(re.sub(r"[~〜～]", "-", re.sub(r"[、，]", ",", m.group(1))))
            return store(links_for_pages(pages))

        work = after_paren_re.sub(repl_after, work)
        work = after_bare_re.sub(repl_after, work)

    # Escape remaining text in segments between placeholders
    parts = re.split(r"(\x00\d+\x00)", work)
    out = []
    for part in parts:
        m = re.fullmatch(r"\x00(\d+)\x00", part)
        if m:
            out.append(placeholders[int(m.group(1))])
        else:
            esc = html.escape(part)
            esc = DICE_RE.sub(lambda mm: dice_button(mm.group(1)), esc)
            out.append(esc)
    # Inline bold/italic sentinels → tags (after escaping and link insertion)
    return fmt_to_html("".join(out))


def auto_link_titles(html_text: str, articles: list[dict], current_slug: str | None) -> str:
    """Link bare article titles in HTML text nodes (simple pass)."""
    # Build longest-first titles
    titles = []
    for art in articles:
        if art["slug"] == current_slug:
            continue
        titles.append((art["title"], art))
        if "," in art["title"]:
            titles.append((art["title"].split(",")[0].strip(), art))
        if art["title"].lower().startswith("the "):
            titles.append((art["title"][4:], art))
    titles.sort(key=lambda x: -len(x[0]))

    # Only operate outside tags
    chunks = re.split(r"(<[^>]+>)", html_text)
    for i, chunk in enumerate(chunks):
        if not chunk or chunk.startswith("<"):
            continue
        for title, art in titles:
            if len(title) < 4:
                continue
            # word-boundary-ish match, not already inside a link from previous
            pattern = re.compile(
                r"(?<![\\w/])(" + re.escape(title) + r")(?![\\w/])",
                re.IGNORECASE,
            )

            def repl(m, art=art, title=title):
                return (
                    f'<a class="wiki-link" href="{art["slug"]}.html" '
                    f'data-slug="{art["slug"]}">'
                    f"{m.group(1)}</a>"
                )

            chunk = pattern.sub(repl, chunk, count=1)  # at most one per title per chunk
        chunks[i] = chunk
    return "".join(chunks)


def _shown_name(name: str) -> str:
    """A card's heading: the book sets it in caps or lowercase and the card
    title-cases it; a translation is shown as its language writes it."""
    name, tl = strip_tags(name), T(name)
    return titlecase_name(name) if tl == name else tl


def _roll_label(label: str) -> str:
    """A roll table is titled by the words after its dice. The book sets
    them lowercase and the table title-cases them; a translation is shown
    as its language writes it."""
    label, tl = strip_tags(label), T(label)
    return titlecase_name(label) if tl == label else tl


# A sentence finished, whatever closes it: "…etc.)", "…here.”"
_ENDS_SENTENCE_RE = re.compile(r"[.!?][\)\]\"'”’]*\s*$")


def _row_low(text: str) -> int:
    """The first number a row line opens with ("3-4 …" → 3)."""
    m = re.match(r"\s*(\d+)", text)
    return int(m.group(1)) if m else 0


def _row_high(num: str) -> int:
    """The last number of a row's range ("3-4" → 4)."""
    nums = re.findall(r"\d+", num)
    return int(nums[-1]) if nums else 0


def _pv_join(text: str, prov: dict) -> str:
    """``text`` with the provenance of whatever it was cut from, if known."""
    return text + prov.get(text, "") if text else ""


def _pv_row(body, pv):
    """A row's text with its provenance — a nested row's parts each with theirs."""
    if isinstance(body, tuple):
        text, sub = body
        return (pv(text), [(n, pv(b)) for n, b in sub])
    return pv(body)


def _nest_subtables(entries: list) -> list:
    """Fold a row's own table back under it.

    The book sets some rows with a table of their own, indented beneath:
    Ruined Tower's treasure, "2 Some… (roll 1d6 or pick)", then "1 …dark
    ice" to "5-6 …aetherium", then the main table carries on at "3-4". The
    corpus has them all as rows, so the page numbered them 1, 2, 1, 2, 3, 4,
    5-6, 3-4, 5, 6. The shape is plain once read: the numbering starts over at
    1 under a row that asks for a roll, and each of those rows carries the
    row's words on with "…"; the first row that does neither is the main
    table again.
    """
    out: list = []
    i = 0
    while i < len(entries):
        num, body = entries[i]
        plain = _defmt(body) if isinstance(body, str) else ""
        if (
            isinstance(body, str)
            and re.search(r"\broll\s+\d*d\d+", plain, re.I)
            and i + 1 < len(entries)
            and _row_low(entries[i + 1][0]) == 1
            and isinstance(entries[i + 1][1], str)
            and _defmt(entries[i + 1][1]).lstrip().startswith(("…", "..."))
        ):
            sub = []
            j = i + 1
            while (
                j < len(entries)
                and isinstance(entries[j][1], str)
                and _defmt(entries[j][1]).lstrip().startswith(("…", "..."))
            ):
                sub.append(entries[j])
                j += 1
            out.append((num, (body, sub)))
            i = j
            continue
        out.append((num, body))
        i += 1
    return out



def render_roll_table(
    dice: str,
    label: str,
    entries: list[tuple[str, str]],
    lookup: dict,
    current_slug: str | None,
    section_index: dict | None = None,
    anchor_id: str | None = None,
    link_kw: dict | None = None,
) -> str:
    lkw = link_kw or {}
    rows = []
    for num, body in entries:
        sub = ""
        if isinstance(body, tuple) and all(sn == "•" for sn, _ in body[1]):
            # a row with its picks bulleted under it
            body, sub_entries = body
            sub = '<ul class="bullets">' + "".join(
                f"<li>{linkify_pages(sb, lookup, current_slug, section_index, **lkw)}</li>"
                for _, sb in sub_entries
            ) + "</ul>"
        elif isinstance(body, tuple):  # a row with a table of its own
            body, sub_entries = body
            sub = (
                '<table class="roll-subtable"><tbody>'
                + "".join(
                    f'<tr><th scope="row">{html.escape(sn)}</th>'
                    f"<td>{linkify_pages(sb, lookup, current_slug, section_index, **lkw)}</td></tr>"
                    for sn, sb in sub_entries
                )
                + "</tbody></table>"
            )
        rows.append(
            f"<tr><th scope=\"row\">{html.escape(num)}</th>"
            f"<td>{linkify_pages(body, lookup, current_slug, section_index, **lkw)}{sub}</td></tr>"
        )
    id_attr = f' id="{html.escape(anchor_id)}"' if anchor_id else ""
    return (
        f'<div class="roll-table"{id_attr}>'
        f'<div class="roll-table-head">'
        f"{dice_button(dice)}"
        f' <span class="roll-label">{html.escape(_roll_label(label))}</span>'
        f"</div>"
        f'<table><tbody>{"".join(rows)}</tbody></table>'
        f"</div>"
    )


_DICE_LEAD_RE = re.compile(r"^\s*(\d*d\d+)\b\s*")


def is_dice_columns_head(vt_title: str, vt_label: str | None) -> bool:
    """A ``VT`` that heads a roll table in two columns: its title opens on
    the dice ("1d4 purpose" … "cost", the Mindgem; "1d12 hp" … "stats",
    Tempest Lords' vortex)."""
    return bool(vt_label) and bool(_DICE_LEAD_RE.match(_defmt(vt_title)))


def render_roll_table_cols(
    title: str,
    label: str,
    rows: list[tuple[str, str]],
    lookup: dict,
    current_slug: str | None,
    section_index: dict | None = None,
    anchor_id: str | None = None,
    link_kw: dict | None = None,
) -> str:
    """A roll table whose result is two columns, each with its own head
    over it. ``title`` is the dice and the first head, ``label`` the
    second; each row's first cell opens on its number. The dice button
    sits in the head row, over the numbers."""
    lkw = link_kw or {}

    def lk(t: str) -> str:
        return linkify_pages(t, lookup, current_slug, section_index, **lkw)

    def head(t: str) -> str:
        shown = _DICE_LEAD_RE.sub("", _defmt(T(t))).strip()
        return "HP" if shown.lower() == "hp" else shown[:1].upper() + shown[1:]

    dice = _DICE_LEAD_RE.match(_defmt(title)).group(1)
    body = []
    for first, second in rows:
        m = re.match(r"^\s*(\d+(?:\s*[-–—]\s*\d+)?)\s+(.*)$", first, re.S)
        num, cell = (m.group(1), m.group(2)) if m else ("", first)
        body.append(
            f'<tr><th scope="row">{html.escape(num)}</th>'
            f"<td>{lk(cell)}</td><td>{lk(second)}</td></tr>"
        )
    id_attr = f' id="{html.escape(anchor_id)}"' if anchor_id else ""
    return (
        f'<div class="roll-table roll-table-cols"{id_attr}>'
        f"<table><thead><tr class=\"roll-cols-head\">"
        f'<th scope="col">{dice_button(dice)}</th>'
        f'<th scope="col"><span class="roll-label">{html.escape(head(title))}</span></th>'
        f'<th scope="col">{html.escape(head(label))}</th>'
        f"</tr></thead><tbody>{''.join(body)}</tbody></table></div>"
    )


def render_value_table(
    title: str,
    rows: list[tuple[str, str]],
    lookup: dict,
    current_slug: str | None,
    section_index: dict | None = None,
    link_kw: dict | None = None,
    notes: list[str] | None = None,
    label: str | None = None,
) -> str:
    lkw = link_kw or {}
    body = []
    for item, val in rows:
        body.append(
            f"<tr><td>{linkify_pages(item, lookup, current_slug, section_index, **lkw)}</td>"
            f'<td class="val">{linkify_pages(val, lookup, current_slug, section_index, **lkw)}</td></tr>'
        )
    notes_html = "".join(
        f'<div class="value-note">{html.escape(T(nt))}</div>' for nt in (notes or [])
    )
    # The books set the head in two columns — the category on the left, the
    # word "value" over the value column — so split the title back apart and
    # put it in a header row, where it lines up with the values beneath it.
    head_raw = re.sub(r"\s*value\s*$", "", title, flags=re.I).strip()
    head_plain = strip_tags(head_raw)
    head_tr = T(head_plain + "".join(TAG_RE.findall(head_raw)))
    head_name = smart_title(head_plain) if head_tr == head_plain else head_tr
    head_cell = html.escape(head_name)
    # A two-column table names its second column itself ("die", "effect"),
    # and its first may be a question set in bold ("How big is it? (pick
    # 1)"): shown as printed, only its first letter raised.
    if label:
        label_plain = strip_tags(label)
        label_tr = T(label)
        val_head = label_tr if label_tr != label_plain else label_plain
        val_head = "HP" if val_head.lower() == "hp" else val_head[:1].upper() + val_head[1:]
        head_cell = linkify_pages(title, lookup, current_slug, section_index, **lkw)
        head_cell = re.sub(r"^((?:<[^>]+>)*)([a-z])", lambda m: m[1] + m[2].upper(), head_cell)
    else:
        val_head = UI("value", "Value")
    return (
        f'<div class="value-table">'
        f"<table>"
        f'<thead><tr class="value-table-head">'
        f"<th>{head_cell}</th>"
        f'<th class="vth-val">{html.escape(val_head)}</th>'
        f"</tr></thead>"
        f"<tbody>{''.join(body)}</tbody></table>"
        f"{notes_html}"
        f"</div>"
    )


def _stat_name(name: str) -> str:
    """A stat block's name as shown: translated when a translation has it
    (and then left as the translator cased it), title-cased otherwise — and
    title-cased too when the translator kept the book's capitals, as the
    English is ("LIVROTHOS, CHAMA PURIFICADORA")."""
    name, shown = strip_tags(name), T(name)
    if shown == name or shown.isupper():
        return titlecase_name(shown)
    return shown


def render_stat_block(
    name: str,
    lines: list[str],
    lookup: dict,
    current_slug: str | None,
    section_index: dict | None = None,
    anchor_id: str | None = None,
    link_kw: dict | None = None,
    check_id: str | None = None,
    icon_html: str = "",
    variant: str | None = None,
    tags: str = "",
    name_tags: str = "",
    bold_leads: set[str] | None = None,
) -> str:
    """Compact monster/enemy/threat block — minimal vertical space.

    ``variant="follower"`` marks a follower's block (an arcanum's bound spirit,
    a Green Lord's vine): same card, but its HP is the players' to manage, so
    the tracker keeps it in a store the whole table shares. ``tags`` is a tag
    line the caller has already told apart (an arcanum sets it in italics), for
    when the words alone would not give it away ("Spirit, primordial, …")."""
    lkw = link_kw or {}
    # Stat blocks are visually styled via CSS; parse/render on plain text so
    # inline formatting sentinels never break the HP/Damage/tag detection.
    # Plain text has lost its provenance tags, so each string made here
    # remembers the tags of the lines it came from, and gets them back as a
    # suffix when it is rendered — which is how a translation finds it.
    prov: dict[str, str] = {}

    def _plain(l: str) -> str:
        p = _defmt(l)
        t = "".join(TAG_RE.findall(l))
        if t:
            prov[p] = t
        return p

    def _cat(a: str, b: str) -> str:
        r = a + " " + b
        t = prov.get(a, "") + prov.get(b, "")
        if t:
            prov[r] = t
        return r

    def _same(new: str, old: str) -> str:
        t = prov.get(old, "")
        if t and new != old:
            prov[new] = t
        return new

    def pv(t: str) -> str:
        return t + prov.get(t, "")

    name = _plain(name)
    # Preserve embedded roll-table payloads; de-tokenized for everything else.
    norm_lines: list[str] = []
    for l in lines:
        if l.startswith("__ROLL_TABLE__") or l.startswith(M_C) or l == M_CR:
            norm_lines.append(l)
        else:
            norm_lines.append(_plain(l))
    lines = norm_lines
    tags = _plain(tags)
    # Tags the caller peeled off the name line may go on in the block's own
    # tag line; only the first one, and only right away.
    lead_tags_open = bool(tags)
    stats: list[str] = []
    moves: list[str] = []
    other: list[str] = []
    checks: list[str] = []
    roll_tables: list[tuple[str, str, list[tuple[str, str]]]] = []
    seen_instinct = False
    in_questions = False

    for line in lines:
        if line.startswith("__ROLL_TABLE__"):
            payload = line[len("__ROLL_TABLE__") :]
            dice_s, _, rest = payload.partition("\x01")
            label_s, _, rest = rest.partition("\x01")
            ents: list[tuple[str, str]] = []
            for part in rest.split("\x02"):
                if not part:
                    continue
                num_s, _, body_s = part.partition("\x03")
                ents.append((num_s, body_s))
            roll_tables.append((dice_s, label_s, ents))
            continue
        if line == M_CR:
            # the next printed row of boxes: a list of its own
            if checks and not checks[-1].startswith("\x00"):
                checks.append("\x00")
            continue
        if line.startswith(M_C):
            checks.append(line[len(M_C):].strip())
            continue
        # A stat whose value is a row of boxes to pick from (the Little
        # Friend's "Instinct ☐ to play ☐ to learn ☐ to flaunt") heads them
        if line.strip() in ("Instinct", "Cost"):
            seen_instinct = True
            checks.append("\x00\x01" + line)
            continue
        # A label set among the boxes ("rites of...") heads the boxes after it
        if checks and re.fullmatch(r"[a-z][^.…]{0,30}(?:\.\.\.|…)", line.strip()):
            checks.append("\x00" + line)
            continue
        low = line.lower().strip()
        if re.match(r"^questions\s*:?\s*$", low):
            in_questions = True
            other.append("Questions")
            continue
        # The prose under a block may give a lesser creature's stats in
        # passing — "… useful companions (HP 10;" / "Armor 1; Damage d8;
        # Instinct to earn their master's respect). And …" (the Shantyara's
        # apprentices) — which read as the block's own stat lines. Once the
        # notes have begun, a line carries on a note whose bracket is still
        # open, and a long sentence is a note whatever stat it names.
        if other and seen_instinct and not line.startswith(("•", "·", ">")):
            last = _defmt(other[-1])
            # …or a quote: 'your instinct becomes "Devotion:' / 'act in the
            # glasbren's interests."' (the Glasbren).
            if last.count("(") > last.count(")") or last.count('"') % 2:
                other[-1] = _cat(other[-1], line)
                continue
            if len(line) > 100 and not re.match(
                r"(damage|hp|instinct|cost|special qualit|armor)\b", low
            ):
                other.append(line)
                continue
        if not tags and re.match(r"^Threat\b", line, re.I):
            tags = line
            continue
        # "Damage brick, makeshift club, rusty knife" / "d6 (hand, crude)":
        # a die opening the next line is the Damage wrapping, however much
        # the tags after it read like a creature's tag line.
        if (
            stats
            and "damage" in stats[-1].lower()
            and re.match(r"^\d{0,2}d\d+", low)
        ):
            stats[-1] = _cat(stats[-1], line)
            continue
        # A stat line that stops on a comma or inside a parenthesis is a stat
        # line that wrapped — "Armor 5 (resilience, human hide)," / "1 vs.
        # bronze Damage obsidian knife …" — whatever the next line looks like,
        # short of a move bullet.
        if (
            stats
            and not line.startswith(("•", "·"))
            and (
                stats[-1].rstrip().endswith(",")
                # "Instinct (roll 1d4) 1 = to languish;" / "2 = to run
                # rampant; …" (Gods and Religion's garden spirits)
                or (
                    stats[-1].rstrip().endswith(";")
                    and not re.match(
                        r"(damage|hp|instinct|cost|special qualit|armor)\b", low
                    )
                )
                or stats[-1].count("(") > stats[-1].count(")")
                # "Armor 4 (resilience), 1 vs." / "bronze (blubbery hide)":
                # what the armor is weaker against is on the next line.
                or re.search(r"\bvs\.?$", stats[-1].rstrip())
                # "Instinct to cleanse the world of the" / "Howling Curse":
                # an Instinct stopping on a little word goes on, before any
                # move has begun (the Shantyara's became a move).
                or (
                    not moves
                    and re.match(
                        r"instinct\b.*\b(?:the|of|a|an|to|and|or|their|its|"
                        r"his|her|for|in|on|with|from|by)$",
                        stats[-1].strip(),
                        re.I,
                    )
                )
            )
        ):
            stats[-1] = _cat(stats[-1], line)
            continue
        # The inserts print an HP box beside the stat line, and its label
        # lands at the end of it — "HP 6; Armor 0 HP" — or ahead of the next
        # stat: "Armor 1 (shield) HP Damage iron spear". The box's "Max. 6"
        # lands on a move the same way.
        if HP_LINE_RE.search(line):
            line = _same(re.sub(
                r"\s+HP(?=\s*$|\s+(?:Damage|Instinct|Special|Cost)\b)", "", line
            ), line)
            low = line.lower().strip()
        elif line.startswith(("•", "·")):
            # …and mid-move when the move wrapped under the box:
            # "Tend to the sick, injured, Max. 6 women in labor"
            line = _same(re.sub(r"\s+Max\.?\s*\d+(?=\s|$)", "", line), line)
        # Don't absorb the next monster's identity
        if (
            tags
            and stats
            and looks_like_tag_line(line)
            # A stat line is never a creature's tags, however its words run
            # ("Special qualities surrounded by mist; can grab/grapple…" was
            # taken for the next creature's and dropped — the Pale Hunter's).
            and not low.startswith(
                ("damage", "hp", "instinct", "cost", "special qualit", "armor")
            )
        ):
            # leftover identity of a following creature — stop via caller usually
            other.append(line)
            continue
        if looks_like_tag_line(line) and (not tags or lead_tags_open):
            tags = _cat(tags, line) if tags else line
            lead_tags_open = False
        elif HP_LINE_RE.search(line) or low.startswith(
            (
                "damage",
                "special quality",
                "special qualities",
                "instinct",
                "armor",
                "cost",
            )
        ):
            if low.startswith("instinct"):
                seen_instinct = True
            # Damage lines often continue with bare "d6 (...)" on next line
            if (
                stats
                and re.match(r"^\d{0,2}d\d+", low)
                and stats[-1].lower().startswith("damage")
            ):
                stats[-1] = _cat(stats[-1], line)
            else:
                stats.append(line)
        elif re.match(r"^\d{0,2}d\d+", low) and stats:
            stats[-1] = _cat(stats[-1], line)
        # ">" is how Book II's design sidebars bullet a move — the only
        # sign a move list has begun when the block's INSTINCT shares a line
        # with its SPECIAL QUALITIES (the Infected Hagr).
        elif line.startswith(("•", "·", ">")):
            item = _same(line.lstrip("•·> ").strip(), line)
            # After flavor notes (or a Questions section), trailing bullets
            # are options/requirements — keep them in notes, not moves.
            if in_questions or (other and seen_instinct and moves):
                other.append(_same("• " + item, item))
            else:
                moves.append(item)
        elif low.startswith("when ") or re.match(r"pick \d+ on each line\b", low):
            other.append(line)
        else:
            # Continue a Damage line that wrapped mid-parenthetical. The
            # Damage may share its line with HP and Armor ("HP 16; Armor 0
            # Damage knife d8 (hand, messy," / "1 piercing, advantage)"), so
            # the test is that the last stat holds a Damage at all — and an
            # open parenthesis is proof the line broke inside the tags.
            if stats and "damage" in stats[-1].lower() and (
                stats[-1].count("(") > stats[-1].count(")")
                or line.startswith("(")
                or line[0:1].islower()
                or low.startswith(
                    ("maw ", "1 piercing", "piercing)", "advantage)", "messy,")
                )
                or stats[-1].endswith(",")
                or stats[-1].endswith("(")
                or re.match(r"^\d{0,2}d\d+", low)
            ):
                stats[-1] = _cat(stats[-1], line)
                continue
            # After instinct, short action phrases are moves (not more stats)
            if seen_instinct or (
                stats and any(s.lower().startswith("instinct") for s in stats)
            ):
                seen_instinct = True
                if low.startswith("instinct"):
                    stats.append(line)
                    continue
                # Long / narrative prose after the block → flavor notes, not moves
                is_bullet = line.startswith("•") or line.startswith("·")
                is_prose = (
                    not is_bullet
                    and line[0:1].isupper()
                    and (
                        len(line) > 55
                        or bool(other)
                        or low.startswith(
                            ("a ", "an ", "the ", "she ", "he ", "they ", "then ")
                        )
                    )
                )
                if is_prose:
                    other.append(line)
                    continue
                # "Mercilessly cut down the condemned," / "and any who
                # protect them": a move wrapping onto a lower-case line.
                if moves and not other and line[0:1].islower():
                    moves[-1] = _cat(moves[-1], line)
                    continue
                if len(line) < 100:
                    moves.append(_same(line.lstrip("•·> ").strip(), line))
                    continue
            if moves and not looks_like_heading(line) and line[0:1].islower():
                moves[-1] = _cat(moves[-1], line)
            else:
                other.append(line)

    moves = [m for m in moves if m.strip()]
    # Drop accidental second-creature tag lines from other
    notes = []
    for o in other:
        # A stat line opens with HP; a note may mention HP in passing ("A
        # large Hollow Fae is tougher than shown above: 23 HP and +1
        # damage…") and was being dropped as the next creature's.
        # …and a tag line is a short list, never sentences: this note
        # names *large*, *huge* and *reach* and read as one.
        plain_o = _defmt(o)
        stray_tags = looks_like_tag_line(o) and not re.search(r"[.!?:]\s", plain_o)
        if stray_tags or re.match(r"\s*HP\s*\d", plain_o):
            continue
        notes.append(o)

    def lf(t: str) -> str:
        return linkify_pages(t, lookup, current_slug, section_index, **lkw)

    def rr(t: str) -> str:
        return render_rich_text(t, lf)

    id_attr = f' id="{html.escape(anchor_id)}"' if anchor_id else ""
    cls = "stat-block" + (f" {variant}" if variant else "")
    parts = [
        f'<div class="{cls}"{id_attr}>{token_html(current_slug, anchor_id)}'
        f'<h3 class="stat-name">{icon_html}'
        f'{html.escape(_stat_name(name + name_tags if name_tags else pv(name)))}</h3>'
    ]
    if tags:
        parts.append(f'<p class="stat-tags">{rr(pv(tags))}</p>')
    if stats:
        # One stat to a line, the way the book sets them. The extractor
        # sometimes hands two on one line ("Armor 0 Damage gore") — a label
        # opening mid-line is where the book's line broke.
        rows: list[str] = []
        for s in stats:
            rows.extend(
                _same(p.strip(" ;"), s)
                for p in re.split(
                    r"\s+(?=(?:Damage|Instinct|Special [Qq]ualit(?:y|ies)|Cost)\b)",
                    s,
                )
                if p.strip(" ;")
            )
        compact = "<br>".join(bold_stat_labels(rr(pv(r))) for r in rows)
        # The design sidebars run a whole stat block onto one line with
        # its labels in capitals ("… (size) DAMAGE … INSTINCT …"). Break
        # it after rendering, not before: a translation that writes those
        # labels in its own script has none to find, and stays the one
        # line it was written as rather than losing its translation.
        compact = _CAPS_LABEL_BREAK.sub("<br>", compact)
        parts.append(f'<p class="stat-stats">{compact}</p>')
    if moves:
        parts.append('<ul class="stat-moves">')
        for mv in moves:
            parts.append(f"<li>{rr(pv(mv))}</li>")
        parts.append("</ul>")
    for o in notes:
        if o.startswith("• "):
            # bullet note — keep as a compact list item style paragraph
            parts.append(f'<p class="stat-note">• {rr(pv(_same(o[2:], o)))}</p>')
        else:
            note = rr(pv(o))
            # The block is rendered de-tokenized, which costs a note the
            # bold label the book opens it with ("Something interesting:",
            # "Stakes:"). Put it back on whatever the label reads as now —
            # a translation's own words, up to its colon.
            if bold_leads and _defmt(o).startswith(tuple(bold_leads)):
                note = _NOTE_LEAD_RE.sub(r"<strong>\1</strong>", note, count=1)
            parts.append(f'<p class="stat-note">{note}</p>')
    for dice_s, label_s, ents in roll_tables:
        rows_html = "".join(
            f'<tr><th scope="row">{html.escape(num_s)}</th>'
            f"<td>{rr(body_s)}</td></tr>"
            for num_s, body_s in ents
        )
        parts.append(
            f'<div class="roll-table roll-table-inline">'
            f'<div class="roll-table-head">'
            f"{dice_button(dice_s)}"
            f' <span class="roll-label">{html.escape(_roll_label(label_s))}</span>'
            f"</div>"
            f"<table><tbody>{rows_html}</tbody></table>"
            f"</div>"
        )
    if checks:
        # (labelled rows of boxes are picks, set along the line; the ids run on)
        picks = any(c.startswith("\x00") for c in checks) or any(
            re.match(r"pick \d+ on each line\b", _defmt(o).lower()) for o in notes
        )
        group: list[str] = []
        done = 0
        for c in checks + ["\x00"]:
            if not c.startswith("\x00"):
                group.append(c)
                continue
            if group:
                parts.append(render_check_list(
                    group, rr, check_id or "chk", start=done,
                    cls="check-list fs-picks" if picks else "check-list",
                ))
                done += len(group)
                group = []
            if c[1:2] == "\x01":
                parts.append(
                    f'<p class="stat-note"><strong>{rr(pv(c[2:]))}</strong></p>'
                )
            elif c[1:]:
                parts.append(f'<p class="stat-note">{rr(pv(c[1:]))}</p>')
    parts.append("</div>")
    return "".join(parts)


def match_toc_to_sections(
    toc_labels: list[str], sections: list[dict]
) -> list[dict]:
    """
    Match chapter TOC labels to real body section anchors.

    TOC text is often truncated by multi-column PDF extraction
    (\"The flow\" → body heading \"The flow of play\"). Prefer the body's
    full name and id for the sidebar.

    Returns list of {name, id} for sidebar deep links (document order).
    """
    if not toc_labels or not sections:
        return []

    used: set[str] = set()
    out: list[dict] = []

    for label in toc_labels:
        norm = normalize_section_key(label)
        if not norm or len(norm) < 2:
            continue
        # Move-style TOC labels (BOLSTER, TRADE &, DEATH'S) → prefer ALL-CAPS sections
        letters = [c for c in label if c.isalpha()]
        toc_caps = bool(letters) and (
            sum(1 for c in letters if c.isupper()) / len(letters) >= 0.75
        )
        best: dict | None = None
        best_score = 0
        for sec in sections:
            sid = sec.get("id") or ""
            if not sid or sid in used:
                continue
            sname = sec.get("name") or ""
            sn = sec.get("norm") or normalize_section_key(sname)
            if not sn:
                continue
            # Moves declare this: they are retitled for display, so the caps
            # can't be counted off the string any more. Fall back to counting
            # for sections that predate the flag.
            if "caps" in sec:
                sec_caps = bool(sec["caps"])
            else:
                sec_letters = [c for c in sname if c.isalpha()]
                sec_caps = bool(sec_letters) and (
                    sum(1 for c in sec_letters if c.isupper()) / len(sec_letters)
                    >= 0.6
                )
            # Don't let "TRADE &" latch onto prose like "Trade with Gordin's…"
            if toc_caps and not sec_caps:
                continue
            score = 0
            if sn == norm:
                score = 100
            elif sn.startswith(norm) and len(norm) >= 3:
                score = 80 + min(len(norm), 20)
            elif norm.startswith(sn) and len(sn) >= 4:
                score = 55 + min(len(sn), 15)
            elif len(norm) >= 6 and (
                sn.startswith(norm + " ") or f" {norm} " in f" {sn} "
            ):
                score = 45
            # Compact ALL-CAPS moves: "deaths door" vs "death s door"
            if score < 40:
                sn_c = sn.replace(" ", "")
                n_c = norm.replace(" ", "")
                if sn_c == n_c:
                    score = 95
                elif sn_c.startswith(n_c) and len(n_c) >= 4:
                    score = 70
            if toc_caps and sec_caps and score > 0:
                score += 10
            if score > best_score:
                best_score = score
                best = sec
        if best and best_score >= 40:
            used.add(best["id"])
            out.append({"name": best["name"], "id": best["id"]})

    return out


def _is_require_header(line: str) -> bool:
    """True for steading-improvement requirement section headers."""
    L = line.strip()
    if not L:
        return False
    # "Requires all of the following" / "Requires both:" / "Requires getting…"
    # Not prose like "requires ___: if you don't meet the requirements…"
    if re.match(
        r"^Requires?\s+("
        r"all\b|both\b|either\b|one\b|any\b|\d+\b|"
        r"getting\b|the\s+following\b"
        r")",
        L,
        re.I,
    ):
        return True
    # "And then, all of the following" / "And then each of these:"
    if re.match(
        r"^And then,?\s*(?:all |each )?of (?:the following|these)\b",
        L,
        re.I,
    ):
        return True
    # "And either of these, to germinate the seeds:"
    if re.match(
        r"^And (?:either|one|any) of (?:the following|these)\b",
        L,
        re.I,
    ):
        return True
    return False


def _is_require_end(line: str) -> bool:
    L = line.strip()
    if re.match(r"^When you (?:mark|meet) all the requirements\b", L, re.I):
        return True
    if re.match(r"^Henceforth\b", L, re.I):
        return True
    return False


def _is_require_item(line: str) -> bool:
    line = strip_markers(line)
    if not line or not line.strip():
        return False
    L = line.strip()
    if _is_require_header(L) or _is_require_end(L):
        return False
    if re.fullmatch(r"steading improvement", L, re.I):
        return False
    # Don't swallow the next major section
    if L.lower() in {
        "terrain",
        "questions",
        "hooks",
        "places",
        "dangers",
        "discoveries",
        "impressions",
        "lore",
        "names",
        "people",
        "secrets",
        "size",
        "population",
        "prosperity",
        "defenses",
        "resources",
    }:
        return False
    if ROLL_HEADER_RE.match(L) or ROLL_HEADER_DICE_ONLY.match(L):
        return False
    if HP_LINE_RE.search(L):
        return False
    if looks_like_tag_line(L):
        return False
    # Next improvement title in ALL CAPS after a complete block
    if _is_all_caps_label(L) and len(L.split()) <= 4:
        return False
    return len(L) < 220


def render_check_list(
    items: list[str],
    link_fn,
    list_id: str,
    start: int = 0,
    cls: str = "check-list",
) -> str:
    """Interactive checkbox list for steading improvement requirements."""
    if not items:
        return ""
    rows = []
    for idx, item in enumerate(items, start):
        cid = f"{list_id}-{idx}"
        rows.append(
            f'<li class="check-item">'
            f'<label for="{html.escape(cid)}">'
            f'<input type="checkbox" class="wiki-check" id="{html.escape(cid)}" '
            f'data-check-id="{html.escape(cid)}"> '
            f"<span>{link_fn(item)}</span>"
            f"</label></li>"
        )
    return (
        f'<ul class="{cls}" data-check-list="{html.escape(list_id)}">'
        f'{"".join(rows)}</ul>'
    )


def _field(
    key: str,
    cls: str,
    placeholder: str = "",
    aria: str = "",
    span: tuple[int, int] | None = None,
    default: str = "",
    sign: bool = False,
) -> str:
    """A write-in box that remembers what the reader typed.

    ``span`` makes it a spinbox over that range. The steppers are ours rather
    than the browser's: a stat is written "+1" and "+0" on the sheet, and a
    native number input will not hold a leading plus. ``default`` is what the
    box falls back to when it is emptied — nothing in the stat block is ever
    left blank.
    """
    ph = (
        f' placeholder="{html.escape(placeholder)}"' if placeholder else ""
    )
    lab = f' aria-label="{html.escape(aria)}"' if aria else ""
    dflt = f' data-default="{html.escape(default)}"' if default else ""
    val = f' value="{html.escape(default)}"' if default else ""
    box = (
        f'<input type="text" class="wiki-field {html.escape(cls)}" '
        f'data-field-key="{html.escape(key)}"{dflt}{val}{ph}{lab} '
        f'autocomplete="off"'
    )
    if span is None:
        return box + ">"
    box += (
        f' inputmode="numeric" role="spinbutton"'
        f' data-spin-min="{span[0]}" data-spin-max="{span[1]}"'
        f'{" data-spin-sign=\"1\"" if sign else ""}'
        f' aria-valuemin="{span[0]}" aria-valuemax="{span[1]}">'
    )
    return (
        f'<span class="pb-spin">{box}'
        f'<span class="pb-spin-btns" aria-hidden="true">'
        f'<button type="button" class="pb-spin-step" data-step="1" '
        f'tabindex="-1">\u25b4</button>'
        f'<button type="button" class="pb-spin-step" data-step="-1" '
        f'tabindex="-1">\u25be</button>'
        f"</span></span>"
    )


# What each numeric box on a sheet can hold, and what it starts at. Damage is
# missing on purpose: it holds a die expression ("d6", "d8+1"), not a number.
# HP has no entry either — its range and its start are the sheet's own cap.
PLAYBOOK_SPANS: dict[str, tuple[int, int]] = {
    "stat": (-3, 5),
    "Armor": (0, 10),
    "XP": (0, 99),
    "Level": (1, 10),
}
# A fresh sheet: no stat assigned yet, full health, first level.
PLAYBOOK_DEFAULTS: dict[str, str] = {
    "stat": "+0",
    "Armor": "0",
    "XP": "0",
    "Level": "1",
}


def render_playbook_stats(block: dict, slug: str, link_fn) -> str:
    """The stat block off the top of a sheet's second page.

    Six scores over three debilities over five tracks. The debility sits on a
    bracket under the pair of stats it dims, the way the sheet prints it, and
    ticking it marks both of them.
    """
    stats = block.get("stats") or []
    debs = block.get("debilities") or []
    tracks = block.get("tracks") or []
    # The name is clipped to the cell, so the abbreviation under it is what
    # carries the roll — it never truncates.
    cells = "".join(
        f'<div class="pb-stat" data-stat="{html.escape(abbr)}">'
        f'<span class="pb-stat-name" title="{html.escape(UI("stat_names/" + name, name))}">'
        f"{html.escape(UI('stat_names/' + name, name))}</span>"
        + _field(
            f"{slug}:stat-{abbr.lower()}",
            "pb-stat-box",
            aria=UI("stat_names/" + name, name),
            span=PLAYBOOK_SPANS["stat"],
            default=PLAYBOOK_DEFAULTS["stat"],
            sign=True,
        )
        + f'<button type="button" class="pb-stat-abbr pb-roll" '
        # data-roll-stat is the key the debilities and js match on, so it
        # stays English; only the printed abbreviation is localized.
        f'data-roll-stat="{html.escape(abbr)}" '
        f'title="{html.escape(UI("stat_roll_title", STAT_ROLL_TITLE, stat=UI("stat_abbr/" + abbr, abbr)))}">'
        f"({html.escape(UI('stat_abbr/' + abbr, abbr))})</button></div>"
        for name, abbr in stats
    )
    debils = "".join(
        f'<label class="pb-debility" data-stats="{html.escape(" ".join(pair))}">'
        f'<input type="checkbox" class="wiki-check pb-debility-box" '
        f'id="deb-{html.escape(name)}" '
        f'data-check-id="deb-{html.escape(name)}">'
        f'<span class="pb-debility-name">{html.escape(UI("debilities/" + name, name))}</span></label>'
        for name, pair in debs
    )
    row2 = []
    for label in tracks:
        # Damage and HP carry the sheet's own die and cap.
        printed = ""
        shown = UI("tracks/" + label, label)
        if label == "Damage":
            printed = block.get("die") or ""
        elif label == "HP":
            shown = block.get("hp") or "HP"
        span = PLAYBOOK_SPANS.get(label)
        default = PLAYBOOK_DEFAULTS.get(label, "")
        if label == "Damage":
            # A die, not a number — no steppers, but never blank either.
            default = printed
        elif label == "HP":
            # The sheet prints the cap in the label ("HP (max 18)"); a fresh
            # character is at it.
            cap = re.search(r"\d+", shown)
            top = int(cap.group(0)) if cap else 20
            span = (0, top)
            default = str(top)
            shown = T(shown)
        box = _field(
            f"{slug}:track-{label.lower()}",
            "pb-track-box",
            aria=shown,
            span=span,
            default=default,
        )
        if label == "Damage":
            # The damage box holds a die, so its label rolls it.
            name_html = (
                f'<button type="button" class="pb-track-name pb-roll" '
                f'data-roll-damage="{html.escape(printed)}" '
                f'title="{html.escape(UI("damage_roll_title", DAMAGE_ROLL_TITLE))}">{html.escape(shown)}</button>'
            )
        else:
            name_html = (
                f'<span class="pb-track-name">{html.escape(shown)}</span>'
            )
        row2.append(f'<div class="pb-track">{box}{name_html}</div>')
    gloss = block.get("gloss") or ""
    gloss_html = (
        f'<p class="pb-stats-gloss">{link_fn(gloss)}</p>' if gloss else ""
    )
    return (
        '<section class="pb-stats">'
        f'<h2 id="stats">{html.escape(UI("stats", "Stats"))}</h2>'
        f"{gloss_html}"
        f'<div class="pb-stat-grid">{cells}</div>'
        f'<div class="pb-debilities">{debils}</div>'
        f'<div class="pb-track-grid">{"".join(row2)}</div>'
        "</section>"
    )


def render_playbook_write(label: str, key: str) -> str:
    """The sheet's ruled name box ("I am called…")."""
    return (
        '<div class="pb-write">'
        f'<span class="pb-write-label">{html.escape(T(label))}</span>'
        + _field(key, "pb-write-box", aria=T(label))
        + "</div>"
    )


def render_playbook_steps(steps: list[tuple[str, str]], link_fn) -> str:
    """The introductions walkthrough — a numbered step per plaque."""
    if not steps:
        return ""
    rows = "".join(
        f'<li class="pb-step"><span class="step-badge">{html.escape(num)}</span>'
        f"<div>{link_fn(text)}</div></li>"
        for num, text in steps
    )
    return f'<ol class="pb-steps">{rows}</ol>'


def render_sheet_checks(items: list[dict], link_fn, list_id: str) -> str:
    """A sheet's checkbox list — moves, possessions, appearance, names.

    Two things set it apart from an ordinary checklist: an item can hang
    under the one above it (Borrow Power under Spirit Tongue), and an item
    can come pre-marked, which on a sheet means a move you start with rather
    than one you may take. Those are printed, not chosen, so they are ticked
    and locked.
    """
    if not items:
        return ""
    rows = []
    for idx, item in enumerate(items):
        body = link_fn(item["text"])
        cont = "".join(
            f'<p class="li-cont">{link_fn(c)}</p>'
            for c in (item.get("cont") or [])
        )
        cls = "check-item"
        if item.get("sub"):
            cls += " is-sub"
        if item.get("fixed"):
            rows.append(
                f'<li class="{cls} is-fixed">'
                f'<span class="check-fixed" role="img" '
                f'aria-label="{html.escape(UI("start_with", "You start with this"))}">'
                f'<input type="checkbox" checked disabled tabindex="-1"></span>'
                f"<span>{body}</span>{cont}</li>"
            )
            continue
        cid = f"{list_id}-{idx}"
        rows.append(
            f'<li class="{cls}">'
            f'<label for="{html.escape(cid)}">'
            f'<input type="checkbox" class="wiki-check" id="{html.escape(cid)}" '
            f'data-check-id="{html.escape(cid)}"> '
            f"<span>{body}</span>"
            f"</label>{cont}</li>"
        )
    return (
        f'<ul class="check-list sheet-checks" '
        f'data-check-list="{html.escape(list_id)}">{"".join(rows)}</ul>'
    )


def render_mark_track(n: int, list_id: str, label: str = "Progress") -> str:
    """Horizontal checkbox track for major-arcana progress marks (☐ ☐ ☐ …)."""
    if n <= 0:
        return ""
    steps = []
    for idx in range(n):
        cid = f"{list_id}-{idx}"
        steps.append(
            f'<label class="track-step" for="{html.escape(cid)}" title="Mark {idx + 1}">'
            f'<input type="checkbox" class="wiki-check" id="{html.escape(cid)}" '
            f'data-check-id="{html.escape(cid)}" aria-label="Mark {idx + 1}">'
            f"</label>"
        )
    return (
        f'<div class="arcana-track" data-check-list="{html.escape(list_id)}">'
        f'<span class="track-label">{html.escape(label)}</span>'
        f'<span class="track-steps">{"".join(steps)}</span>'
        f"</div>"
    )


def _benefit_continues(line: str) -> bool:
    """Prose that continues a steading-improvement benefit section."""
    L = line.strip()
    if not L:
        return False
    if _is_require_header(L) or _is_all_caps_label(L):
        return False
    if re.fullmatch(r"steading improvement", L, re.I):
        return False
    if ROLL_HEADER_RE.match(L) or ROLL_HEADER_DICE_ONLY.match(L):
        return False
    if re.match(
        r"^(When you|Henceforth|Also,|Stonetop gains|Every |The steading|"
        r"You can |You may |This |These )",
        L,
        re.I,
    ):
        return True
    # Longer prose that isn't a short section heading
    if len(L) > 50 and not (looks_like_heading(L) and len(L.split()) <= 5):
        return True
    return False


def _render_steading_block_rich(
    lines: list[str],
    start: int,
    link_fn,
    anchors: "AnchorRegistry",
    next_check_id,
    rich_fn,
) -> tuple[str, int]:
    """
    Render a steading-improvement block from the rich marker stream.

    Gathers the block's marker lines (checkbox titles/requirements plus the
    plain group-headers, blurb, and benefit paragraphs between them),
    converts them to the plain-text form that ``try_parse_improvement_block``
    understands, and delegates to it so multi-group requirements ("And then,
    all of the following…"), blurbs, and wrapped titles render correctly.

    Returns (html, next_index).
    """
    n = len(lines)
    i = start
    plain: list[str] = ["steading improvement"]
    # Beside each plain line, the provenance tags of the line it came
    # from, so the title the parser gathers can be translated.
    ptags: list[str] = [""]
    while i < n:
        L = lines[i]
        if L.startswith(M_C):
            raw = L[len(M_C):]
            bp, full = split_bold_prefix(raw)
            if bp and _is_all_caps_label(bp):
                # Checkbox on a title line: emit the name, then any trailing
                # text (a blurb or a group-header) as its own line.
                plain.append(bp)
                ptags.append("".join(TAG_RE.findall(L)))
                rest = full[len(bp):].strip()
                if rest:
                    plain.append(rest)
                    ptags.append("")
            else:
                plain.append(strip_markers(L).strip())
                ptags.append("".join(TAG_RE.findall(L)))
            i += 1
            continue
        if L.startswith("\x02"):
            break  # heading / table / other structure ends the block
        plain.append(strip_markers(L).strip())
        ptags.append("".join(TAG_RE.findall(L)))
        i += 1

    parsed = try_parse_improvement_block(
        plain, 0, link_fn, anchors, next_check_id, line_tags=ptags
    )
    if parsed is not None:
        html_block, consumed = parsed
        # Anything the parser did not consume → plain paragraphs
        tail = "".join(
            f"<p>{link_fn(t)}</p>" for t in plain[consumed:] if t.strip()
        )
        return html_block + tail, i

    # Fallback: render whatever we gathered as paragraphs
    body = "".join(f"<p>{link_fn(t)}</p>" for t in plain[1:] if t.strip())
    return f'<div class="steading-improvement">{body}</div>', i


def _render_artifact_block_rich(
    lines: list[str],
    start: int,
    title: str,
    link_fn,
    anchors: "AnchorRegistry",
) -> tuple[str, int]:
    """
    Render a tagged artifact / discovery as a card block.

    Layout (from the rich stream):
        M_H3  <title>            (already consumed → passed as ``title``)
        <arcana tag line>        ("magical", "hand, magical, +1 damage", …)
        <description prose …>
        [Something interesting: …]
        [Something useful: …]
    Prose lines are re-flowed into paragraphs, breaking before the "Something
    …" notes and at sentence boundaries. Returns (html, next_index).
    """
    n = len(lines)
    i = start + 1  # skip the heading line
    # One or more tag lines (PDF often wraps ", close, thrown," + "1 piercing").
    # De-tokenized for CSS-styled italic tags; strip stray lead commas.
    tag_bits: list[str] = []
    while i < n and not lines[i].startswith("\x02"):
        raw = lines[i]
        if not (
            _is_item_tag_line(raw)
            or _is_pure_arcana_tag_line(strip_markers(_defmt(raw)))
        ):
            break
        t = strip_markers(_defmt(raw)).strip().lstrip(", ").strip()
        t = re.sub(r"^[\x04\x06,\s]+", "", t).strip().rstrip(",")
        if t:
            tag_bits.append(t)
        i += 1
    tags = ", ".join(tag_bits)

    # Body keeps inline formatting sentinels for rendering
    body: list[str] = []
    while i < n and not lines[i].startswith("\x02"):
        b = lines[i].strip()
        if b:
            body.append(b)
        i += 1

    # Re-flow into paragraphs; decisions use de-tokenized text
    paras: list[tuple[str, bool]] = []  # (token_text, is_note)
    for L in body:
        dL = _defmt(L)
        if not dL:
            continue
        note = bool(
            re.match(r"^(Something (?:interesting|useful)\b|When you\b)", dL, re.I)
        )
        if not paras:
            paras.append((L, note))
        elif note:
            paras.append((L, True))
        elif _defmt(paras[-1][0]).rstrip().endswith((".", "!", "?")) and dL[:1].isupper():
            paras.append((L, False))
        else:
            prev, pn = paras[-1]
            body_pv, tail_pv = _split_trailing_fmt(prev.rstrip())
            lead_pv, rest_pv = _split_leading_fmt(L)
            if body_pv.endswith("-") and strip_tags(rest_pv)[:1].islower():
                paras[-1] = (body_pv[:-1] + _cancel_fmt_seam(tail_pv, lead_pv) + rest_pv, pn)
            else:
                paras[-1] = (prev + " " + L, pn)

    disc_name = titlecase_name(strip_tags(title).rstrip(":"))
    hid = anchors.add(disc_name)
    # Shown translated where a translation has the title — asked for with
    # the tags of the lines the title was gathered from.
    disc_shown = T(disc_name + "".join(TAG_RE.findall(title)))
    parts = [
        f'<div class="discovery-block" id="{html.escape(hid)}">',
        f'<h3 class="discovery-name">{DISCOVERY_ICON_HTML}{html.escape(disc_shown)}</h3>',
    ]
    if tags:
        parts.append(f'<p class="discovery-tags">{link_fn(tags)}</p>')
    for text, note in paras:
        cls = ' class="discovery-note"' if note else ""
        parts.append(f"<p{cls}>{link_fn(text)}</p>")
    parts.append("</div>")
    return "".join(parts), i


def try_parse_improvement_block(
    lines: list[str],
    start: int,
    link_fn,
    anchors: AnchorRegistry,
    next_check_id,
    line_tags: list[str] | None = None,
) -> tuple[str, int] | None:
    """
    Parse a steading improvement (or similar) requirement block with checkboxes.

    Returns (html, next_index) or None if lines[start] is not a block start.
    """
    n = len(lines)
    if start >= n:
        return None
    line = lines[start].strip()
    starts_si = bool(re.fullmatch(r"steading improvement", line, re.I))
    starts_req = _is_require_header(line) and bool(
        re.match(r"^Requires?\b", line, re.I)
    )
    starts_caps = _is_all_caps_label(line) and any(
        _is_require_header(lines[start + k])
        and re.match(r"^Requires?\b", lines[start + k].strip(), re.I)
        for k in range(1, min(5, n - start))
    )
    if not (starts_si or starts_req or starts_caps):
        return None

    j = start
    kind = ""
    if starts_si:
        kind = "Steading improvement"
        j += 1

    title_parts: list[str] = []
    title_tags = ""  # the provenance of plain title lines (``line_tags``)
    while (
        j < n
        and _is_all_caps_label(lines[j])
        and not _is_require_header(lines[j])
    ):
        title_parts.append(lines[j].strip())
        if line_tags and j < len(line_tags):
            title_tags += line_tags[j]
        j += 1
        if len(title_parts) >= 4:
            break
    title = " ".join(title_parts)

    blurb = ""
    if (
        j < n
        and not _is_require_header(lines[j])
        and not _is_require_end(lines[j])
        and not _is_all_caps_label(lines[j])
        and len(lines[j]) < 160
        and any(
            _is_require_header(lines[j + k])
            and re.match(r"^Requires?\b", lines[j + k].strip(), re.I)
            for k in range(0, min(3, n - j))
        )
    ):
        if not _is_require_header(lines[j]):
            blurb = lines[j].strip()
            j += 1

    if j >= n or not (
        _is_require_header(lines[j])
        and re.match(r"^Requires?\b", lines[j].strip(), re.I)
    ):
        return None

    block_start = j
    # The title may be gathered from several lines: retitled plain, and
    # asked for with the tags of the lines it came from.
    title_tags += "".join(TAG_RE.findall(title))
    # A title set in two bold runs ("<b>TRADE WITH</b> <b>BARRIER PASS</b>")
    # keeps the second run's sentinels otherwise, and they reach the page.
    title = titlecase_label(_defmt(strip_tags(title)))
    hid = anchors.add(title or "Steading improvement", caps_label=True)
    parts = [f'<div class="steading-improvement" id="{html.escape(hid)}">']
    if kind or starts_si:
        parts.append(f'<p class="si-kind">{html.escape(T("Steading improvement"))}</p>')
    if title:
        parts.append(f'<h3 class="si-title">{html.escape(T(title + title_tags))}</h3>')
    if blurb:
        parts.append(f'<p class="si-blurb">{link_fn(blurb)}</p>')

    n_checks = 0
    # Requirement groups (Requires… / And then, all of the following…)
    while j < n and _is_require_header(lines[j]):
        header = lines[j].strip().rstrip(":")
        j += 1
        if header.endswith("?"):
            parts.append(f'<p class="si-requires">{html.escape(T(header))}</p>')
        else:
            parts.append(f'<p class="si-requires">{html.escape(T(header))}:</p>')
        items: list[str] = []
        while j < n and _is_require_item(lines[j]):
            items.append(strip_markers(lines[j]).strip())
            j += 1
        if items:
            # Guard against runaway false positives (prose treated as items)
            if len(items) > 30:
                return None
            n_checks += len(items)
            parts.append(
                render_check_list(items, link_fn, next_check_id(title or "req"))
            )

    # Must have actually produced checklist items and advanced
    if n_checks == 0 or j <= block_start:
        return None

    # Benefits: When you mark… / Henceforth…
    while j < n and (
        re.match(r"^When you (?:mark|meet) all the requirements\b", lines[j], re.I)
        or re.match(r"^Henceforth\b", lines[j], re.I)
        or (
            parts
            and _benefit_continues(lines[j])
            and re.match(r"^(Also,|Stonetop gains|Every )", lines[j], re.I)
        )
    ):
        parts.append(f"<p>{link_fn(lines[j])}</p>")
        j += 1
        while j < n and _benefit_continues(lines[j]):
            # Stop if this looks like a new short section title
            L2 = lines[j].strip()
            if looks_like_heading(L2) and len(L2.split()) <= 4 and len(L2) < 40:
                if not re.match(
                    r"^(When |Henceforth|Also|Stonetop|Every |The steading)",
                    L2,
                    re.I,
                ):
                    break
            parts.append(f"<p>{link_fn(lines[j])}</p>")
            j += 1

    parts.append("</div>")
    if j <= start:
        return None
    return "\n".join(parts), j


# The last few tags of a wrapped tag line: lowercase words, no digits.
# A sheet's check items, and the bold name a move's opens with (past any
# provenance tag set after the opening sentinel).
_CHECK_MARKS = (M_C, M_C2, M_CX, M_CX2)
_MOVE_GLOSS_RE = re.compile(r"^(.*?\S)(\s*\([^()]*\))$")


def _is_move_label(line: str) -> bool:
    """A move's name in capitals, maybe followed by a gloss in brackets that
    the book sets in mixed case ("PERSUADE (vs. NPCs)"): judged on the name."""
    if _is_all_caps_label(line):
        return True
    m = _MOVE_GLOSS_RE.match(_defmt(line).strip())
    return bool(m) and len(m.group(0)) <= 55 and _is_all_caps_label(m.group(1))


def _move_label_title(label: str) -> str:
    """Recase a move's name, leaving a bracketed gloss as printed."""
    if not _is_all_caps_label(label):
        m = _MOVE_GLOSS_RE.match(_defmt(label).strip())
        if m:
            return titlecase_label(m.group(1)) + m.group(2)
    return titlecase_label(label)


_MOVE_NAME_RE = re.compile(r"^\s*(?:• )?\x04([^\x04\x05]+)\x05")
# The headings a sheet's moves are listed under: a playbook's Moves, an
# insert's Terrible Purpose and Consequences.
_MOVE_HEADS = ("moves", "terrible purpose")
# Pages that are a list of moves from their first line, under no heading at
# all: the Lightbearer's Invocations, each ruled off from the next.
MOVE_LIST_PAGES = {"invocations"}


def _is_named_move(line: str) -> bool:
    """A check item that opens with a bold name in capitals — a move, where
    a box without one is a choice the move above it offers. A plain line
    bulleted the same way (the Ghost's "• UNLIVING …") is a move too, one
    the insert gives outright."""
    body = None
    if line.startswith("• "):
        body = line
    for marker in (M_CX2, M_CX, M_C2, M_C):
        if line.startswith(marker):
            body = line[len(marker):]
            break
    if body is None:
        return False
    m = _MOVE_NAME_RE.match(body)
    if not m:
        return False
    name = _defmt(m.group(1))
    return name == name.upper() and any(c.isalpha() for c in name)


def _under_moves(lines: list[str], i: int, slug: str = "") -> bool:
    """Whether line ``i`` sits under a heading that lists a sheet's moves."""
    if slug in MOVE_LIST_PAGES:
        return True
    for j in range(i - 1, -1, -1):
        for marker in (M_H2, M_H3):
            if lines[j].startswith(marker):
                head = _defmt(lines[j][len(marker):]).strip().lower()
                return head in _MOVE_HEADS or head.endswith("consequences")
    return False


# A note's lead-in label in rendered HTML: the words up to its first colon.
_NOTE_LEAD_RE = re.compile(r"^([^<>:：]{1,60}[:：])")
# ...and in a corpus line: a short bold run closing on, or just before, a colon.
_BOLD_LEAD_RE = re.compile(r"^\x04([^\x04\x05]{1,40}?)(:?)\x05(:?)")
# A stat block's own lines open on one of its bold labels.
_STAT_LINE_OPEN_RE = re.compile(
    r"^\s*(?:HP|Armor|Damage|Special qualities|Instinct)\b", re.I
)
_TAG_TAIL_RE = re.compile(r"^[a-z][a-z\-\']*(?:,\s*[a-z][a-z\-\']*){0,2},?$")


def _join_wrapped_stat_heads(lines: list[str]) -> list[str]:
    """Rejoin a stat block's name or tag line that the book wrapped.

    The worked examples in Book II's design sidebars (Livrothos in Primordial
    Powers, Myghal in Barrow Builders) set a stat block in plain type, and
    wrap both the name ("LIVROTHOS," / "CLEANSING FLAME") and the tags
    ("Solitary, undead, corrupted, paranoid," / "magical, hoarder,
    terrifying"). Read line by line, the second half of the tags looks like
    the tag line and the first half like the creature's name — which is how
    both came out named "Solitary, …,". Joined, they are the name and tag
    lines the creature detector expects.

    Only a line ending on a comma is joined — a name or a tag list never ends
    on one, so the comma is the wrap — and only just above an HP line, and
    only two tag lines, or two all-caps lines. Plain lines only: nothing
    carrying a structural marker is touched. Joining keeps both lines'
    provenance tags, so a translation still finds its fields.
    """
    def caps(t: str) -> bool:
        letters = [c for c in t if c.isalpha()]
        return bool(letters) and all(c.isupper() for c in letters)

    out = list(lines)
    i = 0
    while i < len(out) - 1:
        a, b = out[i], out[i + 1]
        if a.startswith(M_H3) and b.startswith(M_H3) and i + 2 < len(out):
            # A creature's name heading wrapped over two lines ("Ferocedes
            # Ogran, ghostly" / "Forge Lord", The Ruined Tower): the first
            # half ends on a lowercase word after a comma, and the tags
            # follow. Split, the second half read as a tag and the whole tag
            # line, pieced from three lines, matched no translation.
            da = _defmt(a[len(M_H3):]).strip()
            nxt = out[i + 2]
            if (
                re.search(r",\s*[a-z][\w\-]*$", da)
                and not nxt.startswith("\x02")
                and looks_like_tag_line(_defmt(nxt))
            ):
                out[i] = a.rstrip() + " " + b[len(M_H3):].lstrip()
                del out[i + 1]
                continue
        if a.startswith("\x02") or b.startswith("\x02"):
            i += 1
            continue
        da, db = _defmt(a).strip(), _defmt(b).strip()
        if not da.endswith(",") or not db:
            i += 1
            continue
        near_hp = any(
            HP_LINE_RE.search(_defmt(out[j]))
            for j in range(i + 2, min(i + 5, len(out)))
            if not out[j].startswith("\x02")
        )
        tag_wrap = looks_like_tag_line(da) and (
            looks_like_tag_line(db)
            # …or its last tag or two, too short to look like a tag line
            # by themselves ("Solitary, large, terrifying, hardy," /
            # "magical").
            or bool(_TAG_TAIL_RE.match(db))
        )
        name_wrap = caps(da) and caps(db) and len(db) <= 40
        if near_hp and (tag_wrap or name_wrap):
            out[i] = a.rstrip() + " " + b.lstrip()
            del out[i + 1]
            continue  # the joined line may wrap on into the next
        i += 1
    return out


_CLASS_PLAYBOOKS = frozenset((
    "the-blessed", "the-fox", "the-heavy", "the-judge", "the-lightbearer",
    "the-marshal", "the-ranger", "the-seeker", "the-would-be-hero",
))
_PICKS_LEAD_RE = re.compile(r"\b1 on each line\b", re.I)


def _picks_row(kept: list[str]) -> bool:
    """True when the boxes ending ``kept`` stand under a "Choose 1 on each
    line" paragraph — rows the reader picks one from, set along the line."""
    k = len(kept) - 1
    while k >= 0 and (kept[k].startswith(M_C) or kept[k] == M_CR):
        # …or are the words a move offers, printed as a grid inside its card
        # (the Would-Be Hero's Destined).
        if kept[k].startswith(M_C) and _is_named_move(kept[k]):
            return True
        k -= 1
    return k >= 0 and bool(_PICKS_LEAD_RE.search(_defmt(strip_markers(kept[k]))))


# "(continued on next page)" / "(continued from previous page)": a worked
# example broken over a page turn says so in print; on one page it is noise.
_CONTINUED_RE = re.compile(
    r"^\(continued (?:on|from) (?:the )?(?:next|previous) page\)$", re.I
)


# The dice the book draws (Playing the Game, "Rolling"): the corpus keeps only
# the type set between the drawings ("+ + + 1 = 8", and an "X" for a die
# struck out), so the faces are given here, per page, in order — "x" marks
# the die discarded. The modifier and the total are read off the line.
ROLL_FIGURES = {
    "playing-the-game": ("2 5", "x2 5 4", "2 x5 4"),
}
_ROLL_LINE_RE = re.compile(r"(?:\+ )+(\d+) = (\d+)")
_ROLL_MARK = "@@ROLLFIGURE%d@@"
_PIPS = {
    1: ((12, 12),),
    2: ((7, 7), (17, 17)),
    3: ((7, 7), (12, 12), (17, 17)),
    4: ((7, 7), (17, 7), (7, 17), (17, 17)),
    5: ((7, 7), (17, 7), (12, 12), (7, 17), (17, 17)),
    6: ((7, 6.5), (17, 6.5), (7, 12), (17, 12), (7, 17.5), (17, 17.5)),
}


def _roll_figure_html(faces: str, mod: str, total: str) -> str:
    """One of the book's roll diagrams: dice, the stat box, the total."""
    parts: list[str] = []
    said: list[str] = []
    for face in faces.split():
        cut = face.startswith("x")
        n = int(face.lstrip("x"))
        pips = "".join(f'<circle class="rf-pip" cx="{x}" cy="{y}" r="2.2"/>' for x, y in _PIPS[n])
        cross = (
            '<path class="rf-cross" d="M1 3 L23 21 M22 2 L2 22"/>' if cut else ""
        )
        parts.append(
            f'<svg class="rf-die{" rf-cut" if cut else ""}" viewBox="0 0 24 24" '
            f'aria-hidden="true"><rect class="rf-face" x="1.5" y="1.5" width="21" '
            f'height="21" rx="4.5"/>{pips}{cross}</svg>'
        )
        said.append(f"({n})" if cut else str(n))
    name = html.escape(UI("stat_names/Strength", "Strength"))
    parts.append(
        f'<span class="rf-stat"><span class="rf-stat-name">{name}</span>'
        f'<span class="rf-stat-val">+{mod}</span>'
        '<span class="rf-stat-abbr">(STR)</span></span>'
    )
    label = html.escape(" + ".join(said) + f" + {mod} = {total}")
    return (
        f'<div class="roll-figure" role="img" aria-label="{label}">'
        + '<span class="rf-op">+</span>'.join(parts)
        + f'<span class="rf-op">=</span><strong class="rf-total">{total}</strong></div>'
    )


def structure_html(
    lines: list[str],
    article_title: str,
    lookup: dict[int, dict],
    articles: list[dict],
    current_slug: str | None,
    section_index: dict | None = None,
    anchors: AnchorRegistry | None = None,
    *,
    lookups: dict[str, dict[int, dict]] | None = None,
    section_indexes: dict[str, dict] | None = None,
    current_book: str | None = None,
    page_blocks: list[dict] | None = None,
) -> tuple[str, list[dict]]:
    """Turn cleaned lines into structured HTML (tables, stat blocks, lists).

    Returns (html, sections) where sections is [{id, name, norm}, ...].
    """
    lines = _join_wrapped_stat_heads(list(lines))  # rewritten in place below
    # Where blocks.json says a block begins and ends on this page. A line an
    # end stops part-way through is cut in two first; both are matched after
    # the join above, so the indices are the ones the loop walks.
    lines = block_cut_lines(page_blocks or [], lines)
    # Paragraph space (M_PB): whatever the line above it is part of — a
    # table's last row, a stat block — ends there. Read into the same
    # end-of-block marks blocks.json sets, then dropped.
    para_ends: set[int] = set()
    kept: list[str] = []
    roll_faces = ROLL_FIGURES.get(current_slug or "", ())
    roll_figs: list[str] = []
    for idx, ln in enumerate(lines):
        if roll_faces:
            bare = strip_markers(_defmt(ln)).strip()
            if bare == "X":
                continue  # the stroke through a die: drawn with the figure
            m_roll = _ROLL_LINE_RE.fullmatch(bare)
            if m_roll and len(roll_figs) < len(roll_faces):
                kept.append(_ROLL_MARK % len(roll_figs))
                roll_figs.append(
                    _roll_figure_html(roll_faces[len(roll_figs)], *m_roll.groups())
                )
                continue
        if _CONTINUED_RE.match(strip_markers(ln).strip()):
            continue  # print furniture: a box carried over a page turn
        if ln == M_PB:
            # ...except above a stat line: the space the book sets between a
            # creature's tags and its "HP 31; Armor 4" is inside the block
            # (the Bronze Colossus ended on its tag line).
            nxt = lines[idx + 1] if idx + 1 < len(lines) else ""
            if "\x04" in nxt and _STAT_LINE_OPEN_RE.match(_defmt(nxt)):
                continue
            if kept:
                para_ends.add(len(kept) - 1)
            continue
        if ln == M_CR and current_slug in _CLASS_PLAYBOOKS and not _picks_row(kept):
            # A class playbook's row break counts only under "Choose 1 on
            # each line" (Appearance): elsewhere the boxes are one list
            # (the Destined's words, a sacred pouch's contents).
            continue
        kept.append(ln)
    lines = kept
    listed_starts, listed_ends = block_line_marks(page_blocks or [], lines)
    para_end = {"kind": "paragraph"}
    for k in para_ends:
        listed_ends.setdefault(k, para_end)
    out: list[str] = []
    i = 0
    n = len(lines)
    if anchors is None:
        anchors = AnchorRegistry()
    link_kw = {
        "lookups": lookups,
        "section_indexes": section_indexes,
        "current_book": current_book,
    }
    check_list_n = 0

    def peek(k=0):
        j = i + k
        return lines[j] if 0 <= j < n else ""

    def link(text: str) -> str:
        return linkify_pages(
            text, lookup, current_slug, section_index, **link_kw
        )

    # A list item or numbered entry is built de-tokenized, which loses its
    # provenance tags; each such string remembers the tags of the lines it
    # came from and gets them back, as a suffix, when it is rendered.
    prov: dict[str, str] = {}

    def _plain(l: str) -> str:
        p = _defmt(l)
        t = "".join(TAG_RE.findall(l))
        if t:
            prov[p] = t
        return p

    def _glue(r: str, a: str, b: str) -> str:
        """``r``, made of ``a`` and ``b`` in some way, keeps both their tags."""
        t = prov.get(a, "") + prov.get(b, "")
        if t:
            prov[r] = t
        return r

    def _cat(a: str, b: str) -> str:
        return _glue(a + " " + b, a, b)

    def _same(new: str, old: str) -> str:
        t = prov.get(old, "")
        if t and new != old:
            prov[new] = t
        return new

    def pv(t: str) -> str:
        return t + prov.get(t, "")

    def next_check_id(prefix: str = "req") -> str:
        nonlocal check_list_n
        check_list_n += 1
        base = slugify_id(prefix) if prefix else "req"
        # A tick is stored as "<page-slug>#<check-id>", so an id opening with
        # the page's own slug says it twice ("the-seeker#the-seeker-10-1");
        # the list number alone carries it ("the-seeker#10-1").
        if base == current_slug:
            return str(check_list_n)
        return f"{base}-{check_list_n}"

    rich_mode = any(l.startswith("\x02") for l in lines)
    forced_creature: set[int] = set()
    pending_icon: str | None = None  # images/… path from M_ICON

    def take_icon_html() -> str:
        nonlocal pending_icon
        if not pending_icon:
            return ""
        img = book_icon_img_html(pending_icon, rel_prefix="")
        pending_icon = None
        return img

    while i < n:
        line = lines[i]
        if line == M_CR:  # a grid's row break means nothing outside a block
            i += 1
            continue

        # --- Structural markers from rich PDF extraction ---
        # (and a sheet's bulleted move, "• UNLIVING …", which is dealt
        # with among them: see the move cards below)
        if line.startswith("\x02") or (
            line.startswith("• ")
            and _is_named_move(line)
            and _under_moves(lines, i, current_slug)
        ):
            if line == M_HR:
                # Collapse consecutive rules; skip under headings (CSS border);
                # drop hairlines after monster cards (layout between stat blocks).
                prev_html = out[-1] if out else ""
                under_heading = bool(re.search(r"</h[1-4]>\s*$", prev_html))
                prev_stat = bool(out and 'class="stat-block"' in out[-1])
                if under_heading or prev_stat or (out and out[-1] == "<hr>"):
                    i += 1
                    continue
                out.append("<hr>")
                pending_icon = None
                i += 1
                continue
            if line.startswith(M_ICON):
                # Keep the first of back-to-back duplicate icons
                path = line[len(M_ICON):].strip() or None
                if path:
                    pending_icon = path
                i += 1
                while i < n and lines[i].startswith(M_ICON):
                    i += 1
                continue
            if line == M_BOX:
                inner: list[str] = []
                j = i + 1
                while j < n and lines[j] != M_ENDBOX:
                    inner.append(lines[j])
                    j += 1
                inner_html, _ = structure_html(
                    inner,
                    article_title,
                    lookup,
                    articles,
                    current_slug,
                    section_index=section_index,
                    anchors=anchors,
                    lookups=lookups,
                    section_indexes=section_indexes,
                    current_book=current_book,
                )
                out.append(f'<div class="infobox">{inner_html}</div>')
                i = j + 1
                continue
            if line == M_ENDBOX:
                i += 1
                continue
            if line.startswith(M_H2):
                txt = line[len(M_H2):].strip()
                # A numbered step carries its plaque as "4 & 5\x03NPC…"
                plaque, _, rest = txt.partition("\x03")
                if rest:
                    txt = f"{plaque} {rest}"
                if (
                    is_running_header(txt, article_title, near_page_top=True)
                    or normalize_text(txt).lower()
                    == normalize_text(article_title).lower()
                ):
                    pending_icon = None
                    i += 1
                    continue
                hid = anchors.add(txt.rstrip(":"))
                ic = take_icon_html()
                label = (
                    f'<span class="step-badge">{html.escape(plaque)}</span> '
                    + html.escape(T(rest.rstrip(":")))
                    if rest
                    else html.escape(T(txt.rstrip(":")))
                )
                out.append(f'<h2 id="{html.escape(hid)}">{ic}{label}</h2>')
                i += 1
                continue
            if line.startswith(M_TH):
                txt = line[len(M_TH):].strip()
                # "steading improvement" label → custom improvement block
                if _defmt(txt).lower() == "steading improvement":
                    pending_icon = None
                    block_html, i = _render_steading_block_rich(
                        lines, i + 1, link, anchors, next_check_id,
                        lambda t: render_rich_text(t, link),
                    )
                    out.append(block_html)
                    continue
                hid = anchors.add(txt)
                ic = take_icon_html()
                out.append(
                    f'<h3 id="{html.escape(hid)}" class="table-heading">'
                    f"{ic}{html.escape(T(txt))}</h3>"
                )
                i += 1
                continue
            if line.startswith(M_H4):
                txt = line[len(M_H4):].strip()
                pending_icon = None
                out.append(f"<h4>{html.escape(T(txt))}</h4>")
                i += 1
                continue
            if line.startswith(M_H3):
                bare = line[len(M_H3):].strip()
                # Creature/threat block: HP-carrying monsters, and also
                # HP-less threats (Fire, Gylglyd vines, The Forest's Wrath)
                # that lead with tags, Damage, Instinct, or "Threat (…)".
                # A heading blocks.json names is one whatever follows it.
                creature = listed_starts.get(i, {}).get("kind") == "stat-block"
                for k in range(1, 6):
                    cand = peek(k)
                    if not cand:
                        break
                    if cand.startswith(M_H3):
                        continue
                    if cand.startswith("\x02"):
                        break
                    c = strip_markers(cand)
                    if c.startswith("• "):
                        continue
                    # A later named creature is not this heading's stat line
                    # (Sites: "Pryder's hallway (F)" then "Pryder (woods-wise…): HP").
                    if looks_like_inline_creature(c) and not c.lower().startswith(
                        bare[:8].lower()
                    ):
                        break
                    low = c.lower()
                    if creature or (
                        HP_LINE_RE.search(c)
                        or re.match(r"^(damage|instinct|threat)\b", low)
                        or (k <= 3 and looks_like_tag_line(c))
                    ):
                        creature = True
                        break
                if creature:
                    forced_creature.add(i)
                    # Book I's anatomy of a monster (Dangers) numbers the parts
                    # of its example block with callouts set in bold after
                    # them: "Crinwin 1", then a tag line ending "stealthy 2".
                    # A bold number closing the tag line says the heading's
                    # own trailing number is the callout before it.
                    call = re.search(r"\s*\x04(\d{1,2})\x05\s*$", peek(1))
                    if call:
                        m_num = re.search(r"\s+(\d{1,2})$", bare)
                        if m_num and int(m_num.group(1)) == int(call.group(1)) - 1:
                            bare = bare[: m_num.start()]
                            lines[i + 1] = peek(1)[: call.start()]
                    lines[i] = bare
                    # keep pending_icon for the stat-block name
                    continue
                # Artifact / tagged-discovery block: heading immediately
                # followed by an item tag line ("magical", "hand, magical,
                # +1 damage", ", immobile", ", beautiful, magical, Value 4").
                # Tags are italic in the book — use italic-aware detection.
                nxt = peek(1)
                if (
                    nxt
                    and not nxt.startswith("\x02")
                    and (
                        _is_item_tag_line(nxt)
                        or _is_pure_arcana_tag_line(strip_markers(nxt))
                    )
                ):
                    ic = take_icon_html()
                    block_html, i = _render_artifact_block_rich(
                        lines, i, bare, link, anchors
                    )
                    if ic and DISCOVERY_ICON_HTML in block_html:
                        # The book's own icon takes the place of the stock one
                        block_html = block_html.replace(
                            DISCOVERY_ICON_HTML, ic, 1
                        )
                    elif ic and block_html.startswith("<"):
                        # Prefixed title inside the artifact card if present
                        block_html = block_html.replace(
                            f">{html.escape(strip_tags(bare))}",
                            f">{ic}{html.escape(strip_tags(bare))}",
                            1,
                        )
                    out.append(block_html)
                    continue
                # Hazard card: icon heading + prose until next rule/creature
                # (e.g. Vitrified horrors). Do not swallow following roll tables
                # (e.g. "Minor arcana" + "1d6 minor arcanum").
                ic = take_icon_html()
                body_parts: list[str] = []
                j = i + 1
                while j < n:
                    L2 = lines[j]
                    if L2 == M_HR or L2.startswith(
                        (M_ICON, M_H2, M_H3, M_VT, M_TH, M_BOX)
                    ):
                        break
                    if L2.startswith("\x02") and not L2.startswith(
                        (M_B, M_B2, M_Q, M_E, M_C)
                    ):
                        break
                    plain2 = _defmt(L2) if not L2.startswith("\x02") else strip_markers(L2)
                    if looks_like_roll_header(plain2):
                        break
                    if L2.startswith(M_C):
                        # A countdown printed inside the card ("He grows
                        # annoyed" … "Impending doom: He casts you out").
                        body_parts.append(CHECK_PART + L2[len(M_C):].strip())
                    elif L2.startswith((M_B, M_B2, M_Q, M_E)):
                        for pref in (M_B2, M_Q, M_E, M_B):
                            if L2.startswith(pref):
                                body_parts.append("• " + L2[len(pref):].strip())
                                break
                    else:
                        body_parts.append(_defmt(L2))
                    j += 1
                if ic:
                    haz_name = _shown_name(bare.rstrip(":"))
                    hid = anchors.add(haz_name, caps_label=True)
                    parts_h = [
                        # (a creature written up as a hazard — the Wasps,
                        # a Bat Swarm — may carry a token like a stat block)
                        f'<div class="hazard-block" id="{html.escape(hid)}">'
                        + token_html(current_slug, hid),
                        f'<h3 class="stat-name">{ic}'
                        f"{html.escape(haz_name)}</h3>",
                    ]
                    bi = 0
                    while bi < len(body_parts):
                        if body_parts[bi].startswith(CHECK_PART):
                            items_c: list[str] = []
                            while bi < len(body_parts) and body_parts[
                                bi
                            ].startswith(CHECK_PART):
                                items_c.append(
                                    body_parts[bi][len(CHECK_PART):].strip()
                                )
                                bi += 1
                            parts_h.append(
                                render_check_list(
                                    items_c,
                                    lambda t: render_rich_text(t, link),
                                    next_check_id(current_slug or "chk"),
                                )
                            )
                            continue
                        if body_parts[bi].startswith("• "):
                            items_h: list[str] = []
                            while bi < len(body_parts) and body_parts[bi].startswith(
                                "• "
                            ):
                                items_h.append(body_parts[bi][2:].strip())
                                bi += 1
                            parts_h.append(
                                '<ul class="bullets">'
                                + "".join(
                                    f"<li>{render_rich_text(it, link)}</li>"
                                    for it in items_h
                                )
                                + "</ul>"
                            )
                        else:
                            parts_h.append(
                                f"<p>{render_rich_text(body_parts[bi], link)}</p>"
                            )
                            bi += 1
                    parts_h.append("</div>")
                    out.append("".join(parts_h))
                    i = j
                    continue
                hid = anchors.add(bare.rstrip(":"))
                out.append(
                    f'<h3 id="{html.escape(hid)}">'
                    f"{ic}{html.escape(T(bare.rstrip(':')))}</h3>"
                )
                i += 1
                continue
            if line.startswith(M_VA):
                frag = line[len(M_VA):].strip()
                prev = out[-1] if out else ""
                k = prev.rfind('</td><td class="val">')
                if 'class="value-table"' in prev and k != -1:
                    out[-1] = prev[:k] + " " + link(frag) + prev[k:]
                elif frag:
                    out.append(f"<p>{link(frag)}</p>")
                i += 1
                continue
            if line.startswith((M_VT, M_VR, M_VF)):
                vt_title: str | None = None
                vt_label: str | None = None
                if line.startswith(M_VT):
                    vt_title, _, vt_label = line[len(M_VT):].strip().partition("\x03")
                    vt_label = vt_label.strip() or None
                    i += 1
                rows_v: list[tuple[str, str]] = []
                notes_v: list[str] = []
                while i < n and lines[i].startswith((M_VR, M_VF)):
                    L = lines[i]
                    if L.startswith(M_VR):
                        body_, _, val_ = L[len(M_VR):].partition("\x03")
                        rows_v.append((body_.strip(), val_.strip()))
                    else:
                        notes_v.append(L[len(M_VF):].strip())
                    i += 1
                # Rows the extractor let fall out of the table as plain lines
                # (Hillfolk's livestock): a bullet carrying on a row that
                # stopped mid-sentence ("…can butcher for" / "• ◇ provisions
                # (9 uses)"), and a row whose value is glued to its first
                # line inside a bracket ("Upland horse, follower? (powerful,
                # 3" / "keen-nosed, …);" / "HP 14; …;" / "Cost firm
                # training"). Each piece is translated on its own — the value
                # cut out of a line leaves text no translation matches whole.
                while rows_v and i < n and not lines[i].startswith("\x02"):
                    L = lines[i]
                    d = _defmt(L).strip()
                    last_b, last_v = rows_v[-1]
                    if d.startswith(("•", "·")) and not re.search(
                        r"[.!?)]$", _defmt(last_b).strip()
                    ):
                        piece = re.sub(r"^\s*[•·]\s*", "", T(L))
                        rows_v[-1] = (T(last_b) + " " + piece, last_v)
                        i += 1
                        continue
                    m_row = re.match(r"^(.*\S)\s+(\d+)$", d)
                    if not (m_row and d.count("(") > d.count(")")):
                        break
                    en = m_row.group(1)
                    body_ = re.sub(r"\s*\d+(\s*(?:\x05|\x07)*)\s*$", r"\1", T(L))
                    i += 1
                    while i < n and not lines[i].startswith("\x02") and (
                        en.count("(") > en.count(")") or en.rstrip().endswith(";")
                    ):
                        en += " " + _defmt(lines[i]).strip()
                        body_ += " " + T(lines[i])
                        i += 1
                    rows_v.append((body_, m_row.group(2)))
                if (
                    vt_title is None
                    and rows_v
                    and out
                    and 'class="value-table"' in out[-1]
                ):
                    # continuation of the table we just rendered
                    row_html = "".join(
                        f"<tr><td>{link(item)}</td>"
                        f'<td class="val">{link(val)}</td></tr>'
                        for item, val in rows_v
                    )
                    out[-1] = out[-1].replace(
                        "</tbody></table>", row_html + "</tbody></table>", 1
                    )
                    continue
                if vt_title and is_dice_columns_head(vt_title, vt_label):
                    out.append(
                        render_roll_table_cols(
                            vt_title, vt_label, rows_v, lookup, current_slug,
                            section_index,
                            anchor_id=anchors.add(
                                _DICE_LEAD_RE.sub("", _defmt(vt_title)).strip()
                                + " " + _defmt(vt_label)
                            ),
                            link_kw=link_kw,
                        )
                    )
                    continue
                pretty = re.sub(r"\s+", " ", (vt_title or "Value")).strip()
                if not vt_label and not pretty.lower().endswith("value"):
                    pretty = pretty + " value"
                out.append(
                    render_value_table(
                        pretty if vt_label else pretty.title(),
                        rows_v,
                        lookup,
                        current_slug,
                        section_index,
                        link_kw=link_kw,
                        notes=notes_v,
                        label=vt_label,
                    )
                )
                continue
            if line[:3] == M_B or line.startswith(M_B2):
                # bullet run, possibly with tier-2 items nested under entries
                items: list[tuple[int, str]] = []
                while i < n and (
                    lines[i][:3] == M_B
                    or lines[i].startswith(M_B2)
                    or (items and lines[i].startswith(M_BC))
                ):
                    L = lines[i]
                    if L.startswith(M_BC):
                        lvl_prev, body_prev = items[-1]
                        items[-1] = (
                            lvl_prev,
                            body_prev
                            + ""
                            + L[len(M_BC):].strip(),
                        )
                    elif L.startswith(M_B2):
                        items.append((2, L[len(M_B2):].strip()))
                    else:
                        items.append((1, L[3:].strip()))
                    i += 1
                parts = ['<ul class="bullets">']
                open_li = False
                open_sub = False
                for lvl, it in items:
                    head_it, *cont_it = it.split("")
                    h = render_rich_text(head_it, link) + "".join(
                        f'<p class="li-cont">{render_rich_text(c, link)}</p>'
                        for c in cont_it
                    )
                    if lvl == 1:
                        if open_sub:
                            parts.append("</ul>")
                            open_sub = False
                        if open_li:
                            parts.append("</li>")
                        parts.append(f"<li>{h}")
                        open_li = True
                    else:
                        if not open_li:
                            parts.append("<li>")
                            open_li = True
                        if not open_sub:
                            parts.append('<ul class="bullets">')
                            open_sub = True
                        parts.append(f"<li>{h}</li>")
                if open_sub:
                    parts.append("</ul>")
                if open_li:
                    parts.append("</li>")
                parts.append("</ul>")
                out.append("".join(parts))
                continue
            if line[:3] in (M_Q, M_E):
                kind3 = line[:3]
                cls = {M_Q: "questions", M_E: "ellipsis"}[kind3]
                items_q: list[list[str]] = []
                while i < n and (
                    lines[i][:3] == kind3
                    or (items_q and lines[i].startswith(M_BC))
                ):
                    if lines[i].startswith(M_BC):
                        items_q[-1].append(lines[i][len(M_BC):].strip())
                    else:
                        items_q.append([lines[i][3:].strip()])
                    i += 1
                out.append(
                    f'<ul class="{cls}">'
                    + "".join(
                        "<li>"
                        + render_rich_text(it[0], link)
                        + "".join(
                            f'<p class="li-cont">{render_rich_text(c, link)}</p>'
                            for c in it[1:]
                        )
                        + "</li>"
                        for it in items_q
                    )
                    + "</ul>"
                )
                continue
            if line.startswith(M_STATS):
                try:
                    block = json.loads(line[len(M_STATS):])
                except Exception:
                    block = None
                if block:
                    out.append(
                        render_playbook_stats(
                            block,
                            current_slug or "playbook",
                            lambda t: render_rich_text(t, link),
                        )
                    )
                i += 1
                continue
            if line.startswith(M_WRITE):
                label = line[len(M_WRITE):].strip()
                out.append(
                    render_playbook_write(
                        label,
                        f"{current_slug or 'playbook'}:write-{slugify_id(label)}",
                    )
                )
                i += 1
                continue
            if line.startswith(M_STEP):
                steps: list[tuple[str, str]] = []
                while i < n and lines[i].startswith(M_STEP):
                    num, _, txt = lines[i][len(M_STEP):].partition("\x03")
                    steps.append((num.strip(), txt.strip()))
                    i += 1
                out.append(
                    render_playbook_steps(
                        steps, lambda t: render_rich_text(t, link)
                    )
                )
                continue
            if (
                line.startswith(_CHECK_MARKS + (M_TAKES,))
                or (line.startswith("• ") and _is_named_move(line))
            ) and _under_moves(lines, i, current_slug):
                # A playbook's moves: each is a card of its own, holding
                # everything down to the next move — the outcomes, the
                # choices, the paragraph after them (Danu's Grasp used to
                # stop at its "roll +WIS:"). A move's tick is kept under its
                # own name ("mv-danus-grasp"; a move taken more than once adds
                # "-2", "-3"), so it stays put whatever changes above it.
                while i < n and (
                    lines[i].startswith(_CHECK_MARKS + (M_TAKES,))
                    or _is_named_move(lines[i])
                ):
                    takes = 1
                    if lines[i].startswith(M_TAKES):
                        try:
                            takes = max(1, int(lines[i][len(M_TAKES):].strip()))
                        except ValueError:
                            takes = 1
                        i += 1
                        if not (i < n and lines[i].startswith(_CHECK_MARKS)):
                            break
                    cur = lines[i]
                    sub, fixed = False, True  # a bulleted move is given outright
                    text = cur[2:].strip() if cur.startswith("• ") else cur
                    for marker, sub_m, fixed_m in (
                        (M_CX2, True, True),
                        (M_CX, False, True),
                        (M_C2, True, False),
                        (M_C, False, False),
                    ):
                        if cur.startswith(marker):
                            text = cur[len(marker):].strip()
                            sub, fixed = sub_m, fixed_m
                            break
                    i += 1
                    m_name = _MOVE_NAME_RE.match(text)
                    name_en = _defmt(m_name.group(1)).strip() if m_name else ""
                    hid = anchors.add(name_en or "move", caps_label=True)
                    # The move's body: its lines, and any boxes without a
                    # name of their own — the choices a move offers (the
                    # Marshal's Veteran Crew, the Seeker's Well Versed) —
                    # which stay a tick list inside it.
                    body_parts: list[str] = []
                    seg: list[str] = []
                    n_opts = 0

                    def flush_seg() -> None:
                        keep = [l for l in seg if l != M_HR]
                        seg.clear()
                        if not keep:
                            return
                        seg_html, _ = structure_html(
                            keep,
                            article_title,
                            lookup,
                            articles,
                            current_slug,
                            section_index=section_index,
                            anchors=anchors,
                            lookups=lookups,
                            section_indexes=section_indexes,
                            current_book=current_book,
                        )
                        body_parts.append(seg_html)

                    while i < n and not lines[i].startswith(
                        (M_TAKES, M_H2, M_H3, M_STATS, M_WRITE, M_STEP, M_BAND)
                    ):
                        if _is_named_move(lines[i]):
                            break
                        if lines[i] == M_CR:
                            i += 1  # a grid's first row follows
                            continue
                        if lines[i].startswith(_CHECK_MARKS):
                            flush_seg()
                            opts: list[str] = []
                            rows: list[list[str]] = [opts]  # a grid's printed rows
                            while i < n and (
                                lines[i] == M_CR
                                or (
                                    lines[i].startswith(_CHECK_MARKS)
                                    and not _is_named_move(lines[i])
                                )
                            ):
                                if lines[i] == M_CR:
                                    opts = []
                                    rows.append(opts)
                                    i += 1
                                    continue
                                n_opts += 1
                                oid = html.escape(f"mv-{hid}-pick-{n_opts}")
                                otext = lines[i].split(" ", 1)[1].strip()
                                opts.append(
                                    f'<li class="check-item"><label for="{oid}">'
                                    '<input type="checkbox" class="wiki-check" '
                                    f'id="{oid}" data-check-id="{oid}"> '
                                    f"<span>{render_rich_text(otext, link)}</span>"
                                    "</label></li>"
                                )
                                i += 1
                            # (a grid's words run along the line, a row a list)
                            grid = " fs-picks" if len(rows) > 1 else ""
                            for row in rows:
                                if row:
                                    body_parts.append(
                                        f'<ul class="check-list sheet-checks{grid}">'
                                        + "".join(row)
                                        + "</ul>"
                                    )
                            continue
                        seg.append(lines[i])
                        i += 1
                    flush_seg()
                    head_html = render_rich_text(text, link)
                    m_head = re.match(
                        r"^\s*<strong>(.*?)</strong>\s*(.*)$", head_html, re.S
                    )
                    if m_head:
                        name_html, rest_html = m_head.group(1), m_head.group(2)
                    else:
                        name_html, rest_html = "", head_html
                    boxes = []
                    for b in range(takes):
                        bid = html.escape(f"mv-{hid}" if b == 0 else f"mv-{hid}-{b + 1}")
                        if fixed and b == 0:
                            boxes.append(
                                '<span class="check-fixed" role="img" aria-label="'
                                f'{html.escape(UI("start_with", "You start with this"))}">'
                                '<input type="checkbox" checked disabled tabindex="-1">'
                                "</span>"
                            )
                        else:
                            boxes.append(
                                '<input type="checkbox" class="wiki-check" '
                                f'id="{bid}" data-check-id="{bid}" '
                                f'aria-label="{html.escape(name_en)}">'
                            )
                    kinds = ["sheet"] + (["sub"] if sub else []) + (
                        ["fixed"] if fixed else []
                    )
                    block = (
                        f'<div class="move-block" id="{html.escape(hid)}" '
                        f'data-move="{" ".join(kinds)}">'
                        f'<h3 class="move-name">{"".join(boxes)} {name_html}</h3>'
                    )
                    if rest_html.strip():
                        block += f"<p>{rest_html}</p>"
                    out.append(block + "".join(body_parts) + "</div>")
                continue
            if line.startswith(M_TAKES):
                i += 1  # a box count outside the moves: nothing to show
                continue
            if line.startswith((M_C, M_C2, M_CX, M_CX2)):
                # A sheet's checkbox items carry state the plain list can't:
                # indent (a move that hangs under another) and a printed tick
                # (a move you start with).
                sheet_items: list[dict] = []
                row_breaks: list[int] = []  # item counts at which a printed row ends
                while i < n and (
                    lines[i].startswith((M_C, M_C2, M_CX, M_CX2))
                    or (lines[i] == M_CR and i + 1 < n and lines[i + 1].startswith(M_C))
                ):
                    cur = lines[i]
                    if cur == M_CR:
                        row_breaks.append(len(sheet_items))
                        i += 1
                        continue
                    for marker, sub, fixed in (
                        (M_CX2, True, True),
                        (M_CX, False, True),
                        (M_C2, True, False),
                        (M_C, False, False),
                    ):
                        if cur.startswith(marker):
                            sheet_items.append(
                                {
                                    "text": cur[len(marker):].strip(),
                                    "sub": sub,
                                    "fixed": fixed,
                                }
                            )
                            break
                    i += 1
                # A move that hangs under another carries its body with it,
                # or the indent would apply to the name alone.
                if sheet_items and sheet_items[-1]["sub"]:
                    conts: list[str] = []
                    while i < n and lines[i] and not MARKER_RE.match(lines[i]):
                        conts.append(lines[i])
                        i += 1
                    if conts:
                        sheet_items[-1]["cont"] = conts
                if any(it["sub"] or it["fixed"] for it in sheet_items):
                    out.append(
                        render_sheet_checks(
                            sheet_items,
                            lambda t: render_rich_text(t, link),
                            next_check_id(current_slug or "chk"),
                        )
                    )
                elif row_breaks:
                    # One list a printed row, its boxes along the line; the
                    # ids run on, so they are what they were as one list.
                    lid = next_check_id(current_slug or "chk")
                    texts = [it["text"] for it in sheet_items]
                    for a, b in zip([0] + row_breaks, row_breaks + [len(texts)]):
                        out.append(
                            render_check_list(
                                texts[a:b],
                                lambda t: render_rich_text(t, link),
                                lid,
                                start=a,
                                cls="check-list fs-picks",
                            )
                        )
                else:
                    out.append(
                        render_check_list(
                            [it["text"] for it in sheet_items],
                            lambda t: render_rich_text(t, link),
                            next_check_id(current_slug or "chk"),
                        )
                    )
                continue
            # Unknown marker — strip and reprocess as plain text
            lines[i] = strip_markers(line)
            continue

        # Below here `line` is a non-marker line. Structural parsers run on the
        # de-tokenized text; `orig_line` keeps inline formatting for prose.
        orig_line = line
        line = _defmt(line)

        # --- Steading improvement / requirement checklists ---
        parsed = try_parse_improvement_block(
            lines, i, link, anchors, next_check_id
        )
        if parsed is not None:
            html_block, i = parsed
            out.append(html_block)
            continue
        # Lone "steading improvement" label with no following Requires — skip
        if re.fullmatch(r"steading improvement", line.strip(), re.I):
            i += 1
            continue

        # --- Value / price tables (Trade & Barter, services, etc.) ---
        # "goods value", "weapons armor value", or "weapons armor" + "value"/ "&"
        val_title = None
        if looks_like_value_header(line):
            val_title = re.sub(r"\s+", " ", line.strip())
            # drop trailing "value" for display? keep full
            i += 1
            if peek(0) in {"&", "and"}:
                i += 1
        elif (
            re.match(
                r"^(weapons?|goods|coin|food|services)(\s+\w+){0,3}$",
                line.strip(),
                re.I,
            )
            and peek(0).lower() in {"value", "&", "and"}
        ):
            # "weapons armor" then "value" or "&" then maybe "value" implied
            parts = [line.strip()]
            i += 1
            while i < n and _defmt(lines[i]).lower() in {"&", "and", "value"}:
                if _defmt(lines[i]).lower() == "value":
                    parts.append("value")
                i += 1
            val_title = " ".join(parts) if "value" in " ".join(parts).lower() else (
                " ".join(parts) + " value"
            )
        if val_title:
            rows: list[tuple[str, str]] = []
            pending_val: str | None = None
            while i < n:
                L = lines[i]
                if L.startswith("\x02"):
                    break
                # stop at new section/table/stat
                if (
                    looks_like_value_header(L)
                    or ROLL_HEADER_RE.match(L)
                    or ROLL_HEADER_DICE_ONLY.match(L)
                    or (
                        looks_like_heading(L)
                        and not VALUE_ROW_RE.match(L)
                        and not LONE_VALUE_RE.match(L)
                        and len(L) < 40
                    )
                    or looks_like_tag_line(L)
                    or HP_LINE_RE.search(L)
                ):
                    # don't stop on short goods names that look like headings
                    if looks_like_heading(L) and VALUE_ROW_RE.match(L):
                        pass
                    elif looks_like_value_header(L) or ROLL_HEADER_RE.match(L) or ROLL_HEADER_DICE_ONLY.match(L) or looks_like_tag_line(L) or HP_LINE_RE.search(L):
                        break
                    elif looks_like_heading(L) and L.lower() not in {
                        "block & tackle",
                        "wheelbarrow",
                        "cartload of timber (immobile)",
                    }:
                        # section headings like "Special items", "Moves"
                        if not re.search(r"\d|free|\+|armor|weapon|tool|cart|mirror|lock|silver|apartment|house|killing|guide|crew|prospector|servant|bodyguard|engineer|assassin", L, re.I):
                            if L[0].isupper() and len(L.split()) <= 4 and not VALUE_ROW_RE.match(L):
                                break

                # Lone value on its own line (column layout: value | item)
                if LONE_VALUE_RE.match(L):
                    pending_val = LONE_VALUE_RE.match(L).group(1)
                    i += 1
                    continue

                parsed = parse_value_row(L)
                if parsed:
                    item, val = parsed
                    i += 1
                    # continuations of item description (no value yet on next)
                    while (
                        i < n
                        and should_join(item, lines[i])
                        and not parse_value_row(lines[i])
                        and not LONE_VALUE_RE.match(lines[i])
                        and not looks_like_value_header(lines[i])
                    ):
                        item = item + " " + lines[i]
                        i += 1
                    rows.append((item, val))
                    pending_val = None
                    continue

                # pending value from previous lone digit + this is the item
                if pending_val and not looks_like_heading(L):
                    item = L
                    i += 1
                    while (
                        i < n
                        and should_join(item, lines[i])
                        and not VALUE_ROW_RE.match(lines[i])
                        and not LONE_VALUE_RE.match(lines[i])
                    ):
                        item = item + " " + lines[i]
                        i += 1
                    rows.append((item, pending_val))
                    pending_val = None
                    continue

                # item without trailing value yet; peek for lone value next
                if (
                    peek(1)
                    and LONE_VALUE_RE.match(peek(1))
                    and not looks_like_value_header(L)
                    and not L.startswith("When ")
                ):
                    item = L
                    i += 1
                    val = LONE_VALUE_RE.match(lines[i]).group(1)
                    i += 1
                    rows.append((item, val))
                    continue

                # Item with no price on the line (Hauberk, Spare parts) — include with "—"
                # only if clearly still inside the table (next line is a value row or header)
                if (
                    rows
                    and not looks_like_heading(L)
                    and not looks_like_value_header(L)
                    and not L.startswith("When ")
                    and (
                        (peek(1) and parse_value_row(peek(1)))
                        or (peek(1) and looks_like_value_header(peek(1)))
                        or (peek(1) and LONE_VALUE_RE.match(peek(1)))
                    )
                ):
                    rows.append((L, "—"))
                    i += 1
                    continue

                # soft-join continuation of last item (no value on wrapped line)
                if rows and should_join(rows[-1][0], L) and not parse_value_row(L):
                    item, val = rows[-1]
                    rows[-1] = (item + " " + L, val)
                    i += 1
                    continue

                break

            if rows:
                # Prettier title
                title = re.sub(r"\s+", " ", val_title)
                title = re.sub(r"\s*&\s*", " & ", title)
                if not title.lower().endswith("value"):
                    title = title + " value"
                out.append(
                    render_value_table(
                        title.title(),
                        rows,
                        lookup,
                        current_slug,
                        section_index,
                        link_kw=link_kw,
                    )
                )
                continue
            # fall through if no rows collected — reprocess line as normal
            # (i may have advanced; if no rows, emit title as heading)
            out.append(f"<h2>{html.escape(val_title)}</h2>")
            continue

        # --- Roll table header ---
        # Patterns: "1d12 theme", "theme"+"1d12", "1d12" alone, "label 1d12"
        # (roll tables are CSS-styled, so parse/render on de-tokenized text)
        dpeek1 = _defmt(peek(1))
        dice = label = None
        # "1d4 HP:" left standing alone is an insert's stat line, never a table
        if re.match(r"^\d{0,2}d\d+\s+(HP|hit points|damage|armor)\b[:.]?\s*$", line, re.I):
            out.append(f"<p>{link(line)}</p>")
            i += 1
            continue
        # A paragraph that merely opens with a die expression is not a roll
        # table's head ("2d6 uses of provisions with a risk, then maybe they
        # spot a big old buck…"). looks_like_roll_header() knows the
        # difference — a head is a short label, not a sentence.
        m = ROLL_HEADER_RE.match(line) if looks_like_roll_header(line) else None
        # …and the reverse form ("size 1d6") is a head for the same reason:
        # a label, not a sentence. "Village (150-350 people): Consume 1d4"
        # merely ends with a die.
        m_rev = (
            ROLL_HEADER_REV_RE.match(line) if looks_like_roll_header(line) else None
        )
        if m:
            dice, label = m.group(1), m.group(2).strip()
        elif m_rev and not ENTRY_RE.match(line):
            label, dice = m_rev.group(1).strip(), m_rev.group(2)
        elif (
            len(line) <= 40
            and not ENTRY_RE.match(line)
            and ROLL_HEADER_DICE_ONLY.match(dpeek1)
        ):
            # "theme" then "1d12"
            label = line
            dice = dpeek1
            i += 1  # consume dice line below after setting
        elif ROLL_HEADER_DICE_ONLY.match(line):
            dice = line
            # label may be previous short heading already emitted, or next line
            if out and re.search(r"<h2>[^<]{1,40}</h2>\s*$", out[-1]):
                label = re.sub(r"</?h2>", "", out[-1]).strip()
                out.pop()
            elif dpeek1 and len(dpeek1) < 40 and not ENTRY_RE.match(dpeek1):
                # only treat next as label if it does NOT look like entry start
                if not re.match(r"^\d+", dpeek1):
                    i += 1
                    label = dpeek1
                else:
                    label = "result"
            else:
                label = "result"
        if dice:
            i += 1  # move past header line(s); label+dice path already advanced once
            entries: list[tuple[str, str]] = []
            while i < n:
                if i in listed_starts or (i - 1) in listed_ends:
                    break  # the table ends here (blocks.json)
                # Hairlines under dice headers are decorative — skip them so
                # the entry list is not cut off (which broke roll tables).
                # One under the last row is the rule the book draws before
                # what follows the table (a sidebar, a note): if no row comes
                # after it, the table ends there (Primordial Powers'
                # constraint table ran on into the worked example).
                if lines[i] == M_HR:
                    j = i + 1
                    while j < n and (lines[j] == M_HR or lines[j].startswith(M_ICON)):
                        j += 1
                    if (
                        entries
                        and j < n
                        and not ENTRY_RE.match(_defmt(lines[j]))
                        and not _defmt(lines[j]).lstrip()[:1].islower()
                    ):
                        break
                    i += 1
                    continue
                if lines[i].startswith(M_ICON):
                    i += 1
                    continue
                if lines[i].startswith("\x02"):
                    break
                cur = _plain(lines[i])
                e = ENTRY_RE.match(cur)
                if e:
                    num = e.group(1) + (f"-{e.group(2)}" if e.group(2) else "")
                    body = _same(e.group(3).strip(), cur)
                    i += 1
                    # continuations (also skip decorative HRs mid-entry)
                    while i < n:
                        if i in listed_starts or (i - 1) in listed_ends:
                            break  # the table ends here (blocks.json)
                        if lines[i] == M_HR:
                            # Peek past hairlines: a following roll header means
                            # the next table starts — do not consume the HR/header.
                            j = i + 1
                            while j < n and (
                                lines[j] == M_HR or lines[j].startswith(M_ICON)
                            ):
                                j += 1
                            if j < n and looks_like_roll_header(_defmt(lines[j])):
                                break
                            if j < n and not _defmt(lines[j]).lstrip()[:1].islower():
                                break  # a rule, then a new paragraph: the row is done
                            i += 1
                            continue
                        # A row that ends on a colon may list its picks as
                        # bullets under it (The Makers' sites: "1 The Forge
                        # Lords:" / • Huffel Peaks / • Gordin's Delve …); they
                        # are the row's, not the end of the table.
                        if (
                            lines[i].startswith(M_B)
                            and isinstance(body, str)
                            and _defmt(body).rstrip().endswith(":")
                        ):
                            items = []
                            while i < n and lines[i].startswith(M_B):
                                items.append(("•", lines[i][len(M_B):].strip()))
                                i += 1
                            body = (body, items)
                            break
                        if lines[i].startswith("\x02"):
                            break
                        nxt = _plain(lines[i])
                        if ENTRY_RE.match(nxt):
                            # A number that does not move the table on is the
                            # row's own words carrying on, not a new row: Rime
                            # Lords' "6 Create a minor tulpa (tiny, 8 HP," /
                            # "1 armor, 1d4 damage)" — the row is mid-bracket,
                            # or stopped on a comma, and 1 does not follow 6.
                            if not (
                                (body.count("(") > body.count(")")
                                 or body.rstrip().endswith(","))
                                and _row_low(nxt) <= _row_high(num)
                            ):
                                break
                        # A footnote under the table ("* Decide whether this
                        # was intentional…", The Things Below's cause) is
                        # never a row's continuation.
                        elif nxt.lstrip().startswith("*"):
                            break
                        # A row still inside a bracket carries on, whatever the
                        # next line looks like (Ustrina: "8 A chest or similar
                        # amount of... (roll" / "1d6 or pick)" is no dice header).
                        if body.count("(") > body.count(")") and not ENTRY_RE.match(nxt):
                            body = _cat(body, nxt)
                            i += 1
                            continue
                        # …and so does one that stops on a semicolon (Tempest
                        # Lords' vortex sizes: "1-4 1 to 5 tiny; Armor 1;" /
                        # "Damage d8-2 (hand)" is no heading or tag line).
                        if body.rstrip().endswith(";") and not ENTRY_RE.match(nxt):
                            body = _cat(body, nxt)
                            i += 1
                            continue
                        # …and so does a row that stops on "roll": the dice
                        # are its own (The Labyrinth: "11-12 obstruction (see
                        # below), and roll" / "1d10 again" is no dice header).
                        if re.search(r"\broll$", _defmt(body).rstrip()) and re.match(
                            r"^\d{0,2}d\d+\b", nxt
                        ):
                            body = _cat(body, nxt)
                            i += 1
                            continue
                        # Next dice table (e.g. "1d6 signs" after size row 6)
                        # must not be glued into this row — that merged tables.
                        if (
                            looks_like_roll_header(nxt)
                            or looks_like_heading(nxt)
                            or looks_like_tag_line(nxt)
                            or looks_like_value_header(nxt)
                        ):
                            break
                        # A finished sentence plus a new capital is the next
                        # paragraph, not a wrap (Sites: Sajra's 6 + tactics).
                        # A sentence may end inside a bracket or a quote
                        # ("…training hall, etc.)"; Rime Lords' purpose).
                        if _ENDS_SENTENCE_RE.search(body) and nxt[:1].isupper():
                            break
                        # Always glue non-entry lines into the current row
                        # (wrapped descriptions; e.g. wonder #9's second sentence).
                        if nxt.endswith("-") and not nxt.endswith(("–", "—", "--")):
                            body = _glue(body.rstrip("-") + nxt.lstrip("-"), body, nxt)
                        elif body.endswith(("–", "—")):
                            body = _glue(body + nxt, body, nxt)
                        else:
                            body = _cat(body, nxt)
                        i += 1
                    entries.append((num, body))
                    continue
                # stop at next section/table/stat
                if (
                    looks_like_heading(cur)
                    or looks_like_roll_header(cur)
                    or looks_like_tag_line(cur)
                ):
                    break
                # orphan continuation of last entry (before next numbered row)
                if entries and not ENTRY_RE.match(cur):
                    if (
                        looks_like_roll_header(cur)
                        or looks_like_heading(cur)
                        or looks_like_tag_line(cur)
                    ):
                        break
                    if cur.endswith(":") and cur[0:1].isupper() and len(cur) < 60:
                        break
                    num, body = entries[-1]
                    # This rule is for a row broken across a column or a page:
                    # its tail, arriving between two numbered rows. After the
                    # last row a finished sentence followed by a new one is
                    # the paragraph under the table (the Pale Hunter's quarry
                    # table swallowed the two after it), unless it carries on
                    # mid-sentence.
                    j = i + 1
                    while j < n and (lines[j] == M_HR or lines[j].startswith(M_ICON)):
                        j += 1
                    nxt_j = _defmt(lines[j]) if j < n else ""
                    # The table carries on past a column break under its own
                    # header repeated ("1d12 green lord ruin" over rows 7-12,
                    # Vor Svetelik): the row before that is not the last.
                    same_dice = re.match(r"^\s*(\d*d\d+)\b", nxt_j)
                    last_row = not (
                        ENTRY_RE.match(nxt_j)
                        or (
                            same_dice
                            and looks_like_roll_header(nxt_j)
                            and same_dice.group(1).lower() == str(dice).lower()
                        )
                    )
                    if (
                        last_row
                        and _ENDS_SENTENCE_RE.search(_defmt(body))
                        and cur[:1].isupper()
                    ) or cur.lstrip().startswith("*"):
                        break
                    entries[-1] = (num, _cat(body, cur))
                    i += 1
                    continue
                break
            # Prefer a real label over placeholder "result"
            if (not label or label == "result") and out:
                # pull from immediately previous short h2
                if re.search(r"<h2>[^<]{1,40}</h2>\s*$", out[-1]):
                    label = re.sub(r"</?h2>", "", out[-1]).strip()
                    out.pop()

            # Merge with previous incomplete table (e.g. 1-7 left col, 8-12 right)
            if entries and out:
                prev = out[-1]
                dice_l = dice.lower()
                if 'class="roll-table"' in prev and f'data-dice="{dice_l}"' in prev:
                    last_num = None
                    pm = re.findall(r'<th scope="row">([\d\-]+)</th>', prev)
                    if pm:
                        try:
                            last_num = int(pm[-1].split("-")[-1])
                        except ValueError:
                            last_num = None
                    try:
                        first_new = int(entries[0][0].split("-")[0])
                    except ValueError:
                        first_new = -1
                    if last_num is not None and first_new == last_num + 1:
                        row_html = "".join(
                            f'<tr><th scope="row">{html.escape(num)}</th>'
                            f"<td>{link(pv(body if isinstance(body, str) else body[0]))}</td></tr>"
                            for num, body in entries
                        )
                        out[-1] = prev.replace(
                            "</tbody></table>", row_html + "</tbody></table>"
                        )
                        continue
            if entries:
                entries = _nest_subtables(entries)
                # Sanitize garbage labels
                if label and re.search(r"[)(]", label) and len(label) < 12:
                    label = "result"
                out.append(
                    render_roll_table(
                        dice,
                        label or "result",
                        [(nm, _pv_row(b, pv)) for nm, b in entries],
                        lookup,
                        current_slug,
                        section_index,
                        anchor_id=anchors.add(label or dice) if label else None,
                        link_kw=link_kw,
                    )
                )
                continue
            # No entries found — fall through as heading
            out.append(
                f"<h2>{dice_button(dice)} "
                f'<span class="roll-label">'
                f'{html.escape(titlecase_name(label or ""))}</span></h2>'
            )
            continue

        # --- Stat block: Name + tag line + HP/Damage ---
        _not_creature = {
            "dangers",
            "discoveries",
            "hooks",
            "lore",
            "questions",
            "impressions",
            "origins",
            "nests",
            "sites",
            "terrain",
            "themes",
            "names",
            "wasps",
            "activities",
            "resources",
            "defenses",
            "places",
            "secrets",
            "moves",
            "people",
            "living conditions",
            "folks from elsewhere",
            "shoddy construction",
            "the delves",
            "chance encounters",
            "commonly available",
            "special items",
            "trade & barter",
            "trade and barter",
        }
        dp1, dp2 = _defmt(peek(1)), _defmt(peek(2))
        listed = listed_starts.get(i)
        is_creature_start = (
            i in forced_creature
            or (listed is not None and listed.get("kind") == "stat-block")
        ) or (
            _defmt(line).lower() not in _not_creature
            and not looks_like_value_header(line)
            and not VALUE_ROW_RE.match(line)
            and (
                looks_like_inline_creature(line)
                or (
                    len(line) <= 48
                    and not line.endswith(".")
                    and (
                        (
                            looks_like_tag_line(dp1)
                            and (
                                HP_LINE_RE.search(dp2)
                                or HP_LINE_RE.search(dp1)
                                or dp2.lower().startswith("damage")
                            )
                        )
                        # tags may be missing; name then HP
                        or (
                            HP_LINE_RE.search(dp1)
                            and not looks_like_heading(dp1)
                        )
                    )
                )
            )
        )
        if is_creature_start:
            name = line
            name_tags = "".join(TAG_RE.findall(orig_line))
            inline_rest = ""
            if looks_like_inline_creature(line) and ":" in line:
                name, inline_rest = line.split(":", 1)
                name = name.strip()
                inline_rest = inline_rest.strip()
            # "Ferocedes Ogran, ghostly" → name + leading tags
            extra_tags: list[str] = []
            # "Moss spirits (horde, spirits, vain, moody)" → name + tags
            m_par = inline_rest is not None and re.match(
                r"^(.+?)\s*\(([^()]+)\)$", name
            )
            if m_par and looks_like_inline_creature(line):
                name = m_par.group(1).strip()
                extra_tags.extend(
                    t.strip() for t in m_par.group(2).split(",") if t.strip()
                )
                name_tags = ""  # a piece of its line: matched by its words
            m_name = re.match(
                r"^(.+?),\s*([a-z][\w\-]*(?:\s*,\s*[a-z][\w\-]*)*)$",
                name,
            )
            if m_name:
                tail = m_name.group(2)
                bits = [t.strip() for t in tail.split(",") if t.strip()]
                if bits and all(
                    b[0:1].islower() or b.lower() in TAG_WORDS for b in bits
                ):
                    name = m_name.group(1).strip()
                    extra_tags.extend(bits)
            creature_icon = take_icon_html()
            i += 1
            block_lines: list[str] = []
            bold_leads: set[str] = set()

            def add_block_line(text: str) -> None:
                # A GM-note creature runs its notes on after its stats
                # ("…; Instinct to bask in Sajra's presence. Notes: …"):
                # the notes are a paragraph of their own.
                head, sep, tail = text.partition(" Notes: ")
                if sep and "Instinct" in head:
                    bold_leads.add("Notes:")
                    block_lines.append(pv(_same(head, text)))
                    block_lines.append(pv(_same("Notes: " + tail, text)))
                else:
                    block_lines.append(pv(text))

            if inline_rest:
                add_block_line(_same(inline_rest, line))
            tag_prefix = list(extra_tags)  # folded into first real tag line
            lead_tags = ""
            # Boundaries: horizontal rules and the next creature's icon/heading.
            # Trailing bullets, checklists, Questions, in-card roll tables, and
            # flavor all stay until one of those boundaries.
            while i < n:
                if i in listed_starts:
                    break  # the next block begins here (blocks.json)
                if listed_ends.get(i - 1, para_end)["kind"] != "paragraph":
                    break  # the line above was its last (blocks.json)
                L = lines[i]
                if L == M_HR:
                    # Decorative HR mid-card before roll-table entries
                    j = i + 1
                    while j < n and lines[j] == M_HR:
                        j += 1
                    if j < n and ENTRY_RE.match(_defmt(lines[j])):
                        i = j
                        continue
                    break
                if L.startswith(M_ICON):
                    break
                if L.startswith(M_H2) or L.startswith(M_VT) or L.startswith(M_TH):
                    break
                if L.startswith(M_BOX) or L == M_ENDBOX:
                    break
                if L.startswith(M_C) or L == M_CR:
                    block_lines.append(L)  # keep marker for check-list render
                    i += 1
                    continue
                if L.startswith(M_B2):
                    block_lines.append("• " + L[len(M_B2) :].strip())
                    i += 1
                    continue
                if L.startswith(M_B):
                    block_lines.append("• " + L[len(M_B) :].strip())
                    i += 1
                    continue
                if L.startswith(M_Q):
                    block_lines.append("• " + L[len(M_Q) :].strip())
                    i += 1
                    continue
                if L.startswith(M_E):
                    block_lines.append("• " + L[len(M_E) :].strip())
                    i += 1
                    continue
                if L.startswith(M_H3):
                    bare_h = L[len(M_H3) :].strip()
                    bare_l = _defmt(bare_h).rstrip(":").lower()
                    if bare_l == "questions" or bare_l.startswith("questions"):
                        block_lines.append(bare_h.rstrip(":") + ":")
                        i += 1
                        continue
                    nxt = _defmt(peek(1))
                    # Type subtitle: "Forge Lord" then real tag line
                    if len(bare_h.split()) <= 4 and (
                        looks_like_tag_line(nxt)
                        or HP_LINE_RE.search(nxt or "")
                        or re.match(
                            r"^(damage|instinct|threat)\b", nxt or "", re.I
                        )
                    ):
                        tag_prefix.append(bare_h)
                        i += 1
                        continue
                    if (
                        looks_like_tag_line(nxt)
                        or HP_LINE_RE.search(nxt or "")
                        or re.match(r"^(damage|instinct|threat)\b", nxt or "", re.I)
                    ):
                        break
                    if bare_l in _not_creature:
                        break
                    break
                if L.startswith("\x02"):
                    break
                # A move set under the block with no rule between them
                # (the Initiates' "ORDER FOLLOWERS", boxed beside Seren)
                if (
                    block_lines
                    and _is_move_label(L)
                    and strip_markers(peek(1)).lstrip().startswith("When ")
                ):
                    break
                plain = _plain(L)
                # Tags are set in italics under the name. Words alone do not
                # always give them away ("Bird-wise, innocent, magical,
                # well-informed" names one known tag), the type does.
                if (
                    not block_lines
                    and not tag_prefix
                    and not lead_tags
                    and not looks_like_tag_line(plain)
                    and "," in plain
                    and len(plain) < 100
                    and not re.search(r"[.!?:]", plain)
                    and I_ON in L
                    and not re.sub(
                        I_ON + "[^" + I_OFF + "]*" + I_OFF, "", TAG_RE.sub("", L)
                    ).strip(" ,")
                    and HP_LINE_RE.search(_defmt(peek(1)) or "")
                ):
                    lead_tags = plain
                    i += 1
                    continue
                m_lead = _BOLD_LEAD_RE.match(TAG_RE.sub("", L))
                if m_lead and (m_lead.group(2) or m_lead.group(3)):
                    bold_leads.add(_defmt(m_lead.group(1)).strip() + ":")
                # Next GM-note creature (Sites: Spirit of the spring after
                # Wynfor & Tiwlip) — don't swallow it into this card.
                if block_lines and looks_like_inline_creature(plain):
                    break
                # Room-key / labeled note, not this creature
                # ("Trapdoor (T):", "Critters: Ants, snails…").
                if block_lines and (
                    re.match(r"^[A-Z][A-Za-z][^:]{0,40}\([A-Z0-9]\):", plain)
                    or re.match(
                        r"^(Trapdoor|Critters|Tracks|Wasps|Burrows|Hallways)\b",
                        plain,
                    )
                ):
                    break
                if tag_prefix and (
                    looks_like_tag_line(plain)
                    or HP_LINE_RE.search(plain)
                    or re.match(r"^(damage|instinct|threat)\b", plain, re.I)
                ):
                    if looks_like_tag_line(plain):
                        plain = _same(", ".join(tag_prefix) + ", " + plain, plain)
                    else:
                        # the block has no tag line of its own: these are
                        # its tags, handed over as such (see below)
                        lead_tags = ", ".join(tag_prefix)
                    tag_prefix = []
                # In-card roll table header + rows (e.g. "1d6 current task")
                # "d6 (hand, crude)" is the Damage line wrapping after its
                # die, not a roll table called "(hand, crude)" — which is what
                # it read as, and, finding no entries, was dropped outright.
                m_roll = (
                    None
                    if re.match(r"^\d{0,2}d\d+[+\-]?\d*\s*\(", plain)
                    or not looks_like_roll_header(plain)
                    else ROLL_HEADER_RE.match(plain)
                )
                m_dice_only = ROLL_HEADER_DICE_ONLY.match(plain)
                if m_roll or (
                    m_dice_only
                    and len(plain.split()) <= 6
                    and not plain.lower().startswith("damage")
                ):
                    if m_roll:
                        dice_s, label_s = m_roll.group(1), m_roll.group(2).strip()
                    else:
                        dice_s, label_s = plain, "result"
                        # "1d6 current task"
                        m_lab = re.match(
                            r"^(\d{0,2}d(?:4|6|8|10|12|20))\s+(.+)$",
                            plain,
                            re.I,
                        )
                        if m_lab:
                            dice_s, label_s = m_lab.group(1), m_lab.group(2).strip()
                    i += 1
                    while i < n and lines[i] == M_HR:
                        i += 1
                    entries_c: list[tuple[str, str]] = []
                    while i < n:
                        if i in listed_starts or (i - 1) in listed_ends:
                            break  # the table ends here (paragraph space, blocks.json)
                        if lines[i] == M_HR:
                            break
                        if lines[i].startswith("\x02"):
                            break
                        cur_e = _plain(lines[i])
                        em = ENTRY_RE.match(cur_e)
                        if not em:
                            break
                        num_e = em.group(1) + (
                            f"-{em.group(2)}" if em.group(2) else ""
                        )
                        body_e = _same(em.group(3).strip(), cur_e)
                        i += 1
                        while i < n and not lines[i].startswith("\x02"):
                            if lines[i] == M_HR:
                                break
                            if i in listed_starts or (i - 1) in listed_ends:
                                break  # paragraph space, or blocks.json: the row ends
                            nxt_e = _plain(lines[i])
                            if ENTRY_RE.match(nxt_e):
                                # A number that does not move the table on,
                                # mid-bracket or after a comma, is the row
                                # carrying on (the Adept's "6 … (tiny, 8 HP,"
                                # / "1 armor, 1d4 damage)"), as in a table
                                # that stands alone.
                                if not (
                                    (body_e.count("(") > body_e.count(")")
                                     or body_e.rstrip().endswith(","))
                                    and _row_low(nxt_e) <= _row_high(num_e)
                                ):
                                    break
                                body_e = _cat(body_e, nxt_e)
                                i += 1
                                continue
                            if looks_like_roll_header(nxt_e) or looks_like_heading(
                                nxt_e
                            ):
                                break
                            if (
                                body_e.rstrip().endswith((".", "!", "?"))
                                and nxt_e[:1].isupper()
                            ):
                                break
                            body_e = _cat(body_e, nxt_e)
                            i += 1
                        entries_c.append((num_e, pv(body_e)))
                    if entries_c:
                        # stash as a renderable HTML fragment line
                        block_lines.append(
                            "__ROLL_TABLE__"
                            + dice_s
                            + "\x01"
                            + label_s
                            + "\x01"
                            + "\x02".join(f"{a}\x03{b}" for a, b in entries_c)
                        )
                    continue
                if plain.startswith("•") or plain.startswith("·"):
                    block_lines.append(pv(_same("• " + plain.lstrip("•· ").strip(), plain)))
                else:
                    add_block_line(plain)
                i += 1
                if listed_ends.get(i - 1, para_end)["kind"] != "paragraph":
                    break  # the block ends on that line (blocks.json)
            lead_tags = lead_tags or ", ".join(tag_prefix)
            # A Cost is what a follower has and a monster never does
            is_follower = any(
                re.search(r"(^|[;·] )Cost\b", _defmt(b)) for b in block_lines
            )
            out.append(
                render_stat_block(
                    name,
                    block_lines,
                    lookup,
                    current_slug,
                    section_index,
                    anchor_id=anchors.add(name),
                    link_kw=link_kw,
                    check_id=next_check_id(name),
                    icon_html=creature_icon,
                    variant="follower" if is_follower else None,
                    tags=_pv_join(lead_tags, prov),
                    # The name is read off de-tokenized text, so it has lost
                    # the tags of the line(s) it came from; hand them back,
                    # or a name joined from two lines (Livrothos) matches no
                    # one line of a translation and is shown in English.
                    name_tags=name_tags,
                    bold_leads=bold_leads,
                )
            )
            continue

        # --- Custom move block (ASK AROUND, CAROUSE, RECRUIT, …) ---
        # An ALL-CAPS move name in body font followed by a "When …" trigger.
        if (
            rich_mode
            and not line.startswith("\x02")
            and _is_move_label(line)
            and peek(1)
            and strip_markers(peek(1)).lstrip().startswith("When ")
        ):
            name = _move_label_title(_defmt(line).strip())
            hid = anchors.add(name, caps_label=True)
            # The name in the page's language (the id stays the English's).
            shown = _defmt(T(line)).strip()
            shown = _move_label_title(shown) if shown else name
            i += 1
            inner: list[str] = []
            while i < n:
                L = lines[i]
                # Next move / heading / table ends this block
                if L.startswith(("\x02H", "\x02TH", "\x02VT", "\x02BOX")):
                    break
                if (
                    not L.startswith("\x02")
                    and _is_move_label(L)
                    and peek(1)
                    and strip_markers(peek(1)).lstrip().startswith("When ")
                ):
                    break
                inner.append(L)
                i += 1
            # Leading plain lines are the trigger; join them into one sentence
            # (keep inline formatting sentinels so link() renders bold/italic)
            k = 0
            trig: list[str] = []
            while (
                k < len(inner)
                and not inner[k].startswith("\x02")
                and not _defmt(inner[k]).startswith(("•", "·"))
            ):
                trig.append(inner[k].strip())
                k += 1
            trigger = " ".join(t for t in trig if t.strip())
            rest_html, _ = structure_html(
                inner[k:],
                article_title,
                lookup,
                articles,
                current_slug,
                section_index=section_index,
                anchors=anchors,
                lookups=lookups,
                section_indexes=section_indexes,
                current_book=current_book,
            )
            block = (
                f'<div class="move-block" id="{html.escape(hid)}">'
                f'<h3 class="move-name">{MOVE_ICON_HTML}{html.escape(shown)}</h3>'
            )
            if trigger:
                block += f'<p class="move-trigger">{link(trigger)}</p>'
            block += rest_html + "</div>"
            out.append(block)
            continue

        # --- "GM moves for villains:" — the threat type's own icon ---
        m_threat = THREAT_MOVES_RE.match(strip_markers(line).strip())
        if m_threat:
            icon_name = THREAT_TYPE_ICONS.get(m_threat.group(1).lower())
            if icon_name:
                out.append(
                    '<p class="threat-moves">'
                    + book_icon_img_html(f"icons/{icon_name}.svg")
                    + f"{link(orig_line)}</p>"
                )
                i += 1
                continue

        # --- Heading ---
        # In rich mode real headings arrive as markers; only ALL-CAPS move
        # names (set in body font, e.g. "ASK AROUND") still need this path.
        if rich_mode and looks_like_heading(line) and not _is_all_caps_label(line):
            out.append(f"<p>{link(line)}</p>")
            i += 1
            continue
        if looks_like_heading(line) and (
            len(line) < 45
            or line.endswith(":")
            or line in {
                "Themes",
                "Hooks",
                "Lore",
                "Questions",
                "Names",
                "Dangers",
                "Discoveries",
                "Origins",
                "Nests",
                "Impressions",
                "Always",
                "Spring",
                "Summer",
                "Autumn",
                "Winter",
                "Sites",
                "Terrain",
                "Activities",
                "Resources",
                "Defenses",
                "Places",
            }
        ):
            # Don't treat article title / doubled running heads as h2
            cleaned_h = undouble_words(line)
            if is_fully_pairwise_doubled(line) or is_running_header(
                line, article_title, near_page_top=True
            ):
                i += 1
                continue
            if normalize_text(cleaned_h).lower() == normalize_text(article_title).lower():
                i += 1
                continue
            # Rich mode already turned real Avara heads into M_H2. ALL-CAPS
            # that remain are GM-note labels (DENIZENS, THE GREEN LORD'S TOMB)
            # — h3 so they don't steal the chapter TOC.
            if _is_all_caps_label(cleaned_h):
                level = "h3"
            else:
                level = "h2" if len(cleaned_h) < 40 else "h3"
            hid = anchors.add(cleaned_h.rstrip(":"))
            out.append(
                f'<{level} id="{html.escape(hid)}">'
                f"{html.escape(T(cleaned_h.rstrip(':')))}</{level}>"
            )
            i += 1
            continue

        # --- Bullet list run ---
        if line.startswith("•") or line.startswith("·"):
            items = []
            while i < n and _defmt(lines[i]).lstrip().startswith(("•", "·")):
                items.append(_same(_plain(lines[i]).lstrip("•· ").strip(), _plain(lines[i])))
                i += 1
                # join soft wraps already done; also join if next is continuation
                while i < n and should_join(items[-1], lines[i]) and not _defmt(lines[i]).lstrip().startswith(("•", "·")):
                    items[-1] = _cat(items[-1], _plain(lines[i]))
                    i += 1
            if not items:
                i += 1  # never spin on a lone bullet glyph
                continue
            out.append("<ul>")
            for it in items:
                out.append(f"<li>{link(pv(it))}</li>")
            out.append("</ul>")
            continue

        # --- Numbered standalone list that isn't a formal 1dN table ---
        # Its entries count upward. Prose that happens to wrap onto a number
        # ("on a 10+, ask the GM" / "3 questions …; on a 7-9, ask" / "1
        # question") runs the other way and is left as the sentence it is.
        _m0 = ENTRY_RE.match(line)
        _m1 = ENTRY_RE.match(_defmt(peek(1))) if peek(1) else None
        if _m0 and _m1 and int(_m0.group(1)) < int(_m1.group(1)):
            entries = []
            while i < n and ENTRY_RE.match(_defmt(lines[i])):
                e = ENTRY_RE.match(_defmt(lines[i]))
                assert e
                num = e.group(1) + (f"-{e.group(2)}" if e.group(2) else "")
                body = _same(e.group(3).strip(), _plain(lines[i]))
                i += 1
                while i < n and should_join(body, lines[i]) and not ENTRY_RE.match(_defmt(lines[i])):
                    body = _cat(body, _plain(lines[i]))
                    i += 1
                entries.append((num, body))
            out.append('<div class="roll-table bare-numbered"><table><tbody>')
            for num, body in entries:
                out.append(
                    f"<tr><th scope=\"row\">{html.escape(num)}</th>"
                    f"<td>{link(pv(body))}</td></tr>"
                )
            out.append("</tbody></table></div>")
            continue

        # --- Set-off italic passage (example of play, read-aloud text) ---
        if is_set_off_italic(orig_line):
            quoted = [orig_line]
            i += 1
            # Once a passage is running, a short italic paragraph belongs to
            # it ("And we go from there.") — length only decides whether an
            # italic line can open one.
            while i < n and (
                is_set_off_italic(lines[i])
                or (
                    not lines[i].startswith("\x02")
                    and italic_coverage(lines[i]) >= 0.9
                    and not _is_item_tag_line(lines[i])
                )
            ):
                quoted.append(lines[i])
                i += 1
            inner = "".join(f"<p>{link(q)}</p>" for q in quoted)
            out.append(f"<blockquote>{inner}</blockquote>")
            continue

        # --- Regular paragraph (preserve inline bold/italic formatting) ---
        out.append(f"<p>{link(orig_line)}</p>")
        i += 1

    html_body = "\n".join(out)
    for k, fig in enumerate(roll_figs):
        mark = _ROLL_MARK % k
        html_body = html_body.replace(f"<p>{mark}</p>", fig).replace(mark, fig)
    return html_body, anchors.sections


def _drop_repeated_heads(lines: list[str]) -> list[str]:
    """Drop a section heading the book prints again over the next column of
    the same section, with no other heading between (Playing the Game's
    "Seasonal gains", over each half of its list): one section, not two."""
    out: list[str] = []
    last = None
    for line in lines:
        if line.startswith(M_H2):
            name = _defmt(line[len(M_H2):]).strip()
            if name and name == last:
                continue
            last = name
        elif line.startswith(M_H3):
            last = None
        out.append(line)
    return out


def article_html(
    lines: list[str],
    article_title: str,
    lookup: dict[int, dict],
    articles: list[dict],
    current_slug: str | None,
    section_index: dict | None = None,
    *,
    lookups: dict[str, dict[int, dict]] | None = None,
    section_indexes: dict[str, dict] | None = None,
    current_book: str | None = None,
    page_blocks: list[dict] | None = None,
) -> tuple[str, str, list[dict]]:
    """Article HTML from its extracted lines (``extract_article_lines`` or
    the corpus).

    ``page_blocks`` is the page's entry in ``blocks.json``: the blocks it is
    supposed to hold, whose ``start``/``end`` lines settle a boundary the
    renderer would otherwise have to guess at.

    Returns (body_html, excerpt_text, sections).
    """
    lines = _drop_repeated_heads(lines)
    body, sections = structure_html(
        lines,
        article_title,
        lookup,
        articles,
        current_slug,
        section_index=section_index,
        lookups=lookups,
        section_indexes=section_indexes,
        current_book=current_book,
        page_blocks=page_blocks,
    )
    # Excerpt: whole prose paragraphs until we have at least ~50 words,
    # always ending on a paragraph boundary
    paras: list[str] = []
    words = 0
    in_box = False
    for line in lines:
        if line == "\x02BOX":
            in_box = True
            continue
        if line == "\x02ENDBOX":
            in_box = False
            continue
        # prose paragraphs only — skip headings, lists, tables, infobox
        if in_box or line.startswith("\x02"):
            continue
        clean = strip_markers(line).strip()
        if len(clean) < 40:
            continue
        if ENTRY_RE.match(clean) or looks_like_tag_line(clean):
            continue
        if HP_LINE_RE.search(clean) or ROLL_HEADER_RE.match(clean):
            continue
        paras.append(clean)
        words += len(clean.split())
        if words >= 50:
            break
    excerpt = "\n\n".join(paras)
    if not excerpt and lines:
        excerpt = strip_markers(lines[0])
    return body, excerpt, sections


def build_page_section_map(
    per_slug_sections: dict[str, list[dict]],
    head_pages_by_slug: dict[str, list],
    articles: list[dict],
) -> dict[tuple[str, int], dict]:
    """``(slug, printed_page) → the section that page falls in``.

    Extraction records which page each heading opened on; structuring turns
    those headings into anchored sections, in the same order. Walking the two
    together says which section is current on any page of the article, which
    is what an in-article "see page 18" needs in order to name its target.
    """
    out: dict[tuple[str, int], dict] = {}
    for art in articles:
        slug = art["slug"]
        sections = per_slug_sections.get(slug) or []
        heads = head_pages_by_slug.get(slug) or []
        if not sections or not heads:
            continue
        # Pair headings with sections in document order; a heading the
        # structurer dropped or renamed simply doesn't pair.
        marks: list[tuple[int, dict]] = []
        s = 0
        for page, text in heads:
            key = normalize_section_key(text)
            for j in range(s, len(sections)):
                sec = sections[j]
                if (sec.get("norm") or normalize_section_key(sec["name"])) == key:
                    marks.append((page, sec))
                    s = j + 1
                    break
        if not marks:
            continue
        # A page ref points at where the material starts, so a section
        # opening on that page wins over the one still running down it. The
        # two are not equally good evidence, though: "opens here" is close to
        # certain, "runs through here" is a guess. Callers that already have a
        # name to go on only accept the former.
        starts: dict[int, dict] = {}
        for page, sec in marks:
            starts.setdefault(page, sec)
        current: dict | None = None
        mi = 0
        for p in range(art.get("start_page") or 0, (art.get("end_page") or 0) + 1):
            while mi < len(marks) and marks[mi][0] <= p:
                current = marks[mi][1]
                mi += 1
            sec = starts.get(p)
            if sec:
                out[(slug, p)] = dict(sec, opens_here=True)
            elif current:
                out[(slug, p)] = dict(current, opens_here=False)
    return out


def build_section_index(
    per_slug_sections: dict[str, list[dict]],
    articles: list[dict],
) -> dict:
    """Build cross-page lookup for section/monster deep links."""
    by_slug_norm: dict[tuple[str, str], str] = {}
    by_page_norm: dict[tuple[int, str], tuple[str, str]] = {}
    title_by_slug = {a["slug"]: a.get("title") or a["slug"] for a in articles}
    # Distinctive (multi-word) section names that live on exactly one article, so
    # a page ref whose label names such a section can be resolved to the right
    # article even when the printed page holds several arcana (two per page) or
    # the page->article mapping is imperfect.
    name_owner: dict[str, str] = {}
    name_sid: dict[str, str] = {}
    name_multi: set[str] = set()
    for art in articles:
        slug = art["slug"]
        sections = per_slug_sections.get(slug) or []
        for sec in sections:
            norm = sec.get("norm") or normalize_section_key(sec["name"])
            sid = sec["id"]
            by_slug_norm[(slug, norm)] = sid
            # Also index without spaces for tight matches
            by_slug_norm[(slug, norm.replace(" ", ""))] = sid
            start = art.get("start_page") or 0
            end = art.get("end_page") or start
            for p in range(start, end + 1):
                by_page_norm[(p, norm)] = (slug, sid)
                by_page_norm[(p, norm.replace(" ", ""))] = (slug, sid)
            if " " in norm:  # multi-word only, to avoid hijacking title cross-refs
                if norm in name_multi:
                    pass
                elif norm in name_owner and name_owner[norm] != slug:
                    name_multi.add(norm)
                    name_owner.pop(norm, None)
                    name_sid.pop(norm, None)
                else:
                    name_owner[norm] = slug
                    name_sid[norm] = sid
    by_name_unique = {
        norm: (slug, name_sid[norm], title_by_slug.get(slug, slug))
        for norm, slug in name_owner.items()
    }
    return {
        "by_slug_norm": by_slug_norm,
        "by_page_norm": by_page_norm,
        "by_name_unique": by_name_unique,
    }


def resolve_unique_section(
    label: str | None, section_index: dict | None
) -> tuple[str, str, str] | None:
    """(slug, section_id, article_title) for a label that uniquely names a
    multi-word section anywhere in the book, else None."""
    if not label or not section_index:
        return None
    uniq = section_index.get("by_name_unique") or {}
    if not uniq:
        return None
    keys = _section_match_keys(label)
    for k in keys:
        if k in uniq:
            return uniq[k]
    # Some arcana discovery headings are extracted truncated (a wrapped title
    # like "Runes around a ruined hall" indexed as "Runes around"). Fall back to
    # the label's leading words (>= 2) so the hook still resolves.
    for k in keys:
        words = k.split()
        for j in range(len(words) - 1, 1, -1):
            pref = " ".join(words[:j])
            if pref in uniq:
                return uniq[pref]
    return None


_DIV_TAG_RE = re.compile(r"<div\b|(</div\s*>)", re.I)


def extract_section_html_blocks(body: str, section_meta: list[dict]) -> dict[str, dict]:
    """
    Pull full HTML for each deep-link target from a page body.

    Returns {id: {name, html, kind}} for stat-blocks, roll-tables, and
    heading sections (heading + following content until next same/higher heading).
    """
    name_by_id = {s["id"]: s.get("name") or s["id"] for s in (section_meta or [])}
    out: dict[str, dict] = {}

    # Self-contained blocks (stat blocks, tables, discoveries, steading
    # improvements, hazards, moves — anything with a class + id that deep-links).
    _block_classes = (
        "stat-block|roll-table|value-table|discovery-block|hazard-block|"
        "steading-improvement|move-block|infobox"
    )

    def _capture_div_block(start: int) -> str | None:
        # One pass over the tags: a <div> opening, or (group 1) one closing.
        depth = 0
        for t in _DIV_TAG_RE.finditer(body, start):
            if t.group(1):
                depth -= 1
                if depth == 0:
                    return body[start:t.end()]
            else:
                depth += 1
        return None

    for m in re.finditer(
        rf'<div\s+class="({_block_classes})"\s+id="([^"]+)"',
        body,
        re.I,
    ):
        kind, sid = m.group(1), m.group(2)
        html_block = _capture_div_block(m.start())
        if not html_block:
            continue
        out[sid] = {
            "name": name_by_id.get(sid, sid.replace("-", " ").title()),
            "html": html_block,
            "kind": kind,
        }

    for m in re.finditer(
        rf'<div\s+id="([^"]+)"\s+class="({_block_classes})"',
        body,
        re.I,
    ):
        sid, kind = m.group(1), m.group(2)
        if sid in out:
            continue
        html_block = _capture_div_block(m.start())
        if not html_block:
            continue
        out[sid] = {
            "name": name_by_id.get(sid, sid.replace("-", " ").title()),
            "html": html_block,
            "kind": kind,
        }

    # Heading sections: <h2 id="..."> / <h3 id="...">
    for m in re.finditer(r'<(h([23]))\s+id="([^"]+)"[^>]*>', body, re.I):
        tag, level, sid = m.group(1), int(m.group(2)), m.group(3)
        if sid in out:
            continue  # prefer block extraction if somehow shared
        start = m.start()
        # End at next heading of same or higher level
        rest = body[m.end() :]
        end_rel = len(rest)
        for hm in re.finditer(r"<h([1-6])\b", rest, re.I):
            if int(hm.group(1)) <= level:
                # A heading inside a block the section opened (a stat block's
                # name, a discovery's) is that block's title, not the next
                # section: cutting there left the block's opening <div> and
                # its token dangling at the foot of the popup.
                depth = 0
                for t in _DIV_TAG_RE.finditer(rest, 0, hm.start()):
                    depth += -1 if t.group(1) else 1
                if depth > 0:
                    continue
                end_rel = hm.start()
                break
        # Also stop before image gallery
        gal = rest.find('<section class="image-gallery"')
        if gal != -1 and gal < end_rel:
            end_rel = gal
        chunk = body[start : m.end() + end_rel].strip()
        # Skip empty-ish headings with almost no content
        text_only = re.sub(r"<[^>]+>", " ", chunk)
        if len(text_only.strip()) < 8:
            continue
        out[sid] = {
            "name": name_by_id.get(sid, sid.replace("-", " ").title()),
            "html": chunk,
            "kind": "section",
        }

    return out
