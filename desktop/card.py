"""Банк картасын тексеру (бұрынғы checkout.js және мобильді card.dart ережелері).

Карта нөмірі мен CVV ешқашан серверге жіберілмейді: сервер тек карта түрі мен соңғы 4 санын алады.
Бұл модульде Qt жоқ — таза функциялар, тесттері оңай.
"""

from __future__ import annotations

import re
from datetime import date, datetime

_MASTERCARD = re.compile(r"^(5[1-5]|2(2[2-9][1-9]|2[3-9]\d|[3-6]\d\d|7[01]\d|720))")
HOLDER_RE = re.compile(r"^[A-Za-zА-Яа-яЁёӘәҒғҚқҢңӨөҰұҮүҺһІі .'-]{2,60}$")
_EXPIRY_RE = re.compile(r"^(\d{2})/(\d{2})$")

BRAND_LABELS = {"visa": "VISA", "mastercard": "Mastercard", "unionpay": "UnionPay"}
TEST_CARD = "4242 4242 4242 4242"
MAX_DIGITS = 19
MAX_YEARS_AHEAD = 15


def only_digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def card_brand(digits: str) -> str:
    """'visa' | 'mastercard' | 'unionpay' | ''"""
    if digits.startswith("4"):
        return "visa"
    if _MASTERCARD.match(digits):
        return "mastercard"
    if digits.startswith("62"):
        return "unionpay"
    return ""


def luhn_ok(digits: str) -> bool:
    if len(digits) < 13 or not digits.isdigit():
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        x = int(ch)
        if i % 2 == 1:
            x *= 2
            if x > 9:
                x -= 9
        total += x
    return total % 10 == 0


def expiry_ok(value: str, now: datetime | date | None = None) -> bool:
    """«АА/ЖЖ»: ай 01–12, айдың соңына дейін жарамды, 15 жылдан алыс емес."""
    m = _EXPIRY_RE.match(value or "")
    if not m:
        return False
    month, year = int(m.group(1)), 2000 + int(m.group(2))
    if not 1 <= month <= 12:
        return False
    today = now or datetime.now()
    today_ym = (today.year, today.month)
    return (year, month) >= today_ym and year <= today.year + MAX_YEARS_AHEAD


def group_card(digits: str) -> str:
    """«4242424242424242» → «4242 4242 4242 4242»"""
    digits = only_digits(digits)[:MAX_DIGITS]
    return " ".join(digits[i:i + 4] for i in range(0, len(digits), 4))


def format_expiry(raw: str) -> str:
    """Теріп жатқанда «1226» → «12/26»."""
    d = only_digits(raw)[:4]
    if len(d) >= 3:
        return f"{d[:2]}/{d[2:]}"
    return d


def mask_for_display(digits: str) -> str:
    """Карта суретіндегі нөмір: терілгені көрінеді, қалғаны «•»."""
    digits = only_digits(digits)[:16]
    padded = digits + "•" * (16 - len(digits))
    return "  ".join(padded[i:i + 4] for i in range(0, 16, 4))


def holder_ok(value: str) -> bool:
    return bool(HOLDER_RE.match((value or "").strip()))


def cvv_ok(value: str, brand: str = "") -> bool:
    d = only_digits(value)
    return len(d) in (3, 4) and len(d) == len(value or "")


def validate(number: str, holder: str, expiry: str, cvv: str, now: datetime | None = None) -> dict[str, str]:
    """Барлық өрістің қатесі (бос сөздік — бәрі дұрыс). Мәтіндер сайттағыдай."""
    errors: dict[str, str] = {}
    digits = only_digits(number)
    if not holder_ok(holder):
        errors["holder"] = "Карта иесінің атын жазыңыз"
    if not digits:
        errors["number"] = "Карта нөмірін жазыңыз"
    elif not card_brand(digits):
        errors["number"] = "Visa, Mastercard немесе UnionPay картасы керек"
    elif not luhn_ok(digits):
        errors["number"] = "Карта нөмірі қате"
    if not expiry_ok(expiry, now):
        errors["expiry"] = "Мерзімі АА/ЖЖ, өтпеген болуы керек"
    if not cvv_ok(cvv):
        errors["cvv"] = "CVV — 3 немесе 4 сан"
    return errors


def safe_payload(number: str, holder: str) -> dict[str, str]:
    """Серверге кететін жалғыз карта мәліметі: түрі мен соңғы 4 саны (нөмір мен CVV емес)."""
    digits = only_digits(number)
    return {"card_brand": card_brand(digits), "card_last4": digits[-4:], "holder": holder.strip()}
