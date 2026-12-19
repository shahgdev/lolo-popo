from datetime import date

import pytest

from app import store


@pytest.fixture(autouse=True)
def clean_runtime(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "RUNTIME", tmp_path)
    store.reload(from_seed=True)
    yield
    store.reload()


TODAY = date(2026, 12, 19)


def test_unknown_merchant_rejected():
    v = store.validate_bill("Random Dhaba", "2026-12-18", 5000, "A1", today=TODAY)
    assert not v["valid"]
    assert any("not a Bogo Liv partner" in r for r in v["reasons"])


def test_fuzzy_merchant_match():
    assert store.find_merchant("BUTT KARAHI (Pvt) Ltd")["name"] == "Butt Karahi"


def test_old_bill_rejected():
    v = store.validate_bill("Butt Karahi", "2026-12-01", 5000, "A1", today=TODAY)
    assert any("days old" in r for r in v["reasons"])


def test_below_min_bill_rejected():
    v = store.validate_bill("Butt Karahi", "2026-12-18", 500, "A1", today=TODAY)
    assert any("below" in r for r in v["reasons"])


def test_reward_and_duplicate(monkeypatch):
    monkeypatch.setattr(store, "date", type("D", (), {"today": staticmethod(lambda: TODAY)}))
    before = store.get_customer("c01")["points"]  # Ayesha, gold
    r = store.give_reward("c01", "Butt Karahi", "2026-12-18", 4000, "INV-77")
    assert r["ok"] and r["points_added"] == 300  # 4000 * 5% * 1.5
    assert store.get_customer("c01")["points"] == before + 300
    again = store.give_reward("c01", "Butt Karahi", "2026-12-18", 4000, "INV-77")
    assert not again["ok"]
    assert "already been claimed" in again["reasons"][0]


def test_search_respects_tier_and_day():
    classic = next(c for c in store.CUSTOMERS if c["tier"] == "classic")
    for day in store.DAYS:
        for o in store.search_offers(classic["id"], day=day, limit=50):
            assert o["tier"] == "classic"
            assert day in o["valid_days"]


def test_search_returns_at_most_three():
    assert len(store.search_offers("c01")) <= 3
