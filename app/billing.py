"""Тарифтер және төлем терезесі (ДЕМО режим).

Нақты ақша алынбайды: төлем провайдері (Kaspi Pay, CloudPayments, Stripe т.б.) әлі қосылмаған.
Карта нөмірі мен CVV тек браузерде/телефонда тексеріледі (Luhn, мерзім) және серверге
ЖІБЕРІЛМЕЙДІ — сервер тек карта түрі мен соңғы 4 санын алады. Сома әрқашан серверде
қайта есептеледі: клиент жіберген бағаға сенбейміз.
"""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, g, jsonify, request
from psycopg.types.json import Jsonb

from .auth import login_required
from .db import active_payment, get_db, insert_payment, list_payments
from .mailer import send_mail
from .security import check_csrf

# Бағалар теңгемен (₸), айына. Өзгерту үшін — тек осы жерді түзетіңіз.
PLANS = [
    {"key": "start", "name": "Старт", "price": 0, "tagline": "Бастау үшін",
     "features": ["3 алқапқа дейін", "MODIS NDVI картасы (250 м)", "ИИ көмекші"]},
    {"key": "pro", "name": "Pro", "price": 9_900, "tagline": "Фермерге", "popular": True,
     "features": ["Шексіз алқап", "Sentinel-2 картасы (10 м)", "MRV есебі (CSV, PDF)", "Агроном кеңесі"]},
    {"key": "coop", "name": "Кооператив", "price": 29_900, "tagline": "Бірнеше шаруашылыққа",
     "features": ["Pro мүмкіндіктерінің бәрі", "10 пайдаланушыға дейін", "Верификаторға жеке менеджер"]},
]
PAID_PLANS = {p["key"] for p in PLANS if p["price"] > 0}
PLAN_BY_KEY = {p["key"]: p for p in PLANS}

ADDONS = [
    {"key": "soil", "name": "Топырақ сынамасы", "unit": "нүкте", "price": 4_500, "max": 50},
    {"key": "verify", "name": "Verra верификациясына дайындық", "unit": "рет", "price": 49_000, "max": 1},
]
ADDON_BY_KEY = {a["key"]: a for a in ADDONS}

PERIODS = {"month": {"label": "Ай сайын", "months": 1, "billed": 1},
           "year": {"label": "Жылына", "months": 12, "billed": 10}}  # жылдық: 2 ай тегін

# Демо промокодтар (жеңілдік үлесі). Нақты жүйеде — дерекқорда, мерзімімен.
PROMO_CODES = {"DALA10": 0.10, "FERMER20": 0.20}

CARD_BRANDS = {"visa": "Visa", "mastercard": "Mastercard", "unionpay": "UnionPay"}

bp = Blueprint("billing", __name__)


class BillingError(Exception):
    def __init__(self, message: str, status: int = 422, errors: dict | None = None):
        super().__init__(message)
        self.message, self.status, self.errors = message, status, errors or {}


def _int(value, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def quote(plan: str, period: str, addons: dict | None, promo: str | None) -> dict:
    """Тапсырыстың есебі. Қате мән келсе BillingError (422)."""
    if plan not in PAID_PLANS:
        raise BillingError("Тарифті таңдаңыз", errors={"plan": "Ақылы тарифті таңдаңыз"})
    if period not in PERIODS:
        raise BillingError("Төлем кезеңін таңдаңыз", errors={"period": "Ай немесе жыл"})
    p, per = PLAN_BY_KEY[plan], PERIODS[period]

    lines = [{"key": plan, "name": f"{p['name']} тарифі · {per['label'].lower()}", "qty": 1,
              "price": p["price"] * per["billed"], "total": p["price"] * per["billed"],
              "note": "2 ай тегін" if period == "year" else None}]
    for key, raw in (addons or {}).items():
        addon = ADDON_BY_KEY.get(key)
        qty = _int(raw)
        if addon is None or qty <= 0:
            continue
        if qty > addon["max"]:
            raise BillingError("Қосымша қызмет саны тым көп", errors={key: f"Ең көбі {addon['max']}"})
        lines.append({"key": key, "name": addon["name"], "qty": qty, "unit": addon["unit"],
                      "price": addon["price"], "total": addon["price"] * qty, "note": None})

    subtotal = sum(line["total"] for line in lines)
    code = (promo or "").strip().upper()
    rate = PROMO_CODES.get(code, 0.0)
    if code and not rate:
        raise BillingError("Промокод жарамсыз", errors={"promo": "Мұндай промокод жоқ"})
    discount = round(subtotal * rate)
    return {
        "plan": plan, "period": period, "lines": lines, "subtotal": subtotal,
        "promo": code if rate else None, "promo_rate": rate, "discount": discount,
        "total": subtotal - discount, "currency": "KZT",
    }


_HOLDER_RE = re.compile(r"^[A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі .'-]{2,60}$")


def pay(user: dict, payload: dict) -> dict:
    """Демо төлем: соманы қайта есептейді, карта түрі мен соңғы 4 санын ғана сақтайды."""
    q = quote(str(payload.get("plan", "")), str(payload.get("period", "")),
              payload.get("addons") if isinstance(payload.get("addons"), dict) else {}, payload.get("promo"))
    errors = {}
    brand = str(payload.get("card_brand", "")).lower()
    last4 = str(payload.get("card_last4", ""))
    holder = str(payload.get("holder", "")).strip()
    if brand not in CARD_BRANDS:
        errors["card_number"] = "Visa, Mastercard немесе UnionPay картасы керек"
    if not re.fullmatch(r"\d{4}", last4):
        errors["card_number"] = "Карта нөмірін тексеріңіз"
    if not _HOLDER_RE.match(holder):
        errors["holder"] = "Карта иесінің атын жазыңыз"
    # Клиент көрсеткен сомамен салыстырамыз: баға өзгерген болса, төлемді тоқтатамыз.
    if "expected_total" in payload and _int(payload.get("expected_total"), -1) != q["total"]:
        raise BillingError("Баға жаңарды. Соманы қайта тексеріп, төлеңіз.", 409)
    if errors:
        raise BillingError("Карта деректерін тексеріңіз", errors=errors)

    conn = get_db()
    now = datetime.now(timezone.utc)
    current = active_payment(conn, user["id"])
    start = current["valid_until"] if current and current["plan"] == q["plan"] else now
    valid_until = start + timedelta(days=30 * PERIODS[q["period"]]["months"] + (5 if q["period"] == "year" else 0))
    row = insert_payment(conn, user["id"], {
        "receipt_no": f"DC-{now:%Y%m%d}-{secrets.token_hex(3).upper()}",
        "plan": q["plan"], "period": q["period"], "items": Jsonb(q["lines"]),
        "subtotal_kzt": q["subtotal"], "discount_kzt": q["discount"], "total_kzt": q["total"],
        "promo": q["promo"], "card_brand": brand, "card_last4": last4, "valid_until": valid_until,
    })
    receipt = payment_json(row)
    if payload.get("email_receipt") in (True, "on", "true", "1"):
        _send_receipt(user, receipt)
    current_app.logger.info("demo payment user=%s receipt=%s total=%s", user["id"], receipt["receipt_no"],
                            receipt["total"])
    return receipt


def _money(n: int) -> str:
    return f"{n:,}".replace(",", " ") + " ₸"


def payment_json(row: dict) -> dict:
    plan = PLAN_BY_KEY.get(row["plan"], {"name": row["plan"]})
    return {
        "receipt_no": row["receipt_no"],
        "plan": row["plan"], "plan_name": plan["name"], "period": row["period"],
        "items": row["items"], "subtotal": row["subtotal_kzt"], "discount": row["discount_kzt"],
        "total": row["total_kzt"], "promo": row["promo"],
        "card": f"{CARD_BRANDS.get(row['card_brand'], row['card_brand'])} •••• {row['card_last4']}",
        "valid_until": row["valid_until"].date().isoformat(),
        "created_at": row["created_at"].isoformat(timespec="minutes"),
    }


def _send_receipt(user: dict, r: dict) -> None:
    lines = [f"- {i['name']} × {i['qty']}: {_money(i['total'])}" for i in r["items"]]
    if r["discount"]:
        lines.append(f"Жеңілдік ({r['promo']}): −{_money(r['discount'])}")
    text = "\n".join([
        f"Сәлеметсіз бе, {user['full_name'] or user['username']}!", "",
        f"DalaCarbon AI төлем түбіртегі № {r['receipt_no']} (ДЕМО — ақша алынған жоқ).", "",
        *lines,
        f"Барлығы: {_money(r['total'])}", f"Карта: {r['card']}",
        f"Тариф {r['plan_name']} {r['valid_until']} дейін белсенді.",
    ])
    send_mail(user["email"], f"DalaCarbon AI — түбіртек {r['receipt_no']}", text)


def billing_context(user: dict) -> dict:
    """Сайттың шаблоны мен мобильді API-ға ортақ: тарифтер, ағымдағы жазылым, тарих."""
    conn = get_db()
    current = active_payment(conn, user["id"])
    return {
        "plans": PLANS, "addons": ADDONS,
        "periods": [{"key": k, "label": v["label"], "billed": v["billed"]} for k, v in PERIODS.items()],
        "current": payment_json(current) if current else None,
        "current_plan": PLAN_BY_KEY[current["plan"]]["name"] if current else PLAN_BY_KEY["start"]["name"],
        "history": [payment_json(r) for r in list_payments(conn, user["id"])],
        "demo": True,
    }


# ---------- Сайт (сессия + CSRF) ----------

def _form_payload() -> dict:
    f = request.form
    return {
        "plan": f.get("plan", ""), "period": f.get("period", ""), "promo": f.get("promo", ""),
        "addons": {a["key"]: f.get(f"addon_{a['key']}", "0") for a in ADDONS},
        "holder": f.get("holder", ""), "card_brand": f.get("card_brand", ""), "card_last4": f.get("card_last4", ""),
        "email_receipt": f.get("email_receipt", ""),
        **({"expected_total": f["expected_total"]} if f.get("expected_total") else {}),
    }


@bp.get("/dashboard/billing/quote")
@login_required
def web_quote():
    a = request.args
    try:
        return jsonify(ok=True, quote=quote(a.get("plan", ""), a.get("period", ""),
                                            {x["key"]: a.get(f"addon_{x['key']}", "0") for x in ADDONS},
                                            a.get("promo")))
    except BillingError as e:
        return jsonify(ok=False, error=e.message, errors=e.errors), e.status


@bp.post("/dashboard/billing/pay")
@login_required
def web_pay():
    check_csrf()
    if request.form.get("card_number") or request.form.get("cvv"):
        # Қорғаныс: карта нөмірі мен CVV ешқашан серверге келмеуі тиіс.
        return jsonify(ok=False, error="Карта нөмірі серверге жіберілмеуі тиіс"), 400
    try:
        return jsonify(ok=True, receipt=pay(g.user, _form_payload()), billing=billing_context(g.user)), 201
    except BillingError as e:
        return jsonify(ok=False, error=e.message, errors=e.errors), e.status
