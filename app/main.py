"""Lolo Popo API: customer agent, merchant growth agent, admin."""
from __future__ import annotations

import os
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from fastapi import Body, FastAPI, File, Form, HTTPException, Response, UploadFile  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from . import agent, merchant, merchant_agent, store  # noqa: E402

STATIC = Path(__file__).resolve().parent.parent / "static"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_IMAGES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}

app = FastAPI(title="Lolo Popo")
app.mount("/static", StaticFiles(directory=STATIC), name="static")
SAMPLES = STATIC.parent / "samples"
SAMPLES.mkdir(exist_ok=True)  # demo bills from scripts/make_sample_bills.py
app.mount("/samples", StaticFiles(directory=SAMPLES), name="samples")

# in-memory conversations: session_id -> (customer_id, history)
SESSIONS: dict[str, tuple[str, list]] = {}


def _ai_error(e: Exception) -> str:
    code = getattr(e, "code", None)
    if code == 403:
        return "The Gemini API is not enabled for this API key's Google Cloud project. Enable it, then try again."
    if code in (400, 401):
        return "The Gemini API key was rejected. Check GEMINI_API_KEY in .env."
    return f"The AI service returned an error ({code}). Please try again."


def _trim(history: list, keep: int = 40) -> list:
    """Cut old turns, but only at a plain user-text message so tool call/response pairs stay intact."""
    if len(history) <= keep:
        return history
    for i in range(len(history) - keep, len(history)):
        c = history[i]
        if c.role == "user" and c.parts and c.parts[0].text is not None:
            return history[i:]
    return history[-keep:]


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "model": agent.MODEL, "using": agent._preferred,
            "fallbacks": agent.FALLBACKS, "key_set": bool(os.getenv("GEMINI_API_KEY"))}


@app.get("/api/customers")
def customers() -> list[dict]:
    return store.list_rows("customers")


@app.get("/api/meta")
def meta() -> dict:
    return {"tiers": store.TIERS, "categories": store.CATEGORIES, "offer_types": store.OFFER_TYPES,
            "cities": store.CITIES, "days": store.DAYS,
            "merchants": [{"id": m["id"], "name": m["name"], "city": m["city"], "category": m["category"]}
                          for m in store.MERCHANTS],
            "areas": {city: sorted({x["area"] for x in store.CUSTOMERS + store.MERCHANTS if x["city"] == city})
                      for city in store.CITIES},
            "interests": sorted({t for c in store.CUSTOMERS for t in c["interests"]})}


@app.get("/api/dashboard")
def dashboard() -> dict:
    return store.dashboard()


@app.get("/api/rewards")
def rewards() -> list[dict]:
    return store.reward_log()


def _table_or_404(table: str) -> str:
    if table not in store.TABLES:
        raise HTTPException(404, "unknown table")
    return table


@app.get("/api/admin/{table}")
def list_rows(table: str) -> list[dict]:
    return store.list_rows(_table_or_404(table))


@app.post("/api/admin/{table}", status_code=201)
def create_row(table: str, data: dict = Body(...)) -> dict:
    try:
        return store.create_row(_table_or_404(table), data)
    except store.ValidationError as e:
        raise HTTPException(422, str(e)) from None


@app.put("/api/admin/{table}/{row_id}")
def update_row(table: str, row_id: str, data: dict = Body(...)) -> dict:
    try:
        return store.update_row(_table_or_404(table), row_id, data)
    except store.ValidationError as e:
        raise HTTPException(422, str(e)) from None
    except KeyError:
        raise HTTPException(404, "not found") from None


@app.delete("/api/admin/{table}/{row_id}", status_code=204)
def delete_row(table: str, row_id: str) -> Response:
    try:
        store.delete_row(_table_or_404(table), row_id)
    except store.ValidationError as e:
        raise HTTPException(409, str(e)) from None
    except KeyError:
        raise HTTPException(404, "not found") from None
    for sid in [s for s, (cid, _) in SESSIONS.items() if cid == row_id]:
        SESSIONS.pop(sid, None)
    return Response(status_code=204)


@app.post("/api/reset", status_code=204)
def reset() -> Response:
    """Demo helper: restore seed data and clear points, bills and interests."""
    import shutil
    shutil.rmtree(store.RUNTIME, ignore_errors=True)
    store.reload(from_seed=True)
    SESSIONS.clear()
    MERCHANT_SESSIONS.clear()
    return Response(status_code=204)


@app.post("/api/chat")
async def chat(customer_id: str = Form(...), message: str = Form(""),
               session_id: str = Form(""), image: UploadFile | None = File(None)) -> dict:
    if store.get_customer(customer_id) is None:
        raise HTTPException(404, "unknown customer")
    img, mime = None, None
    if image is not None and image.filename:
        mime = image.content_type or "image/jpeg"
        if mime not in ALLOWED_IMAGES:
            raise HTTPException(415, "send a JPG, PNG, WEBP or HEIC photo")
        img = await image.read()
        if len(img) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "photo too large (max 8 MB)")
    if not message and not img:
        raise HTTPException(400, "empty message")

    if not session_id or session_id not in SESSIONS or SESSIONS[session_id][0] != customer_id:
        session_id = uuid.uuid4().hex
        SESSIONS[session_id] = (customer_id, [])
    _, history = SESSIONS[session_id]
    try:
        reply, trace, history = agent.chat(customer_id, history, message, img, mime)
    except KeyError:
        raise HTTPException(500, "GEMINI_API_KEY is not set - copy .env.example to .env") from None
    except agent.AIBusy:
        raise HTTPException(503, "The AI is very busy right now. Please try again in a few seconds.") from None
    except agent.genai_errors.APIError as e:
        raise HTTPException(502, _ai_error(e)) from None
    SESSIONS[session_id] = (customer_id, _trim(history))
    return {"session_id": session_id, "reply": reply, "trace": trace, "model": agent._preferred,
            "customer": store.get_customer(customer_id)}


# ---------- Theme 02: merchant growth ----------

MERCHANT_SESSIONS: dict[str, tuple[str, list]] = {}


def _merchant_or_404(mid: str) -> str:
    if mid not in store.MERCHANT_BY_ID:
        raise HTTPException(404, "unknown merchant")
    return mid


@app.get("/api/overview")
def overview() -> dict:
    return {**store.dashboard(), **merchant.network_overview()}


@app.get("/api/merchants/{mid}/insights")
def merchant_insights(mid: str) -> dict:
    return merchant.insights(_merchant_or_404(mid))


@app.get("/api/merchants/{mid}/audience")
def merchant_audience(mid: str, interest: str = "", area: str = "", tier: str = "") -> dict:
    r = merchant.find_audience(_merchant_or_404(mid), interest or None, area or None, tier or None)
    r.pop("_ids", None)
    return r


@app.get("/api/campaigns")
def campaigns(merchant_id: str = "") -> list[dict]:
    return merchant.list_campaigns(merchant_id or None)


@app.post("/api/campaigns", status_code=201)
def create_campaign(data: dict = Body(...)) -> dict:
    mid = _merchant_or_404(str(data.get("merchant_id", "")))
    keep = {"title", "message_en", "message_ur", "discount_pct", "interest", "area", "tier", "partner_id", "channel"}
    try:
        return merchant.draft_campaign(mid, **{k: (v or None) if k in {"interest", "area", "tier", "partner_id"} else v
                                             for k, v in data.items() if k in keep})
    except store.ValidationError as e:
        raise HTTPException(422, str(e)) from None


@app.post("/api/campaigns/{cid}/{status}")
def campaign_status(cid: str, status: str) -> dict:
    try:
        return merchant.set_campaign_status(cid, {"approve": "approved", "pause": "paused", "draft": "draft"}.get(status, status))
    except store.ValidationError as e:
        raise HTTPException(422, str(e)) from None
    except KeyError:
        raise HTTPException(404, "not found") from None


@app.delete("/api/campaigns/{cid}", status_code=204)
def campaign_delete(cid: str) -> Response:
    try:
        merchant.delete_campaign(cid)
    except KeyError:
        raise HTTPException(404, "not found") from None
    return Response(status_code=204)


@app.post("/api/merchant-chat")
def merchant_chat(data: dict = Body(...)) -> dict:
    mid = _merchant_or_404(str(data.get("merchant_id", "")))
    message = str(data.get("message", "")).strip()
    if not message:
        raise HTTPException(400, "empty message")
    sid = str(data.get("session_id", ""))
    if not sid or sid not in MERCHANT_SESSIONS or MERCHANT_SESSIONS[sid][0] != mid:
        sid = uuid.uuid4().hex
        MERCHANT_SESSIONS[sid] = (mid, [])
    try:
        reply, trace, history = merchant_agent.chat(mid, MERCHANT_SESSIONS[sid][1], message)
    except KeyError:
        raise HTTPException(500, "GEMINI_API_KEY is not set - copy .env.example to .env") from None
    except agent.AIBusy:
        raise HTTPException(503, "The AI is very busy right now. Please try again in a few seconds.") from None
    except agent.genai_errors.APIError as e:
        raise HTTPException(502, _ai_error(e)) from None
    MERCHANT_SESSIONS[sid] = (mid, _trim(history))
    return {"session_id": sid, "reply": reply, "trace": trace, "model": agent._preferred}
