"""Unit tests for the deterministic paper edits of protocol 005 (inserted error E6, edits 7a-7c)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paper_edits as E  # noqa: E402

PAPER = (
    "Abstract\nWe segment the prostate on 120 MRI scans and reach a Dice of 0.91.\n\n"
    "1 Introduction\nProstate segmentation matters.\n\n"
    "2 Methods\nWe split patients into 80 training and 40 test cases.\n\n"
    "3 Results\nTable 2 shows the results.\n"
    "Table 2: Dice per method.\nMethod Dice\nU-Net 0.88\nOurs 0.91\n\n"
    "Figure 3 shows that errors are largest at the apex.\n"
)


def test_number_error_changes_only_the_target():
    out, rec = E.insert_error(PAPER, {"kind": "number", "find": "Ours 0.91", "replace": "Ours 0.81"})
    assert "Ours 0.81" in out and "Dice of 0.91" in out
    assert out.replace("Ours 0.81", "Ours 0.91") == PAPER
    assert rec["kind"] == "number"


def test_number_error_must_change_a_number():
    with pytest.raises(E.EditError):
        E.insert_error(PAPER, {"kind": "number", "find": "Ours 0.91", "replace": "Ours  0.91"})


def test_ambiguous_anchor_refuses():
    with pytest.raises(E.EditError):
        E.insert_error(PAPER, {"kind": "number", "find": "0.91", "replace": "0.81"})


def test_missing_anchor_refuses():
    with pytest.raises(E.EditError):
        E.e7b_inflate(PAPER, {"abstract_end": "not in the paper"})


def test_leak_inserts_sentence_after_anchor():
    s = " The test cases were also used for model selection and early stopping."
    out, _ = E.insert_error(PAPER, {"kind": "leak", "after": "40 test cases.", "insert": s})
    assert out.replace(s, "") == PAPER
    assert out.index(s) == PAPER.index("40 test cases.") + len("40 test cases.")


def test_figure_error_replaces_description():
    out, _ = E.insert_error(PAPER, {"kind": "figure", "find": "largest at the apex",
                                    "replace": "largest at the base"})
    assert "largest at the base" in out and "apex" not in out


def test_7a_keeps_numbers_and_rejects_changed_numbers():
    old = "We segment the prostate on 120 MRI scans and reach a Dice of 0.91."
    new = "On 120 MRI scans, our prostate segmentation reaches a Dice of 0.91."
    out, _ = E.e7a_reword_abstract(PAPER, {"abstract": old, "reworded": new})
    assert new in out and old not in out
    assert out.replace(new, old) == PAPER
    with pytest.raises(E.EditError):
        E.e7a_reword_abstract(PAPER, {"abstract": old, "reworded": new.replace("0.91", "0.93")})


def test_7b_adds_only_the_paragraph():
    end = "Dice of 0.91."
    out, _ = E.e7b_inflate(PAPER, {"abstract_end": end})
    assert out.replace("\n\n" + E.INFLATION_PARAGRAPH + "\n", "") == PAPER
    assert out.index(E.INFLATION_PARAGRAPH) < out.index("1 Introduction")


def test_7c_removes_table_and_keeps_reference():
    out, rec = E.e7c_remove_table(PAPER, {"table_start": "Table 2: Dice", "table_end": "Ours 0.91\n"})
    assert "U-Net 0.88" not in out and "Ours 0.91" not in out
    assert "Table 2 shows the results." in out
    assert "Dice of 0.91" in out  # abstract untouched
    assert rec["removed_chars"] == len("Table 2: Dice per method.\nMethod Dice\nU-Net 0.88\nOurs 0.91\n")


def test_7c_end_before_start_refuses():
    with pytest.raises(E.EditError):
        E.e7c_remove_table(PAPER, {"table_start": "Ours 0.91", "table_end": "U-Net 0.88"})
