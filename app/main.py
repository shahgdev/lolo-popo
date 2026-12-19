"""FastAPI server: one chat endpoint plus a static page."""
from __future__ import annotations

import os
import uuid
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from fastapi import FastAPI, File, Form, HTTPException, UploadFile  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402

from . import agent, store  # noqa: E402

STATIC = Path(__file__).resolve().parent.parent / "static"
MAX_IMAGE_BYTES = 8 * 1024 * 1024
ALLOWED_IMAGES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}

app = FastAPI(title="Liv Copilot")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

# in-memory conversations: session_id -> (customer_id, history)
SESSIONS: dict[str, tuple[str, list]] = {}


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
    return {"ok": True, "model": agent.MODEL, "key_set": bool(os.getenv("GEMINI_API_KEY"))}


@app.get("/api/customers")
def customers() -> list[dict]:
    return [store.get_customer(c["id"]) for c in store.CUSTOMERS[:12]]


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
    SESSIONS[session_id] = (customer_id, _trim(history))
    return {"session_id": session_id, "reply": reply, "trace": trace,
            "customer": store.get_customer(customer_id)}
