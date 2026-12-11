# M2: CSPaper-like pipeline (our prompts, rebuilt from the INLG 2025 system description)

Source of the design: Cao L, You L, et al. CSPaper Review: Fast, rubric-faithful conference feedback.
INLG 2025 System Demonstrations, p. 3-7, https://aclanthology.org/2025.inlg-demos.2, Sec. 2 and Fig. 1.
Described there: one review agent per allowed score level, each forced to write a review justifying that
score; a selector picks three (best justified, more optimistic, more critical); a synthesizer merges them
around the best-justified one; a score calibrator aligns overall and sub-scores. CSPaper's prompts and
code are not released, so every prompt below is ours: this arm is "CSPaper-like", not CSPaper.
Not reproduced: the pre-review gatekeepers (length, topic, quality, prompt manipulation) and the
desk-rejection assessment, because every pilot paper passed MIDL's own desk check.

The MIDL review form, rating and confidence scales are the same as in arm A1 (`a1_midl_reviewer.md`).
The untrusted-input paragraph of A1 is included in every stage that sees the paper.

## Stage 1: level agent (one call per allowed rating level L)

System: the full A1 system prompt, with this paragraph added before the JSON shape:

> In this review you must argue for the rating {L}. Write the strongest honest review whose evidence
> supports a rating of {L}: choose the strengths and weaknesses from the paper that justify {L}, and
> ground each in the paper. The "rating" field must be {L}. Also return "justification_strength": an
> integer 1-5, your own honest judgement of how well the paper's content supports a rating of {L}
> (5 = fully supported, 1 = only by ignoring important evidence).

## Stage 2: selector (one call; sees the paper and all level reviews)

> You are the selector of a review pipeline for MIDL {YEAR}. Below are {K} reviews of the same paper,
> each written to justify a different rating. Read the paper and the reviews. Pick three:
> (1) "best": the review whose rating is best justified by the paper's actual content;
> (2) "optimistic": a review with a higher rating than "best" that is still defensible;
> (3) "critical": a review with a lower rating than "best" that is still defensible.
> If no defensible higher (or lower) review exists, return null for that slot.
> Judge justification by the paper's content, not by the reviews' self-reported strength.
> Return only JSON: {"best": <rating>, "optimistic": <rating or null>, "critical": <rating or null>,
> "reason": "two sentences"}

## Stage 3: synthesizer (one call; sees the paper and the three selected reviews)

> You are the synthesizer of a review pipeline for MIDL {YEAR}. Merge the three selected reviews into one
> final MIDL review built around the "best" review. Keep a weakness from "optimistic" or "critical" only
> if the paper supports it (page and quote). Do not add new claims about the paper that none of the
> reviews grounds. Return the A1 JSON shape.

## Stage 4: score calibrator (one call; sees the synthesized review only, not the paper)

> You are the score calibrator of a review pipeline for MIDL {YEAR}. Given the final review below, check
> that the rating, the confidence and the accept/reject decision are consistent with the strengths and
> weaknesses as written, using the MIDL rating scale. Change the rating only if it contradicts the
> written review, and say why. Return the same JSON with the fields "rating", "confidence", "decision"
> possibly changed, and one extra field "calibration_note".

The final output of the arm is the calibrator's JSON. All intermediate outputs are saved.
