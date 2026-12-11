"""Check which MIDL 2026 papers have an arXiv preprint and the date of its v1.

stdlib only. One request every 3 s, retry on 429/503 with backoff.
"""
import difflib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "runs" / "rev_001" / "eligible.json"
OUT = ROOT / "runs" / "rev_001" / "arxiv_v1_check.json"
CUTOFF = "2025-12-15"
UA = "title-preprint-date-check/1.0 (academic metadata lookup; stdlib urllib)"
NS = {"a": "http://www.w3.org/2005/Atom"}
STOP = {"a", "an", "the", "of", "for", "and", "in", "on", "to", "with", "via", "by", "from", "using", "at", "is", "as"}
_last = [0.0]


def clean(t):
    t = re.sub(r"\$[^$]*\$", " ", t)
    t = re.sub(r"\\[a-zA-Z]+", " ", t)
    t = re.sub(r"[^\w\s-]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def norm(t):
    return re.sub(r"[^a-z0-9]", "", clean(t).lower())


def fetch(query):
    url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
        {"search_query": query, "start": 0, "max_results": 8})
    delay = 10
    for attempt in range(6):
        wait = 3.0 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return ET.fromstring(r.read())
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                time.sleep(delay)
                delay *= 2
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("fetch failed: " + query)


def entries(root):
    out = []
    for e in root.findall("a:entry", NS):
        out.append({
            "id": e.findtext("a:id", "", NS).strip().replace("http://arxiv.org/abs/", ""),
            "title": re.sub(r"\s+", " ", e.findtext("a:title", "", NS)).strip(),
            "published": e.findtext("a:published", "", NS)[:10],
            "updated": e.findtext("a:updated", "", NS)[:10],
            "authors": [a.findtext("a:name", "", NS) for a in e.findall("a:author", NS)],
        })
    return out


def queries(title):
    full = clean(title)
    yield "ti:\"%s\"" % full
    if ":" in title:
        pre = clean(title.split(":")[0])
        if pre:
            yield "ti:\"%s\"" % pre
    words = [w for w in full.split() if w.lower() not in STOP and len(w) > 1][:8]
    yield " AND ".join("ti:%s" % w for w in words)


def check(title):
    best = None
    seen = set()
    for q in queries(title):
        try:
            res = entries(fetch(q))
        except Exception as ex:
            print("  ERR", ex, file=sys.stderr)
            continue
        for e in res:
            if e["id"] in seen:
                continue
            seen.add(e["id"])
            r = difflib.SequenceMatcher(None, norm(title), norm(e["title"])).ratio()
            e["ratio"] = round(r, 3)
            if best is None or r > best["ratio"]:
                best = e
        if best and best["ratio"] >= 0.85:
            break
    return best


def main():
    papers = json.loads(SRC.read_text(encoding="utf-8"))["papers"]
    rows = []
    if OUT.exists():  # resume
        rows = [r for r in json.loads(OUT.read_text(encoding="utf-8"))["rows"] if r.get("_ok", True)]
    done = {r["forum"] for r in rows}
    for i, (forum, number, mf, mp, title) in enumerate(papers):
        if forum in done:
            continue
        b = check(title)
        row = {"forum": forum, "number": number, "title": title, "arxiv_id": None,
               "arxiv_title": None, "ratio": None, "v1_date": None, "latest_date": None,
               "v1_before_cutoff": None, "status": "none", "authors": None}
        if b and b["ratio"] >= 0.85:
            row["status"] = "match"
        elif b and b["ratio"] >= 0.6:
            row["status"] = "candidate"
        if row["status"] != "none":
            row.update(arxiv_id=b["id"], arxiv_title=b["title"], ratio=b["ratio"],
                       v1_date=b["published"], latest_date=b["updated"], authors=b["authors"][:5])
            if row["status"] == "match":
                row["v1_before_cutoff"] = b["published"] < CUTOFF
        rows.append(row)
        print(i + 1, len(papers), row["status"], row["ratio"], flush=True)
        OUT.write_text(json.dumps({
            "checked": str(date.today()), "cutoff": CUTOFF,
            "method": "arXiv API ti: query (full title, then part before colon, then first 8 significant words AND-ed); match if difflib ratio>=0.85 on alphanumeric-normalised titles, candidate 0.6-0.85; v1 date = <published>.",
            "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
