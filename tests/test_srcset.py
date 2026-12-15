from unmhtml import Document, Resource, to_standalone_html

from .conftest import page

BASE_URL = "https://example.com/"


def test_img_srcset_embeds_urls_without_rewriting_descriptors():
    inline = "dAtA:image/svg+xml,%3Csvg%3E,%3C/svg%3E"
    document = Document(
        f'<img srcset="x 1e0x, a,b.png, {inline} 2.5x">',
        {
            BASE_URL + "x": Resource(b"x", "image/png"),
            BASE_URL + "a,b.png": Resource(b"y", "image/png"),
        },
        BASE_URL,
    )

    assert to_standalone_html(document) == page(
        '<img srcset="data:image/png;base64,eA== 1x, '
        f'data:image/png;base64,eQ==, {inline} 2.5x">'
    )


def test_source_srcset_drops_only_unusable_candidates():
    document = Document(
        '<picture><source srcset="missing.png 100w, x 200w 100h, '
        "x 2x 300w, https://[ 400w, empty.png 500w, data:image/png 600w, "
        'data:image/png;base64,eQ== 700w"><img></picture>',
        {
            BASE_URL + "x": Resource(b"x", "image/png"),
            BASE_URL + "empty.png": Resource(b"", "image/png"),
        },
        BASE_URL,
    )

    assert to_standalone_html(document) == page(
        '<picture><source srcset="data:image/png;base64,eA== 200w 100h, '
        'data:image/png;base64,eQ== 700w"><img></picture>'
    )


def test_srcset_applies_data_uri_policy_to_every_candidate():
    document = Document(
        '<img srcset="data:text/html,hi 1x, data:image/png;base64,eA== 2x, '
        "DaTa:application/javascript,void(0) 3x, page.html 4x, "
        'data:image/png;base64,eQ== 5x">',
        {BASE_URL + "page.html": Resource(b"<p>hi", "text/html")},
        BASE_URL,
    )

    assert to_standalone_html(document) == page(
        '<img srcset="data:image/png;base64,eA== 2x, data:image/png;base64,eQ== 5x">'
    )
