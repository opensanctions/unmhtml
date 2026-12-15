"""Adversarial-input tests: hostile markup through to_standalone_html.

Every input below is attacker-controlled HTML run through the public API
exercising scheme smuggling, data: URI policy,
raw-text parsing holes, malformed markup repairs, and re-serialization
shape.
"""

import base64
import re

from unmhtml import Document, Resource, to_standalone_html

from .conftest import PNG_BYTES, page

BASE_URL = "https://example.com/"

PNG_DATA_URI = "data:image/png;base64," + base64.b64encode(PNG_BYTES).decode()

PNG_RESOURCES = {
    "https://example.com/a.png": Resource(PNG_BYTES, "image/png"),
    "https://example.com/b.png": Resource(PNG_BYTES, "image/png"),
    "https://example.com/x": Resource(PNG_BYTES, "image/png"),
}


def convert(html, resources=None):
    document = Document(html=html, resources=resources or {}, base_url=BASE_URL)
    return to_standalone_html(document)


class TestSchemeSmuggling:
    """Disallowed schemes must not survive entity, case, or whitespace tricks."""

    def test_entity_encoded_javascript_in_href(self):
        assert convert('<a href="&#106;avascript:alert(1)">x</a>') == page(
            '<a rel="noopener noreferrer">x</a>'
        )

    def test_tab_smuggled_via_entity(self):
        # Browsers strip tabs inside URLs; the filter must see through it.
        assert convert('<a href="jav&#x09;ascript:alert(1)">x</a>') == page(
            '<a rel="noopener noreferrer">x</a>'
        )

    def test_mixed_case_scheme(self):
        assert convert('<a href="JaVaScRiPt:alert(1)">x</a>') == page(
            '<a rel="noopener noreferrer">x</a>'
        )

    def test_leading_spaces(self):
        assert convert('<a href="  javascript:alert(1)">x</a>') == page(
            '<a rel="noopener noreferrer">x</a>'
        )

    def test_other_script_schemes(self):
        for scheme in ("vbscript", "jscript", "livescript", "mocha"):
            assert convert(f'<a href="{scheme}:alert(1)">x</a>') == page(
                '<a rel="noopener noreferrer">x</a>'
            ), scheme

    def test_smuggled_scheme_in_img_src(self):
        assert convert('<img src="jav&#x09;ascript:alert(1)">') == page('<img src="">')


class TestDataUriPolicy:
    """data: URIs are allowed only for passive media types."""

    def test_text_html_dropped_from_href(self):
        assert convert('<a href="data:text/html,<b>hi</b>">x</a>') == page(
            '<a rel="noopener noreferrer">x</a>'
        )

    def test_text_html_dropped_from_embedding_tags(self):
        assert convert(
            '<iframe src="data:text/html,<script>alert(1)</script>"></iframe>'
        ) == page("<iframe></iframe>")
        assert convert('<object data="data:text/html,<b>hi</b>"></object>') == page(
            "<object></object>"
        )
        assert convert('<embed src="data:text/html,x">') == page("<embed>")

    def test_svg_data_uri_denied_on_document_hosts(self):
        svg = "data:image/svg+xml,<svg></svg>"
        assert convert(f'<iframe src="{svg}"></iframe>') == page("<iframe></iframe>")
        assert convert(f'<embed src="{svg}">') == page("<embed>")
        assert convert(f'<object data="{svg}"></object>') == page("<object></object>")

    def test_svg_data_uri_kept_on_img(self):
        assert convert('<img src="data:image/svg+xml,<svg></svg>">') == page(
            '<img src="data:image/svg+xml,&lt;svg&gt;&lt;/svg&gt;">'
        )

    def test_passive_image_data_uri_kept(self):
        assert convert('<img src="data:image/png;base64,iVBORw0KGgo=">') == page(
            '<img src="data:image/png;base64,iVBORw0KGgo=">'
        )

    def test_javascript_media_type_dropped(self):
        assert convert('<a href="data:application/javascript,alert(1)">x</a>') == page(
            '<a rel="noopener noreferrer">x</a>'
        )

    def test_bare_data_uri_with_empty_media_type_kept(self):
        assert convert('<a href="data:,x">x</a>') == page(
            '<a href="data:,x" rel="noopener noreferrer">x</a>'
        )


class TestNoscriptRawTextHole:
    """Content inside noscript parses as raw text in some modes; it must go."""

    def test_script_inside_noscript_removed(self):
        assert convert("<noscript><script>alert(1)</script></noscript>") == page()

    def test_entire_noscript_content_removed(self):
        html = (
            "<noscript><p>Please enable JS</p><img src=x onerror=alert(1)></noscript>ok"
        )
        assert convert(html) == page("ok")


class TestSvgAndUnknownElements:
    def test_script_inside_svg_removed_graphics_survive(self):
        assert convert('<svg><script>alert(1)</script><path d="M0 0"/></svg>') == page(
            '<svg><path d="M0 0"></path></svg>'
        )

    def test_unknown_element_unwrapped_children_kept(self):
        assert convert(
            '<my-widget onclick="x()" data-x="1"><b>keep</b></my-widget>'
        ) == page("<b>keep</b>")


class TestSrcset:
    def test_smuggled_scheme_candidate_neutralized(self):
        assert convert('<img srcset="javascript:alert(1) 1x, ok.png 2x">') == page(
            '<img srcset="">'
        )

    def test_relative_candidates_survive_and_embed(self):
        result = convert('<img srcset="a.png 1x, b.png 2x">', PNG_RESOURCES)

        assert result == page(f'<img srcset="{PNG_DATA_URI} 1x, {PNG_DATA_URI} 2x">')


class TestMalformedMarkup:
    """Parser-repair tricks must not reassemble into executable elements."""

    def test_interleaved_script_tags_never_reassemble(self):
        result = convert("<scr<script>ipt>alert(1)</scr</script>ipt>")

        # Everything comes back as escaped text, never as markup.
        assert result == page("ipt&gt;alert(1)ipt&gt;")
        assert "<script" not in result.lower()

    def test_unquoted_event_handler_gone_src_kept(self):
        result = convert("<img src=x onerror=alert(1)>", PNG_RESOURCES)

        assert "onerror" not in result
        assert result == page(f'<img src="{PNG_DATA_URI}">')

    def test_unclosed_tags_repaired_content_survives(self):
        assert convert("<div><p>unclosed") == page("<div><p>unclosed</p></div>")

    def test_uppercase_tag_and_scheme(self):
        assert convert('<A HREF="JAVASCRIPT:x">y</A>') == page(
            '<a rel="noopener noreferrer">y</a>'
        )


class TestHeadFurnitureRemoved:
    """meta, link, title and base never survive cleaning — nothing from the
    head can fetch, redirect, or leak the viewer at display time."""

    def test_meta_refresh_mixed_case_removed(self):
        assert (
            convert('<meta http-equiv="Refresh" content="0;url=http://evil.com">')
            == page()
        )

    def test_fetch_making_link_rels_removed(self):
        # The original leak: these pass scheme checks and are not stylesheets,
        # so without the default tag set they would fetch at display time.
        for rel in (
            "preload",
            "prefetch",
            "preconnect",
            "modulepreload",
            "dns-prefetch",
            "prerender",
            "manifest",
            "icon",
        ):
            assert (
                convert(f'<link rel="{rel}" href="https://evil.example/x">') == page()
            ), rel

    def test_fetch_making_link_rel_removed_even_when_resolvable(self):
        html = '<link rel="preload" href="https://example.com/x">'
        assert convert(html, PNG_RESOURCES) == page()

    def test_link_relattributed_not_stylesheet(self):
        html = '<link rel="not-stylesheet" href="x.css">'
        resources = {BASE_URL + "x.css": Resource(b"p{color:red}", "text/css")}
        assert convert(html, resources) == page()

    def test_base_tag_removed(self):
        html = '<base href="https://evil.example/">'
        assert convert(html) == page()

    def test_title_text_does_not_leak(self):
        assert convert("<title>alert-style text</title><p>x</p>") == page("<p>x</p>")


class TestFormDefusal:
    def test_submission_attributes_stripped_controls_survive(self):
        html = (
            '<form target="_blank">'
            '<button formaction="/go" formtarget="_blank" formmethod="post">Go</button>'
            '<input formmethod="post" type="text" value="v">'
            "</form>"
        )
        assert convert(html) == page(
            '<form><button>Go</button><input type="text" value="v"></form>'
        )

    def test_script_form_and_css_sanitized_together(self):
        html = (
            '<style>@import "remote.css";p {color: red}</style>'
            "<script>run()</script>"
            '<form name="search" action="/find" onsubmit="run()">'
            '<input name="q" value="query"></form>'
        )
        assert convert(html) == page(
            '<form name="search"><input name="q" value="query"></form>',
            head="<style>p {color: red}</style>",
        )


class TestDuplicateAttributes:
    def test_first_href_wins_on_anchor(self):
        html = '<a href="https://good.example/a" href="javascript:alert(1)">x</a>'
        assert convert(html) == page(
            '<a href="https://good.example/a" rel="noopener noreferrer">x</a>'
        )

    def test_first_src_wins_on_img(self):
        html = '<img src="a.png" src="javascript:alert(1)">'
        assert convert(html, PNG_RESOURCES) == page(f'<img src="{PNG_DATA_URI}">')


class TestCssRewriting:
    def test_style_attribute_urls_stripped(self):
        result = convert(
            '<div style="background: url(javascript:alert(1)); color: red">t</div>'
        )

        assert "javascript" not in result
        assert "url(" not in result
        assert "color: red" in result

    def test_style_block_imports_and_external_urls_stripped(self):
        html = (
            "<style>"
            "@import url(https://evil.com/a.css);"
            '@import "https://evil.com/b.css";'
            "body { background: url(https://evil.com/track.png); }"
            "}</style>"
        )
        result = convert(html)

        assert "@import" not in result
        assert "evil.com" not in result

    def test_style_block_fragment_and_data_urls_kept(self):
        html = (
            "<style>"
            ".frag { fill: url(#g); }"
            ".data { list-style: url(data:image/png;base64,iVBORw0KGgo=); }"
            "</style>"
        )
        result = convert(html)

        assert "url(#g)" in result
        assert "url(data:image/png;base64,iVBORw0KGgo=)" in result

    def test_imported_sheet_cannot_smuggle_requests(self):
        # Imported sheets must be neutralized before base64 encoding.
        resources = {
            "https://example.com/nested.css": Resource(
                b"p { background: url(https://evil.example/track.png); }",
                "text/css",
            )
        }
        result = convert("<style>@import url(nested.css);</style>", resources)

        embedded = re.search(r"data:text/css;base64,([^\")\']+)", result)
        assert base64.b64decode(embedded.group(1)) == b'p { background: url(""); }'

    def test_circular_imports_terminate(self):
        resources = {
            "https://example.com/a.css": Resource(
                b"@import url(b.css); .a { background: url(//evil.example/a.png); }",
                "text/css",
            ),
            "https://example.com/b.css": Resource(
                b"@import url(a.css); .b { background: url(//evil.example/b.png); }",
                "text/css",
            ),
        }
        result = convert("<style>@import url(a.css);</style>", resources)

        assert "evil.example" not in result


class TestCommentsDropped:
    """Comments are removed, so payloads hidden inside them never reach
    the output."""

    def test_comment_with_script_inside_dropped(self):
        html = "<p>a</p><!-- <script>alert(1)</script> --><p>b</p>"
        assert convert(html) == page("<p>a</p><p>b</p>")

    def test_ie_conditional_comment_dropped(self):
        html = "<!--[if IE]><script>alert(1)</script><![endif]--><p>x</p>"
        assert convert(html) == page("<p>x</p>")


class TestAnchorRelStamped:
    """Every anchor carries rel="noopener noreferrer" — displayed output
    gets clicked by users, and the host tab must not be tabnabbable."""

    def test_plain_anchor_gets_rel(self):
        assert convert('<a href="https://evil.com/x">l</a>') == page(
            '<a href="https://evil.com/x" rel="noopener noreferrer">l</a>'
        )

    def test_smuggled_rel_replaced_not_appended(self):
        html = '<a href="https://evil.com/x" target="_blank" rel="opener">l</a>'
        assert convert(html) == page(
            '<a href="https://evil.com/x" target="_blank"'
            ' rel="noopener noreferrer">l</a>'
        )


class TestDocumentShape:
    def test_full_document_keeps_doctype_and_structure(self):
        html = (
            "<!DOCTYPE html>"
            "<html><head><title>t</title></head><body><h1>x</h1></body></html>"
        )
        assert convert(html) == "<!DOCTYPE html>\n" + page("<h1>x</h1>")

    def test_legacy_doctype_re_emitted_verbatim(self):
        html = '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN"><p>x</p>'
        doctype = '<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN">'
        assert convert(html) == doctype + "\n" + page("<p>x</p>")

    def test_fragment_gets_document_structure_without_adding_doctype(self):
        assert convert("<h1>x</h1>") == page("<h1>x</h1>")


class TestEmbeddedCss:
    def test_existing_data_import_is_processed_before_embedding(self):
        nested = (
            b'@import "missing.css";p{background:url("missing image.png");color:red}'
        )
        encoded = base64.b64encode(nested).decode()
        html = f'<style>@import "data:text/css;base64,{encoded}";</style>'
        result = convert(html)
        match = re.search(r"data:text/css;base64,([^)]+)", result)
        assert match
        assert base64.b64decode(match[1]) == b'p{background:url("");color:red}'

    def test_linked_sheet_cannot_close_the_style_element(self):
        sheet = b'p::before {content: "</style><p>not markup</p>"}'
        result = convert(
            '<link rel="stylesheet" href="sheet.css"><p>Original</p>',
            {BASE_URL + "sheet.css": Resource(sheet, "text/css")},
        )
        assert result.count("</style>") == 1
        assert result.endswith("</style></head><body><p>Original</p></body></html>")
        assert "<p>not markup</p>" not in result

    def test_escaped_css_references_are_neutralized(self):
        html = r"""<style>@\69mport "missing.css";
        .card { background: u\72l("missing image.png"); color: green }</style>"""
        result = convert(html)
        assert "missing" not in result
        assert "color: green" in result
