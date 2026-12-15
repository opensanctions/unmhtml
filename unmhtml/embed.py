"""Rewrite the captured HTML tree before sanitizing it."""

from __future__ import annotations

from dataclasses import replace

import srcset
from selectolax.lexbor import LexborHTMLParser, LexborNode

from . import css
from .resources import Resolver
from .security import data_uri_allowed
from .svg import PRESENTATION, Definitions

_RESOURCE_ATTRIBUTES = {"src", "poster", "data", "background", "xlink:href", "href"}


def embed(tree: LexborHTMLParser, resolver: Resolver) -> str:
    """Embed resources in place and return shared SVG definitions for the body."""
    definitions = Definitions(resolver, {n.id for n in tree.css("[id]")})
    for node in tree.root.traverse():
        if node.tag == "link":
            continue
        if node.tag == "style":
            # SVG styles can contain multiple text nodes separated by comments.
            sheet = css.stylesheet(node.text(), resolver)
            node.inner_html = ""
            node.insert_child(sheet)
        elif node.tag in ("pre", "textarea"):
            # HTML drops one initial newline on each parse (nh3, then browser).
            first = node.child
            if first and first.is_text_node and first.text().startswith("\n"):
                first.insert_before("\n\n")
        _attributes(node, resolver, definitions)

    # Replace links last so embedded CSS isn't rewritten a second time.
    for link in tree.css("link"):
        _stylesheet(link, resolver)
    return definitions.markup()


def _stylesheet(link: LexborNode, resolver: Resolver) -> None:
    attrs = link.attributes
    if "stylesheet" not in (attrs.get("rel") or "").lower().split():
        return
    sheet = css.linked_stylesheet(attrs.get("href"), resolver)
    if sheet is None:
        return
    style = link.parser.create_node("style")
    style.attrs["type"] = "text/css"
    if attrs.get("media"):
        style.attrs["media"] = attrs["media"]
    style.insert_child(f"\n{sheet}\n")
    link.replace_with(style)


def _attributes(node: LexborNode, resolver: Resolver, definitions: Definitions) -> None:
    tag = node.tag
    attrs = node.attributes
    # SVG 2 gives href precedence over its deprecated XLink spelling.
    if "href" in attrs and "xlink:href" in attrs:
        del node.attrs["xlink:href"]
        del attrs["xlink:href"]
    for name, value in attrs.items():
        if not value:
            continue
        if name in ("href", "xlink:href") and value.startswith("#"):
            continue
        if name in ("href", "xlink:href") and tag == "use":
            value = definitions.reference(value)
        elif name == "href" and tag in ("a", "area"):
            value = resolver.resolve(value)
        elif name in _RESOURCE_ATTRIBUTES:
            value = resolver.src(value)
        elif name == "srcset":
            value = _srcset(tag, value, resolver)
        elif name == "style":
            value = css.inline(value, resolver.css_url)
        elif name in PRESENTATION:
            value = css.presentation_value(value, resolver.css_url)
        else:
            continue
        node.attrs[name] = value


def _srcset(tag: str, value: str, resolver: Resolver) -> str:
    """Embed and check each candidate independently."""
    items = []
    for candidate in srcset.parse(value):
        uri = resolver.src(candidate.url)
        if "," not in uri or not data_uri_allowed(tag, uri):
            continue
        try:
            items.append(srcset.build([replace(candidate, url=uri)]))
        except srcset.SrcsetError:
            # An empty payload ends in a comma, a srcset separator.
            continue
    return ", ".join(items)
