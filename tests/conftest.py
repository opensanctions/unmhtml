"""Pytest configuration and fixtures"""

import pytest


@pytest.fixture
def simple_mhtml():
    """Simple MHTML content for testing"""
    return """From: <Saved by Blink>
Snapshot-Content-Location: https://example.com/page.html
Subject: Test Page
Date: Mon, 1 Jan 2024 12:00:00 GMT
MIME-Version: 1.0
Content-Type: multipart/related;
	type="text/html";
	boundary="----MultipartBoundary--test123"

------MultipartBoundary--test123
Content-Type: text/html
Content-ID: <frame-test@example.com>
Content-Transfer-Encoding: quoted-printable
Content-Location: https://example.com/page.html

<!DOCTYPE html>
<html>
<head>
    <title>Test Page</title>
    <link rel="stylesheet" href="style.css">
</head>
<body>
    <h1>Hello World</h1>
    <img src="image.png" alt="Test Image">
</body>
</html>

------MultipartBoundary--test123
Content-Type: text/css
Content-Transfer-Encoding: quoted-printable
Content-Location: https://example.com/style.css

body {
    font-family: Arial, sans-serif;
    margin: 0;
    padding: 20px;
}

h1 {
    color: #333;
}

------MultipartBoundary--test123
Content-Type: image/png
Content-Transfer-Encoding: base64
Content-Location: https://example.com/image.png

iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==

------MultipartBoundary--test123--
"""


@pytest.fixture
def malformed_mhtml():
    """Malformed MHTML content for testing error handling"""
    return """This is not a valid MHTML file
Just some random text
Without proper MIME structure
"""


@pytest.fixture
def empty_mhtml():
    """Empty MHTML content for testing"""
    return """From: <Saved by Blink>
MIME-Version: 1.0
Content-Type: multipart/related;
	boundary="----MultipartBoundary--empty"

------MultipartBoundary--empty--
"""


METADATA = (
    '<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="'
    "default-src 'none'; base-uri 'none'; form-action 'none'; "
    "style-src 'unsafe-inline' data:; img-src data:; font-src data:; media-src data:\">"
)


def page(body: str = "", *, head: str = "") -> str:
    """Expected document around the content under test."""
    return f"<html><head>{METADATA}{head}</head><body>{body}</body></html>"
