"""
Phase 0.5: LLM Interpreter (JSON-only) + Schema validation + Safe fallback.

Design:
- If managed LLM is configured, attempt to interpret user text -> strict JSON (interpreter_v0_5).
- Validate against JSON schema (jsonschema). If invalid OR call fails -> fallback to deterministic parse_message.
- Return:
  - interp (dict) or None
  - trace dict for debug (never required for UX)
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
import urllib.error
from typing import Any, Dict, Optional, Tuple

# In-memory usage caps (best-effort; per Render instance)
_LLM_CAPS = {
    "day": None,          # YYYY-MM-DD
    "calls_today": 0,
    "tokens_today": 0
}

SCHEMA_VERSION = "interpreter_v0_5"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCHEMA_PATH = os.path.join(BASE_DIR, "schemas", "interpreter_v0_5.schema.json")

def _load_schema() -> Dict[str, Any]:
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        return json.load(f)

_SCHEMA_CACHE: Optional[Dict[str, Any]] = None

def _get_schema() -> Dict[str, Any]:
    global _SCHEMA_CACHE
    if _SCHEMA_CACHE is None:
        _SCHEMA_CACHE = _load_schema()
    return _SCHEMA_CACHE

def validate_interpreter_json(obj: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Returns (ok, error_msg). Uses jsonschema if available, else minimal checks.
    """
    if not isinstance(obj, dict):
        return False, "not_an_object"
    if obj.get("schema_version") != SCHEMA_VERSION:
        return False, "bad_schema_version"
    try:
        import jsonschema  # type: ignore
        jsonschema.validate(instance=obj, schema=_get_schema())
        return True, ""
    except ImportError:
        # Minimal validation fallback (keeps deploy alive even if deps missing)
        required = ["schema_version", "utterance", "intent", "slots", "missing_one", "confidence"]
        for k in required:
            if k not in obj:
                return False, f"missing:{k}"
        if not isinstance(obj.get("utterance"), dict) or "text" not in obj["utterance"]:
            return False, "bad_utterance"
        if not isinstance(obj.get("slots"), dict):
            return False, "bad_slots"
        return True, ""
    except Exception as e:
        return False, f"schema_error:{type(e).__name__}"

def _openai_compat_chat_request(base_url: str, api_key: str, model: str, messages, timeout_s: int) -> Dict[str, Any]:
    """
    Calls an OpenAI-compatible /v1/chat/completions endpoint.
    Works with many managed inference providers (together, fireworks, groq, etc.)
    """
    import urllib.request
    import urllib.error

    base = base_url.rstrip("/")
    # If base already ends with "/v1", do NOT append another "/v1".
    if base.endswith("/v1"):
        url = base + "/chat/completions"
    else:
        url = base + "/v1/chat/completions"
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 350,
        "response_format": {"type": "json_object"},
    }
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", "CookSense/0.5 (Render)")
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")

    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw)

def _build_prompt(user_text: str, minimal_context: Dict[str, Any]) -> list:
    """
    System prompt: force JSON-only strict output that matches interpreter_v0_5 schema.
    User prompt: includes minimal memory snapshot only (no long history).
    """
    sys = (
        "You are CookSense Interpreter. Output MUST be a SINGLE JSON object ONLY. "
        "No markdown, no extra keys, no commentary. "
        f"Your JSON MUST match schema_version='{SCHEMA_VERSION}'. "
        "If unsure, keep UNKNOWN/null and set missing_one.key to the single best next question."
    )

    # Keep context small; avoid full chat log.
    ctx = {
        "known_memory": minimal_context or {},
        "rules": [
            "If user says 'both' or 'mix of both' for veg/non-veg preference, set slots.protein_mode='MIX'.",
            "Ask ONLY one follow-up via missing_one.key (or NONE).",
            "If intent is FAQ-like (pricing/delivery/how it works), set intent accordingly and missing_one.key='NONE'."
        ]
    }

    user = {
        "task": "Interpret user message into strict JSON per schema.",
        "schema_version": SCHEMA_VERSION,
        "user_text": user_text,
        "context": ctx
    }

    return [
        {"role": "system", "content": sys},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)}
    ]


def _caps_allows_call() -> Tuple[bool, Dict[str, Any]]:
    """
    Enforces best-effort usage caps from env:
      - MAX_LLM_CALLS_PER_DAY (default 200)
      - MAX_LLM_TOKENS_PER_DAY (default 200000)
    Returns (allowed, caps_trace)
    """
    import datetime
    today = datetime.datetime.utcnow().strftime("%Y-%m-%d")
    if _LLM_CAPS["day"] != today:
        _LLM_CAPS["day"] = today
        _LLM_CAPS["calls_today"] = 0
        _LLM_CAPS["tokens_today"] = 0

    max_calls = int(os.environ.get("MAX_LLM_CALLS_PER_DAY", "200"))
    max_tokens = int(os.environ.get("MAX_LLM_TOKENS_PER_DAY", "200000"))

    allowed = True
    reason = ""
    if _LLM_CAPS["calls_today"] >= max_calls:
        allowed = False
        reason = "calls_cap_reached"
    elif _LLM_CAPS["tokens_today"] >= max_tokens:
        allowed = False
        reason = "tokens_cap_reached"

    return allowed, {
        "day": _LLM_CAPS["day"],
        "calls_today": _LLM_CAPS["calls_today"],
        "tokens_today": _LLM_CAPS["tokens_today"],
        "max_calls": max_calls,
        "max_tokens": max_tokens,
        "allowed": allowed,
        "reason": reason
    }


def interpret_with_llm(user_text: str, minimal_context: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """
    Returns (interpreter_json_or_none, trace)
    """
    mode = (os.environ.get("INTERPRETER_MODE") or "on").lower()  # on/off/auto
    base_url = (os.environ.get("LLM_BASE_URL") or os.environ.get("GROQ_BASE_URL") or "https://api.groq.com/openai/v1").strip()
    api_key = (os.environ.get("LLM_API_KEY") or os.environ.get("GROQ_API_KEY") or "").strip()
    model = (os.environ.get("LLM_MODEL") or os.environ.get("GROQ_MODEL") or "llama-3.1-8b-instant").strip()
    timeout_s = int(os.environ.get("LLM_TIMEOUT_S", "15"))

    trace: Dict[str, Any] = {
        "mode": mode,
        "provider": "openai_compat",
        "model": model,
        "used": False,
        "ok": False,
        "caps": {},
        "error": None,
        "latency_ms": None,
    }

    if mode == "off":
        trace["error"] = "mode_off"
        return None, trace

    # Auto: only attempt if endpoint exists; otherwise fallback
    if mode == "auto" and not base_url:
        trace["error"] = "no_base_url"
        return None, trace

    if not base_url:
        trace["error"] = "missing_base_url"
        return None, trace
    # If LLM is explicitly ON, require an API key.
    if mode == "on" and not api_key:
        trace["error"] = "missing_api_key"
        return None, trace


    messages = _build_prompt(user_text, minimal_context)

    t0 = time.time()
    try:
        trace["used"] = True
        resp = _openai_compat_chat_request(base_url, api_key, model, messages, timeout_s=timeout_s)
        trace["latency_ms"] = int((time.time() - t0) * 1000)

        content = (
            resp.get("choices", [{}])[0]
                .get("message", {})
                .get("content", "")
        )
        obj = json.loads(content) if isinstance(content, str) else None

        if not isinstance(obj, dict):
            trace["error"] = "non_dict_content"
            return None, trace

        ok, err = validate_interpreter_json(obj)
        if not ok:
            trace["error"] = err
            return None, trace

        trace["ok"] = True
        return obj, trace
    except urllib.error.HTTPError as e:
        trace["latency_ms"] = int((time.time() - t0) * 1000)
        try:
            body = e.read().decode("utf-8", errors="ignore")
        except Exception:
            body = ""
        trace["error"] = "HTTPError"
        trace["status_code"] = getattr(e, "code", None)
        trace["response_snippet"] = body[:300]
        return None, trace
    except Exception as e:
        trace["latency_ms"] = int((time.time() - t0) * 1000)
        trace["error"] = type(e).__name__
        return None, trace

def map_interpreter_to_phase0(parsed_phase0: Dict[str, Any], interp: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert interpreter_v0_5 JSON -> existing Phase 0 parsed fields.
    Only fill fields the interpreter expresses confidently; never delete.
    """
    out = dict(parsed_phase0 or {})
    slots = (interp or {}).get("slots") or {}
    conf = ((interp or {}).get("confidence") or {}).get("slots") or {}

    # protein_mode -> veg_nonveg
    pm = slots.get("protein_mode")
    pm_conf = float(conf.get("protein_mode", 0) or 0)
    if pm_conf >= 0.55:
        if pm == "VEG_ONLY":
            out["veg_nonveg"] = "veg"
        elif pm == "NONVEG_ONLY":
            out["veg_nonveg"] = "non_veg"
        elif pm == "MIX":
            out["veg_nonveg"] = "mix"

    # spice_level -> spice_goal (only map high/low; medium stays None)
    sp = slots.get("spice_level")
    sp_conf = float(conf.get("spice_level", 0) or 0)
    if sp_conf >= 0.55:
        if sp == "HIGH":
            out["spice_goal"] = "spicy"
        elif sp == "LOW":
            out["spice_goal"] = "mild"

    # health_goals -> health_goal
    hg = slots.get("health_goals") or {}
    hg_conf = float(conf.get("health_goals", 0) or 0)
    if hg_conf >= 0.55:
        if bool(hg.get("high_protein")) and (bool(hg.get("low_fat")) or bool(hg.get("low_oil"))):
            out["health_goal"] = "high_protein_low_fat"
        elif bool(hg.get("high_protein")):
            out["health_goal"] = "high_protein"

    # missing_one -> for follow-up selection
    out["missing_one"] = (interp or {}).get("missing_one") or {"key": "NONE", "reason": ""}

    # intent mapping (coarse)
    intent = (interp or {}).get("intent")
    if intent == "GREETING":
        out["intent"] = "greeting"
    elif intent in ("RECOMMEND", "SHOW_MENU", "SHOW_BEST_SELLERS"):
        out["intent"] = "chat"
        if intent == "SHOW_MENU":
            out["explicit_show"] = "menu"
        elif intent == "SHOW_BEST_SELLERS":
            out["explicit_show"] = "best_sellers"
    else:
        out["intent"] = "chat"
        out["faq_intent"] = intent

    return out

    allowed, caps_trace = _caps_allows_call()
    trace["caps"] = caps_trace
    if not allowed:
        trace["error"] = caps_trace.get("reason") or "caps_blocked"
        return None, trace