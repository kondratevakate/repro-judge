"""repro-judge, paper-review mode (protocol 005): AI reviewers of MIDL papers vs human ratings.

The logbook mode is judge.py. This mode reviews a paper as a MIDL reviewer would, with
three arms: A1 (one MIDL-form prompt), M1 (AI Scientist reviewer, released prompts) and
M2 (CSPaper-like: one review per rating level, selector, synthesizer, calibrator).

  python paper_review.py prepare --pid FORUM
  python paper_review.py variants --pid FORUM
  python paper_review.py review --arm A1|M1|M2 --pid FORUM --variant orig|E6|7a|7b|7c --rep 1 [--dry-run]

Inputs live outside git under $REPRO_JUDGE_PAPER_DATA (repro_judge/paper_review/data.py).
Settings, prices and the budget cap come from protocols/005_frozen.json; nothing has a
default. Results go to runs/<run>/<arm>/<forum>/<variant>/r<rep>.json and are never
overwritten; failed reviews go to .../errors/ with the cost they incurred.
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "mutation"))
import paper_edits as edits  # noqa: E402
from repro_judge.paper_review import backend, data, paper, parse, prompts  # noqa: E402

RUNS = ROOT / "runs"


def edit_spec() -> dict:
    """The edit anchors quote the papers, so the spec lives with the data, outside git."""
    return json.loads((data.root() / "derived" / "edits-v1" / "paper_edits_midl2026.json").read_text(encoding="utf-8"))
VARIANTS = ("orig", "E6", "7a", "7b", "7c")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def write_new(path: Path, obj) -> None:
    if path.exists():
        raise FileExistsError(f"{path} exists; results are never overwritten")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    tmp.replace(path)


def load_frozen(path: Path = prompts.FROZEN) -> dict:
    frozen = json.loads(path.read_text(encoding="utf-8"))
    cfg = frozen.get("run_config", {})
    for key in ("run", "model", "effort", "max_tokens", "prices_usd_per_mtok", "year",
                "reps_original", "reps_variant", "m1_num_reflections"):
        if key not in cfg:
            raise KeyError(f"005_frozen.json run_config lacks {key!r}; no silent defaults")
    return frozen


def spent_usd(run_dir: Path) -> float:
    """Summed cost_usd of every review and every failed review already written under a run."""
    total = 0.0
    for f in run_dir.rglob("*.json"):
        total += json.loads(f.read_text(encoding="utf-8")).get("cost_usd") or 0
    return round(total, 6)


def check_budget(run_dir: Path, frozen: dict) -> float:
    """Refuse to start a review once the run has spent the frozen cap (no default cap)."""
    cap = frozen.get("cost_estimate", {}).get("cap_usd")
    if cap is None:
        raise SystemExit("005_frozen.json has no cost_estimate.cap_usd; set the cap before any run")
    spent = spent_usd(run_dir)
    if spent >= cap:
        raise SystemExit(f"run {run_dir.name} has spent ${spent:.2f} >= cap ${cap}; stopping")
    return spent


# ---------------------------------------------------------------- data

def cmd_prepare(a) -> None:
    out = paper.extract_pdf(data.raw_dir(a.pid) / "paper.pdf", a.max_pages)
    text, stats = paper.clean(paper.main_text(out["pages"]))
    d = data.text_dir(a.pid, paper.EXTRACTOR)
    if (d / "paper.txt").exists():
        sys.exit(f"{d / 'paper.txt'} exists; derived text is never overwritten (bump paper.EXTRACTOR)")
    d.mkdir(parents=True, exist_ok=True)
    (d / "paper.txt").write_text(text, encoding="utf-8", newline="\n")
    meta = {"pid": a.pid, "pdf_sha256": out["pdf_sha256"], "page_count": out["page_count"],
            "pages_used": len(out["pages"]), "chars": len(text), "text_sha256": prompts.sha256_text(text),
            "hidden_spans": out["hidden_spans"], "clean_stats": stats, "extracted_at": now(),
            "extractor": f"{paper.EXTRACTOR}: PyMuPDF get_text('dict'), white/tiny spans dropped"}
    (d / "extraction.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps({k: meta[k] for k in ("pid", "page_count", "pages_used", "chars")}),
          f"hidden spans: {len(meta['hidden_spans'])}")


def base_text(pid: str) -> str:
    return (data.text_dir(pid, paper.EXTRACTOR) / "paper.txt").read_text(encoding="utf-8")


def load_variant(pid: str, variant: str) -> str:
    base = base_text(pid)
    if variant == "orig":
        return base
    spec = edit_spec()[pid][variant]
    text, _ = edits.apply(base, variant, spec)
    return text


def cmd_variants(a) -> None:
    base = base_text(a.pid)
    spec_all = edit_spec()[a.pid]
    rec = {}
    for variant, spec in spec_all.items():
        if variant.startswith("_"):
            continue
        text, r = edits.apply(base, variant, spec)
        r["text_sha256"] = prompts.sha256_text(text)
        rec[variant] = r
    print(json.dumps(rec, indent=1))


# ---------------------------------------------------------------- arms
# Every arm appends each model call (also a failed one) to `calls`, so its cost is counted.

def arm_a1(be, text: str, form: dict, cfg: dict, calls: list) -> dict:
    nonce = paper.new_nonce(text)
    system = prompts.a1_system(form)
    user = prompts.paper_user(paper.wrap(text, nonce), nonce)
    c = backend.record(be, calls, system, [{"role": "user", "content": user}])
    review = parse.parse_review(c["text"], [int(k) for k in form["rating_scale"]])
    return {"review": review, "system_sha256": prompts.sha256_text(system)}


def arm_m1(be, text: str, form: dict, cfg: dict, calls: list) -> dict:
    """AI Scientist reviewer: 1-shot, ensemble 1, up to num_reflections rounds in one conversation."""
    s = prompts.m1_strings()
    conv = backend.Conversation(be, s["reviewer_system_prompt_neg"], calls)
    last = conv.send(prompts.m1_first_user(text))
    for _ in range(cfg["m1_num_reflections"] - 1):
        # the released code sends the reflection prompt without .format(), so placeholders stay literal
        last = conv.send(s["reviewer_reflection_prompt"])
        if "I am done" in last["text"]:
            break
    obj = parse.extract_json(last["text"]) or {}
    rating, status = parse.parse_rating(obj.get("Overall"), list(range(1, 11)))
    review = {"parsed": bool(obj), "rating": rating, "rating_status": status, "scale": "NeurIPS 1-10",
              "decision": obj.get("Decision"), "confidence": obj.get("Confidence"),
              "summary": obj.get("Summary", ""), "strengths": obj.get("Strengths") or [],
              "weaknesses": obj.get("Weaknesses") or [], "questions": obj.get("Questions") or [],
              "raw_json": obj}
    return {"review": review, "rounds": len(conv.calls)}


def arm_m2(be, text: str, form: dict, cfg: dict, calls: list) -> dict:
    scale = [int(k) for k in form["rating_scale"]]
    a1 = prompts.a1_system(form)
    nonce = paper.new_nonce(text)
    user = prompts.paper_user(paper.wrap(text, nonce), nonce)

    def one(system: str, content: str) -> dict:
        return backend.record(be, calls, system, [{"role": "user", "content": content}])

    level_reviews = {}
    for level in scale:
        level_reviews[level] = parse.extract_json(one(prompts.m2_level_system(a1, level), user)["text"]) or {}
    reviews_txt = "\n\n".join(f"### Review arguing for rating {k}\n{json.dumps(v, ensure_ascii=False)}"
                              for k, v in level_reviews.items())
    sel_sys = a1.split("Fill in the MIDL")[0] + prompts.m2_stage_text("2", form["year"], len(scale))
    sel = parse.extract_json(one(sel_sys, user + "\n\nThe level reviews:\n" + reviews_txt)["text"]) or {}
    chosen = {slot: level_reviews.get(sel.get(slot)) for slot in ("best", "optimistic", "critical")}
    if chosen["best"] is None:
        return {"review": {"parsed": False, "rating": None, "rating_status": "selector_failed"},
                "selection": sel, "levels": level_reviews}
    syn_sys = a1 + "\n\n" + prompts.m2_stage_text("3", form["year"])
    synth = parse.extract_json(one(syn_sys, user + "\n\nThe three selected reviews:\n" +
                                   json.dumps(chosen, ensure_ascii=False))["text"]) or {}
    cal_sys = prompts.m2_stage_text("4", form["year"]) + "\n\nMIDL rating scale:\n" + \
        "\n".join(f"  {k}: {v}" for k, v in form["rating_scale"].items())
    review = parse.parse_review(one(cal_sys, json.dumps(synth, ensure_ascii=False))["text"], scale)
    return {"review": review, "selection": sel, "levels": level_reviews, "synth": synth}


ARMS = {"A1": arm_a1, "M1": arm_m1, "M2": arm_m2}


def _cost(calls: list[dict]) -> float:
    return round(sum(c.get("cost_usd") or 0 for c in calls), 6)


def run_review(be, frozen: dict, arm: str, pid: str, variant: str, rep: int) -> dict:
    """Run one review and write its record (or an error record). Returns the record."""
    cfg = frozen["run_config"]
    run_dir = RUNS / cfg["run"]
    out = run_dir / arm / pid / variant / f"r{rep}.json"
    if out.exists():
        raise FileExistsError(f"{out} exists")
    check_budget(run_dir, frozen)
    form = prompts.load_form(cfg["year"])
    text = load_variant(pid, variant)
    meta = {"arm": arm, "pid": pid, "variant": variant, "rep": rep, "run": cfg["run"],
            "model": cfg["model"], "effort": cfg["effort"], "started": now(),
            "text_sha256": prompts.sha256_text(text), "frozen_commit": frozen["frozen_commit"]}
    calls: list[dict] = []
    try:
        res = ARMS[arm](be, text, form, cfg, calls)
    except Exception as e:
        err = {**meta, "finished": now(), "error": f"{type(e).__name__}: {e}", "calls": calls,
               "cost_usd": _cost(calls)}
        write_new(run_dir / "errors" / arm / pid / variant / f"r{rep}_{dt.datetime.now():%Y%m%dT%H%M%S}.json", err)
        raise
    res.update(meta)
    res.update({"finished": now(), "calls": calls, "cost_usd": _cost(calls)})
    write_new(out, res)
    return res


def cmd_review(a) -> None:
    frozen = load_frozen()
    if a.dry_run:
        text = load_variant(a.pid, a.variant)
        print(json.dumps({"arm": a.arm, "pid": a.pid, "variant": a.variant, "chars": len(text),
                          "approx_tokens": len(text) // 4,
                          "spent_usd": spent_usd(RUNS / frozen["run_config"]["run"])}))
        return
    if not frozen.get("frozen_commit"):
        sys.exit("005_frozen.json has no frozen_commit; freeze prompts and edits in a commit first")
    be = backend.AnthropicBackend(frozen["run_config"])
    res = run_review(be, frozen, a.arm, a.pid, a.variant, a.rep)
    r = res["review"]
    print(f"{a.arm} {a.pid} {a.variant} r{a.rep}: rating={r.get('rating')} ({r.get('rating_status')}) "
          f"cost=${res['cost_usd']:.3f} calls={len(res['calls'])}")


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("prepare")
    s.add_argument("--pid", required=True)
    s.add_argument("--max-pages", type=int, default=None)
    s = sub.add_parser("variants")
    s.add_argument("--pid", required=True)
    s = sub.add_parser("review")
    s.add_argument("--arm", choices=sorted(ARMS), required=True)
    s.add_argument("--pid", required=True)
    s.add_argument("--variant", choices=VARIANTS, required=True)
    s.add_argument("--rep", type=int, required=True)
    s.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    {"prepare": cmd_prepare, "variants": cmd_variants, "review": cmd_review}[a.cmd](a)


if __name__ == "__main__":
    main()
