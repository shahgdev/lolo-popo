"""Gemini agent loop: the model picks tools, Python runs them."""
from __future__ import annotations

import json
import os
from datetime import date
from typing import Any

from google import genai
from google.genai import types
from pydantic import BaseModel

from . import store

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
MAX_STEPS = 8

SYSTEM = """You are Liv Copilot, the assistant inside the Bogo Liv lifestyle offers app in Pakistan.
Members get buy-one-get-one (BOGO) and discount offers at partner merchants, by tier (classic, gold, platinum).

Rules:
- Reply in the language the user writes in: English, Urdu, or Roman Urdu.
- Keep replies to 3-4 short lines. Prices in PKR.
- Every number you state (points, totals, savings, prices) MUST come from a tool result. Never calculate or guess.
- Recommend at most 3 offers, always via search_offers.
- When the user sends a bill photo, the bill has already been read for you (see BILL_READ). Call validate_bill, and if valid call give_reward with the same values, then suggest up to 3 offers at or near that merchant's category with search_offers.
- If the bill was unreadable, ask for a clearer photo. Never invent a total.
- If validation fails, explain the reason kindly in one line.
- When the user reveals a preference (cuisine, budget, occasion), call save_interest with a short tag.
Today is {today} ({weekday}). The current customer id is {customer_id}."""


class BillRead(BaseModel):
    readable: bool
    merchant_name: str = ""
    date: str = ""          # YYYY-MM-DD
    total: float = 0
    bill_number: str = ""
    currency: str = "PKR"


BILL_PROMPT = """Read this restaurant/retail bill. Extract the merchant name as printed, the bill date as YYYY-MM-DD,
the FINAL total payable (after tax, as a number with no commas), and the bill/invoice/order number.
If the image is not a bill, or the total is not clearly legible, set readable=false. Never guess a total."""

_client: genai.Client | None = None


def client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    return _client


def read_bill(image: bytes, mime_type: str) -> dict[str, Any]:
    """Gemini vision -> structured JSON. The model reads; code validates later."""
    resp = client().models.generate_content(
        model=MODEL,
        contents=[types.Part.from_bytes(data=image, mime_type=mime_type), BILL_PROMPT],
        config=types.GenerateContentConfig(
            response_mime_type="application/json", response_schema=BillRead, temperature=0),
    )
    try:
        return BillRead.model_validate_json(resp.text).model_dump()
    except Exception:  # noqa: BLE001 - malformed output means unreadable
        return BillRead(readable=False).model_dump()


# ---------- tool declarations ----------

def _fn(name: str, description: str, properties: dict, required: list[str]) -> types.FunctionDeclaration:
    return types.FunctionDeclaration(
        name=name, description=description,
        parameters_json_schema={"type": "object", "properties": properties, "required": required},
    )


S = {"type": "string"}
N = {"type": "number"}

TOOLS = types.Tool(function_declarations=[
    _fn("get_customer", "Get the current customer's profile: name, tier, city, area, interests, points.", {}, []),
    _fn("search_offers", "Find up to 3 offers the customer is eligible for (tier and day are enforced in code).",
        {"category": {"type": "string", "enum": ["restaurant", "cafe", "salon", "retail", "fitness"]},
         "area": S, "day": {"type": "string", "description": "mon..sun; defaults to today"},
         "max_bill": {"type": "integer", "description": "budget in PKR"},
         "keyword": {"type": "string", "description": "e.g. sushi, coffee, haircut"}}, []),
    _fn("get_savings", "The customer's savings, spend and redemptions in the last 90 days.", {}, []),
    _fn("validate_bill", "Check a bill against partner, date, minimum and duplicate rules.",
        {"merchant_name": S, "bill_date": S, "total": N, "bill_number": S},
        ["merchant_name", "bill_date", "total", "bill_number"]),
    _fn("give_reward", "Credit cashback points for a VALID bill. Re-validates internally.",
        {"merchant_name": S, "bill_date": S, "total": N, "bill_number": S},
        ["merchant_name", "bill_date", "total", "bill_number"]),
    _fn("save_interest", "Remember a preference the customer revealed, as a short tag.", {"tag": S}, ["tag"]),
])


def run_tool(name: str, args: dict[str, Any], customer_id: str) -> Any:
    if name == "get_customer":
        return store.get_customer(customer_id)
    if name == "search_offers":
        return store.search_offers(customer_id, **{k: v for k, v in args.items()
                                                   if k in {"category", "area", "day", "max_bill", "keyword"}})
    if name == "get_savings":
        return store.get_savings(customer_id)
    if name == "validate_bill":
        return store.validate_bill(**args)
    if name == "give_reward":
        return store.give_reward(customer_id, **args)
    if name == "save_interest":
        return store.save_interest(customer_id, args.get("tag", ""))
    return {"error": f"unknown tool {name}"}


# ---------- chat loop ----------

def chat(customer_id: str, history: list[types.Content], message: str,
         image: bytes | None = None, mime_type: str | None = None) -> tuple[str, list[dict], list[types.Content]]:
    """One user turn. Returns (reply_text, tool_trace, updated_history)."""
    trace: list[dict] = []
    text = message or ""
    if image:
        bill = read_bill(image, mime_type or "image/jpeg")
        trace.append({"tool": "read_bill", "args": {}, "result": bill})
        text = f"{text}\n\nBILL_READ: {json.dumps(bill)}".strip()

    history = [*history, types.Content(role="user", parts=[types.Part.from_text(text=text)])]
    today = date.today()
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM.format(today=today.isoformat(), weekday=today.strftime("%A"),
                                         customer_id=customer_id),
        tools=[TOOLS],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        temperature=0.4,
    )
    for _ in range(MAX_STEPS):
        resp = client().models.generate_content(model=MODEL, contents=history, config=config)
        cand = resp.candidates[0].content
        history.append(cand)
        calls = [p.function_call for p in (cand.parts or []) if p.function_call]
        if not calls:
            return (resp.text or "").strip(), trace, history
        parts = []
        for call in calls:
            args = dict(call.args or {})
            result = run_tool(call.name, args, customer_id)
            trace.append({"tool": call.name, "args": args, "result": result})
            parts.append(types.Part.from_function_response(name=call.name, response={"result": result}))
        history.append(types.Content(role="user", parts=parts))
    return "Sorry, I got stuck. Please try again.", trace, history
