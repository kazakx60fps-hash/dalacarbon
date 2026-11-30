"""Қосымшаға жазылым (ДЕМО режим): тіркелгеннен кейін 30 күн тегін, сосын ақылы.

- Тегін кезең users.created_at-тан басталады. Ол біткенде және төлем болмаса — қосымша жабылады:
  сайтта тек төлем беті, API-да 402 (мобильді қосымша төлем экранын көрсетеді).
- Нақты ақша алынбайды: төлем провайдері (Kaspi Pay, CloudPayments, Stripe т.б.) әлі қосылмаған.
- Карта нөмірі мен CVV тек браузерде/телефонда тексеріледі (Luhn, мерзім) және серверге
  ЖІБЕРІЛМЕЙДІ — сервер тек карта түрі мен соңғы 4 санын алады. Соманы әрқашан сервер есептейді.
"""

from __future__ import annotations

import math
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, redirect, request, url_for
from psycopg.types.json import Jsonb

from .auth import login_required
from .db import active_payment, get_db, insert_payment, list_payments
from .mailer import send_mail
from .security import check_csrf

TRIAL_DAYS = 30

# Бағалар теңгемен (₸). Өзгерту үшін — тек осы жерді түзетіңіз.
PRODUCT = {
    "name": "DalaCarbon AI",
    "features": [
        "Барлық алқаптар мен MRV есебі",
        "Sentinel-2 және MODIS NDVI картасы",
        "ИИ көмекші",
        "Сайт пен мобильді қосымша",
    ],
}
PERIODS = {
    "month": {"label": "Ай сайын", "months": 1, "days": 30, "price": 4_990, "note": None},
    "year": {"label": "Жылына", "months": 12, "days": 365, "price": 49_900, "note": "2 ай тегін"},
}

# Демо промокодтар (жеңілдік үлесі). Нақты жүйеде — дерекқорда, мерзімімен.
PROMO_CODES = {"DALA10": 0.10, "FERMER20": 0.20}

CARD_BRANDS = {"visa": "Visa", "mastercard": "Mastercard", "unionpay": "UnionPay"}

bp = Blueprint("billing", __name__)


class BillingError(Exception):
    def __init__(self, message: str, status: int = 422, errors: dict | None = None):
        super().__init__(message)
        self.message, self.status, self.errors = message, status, errors or {}


# ---------- Жазылым күйі ----------

def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def trial_end(user: dict) -> datetime:
    return _utc(user["created_at"]) + timedelta(days=TRIAL_DAYS)


_LOOKUP = object()  # current берілмесе — дерекқордан аламыз (None = «төлем жоқ»)


def subscription_status(user: dict, current=_LOOKUP, now: datetime | None = None) -> dict:
    """{state: trial|active|expired, until, days_left, label}. current — active_payment() нәтижесі немесе None."""
    now = now or datetime.now(timezone.utc)
    if current is _LOOKUP:
        current = active_payment(get_db(), user["id"])
    t_end = trial_end(user)
    if current:
        state, until = "active", _utc(current["valid_until"])
    elif now < t_end:
        state, until = "trial", t_end
    else:
        state, until = "expired", t_end
    days_left = max(0, math.ceil((until - now).total_seconds() / 86400))
    label = {
        "active": f"Жазылым белсенді · {until:%d.%m.%Y} дейін",
        "trial": f"Тегін кезең · {days_left} күн қалды",
        "expired": "Тегін кезең аяқталды",
    }[state]
    return {"state": state, "until": until.date().isoformat(), "days_left": days_left,
            "trial_ends": t_end.date().isoformat(), "label": label}


def has_access(user: dict) -> bool:
    return subscription_status(user)["state"] != "expired"


def access_required(view):
    """Сайттағы әрекеттер (алқап, есеп, ИИ): тегін кезең біткен және төлемеген болса — 402."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not has_access(g.user):
            if request.method == "GET" and not request.accept_mimetypes.accept_json:
                return redirect(url_for("main.dashboard"))
            return jsonify(ok=False, error="Тегін кезең аяқталды. Жалғастыру үшін жазылымды төлеңіз.",
                           subscription=subscription_status(g.user)), 402
        return view(*args, **kwargs)

    return wrapped


# ---------- Есеп және төлем ----------

def quote(period: str, promo: str | None) -> dict:
    """Тапсырыстың есебі. Қате мән келсе BillingError (422)."""
    if period not in PERIODS:
        raise BillingError("Төлем кезеңін таңдаңыз", errors={"period": "Ай немесе жыл"})
    per = PERIODS[period]
    lines = [{"key": period, "name": f"{PRODUCT['name']} · {per['label'].lower()}", "qty": 1,
              "price": per["price"], "total": per["price"], "note": per["note"]}]
    subtotal = per["price"]
    code = (promo or "").strip().upper()
    rate = PROMO_CODES.get(code, 0.0)
    if code and not rate:
        raise BillingError("Промокод жарамсыз", errors={"promo": "Мұндай промокод жоқ"})
    discount = round(subtotal * rate)
    return {"period": period, "lines": lines, "subtotal": subtotal, "promo": code if rate else None,
            "promo_rate": rate, "discount": discount, "total": subtotal - discount, "currency": "KZT"}


def _int(value, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


_HOLDER_RE = re.compile(r"^[A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі .'-]{2,60}$")


def pay(user: dict, payload: dict) -> dict:
    """Демо төлем: соманы қайта есептейді, карта түрі мен соңғы 4 санын ғана сақтайды."""
    q = quote(str(payload.get("period", "")), payload.get("promo"))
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
    # Тегін кезеңде төлесе — жазылым тегін күндер біткен соң басталады (күндер жоғалмайды).
    start = max([now, trial_end(user)] + ([_utc(current["valid_until"])] if current else []))
    row = insert_payment(conn, user["id"], {
        "receipt_no": f"DC-{now:%Y%m%d}-{secrets.token_hex(3).upper()}",
        "plan": "app", "period": q["period"], "items": Jsonb(q["lines"]),
        "subtotal_kzt": q["subtotal"], "discount_kzt": q["discount"], "total_kzt": q["total"],
        "promo": q["promo"], "card_brand": brand, "card_last4": last4,
        "valid_until": start + timedelta(days=PERIODS[q["period"]]["days"]),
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
    return {
        "receipt_no": row["receipt_no"],
        "plan_name": PRODUCT["name"], "period": row["period"],
        "period_label": PERIODS.get(row["period"], {}).get("label", row["period"]),
        "items": row["items"], "subtotal": row["subtotal_kzt"], "discount": row["discount_kzt"],
        "total": row["total_kzt"], "promo": row["promo"],
        "card": f"{CARD_BRANDS.get(row['card_brand'], row['card_brand'])} •••• {row['card_last4']}",
        "valid_until": _utc(row["valid_until"]).date().isoformat(),
        "created_at": row["created_at"].isoformat(timespec="minutes"),
    }


def _send_receipt(user: dict, r: dict) -> None:
    lines = [f"- {i['name']}: {_money(i['total'])}" for i in r["items"]]
    if r["discount"]:
        lines.append(f"Жеңілдік ({r['promo']}): −{_money(r['discount'])}")
    text = "\n".join([
        f"Сәлеметсіз бе, {user['full_name'] or user['username']}!", "",
        f"DalaCarbon AI төлем түбіртегі № {r['receipt_no']} (ДЕМО — ақша алынған жоқ).", "",
        *lines,
        f"Барлығы: {_money(r['total'])}", f"Карта: {r['card']}",
        f"Жазылым {r['valid_until']} дейін белсенді.",
    ])
    send_mail(user["email"], f"DalaCarbon AI — түбіртек {r['receipt_no']}", text)


def billing_context(user: dict) -> dict:
    """Сайттың шаблоны мен мобильді API-ға ортақ: баға, жазылым күйі, төлем тарихы."""
    conn = get_db()
    current = active_payment(conn, user["id"])
    return {
        "product": PRODUCT, "trial_days": TRIAL_DAYS,
        "periods": [{"key": k, "label": v["label"], "price": v["price"], "note": v["note"]} for k, v in PERIODS.items()],
        "status": subscription_status(user, current),
        "current": payment_json(current) if current else None,
        "history": [payment_json(r) for r in list_payments(conn, user["id"])],
        "demo": True,
    }


# ---------- Сайт (сессия + CSRF) ----------

@bp.get("/dashboard/billing/quote")
@login_required
def web_quote():
    try:
        return jsonify(ok=True, quote=quote(request.args.get("period", ""), request.args.get("promo")))
    except BillingError as e:
        return jsonify(ok=False, error=e.message, errors=e.errors), e.status


@bp.post("/dashboard/billing/pay")
@login_required
def web_pay():
    check_csrf()
    f = request.form
    if f.get("card_number") or f.get("cvv"):
        # Қорғаныс: карта нөмірі мен CVV ешқашан серверге келмеуі тиіс.
        return jsonify(ok=False, error="Карта нөмірі серверге жіберілмеуі тиіс"), 400
    payload = {k: f.get(k, "") for k in ("period", "promo", "holder", "card_brand", "card_last4", "email_receipt")}
    if f.get("expected_total"):
        payload["expected_total"] = f["expected_total"]
    try:
        return jsonify(ok=True, receipt=pay(g.user, payload), billing=billing_context(g.user)), 201
    except BillingError as e:
        return jsonify(ok=False, error=e.message, errors=e.errors), e.status
