"""Parse a reviewer's JSON output. Hedged or missing ratings are recorded, never filled in."""
import json
import re

_FENCE = re.compile(r"```(?:json)?\s*(\{.*\})\s*```", re.S)


def extract_json(raw: str) -> dict | None:
    m = _FENCE.search(raw)
    candidate = m.group(1) if m else raw[raw.find("{"): raw.rfind("}") + 1]
    try:
        obj = json.loads(candidate)
    except (json.JSONDecodeError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None


def parse_rating(value, scale: list[int]) -> tuple[int | None, str]:
    """Return (rating, status). status: ok | missing | hedged | out_of_scale."""
    if value is None or value == "":
        return None, "missing"
    if isinstance(value, bool):
        return None, "hedged"
    if isinstance(value, int):
        return (value, "ok") if value in scale else (None, "out_of_scale")
    if isinstance(value, float):
        return (int(value), "ok") if value.is_integer() and int(value) in scale else (None, "hedged")
    nums = re.findall(r"-?\d+", str(value))
    if len(set(nums)) != 1:
        return None, "hedged" if nums else "missing"
    r = int(nums[0])
    return (r, "ok") if r in scale else (None, "out_of_scale")


def parse_review(raw: str, scale: list[int]) -> dict:
    obj = extract_json(raw)
    if obj is None:
        return {"parsed": False, "rating": None, "rating_status": "unparseable"}
    rating, status = parse_rating(obj.get("rating"), scale)
    weaknesses = obj.get("weaknesses") or []
    if isinstance(weaknesses, str):
        weaknesses = [weaknesses]
    return {"parsed": True, "rating": rating, "rating_status": status,
            "confidence": obj.get("confidence"), "summary": obj.get("summary", ""),
            "strengths": obj.get("strengths") or [], "weaknesses": weaknesses,
            "errors_found": obj.get("errors_found") or []}
