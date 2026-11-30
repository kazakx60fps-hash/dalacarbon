"""Тариф және төлем (демо): есептеу, сайт пен API маршруттары, карта деректерін қорғау."""

import json
import re

import psycopg
import pytest

from app.billing import BillingError, quote

USER = {"email": "info@example.kz", "full_name": "«Жасыл Дала» ШҚ", "username": "jasyl_dala",
        "password": "Dala2026soil", "password_confirm": "Dala2026soil", "region": "akmola", "farm_type": "farm"}
PAY = {"plan": "pro", "period": "month", "addons": {"soil": 2}, "promo": "", "holder": "Aigerim Seitova",
       "card_brand": "visa", "card_last4": "4242"}


def test_quote_month_year_addons_and_promo():
    q = quote("pro", "month", {"soil": 2, "verify": 0}, None)
    assert [l["key"] for l in q["lines"]] == ["pro", "soil"]
    assert q["subtotal"] == 9_900 + 2 * 4_500 and q["discount"] == 0 and q["total"] == 18_900

    y = quote("coop", "year", {}, " dala10 ")
    assert y["lines"][0]["total"] == 299_000 and y["lines"][0]["note"] == "2 ай тегін"  # 10 айдың бағасы
    assert y["promo"] == "DALA10" and y["discount"] == 29_900 and y["total"] == 269_100


@pytest.mark.parametrize("args, field", [
    (("start", "month", {}, None), "plan"),          # тегін тарифті төлеуге болмайды
    (("gold", "month", {}, None), "plan"),
    (("pro", "week", {}, None), "period"),
    (("pro", "month", {"verify": 2}, None), "verify"),
    (("pro", "month", {}, "FREE100"), "promo"),
])
def test_quote_rejects_bad_input(args, field):
    with pytest.raises(BillingError) as e:
        quote(*args)
    assert field in e.value.errors and e.value.status == 422


@pytest.fixture()
def token(client):
    return client.post("/api/v1/auth/register", json=USER).get_json()["token"]


def auth(t):
    return {"Authorization": f"Bearer {t}"}


def test_api_pay_stores_only_brand_and_last4(client, token, db_url):
    res = client.get("/api/v1/billing", headers=auth(token))
    body = res.get_json()
    assert res.status_code == 200 and body["current"] is None and body["current_plan"] == "Старт"
    assert [p["key"] for p in body["plans"]] == ["start", "pro", "coop"] and body["demo"] is True

    res = client.post("/api/v1/billing/pay", json={**PAY, "expected_total": 18_900}, headers=auth(token))
    r = res.get_json()
    assert res.status_code == 201, r
    receipt = r["receipt"]
    assert re.fullmatch(r"DC-\d{8}-[0-9A-F]{6}", receipt["receipt_no"])
    assert receipt["total"] == 18_900 and receipt["card"] == "Visa •••• 4242" and receipt["plan_name"] == "Pro"
    assert r["billing"]["current"]["receipt_no"] == receipt["receipt_no"] and r["billing"]["current_plan"] == "Pro"

    with psycopg.connect(db_url) as conn:
        row = conn.execute("SELECT * FROM payments").fetchone()
    assert "4242" in row and not any("4242424242424242" in str(v) for v in row)


def test_api_pay_rejects_full_card_number_and_cvv(client, token):
    for extra in ({"card_number": "4242424242424242"}, {"cvv": "123"}):
        res = client.post("/api/v1/billing/pay", json={**PAY, **extra}, headers=auth(token))
        assert res.status_code == 400 and "серверге жіберілмеуі" in res.get_json()["error"]


def test_api_pay_validates_card_and_price(client, token):
    res = client.post("/api/v1/billing/pay", json={**PAY, "card_brand": "amex", "card_last4": "12a",
                                                   "holder": "1"}, headers=auth(token))
    errors = res.get_json()["errors"]
    assert res.status_code == 422 and set(errors) == {"card_number", "holder"}

    res = client.post("/api/v1/billing/pay", json={**PAY, "expected_total": 1}, headers=auth(token))
    assert res.status_code == 409 and "Баға жаңарды" in res.get_json()["error"]

    res = client.post("/api/v1/billing/quote", json={"plan": "pro", "period": "year", "promo": "FERMER20"},
                      headers=auth(token))
    assert res.get_json()["quote"]["total"] == 79_200  # 99 000 − 20%


def test_same_plan_extends_subscription(client, token):
    first = client.post("/api/v1/billing/pay", json=PAY, headers=auth(token)).get_json()["receipt"]
    second = client.post("/api/v1/billing/pay", json=PAY, headers=auth(token)).get_json()["receipt"]
    assert second["valid_until"] > first["valid_until"]
    history = client.get("/api/v1/billing", headers=auth(token)).get_json()["history"]
    assert [h["receipt_no"] for h in history] == [second["receipt_no"], first["receipt_no"]]


def test_billing_requires_login(client):
    assert client.get("/api/v1/billing").status_code == 401
    assert client.post("/api/v1/billing/pay", json=PAY).status_code == 401
    assert client.get("/dashboard/billing/quote?plan=pro&period=month").status_code in (302, 401)


def _csrf(html):
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


@pytest.fixture()
def web(client):
    client.post("/register", data={**USER, "csrf_token": _csrf(client.get("/register").get_data(as_text=True))})
    client.post("/login", data={"csrf_token": _csrf(client.get("/login").get_data(as_text=True)),
                                "login": USER["username"], "password": USER["password"]})
    return client


def test_website_checkout_window_and_entry_points(web):
    html = web.get("/dashboard").get_data(as_text=True)
    assert 'id="checkout"' in html                          # төлем терезесі
    assert 'data-open="checkout"' in html                   # Баптаулардан ашылады
    assert re.search(r'role="option"[^>]*data-open="checkout"', html)  # Ctrl+K іздеуінен ашылады
    data = json.loads(re.search(r'id="dash-data">(.*?)</script>', html, re.S).group(1))
    assert data["billing"]["current_plan"] == "Старт" and len(data["billing"]["plans"]) == 3


def test_website_quote_and_pay(web):
    res = web.get("/dashboard/billing/quote?plan=coop&period=month&addon_verify=1&promo=dala10")
    assert res.get_json()["quote"]["total"] == round((29_900 + 49_000) * 0.9)

    csrf = _csrf(web.get("/dashboard").get_data(as_text=True))
    form = {"plan": "pro", "period": "month", "addon_soil": "0", "addon_verify": "0", "holder": "Aigerim",
            "card_brand": "mastercard", "card_last4": "4444", "expected_total": "9900"}
    assert web.post("/dashboard/billing/pay", data=form).status_code == 400          # CSRF жоқ
    assert web.post("/dashboard/billing/pay", data={**form, "csrf_token": csrf,
                                                    "card_number": "5555555555554444"}).status_code == 400
    res = web.post("/dashboard/billing/pay", data={**form, "csrf_token": csrf})
    assert res.status_code == 201 and res.get_json()["receipt"]["card"] == "Mastercard •••• 4444"
    assert "Pro" in web.get("/dashboard").get_data(as_text=True)
