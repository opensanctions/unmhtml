"""Convert a document to standalone HTML."""

from __future__ import annotations

from selectolax.lexbor import LexborHTMLParser

from .document import Document
from .embed import embed
from .resources import Resolver
from .security import clean


def to_standalone_html(document: Document) -> str:
    """Embed captured resources and return a sanitized HTML document."""
    tree = LexborHTMLParser(document.html, scripting=True)
    resolver = Resolver(document.resources, document.base_url)
    definitions = embed(tree, resolver)
    return clean(tree, definitions)
