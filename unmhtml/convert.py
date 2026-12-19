"""Turn a captured page into a static document, not trusted HTML."""

from __future__ import annotations

from justhtml import (
    Decide,
    Drop,
    DropAttrs,
    DropComments,
    Element,
    Empty,
    JustHTML,
    SetAttrs,
)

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
            DropComments(),
            Drop(
                "script, noscript, base, meta, title, frame, param, portal, fencedframe"
            ),
            Drop("animate, animateMotion, animateTransform, set, discard"),
            Decide("*", lambda n: Decide.UNWRAP if "<" in n.name else Decide.KEEP),
            DropAttrs(
                "*", patterns=("on*", "autofocus", "autoplay", "ping", "attributionsrc")
            ),
            DropAttrs(
                "form",
                patterns=("action", "method", "enctype", "target", "accept-charset"),
            ),
            DropAttrs(
                "button, input",
                patterns=("formaction", "formmethod", "formenctype", "formtarget"),
            ),
            # Keep the space occupied by nested documents, not their content.
            DropAttrs(
                "iframe, embed, object", patterns=("src", "srcdoc", "data", "codebase")
            ),
            Empty("iframe"),
            SetAttrs("a, area", rel="noopener noreferrer"),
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
