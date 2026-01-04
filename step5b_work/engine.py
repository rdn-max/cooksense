import json
import os
import sys
import re
from typing import Dict, Any, List, Optional

from contract import enforce_contract

from interpreter import interpret_with_llm, map_interpreter_to_phase0
from presenter import present_response

# Ensure repo root is on sys.path (Render safe)
ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

try:
    from phase0_2.src.decider import phase0_2_decider
except Exception:
    phase0_2_decider = None  # type: ignore

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
RECIPES_PATH = os.path.join(DATA_DIR, "recipes.json")

ESCAPE_OPTIONS = ["show best sellers", "show menu slice"]
FAQ_SUGGESTIONS_DEFAULT = [
    "What is Cook-Kit?",
    "How does subscription work?",
    "Show best sellers",
]

ENGINE_VERSION = "phase0_5"
ASSISTANT_JSON_VERSION = "engine_output_v1"
BUILD_ID = "CookSense_Phase0_5_FIX_GROQ_URL_V3"

# ---------------- Data ----------------

_RECIPES_CACHE: Optional[List[Dict[str, Any]]] = None

def load_recipes() -> List[Dict[str, Any]]:
    global _RECIPES_CACHE
    if _RECIPES_CACHE is not None:
        return _RECIPES_CACHE
    if not os.path.isfile(RECIPES_PATH):
        _RECIPES_CACHE = []
        return _RECIPES_CACHE
    with open(RECIPES_PATH, "r", encoding="utf-8") as f:
        _RECIPES_CACHE = json.load(f) or []
    return _RECIPES_CACHE

# ---------------- Parsing ----------------

_GREET_RE = re.compile(r"^\s*(hi|hello|hey)\s*[!.]*\s*$", re.I)
_NONVEG_RE = re.compile(r"\bnon\s*[-]?\s*veg\b", re.I)
_VEG_RE = re.compile(r"\bveg\b|\bvegetarian\b", re.I)
_MIX_RE = re.compile(r"\b(mix of both|mix|both)\b", re.I)

_SPICY_RE = re.compile(r"\bspicy\b|\bteekha\b|\bmirchi\b|\bhot\b", re.I)

_PROTEIN_RE = re.compile(r"\bprotein\b", re.I)
_LOW_FAT_RE = re.compile(r"\blow\s*fat\b|\bless\s*fat\b|\blean\b|\bless\s*oil\b|\blow\s*oil\b", re.I)

def parse_message(message: str) -> Dict[str, Any]:
    m = (message or "").strip()
    parsed: Dict[str, Any] = {"raw": m}

    if not m:
        parsed["intent"] = "empty"
        return parsed

    if _GREET_RE.match(m):
        parsed["intent"] = "greeting"
        return parsed

    parsed["intent"] = "chat"

    # veg/non-veg/mix preference (order matters: non-veg must win over veg)
    if _MIX_RE.search(m) and ("veg" in m.lower() or "non" in m.lower() or "both" in m.lower()):
        parsed["veg_nonveg"] = "mix"
    elif _NONVEG_RE.search(m):
        parsed["veg_nonveg"] = "non_veg"
    elif _VEG_RE.search(m):
        parsed["veg_nonveg"] = "veg"

    # spice
    if _SPICY_RE.search(m):
        parsed["spice_goal"] = "spicy"

    # health goal
    if _PROTEIN_RE.search(m) and _LOW_FAT_RE.search(m):
        parsed["health_goal"] = "high_protein_low_fat"
    elif _PROTEIN_RE.search(m):
        parsed["health_goal"] = "high_protein"

    return parsed

# ---------------- Recommendation ----------------

_MAP3 = {"low": 0, "medium": 1, "high": 2}

def _score_recipe(r: Dict[str, Any], parsed: Dict[str, Any]) -> float:
    score = 0.0
    if r.get("best_seller") is True:
        score += 1.5

    # spice
    if parsed.get("spice_goal") == "spicy":
        score += _MAP3.get(str(r.get("spice_level", "")).lower(), 0) * 0.6

    # health
    hg = parsed.get("health_goal")
    if hg == "high_protein_low_fat":
        score += _MAP3.get(str(r.get("protein_density", "")).lower(), 0) * 1.2
        score += (2 - _MAP3.get(str(r.get("oil_level", "")).lower(), 1)) * 0.9
        score += (2 - _MAP3.get(str(r.get("calorie_density", "")).lower(), 1)) * 0.6
    elif hg == "high_protein":
        score += _MAP3.get(str(r.get("protein_density", "")).lower(), 0) * 1.0

    # faster is slightly better
    try:
        pt = int(r.get("prep_time_minutes") or 0)
        if pt:
            score += max(0, 20 - pt) / 20 * 0.5
    except Exception:
        pass

    return score

def recommend(recipes: List[Dict[str, Any]], parsed: Dict[str, Any], limit: int = 3) -> List[Dict[str, Any]]:
    pref = parsed.get("veg_nonveg")
    filtered = []
    for r in recipes:
        v = str(r.get("veg_nonveg", "")).lower()
        if pref == "veg" and v != "veg":
            continue
        if pref == "non_veg" and v == "veg":
            continue
        filtered.append(r)

    ranked = sorted(filtered, key=lambda r: (_score_recipe(r, parsed), str(r.get("id"))), reverse=True)
    return ranked[:limit]

def to_card(r: Dict[str, Any]) -> Dict[str, Any]:
    tags: List[str] = []
    for k in ["spice_level", "protein_density", "health_positioning", "cuisine_style"]:
        v = r.get(k)
        if v:
            tags.append(str(v))
    if r.get("best_seller") is True:
        tags.append("best_seller")

    return {
        "id": r.get("id"),
        "name": r.get("name"),
        "is_veg": (str(r.get("veg_nonveg", "")).lower() == "veg"),
        "cook_time_mins": r.get("prep_time_minutes"),
        "tags": tags[:6],
    }

# ---------------- Copy helpers ----------------

def _human_summary(parsed: Dict[str, Any], cards: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    if parsed.get("health_goal") == "high_protein_low_fat":
        parts.append("Got it — higher protein, lower fat / lighter options.")
    elif parsed.get("health_goal") == "high_protein":
        parts.append("Got it — focusing on higher protein options.")
    else:
        parts.append("Got it.")

    if parsed.get("spice_goal") == "spicy":
        parts.append("Keeping it spicy.")

    parts.append("Here are a few picks:")
    return " ".join(parts)

def _one_followup(parsed: Dict[str, Any]) -> str:
    """
    Exactly-one follow-up question policy.
    Priority:
      1) LLM interpreter missing_one.key (if present)
      2) Legacy heuristic fallback
    """
    missing = (parsed.get("missing_one") or {})
    key = (missing.get("key") or "NONE")

    if key == "SERVINGS":
        return "For 2 people or 4?"
    if key == "PROTEIN_MODE":
        return "Veg, non-veg, or a mix?"
    if key == "SPICE_LEVEL":
        return "Spice preference — mild or spicy?"
    if key == "ALLERGIES":
        return "Any allergies I should avoid? (nuts/dairy/gluten/egg)"
    if key == "TIME_BUDGET_MINS":
        return "How much time do you want to spend — 10 mins or 15+?"
    if key == "BUDGET_AED":
        return "Any budget cap for the week?"
    if key == "DIETARY_JAIN":
        return "Should I keep it Jain (no onion/garlic)?"

    # Legacy fallback
    pref = parsed.get("veg_nonveg")
    if pref is None:
        return "Veg, non-veg, or a mix?"
    if pref in ("veg", "non_veg"):
        return "Spice preference — mild or spicy?"
    return "Any preference — chicken, seafood, or mix is fine?"

# ---------------- Main handler ----------------

def handle_message(message: str, session_state: Dict[str, Any], debug: bool = True) -> Dict[str, Any]:
    # Deterministic parse first (never fails)
    parsed = parse_message(message)

    # Phase 0.5 interpreter overlay (safe fallback if not configured)
    minimal_context = (session_state.get("memory") or {})
    interp, interp_trace = interpret_with_llm(message, minimal_context=minimal_context)
    if interp:
        parsed = map_interpreter_to_phase0(parsed, interp)
    else:
        # ensure field exists for follow-up logic
        parsed.setdefault("missing_one", {"key": "NONE", "reason": ""})

    # Single source of truth for turn counter: engine only
    turn = int(session_state.get("turn", 0)) + 1
    session_state["turn"] = turn

    # Lightweight lead capture (deterministic heuristics)
    # - phone: 8-15 digits after stripping spaces/+/- (UAE/India friendly)
    # - email: contains @ and a dot after
    try:
        msg = message.strip()
        # email
        if "@" in msg and "." in msg.split("@")[-1]:
            mem = session_state.get("memory") or {}
            if not mem.get("lead_email"):
                mem["lead_email"] = msg
                session_state["memory"] = mem
                parsed["lead_captured"] = "email"
        # phone
        digits = re.sub(r"[^0-9]", "", msg)
        if 8 <= len(digits) <= 15:
            mem = session_state.get("memory") or {}
            if not mem.get("lead_phone"):
                mem["lead_phone"] = digits
                session_state["memory"] = mem
                parsed["lead_captured"] = "phone"
    except Exception:
        pass


    # Merge simple memory
    mem = session_state.get("memory", {})
    for k in ("veg_nonveg", "spice_goal", "health_goal"):
        if parsed.get(k):
            mem[k] = parsed[k]
        elif mem.get(k):
            parsed[k] = mem[k]
    session_state["memory"] = mem

    recipes = load_recipes()

    # Greeting
    if parsed.get("intent") == "greeting":
        reply = "Hey — tell me what you’re craving (veg/non-veg, spicy/mild, comfort/light) and I’ll suggest the best picks."
        out = {
            "assistant_json_version": ASSISTANT_JSON_VERSION,
            "engine_version": ENGINE_VERSION,
            "build_id": BUILD_ID,
            "route": "chat",
            "reply_text": reply,
            "final_reply": present_response(route="chat", parsed=parsed, cards=[], turn=turn, memory=mem, base_reply=reply, base_followup="Veg, non-veg, or a mix?")["final_reply"],
            "follow_up_question": (present_response(route="chat", parsed=parsed, cards=[], turn=turn, memory=mem, base_reply=reply, base_followup="Veg, non-veg, or a mix?")["follow_up_question"]),
            "dish_cards": [],
            "faq_suggestions": FAQ_SUGGESTIONS_DEFAULT,
            "escape_options": ESCAPE_OPTIONS,
            "suggested_actions": ["show best sellers", "show menu slice"],
            "debug": {"parsed": parsed, "turn": turn, "memory": mem, "interpreter": interp_trace, "phase0_2_loaded": phase0_2_decider is not None} if debug else None,
        }
        return enforce_contract(out)

    # Recommend when we have any signal
    cards: List[Dict[str, Any]] = []
    if recipes and (parsed.get("veg_nonveg") or parsed.get("spice_goal") or parsed.get("health_goal")):
        picks = recommend(recipes, parsed, limit=3)
        cards = [to_card(r) for r in picks]

    # Phase0_2 control-plane (optional)
    decision = None
    if phase0_2_decider is not None:
        signals = {
            "turn": turn,
            "has_cards": bool(cards),
            "veg_pref": parsed.get("veg_nonveg"),
            "spice_goal": parsed.get("spice_goal"),
            "health_goal": parsed.get("health_goal"),
            "conversation_state": "RECOMMEND" if cards else "CHAT",
            "empathy_level": 1 if parsed.get("health_goal") else 0,
        }
        decision = phase0_2_decider(signals)

    if cards:
        reply = _human_summary(parsed, cards)
        follow = _one_followup(parsed)

        pres = present_response(
            route="recommend",
            parsed=parsed,
            cards=cards,
            turn=turn,
            memory=mem,
            base_reply=reply,
            base_followup=follow
        )
        out = {
            "assistant_json_version": ASSISTANT_JSON_VERSION,
            "engine_version": ENGINE_VERSION,
            "build_id": BUILD_ID,
            "route": "recommend",
            "reply_text": reply,
            "final_reply": present_response(route="chat", parsed=parsed, cards=[], turn=turn, memory=mem, base_reply=reply, base_followup="Veg, non-veg, or a mix?")["final_reply"],
            "follow_up_question": follow,
            "dish_cards": cards,
            "faq_suggestions": [],
            "escape_options": ESCAPE_OPTIONS,
            "suggested_actions": [],
            "debug": {"parsed": parsed, "turn": turn, "memory": mem, "phase0_2_decision": decision, "interpreter": interp_trace} if debug else None,
        }
        return enforce_contract(out)

    # Fallback chat
    follow = _one_followup(parsed)
    reply = "Tell me what you feel like eating — veg/non-veg + spicy/mild — and I’ll suggest 2–3 perfect options."

    pres = present_response(
        route="chat",
        parsed=parsed,
        cards=[],
        turn=turn,
        memory=mem,
        base_reply=reply,
        base_followup=follow
    )
    out = {
        "assistant_json_version": ASSISTANT_JSON_VERSION,
        "engine_version": ENGINE_VERSION,
        "build_id": BUILD_ID,
        "route": "chat",
        "reply_text": reply,
        "final_reply": present_response(route="chat", parsed=parsed, cards=[], turn=turn, memory=mem, base_reply=reply, base_followup="Veg, non-veg, or a mix?")["final_reply"],
        "follow_up_question": follow,
        "dish_cards": [],
        "faq_suggestions": FAQ_SUGGESTIONS_DEFAULT,
        "escape_options": ESCAPE_OPTIONS,
        "suggested_actions": ["show best sellers", "show menu slice"],
        "debug": {"parsed": parsed, "turn": turn, "memory": mem, "phase0_2_decision": decision, "interpreter": interp_trace} if debug else None,
    }
    return enforce_contract(out)
