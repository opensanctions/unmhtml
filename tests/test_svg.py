"""Keep local graphics and images, without importing external SVG elements."""

from unmhtml import Document, Resource, to_standalone_html

from .conftest import page


def test_local_references_and_svg_casing_survive():
    html = (
        '<svg viewBox="0 0 10 10"><symbol id="icon"><circle r="3"/></symbol>'
        '<use href="#icon" xlink:href="other.svg#old"/>'
        '<use xlink:href="https://example.org/page#icon"/></svg>'
    )
    assert to_standalone_html(
        Document(html, base_url="https://example.org/page")
    ) == page(
        '<svg viewBox="0 0 10 10"><symbol id="icon"><circle r="3"></circle></symbol>'
        '<use href="#icon"></use><use xlink:href="#icon"></use></svg>'
    )


def test_svg_files_are_images_not_sources_of_imported_elements():
    html = (
        '<svg><use href="icons.svg#star"/><use xlink:href="icons.svg#star"/>'
        '<image href="icons.svg"/></svg><img src="icons.svg">'
    )
    document = Document(html, {"icons.svg": Resource(b"<svg/>", "image/svg+xml")})
    uri = "data:image/svg+xml;base64,PHN2Zy8+"
    assert to_standalone_html(document) == page(
        "<svg><use></use><use></use>"
        f'<image href="{uri}"></image></svg><img src="{uri}">'
    )


def test_embedded_sprite_and_animated_reference_are_not_imported():
    html = (
        '<svg><use href="data:image/svg+xml,%3Csvg/%3E#icon">'
        '<set attributeName="href" to="other.svg#icon"/></use></svg>'
    )
    assert to_standalone_html(Document(html)) == page("<svg><use></use></svg>")
