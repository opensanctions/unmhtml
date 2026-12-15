"""Embed a document's resources into its HTML as data URIs."""

from __future__ import annotations

import base64
import mimetypes
import re
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from typing import Mapping
from urllib.parse import urljoin

from .document import Resource

_CSS_URL = re.compile(r'url\s*\(\s*["\']?([^"\')\s]+)["\']?\s*\)', re.IGNORECASE)
# One candidate: a URL (data: URIs may contain commas) and optional descriptor.
_SRCSET_ITEM = re.compile(r"\s*(data:[^\s]+|\S+)(?:\s+[\d.]+[wx])?\s*(?:,|$)")
_RESOURCE_ATTRIBUTES = {"src", "poster", "data", "background", "xlink:href", "href"}


def embed(html: str, resources: Mapping[str, Resource], base_url: str | None) -> str:
    """Embed resolvable references and neutralize missing subresources.

    Anchors navigate rather than load, so make their targets absolute before
    the cleaner removes <base>. Stylesheets supply their own base URL.
    """
    parser = _EmbeddingParser(_Resolver(resources, base_url))
    parser.feed(html)
    return "".join(parser.output)


@dataclass(frozen=True)
class _Resolver:
    resources: Mapping[str, Resource]
    base_url: str | None

    def _lookup(
        self, ref: str, base: str | None = None, imports: frozenset[str] = frozenset()
    ) -> tuple[str, Resource | None]:
        """Keep the resolved URL as the base for any nested stylesheet."""
        url = urljoin(base or self.base_url, ref)
        return url, None if url in imports else self.resources.get(url)

    def src(self, ref: str) -> str:
        """Embed an HTML subresource as-is, or return an empty URL."""
        if ref.startswith("data:"):
            return ref
        _, resource = self._lookup(ref)
        if resource is None:
            return ""
        return _data_uri(resource.data, resource.mime_type or _guess_mime_type(ref))

    def stylesheet(self, href: str | None) -> str | None:
        """Resolve a linked stylesheet, distinguishing missing from empty CSS."""
        if not href or href.startswith("data:"):
            return None
        url, resource = self._lookup(href)
        if resource is None:
            return None
        return self.css(resource.data.decode("utf-8", errors="replace"), url)

    def css(
        self, text: str, base: str | None = None, imports: frozenset[str] = frozenset()
    ) -> str:
        """Rewrite url() references, breaking cycles along each import path."""

        def replace(match: re.Match) -> str:
            ref = match.group(1)
            if ref.startswith(("data:", "#")):
                return match.group(0)
            url, resource = self._lookup(ref, base, imports)
            if resource is None:
                return 'url("")'

            mime_type = resource.mime_type or _guess_mime_type(ref)
            data = resource.data
            if mime_type == "text/css":
                sheet = data.decode("utf-8", errors="replace")
                data = self.css(sheet, url, imports | {url}).encode()
            return f"url({_data_uri(data, mime_type)})"

        return _CSS_URL.sub(replace, text)


def _data_uri(data: bytes, mime_type: str) -> str:
    payload = base64.b64encode(data).decode("ascii")
    return f"data:{mime_type};base64,{payload}"


class _EmbeddingParser(HTMLParser):
    """Rewrite HTML attributes, stylesheet links and style blocks in one pass."""

    def __init__(self, resolver: _Resolver):
        super().__init__(convert_charrefs=False)
        self._resolver = resolver
        self.output: list[str] = []
        self._style_parts: list[str] | None = None

    def _srcset(self, value: str) -> str:
        """Embed each candidate independently, dropping unresolved ones."""
        items = []
        for match in _SRCSET_ITEM.finditer(value):
            ref = match.group(1)
            uri = self._resolver.src(ref)
            if uri:
                items.append(match.group(0).strip(" ,").replace(ref, uri))
        return ", ".join(items)

    def _rewrite_attribute(self, tag: str, name: str, value: str) -> str:
        if name == "href" and tag in ("a", "area"):
            if value.startswith("#"):
                return value
            return urljoin(self._resolver.base_url, value)
        if name in _RESOURCE_ATTRIBUTES:
            return self._resolver.src(value)
        if name == "srcset":
            return self._srcset(value)
        if name == "style":
            return self._resolver.css(value)
        return value

    def handle_starttag(self, tag, attrs, self_closing=False):
        # HTMLParser lowercases names and decodes attribute values. Keep the
        # original attribute order and duplicates when re-emitting a tag.
        if tag == "link":
            link = dict(attrs)
            if "stylesheet" in (link.get("rel") or "").lower():
                css = self._resolver.stylesheet(link.get("href"))
                if css is not None:
                    self.output.append(f'<style type="text/css">\n{css}\n</style>')
                return

        if tag == "style" and not self_closing:
            self._style_parts = []

        parts = [f"<{tag}"]
        for name, value in attrs:
            if value is None:
                parts.append(f" {name}")
            else:
                value = self._rewrite_attribute(tag, name, value)
                parts.append(f' {name}="{escape(value)}"')
        parts.append(" />" if self_closing else ">")
        self.output.append("".join(parts))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs, self_closing=True)

    def handle_endtag(self, tag):
        if tag == "style" and self._style_parts is not None:
            self.output.append(self._resolver.css("".join(self._style_parts)))
            self._style_parts = None
        self.output.append(f"</{tag}>")

    def handle_data(self, data):
        if self._style_parts is not None:
            self._style_parts.append(data)
        else:
            self.output.append(data)

    def handle_entityref(self, name):
        self.output.append(f"&{name};")

    def handle_charref(self, name):
        self.output.append(f"&#{name};")

    def handle_comment(self, data):
        self.output.append(f"<!--{data}-->")

    def handle_decl(self, decl):
        self.output.append(f"<!{decl}>")

    def handle_pi(self, data):
        self.output.append(f"<?{data}>")

    def unknown_decl(self, data):
        self.output.append(f"<![{data}]>")


_MIME_OVERRIDES = {
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".js": "text/javascript",
}


def _guess_mime_type(url: str) -> str:
    for suffix, mime_type in _MIME_OVERRIDES.items():
        if url.endswith(suffix):
            return mime_type

    mime_type, _ = mimetypes.guess_type(url.split("?")[0].split("#")[0])
    if mime_type and not mime_type.startswith("chemical/"):
        return mime_type
    return "application/octet-stream"
