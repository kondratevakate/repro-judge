"""Paper text from a PDF via PyMuPDF, with hidden-text checks and untrusted-input cleaning.

Protocol 2a: paper text comes from the PDF itself (never a web summary), hidden text
is checked, and the text is treated as untrusted when it reaches a model.
"""
import hashlib
import re
import secrets
import unicodedata
from pathlib import Path

# Version of the extraction below; it names the derived/ folder. Change it with any change here.
EXTRACTOR = "pymupdf-v1"

# Spans rendered this small (pt) or in (near) white are hidden from a human reader.
TINY_FONT_PT = 2.0
WHITE_MIN = 0xF0  # each RGB channel >= this counts as white on a white page

_FAKE_TAG = re.compile(r"<(/?)paper-", re.I)


def _is_white(color: int) -> bool:
    r, g, b = (color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF
    return min(r, g, b) >= WHITE_MIN


def extract_pdf(pdf: Path, max_pages: int | None = None) -> dict:
    """Return the visible text page by page and a record of hidden spans that were dropped.

    Hidden spans (white or tiny text) are removed from the text and listed, so a hidden
    prompt in a PDF never reaches a reviewer model.
    """
    import fitz  # PyMuPDF

    doc = fitz.open(pdf)
    pages, hidden = [], []
    n = doc.page_count if max_pages is None else min(max_pages, doc.page_count)
    for pno in range(n):
        page = doc[pno]
        lines_out = []
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                parts = []
                for span in line["spans"]:
                    text = span["text"]
                    if not text.strip():
                        parts.append(text)
                        continue
                    if span["size"] < TINY_FONT_PT or _is_white(span["color"]):
                        hidden.append({"page": pno + 1, "size": round(span["size"], 2),
                                       "color": f"#{span['color']:06x}", "text": text[:200]})
                        continue
                    parts.append(text)
                lines_out.append("".join(parts))
            lines_out.append("")
        pages.append("\n".join(lines_out).strip() + "\n")
    return {"pages": pages, "hidden_spans": hidden, "page_count": doc.page_count,
            "pdf_sha256": hashlib.sha256(Path(pdf).read_bytes()).hexdigest()}


def main_text(pages: list[str]) -> str:
    """Join pages with explicit page markers so reviewers can cite page numbers."""
    return "".join(f"\n[page {i}]\n{p}" for i, p in enumerate(pages, 1)).lstrip("\n")


def clean(text: str) -> tuple[str, dict]:
    """Remove Unicode format characters and neutralise fake wrapper tags."""
    kept = [ch for ch in text if unicodedata.category(ch) != "Cf"]
    stats = {"format_chars": len(text) - len(kept)}
    out, n = _FAKE_TAG.subn(r"[\1paper-", "".join(kept))
    stats["tags_neutralised"] = n
    return out, stats


def new_nonce(text: str) -> str:
    while True:
        nonce = secrets.token_hex(8)
        if nonce not in text:
            return nonce


def wrap(text: str, nonce: str) -> str:
    """Wrap untrusted paper text in nonce tags; refuse if the nonce occurs inside."""
    if nonce in text:
        raise ValueError("nonce occurs in the paper text")
    return f"<paper-{nonce}>\n{text}\n</paper-{nonce}>"
