"""Usage: REPRO_JUDGE_PAPER_DATA=... python scripts/check_reviews_hash.py PID:HASH16 ...

Check that a saved reviews.json matches the browser-side SHA-256 of the API record.

The browser hashes JSON.stringify(record); extra keys added on disk (source, pdf_used, pdf_sha256) are dropped first.
"""
import hashlib, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from repro_judge.paper_review import data  # noqa: E402

EXTRA = ("source", "pdf_used", "pdf_sha256")

def digest(path: Path) -> str:
    obj = json.loads(path.read_text(encoding="utf-8"))
    for k in EXTRA:
        obj.pop(k, None)
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(s.encode("utf-8")).hexdigest()[:16]

if __name__ == "__main__":
    for arg in sys.argv[1:]:
        pid, want = arg.split(":")
        got = digest(data.raw_dir(pid) / "reviews.json")
        print(pid, "OK" if got == want else f"MISMATCH {got} != {want}")
