"""Model backend for the paper-review arms: the Anthropic Messages API.

Replaces the pilot's headless `claude -p` calls. The same code runs locally or inside a
Modal function; only ANTHROPIC_API_KEY (or another credential the SDK resolves) has to
be present. Every setting comes from protocols/005_frozen.json; nothing has a default.

Choices fixed by protocol 005:
* No tools, no server-side fallback model: a refusal or a truncated answer is an error
  recorded for that review, never silently answered by another model.
* Adaptive thinking at the frozen effort. Sampling parameters cannot be set on this model,
  so run noise is measured by repeats.
* Multi-turn arms (M1 reflections) resend the full history, including thinking blocks,
  with automatic prompt caching.
"""
import datetime as dt

REQUIRED = ("model", "effort", "max_tokens", "prices_usd_per_mtok")
PRICE_KEYS = ("input", "output", "cache_read", "cache_write")


class BackendError(RuntimeError):
    """A call that returned no usable answer; .rec keeps its usage and cost for the budget."""

    def __init__(self, message: str, rec: dict | None = None):
        super().__init__(message)
        self.rec = rec or {}


def cost_usd(usage: dict, prices: dict) -> float:
    """Dollar cost of one call from its usage block and the frozen per-million prices."""
    missing = [k for k in PRICE_KEYS if k not in prices]
    if missing:
        raise KeyError(f"prices_usd_per_mtok lacks {missing}")
    tokens = {"input": usage.get("input_tokens") or 0, "output": usage.get("output_tokens") or 0,
              "cache_read": usage.get("cache_read_input_tokens") or 0,
              "cache_write": usage.get("cache_creation_input_tokens") or 0}
    return round(sum(tokens[k] * prices[k] for k in PRICE_KEYS) / 1e6, 6)


class AnthropicBackend:
    def __init__(self, cfg: dict, client=None):
        missing = [k for k in REQUIRED if k not in cfg]
        if missing:
            raise KeyError(f"backend config lacks {missing}; no silent defaults")
        self.cfg = cfg
        if client is None:
            import anthropic
            client = anthropic.Anthropic()
        self.client = client

    def call(self, system: str, messages: list[dict]) -> dict:
        """One request. Returns the text, the content blocks to replay, usage and cost."""
        t0 = dt.datetime.now()
        with self.client.messages.stream(
            model=self.cfg["model"], max_tokens=self.cfg["max_tokens"], system=system,
            messages=messages, thinking={"type": "adaptive"},
            output_config={"effort": self.cfg["effort"]}, cache_control={"type": "ephemeral"},
        ) as stream:
            msg = stream.get_final_message()
        usage = msg.usage.to_dict()
        rec = {"model": msg.model, "stop_reason": msg.stop_reason, "usage": usage,
               "cost_usd": cost_usd(usage, self.cfg["prices_usd_per_mtok"]),
               "request_id": getattr(msg, "_request_id", None),
               "seconds": (dt.datetime.now() - t0).total_seconds()}
        if msg.stop_reason in ("refusal", "max_tokens"):
            raise BackendError(f"stop_reason={msg.stop_reason}", rec)
        rec["content"] = [b.to_dict() for b in msg.content]
        rec["text"] = "".join(b.text for b in msg.content if b.type == "text")
        return rec


class Conversation:
    """A growing message list for multi-turn arms; every call is recorded."""

    def __init__(self, backend, system: str, calls: list[dict]):
        self.backend, self.system, self.calls = backend, system, calls
        self.messages: list[dict] = []

    def send(self, user: str) -> dict:
        self.messages.append({"role": "user", "content": user})
        rec = record(self.backend, self.calls, self.system, list(self.messages))
        self.messages.append({"role": "assistant", "content": rec["content"]})
        return rec


def record(backend, calls: list[dict], system: str, messages: list[dict]) -> dict:
    """Call the backend and append the call (also a failed one, with its cost) to calls."""
    try:
        rec = backend.call(system, messages)
    except BackendError as e:
        calls.append({**e.rec, "error": str(e)})
        raise
    calls.append(rec)
    return rec
