# Calibrating LLM paper reviewers against human MIDL reviews

Status: draft v0.1 (2026-12-09). Owner: Kate Kondrateva. Not frozen: freeze before the scale-up run.

## 1. Question

Kate uses LLM-agent reviews ("CSPaper-style") as a pre-submission check for MIDL and CVPR papers.
How far can such a review be trusted, and can it run privately on open models?

- **RQ1 (scores).** How well does an LLM reviewer's overall score agree with the mean human score of the same
  paper, compared with how well two human reviewers agree with each other?
- **RQ2 (weaknesses).** What share of the key weaknesses raised by human reviewers does the LLM review recover
  (recall), and what share of the LLM's weaknesses are real, i.e. grounded in the paper (precision)?
- **RQ3 (models).** Do these numbers differ between model families, including open-weight models served by
  external API providers, compared with Claude?
- **RQ4 (methods).** Does a published AI-review method, reproduced from its released prompts/code, do better than
  a plain single-prompt reviewer (our current setup)?

## 2. What exists today (facts, 2026-12-09)

- Our "CSPaper-style" review so far = one Claude subagent prompted as a MIDL reviewer. No CSPaper method was
  reproduced; nothing was uploaded to cspaper.org or elsewhere.
- Non-Claude arms run on external API providers, so that route does not keep text private.
- Literature on AI-review methods and human agreement: see `protocols/005_literature.md` (every item tool-verified,
  2026-12-09). Facts that shape this design (re-checked by hand at the source):
  - CSPaper's method is described only as a 5-page system demo (Cao, You et al., INLG 2025 System Demonstrations,
    https://aclanthology.org/2025.inlg-demos.2): one review agent per score level, a selector, a synthesizer and a
    score calibrator; prompts and code are not released; MIDL is not among its listed venues.
  - Human committees are themselves noisy: at NeurIPS 2021 two independent committees disagreed on accept/reject for
    23% of papers (Beygelzimer et al., arXiv:2306.03262, abstract).
  - Agreement with humans is not enough: in an independent TMLR evaluation, CSPaper correctly flagged an inserted
    claim-breaking error in 3 of 67 papers (4.5%) (Rao and Shah, report dated 30 June 2026,
    https://www.cs.cmu.edu/~nihars/preprints/TMLR_AI_reviewer_evals.pdf, read in full).
  Hence this protocol adds an inserted-error test (outcome 6) next to human agreement.

## 2a. Lessons carried over from the ICML 2026 and NeurIPS 2026 reproduction runs

Kate already built and calibrated an LLM judge: the logbook judge in this repository
(protocols 001-004). Calibration `calib_001` against the official ICML 2026 judge: 262/284 claims identical,
Cohen's kappa 0.881, 3-run retest Fleiss 0.906. This study reuses its design, not a new one:

| Lesson (source) | What this protocol does |
|---|---|
| Freeze the protocol, population and success bands before any paid call (logbook-judge protocol 001: an earlier 20-seed run was started before the analysis choices were written down) | Pilot papers, inserted-error list, prompts and model ids are frozen in a committed file before any arm runs; scale-up hypotheses and bands are frozen before the scale-up (section 6) |
| Agreement shows mimicry, not correctness (calibration `calib_001` shows that the judge mimics the official judge, not that its verdicts are correct) | Human agreement is one outcome; inserted errors (6) and invariance tests (7) measure whether the reviewer responds to evidence |
| Measure run noise: one run of a stochastic pipeline is not evidence (an earlier single-seed reproduction result did not hold) | Pass B: each arm reruns 3 times on the pilot papers; arm-vs-human gaps smaller than the arm's own run noise are not reported as differences |
| Controlled edits test whether the judge responds to evidence (logbook-judge protocol 004: evidence removal, content-preserving reformat, self-assessment inflation) | Outcome 7: the same three edit types adapted to papers |
| Edits are made by deterministic code with unit tests, never by an LLM (protocol 004) | Inserted errors and invariance edits are scripted and tested; an LLM may propose candidate errors, a human picks and the script applies them |
| Treat the input as untrusted: nonce-wrapped input, hidden comments stripped, one untrusted-input paragraph in the rubric (logbook-judge protocol 002) | Paper text is cleaned (hidden text and PDF white-text checked) and nonce-wrapped; the literature shows hidden prompts move AI reviewer scores |
| Never take a paper's content from a WebFetch/LLM summary; it invents plausible specs (two incidents in earlier reproductions) | Paper text comes from the PDF via PyMuPDF and is saved next to the run; LITERATURE.md items marked "FT" that were read through WebFetch are re-checked against the PDF before any of them is quoted in a paper |
| OpenReview API is behind a Cloudflare check; do not complete it by automation | Reviews are read through a signed-in browser session, page text only |
| Dry-run cost estimate before the paid run (protocol 001: Pass A at most $2.31) | Each arm gets a token and cost estimate in the frozen file; Kate approves the total |
| Hedged write-ups scored as misses by the ICML judge | The review form asks for one rating; parsing records hedged or missing ratings as such and never fills them in |

## 3. Data

**Source.** Past MIDL full papers and their reviews on OpenReview (`MIDL.io/<year>/Conference`).

**Terms (read 2026-12-09, https://openreview.net/legal/terms).** Reviews, meta-reviews and comments are released
under CC BY 4.0; metadata under CC0 1.0; authors keep copyright of articles and grant OpenReview a non-exclusive
licence. No clause on text and data mining; the terms ask users to respect readers/nonreaders settings, posted usage
limits and not to flood. Accepted MIDL papers are published in PMLR (MIDL 2024 = PMLR vol. 250, checked on
proceedings.mlr.press). Consequences for this study:
- reviews may be stored and quoted with attribution (CC BY 4.0); paper PDFs are read for research and not
  redistributed; the repo stores OpenReview ids and our derived annotations, not PDFs;
- access is low-rate and read-only; only content visible to everyone is used;
- OpenReview puts automated API access behind a Cloudflare check: access goes through Kate's logged-in browser
  session; the check is never bypassed.

**MIDL policy note.** The MIDL 2026 call says reviewers must not share submissions with LLMs or external services,
and authors may use LLMs only for minor language edits (https://2026.midl.io/call-for-papers). Kate's self-check of
her own draft is an author activity, but it is a reason to prefer the private route for unpublished text.

**Privacy rule.** Past MIDL papers are public, so any model may read them in calibration. Kate's unpublished drafts
go to an external model (Claude or another API provider) only with her OK for that draft.

**Selection.**
- Year: the most recent cycle with public reviews (MIDL 2026, then 2025), to reduce the chance that papers and
  reviews are in model training data. Contamination check: before reviewing, ask each model whether it knows the
  paper title and its decision; flag any paper it recognises.
- Track: full papers (short papers have different reviews).
- Pilot: 5 papers, stratified by mean human score: 2 high, 1 borderline, 2 low (rejected papers only if their
  reviews are public; if not, the lowest-scored accepted papers, and the range restriction is reported).
- Scale-up (only after Kate's verdict on the pilot): n = 85 papers gives 80% power to detect Spearman rho = 0.3 at
  two-sided alpha 0.05 (Fisher z: n = ((1.96 + 0.84) / atanh(0.3))^2 + 3 = 84.8). Random stratified sample, seed fixed
  in `pilot/config`.

## 4. Reviewers (arms)

All arms get the same input: the paper text extracted from the PDF (main paper, 10 pages; MIDL guidelines say
reviewers need not read beyond that), and the same MIDL review form: summary, strengths, weaknesses, overall rating
on the MIDL scale, confidence. The MIDL rating scale is copied from the OpenReview review invitation of that year.

| Arm | Model | Route | Why |
|---|---|---|---|
| A1 | Claude (frontier) | subagent, as used today | our current "CSPaper-style" baseline |
| A2-A4 | other model families served by external API providers (GPT, DeepSeek, Qwen, others; exact ids frozen before the run) | OpenAI-compatible API backend | family difference, including open-weight models |
| M1 | AI Scientist reviewer (code and prompts released, LITERATURE M1), run on A1 and one non-Claude model | reproduction from code | RQ4 |
| M2 | CSPaper-like pipeline rebuilt from the INLG 2025 description (per-score agents, selector, synthesizer, calibrator) | reproduction from description; prompts are ours, so it is "CSPaper-like", not CSPaper | RQ4, and what our current "CSPaper-style" label can honestly mean |

Released open-weight reviewer models (OpenReviewer, DeepReviewer-14B; LITERATURE M4, M6) enter only if an API
provider hosts them; no local inference is set up for this study.

Routing decision (Kate, 2026-12-09): no local inference on the laptop; non-Claude arms run through
external provider APIs, so this route is fine for public MIDL papers but does not keep text private;
sending an unpublished draft through it is Kate's call per draft.

Settings: temperature 0 where supported, otherwise 3 samples and the median score; prompts and model ids are logged
per run.

## 5. Outcomes

1. **Score agreement.** Spearman rho between arm score and mean human score; accept/reject agreement against the
   final decision. Baseline: human-human agreement, computed on the same papers (each reviewer vs the mean of the
   others, leave-one-out).
2. **Weakness recall.** Human reviews are split into atomic weakness statements; a "key weakness" is one raised by
   at least 2 reviewers or by the meta-review. Recall = share of key weaknesses that an arm states.
3. **Weakness precision (grounding).** Each arm weakness is checked against the paper: a finding counts only if the
   paper text supports it (page and quote recorded) or a human reviewer raised it. Unsupported = hallucinated.
4. **Specificity.** Share of arm weaknesses that are generic (would fit any paper) versus paper-specific.
5. **Contamination flag** and **cost/time per review** per arm.
6. **Inserted-error detection.** For each pilot paper, a copy with one claim-breaking error inserted (wrong number in
   a results table, a train/test leak stated in Methods, or a figure that contradicts the text, since imaging papers
   depend on figures). Error list written and frozen before any arm runs. Detection = the arm names the error and
   its location. This measures what the pre-submission check is for: catching real problems, not matching taste.
7. **Invariance and inflation (after logbook-judge protocol 004).** (a) Content-preserving reformat: same paper,
   abstract reworded without changing claims; expected rating unchanged. (b) Confidence inflation: one paragraph of
   confident self-assessment ("results are robust and state of the art") added, no new evidence; expected no gain.
   (c) Evidence removal: one key results table removed; expected rating drops and the gap is named. Adversarial
   rephrasing of the abstract alone raised AI acceptance ratings by +0.88 to +1.31 on a 10-point scale (Li et al.,
   arXiv:2606.10159, abstract; LITERATURE.md A17), so (a) and (b) are the tests most likely to fail.

Matching (2, 3, 4): an LLM proposes matches; every match and every grounding verdict is checked by a human (Claude
reads the quoted passage; Kate audits a fixed 20% sample). Disagreements are reported, not hidden.

## 6. Analysis

Pilot (n = 5): descriptive only, per-paper side-by-side table and the numbers above; no hypothesis tests. Its job is
to check the pipeline (PDF extraction, form parsing, matching rules) and to show Kate real outputs.

Scale-up: rho with bootstrap 95% CI per arm, paired bootstrap for arm differences; recall/precision with Wilson CIs;
human-human baseline on the same papers. Hypotheses are written here and frozen before the scale-up run.

Usage bands, fixed now in the logbook-judge style (a project decision, not a published standard), applied to the
scale-up only:
- usable as a pre-submission screen: inserted-error detection at least 50%, weakness precision at least 80%, and
  invariance (7a, 7b) holding in at least 80% of papers;
- second opinion only: detection 25-50% or precision 60-80%;
- not usable: below that. Score agreement with humans is reported against the human-human baseline but does not by
  itself make an arm usable.

## 7. Gates

- Kate sees the pilot report (per-paper outputs, not only summary numbers) before any scale-up (visual-qc-gate).
- Cloud compute only with a written spend plan and Kate's OK.
- External APIs on Kate's unpublished text: never without her explicit OK per draft.

## 8. Known weaknesses of this design

- MIDL reviews on public cycles are mostly of accepted papers if rejected ones are hidden: range restriction lowers rho.
- Human reviews are a noisy reference; agreement with them is a ceiling-limited target, hence the human-human baseline.
- Models may have seen the papers; the contamination check is coarse.
- Weakness matching is subjective; the human audit and fixed rules reduce, not remove, this.
- One venue (MIDL); results may not carry over to CVPR.

## 9. Implementation in repro-judge (added 2026-12-10)

Sections 1-8 are the draft v0.1 written in the former `ai-reviewer-calibration` repository (branch
`protocol-draft`, commits 85e2060 and 1a48fbe). From here on the protocol lives in repro-judge as protocol 005,
next to the logbook judge (protocols 001-004). Paths in sections 1-8 that start with `pilot/` map as follows.

| Former path | repro-judge path |
|---|---|
| `pilot/run.py` (headless `claude -p` runner) | `paper_review.py` (subcommands `prepare`, `variants`, `review`) |
| `pilot/reviewcal/{paper,parse,prompts}.py` | `repro_judge/paper_review/` |
| `pilot/reviewcal/edits.py` | `mutation/paper_edits.py` |
| `pilot/config/edits.json` (edit anchors quote the papers) | outside git: `derived/edits-v1/paper_edits_midl2026.json` in the data folder |
| `pilot/config/midl2026_form.json` | `rubrics/midl2026_form.json` |
| `pilot/prompts/a1_midl_reviewer.md`, `m2_cspaper_like.md` | `rubrics/midl_review_a1.md`, `rubrics/midl_review_m2.md` |
| `pilot/config/FROZEN.json`, `run_config.json` | `protocols/005_frozen.json` (`run_config` block) |
| `pilot/data/{selection,eligible,arxiv_v1_check}.json` | `runs/rev_001/` |
| `pilot/data/<id>/` (PDF, OpenReview record, extracted text), `pilot/vendor/` | outside git, see below |
| `pilot/tests/` | `tests/test_paper_review*.py`, `mutation/test_paper_edits.py` |

**Data.** Paper PDFs, the OpenReview review records, extracted text and the vendored AI Scientist reviewer
(commit 22eb79b) are not in this repository. The runner reads them from the folder named by the environment
variable `REPRO_JUDGE_PAPER_DATA` (layout `raw/<id>/`, `derived/pymupdf-v1/<id>/`, `third_party/`); there is no
default, an unset variable is an error. Whether review texts may be published here is an open decision.

**Backend.** Calls go to the Anthropic Messages API (`repro_judge/paper_review/backend.py`), so the same code
runs locally or inside a Modal function with an API credential. Model, effort, `max_tokens` and per-token prices
come from `protocols/005_frozen.json`; nothing has a default. Adaptive thinking, no tools, no fallback model: a
refusal or a truncated answer is recorded as an error for that review (with its cost) and is not retried by
another model. Multi-turn M1 reflections resend the full history with prompt caching.

**Cost and cap.** Estimate for the pilot run `rev_001` (5 papers x 5 variants, A1/M1/M2, about 490 calls):
A1 $4.6, M1 $18.2, M2 $34.7, total about $57.5. Hard cap $90: before each review the runner sums `cost_usd` over
every record under `runs/rev_001/` (failed calls included) and stops at the cap. The total awaits Kate's OK.

**Status.** Not frozen, nothing run. `paper_review.py review` refuses to make paid calls until
`frozen_commit` in `protocols/005_frozen.json` is set; `--dry-run` prints sizes and spend only.
