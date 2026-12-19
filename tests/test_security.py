"""Static document transformations through the public API."""

from unmhtml import Document, to_standalone_html

from .conftest import page


class TestJavascriptRemoved:
    def test_script_tags_and_content_removed(self):
        html = '<div><script type="text/javascript">alert("xss")</script><p>content</p></div>'
        result = to_standalone_html(Document(html=html))

        assert "<script" not in result
        assert "alert" not in result
        assert "<p>content</p>" in result

    def test_event_handlers_removed(self):
        html = '<div onclick="bad()" onmouseover="bad()" data-x="1" aria-label="l">text</div>'
        result = to_standalone_html(Document(html=html))

        assert result == page('<div data-x="1" aria-label="l">text</div>')

    def test_javascript_urls_lose_the_attribute(self):
        html = '<a href="javascript:void(0)">link</a><img src="javascript:alert()">'
        result = to_standalone_html(Document(html=html))

        assert result == page('<a rel="noopener noreferrer">link</a><img>')
        assert "javascript:" not in result

    def test_noscript_content_removed(self):
        html = "<div><noscript><img src='https://evil.com/track.png'></noscript>x</div>"
        result = to_standalone_html(Document(html=html))

        assert "<noscript" not in result
        assert "evil.com" not in result
        assert "<div>x</div>" in result

    def test_complex_document(self):
        html = """<!DOCTYPE html>
<html>
<head>
    <script src="https://evil.com/track.js"></script>
</head>
<body onload="track()">
    <h1>Title</h1>
    <a href="https://good.com">Good link</a>
</body>
</html>"""
        result = to_standalone_html(Document(html=html))

        assert "<script" not in result
        assert "onload" not in result
        assert "<h1>Title</h1>" in result
        assert 'href="https://good.com/"' in result
        assert "<!DOCTYPE html>" in result


class TestFormsDefused:
    def test_submission_attributes_stripped(self):
        html = (
            "<form action='/submit' method='post' accept-charset='utf-8'>"
            "<input type='text' name='q' required>"
            "<button type='submit' formaction='/go'>Go</button>"
            "</form>"
        )
        result = to_standalone_html(Document(html=html))

        assert "<form>" in result
        assert "<input" in result
        assert "<button" in result
        assert "action=" not in result
        assert "method" not in result
        assert "accept-charset" not in result
        assert "formaction" not in result
        assert 'name="q"' in result
        assert "Go" in result

    def test_controls_survive(self):
        html = (
            "<label for='q'>Q</label>"
            "<select name='s'><option value='1' selected>One</option></select>"
            "<textarea name='t' rows='3'>text</textarea>"
        )
        result = to_standalone_html(Document(html=html))

        assert "<label" in result
        assert "<select" in result
        assert "<option" in result
        assert "<textarea" in result
        assert "One" in result
        assert "text" in result


class TestHeadFurnitureRemoved:
    """Replace captured metadata rather than inheriting the page's policies."""

    def test_meta_refresh_removed(self):
        html = '<meta http-equiv="refresh" content="0;url=http://evil.com">'
        result = to_standalone_html(Document(html=html))

        assert result == page()

    def test_meta_set_cookie_removed(self):
        html = '<meta http-equiv="set-cookie" content="session=abc123">'
        result = to_standalone_html(Document(html=html))

        assert result == page()

    def test_dns_prefetch_meta_removed(self):
        html = '<meta name="dns-prefetch" content="evil.com">'
        result = to_standalone_html(Document(html=html))

        assert result == page()

    def test_viewport_and_charset_removed(self):
        html = (
            '<meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width">'
            "<p>content</p>"
        )
        result = to_standalone_html(Document(html=html))

        assert result == page("<p>content</p>")

    def test_title_removed_without_text_leak(self):
        html = "<html><head><title>T</title></head><body><p>x</p></body></html>"
        result = to_standalone_html(Document(html=html))

        assert result == page("<p>x</p>")


class TestSanitizeCss:
    def test_removes_non_data_urls(self):
        """Missing CSS resources are neutralized regardless of URL form."""
        html_with_css = """
        <style>
            body { background: url('http://evil.com/track.png'); }
            .test { list-style-image: url("data:image/png;base64,good"); }
            .icon { background-image: url('images/icon.png'); }
            .font { font-family: url('../fonts/myfont.woff'); }
            .abs { background: url('/static/bg.jpg'); }
            .protocol { background: url('//cdn.evil.com/img.png'); }
        </style>
        """
        cleaned = to_standalone_html(Document(html_with_css))
        assert "http://evil.com/track.png" not in cleaned
        assert "//cdn.evil.com/img.png" not in cleaned
        assert "/static/bg.jpg" not in cleaned
        assert "images/icon.png" not in cleaned
        assert "../fonts/myfont.woff" not in cleaned
        # Data URIs are preserved
        assert 'url("data:image/png;base64,good")' in cleaned

    def test_preserves_fragment_references(self):
        html = "<style>rect { fill: url(#gradient); }</style>"
        cleaned = to_standalone_html(Document(html))

        assert "url(#gradient)" in cleaned

    def test_removes_import_statements(self):
        html_with_imports = """
        <style>
            @import url("http://evil.com/malicious.css");
            @import "local-evil.css";
            body { color: red; }
        </style>
        """
        cleaned = to_standalone_html(Document(html_with_imports))
        assert "@import" not in cleaned
        assert "http://evil.com/malicious.css" not in cleaned
        assert "local-evil.css" not in cleaned
        assert "color: red" in cleaned

    def test_embedded_data_imports_preserved(self):
        """Embedded imports are self-contained; only external ones go."""
        html_with_imports = """
        <style>
            @import url("data:text/css;base64,e2NvbG9yOnJlZH0=");
            @import "data:text/css;base64,e2NvbG9yOmJsdWV9";
            body { color: red; }
        </style>
        """
        cleaned = to_standalone_html(Document(html_with_imports))
        assert cleaned.count("@import") == 2
        assert "color: red" in cleaned

    def test_inline_styles(self):
        html = """<div style="background: url('http://evil.com/x.png'); color: red">text</div>
<div style="background: url('data:image/png;base64,good')">ok</div>"""
        cleaned = to_standalone_html(Document(html))

        assert "evil.com" not in cleaned
        assert "color: red" in cleaned
        assert "data:image/png;base64,good" in cleaned


def test_policy_replaces_page_policy_before_embedded_styles():
    html = (
        '<meta http-equiv="Content-Security-Policy" content="default-src *">'
        "<style>p{color:green}</style><p>Text</p>"
    )
    assert to_standalone_html(Document(html)) == page(
        "<p>Text</p>", head="<style>p{color:green}</style>"
    )


def test_nested_documents_are_inert_and_anchors_cannot_ping():
    html = (
        '<iframe width="200" src="page.html" srcdoc="nested">fallback</iframe>'
        '<a href="#here" ping="https://example.org" attributionsrc="/log">Jump</a>'
    )
    assert to_standalone_html(Document(html)) == page(
        '<iframe width="200"></iframe><a href="#here" rel="noopener noreferrer">Jump</a>'
    )
