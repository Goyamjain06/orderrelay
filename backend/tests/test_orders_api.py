import pytest

ORDER = {
    "order_id": "ORD-1",
    "item": "laptop",
    "quantity": 100,
    "unit_price": "50000.10",
    "delivery_date": "2026-01-01",
}


def test_order_is_saved_with_exact_price(client):
    assert client.post("/orders", json=ORDER).status_code == 201
    saved = client.get("/orders/ORD-1").json()
    assert {key: saved[key] for key in ORDER} == ORDER


def test_same_order_id_is_refused_and_original_kept(client):
    client.post("/orders", json=ORDER)
    assert client.post("/orders", json={**ORDER, "quantity": 5}).status_code == 409
    assert client.get("/orders/ORD-1").json()["quantity"] == 100


def test_unknown_order_returns_404(client):
    assert client.get("/orders/NOPE").status_code == 404


@pytest.mark.parametrize(
    "field, bad_value",
    [
        ("unit_price", 50000.10),   # JSON float
        ("unit_price", "50000.101"),  # more than 2 decimals
        ("unit_price", "0"),
        ("unit_price", "NaN"),
        ("quantity", 0),
        ("quantity", 1.5),
        ("quantity", 2_147_483_648),  # too big for Postgres INTEGER
        ("order_id", "   "),
        ("item", "lap\x00top"),
        ("delivery_date", "2026-02-30"),
        ("delivery_date", 1767225600),  # timestamp
        ("surprise", "unknown field"),
    ],
)
def test_bad_order_is_refused(client, field, bad_value):
    assert client.post("/orders", json={**ORDER, field: bad_value}).status_code == 422
