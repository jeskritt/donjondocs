"""Server-side HTML sanitizer for Markdown output rendered via NiceGUI `ui.markdown`.

NiceGUI's default `sanitize=True` uses client-side DOMPurify, which blocks JS XSS
but explicitly preserves `class` and `style` attributes along with `<form>`,
`<input>`, and external `<img>` tags — enabling Tailwind UI-redressing overlays
or tracking beacons on shared/public Markdown (e.g. Public Creatures).

Passing `sanitize=sanitize_markdown_html` to `ui.markdown(...)` cleans rendered
HTML server-side via Rust-backed `nh3` (Ammonia) with a strict Markdown-only
allowlist.
"""

from __future__ import annotations

import nh3

MARKDOWN_ALLOWED_TAGS: frozenset[str] = frozenset({
    "a",
    "b",
    "blockquote",
    "br",
    "code",
    "dd",
    "del",
    "dl",
    "dt",
    "em",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "i",
    "kbd",
    "li",
    "ol",
    "p",
    "pre",
    "s",
    "strong",
    "sub",
    "sup",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "ul",
})

MARKDOWN_ALLOWED_ATTRIBUTES: dict[str, set[str]] = {
    "a": {"href", "title"},
    "td": {"align"},
    "th": {"align"},
}

MARKDOWN_CLEAN_CONTENT_TAGS: frozenset[str] = frozenset({
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "svg",
})

MARKDOWN_URL_SCHEMES: frozenset[str] = frozenset({
    "http",
    "https",
    "mailto",
})


def sanitize_markdown_html(html: str) -> str:
    """Sanitize rendered Markdown HTML using a strict Markdown-only allowlist."""
    if not html:
        return ""
    return nh3.clean(
        html,
        tags=set(MARKDOWN_ALLOWED_TAGS),
        attributes={k: set(v) for k, v in MARKDOWN_ALLOWED_ATTRIBUTES.items()},
        clean_content_tags=set(MARKDOWN_CLEAN_CONTENT_TAGS),
        url_schemes=set(MARKDOWN_URL_SCHEMES),
        link_rel="noopener noreferrer",
        strip_comments=True,
    )
