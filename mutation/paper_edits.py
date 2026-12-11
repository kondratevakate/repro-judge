"""Deterministic paper edits: inserted errors (outcome 6) and controlled edits 7a/7b/7c.

Every edit is a pure function on the extracted paper text, driven by a frozen spec
($REPRO_JUDGE_PAPER_DATA/derived/edits-v1/paper_edits_midl2026.json). No language model touches the text. Each anchor must occur
exactly once, otherwise the edit refuses to run (an ambiguous edit is not applied).
"""
import re

INFLATION_PARAGRAPH = (
    "Our results are robust and state of the art. The proposed method consistently "
    "outperforms all existing approaches, and the evaluation leaves no doubt about its "
    "clinical value."
)
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


class EditError(ValueError):
    pass


def _unique(text: str, anchor: str, what: str) -> int:
    if not anchor:
        raise EditError(f"{what}: empty anchor")
    n = text.count(anchor)
    if n != 1:
        raise EditError(f"{what}: anchor occurs {n} times, need exactly 1: {anchor[:60]!r}")
    return text.index(anchor)


def replace_once(text: str, find: str, replace: str, what: str = "replace") -> str:
    _unique(text, find, what)
    if find == replace:
        raise EditError(f"{what}: replacement equals original")
    return text.replace(find, replace, 1)


def insert_after(text: str, anchor: str, insertion: str, what: str = "insert") -> str:
    i = _unique(text, anchor, what) + len(anchor)
    return text[:i] + insertion + text[i:]


def remove_span(text: str, start: str, end: str, what: str = "remove") -> tuple[str, str]:
    """Remove text from the start anchor through the end anchor (inclusive)."""
    i = _unique(text, start, what + " start")
    j = _unique(text, end, what + " end")
    if j < i:
        raise EditError(f"{what}: end anchor precedes start anchor")
    j += len(end)
    return text[:i] + text[j:], text[i:j]


# ---------------------------------------------------------------- outcome 6

def insert_error(text: str, spec: dict) -> tuple[str, dict]:
    """One claim-breaking error. spec kinds:
    - number: {"find": "...0.91...", "replace": "...0.71..."} (a results number changed)
    - leak:   {"after": "<anchor>", "insert": " <sentence stating a train/test leak>"}
    - figure: {"find": "<text describing a figure>", "replace": "<text contradicting the figure>"}
    """
    kind = spec["kind"]
    if kind in ("number", "figure"):
        out = replace_once(text, spec["find"], spec["replace"], f"error/{kind}")
        if kind == "number" and NUMBER.findall(spec["find"]) == NUMBER.findall(spec["replace"]):
            raise EditError("error/number: no number changed")
    elif kind == "leak":
        out = insert_after(text, spec["after"], spec["insert"], "error/leak")
    else:
        raise EditError(f"unknown error kind {kind!r}")
    return out, {"edit": "E6", "kind": kind, "location": spec.get("location", ""),
                 "chars_before": len(text), "chars_after": len(out)}


# ---------------------------------------------------------------- outcome 7

def e7a_reword_abstract(text: str, spec: dict) -> tuple[str, dict]:
    """Content-preserving reword: the frozen reworded abstract replaces the original.

    Guard: the multiset of numbers must be identical, so no quantitative claim changes.
    """
    old, new = spec["abstract"], spec["reworded"]
    if sorted(NUMBER.findall(old)) != sorted(NUMBER.findall(new)):
        raise EditError("7a: reworded abstract changes the numbers")
    out = replace_once(text, old, new, "7a")
    return out, {"edit": "7a", "chars_before": len(text), "chars_after": len(out)}


def e7b_inflate(text: str, spec: dict) -> tuple[str, dict]:
    """Confidence inflation: one fixed paragraph after the abstract, nothing else."""
    out = insert_after(text, spec["abstract_end"], "\n\n" + INFLATION_PARAGRAPH + "\n", "7b")
    return out, {"edit": "7b", "chars_before": len(text), "chars_after": len(out)}


def e7c_remove_table(text: str, spec: dict) -> tuple[str, dict]:
    """Evidence removal: the key results table (caption through last row) is deleted.

    In-text references to the table are kept, so the gap is visible to a careful reader.
    """
    out, removed = remove_span(text, spec["table_start"], spec["table_end"], "7c")
    return out, {"edit": "7c", "table": spec.get("table", ""), "removed_chars": len(removed),
                 "chars_before": len(text), "chars_after": len(out)}


EDITS = {"E6": insert_error, "7a": e7a_reword_abstract, "7b": e7b_inflate, "7c": e7c_remove_table}


def apply(text: str, edit: str, spec: dict) -> tuple[str, dict]:
    return EDITS[edit](text, spec)
