"""Gemini agent loop: the model picks tools, Python runs them."""
from __future__ import annotations

import json
import os
from datetime import date
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

from . import store

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")  # fastest in our 2026-12-19 benchmark
# Tried in order when a model is overloaded (503) or rate-limited (429), so a busy model never stalls the demo.
FALLBACKS = [m.strip() for m in os.getenv(
    "GEMINI_FALLBACKS", "gemini-4-helium,gemini-3.5-flash-lite,gemini-3.6-flash").split(",") if m.strip()]
MAX_STEPS = 8
REQUEST_TIMEOUT_MS = 45_000

SYSTEM = """You are Liv Copilot, the assistant inside the Bogo Liv lifestyle offers app in Pakistan.
Members get buy-one-get-one (BOGO) and discount offers at partner merchants, by tier (classic, gold, platinum).

Rules:
- Reply in the language the user writes in: English, Urdu, or Roman Urdu.
- Keep replies to 3-4 short lines. Prices in PKR.
- Every number you state (points, totals, savings, prices) MUST come from a tool result. Never calculate or guess.
- Recommend at most 3 offers, always via search_offers.
- When the user sends a bill photo, it has ALREADY been read, validated and rewarded by code: see BILL_RESULT.
  Never re-judge it and never claim points yourself. Report BILL_RESULT exactly: if rewarded, state the points and
  new balance, then suggest up to 3 offers with search_offers. If rejected, give the reasons kindly in one line.
  If unreadable, ask for a clearer, flatter photo. Never invent a total.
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


_preferred: str | None = None  # last model that answered; tried first next time


class AIBusy(RuntimeError):
    """Every model in the chain was overloaded or unreachable."""


def client() -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(
            api_key=os.environ["GEMINI_API_KEY"],
            # one quick attempt per model; we fail over to the next model instead of retrying for minutes
            http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS,
                                           retry_options=types.HttpRetryOptions(attempts=1)),
        )
    return _client


def generate(**kwargs: Any) -> types.GenerateContentResponse:
    """generate_content with model failover on 429/5xx/timeouts."""
    global _preferred
    chain = list(dict.fromkeys([m for m in [_preferred, MODEL, *FALLBACKS] if m]))
    last: Exception | None = None
    for model in chain:
        try:
            resp = client().models.generate_content(model=model, **kwargs)
            _preferred = model
            return resp
        except genai_errors.APIError as e:
            if e.code in (429, 500, 502, 503, 504):
                last = e
                continue
            raise
        except Exception as e:  # noqa: BLE001 - network/DNS/timeout errors (the SDK's HTTP library varies by version)
            last = e
            continue
    raise AIBusy(f"all Gemini models busy or unreachable: {last}")


def read_bill(image: bytes, mime_type: str) -> dict[str, Any]:
    """Gemini vision -> structured JSON. The model reads; code validates later."""
    resp = generate(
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
         "city": {"type": "string", "description": "defaults to the customer's city"},
         "area": S, "day": {"type": "string", "description": "mon..sun; defaults to today"},
         "max_bill": {"type": "integer", "description": "budget in PKR"},
         "keyword": {"type": "string", "description": "e.g. sushi, coffee, haircut"}}, []),
    _fn("get_savings", "The customer's savings, spend and redemptions in the last 90 days.", {}, []),
    _fn("save_interest", "Remember a preference the customer revealed, as a short tag.", {"tag": S}, ["tag"]),
])


def run_tool(name: str, args: dict[str, Any], customer_id: str) -> Any:
    if name == "get_customer":
        return store.get_customer(customer_id)
    if name == "search_offers":
        return store.search_offers(customer_id, **{k: v for k, v in args.items()
                                                   if k in {"category", "city", "area", "day", "max_bill", "keyword"}})
    if name == "get_savings":
        return store.get_savings(customer_id)
    if name == "save_interest":
        return store.save_interest(customer_id, args.get("tag", ""))
    return {"error": f"unknown tool {name}"}


# ---------- bill pipeline (deterministic: the model never awards points) ----------

def process_bill(customer_id: str, image: bytes, mime_type: str | None, trace: list[dict]) -> dict[str, Any]:
    bill = read_bill(image, mime_type or "image/jpeg")
    trace.append({"tool": "read_bill", "args": {}, "result": bill})
    if not bill["readable"]:
        return {"status": "unreadable"}
    args = {"merchant_name": bill["merchant_name"], "bill_date": bill["date"],
            "total": bill["total"], "bill_number": bill["bill_number"]}
    check = store.validate_bill(**args)
    trace.append({"tool": "validate_bill", "args": args, "result": check})
    if not check["valid"]:
        return {"status": "rejected", "reasons": check["reasons"], "bill": args}
    reward = store.give_reward(customer_id, **args)
    trace.append({"tool": "give_reward", "args": args, "result": reward})
    if not reward["ok"]:
        return {"status": "rejected", "reasons": reward["reasons"], "bill": args}
    return {"status": "rewarded", "points_added": reward["points_added"], "new_balance": reward["new_balance"],
            "merchant": reward["merchant"], "category": store.find_merchant(args["merchant_name"])["category"],
            "total_pkr": args["total"]}


# ---------- chat loop ----------

def chat(customer_id: str, history: list[types.Content], message: str,
         image: bytes | None = None, mime_type: str | None = None) -> tuple[str, list[dict], list[types.Content]]:
    """One user turn. Returns (reply_text, tool_trace, updated_history)."""
    trace: list[dict] = []
    text = message or ""
    if image:
        text = f"{text}\n\nBILL_RESULT: {json.dumps(process_bill(customer_id, image, mime_type, trace))}".strip()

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
        resp = generate(contents=history, config=config)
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
