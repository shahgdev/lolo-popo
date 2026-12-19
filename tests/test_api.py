import pytest
from fastapi.testclient import TestClient

from app import main, store


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "RUNTIME", tmp_path)
    store.reload(from_seed=True)
    yield TestClient(main.app)
    store.reload()


def test_customer_crud(client):
    r = client.post("/api/admin/customers", json={"name": "Test User", "tier": "gold", "city": "Lahore",
                                                  "area": "DHA", "interests": "sushi, bbq", "points": 100})
    assert r.status_code == 201
    cid = r.json()["id"]
    assert r.json()["interests"] == ["sushi", "bbq"]
    r = client.put(f"/api/admin/customers/{cid}", json={"tier": "platinum"})
    assert r.json()["tier"] == "platinum" and r.json()["name"] == "Test User"
    assert client.delete(f"/api/admin/customers/{cid}").status_code == 204
    assert all(c["id"] != cid for c in client.get("/api/admin/customers").json())


def test_validation_errors(client):
    r = client.post("/api/admin/customers", json={"name": "", "tier": "gold", "city": "Lahore", "area": "x"})
    assert r.status_code == 422 and "name" in r.json()["detail"]
    r = client.post("/api/admin/offers", json={"merchant_id": "nope", "title": "x", "type": "bogo",
                                               "tier": "gold", "typical_bill": 100})
    assert r.status_code == 422


def test_merchant_with_offers_cannot_be_deleted(client):
    assert client.delete("/api/admin/merchants/m01").status_code == 409


def test_percent_capped_at_50(client):
    r = client.post("/api/admin/offers", json={"merchant_id": "m01", "title": "Big sale", "type": "percent_off",
                                               "value": 80, "tier": "classic", "typical_bill": 2000})
    assert r.status_code == 422


def test_dashboard_and_reset(client):
    d = client.get("/api/dashboard").json()
    assert d["customers"] == 40 and d["offers"] == 50
    assert client.post("/api/reset").status_code == 204


def test_merchant_insights_have_no_names(client):
    d = client.get("/api/merchants/m01/insights").json()
    assert d["stats"]["visits_90d"] >= 0 and len(d["stats"]["weekly"]) == 13
    names = {c["name"] for c in store.CUSTOMERS}
    assert not any(n in str(d) for n in names)


def test_campaign_draft_cap_and_approve(client):
    bad = client.post("/api/campaigns", json={"merchant_id": "m01", "title": "x", "message_en": "y", "discount_pct": 70})
    assert bad.status_code == 422
    ok = client.post("/api/campaigns", json={"merchant_id": "m01", "title": "Sushi night", "message_en": "Come!",
                                             "message_ur": "Aayein!", "discount_pct": 30, "interest": "sushi"})
    assert ok.status_code == 201 and ok.json()["status"] == "draft"
    cid = ok.json()["id"]
    assert client.post(f"/api/campaigns/{cid}/approve").json()["status"] == "approved"
    assert client.get("/api/overview").json()["campaigns"]["approved"] == 1


def test_audience_excludes_current_customers(client):
    from app import merchant
    aud = merchant.find_audience("m01")
    current = {r["customer_id"] for r in merchant._visits("m01")}
    assert not current & set(aud["_ids"])
