# Liv Copilot: AI agent for Bogo Liv

DevFest Pakistan '26 buildathon, Theme 01 (smarter customer experiences).

**Snap a bill → it gets validated → you earn points → you get your top 3 offers.** Chat works in English or Roman Urdu.
Gemini decides which tools to call, and Python does every check and every calculation.

See [PLAN.md](PLAN.md) for the full product, architecture and demo plan.

## Run it

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt   # slow network? `uv pip install -r requirements.txt` is much faster
copy .env.example .env        # then paste your GEMINI_API_KEY into .env
python scripts/seed_data.py   # regenerates data/*.json (seeded, reproducible)
.\.venv\Scripts\uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000.

## Tests

```powershell
.\.venv\Scripts\pytest -q
```

## Layout

- `app/store.py`: data and business rules (validation, points, offer filtering). No AI here.
- `app/agent.py`: Gemini tool-calling loop, plus bill reading with vision and structured JSON output.
- `app/main.py`: FastAPI with `/api/chat` and `/api/customers`.
- `static/index.html`: the chat UI, with camera upload, offer cards and a tool trace.
- `scripts/seed_data.py`: mock merchants, offers, customers and redemptions.
