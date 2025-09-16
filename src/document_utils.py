from __future__ import annotations

from pathlib import Path
from typing import Optional

try:
    from PyPDF2 import PdfReader  # type: ignore
except ImportError:  # pragma: no cover
    PdfReader = None


def load_document(path: Path) -> str:
    """Return plain text for .txt or .pdf inputs."""
    suffix = path.suffix.lower()
    if suffix == ".txt":
        return path.read_text()
    if suffix == ".pdf":
        if PdfReader is None:
            raise RuntimeError(
                "PyPDF2 is required to process PDF files. Install it with 'pip install PyPDF2'."
            )
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages)
    raise RuntimeError(f"Unsupported document type: {path.suffix}")


def sanitize_document(text: str) -> str:
    """Trim large whitespace blocks for better LLM prompting."""
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())
