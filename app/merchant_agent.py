"""Theme 02 growth agent: Gemini picks analytics tools; code computes every number; humans approve campaigns."""
from __future__ import annotations

import json
from typing import Any

from google.genai import types

from . import merchant, store
from .agent import MAX_STEPS, S, _fn, generate

SYSTEM = """You are the Lolo Popo Growth Agent for merchants on the Bogo Liv lifestyle offers platform in Pakistan.
You help one merchant ({name}, a {category} in {area}, {city}) acquire customers, understand its audience, and run campaigns.

Rules:
- Reply in the user's language (English or Roman Urdu). Max 5 short lines, then ONE line starting with "Next:" with one concrete action.
- Every number must come from a tool result. Never calculate or guess.
- Never reveal or invent individual customer names; talk in segments and counts.
- For acquisition, use find_audience (it excludes current customers) and partner_ideas for joint campaigns with nearby
  non-competing merchants (e.g. restaurant + salon + retail).
- When asked to create a campaign, call draft_campaign with an English message AND a Roman Urdu message.
  Discounts are capped at 50% by code. The campaign is saved as a DRAFT: tell the merchant to approve it in the
  Campaigns panel. You can never approve or send it yourself."""

TOOLS = types.Tool(function_declarations=[
    _fn("merchant_stats", "Visits, revenue, average bill, weekly trend, busiest weekdays, tier mix, top offers (90 days).", {}, []),
    _fn("customer_segments", "Counts of new, regular, lapsed and big-spender customers.", {}, []),
    _fn("compare_to_area", "How this merchant ranks against same-category merchants in its city.", {}, []),
    _fn("find_audience", "Size and breakdown of potential NEW customers in the city by interest, area, tier.",
        {"interest": {"type": "string", "description": "e.g. sushi, coffee, haircut; omit to use this category's interests"},
         "area": S, "tier": {"type": "string", "enum": store.TIERS}}, []),
    _fn("partner_ideas", "Nearby non-competing merchants sharing customers: joint campaign candidates.", {}, []),
    _fn("draft_campaign", "Save a campaign DRAFT for the merchant to approve.",
        {"title": S, "message_en": S, "message_ur": {"type": "string", "description": "Roman Urdu version"},
         "discount_pct": {"type": "number", "description": "0-50"}, "interest": S, "area": S,
         "tier": {"type": "string", "enum": store.TIERS}, "partner_id": S,
         "channel": {"type": "string", "enum": ["push", "sms", "whatsapp", "in_app"]}},
        ["title", "message_en", "message_ur"]),
])


def run_tool(name: str, args: dict[str, Any], mid: str) -> Any:
    try:
        if name == "merchant_stats":
            s = merchant.merchant_stats(mid)
            s["weekly"] = s["weekly"][-6:]  # keep the prompt small
            return s
        if name == "customer_segments":
            return merchant.customer_segments(mid)
        if name == "compare_to_area":
            return merchant.compare_to_area(mid)
        if name == "find_audience":
            r = merchant.find_audience(mid, args.get("interest"), args.get("area"), args.get("tier"))
            r.pop("_ids", None)
            return r
        if name == "partner_ideas":
            return merchant.partner_ideas(mid)
        if name == "draft_campaign":
            keep = {"title", "message_en", "message_ur", "discount_pct", "interest", "area", "tier", "partner_id", "channel"}
            return merchant.draft_campaign(mid, **{k: v for k, v in args.items() if k in keep})
    except store.ValidationError as e:
        return {"error": str(e)}
    return {"error": f"unknown tool {name}"}


def chat(mid: str, history: list[types.Content], message: str) -> tuple[str, list[dict], list[types.Content]]:
    m = merchant._merchant(mid)
    trace: list[dict] = []
    history = [*history, types.Content(role="user", parts=[types.Part.from_text(text=message)])]
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM.format(**m), tools=[TOOLS], temperature=0.4,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True))
    for _ in range(MAX_STEPS):
        resp = generate(contents=history, config=config)
        cand = resp.candidates[0].content
        history.append(cand)
        calls = [p.function_call for p in (cand.parts or []) if p.function_call]
        if not calls:
            return (resp.text or "").strip(), trace, history
        parts = []
        for call in calls:
            args = dict(call.args or {})
            result = run_tool(call.name, args, mid)
            trace.append({"tool": call.name, "args": args, "result": result})
            parts.append(types.Part.from_function_response(name=call.name, response={"result": json.loads(json.dumps(result, default=str))}))
        history.append(types.Content(role="user", parts=parts))
    return "Sorry, I got stuck. Please try again.", trace, history
