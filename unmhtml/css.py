"""Embed references in CSS, before stylesheets enter HTML or data URIs."""

from __future__ import annotations

import base64
from dataclasses import replace
from email.message import Message
from urllib.parse import unquote_to_bytes

import tinycss2
from tinycss2.ast import Comment, Node, URLToken, WhitespaceToken
from tinycss2.serializer import serialize_url

from .document import Resource
from .resources import Resolver, data_uri

_STRING_URL_FUNCTIONS = {"image-set", "-webkit-image-set", "image"}


def inline(text: str, resolver: Resolver) -> str:
    """A style attribute is a list of declarations, not a stylesheet."""
    declarations = []
    for node in tinycss2.parse_blocks_contents(text):
        if node.type == "declaration":
            if any(token.type == "error" for token in node.value):
                continue
            _rewrite(node.value, resolver)
        elif node.type not in ("whitespace", "comment"):
            continue
        declarations.append(node)
    return tinycss2.serialize(declarations)


def presentation_value(text: str, resolver: Resolver) -> str:
    """SVG presentation attributes contain just the value of a CSS property."""
    tokens = tinycss2.parse_component_value_list(text)
    _rewrite(tokens, resolver)
    return tinycss2.serialize(tokens)


def linked_stylesheet(
    href: str | None, resolver: Resolver, imports: frozenset[str] = frozenset()
) -> str | None:
    """Resolve a stylesheet and break cycles on the current import path."""
    if not href:
        return None
    if href[:5].lower() == "data:":
        url, resource = href, _data_stylesheet(href)
    else:
        url, resource = resolver.lookup(href)
    if resource is None or url in imports:
        return None
    # Chromium stores <style> blocks as cid: parts. Their relative references
    # still belong to the document, not to the opaque content ID.
    if not url.startswith("cid:"):
        resolver = replace(resolver, base_url=url)
    return stylesheet(resource, resolver, imports | {url})


def _data_stylesheet(href: str) -> Resource | None:
    header, separator, payload = href[5:].partition(",")
    if not separator or header.partition(";")[0].lower() != "text/css":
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


def stylesheet(
    text: str | Resource, resolver: Resolver, imports: frozenset[str] = frozenset()
) -> str:
    if isinstance(text, Resource):
        headers = Message()
        headers["Content-Type"] = text.mime_type or "text/css"
        rules, _ = tinycss2.parse_stylesheet_bytes(
            text.data, protocol_encoding=headers.get_content_charset()
        )
    else:
        rules = tinycss2.parse_stylesheet(text)

    output = []
    for rule in rules:
        if rule.type == "error":
            continue
        if rule.type == "at-rule":
            if rule.lower_at_keyword == "charset":
                # Already decoded; any embedded sheets are re-encoded as UTF-8.
                continue
            if rule.lower_at_keyword == "import":
                target = _first(rule.prelude)
                sheet = linked_stylesheet(_reference(target), resolver, imports)
                if sheet is None:
                    continue
                # Replace only the target, preserving layers and media queries.
                # Blink's speculative preload scanner can mistake a partial
                # data URI at a chunk boundary for a relative URL. A CSS
                # comment adjacent to the keyword keeps it out of that scanner.
                rule.prelude[: rule.prelude.index(target) + 1] = [
                    Comment(0, 0, ""),
                    WhitespaceToken(0, 0, " "),
                    _url_token(target, data_uri(sheet.encode(), "text/css")),
                ]
            elif rule.lower_at_keyword != "namespace":
                # Namespace URLs are identifiers, not resources.
                _rewrite(rule.prelude, resolver)
        if rule.type in ("at-rule", "qualified-rule") and rule.content is not None:
            _rewrite(rule.content, resolver)
        output.append(rule)

    # HTML parses <style> as raw text, even inside CSS strings and comments.
    return tinycss2.serialize(output).replace("</", r"\3C /")


def _first(tokens: list[Node]) -> Node | None:
    return next((t for t in tokens if t.type not in ("whitespace", "comment")), None)


def _reference(token: Node | None) -> str | None:
    """CSS tokenizes url(x) as a URL and url('x') as a function."""
    if token is None:
        return None
    if token.type in ("url", "string"):
        return token.value
    if token.type == "function" and token.lower_name in ("url", "src"):
        arg = _first(token.arguments)
        if arg is not None and arg.type == "string":
            return arg.value
    return None


def _url_token(token: Node, uri: str) -> URLToken:
    representation = f"url({serialize_url(uri)})" if uri else 'url("")'
    return URLToken(token.source_line, token.source_column, uri, representation)


def _rewrite(
    tokens: list[Node], resolver: Resolver, *, string_urls: bool = False
) -> None:
    for index, token in enumerate(tokens):
        if token.type in ("{} block", "() block", "[] block"):
            _rewrite(token.content, resolver)
        elif token.type == "function" and token.lower_name not in ("url", "src"):
            # Strings directly in image-set() are image references. Strings in
            # nested type() hints, generated content, etc. are ordinary text.
            _rewrite(
                token.arguments,
                resolver,
                string_urls=token.lower_name in _STRING_URL_FUNCTIONS,
            )
        elif token.type in ("url", "function") or (
            string_urls and token.type == "string"
        ):
            ref = _reference(token)
            if ref and ref.startswith("#"):
                continue
            uri = resolver.src(ref) if ref else ""
            if not uri or uri != ref:
                tokens[index] = _url_token(token, uri)
