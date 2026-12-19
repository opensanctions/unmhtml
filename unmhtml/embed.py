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
            # SVG styles can contain multiple text nodes separated by comments.
            text = "".join(child.text for child in node.children)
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
                value = resolver.navigation(value)
            elif node.name == "use":
                # A use selects an element, not an image to encode as data.
                value = resolver.local_fragment(value)
            else:
                value = _media(resolver.src(value))
        elif name in ("src", "poster", "background"):
            value = _media(resolver.src(value))
        elif name == "srcset":
            value = _srcset(value, resolver)
        elif name == "style":
            value = css.inline(value, resolver.css_url)
        elif name in _PRESENTATION:
            value = css.presentation_value(value, resolver.css_url)
        else:
            continue
        if value:
            attrs[name] = value
        else:
            del attrs[name]


def _media(uri: str) -> str:
    mime = uri[5:].partition(",")[0].partition(";")[0].strip().lower()
    return (
        uri
        if mime.startswith(("image/", "audio/", "video/")) or mime == "text/vtt"
        else ""
    )


def _srcset(value: str, resolver: Resolver) -> str:
    """Embed each available candidate without changing its descriptors."""
    items = []
    for candidate in srcset.parse(value):
        uri = _media(resolver.src(candidate.url))
        if "," not in uri:
            continue
        try:
            items.append(srcset.build([replace(candidate, url=uri)]))
        except srcset.SrcsetError:
            # An empty payload ends in a comma, a srcset separator.
            continue
    return ", ".join(items)
