
"""
Phase 0.5+: Presenter layer
- Takes deterministic executor output (cards + parsed state + turn) and produces:
  - human reply (short)
  - exactly ONE follow-up question
  - optional conversion nudge + lead capture hint
Safety: presenter NEVER selects dishes. It only writes copy around executor results.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

def _short_card_names(cards: List[Dict[str, Any]], max_n: int = 3) -> str:
    names = []
    for c in cards[:max_n]:
        n = c.get("name") or c.get("title") or ""
        if n:
            names.append(n)
    return ", ".join(names)

def choose_one_question(primary: str, secondary: str) -> str:
    p = (primary or "").strip()
    if p:
        return p
    return (secondary or "").strip()

def present_response(
    *,
    route: str,
    parsed: Dict[str, Any],
    cards: List[Dict[str, Any]],
    turn: int,
    memory: Dict[str, Any],
    base_reply: str,
    base_followup: str
) -> Dict[str, Any]:
    """
    Returns dict with:
      - final_reply
      - follow_up_question
      - lead_capture_hint (optional dict or None)
      - suggested_next_step (optional dict or None)
    """
    lead_capture_hint = None
    suggested_next_step = None

    # Funnel signals
    has_cards = bool(cards)
    phone = (memory or {}).get("lead_phone")
    email = (memory or {}).get("lead_email")
    name = (memory or {}).get("lead_name")

    # Determine if the user's message looks like they provided lead details (very light heuristic)
    # Note: actual extraction can be upgraded later; for now we keep it deterministic and safe.
    # If user typed something like "my number is ..." we store in memory in engine reducer (future step).
    # Here we only decide whether to ASK.
    should_ask_lead = (has_cards and not phone and turn >= 4)

    # Human copy around cards
    if has_cards:
        dish_list = _short_card_names(cards, 3)
        spice = parsed.get("spice_goal")
        hg = parsed.get("health_goal")
        vibe_bits = []
        if spice == "spicy":
            vibe_bits.append("spicy")
        elif spice == "mild":
            vibe_bits.append("mild")
        if hg == "high_protein":
            vibe_bits.append("high-protein")
        elif hg == "low_fat":
            vibe_bits.append("lighter")
        vibe = " / ".join(vibe_bits) if vibe_bits else None

        if vibe:
            final_reply = f"Got it — {vibe}. Here are 3 solid picks: {dish_list}."
        else:
            final_reply = f"Cool — here are 3 strong picks for tonight: {dish_list}."
    else:
        final_reply = base_reply.strip() or "Tell me what you’re craving and I’ll suggest 2–3 perfect options."

    # Lead-gen nudge (must be exactly ONE question per turn overall)
    lead_question = ""
    if should_ask_lead:
        lead_question = "Want me to WhatsApp the shortlist + checkout link? Share your number."
        lead_capture_hint = {"type": "phone", "reason": "whatsapp_shortlist"}

    # Ensure exactly one question: prefer missing-one followup, else lead question
    follow_up_question = choose_one_question(base_followup, lead_question)

    # If we used missing-one, keep conversion nudge inside reply (not as a second question)
    if has_cards and follow_up_question == base_followup and base_followup:
        # Light nudge without being a question
        suggested_next_step = {"type": "checkout_nudge", "text": "If you like one, I can help you add it to your weekly box."}

    return {
        "final_reply": final_reply,
        "follow_up_question": follow_up_question,
        "lead_capture_hint": lead_capture_hint,
        "suggested_next_step": suggested_next_step,
    }
