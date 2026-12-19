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
