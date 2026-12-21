"""Rewrite resources in the captured document in place."""

from __future__ import annotations

from dataclasses import replace

import srcset
from justhtml import Element, JustHTML, Text

from . import css
from .resources import Resolver

_PRESENTATION = {
    "fill",
    "stroke",
    "filter",
    "clip-path",
    "mask",
    "marker-start",
    "marker-mid",
    "marker-end",
}


def embed(tree: JustHTML, resolver: Resolver) -> None:
    for node in tree.query("*"):
        if node.name == "link":
            _stylesheet(node, resolver)
            continue
        if node.name == "style":
            text = node.to_text(separator="", strip=False)
            node.children.clear()
            node.append_child(Text(css.stylesheet(text, resolver)))
        elif node.name in ("pre", "textarea", "listing") and node.children:
            # The browser discards one leading newline when parsing the output.
            first = node.children[0]
            if isinstance(first, Text) and first.data.startswith("\n"):
                first.data = "\n" + first.data
        _attributes(node, resolver)


def _stylesheet(link: Element, resolver: Resolver) -> None:
    attrs = link.attrs
    if "stylesheet" in attrs.get("rel", "").lower().split():
        sheet = css.linked_stylesheet(attrs.get("href"), resolver)
        if sheet is not None:
            style = Element("style", {"type": "text/css"}, link.namespace)
            if attrs.get("media"):
                style.attrs["media"] = attrs["media"]
            style.append_child(Text(f"\n{sheet}\n"))
            link.parent.replace_child(style, link)
            return
    link.parent.remove_child(link)


def _attributes(node: Element, resolver: Resolver) -> None:
    attrs = node.attrs
    # SVG 2 gives href precedence over its deprecated XLink spelling.
    if "href" in attrs:
        attrs.pop("xlink:href", None)
    for name, value in list(attrs.items()):
        if name in ("href", "xlink:href"):
            if value.startswith("#"):
                continue
            if node.name in ("a", "area"):
                value = resolver.resolve(value)
            elif node.name == "use":
                # A use selects an element, not an image to encode as data.
                value = resolver.local_fragment(value)
            else:
                value = resolver.src(value)
        elif name in ("src", "poster", "background"):
            value = resolver.src(value)
        elif name == "srcset":
            value = _srcset(value, resolver)
        elif name == "style":
            value = css.inline(value, resolver)
        elif name in _PRESENTATION:
            value = css.presentation_value(value, resolver)
        else:
            continue
        if value:
            attrs[name] = value
        else:
            del attrs[name]


def _srcset(value: str, resolver: Resolver) -> str:
    """Embed each available candidate without changing its descriptors."""
    items = []
    for candidate in srcset.parse(value):
        uri = resolver.src(candidate.url)
        if "," not in uri:
            continue
        try:
            items.append(srcset.build([replace(candidate, url=uri)]))
        except srcset.SrcsetError:
            # An empty payload ends in a comma, a srcset separator.
            continue
    return ", ".join(items)
