"""Convert a captured page to standalone HTML."""

from __future__ import annotations

from justhtml import Drop, DropAttrs, Element, JustHTML

from .document import Document
from .embed import embed
from .resources import Resolver

# Only embedded styles and media may load. The viewer owns isolation and
# navigation restrictions; a meta policy cannot sandbox its own document.
_POLICY = (
    "default-src 'none'; base-uri 'none'; form-action 'none'; "
    "style-src 'unsafe-inline' data:; img-src data:; font-src data:; media-src data:"
)


def to_standalone_html(document: Document) -> str:
    """Embed captured resources. Display the untrusted result in a sandboxed iframe."""
    tree = JustHTML(
        document.html,
        sanitize=False,
        transforms=[
            Drop("script, noscript, base, meta[charset], meta[http-equiv]"),
            DropAttrs("*", patterns=("on*",)),
            DropAttrs(
                "iframe, frame, embed, object, portal, fencedframe",
                patterns=("src", "srcdoc", "data"),
            ),
        ],
    )
    embed(tree, Resolver(document.resources, document.base_url))

    # The policy must precede any content supplied by the page.
    head = tree.query_one("head")
    charset = Element("meta", {"charset": "utf-8"}, "html")
    policy = Element(
        "meta", {"http-equiv": "Content-Security-Policy", "content": _POLICY}, "html"
    )
    first = head.children[0] if head.children else None
    head.insert_before(charset, first)
    head.insert_before(policy, first)
    return tree.to_html(pretty=False)
