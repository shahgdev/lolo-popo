"""Data access + business rules. Pure Python: the model never does maths here."""
from __future__ import annotations

import json
import threading
from datetime import date, datetime
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RUNTIME = DATA / "runtime"

TIERS = ["classic", "gold", "platinum"]
TIER_MULTIPLIER = {"classic": 1.0, "gold": 1.5, "platinum": 2.0}
REWARD_RATE = 0.05          # 5% of bill total as points
MAX_BILL_AGE_DAYS = 7
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

_lock = threading.Lock()


def _load(name: str) -> list[dict[str, Any]]:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def _load_runtime(name: str, default: Any) -> Any:
    p = RUNTIME / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def _save_runtime(name: str, value: Any) -> None:
    RUNTIME.mkdir(parents=True, exist_ok=True)
    (RUNTIME / f"{name}.json").write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


MERCHANTS = _load("merchants")
OFFERS = _load("offers")
CUSTOMERS = _load("customers")
REDEMPTIONS = _load("redemptions")
MERCHANT_BY_ID = {m["id"]: m for m in MERCHANTS}


# ---------- customers ----------

def get_customer(customer_id: str) -> dict[str, Any] | None:
    c = next((c for c in CUSTOMERS if c["id"] == customer_id), None)
    if c is None:
        return None
    ledger = _load_runtime("ledger", [])
    earned = sum(e["points"] for e in ledger if e["customer_id"] == customer_id)
    interests = _load_runtime("interests", [])
    extra = [i["tag"] for i in interests if i["customer_id"] == customer_id]
    return {**c, "points": c["points"] + earned,
            "interests": list(dict.fromkeys(c["interests"] + extra))}


# ---------- offers ----------

def search_offers(customer_id: str, category: str | None = None, area: str | None = None,
                  day: str | None = None, max_bill: int | None = None,
                  keyword: str | None = None, limit: int = 3) -> list[dict[str, Any]]:
    """Filter in code: tier eligibility + day + category + budget. Returns <= limit offers."""
    c = get_customer(customer_id)
    if c is None:
        return []
    rank = TIERS.index(c["tier"])
    day = (day or DAYS[date.today().weekday()]).lower()[:3]
    out = []
    for o in OFFERS:
        m = MERCHANT_BY_ID[o["merchant_id"]]
        if TIERS.index(o["tier"]) > rank:
            continue
        if day not in o["days"]:
            continue
        if category and m["category"] != category.lower():
            continue
        if max_bill and o["typical_bill"] > max_bill:
            continue
        score = 0.0
        if m["city"] == c["city"]:
            score += 2
        if area and m["area"].lower() == area.lower():
            score += 2
        elif m["area"] == c["area"] and m["city"] == c["city"]:
            score += 1
        text = f'{o["title"]} {m["name"]} {m["category"]}'.lower()
        if keyword and keyword.lower() in text:
            score += 3
        score += sum(1 for i in c["interests"] if i.split()[0] in text)
        if o["type"] == "bogo":
            score += 0.5
        out.append((score, o, m))
    out.sort(key=lambda t: (-t[0], t[1]["typical_bill"]))
    return [{
        "offer_id": o["id"], "title": o["title"], "type": o["type"], "tier": o["tier"],
        "merchant": m["name"], "category": m["category"], "city": m["city"], "area": m["area"],
        "valid_days": o["days"], "typical_bill_pkr": o["typical_bill"],
        "estimated_saving_pkr": _estimate_saving(o),
    } for _, o, m in out[:limit]]


def _estimate_saving(o: dict[str, Any]) -> int:
    if o["type"] == "bogo":
        return o["typical_bill"] // 2
    if o["type"] == "percent_off":
        return o["typical_bill"] * o["value"] // 100
    return 400


# ---------- bills ----------

def find_merchant(name: str) -> dict[str, Any] | None:
    """Fuzzy match the name printed on a bill to a partner merchant."""
    name = (name or "").lower().strip()
    best, best_score = None, 0.0
    for m in MERCHANTS:
        s = SequenceMatcher(None, name, m["name"].lower()).ratio()
        if m["name"].lower() in name or name in m["name"].lower():
            s = max(s, 0.9)
        if s > best_score:
            best, best_score = m, s
    return best if best_score >= 0.6 else None


def validate_bill(merchant_name: str, bill_date: str, total: float, bill_number: str,
                  today: date | None = None) -> dict[str, Any]:
    """Every rule is checked in code. Returns {valid, reasons[], merchant?}."""
    today = today or date.today()
    reasons: list[str] = []
    m = find_merchant(merchant_name)
    if m is None:
        reasons.append(f"'{merchant_name}' is not a Bogo Liv partner merchant")
    try:
        d = datetime.strptime(bill_date, "%Y-%m-%d").date()
        age = (today - d).days
        if age < 0:
            reasons.append("bill date is in the future")
        elif age > MAX_BILL_AGE_DAYS:
            reasons.append(f"bill is {age} days old (limit {MAX_BILL_AGE_DAYS})")
    except (TypeError, ValueError):
        reasons.append("bill date could not be read as YYYY-MM-DD")
    try:
        total = float(total)
        if total <= 0:
            reasons.append("total must be positive")
    except (TypeError, ValueError):
        reasons.append("total is not a number")
        total = 0
    if m and total and total < m["min_bill"]:
        reasons.append(f"total PKR {total:,.0f} is below {m['name']}'s minimum of PKR {m['min_bill']:,}")
    key = _bill_key(m["id"] if m else merchant_name, bill_number)
    if not bill_number:
        reasons.append("bill number missing")
    elif key in _load_runtime("used_bills", []):
        reasons.append("this bill has already been claimed")
    return {"valid": not reasons, "reasons": reasons,
            "merchant_id": m["id"] if m else None, "merchant": m["name"] if m else None,
            "total_pkr": total}


def _bill_key(merchant: str, bill_number: str) -> str:
    return f"{merchant}:{str(bill_number).strip().lower()}"


def give_reward(customer_id: str, merchant_name: str, bill_date: str, total: float,
                bill_number: str) -> dict[str, Any]:
    """Re-validates (never trust the caller), then credits points atomically."""
    with _lock:
        c = get_customer(customer_id)
        if c is None:
            return {"ok": False, "reasons": ["unknown customer"]}
        v = validate_bill(merchant_name, bill_date, total, bill_number)
        if not v["valid"]:
            return {"ok": False, "reasons": v["reasons"]}
        points = round(float(total) * REWARD_RATE * TIER_MULTIPLIER[c["tier"]])
        used = _load_runtime("used_bills", [])
        used.append(_bill_key(v["merchant_id"], bill_number))
        _save_runtime("used_bills", used)
        ledger = _load_runtime("ledger", [])
        ledger.append({"customer_id": customer_id, "merchant_id": v["merchant_id"],
                       "bill_number": bill_number, "total": float(total), "points": points,
                       "at": datetime.now().isoformat(timespec="seconds")})
        _save_runtime("ledger", ledger)
        return {"ok": True, "points_added": points, "rate": f"{REWARD_RATE:.0%} x {TIER_MULTIPLIER[c['tier']]} ({c['tier']})",
                "new_balance": get_customer(customer_id)["points"], "merchant": v["merchant"]}


# ---------- savings ----------

def get_savings(customer_id: str) -> dict[str, Any]:
    rows = [r for r in REDEMPTIONS if r["customer_id"] == customer_id]
    used_offers = {r["offer_id"] for r in rows}
    c = get_customer(customer_id)
    unused = []
    if c:
        rank = TIERS.index(c["tier"])
        unused = [o["id"] for o in OFFERS if o["id"] not in used_offers and TIERS.index(o["tier"]) <= rank]
    return {"redemptions_90d": len(rows), "saved_pkr_90d": sum(r["saved"] for r in rows),
            "spent_pkr_90d": sum(r["bill"] for r in rows), "unused_eligible_offers": len(unused)}


def save_interest(customer_id: str, tag: str) -> dict[str, Any]:
    with _lock:
        rows = _load_runtime("interests", [])
        rows.append({"customer_id": customer_id, "tag": tag.lower().strip(),
                     "at": datetime.now().isoformat(timespec="seconds")})
        _save_runtime("interests", rows)
    return {"ok": True}
