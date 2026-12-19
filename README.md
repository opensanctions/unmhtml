# unmhtml

[![PyPI version](https://badge.fury.io/py/unmhtml.svg)](https://pypi.org/project/unmhtml/)

Convert captured web pages into self-contained HTML documents that preserve
their original appearance.

unmhtml takes an MHTML archive or rendered HTML with its captured resources
and produces a single HTML string you can store, share, and view in a browser.
It inlines stylesheets and embeds resources such as images and fonts as data
URIs. The text stays searchable and selectable.

**The output is still untrusted HTML.** Display it in a sandboxed iframe,
not as part of your application's DOM. See [Viewing snapshots](#viewing-snapshots).

unmhtml works from an existing capture. It doesn't run a browser, execute
JavaScript, or fetch missing resources. For pages built with JavaScript,
capture the rendered HTML after the content you want to preserve has loaded.

## Installation

```bash
pip install unmhtml
```

Requires Python 3.10 or later.

## Usage

### From an MHTML archive

```python
from pathlib import Path

from unmhtml import load_mhtml, to_standalone_html

document = load_mhtml(Path("page.mhtml").read_bytes())
html = to_standalone_html(document)
Path("page.html").write_text(html, encoding="utf-8")
```

### From rendered HTML and resources

If you capture the rendered HTML and response bodies separately, for example
using browser automation and a HAR archive, construct a `Document` directly:

```python
from unmhtml import Document, Resource, to_standalone_html

document = Document(
    html=rendered_html,
    resources={
        "https://example.com/style.css": Resource(css_bytes, "text/css"),
        "https://example.com/logo.png": Resource(png_bytes, "image/png"),
    },
    base_url="https://example.com/page.html",
)
html = to_standalone_html(document)
```

Use the page's final URL as `base_url` and the captured request URLs as
resource keys. unmhtml uses browser URL rules so a CSS reference to
`flower bed.png` can match a request for `flower%20bed.png`. References in
linked and imported stylesheets resolve relative to the stylesheet's URL.
For responsive images, unmhtml embeds each available `srcset` candidate
and omits missing ones.

## Output

The result is a complete HTML document with a UTF-8 declaration. It keeps
the document’s doctype when present and preserves attributes such as `class`,
`lang`, `dir`, and inline styles on `html`, `head`, and `body`. Relative links
are made absolute using `base_url` when available.

SVG images are embedded as data URIs. Inline SVG and references to local
symbols such as `<use href="#star">` are preserved. External SVG sprites
are not imported, so icons that depend on them will be missing.

Resources missing from the capture, including images that never finished
lazy loading, cannot be recovered during conversion.

## Viewing snapshots

unmhtml produces a static rendering, **not sanitized markup**. It removes
scripts, event handlers, automatic redirects and form submission attributes.
It replaces the page's metadata with a UTF-8 declaration and a Content
Security Policy that allows inline styles and embedded styles, images,
fonts and media. It disables nested document sources and keeps ordinary
links navigable.

The viewer is responsible for isolation. Serve snapshots from a separate
origin and load them in a sandboxed iframe without script permissions:

```html
<iframe sandbox src="https://snapshots.example/page.html"></iframe>
```

The embedded policy cannot sandbox a document or prevent all navigation.
Opening an untrusted file directly does not provide the iframe's isolation.

## API

- `load_mhtml(data) -> Document` — parse MHTML bytes or text. Raises
  `ValueError` if the archive has no `text/html` part.
- `Document(html, resources, base_url)` — captured HTML with an optional
  mapping from absolute URLs to `Resource` values and an optional base URL.
- `Resource(data, mime_type=None)` — resource bytes and an optional MIME type.
  If omitted, the type is inferred from the reference URL.
- `to_standalone_html(document) -> str` — embed the captured resources and
  return the standalone document.

## License

MIT
