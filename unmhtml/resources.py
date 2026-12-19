"""Resolve references against captured resources without fetching them."""

from __future__ import annotations

import base64
import mimetypes
import re
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import unquote_to_bytes, urljoin

from ada_url import URL

from .document import Resource


@dataclass(frozen=True)
class Resolver:
    resources: Mapping[str, Resource]
    base_url: str | None

    def resolve(self, ref: str) -> str:
        """Use browser URL semantics, including encoding spaces and Unicode."""
        try:
            return URL(ref, self.base_url).href
        except ValueError:
            # Archives can use relative keys with no absolute base URL.
            return _literal_url(self.base_url, ref)

    def navigation(self, ref: str) -> str:
        """Keep ordinary links, not executable or embedded documents."""
        try:
            url = URL(ref, self.base_url)
        except ValueError:
            return ""
        return (
            url.href if url.protocol in {"http:", "https:", "mailto:", "tel:"} else ""
        )

    def local_fragment(self, ref: str) -> str:
        url, _, fragment = self.resolve(ref).partition("#")
        if fragment and url == (self.base_url or "").partition("#")[0]:
            return "#" + fragment
        return ""

    def lookup(
        self, ref: str, *, data_type: str | None = None
    ) -> tuple[str, Resource | None]:
        """Return the base URL and bytes for a captured or embedded resource."""
        if data_type and ref[:5].lower() == "data:":
            return ref, _decode_data_uri(ref, data_type)
        url = self.resolve(ref)
        resource = self._find(url)
        if resource is not None:
            return url, resource
        # Keep a literal Content-Location as the base for other literal keys.
        literal = _literal_url(self.base_url, ref)
        return literal, self._find(literal) if literal != url else None

    def _find(self, url: str) -> Resource | None:
        resource = self.resources.get(url)
        if resource is None and "#" in url:
            # Fragments select part of a resource; requests usually omit them.
            resource = self.resources.get(url.partition("#")[0])
        return resource

    def css_url(self, ref: str) -> str:
        return ref if ref.startswith("#") else self.src(ref)

    def src(self, ref: str) -> str:
        """Embed a captured resource, or return an empty URL if missing."""
        if ref[:5].lower() == "data:":
            return ref
        url, resource = self.lookup(ref)
        if resource is None:
            return ""
        mime = resource.mime_type or _guess_mime_type(url)
        _, separator, fragment = url.partition("#")
        return data_uri(resource.data, mime) + separator + fragment


def _literal_url(base: str | None, ref: str) -> str:
    try:
        return urljoin(base, ref)
    except ValueError:
        return ref


def _decode_data_uri(href: str, media_type: str) -> Resource | None:
    """Stylesheets can themselves contain references."""
    header, separator, payload = href[5:].partition(",")
    if not separator or header.partition(";")[0].lower() != media_type:
        return None
    data = unquote_to_bytes(payload.partition("#")[0])
    if header.lower().endswith(";base64"):
        # Browsers accept omitted padding and embedded ASCII whitespace.
        data = b"".join(data.split())
        try:
            data = base64.b64decode(data + b"=" * (-len(data) % 4), validate=True)
        except ValueError:
            return None
        header = header[: -len(";base64")]
    return Resource(data, header)


def data_uri(data: bytes, mime_type: str) -> str:
    # MIME headers are untrusted. Do not copy parameters or delimiters into
    # the URL, especially when it will be inserted into CSS or a srcset.
    mime_type = mime_type.partition(";")[0].strip()
    if not re.fullmatch(r"[\w.+-]+/[\w.+-]+", mime_type, re.ASCII):
        mime_type = "application/octet-stream"
    payload = base64.b64encode(data).decode("ascii")
    return f"data:{mime_type};base64,{payload}"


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
