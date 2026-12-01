"""Reads a PDF's text layer: what the baseline sees, and the input for the text-only experiment."""

import io

from pypdf import PdfReader


def text_layer(pdf: bytes) -> str:
    """Text in layout mode, which keeps columns apart with spaces. A scan has no text layer: ""."""
    reader = PdfReader(io.BytesIO(pdf))
    pages = [page.extract_text(extraction_mode="layout") or "" for page in reader.pages]
    return "\n".join(pages).strip()
