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


CATEGORIES = ["restaurant", "cafe", "salon", "retail", "fitness"]
OFFER_TYPES = ["bogo", "percent_off", "free_item"]
CITIES = ["Lahore", "Karachi", "Islamabad"]
TABLES = ("merchants", "offers", "customers")

# Live tables. Seed files in data/ are never modified; edits are saved to data/runtime/db/.
MERCHANTS: list[dict[str, Any]] = []
OFFERS: list[dict[str, Any]] = []
CUSTOMERS: list[dict[str, Any]] = []
REDEMPTIONS: list[dict[str, Any]] = _load("redemptions")
MERCHANT_BY_ID: dict[str, dict[str, Any]] = {}


def _table(name: str) -> list[dict[str, Any]]:
    return {"merchants": MERCHANTS, "offers": OFFERS, "customers": CUSTOMERS}[name]


def reload(from_seed: bool = False) -> None:
    """(Re)load live tables in place, from saved edits if any, else from the seed files."""
    for name in TABLES:
        saved = RUNTIME / "db" / f"{name}.json"
        rows = _load(name) if from_seed or not saved.exists() else json.loads(saved.read_text(encoding="utf-8"))
        _table(name)[:] = rows
    MERCHANT_BY_ID.clear()
    MERCHANT_BY_ID.update({m["id"]: m for m in MERCHANTS})


def _persist(name: str) -> None:
    (RUNTIME / "db").mkdir(parents=True, exist_ok=True)
    (RUNTIME / "db" / f"{name}.json").write_text(
        json.dumps(_table(name), indent=2, ensure_ascii=False), encoding="utf-8")


reload()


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
                  keyword: str | None = None, limit: int = 3, city: str | None = None) -> list[dict[str, Any]]:
    """Filter in code: city + tier eligibility + day + category + budget. Returns <= limit offers."""
    c = get_customer(customer_id)
    if c is None:
        return []
    want_city = (city or c["city"]).lower()
    local = _search(c, category, area, day, max_bill, keyword, limit, want_city)
    return local or _search(c, category, area, day, max_bill, keyword, limit, None)


def _search(c: dict[str, Any], category: str | None, area: str | None, day: str | None,
            max_bill: int | None, keyword: str | None, limit: int, city: str | None) -> list[dict[str, Any]]:
    rank = TIERS.index(c["tier"])
    day = (day or DAYS[date.today().weekday()]).lower()[:3]
    out = []
    for o in OFFERS:
        m = MERCHANT_BY_ID[o["merchant_id"]]
        if TIERS.index(o["tier"]) > rank:
            continue
        if city and m["city"].lower() != city:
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


# ---------- admin: create / update / delete ----------

class ValidationError(ValueError):
    """Bad input from the admin UI; message is shown to the user."""


PREFIX = {"merchants": "m", "offers": "o", "customers": "c"}


def _next_id(name: str) -> str:
    nums = [int(r["id"][1:]) for r in _table(name) if r["id"][1:].isdigit()]
    return f"{PREFIX[name]}{(max(nums) + 1 if nums else 1):02d}"


def _clean(name: str, data: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate and normalise one row for a table. Raises ValidationError."""
    row = {**(current or {}), **{k: v for k, v in data.items() if k != "id"}}

    def need(field: str) -> Any:
        v = row.get(field)
        if v is None or (isinstance(v, str) and not v.strip()):
            raise ValidationError(f"{field.replace('_', ' ')} is required")
        return v.strip() if isinstance(v, str) else v

    def number(field: str, lo: int, hi: int) -> int:
        try:
            v = int(float(row.get(field, 0)))
        except (TypeError, ValueError):
            raise ValidationError(f"{field.replace('_', ' ')} must be a number") from None
        if not lo <= v <= hi:
            raise ValidationError(f"{field.replace('_', ' ')} must be between {lo:,} and {hi:,}")
        return v

    def one_of(field: str, options: list[str]) -> str:
        v = str(need(field)).lower()
        if v not in [o.lower() for o in options]:
            raise ValidationError(f"{field} must be one of: {', '.join(options)}")
        return next(o for o in options if o.lower() == v)

    if name == "customers":
        tags = row.get("interests") or []
        if isinstance(tags, str):
            tags = [t.strip().lower() for t in tags.split(",") if t.strip()]
        return {"name": need("name")[:60], "tier": one_of("tier", TIERS), "city": one_of("city", CITIES),
                "area": need("area")[:40], "interests": tags[:8], "points": number("points", 0, 10_000_000)}
    if name == "merchants":
        return {"name": need("name")[:60], "category": one_of("category", CATEGORIES),
                "city": one_of("city", CITIES), "area": need("area")[:40],
                "min_bill": number("min_bill", 0, 1_000_000)}
    # offers
    merchant_id = need("merchant_id")
    if merchant_id not in MERCHANT_BY_ID:
        raise ValidationError("pick an existing merchant")
    otype = one_of("type", OFFER_TYPES)
    days = row.get("days") or DAYS
    if isinstance(days, str):
        days = [d.strip()[:3].lower() for d in days.split(",") if d.strip()]
    days = [d for d in DAYS if d in days]
    if not days:
        raise ValidationError("pick at least one valid day")
    value = number("value", 0, 50) if otype == "percent_off" else (50 if otype == "bogo" else 0)
    return {"merchant_id": merchant_id, "title": need("title")[:80], "type": otype, "value": value,
            "tier": one_of("tier", TIERS), "days": days, "typical_bill": number("typical_bill", 0, 1_000_000)}


def list_rows(name: str) -> list[dict[str, Any]]:
    if name == "customers":
        return [get_customer(c["id"]) for c in CUSTOMERS]
    if name == "offers":
        return [{**o, "merchant": MERCHANT_BY_ID.get(o["merchant_id"], {}).get("name", "?")} for o in OFFERS]
    return list(MERCHANTS)


def create_row(name: str, data: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        row = {"id": _next_id(name), **_clean(name, data)}
        _table(name).append(row)
        if name == "merchants":
            MERCHANT_BY_ID[row["id"]] = row
        _persist(name)
        return row


def update_row(name: str, row_id: str, data: dict[str, Any]) -> dict[str, Any]:
    with _lock:
        rows = _table(name)
        idx = next((i for i, r in enumerate(rows) if r["id"] == row_id), None)
        if idx is None:
            raise KeyError(row_id)
        current = rows[idx]
        if name == "customers":  # the stored base excludes points earned from bills
            earned = get_customer(row_id)["points"] - current["points"]
            if "points" in data:
                data = {**data, "points": int(float(data["points"])) - earned}
        rows[idx] = {"id": row_id, **_clean(name, data, current)}
        if name == "merchants":
            MERCHANT_BY_ID[row_id] = rows[idx]
        _persist(name)
        return rows[idx]


def delete_row(name: str, row_id: str) -> None:
    with _lock:
        rows = _table(name)
        if not any(r["id"] == row_id for r in rows):
            raise KeyError(row_id)
        if name == "merchants" and any(o["merchant_id"] == row_id for o in OFFERS):
            raise ValidationError("delete or move this merchant's offers first")
        rows[:] = [r for r in rows if r["id"] != row_id]
        if name == "merchants":
            MERCHANT_BY_ID.pop(row_id, None)
        _persist(name)


def reward_log(limit: int = 100) -> list[dict[str, Any]]:
    names = {c["id"]: c["name"] for c in CUSTOMERS}
    rows = _load_runtime("ledger", [])[-limit:][::-1]
    return [{**r, "customer": names.get(r["customer_id"], r["customer_id"]),
             "merchant": MERCHANT_BY_ID.get(r["merchant_id"], {}).get("name", r["merchant_id"])} for r in rows]


def dashboard() -> dict[str, Any]:
    ledger = _load_runtime("ledger", [])
    by_merchant: dict[str, int] = {}
    for r in REDEMPTIONS:
        by_merchant[r["merchant_id"]] = by_merchant.get(r["merchant_id"], 0) + 1
    top = sorted(by_merchant.items(), key=lambda kv: -kv[1])[:5]
    interests: dict[str, int] = {}
    for i in _load_runtime("interests", []):
        interests[i["tag"]] = interests.get(i["tag"], 0) + 1
    return {
        "customers": len(CUSTOMERS), "merchants": len(MERCHANTS), "offers": len(OFFERS),
        "tiers": {t: sum(1 for c in CUSTOMERS if c["tier"] == t) for t in TIERS},
        "redemptions_90d": len(REDEMPTIONS), "saved_pkr_90d": sum(r["saved"] for r in REDEMPTIONS),
        "bills_scanned": len(ledger), "points_awarded": sum(r["points"] for r in ledger),
        "top_merchants": [{"name": MERCHANT_BY_ID.get(m, {}).get("name", m), "redemptions": n} for m, n in top],
        "demand_signals": sorted(({"tag": k, "count": v} for k, v in interests.items()), key=lambda x: -x["count"])[:8],
    }
