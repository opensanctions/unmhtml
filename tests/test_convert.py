"""Tests for to_standalone_html."""

import pytest

from unmhtml import Document, Resource, load_mhtml, to_standalone_html

from .conftest import METADATA, page

BASE_URL = "https://example.com/page.html"

IMAGE = Resource(b"image")
PNG_DATA_URI = "data:image/png;base64,aW1hZ2U="


def test_simple_mhtml(simple_mhtml):
    result = to_standalone_html(load_mhtml(simple_mhtml))

    assert "<!DOCTYPE html>" in result
    assert "<h1>Hello World</h1>" in result
    assert 'alt="Test Image"' in result

    assert '<link rel="stylesheet"' not in result
    assert '<style type="text/css">' in result
    assert "font-family: Arial, sans-serif" in result
    assert "color: #333" in result

    assert 'src="data:image/png;base64,' in result
    assert 'src="image.png"' not in result

    assert "https://example.com/style.css" not in result
    assert "https://example.com/image.png" not in result


class TestDocumentEmbedding:
    def test_absolute_references_without_base_url(self):
        document = Document(
            html='<img src="https://example.com/image.png">',
            resources={"https://example.com/image.png": IMAGE},
        )
        result = to_standalone_html(document)

        assert f'src="{PNG_DATA_URI}"' in result

    @pytest.mark.parametrize("mime", ["image/webp", "application/octet-stream"])
    def test_captured_mime_type_wins_over_url_extension(self, mime):
        document = Document(
            '<img src="photo.png" srcset="photo.png 2x">',
            {"photo.png": Resource(IMAGE.data, mime)},
        )
        uri = f"data:{mime};base64,aW1hZ2U="
        assert to_standalone_html(document) == page(
            f'<img src="{uri}" srcset="{uri} 2x">'
        )

    def test_empty_stylesheet_is_inlined_not_dropped(self):
        document = Document(
            html='<link rel="stylesheet" href="empty.css">',
            resources={"https://example.com/empty.css": Resource(b"", "text/css")},
            base_url=BASE_URL,
        )
        assert to_standalone_html(document) == page(
            head='<style type="text/css">\n\n</style>'
        )

    def test_stylesheet_references_resolve_against_stylesheet_url(self):
        css = 'body { background: url("bg.png"); font: url("body.woff"); }'
        document = Document(
            html='<link rel="stylesheet" href="assets/theme.css">',
            resources={
                "https://example.com/assets/theme.css": Resource(
                    css.encode(), "text/css"
                ),
                "https://example.com/assets/bg.png": IMAGE,
                "https://example.com/assets/body.woff": Resource(b"wOFF", "font/woff"),
            },
            base_url=BASE_URL,
        )
        result = to_standalone_html(document)

        assert f"url({PNG_DATA_URI})" in result
        assert "url(data:font/woff;base64,d09GRg==)" in result
        assert 'url("bg.png")' not in result

    @pytest.mark.parametrize(
        "ref", ["pattern.png", "/pattern.png", "https://example.com/pattern.png"]
    )
    def test_stylesheet_and_inline_urls_resolve_against_the_page(self, ref):
        html = f'<style>p {{background:url({ref})}}</style><p style="background:url({ref})">Hi</p>'
        resources = {"https://example.com/pattern.png": IMAGE}
        result = to_standalone_html(Document(html, resources, BASE_URL))
        assert result.count(f"url({PNG_DATA_URI})") == 2

    def test_existing_data_uris_preserved(self):
        html = '<img src="data:image/gif;base64,R0lGOD">'
        result = to_standalone_html(Document(html=html))

        assert 'src="data:image/gif;base64,R0lGOD"' in result

    def test_missing_resources_lose_the_reference_not_the_element(self):
        html = (
            '<link rel="stylesheet" href="missing.css">'
            '<img src="missing.png" alt="x" srcset="missing.png 1x, other.png 2x">'
            '<video poster="missing.jpg" controls></video>'
        )
        assert to_standalone_html(Document(html, base_url=BASE_URL)) == page(
            '<img alt="x"><video controls></video>'
        )

    @pytest.mark.parametrize("rel", ["preload", "icon", "not-stylesheet"])
    def test_only_stylesheet_links_are_embedded(self, rel):
        html = f'<link rel="{rel}" href="site.css">'
        document = Document(html, {"site.css": Resource(b"p{color:red}")})
        assert to_standalone_html(document) == page()

    def test_multiple_stylesheets_inlined_in_order(self):
        html = (
            '<link rel="stylesheet" href="first.css">'
            '<link rel="stylesheet" href="second.css">'
        )
        resources = {
            "first.css": Resource(b"p{color:red}"),
            "second.css": Resource(b"p{color:blue}"),
        }
        result = to_standalone_html(Document(html, resources))
        assert result.index("color:red") < result.index("color:blue")


class TestDocumentTransforms:
    def test_replace_page_directives_but_keep_title_and_viewport(self):
        metadata = '<title>Captured page</title><meta name="viewport" content="width=device-width">'
        styles = "<style>p{color:green}</style>"
        html = (
            f'{metadata}<base href="https://other.example/">'
            '<meta http-equiv="Refresh" content="0;url=/next">'
            '<meta http-equiv="Content-Security-Policy" content="default-src *">'
            f"{styles}<p>Text</p>"
        )
        assert to_standalone_html(Document(html)) == page(
            "<p>Text</p>", head=metadata + styles
        )

    def test_keep_rendered_content_without_scripts_or_handlers(self):
        html = (
            '<script src="app.js"></script><noscript>Fallback</noscript>'
            '<my-widget onclick="run()" data-x="1"><!--comment--><b>Text</b></my-widget>'
            '<svg><script>run()</script><path d="M0 0"/></svg>'
        )
        document = Document(html, {"app.js": Resource(b"run()", "text/javascript")})
        assert to_standalone_html(document) == page(
            '<my-widget data-x="1"><!--comment--><b>Text</b></my-widget>'
            '<svg><path d="M0 0"></path></svg>'
        )

    def test_form_and_media_attributes_survive(self):
        html = (
            '<form action="/find" method="post"><input name="q" autofocus>'
            '<button formaction="/go">Go</button></form><video autoplay></video>'
        )
        assert to_standalone_html(Document(html)) == page(html)

    def test_remove_nested_document_sources_but_keep_fallback_content(self):
        html = (
            '<iframe width="200" src="page.html" srcdoc="nested">fallback</iframe>'
            '<object data="page.html"><p>Fallback</p></object>'
            '<embed src="data:image/svg+xml,<svg/>">'
        )
        document = Document(
            html, {"page.html": Resource(b"<p>nested</p>", "text/html")}
        )
        assert to_standalone_html(document) == page(
            '<iframe width="200">fallback</iframe><object><p>Fallback</p></object><embed>'
        )

    def test_resolve_relative_links_without_filtering_schemes_or_replacing_rel(self):
        links = (
            '<a href="#here">Jump</a><a href="custom:open">Open</a>'
            '<a href="javascript:run()">Run</a><a href="data:text/plain,hi">Hi</a>'
        )
        html = '<a href="next" rel="next">Next</a>' + links
        assert to_standalone_html(Document(html, base_url=BASE_URL)) == page(
            '<a href="https://example.com/next" rel="next">Next</a>' + links
        )


class TestResourceUrls:
    @pytest.mark.parametrize(
        "reference, key",
        [
            ("café 1.png", "https://example.com/caf%C3%A9%201.png"),
            ("//CDN.example:443/a/../logo.png", "https://cdn.example/logo.png"),
            ("flower bed.png", "https://example.com/flower bed.png"),
            ("cid:logo@example.test", "cid:logo@example.test"),
        ],
    )
    def test_captured_request_and_literal_keys(self, reference, key):
        document = Document(
            f'<img src="{reference}">',
            {key: Resource(IMAGE.data, "image/png")},
            BASE_URL,
        )
        assert to_standalone_html(document) == page(f'<img src="{PNG_DATA_URI}">')

    def test_relative_resource_keys_without_absolute_base(self):
        document = Document(
            '<link rel="stylesheet" href="assets/site.css">',
            {
                "assets/site.css": Resource(b"p{background:url(image.png)}"),
                "assets/image.png": IMAGE,
            },
        )
        assert f"url({PNG_DATA_URI})" in to_standalone_html(document)

    def test_invalid_url_does_not_discard_neighboring_content(self):
        result = to_standalone_html(
            Document('<img src="https://["><p>Text</p>', base_url=BASE_URL)
        )
        assert result == page("<img><p>Text</p>")


def test_document_attributes_and_head_styles_survive_conversion():
    html = """<!doctype html><html class="js" lang="nl" onload="bad()"><head id="top">
    <meta charset="windows-1252"><style>html.js body.dark {color:white}</style></head>
    <body data-color="blue" dir="rtl" class="dark" onclick="bad()" style="background:url(pic.png)"><p>hé</p></body></html>"""
    result = to_standalone_html(Document(html, {"pic.png": Resource(b"x")}))
    assert result.startswith(
        f'<!DOCTYPE html><html class="js" lang="nl"><head id="top">{METADATA}'
    )
    assert "<style>html.js body.dark {color:white}</style></head>" in result
    assert (
        '<body data-color="blue" dir="rtl" class="dark" style="background:url(data:image/png;base64,eA==);">'
        in result
    )
    assert result.endswith("<p>hé</p></body></html>")
    assert result.count("charset=") == 1
    assert "bad()" not in result


@pytest.mark.parametrize("tag", ["pre", "textarea", "listing"])
def test_initial_blank_lines_are_not_lost_to_reparsing(tag):
    html = f"<{tag}>\n\n\nfirst line</{tag}>"
    assert to_standalone_html(Document(html)) == page(html)


def test_structural_elements_preserve_layout_and_css_selectors():
    body = (
        '<main id="content"><section class="lead"><h1>Title</h1></section>'
        "<search><input></search><menu><li>Tools</li></menu></main>"
    )
    assert to_standalone_html(Document(body)) == page(body)
