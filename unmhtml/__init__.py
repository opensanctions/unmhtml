"""Convert captured web pages into self-contained HTML."""

from .convert import to_standalone_html
from .document import Document, Resource
from .mhtml import load_mhtml

__version__ = "0.5.0"
__all__ = [
    "Document",
    "Resource",
    "load_mhtml",
    "to_standalone_html",
]
