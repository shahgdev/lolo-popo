"""Generate reproducible mock data for the Bogo Liv agent.

Run:  python scripts/seed_data.py
Writes data/merchants.json, offers.json, customers.json, redemptions.json.
"""
from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 42
TODAY = date(2026, 12, 19)
DATA = Path(__file__).resolve().parent.parent / "data"

CITIES = {
    "Lahore": ["DHA", "Gulberg", "Johar Town", "Model Town"],
    "Karachi": ["Clifton", "DHA", "Gulshan", "PECHS"],
    "Islamabad": ["F-7", "F-10", "Blue Area", "E-11"],
}

MERCHANTS = [
    # name, category, min_bill
    ("Butt Karahi", "restaurant", 2000),
    ("Monal Grill", "restaurant", 3000),
    ("Kolachi Bites", "restaurant", 2500),
    ("Savour Pulao House", "restaurant", 1000),
    ("Sushi Do", "restaurant", 4000),
    ("Chaaye Khana", "cafe", 800),
    ("Gloria Jeans Corner", "cafe", 1000),
    ("Espresso Lane", "cafe", 700),
    ("Cakes & Bakes", "cafe", 600),
    ("Tehzeeb Bakers", "cafe", 500),
    ("Toni & Guy Studio", "salon", 2500),
    ("Nabila Lounge", "salon", 3000),
    ("Hair Raiser", "salon", 1500),
    ("Khaadi Outlet", "retail", 3000),
    ("Sapphire Store", "retail", 3500),
    ("Bata Shoes", "retail", 2000),
    ("J. Fragrances", "retail", 2500),
    ("Shapes Gym", "fitness", 5000),
    ("Yoga Ghar", "fitness", 2000),
    ("Fit Zone", "fitness", 3000),
]

OFFER_TITLES = {
    "restaurant": ["Buy 1 Get 1 main course", "Free dessert with dinner", "20% off family platter", "BOGO BBQ platter"],
    "cafe": ["Buy 1 Get 1 coffee", "Free croissant with latte", "25% off cakes", "BOGO chai + paratha"],
    "salon": ["Buy 1 Get 1 haircut", "30% off facial", "Free blow-dry with colour"],
    "retail": ["20% off new arrivals", "Buy 1 Get 1 on kurtas", "Free gift wrap + 15% off"],
    "fitness": ["Buy 1 Get 1 monthly pass", "Free trainer session", "25% off quarterly plan"],
}

FIRST = ["Ayesha", "Ali", "Fatima", "Hamza", "Zainab", "Usman", "Hira", "Bilal", "Mahnoor", "Ahmed",
         "Sana", "Hassan", "Iqra", "Omar", "Maryam", "Saad", "Noor", "Fahad", "Areeba", "Danish"]
LAST = ["Khan", "Malik", "Butt", "Sheikh", "Qureshi", "Chaudhry", "Siddiqui", "Raza", "Mirza", "Abbasi"]
INTERESTS = ["biryani", "bbq", "sushi", "coffee", "desserts", "haircut", "skincare", "fashion",
             "shoes", "gym", "yoga", "family dinners", "fast food"]
TIERS = ["classic", "gold", "platinum"]
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def main() -> None:
    rng = random.Random(SEED)
    DATA.mkdir(parents=True, exist_ok=True)

    merchants = []
    for i, (name, cat, min_bill) in enumerate(MERCHANTS, start=1):
        city = rng.choice(list(CITIES))
        merchants.append({
            "id": f"m{i:02d}", "name": name, "category": cat,
            "city": city, "area": rng.choice(CITIES[city]), "min_bill": min_bill,
        })

    offers = []
    for i in range(1, 51):
        m = merchants[(i - 1) % len(merchants)] if i <= 20 else rng.choice(merchants)
        title = rng.choice(OFFER_TITLES[m["category"]])
        otype = "bogo" if "Buy 1 Get 1" in title or "BOGO" in title else (
            "free_item" if title.startswith("Free") else "percent_off")
        value = 50 if otype == "bogo" else (int(title.split("%")[0].split()[-1]) if "%" in title else 0)
        n_days = rng.choice([7, 7, 5, 3, 2])
        days = DAYS if n_days == 7 else sorted(rng.sample(DAYS, n_days), key=DAYS.index)
        typical = int(m["min_bill"] * rng.uniform(1.2, 2.5) // 100 * 100)
        offers.append({
            "id": f"o{i:02d}", "merchant_id": m["id"], "title": title, "type": otype,
            "value": value, "tier": rng.choices(TIERS, weights=[5, 3, 2])[0],
            "days": days, "typical_bill": typical,
        })

    customers = []
    for i in range(1, 41):
        city = rng.choice(list(CITIES))
        customers.append({
            "id": f"c{i:02d}",
            "name": f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            "tier": rng.choices(TIERS, weights=[5, 3, 2])[0],
            "city": city, "area": rng.choice(CITIES[city]),
            "interests": rng.sample(INTERESTS, 3),
            "points": rng.randrange(0, 2000, 10),
        })
    # fixed demo persona
    customers[0].update({"name": "Ayesha Khan", "tier": "gold", "city": "Lahore", "area": "DHA",
                         "interests": ["sushi", "coffee", "desserts"]})

    tier_rank = {t: n for n, t in enumerate(TIERS)}
    redemptions = []
    for i in range(1, 301):
        c = rng.choice(customers)
        eligible = [o for o in offers if tier_rank[o["tier"]] <= tier_rank[c["tier"]]]
        o = rng.choice(eligible)
        bill = int(o["typical_bill"] * rng.uniform(0.8, 1.6))
        saved = bill // 2 if o["type"] == "bogo" else (bill * o["value"] // 100 if o["value"] else 400)
        redemptions.append({
            "id": f"r{i:03d}", "customer_id": c["id"], "offer_id": o["id"],
            "merchant_id": o["merchant_id"],
            "date": (TODAY - timedelta(days=rng.randrange(0, 90))).isoformat(),
            "bill": bill, "saved": saved,
        })
    redemptions.sort(key=lambda r: r["date"])

    for name, rows in [("merchants", merchants), ("offers", offers),
                       ("customers", customers), ("redemptions", redemptions)]:
        (DATA / f"{name}.json").write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"wrote {len(rows):>3} {name}")


if __name__ == "__main__":
    main()
