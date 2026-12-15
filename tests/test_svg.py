"""SVG element references, as distinct from embedded images."""

import base64

import pytest
from selectolax.lexbor import LexborHTMLParser

from unmhtml import Document, Resource, to_standalone_html

PAGE = "https://example.org/page"
SPRITE = "https://example.org/art/icons.svg"


def convert(html, svg, extra=None):
    resources = {SPRITE: Resource(svg, "image/svg+xml"), **(extra or {})}
    return to_standalone_html(Document(html, resources, PAGE))


def test_shared_symbols_are_local_and_only_requested_graphics_are_imported():
    svg = b"""<svg xmlns="http://www.w3.org/2000/svg">
        <symbol id="star" viewBox="0 0 10 10"><path d="M0 0L10 10"/></symbol>
        <symbol id="unused"><text>Not requested</text></symbol></svg>"""
    result = convert(
        """<svg><use href="art/icons.svg#star"/>
        <use xlink:href="/art/icons.svg#star"/>
        <use xlink:href="/art/icons.svg#unused" href="art/icons.svg#star"/></svg>""",
        svg,
    )
    tree = LexborHTMLParser(result)
    (symbol,) = tree.css("defs symbol")
    assert symbol.attributes["viewBox"] == "0 0 10 10"
    assert result.count(f'="#{symbol.id}"') == 3
    assert "Not requested" not in result
    assert "icons.svg" not in result and "data:" not in result


def test_local_references_and_ids_in_other_documents_do_not_collide():
    svg = b'<svg><symbol id="icon"><circle r="3"/></symbol></svg>'
    result = convert(
        """<svg id="unmhtml-1"><symbol id="icon"></symbol>
        <use href="#icon"/><use href="https://example.org/page#icon"/>
        <use href="art/icons.svg#icon"/><use href="two.svg#icon"/></svg>""",
        svg,
        {"https://example.org/two.svg": Resource(svg)},
    )
    tree = LexborHTMLParser(result)
    ids = [node.id for node in tree.css("[id]")]
    assert len(ids) == len(set(ids)) == 4
    refs = [node.attrs["href"] for node in tree.css("use")]
    assert refs[:2] == ["#icon", "#icon"]
    assert set(refs[2:]) == {"#" + node.id for node in tree.css("defs symbol")}


def test_dependencies_include_nested_uses_paint_servers_and_relative_images():
    svg = b"""<svg xmlns:xlink="http://www.w3.org/1999/xlink">
        <symbol id="icon"><use xlink:href="#shape"/><image href="tile.png"/></symbol>
        <g id="shape" style="fill:url(#paint)" clip-path="url(#clip)"><path/></g>
        <linearGradient id="paint"/><clipPath id="clip"><circle r="3"/></clipPath>
        </svg>"""
    result = convert(
        '<svg><use href="art/icons.svg#icon"/></svg>',
        svg,
        {"https://example.org/art/tile.png": Resource(b"x", "image/png")},
    )
    tree = LexborHTMLParser(result)
    assert tree.css_first("symbol use").attrs["href"] == "#" + tree.css_first("g").id
    assert f"fill:url(#{tree.css_first('linearGradient').id})" in result
    assert f'clip-path="url(#{tree.css_first("clipPath").id})"' in result
    assert 'href="data:image/png;base64,eA=="' in result


def test_overlapping_and_cyclic_references_emit_each_element_once():
    svg = b"""<svg><g id="outer"><g id="inner"><use href="#outer"/></g></g></svg>"""
    result = convert(
        '<svg><use href="art/icons.svg#outer"/><use href="art/icons.svg#inner"/></svg>',
        svg,
    )
    assert result.count("<g id=") == 2
    assert result.count("<use ") == 3


def test_inline_data_and_whole_svg_references_use_the_same_importer():
    svg = b'<svg><circle id="dot" r="1"/></svg>'
    uri = "data:image/svg+xml;base64," + base64.b64encode(svg).decode()
    result = convert(
        f'<svg><use href="{uri}#dot"/><use href="art/icons.svg"/></svg><img src="art/icons.svg">',
        svg,
    )
    assert result.count("<circle ") == 2
    assert result.count('<use href="#') == 2
    assert result.count(uri) == 1
    assert f'<img src="{uri}">' in result


def test_imported_graphics_are_passive_and_document_styles_do_not_leak():
    svg = b"""<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">
    <svg><symbol id="icon" onload="bad()"><style>body{display:none}</style>
    <script>bad()</script><foreignObject>bad()</foreignObject><set attributeName="href" to="bad()"/>
    <path d="M0 0" style="fill:url(https://missing.example/paint)"/>
    <image href="https://missing.example/img"/></symbol></svg>"""
    result = convert('<svg><use href="art/icons.svg#icon"/></svg>', svg)
    assert 'd="M0 0"' in result
    for text in (
        "bad()",
        "onload",
        "display:none",
        "missing.example",
        "<script",
        "<set ",
    ):
        assert text not in result


@pytest.mark.parametrize(
    "svg",
    [
        b"<bad",
        b"<html/>",
        b"<svg/>",
        b'<!DOCTYPE svg [<!ENTITY x "not allowed">]><svg><symbol id="icon">&x;</symbol></svg>',
    ],
)
def test_missing_or_unusable_targets_do_not_lose_the_page(svg):
    result = convert('<svg><use href="art/icons.svg#icon"/></svg><p>Keep this</p>', svg)
    assert "<p>Keep this</p>" in result
    assert "<defs>" not in result and "data:" not in result
