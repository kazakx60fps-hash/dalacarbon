"""Қосымшаға жазылым (демо): 30 күн тегін, сосын ақылы; мерзім біткенде қосымша жабылады."""

import json
import re
from datetime import date, datetime, timedelta, timezone

import psycopg
import pytest

from app.billing import BillingError, TRIAL_DAYS, quote, subscription_status

USER = {"email": "info@example.kz", "full_name": "«Жасыл Дала» ШҚ", "username": "jasyl_dala",
        "password": "Dala2026soil", "password_confirm": "Dala2026soil", "region": "akmola", "farm_type": "farm"}
PAY = {"period": "month", "promo": "", "holder": "Aigerim Seitova", "card_brand": "visa", "card_last4": "4242"}


def test_quote_month_year_and_promo():
    q = quote("month", None)
    assert q["total"] == 4_990 and q["discount"] == 0 and q["lines"][0]["name"] == "DalaCarbon AI · ай сайын"
    y = quote("year", " dala10 ")
    assert y["subtotal"] == 49_900 and y["lines"][0]["note"] == "2 ай тегін"
    assert y["promo"] == "DALA10" and y["discount"] == 4_990 and y["total"] == 44_910
    for args, field in ((("week", None), "period"), (("month", "FREE100"), "promo")):
        with pytest.raises(BillingError) as e:
            quote(*args)
        assert field in e.value.errors


def test_status_trial_active_expired():
    now = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)
    user = {"id": 1, "created_at": now - timedelta(days=10)}
    s = subscription_status(user, current=None, now=now)
    assert s["state"] == "trial" and s["days_left"] == TRIAL_DAYS - 10 and s["label"] == "Тегін кезең · 20 күн қалды"

    old = {"id": 1, "created_at": now - timedelta(days=31)}
    assert subscription_status(old, current=None, now=now)["state"] == "expired"

    paid = {"valid_until": now + timedelta(days=5)}
    s = subscription_status(old, current=paid, now=now)
    assert s["state"] == "active" and s["days_left"] == 5


@pytest.fixture()
def token(client):
    return client.post("/api/v1/auth/register", json=USER).get_json()["token"]


def auth(t):
    return {"Authorization": f"Bearer {t}"}


@pytest.fixture()
def expire(db_url):
    """Пайдаланушының тіркелген күнін 31 күн бұрынға жылжытады → тегін кезең біткен."""
    def _expire(username=USER["username"]):
        with psycopg.connect(db_url, autocommit=True) as conn:
            conn.execute("UPDATE users SET created_at = NOW() - INTERVAL '31 days' WHERE username = %s", (username,))
    return _expire


def test_new_user_has_30_day_trial(client, token):
    body = client.get("/api/v1/billing", headers=auth(token)).get_json()
    assert body["status"]["state"] == "trial" and body["status"]["days_left"] == TRIAL_DAYS
    assert body["status"]["trial_ends"] == (date.today() + timedelta(days=TRIAL_DAYS)).isoformat()
    assert [p["price"] for p in body["periods"]] == [4_990, 49_900] and body["current"] is None
    assert client.get("/api/v1/dashboard", headers=auth(token)).get_json()["subscription"]["state"] == "trial"


def test_paying_during_trial_keeps_free_days(client, token, db_url):
    res = client.post("/api/v1/billing/pay", json={**PAY, "expected_total": 4_990}, headers=auth(token))
    r = res.get_json()
    assert res.status_code == 201, r
    assert re.fullmatch(r"DC-\d{8}-[0-9A-F]{6}", r["receipt"]["receipt_no"]) and r["receipt"]["card"] == "Visa •••• 4242"
    # Жазылым тегін кезең біткен соң басталады: 30 + 30 күн.
    assert r["receipt"]["valid_until"] == (date.today() + timedelta(days=TRIAL_DAYS + 30)).isoformat()
    assert r["billing"]["status"]["state"] == "active"
    with psycopg.connect(db_url) as conn:
        row = conn.execute("SELECT * FROM payments").fetchone()
    assert "4242" in row and not any("4242424242424242" in str(v) for v in row)


def test_pay_rejects_card_number_cvv_bad_card_and_stale_price(client, token):
    for extra in ({"card_number": "4242424242424242"}, {"cvv": "123"}):
        res = client.post("/api/v1/billing/pay", json={**PAY, **extra}, headers=auth(token))
        assert res.status_code == 400 and "серверге жіберілмеуі" in res.get_json()["error"]
    res = client.post("/api/v1/billing/pay", json={**PAY, "card_brand": "amex", "card_last4": "12a", "holder": "1"},
                      headers=auth(token))
    assert res.status_code == 422 and set(res.get_json()["errors"]) == {"card_number", "holder"}
    res = client.post("/api/v1/billing/pay", json={**PAY, "expected_total": 1}, headers=auth(token))
    assert res.status_code == 409
    res = client.post("/api/v1/billing/quote", json={"period": "year", "promo": "FERMER20"}, headers=auth(token))
    assert res.get_json()["quote"]["total"] == 39_920


def test_expired_trial_locks_api_until_payment(client, token, expire):
    expire()
    for method, path, body in (("get", "/api/v1/dashboard", None), ("get", "/api/v1/parcels", None),
                               ("post", "/api/v1/parcels", {"name": "A", "area_ha": 5, "crop": "wheat", "practice": "notill"}),
                               ("post", "/api/v1/assistant", {"messages": [{"role": "user", "text": "x"}]}),
                               ("get", "/api/v1/report.csv", None)):
        res = getattr(client, method)(path, json=body, headers=auth(token))
        assert res.status_code == 402, path
        assert res.get_json()["subscription"]["state"] == "expired"
    # Профиль, жазылым және төлем ашық қалады.
    assert client.get("/api/v1/me", headers=auth(token)).get_json()["subscription"]["state"] == "expired"
    assert client.get("/api/v1/billing", headers=auth(token)).get_json()["status"]["state"] == "expired"
    r = client.post("/api/v1/billing/pay", json={**PAY, "period": "year"}, headers=auth(token)).get_json()["receipt"]
    assert r["valid_until"] == (date.today() + timedelta(days=365)).isoformat()
    assert client.get("/api/v1/dashboard", headers=auth(token)).status_code == 200


def test_billing_requires_login(client):
    assert client.get("/api/v1/billing").status_code == 401
    assert client.post("/api/v1/billing/pay", json=PAY).status_code == 401
    assert client.get("/dashboard/billing/quote?period=month").status_code in (302, 401)


def _csrf(html):
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


@pytest.fixture()
def web(client):
    client.post("/register", data={**USER, "csrf_token": _csrf(client.get("/register").get_data(as_text=True))})
    client.post("/login", data={"csrf_token": _csrf(client.get("/login").get_data(as_text=True)),
                                "login": USER["username"], "password": USER["password"]})
    return client


def test_website_trial_entry_points(web):
    html = web.get("/dashboard").get_data(as_text=True)
    assert 'id="checkout"' in html and "data-locked" not in html
    assert 'data-open="checkout"' in html                                   # Баптаулардан
    assert re.search(r'role="option"[^>]*data-open="checkout"', html)       # Ctrl+K іздеуінен
    assert "Тегін кезең: 30 күн қалды" in html                               # Шолудағы белгі
    data = json.loads(re.search(r'id="dash-data">(.*?)</script>', html, re.S).group(1))
    assert data["billing"]["status"]["state"] == "trial"


def test_website_locks_after_trial_and_unlocks_after_payment(web, expire):
    expire()
    html = web.get("/dashboard").get_data(as_text=True)
    assert "data-locked" in html and "Тегін кезең аяқталды" in html
    assert 'class="d3-nav"' not in html and "Алқап қосу" not in html        # қосымшаның өзі жабық

    csrf = _csrf(html)
    form = {"name": "A", "area_ha": "5", "crop": "wheat", "practice": "notill", "csrf_token": csrf}
    assert web.post("/dashboard/parcels", data=form, headers={"Accept": "application/json"}).status_code == 402
    assert web.get("/dashboard/report.csv").status_code == 302

    assert web.get("/dashboard/billing/quote?period=month&promo=dala10").get_json()["quote"]["total"] == 4_491
    pay = {"period": "month", "holder": "Aigerim", "card_brand": "mastercard", "card_last4": "4444",
           "expected_total": "4990", "csrf_token": csrf}
    assert web.post("/dashboard/billing/pay", data={k: v for k, v in pay.items() if k != "csrf_token"}).status_code == 400
    assert web.post("/dashboard/billing/pay", data={**pay, "card_number": "5555555555554444"}).status_code == 400
    res = web.post("/dashboard/billing/pay", data=pay)
    assert res.status_code == 201 and res.get_json()["receipt"]["card"] == "Mastercard •••• 4444"
    html = web.get("/dashboard").get_data(as_text=True)
    assert "data-locked" not in html and "Жазылым белсенді" in html
