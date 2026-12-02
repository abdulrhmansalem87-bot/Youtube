"""LLM provider chain: Groq first, free fallbacks after it, so one outage never stops an episode.

Every candidate speaks the OpenAI chat-completions format. The caller builds one payload;
this module tries each candidate in order and returns the first usable response. Local
validators in the callers (fact check, script writer) stay the final authority, so a
fallback model can never relax a safety gate.

Order:
1. Groq, primary model (NEWSFLOW_GROQ_MODEL, default openai/gpt-oss-120b).
2. Groq, fallback models (NEWSFLOW_GROQ_FALLBACK_MODELS, comma separated, default
   openai/gpt-oss-20b). Same key, separate model limits.
3. Optional providers, used only when their key exists: CEREBRAS_API_KEY (gpt-oss-120b),
   GEMINI_API_KEY (gemini-2.5-flash), OPENROUTER_API_KEY (a ":free" model). Model ids are
   overridable with NEWSFLOW_CEREBRAS_MODEL, NEWSFLOW_GEMINI_MODEL, NEWSFLOW_OPENROUTER_MODEL.
Set NEWSFLOW_LLM_PROVIDERS (comma separated, e.g. "cerebras,groq") to force the order.
"""
from __future__ import annotations

import os
import re

ALL_FAILED = {"v": False}  # set when a chat call found every provider failed or cooling down
COOLDOWN: set = set()  # candidates that answered HTTP 429 this run: skipped until the run ends


def cooldown_on() -> bool:
    return os.getenv("NEWSFLOW_LLM_COOLDOWN", "1").strip() != "0"  # default on, 0 disables


def reset_cooldown() -> None:
    COOLDOWN.clear()
    ALL_FAILED["v"] = False


def all_down() -> bool:
    """True when no LLM provider can answer: no key is configured, or a call found the whole chain failed."""
    return (not available()) or ALL_FAILED["v"]


GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
DEFAULT_GROQ_FALLBACK_MODELS = "openai/gpt-oss-20b"
PROVIDERS = {
    "cerebras": ("CEREBRAS_API_KEY", "https://api.cerebras.ai/v1/chat/completions",
                 "NEWSFLOW_CEREBRAS_MODEL", "gpt-oss-120b"),
    "gemini": ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               "NEWSFLOW_GEMINI_MODEL", "gemini-2.5-flash"),
    "openrouter": ("OPENROUTER_API_KEY", "https://openrouter.ai/api/v1/chat/completions",
                   "NEWSFLOW_OPENROUTER_MODEL", "openai/gpt-oss-120b:free"),
}
# Fields only Groq understands. They are dropped for other providers.
GROQ_ONLY_FIELDS = ("tool_choice",)


SECRET_ENVS = ("GROQ_API_KEY", "CEREBRAS_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY", "TAVILY_API_KEY",
               "PEXELS_API_KEY", "PIXABAY_API_KEY", "OPENAI_API_KEY")
_KEY_TEXT = re.compile(
    r"(?i)(?:Bearer\s+)?(?:gsk_|tvly-|sk-|csk-|AIza|AQ\.)[A-Za-z0-9._-]{8,}"
    r"|(?<![A-Za-z])(?:key|api_key|apikey|access_token|token)=[^&\s\"']+")


def redact(text) -> str:
    """Mask API keys in text that can reach a public run log: the exact values of the configured secrets, the
    common key formats (Groq gsk_, Tavily, OpenAI sk-, Cerebras csk-, Google AIza and AQ.) and any key=/token= query."""
    value = str(text)
    for name in SECRET_ENVS:
        secret = os.getenv(name, "").strip()
        if len(secret) >= 8:
            value = value.replace(secret, "[REDACTED]")
    return _KEY_TEXT.sub("[REDACTED]", value)


def _csv(value: str) -> list[str]:
    return [item.strip() for item in str(value or "").split(",") if item.strip()]


def candidates(primary_model: str | None = None, groq_key: str | None = None) -> list[dict]:
    """Ordered usable candidates: {name, url, key, model, groq}. Providers without a key are skipped."""
    groq_key = (groq_key if groq_key is not None else os.getenv("GROQ_API_KEY", "")).strip()
    primary = (primary_model or os.getenv("NEWSFLOW_GROQ_MODEL", "") or DEFAULT_GROQ_MODEL).strip() or DEFAULT_GROQ_MODEL
    groq_models = [primary]
    for model in _csv(os.getenv("NEWSFLOW_GROQ_FALLBACK_MODELS", DEFAULT_GROQ_FALLBACK_MODELS)):
        if model not in groq_models:
            groq_models.append(model)
    groups: dict[str, list[dict]] = {}
    if groq_key:
        groups["groq"] = [
            {"name": f"groq:{model}", "url": GROQ_URL, "key": groq_key, "model": model, "groq": True}
            for model in groq_models
        ]
    for name, (key_env, url, model_env, default_model) in PROVIDERS.items():
        key = os.getenv(key_env, "").strip()
        if key:
            models = list(dict.fromkeys(_csv(os.getenv(model_env, "")) or [default_model]))
            groups[name] = [{"name": f"{name}:{model}", "url": url, "key": key, "model": model, "groq": False}
                            for model in models]
    forced = [name for name in _csv(os.getenv("NEWSFLOW_LLM_PROVIDERS", "")) if name in groups]
    order = forced + [name for name in ("groq", *PROVIDERS) if name in groups and name not in forced]
    return [item for name in order for item in groups[name]]


def available() -> bool:
    return bool(candidates())


def _payload_for(payload: dict, candidate: dict) -> dict:
    result = dict(payload)
    result["model"] = candidate["model"]
    if not candidate["groq"]:
        for field in GROQ_ONLY_FIELDS:
            result.pop(field, None)
        fmt = result.get("response_format")
        # Strict json_schema is only relied on for Groq. Elsewhere use plain JSON mode;
        # the caller's local validator still checks the result.
        if isinstance(fmt, dict) and fmt.get("type") == "json_schema":
            result["response_format"] = {"type": "json_object"}
    return result


def chat(payload: dict, service: str, post=None, primary_model: str | None = None,
         groq_key: str | None = None, stop_on: tuple = ()) -> tuple[dict, str]:
    """Send the payload down the chain. Returns (response, candidate name). Raises RuntimeError if all fail.

    stop_on: error substrings that end the chain at once, so the caller can run its own retry
    (the fact checker retries a strict-JSON failure in plain JSON mode before trying other models).
    """
    if post is None:
        from newsflow.fact_check import _post_json as post
    chain = candidates(primary_model, groq_key)
    if not chain:
        ALL_FAILED["v"] = True
        raise RuntimeError(f"{service}: no LLM provider key is configured")
    errors = []
    for candidate in chain:
        if cooldown_on() and candidate["name"] in COOLDOWN:
            errors.append(f"{candidate['name']} cooling down after HTTP 429")
            continue
        try:
            response = post(candidate["url"], _payload_for(payload, candidate), candidate["key"], f"{service} [{candidate['name']}]")
            choices = response.get("choices") if isinstance(response, dict) else None
            if not choices or not isinstance((choices[0] or {}).get("message", {}).get("content"), str):
                raise RuntimeError(f"{service} [{candidate['name']}] returned no message content")
            ALL_FAILED["v"] = False
            if len(chain) > 1:
                print(f"[LLM] {service} answered by {candidate['name']}")
            return response, candidate["name"]
        except RuntimeError as exc:
            if any(marker in str(exc).casefold() for marker in stop_on):
                raise
            if cooldown_on() and "HTTP 429" in str(exc):
                COOLDOWN.add(candidate["name"])  # one 429 and this model is left alone for the rest of the run
                print(f"[LLM] {candidate['name']} rate limited: skipped for the rest of this run")
            errors.append(redact(str(exc))[:240])
            print(f"[LLM] {service} candidate {candidate['name']} failed: {redact(str(exc))[:400]}")
    ALL_FAILED["v"] = True
    raise RuntimeError(f"{service}: all LLM providers failed: " + " | ".join(errors))
