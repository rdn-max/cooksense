"""
Cookit Sense - Phase 0 Engine Contract (P0)

This module enforces a stable interface between:
- Phase 0 engine (decision + response payload), and
- Phase 1 renderers/adapters (web UI, WhatsApp, Shopify).

Design goals:
- Deterministic, JSON-serializable outputs
- Backwards compatible with legacy UI fields
- Strict validation available for CI/tests
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
import os


REQUIRED_KEYS = [
    "assistant_json_version",
    "engine_version",
    "route",
    "reply_text",
]

# Stable contract keys (always present, may be None)
STABLE_KEYS = [
    # core
    *REQUIRED_KEYS,
    # primary "one next step" nudge (Phase-0 north star)
    "suggested_next_step",      # dict | None
    # lead capture hint for the renderer (ask for ONE field)
    "lead_capture_hint",        # dict | None
    # optional handoff (e.g., send on WhatsApp / save cart)
    "handoff_option",           # dict | None
    # legacy UI compatibility
    "final_reply",
    "dish_cards",
    "faq_suggestions",
    "escape_options",
    "suggested_actions",
    # diagnostics
    "debug",
    "contract_ok",
    "contract_errors",
]

def _is_jsonable(x: Any) -> bool:
    try:
        import json
        json.dumps(x)
        return True
    except Exception:
        return False

def _type_name(x: Any) -> str:
    return type(x).__name__

def validate_contract(out: Dict[str, Any]) -> List[str]:
    """Return a list of human-readable contract violations."""
    errs: List[str] = []

    # Required keys exist
    for k in REQUIRED_KEYS:
        if k not in out:
            errs.append(f"missing_required:{k}")

    # Types
    if "route" in out and not isinstance(out["route"], str):
        errs.append(f"type:route expected str got {_type_name(out.get('route'))}")
    if "reply_text" in out and not isinstance(out["reply_text"], str):
        errs.append(f"type:reply_text expected str got {_type_name(out.get('reply_text'))}")

    # Optional dict keys
    for k in ("suggested_next_step", "lead_capture_hint", "handoff_option"):
        if k in out and out[k] is not None and not isinstance(out[k], dict):
            errs.append(f"type:{k} expected dict|null got {_type_name(out.get(k))}")

    # Legacy containers
    if "dish_cards" in out and not isinstance(out["dish_cards"], list):
        errs.append(f"type:dish_cards expected list got {_type_name(out.get('dish_cards'))}")
    if "faq_suggestions" in out and not isinstance(out["faq_suggestions"], list):
        errs.append(f"type:faq_suggestions expected list got {_type_name(out.get('faq_suggestions'))}")
    if "escape_options" in out and not isinstance(out["escape_options"], list):
        errs.append(f"type:escape_options expected list got {_type_name(out.get('escape_options'))}")
    if "suggested_actions" in out and not isinstance(out["suggested_actions"], list):
        errs.append(f"type:suggested_actions expected list got {_type_name(out.get('suggested_actions'))}")

    # JSON serializable
    if not _is_jsonable(out):
        errs.append("not_json_serializable")

    return errs

def enforce_contract(out: Dict[str, Any]) -> Dict[str, Any]:
    """
    Ensure stable keys exist; attach contract status.
    If STRICT_CONTRACT=1, raise ValueError on violations.
    """
    # Ensure stable keys exist (default None/empty)
    for k in STABLE_KEYS:
        if k not in out:
            if k in ("dish_cards", "faq_suggestions", "escape_options", "suggested_actions", "contract_errors"):
                out[k] = []
            else:
                out[k] = None

    # Ensure legacy final_reply mirrors reply_text when missing
    if not out.get("final_reply") and isinstance(out.get("reply_text"), str):
        out["final_reply"] = out["reply_text"]

    errs = validate_contract(out)
    out["contract_errors"] = errs
    out["contract_ok"] = (len(errs) == 0)

    if os.environ.get("STRICT_CONTRACT") == "1" and errs:
        raise ValueError("Contract violations: " + "; ".join(errs))

    return out
