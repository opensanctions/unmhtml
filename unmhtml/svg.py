"""Import SVG element references into a document-local bank of definitions."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from itertools import count
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from defusedxml.ElementTree import fromstring

from . import css
from .resources import Resolver
from .security import SVG_ATTRIBUTES, SVG_TAGS

PRESENTATION = {
    "fill",
    "stroke",
    "filter",
    "clip-path",
    "mask",
    "marker-start",
    "marker-mid",
    "marker-end",
}
_SVG = "{http://www.w3.org/2000/svg}"
_XLINK = "{http://www.w3.org/1999/xlink}href"
# Imported definitions must not add document-wide styles or active content.
_GRAPHICS = SVG_TAGS - {
    "foreignObject",
    "animate",
    "animateMotion",
    "animateTransform",
    "set",
}


class Definitions:
    """An SVG use references an element, not an image to encode as data."""

    def __init__(self, resolver: Resolver, ids: set[str]):
        self.resolver = resolver
        self.sprites: dict[str, _Sprite | None] = {}
        self.names = (f"unmhtml-{i}" for i in count(1) if f"unmhtml-{i}" not in ids)

    def reference(self, ref: str) -> str:
        url, resource = self.resolver.lookup(ref, data_type="image/svg+xml")
        url, _, fragment = url.partition("#")
        if fragment and url == (self.resolver.base_url or "").partition("#")[0]:
            return "#" + fragment
        if resource is None:
            return ""
        if url not in self.sprites:
            try:
                root = fromstring(resource.data)
            except (ET.ParseError, ValueError, LookupError):
                self.sprites[url] = None
            else:
                self.sprites[url] = _Sprite(
                    root, replace(self.resolver, base_url=url), self.names
                )
        sprite = self.sprites[url]
        return sprite.reference(fragment) if sprite else ""

    def markup(self) -> str:
        definitions = []
        for sprite in self.sprites.values():
            if sprite is None:
                continue
            for node in sprite.elements():
                try:
                    definitions.append(ET.tostring(node, encoding="unicode"))
                except RecursionError:
                    # An excessively deep SVG must not lose the entire page.
                    continue
        if not definitions:
            return ""
        return (
            '<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs>'
            + "".join(definitions)
            + "</defs></svg>"
        )


class _Sprite:
    def __init__(self, root: ET.Element, resolver: Resolver, names: Iterator[str]):
        self.resolver = resolver
        self.targets: dict[str, ET.Element] = {}
        self.pending: list[ET.Element] = []
        if root.tag not in ("svg", _SVG + "svg"):
            return
        for node in root.iter():
            node.tag = node.tag.removeprefix(_SVG)
            node[:] = [
                child for child in node if child.tag.removeprefix(_SVG) in _GRAPHICS
            ]
            if original := node.get("id"):
                self.targets.setdefault(original, node)
                node.set("id", next(names))
        # An unfragmented SVG reference selects the root element.
        self.targets[""] = root
        if not root.get("id"):
            root.set("id", next(names))

    def reference(self, fragment: str) -> str:
        node = self.targets.get(unquote(fragment))
        if node is None:
            return ""
        self.pending.append(node)
        return "#" + node.attrib["id"]

    def _url(self, ref: str) -> str:
        return (
            self.reference(ref[1:]) if ref.startswith("#") else self.resolver.src(ref)
        )

    def elements(self) -> Iterator[ET.Element]:
        # Rewriting a definition may discover more references (gradients,
        # clip paths, nested uses). Each node is processed at most once.
        seen = set()
        children = set()
        roots = []
        while self.pending:
            target = self.pending.pop()
            if target in seen:
                continue
            roots.append(target)
            for node in target.iter():
                if node in seen:
                    continue
                seen.add(node)
                children.update(node)
                self._rewrite(node)
        for node in roots:
            if node not in children:
                node.tail = None
                yield node

    def _rewrite(self, node: ET.Element) -> None:
        attrs = node.attrib
        if _XLINK in attrs:
            attrs.setdefault("href", attrs.pop(_XLINK))
        for key, value in list(attrs.items()):
            if key == "href":
                if value.startswith("#") or node.tag in ("image", "feImage"):
                    attrs[key] = self._url(value)
                else:
                    del attrs[key]
            elif key == "style":
                attrs[key] = css.inline(value, self._url)
            elif key in PRESENTATION:
                attrs[key] = css.presentation_value(value, self._url)
            elif key not in SVG_ATTRIBUTES:
                del attrs[key]
