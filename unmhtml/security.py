"""Sanitize HTML after resource embedding."""

from __future__ import annotations

import re
from html import escape

import nh3
from selectolax.lexbor import LexborHTMLParser, LexborNode

_DOCTYPE = re.compile(r"^\s*<!DOCTYPE\s+html(?:\s+[^<>]*)?>", re.IGNORECASE)
_PREFIXES = {"data-", "aria-"}


def clean(tree: LexborHTMLParser, definitions: str) -> str:
    """nh3 cleans fragments. Keep head and body separate and rebuild their shell."""
    doctype = _DOCTYPE.match(tree.raw_html.decode())
    prefix = doctype.group(0) + "\n" if doctype else ""
    head = _CLEANER.clean(tree.head.inner_html)
    body = _CLEANER.clean((tree.body.inner_html if tree.body else "") + definitions)
    return (
        f"{prefix}<html{_attributes(tree.root)}>"
        f'<head{_attributes(tree.head)}><meta charset="utf-8">{head}</head>'
        f"<body{_attributes(tree.body)}>{body}</body></html>"
    )


def _attributes(node: LexborNode | None) -> str:
    """Only global attributes belong on the shell. Styles are already rewritten."""
    if node is None:
        return ""
    return "".join(
        f' {name}="{escape(value or "", quote=True)}"'
        for name, value in node.attributes.items()
        if name in _ATTRIBUTE_OVERRIDES["*"]
        or (name.startswith(tuple(_PREFIXES)) and re.fullmatch(r"[\w.:-]+", name))
    )


def _build_attributes() -> dict[str, set[str]]:
    # Copy the flat sets so neither our extensions nor the caller can mutate
    # nh3's defaults.
    attributes = {tag: set(allowed) for tag, allowed in nh3.ALLOWED_ATTRIBUTES.items()}
    for tag, extra in _ATTRIBUTE_ADDITIONS.items():
        attributes[tag].update(extra)
    for tag, allowed in _ATTRIBUTE_OVERRIDES.items():
        attributes[tag] = set(allowed)
    for tag in ("select", "option", "optgroup"):
        attributes[tag] = set(_LIST_ATTRIBUTES)
    for tag in ("audio", "video", "source", "track"):
        attributes[tag] = set(_MEDIA_ATTRIBUTES)
    for tag in SVG_TAGS:
        attributes[tag] = set(SVG_ATTRIBUTES)

    return attributes


# Characters browsers strip from URLs: tab/newline/carriage-return anywhere.
_URL_CONTROLS = re.compile(r"[\t\n\r]")
# Single-URL attributes. The embedding pass checks srcset candidates individually.
_URL_ATTRIBUTES = frozenset({"href", "xlink:href", "src", "data", "poster", "action"})
# data: URIs that may reference a document rather than passive media
_SVG_HOST_TAGS = frozenset({"iframe", "embed", "object"})


def _filter_attribute(tag: str, attr: str, value: str) -> str | None:
    # nh3's scheme filter has no data: URI media-type policy.
    if attr in _URL_ATTRIBUTES:
        url = _URL_CONTROLS.sub("", value).strip()
        if url[:5].lower() == "data:" and not data_uri_allowed(tag, url):
            return None
    return value


def data_uri_allowed(tag: str, url: str) -> bool:
    header = url.partition(":")[2].partition(",")[0]
    media_type = header.partition(";")[0].strip().lower()
    if not media_type or media_type in {
        "text/plain",
        "text/css",
        "application/font-woff",
    }:
        return True
    if media_type.startswith(("image/", "font/", "audio/", "video/")):
        return media_type != "image/svg+xml" or tag not in _SVG_HOST_TAGS
    return False


def _names(words: str) -> frozenset[str]:
    """Define an immutable allowlist from whitespace-separated names."""
    return frozenset(words.split())


# Tags nh3 does not allow by default that archived pages need.
_CONTENT_TAGS = _names(
    """
    main section search menu
    style template dialog
    picture source audio video track canvas
    iframe embed object param
    form input button select option optgroup textarea label fieldset legend
    output meter progress datalist
    """
)

# Keep the SVG names as parsed by html5ever: nh3 matches case exactly.
SVG_TAGS = _names(
    """
    svg g defs symbol use switch foreignObject
    path rect circle ellipse line polyline polygon image
    text tspan textPath
    marker pattern clipPath mask linearGradient radialGradient stop
    animate animateMotion animateTransform set

    filter feBlend feColorMatrix feComponentTransfer feComposite
    feConvolveMatrix feDiffuseLighting feDisplacementMap feDistantLight
    feDropShadow feFlood feFuncA feFuncB feFuncG feFuncR feGaussianBlur
    feImage feMerge feMergeNode feMorphology feOffset fePointLight
    feSpecularLighting feSpotLight feTile feTurbulence
    """
)

_MATHML_TAGS = _names(
    """
    math mi mn mo ms mtext
    mrow mfrac msqrt mroot mstyle merror mpadded mphantom mfenced menclose
    msub msup msubsup munder mover munderover mmultiscripts
    mtable mtr mtd mspace maction
    semantics annotation annotation-xml
    """
)

_ARCHIVE_TAGS = _CONTENT_TAGS | SVG_TAGS | _MATHML_TAGS

# Additions extend nh3's defaults; overrides supply the entire per-tag set.
_ATTRIBUTE_ADDITIONS = {
    "img": _names("srcset sizes loading decoding"),
    "a": _names("target name"),
}
_ATTRIBUTE_OVERRIDES = {
    "*": _names("style class id title lang dir hidden role tabindex"),
    "style": _names("type media"),
    # Form controls
    "form": _names("name"),
    "input": _names(
        """
        type name value checked disabled placeholder readonly required
        size maxlength min max step list accept
        """
    ),
    "button": _names("type name value disabled"),
    "textarea": _names(
        "name rows cols placeholder disabled readonly required maxlength"
    ),
    # Embedded documents
    "iframe": _names(
        "src width height allow allowfullscreen loading referrerpolicy title"
    ),
    "object": _names("data width height type name"),
    "embed": _names("src width height type"),
    "param": _names("name value"),
    "math": _names("display xmlns alttext"),
}

# Attributes shared by related tags.
_LIST_ATTRIBUTES = _names("name disabled multiple size value selected label")
_MEDIA_ATTRIBUTES = _names(
    """
    controls preload muted loop playsinline poster
    src srcset sizes type media width height crossorigin
    """
)
# SVG attributes also need the exact casing emitted by html5ever.
SVG_ATTRIBUTES = _names(
    """
    viewBox preserveAspectRatio
    d r cx cy rx ry x y x1 x2 y1 y2 width height points transform
    markerWidth markerHeight markerUnits refX refY orient marker-start marker-mid marker-end
    textLength lengthAdjust dx dy rotate text-anchor font-family font-size font-weight

    fill fill-opacity fill-rule stroke stroke-width stroke-opacity
    stroke-linecap stroke-linejoin stroke-dasharray stroke-dashoffset stroke-miterlimit
    opacity color
    clip-path clip-rule clipPathUnits mask maskUnits maskContentUnits
    filter filterUnits primitiveUnits
    gradientTransform gradientUnits spreadMethod stop-color stop-opacity offset fx fy
    patternUnits patternContentUnits patternTransform

    version xmlns xmlns:xlink href xlink:href target style class id
    """
)

_CLEANER = nh3.Cleaner(
    tags=nh3.ALLOWED_TAGS | _ARCHIVE_TAGS,
    # The Rust default includes "style", which conflicts with allowing it above.
    clean_content_tags={"noscript", "title", "script"},
    attributes=_build_attributes(),
    attribute_filter=_filter_attribute,
    url_schemes=nh3.ALLOWED_URL_SCHEMES | {"data"},
    generic_attribute_prefixes=_PREFIXES,
)
