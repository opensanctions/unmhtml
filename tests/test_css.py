"""CSS references in both captured HTML and archived stylesheets."""

import base64
import re
from html import unescape

from unmhtml import Document, Resource, load_mhtml, to_standalone_html

from .conftest import page

PAGE = "https://example.com/garden/page"
IMAGE = Resource(b"image", "image/png")
URI = "data:image/png;base64,aW1hZ2U="


def test_css_examples_are_text_not_references():
    html = (
        '<code>background: url(icon.png); @import "theme.css";</code>'
        '<p title="url(icon.png)">url(icon.png)</p>'
        '<style>/* url(icon.png) */ p::after { content: "url(icon.png)" }</style>'
    )
    result = to_standalone_html(
        Document(html, {"https://example.com/garden/icon.png": IMAGE}, PAGE)
    )
    assert result == page(html)


def test_import_keeps_modifiers_and_resolves_against_imported_sheet():
    html = '<link rel="stylesheet" media="screen" href="/assets/site.css">'
    resources = {
        "https://example.com/assets/site.css": Resource(
            b'@import "theme/colors" layer(colors) (min-width: 20em);'
        ),
        "https://example.com/assets/theme/colors": Resource(
            b'h1 {background: url("flower bed.png")} '
        ),
        "https://example.com/assets/theme/flower%20bed.png": IMAGE,
    }
    result = to_standalone_html(Document(html, resources, PAGE))
    assert '<style type="text/css" media="screen">' in result
    match = re.search(r"@import/\*\*/ url\(data:text/css;base64,([^)]+)\)", result)
    assert match
    assert f"url({URI})" in base64.b64decode(match[1]).decode()
    assert ") layer(colors) (min-width: 20em);" in result


def test_nested_image_set_rewrites_images_but_not_type_hints():
    html = r"""<style>@media screen {
      p { background: image-set("flower bed.png" type("image/png") 1x,
                                 url(flower\ bed.png) 2x,
                                 "missing.png" 3x); }
    }</style>"""
    result = to_standalone_html(
        Document(html, {"https://example.com/garden/flower%20bed.png": IMAGE}, PAGE)
    )
    assert result.count(URI) == 2
    assert 'type("image/png") 1x' in result
    assert "missing.png" not in result


def test_inline_css_handles_entities_and_css_escapes():
    html = r'<p style="background:u\72l(&quot;flower (1).png&quot;); color:red">Hi</p>'
    result = to_standalone_html(
        Document(html, {"https://example.com/garden/flower%20(1).png": IMAGE}, PAGE)
    )
    assert f"background:url({URI}); color:red" in result


def test_svg_references_keep_fragments_and_embed_external_paint_servers():
    html = '<svg><rect fill="url(#local)" stroke="url(icons.svg#star)" filter="url(missing.svg)"/></svg>'
    resources = {"https://example.com/garden/icons.svg": Resource(b"<svg/>")}
    result = unescape(to_standalone_html(Document(html, resources, PAGE)))
    assert "url(#local)" in result
    assert "url(data:image/svg+xml;base64,PHN2Zy8+#star)" in result
    assert "missing.svg" not in result


def test_chromium_cid_style_block_resolves_relative_to_page(simple_mhtml):
    capture = simple_mhtml.replace(
        "https://example.com/style.css", "cid:css-1@mhtml.blink"
    )
    capture = capture.replace('href="style.css"', 'href="cid:css-1@mhtml.blink"')
    capture = capture.replace("color: #333", "background: url(image.png)")
    result = to_standalone_html(load_mhtml(capture))
    assert "background: url(data:image/png;base64," in result


def test_literal_stylesheet_path_remains_a_base_for_literal_resource_keys():
    html = '<link rel="stylesheet" href="/theme files/site.css">'
    resources = {
        "https://example.com/theme files/site.css": Resource(
            b'p{background:url("my icons.svg#star")}'
        ),
        "https://example.com/theme files/my icons.svg": Resource(b"<svg/>"),
    }
    result = to_standalone_html(Document(html, resources, PAGE))
    assert "url(data:image/svg+xml;base64,PHN2Zy8+#star)" in result


def test_data_stylesheet_honors_charset_and_optional_base64_padding():
    payload = (
        base64.b64encode('p::after {content:"café"}'.encode("cp1252"))
        .decode()
        .rstrip("=")
    )
    html = f'<link rel="stylesheet" href="data:text/css;charset=windows-1252;base64,{payload}">'
    result = to_standalone_html(Document(html))
    assert 'content:"café"' in result


def test_bad_url_does_not_make_an_invalid_declaration_valid():
    styles = "background:blue; background:url(leaf image.png) red"
    result = to_standalone_html(
        Document(f'<style>p{{{styles}}}</style><p style="{styles}">Test</p>')
    )
    assert result.count("background:blue") == 2
    assert "background: red" not in result


def test_svg_style_comments_do_not_leave_an_unrewritten_import():
    html = "<svg><style>/* styles */<!-- generated -->@import url(https://example.org/chart.css);</style></svg>"
    result = to_standalone_html(Document(html))
    assert "example.org" not in result and "@import" not in result


def test_import_without_whitespace_remains_a_valid_import():
    import tinycss2

    html = (
        '<style>@import"theme.css" layer(colors) supports(display:grid) screen;</style>'
    )
    result = to_standalone_html(
        Document(html, {"theme.css": Resource(b"p{color:red}")})
    )
    text = result.split("<style>")[1].split("</style>")[0]
    (rule,) = tinycss2.parse_stylesheet(text)
    assert rule.lower_at_keyword == "import"
    assert text.startswith("@import/**/ url(data:text/css;base64,")
    assert text.endswith(" layer(colors) supports(display:grid) screen;")


def test_unavailable_urls_are_emptied_without_losing_other_styles():
    html = (
        r'<style>@\69mport "missing.css";p{background:url(//example.org/p.png);fill:url(#paint)}</style>'
        '<p style="background:url(missing.png);color:red">Text</p>'
    )
    result = unescape(to_standalone_html(Document(html, base_url=PAGE)))
    assert result.count('url("")') == 2
    assert "fill:url(#paint)" in result and "color:red" in result
    assert "missing.css" not in result


def test_existing_data_import_is_rewritten_before_embedding():
    sheet = b'@import "missing.css";p{background:url(missing.png);color:red}'
    encoded = base64.b64encode(sheet).decode()
    html = f'<style>@import "data:text/css;base64,{encoded}";</style>'
    result = to_standalone_html(Document(html))
    match = re.search(r"data:text/css;base64,([^)]+)", result)
    assert match
    assert base64.b64decode(match[1]) == b'p{background:url("");color:red}'


def test_import_cycle_omits_only_the_repeated_import():
    resources = {
        "a.css": Resource(b'@import "b.css";a{color:red}'),
        "b.css": Resource(b'@import "a.css";b{color:blue}'),
    }
    html = '<link rel="stylesheet" href="a.css">'
    result = to_standalone_html(Document(html, resources))
    assert "a{color:red}" in result
    assert base64.b64encode(b"b{color:blue}").decode() in result


def test_linked_sheet_cannot_close_the_style_element():
    sheet = Resource(b'p::before {content: "</style><p>not markup</p>"}')
    html = '<link rel="stylesheet" href="sheet.css"><p>Original</p>'
    result = to_standalone_html(Document(html, {"sheet.css": sheet}))
    assert result.count("</style>") == 1
    assert result.endswith("</style></head><body><p>Original</p></body></html>")


def test_mime_parameters_do_not_become_css():
    mime = "image/png;base64,x);background:url(//example.org/leak"
    html = "<style>p{background:url(image.png)}</style>"
    document = Document(html, {"image.png": Resource(IMAGE.data, mime)})
    assert to_standalone_html(document) == page(
        head=f"<style>p{{background:url({URI})}}</style>"
    )
