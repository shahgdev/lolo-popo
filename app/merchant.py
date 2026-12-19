"""Theme 02: merchant growth analytics + campaigns. Pure Python; aggregates only, never individual names."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from . import store

MAX_DISCOUNT = 50
LAPSED_DAYS = 30
CATEGORY_INTERESTS = {
    "restaurant": ["biryani", "bbq", "sushi", "family dinners", "fast food"],
    "cafe": ["coffee", "desserts"],
    "salon": ["haircut", "skincare"],
    "retail": ["fashion", "shoes"],
    "fitness": ["gym", "yoga"],
}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _merchant(mid: str) -> dict[str, Any]:
    m = store.MERCHANT_BY_ID.get(mid)
    if m is None:
        raise KeyError(mid)
    return m


def _anchor() -> date:
    """Analytics 'today' = last redemption date, so the 90-day mock window always looks live."""
    return max((date.fromisoformat(r["date"]) for r in store.REDEMPTIONS), default=date.today())


def _visits(mid: str) -> list[dict[str, Any]]:
    known = {c["id"] for c in store.CUSTOMERS}
    return [r for r in store.REDEMPTIONS if r["merchant_id"] == mid and r["customer_id"] in known]


def _customers_by_id() -> dict[str, dict[str, Any]]:
    return {c["id"]: c for c in store.CUSTOMERS}


# ---------- intelligence ----------

def merchant_stats(mid: str) -> dict[str, Any]:
    m = _merchant(mid)
    rows = _visits(mid)
    end = _anchor()
    weeks = []
    for w in range(12, -1, -1):
        start = end - timedelta(days=7 * w + 6)
        stop = end - timedelta(days=7 * w)
        wk = [r for r in rows if start <= date.fromisoformat(r["date"]) <= stop]
        weeks.append({"week": start.isoformat(), "visits": len(wk), "revenue": sum(r["bill"] for r in wk)})
    dow = Counter(date.fromisoformat(r["date"]).weekday() for r in rows)
    cust = _customers_by_id()
    tiers = Counter(cust[r["customer_id"]]["tier"] for r in rows)
    offers = Counter(r["offer_id"] for r in rows)
    title = {o["id"]: o["title"] for o in store.OFFERS}
    revenue = sum(r["bill"] for r in rows)
    return {
        "merchant": m["name"], "category": m["category"], "city": m["city"], "area": m["area"],
        "visits_90d": len(rows), "unique_customers": len({r["customer_id"] for r in rows}),
        "revenue_pkr": revenue, "avg_bill_pkr": round(revenue / len(rows)) if rows else 0,
        "member_savings_pkr": sum(r["saved"] for r in rows),
        "weekly": weeks,
        "by_weekday": [{"day": WEEKDAYS[i], "visits": dow.get(i, 0)} for i in range(7)],
        "by_tier": [{"tier": t, "visits": tiers.get(t, 0)} for t in store.TIERS],
        "top_offers": [{"title": title.get(o, o), "redemptions": n} for o, n in offers.most_common(3)],
    }


def customer_segments(mid: str) -> dict[str, Any]:
    _merchant(mid)
    end = _anchor()
    per: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in _visits(mid):
        per[r["customer_id"]].append(r)
    avg_bills = sorted(sum(v["bill"] for v in vs) / len(vs) for vs in per.values())
    p75 = avg_bills[int(len(avg_bills) * .75)] if avg_bills else 0
    seg = {"new": 0, "regular": 0, "lapsed": 0, "big_spenders": 0}
    for vs in per.values():
        dates = sorted(date.fromisoformat(v["date"]) for v in vs)
        if (end - dates[0]).days <= LAPSED_DAYS:
            seg["new"] += 1
        if len(vs) >= 3:
            seg["regular"] += 1
        if (end - dates[-1]).days > LAPSED_DAYS:
            seg["lapsed"] += 1
        if avg_bills and sum(v["bill"] for v in vs) / len(vs) >= p75:
            seg["big_spenders"] += 1
    return {"total_customers": len(per), "segments": seg,
            "definitions": {"new": f"first visit in the last {LAPSED_DAYS} days", "regular": "3+ visits in 90 days",
                            "lapsed": f"no visit in the last {LAPSED_DAYS} days",
                            "big_spenders": "average bill in this merchant's top 25%"},
            "note": "Counts only. Individual customers are never shown."}


def compare_to_area(mid: str) -> dict[str, Any]:
    m = _merchant(mid)
    peers = [p for p in store.MERCHANTS if p["category"] == m["category"] and p["city"] == m["city"]]
    def kpis(pid: str) -> tuple[int, float]:
        rows = _visits(pid)
        return len(rows), (sum(r["bill"] for r in rows) / len(rows) if rows else 0)
    table = sorted(((p["id"], *kpis(p["id"])) for p in peers), key=lambda t: -t[1])
    mine = next(t for t in table if t[0] == mid)
    n = len(table)
    return {"peers_in_city": n - 1, "rank_by_visits": [t[0] for t in table].index(mid) + 1, "of": n,
            "your_visits": mine[1], "peer_avg_visits": round(sum(t[1] for t in table) / n, 1),
            "your_avg_bill": round(mine[2]), "peer_avg_bill": round(sum(t[2] for t in table) / n)}


# ---------- acquisition + contextual marketing ----------

def find_audience(mid: str, interest: str | None = None, area: str | None = None,
                  tier: str | None = None, include_existing: bool = False) -> dict[str, Any]:
    """Customers in the merchant's city who match, excluding current customers unless asked. Counts only."""
    m = _merchant(mid)
    existing = {r["customer_id"] for r in _visits(mid)}
    signals = defaultdict(set)
    for s in store._load_runtime("interests", []):
        signals[s["customer_id"]].add(s["tag"])
    wanted = [interest.lower()] if interest else CATEGORY_INTERESTS.get(m["category"], [])
    hits = []
    for c in store.CUSTOMERS:
        if c["city"] != m["city"] or (not include_existing and c["id"] in existing):
            continue
        if area and c["area"].lower() != area.lower():
            continue
        if tier and c["tier"] != tier:
            continue
        tags = set(c["interests"]) | signals[c["id"]]
        if wanted and not any(w in t or t in w for w in wanted for t in tags):
            continue
        hits.append((c, tags))
    by_area = Counter(c["area"] for c, _ in hits)
    by_tier = Counter(c["tier"] for c, _ in hits)
    top = Counter(t for _, tags in hits for t in tags)
    return {"size": len(hits), "city": m["city"], "matched_interests": wanted,
            "excludes_current_customers": not include_existing,
            "by_area": [{"area": a, "count": n} for a, n in by_area.most_common()],
            "by_tier": [{"tier": t, "count": by_tier.get(t, 0)} for t in store.TIERS],
            "top_interests": [{"tag": t, "count": n} for t, n in top.most_common(6)],
            "_ids": [c["id"] for c, _ in hits]}


def partner_ideas(mid: str) -> list[dict[str, Any]]:
    """Other-category merchants in the same city ranked by shared customers: joint-campaign candidates."""
    m = _merchant(mid)
    mine = {r["customer_id"] for r in _visits(mid)}
    out = []
    for p in store.MERCHANTS:
        if p["id"] == mid or p["category"] == m["category"] or p["city"] != m["city"]:
            continue
        theirs = {r["customer_id"] for r in _visits(p["id"])}
        shared = len(mine & theirs)
        out.append({"merchant_id": p["id"], "name": p["name"], "category": p["category"], "area": p["area"],
                    "shared_customers": shared, "their_customers_new_to_you": len(theirs - mine),
                    "idea": f"Spend at {m['name']}, unlock a {p['category']} reward at {p['name']} (and back)."})
    out.sort(key=lambda x: (-x["shared_customers"], -x["their_customers_new_to_you"]))
    return out[:3]


# ---------- campaigns (nothing goes out until a human approves) ----------

def list_campaigns(mid: str | None = None) -> list[dict[str, Any]]:
    rows = store._load_runtime("campaigns", [])
    return [c for c in rows if mid is None or c["merchant_id"] == mid][::-1]


def draft_campaign(mid: str, title: str, message_en: str, message_ur: str = "", discount_pct: float = 0,
                   interest: str | None = None, area: str | None = None, tier: str | None = None,
                   partner_id: str | None = None, channel: str = "push") -> dict[str, Any]:
    _merchant(mid)
    try:
        discount = float(discount_pct or 0)
    except (TypeError, ValueError):
        raise store.ValidationError("discount must be a number") from None
    if discount < 0 or discount > MAX_DISCOUNT:
        raise store.ValidationError(f"discount must be between 0 and {MAX_DISCOUNT}%")
    if not (title or "").strip() or not (message_en or "").strip():
        raise store.ValidationError("title and English message are required")
    if partner_id and partner_id not in store.MERCHANT_BY_ID:
        raise store.ValidationError("unknown partner merchant")
    if channel not in ("push", "sms", "whatsapp", "in_app"):
        raise store.ValidationError("channel must be push, sms, whatsapp or in_app")
    aud = find_audience(mid, interest or None, area or None, tier or None)
    with store._lock:
        rows = store._load_runtime("campaigns", [])
        row = {"id": f"cmp{len(rows) + 1:03d}", "merchant_id": mid, "merchant": store.MERCHANT_BY_ID[mid]["name"],
               "title": title.strip()[:80], "message_en": message_en.strip()[:300], "message_ur": (message_ur or "").strip()[:300],
               "discount_pct": discount, "audience": {"interest": interest, "area": area, "tier": tier},
               "audience_size": aud["size"], "partner_id": partner_id,
               "partner": store.MERCHANT_BY_ID[partner_id]["name"] if partner_id else None,
               "channel": channel, "status": "draft", "created": datetime.now().isoformat(timespec="seconds")}
        rows.append(row)
        store._save_runtime("campaigns", rows)
    return row


def set_campaign_status(cid: str, status: str) -> dict[str, Any]:
    if status not in ("approved", "draft", "paused"):
        raise store.ValidationError("bad status")
    with store._lock:
        rows = store._load_runtime("campaigns", [])
        row = next((c for c in rows if c["id"] == cid), None)
        if row is None:
            raise KeyError(cid)
        row["status"] = status
        if status == "approved":
            row["approved"] = datetime.now().isoformat(timespec="seconds")
        store._save_runtime("campaigns", rows)
        return row


def delete_campaign(cid: str) -> None:
    with store._lock:
        rows = store._load_runtime("campaigns", [])
        if not any(c["id"] == cid for c in rows):
            raise KeyError(cid)
        store._save_runtime("campaigns", [c for c in rows if c["id"] != cid])


def insights(mid: str) -> dict[str, Any]:
    aud = find_audience(mid)
    aud.pop("_ids", None)
    return {"stats": merchant_stats(mid), "segments": customer_segments(mid), "compare": compare_to_area(mid),
            "audience": aud, "partners": partner_ideas(mid), "campaigns": list_campaigns(mid)}


def network_overview() -> dict[str, Any]:
    """Platform-wide charts for the admin dashboard."""
    end = _anchor()
    weekly = []
    for w in range(12, -1, -1):
        start, stop = end - timedelta(days=7 * w + 6), end - timedelta(days=7 * w)
        wk = [r for r in store.REDEMPTIONS if start <= date.fromisoformat(r["date"]) <= stop]
        weekly.append({"week": start.isoformat(), "visits": len(wk), "saved": sum(r["saved"] for r in wk)})
    cat = Counter(store.MERCHANT_BY_ID[r["merchant_id"]]["category"] for r in store.REDEMPTIONS
                  if r["merchant_id"] in store.MERCHANT_BY_ID)
    city = Counter(store.MERCHANT_BY_ID[r["merchant_id"]]["city"] for r in store.REDEMPTIONS
                   if r["merchant_id"] in store.MERCHANT_BY_ID)
    camps = list_campaigns()
    return {"weekly": weekly,
            "by_category": [{"label": k, "value": cat.get(k, 0)} for k in store.CATEGORIES],
            "by_city": [{"label": k, "value": city.get(k, 0)} for k in store.CITIES],
            "campaigns": {"total": len(camps), "approved": sum(c["status"] == "approved" for c in camps),
                          "reach": sum(c["audience_size"] for c in camps if c["status"] == "approved")}}
