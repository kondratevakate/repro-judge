"""Where the paper-review inputs live. They are never in git.

Paper PDFs and extracted text are the authors' copyright, and the OpenReview review texts
are kept out of this public repository until their redistribution is decided. Every path
comes from one environment variable; there is no default location.

Layout under $REPRO_JUDGE_PAPER_DATA:
  raw/<forum>/paper.pdf                       camera-ready PDF
  raw/<forum>/reviews.json                    OpenReview official reviews and meta-review
  derived/<extractor>/<forum>/paper.txt       visible text (see paper.EXTRACTOR)
  derived/<extractor>/<forum>/extraction.json hashes, hidden spans, cleaning counts
  third_party/sakana-ai-scientist-22eb79b/    AI Scientist reviewer files for arm M1
"""
import os
from pathlib import Path

ENV = "REPRO_JUDGE_PAPER_DATA"
VENDOR = "sakana-ai-scientist-22eb79b"


def root() -> Path:
    value = os.environ.get(ENV)
    if not value:
        raise RuntimeError(f"set {ENV} to the paper-review data folder; there is no default")
    path = Path(value)
    if not path.is_dir():
        raise FileNotFoundError(f"{ENV}={value} is not a folder")
    return path


def raw_dir(pid: str) -> Path:
    return root() / "raw" / pid


def text_dir(pid: str, extractor: str) -> Path:
    return root() / "derived" / extractor / pid


def vendor_dir() -> Path:
    return root() / "third_party" / VENDOR
