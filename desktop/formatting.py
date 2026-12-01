"""Сандар, ақша және күндерді қазақша форматтау (сайттағы Intl.NumberFormat('kk-KZ') сияқты)."""

from __future__ import annotations

from datetime import date, datetime

MONTHS = ["Қаңтар", "Ақпан", "Наурыз", "Сәуір", "Мамыр", "Маусым",
          "Шілде", "Тамыз", "Қыркүйек", "Қазан", "Қараша", "Желтоқсан"]
MONTHS_GEN = ["қаңтар", "ақпан", "наурыз", "сәуір", "мамыр", "маусым",
              "шілде", "тамыз", "қыркүйек", "қазан", "қараша", "желтоқсан"]
MONTHS_SHORT = ["Қаң", "Ақп", "Нау", "Сәу", "Мам", "Мау", "Шіл", "Там", "Қыр", "Қаз", "Қар", "Жел"]
WEEKDAYS = ["Дүйсенбі", "Сейсенбі", "Сәрсенбі", "Бейсенбі", "Жұма", "Сенбі", "Жексенбі"]
WEEKDAYS_SHORT = ["Дс", "Сс", "Ср", "Бс", "Жм", "Сб", "Жк"]

THIN_SPACE = " "


def group(n: float | int, decimals: int = 0) -> str:
    """5000 → «5 000», 12.5 → «12,5» (үтір — ондық бөлгіш, бос орын — мыңдық)."""
    if decimals:
        text = f"{n:,.{decimals}f}"
    else:
        text = f"{round(n):,}"
    return text.replace(",", " ").replace(".", ",")


def number(n: float | int) -> str:
    """Бүтін болса — бөлшексіз, әйтпесе бір таңба: 420.0 → «420», 180.5 → «180,5»."""
    if float(n).is_integer():
        return group(int(n))
    return group(n, 1)


def usd(n: float | int) -> str:
    return "$" + group(n)


def usd_cents(n: float) -> str:
    return "$" + group(n, 2)


def tenge(n: float | int) -> str:
    return group(n) + " ₸"


def percent(n: float, decimals: int = 0) -> str:
    return (group(n, decimals) if decimals else group(n)) + "%"


def parse_date(value: str | date | datetime) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def day_label(d: date) -> str:
    """«Сейсенбі, 1 желтоқсан»"""
    return f"{WEEKDAYS[d.weekday()]}, {d.day} {MONTHS_GEN[d.month - 1]}"


def month_label(d: date) -> str:
    """«Желтоқсан 2026»"""
    return f"{MONTHS[d.month - 1]} {d.year}"


def dmy(value: str | date) -> str:
    """«2026-12-31» → «31.12.2026»"""
    d = parse_date(value)
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def initials(name: str) -> str:
    """«"Жасыл Дала" ШҚ» → «ЖД» (тырнақшалар мен белгілерді елемей)."""
    words = [w.strip("«»\"'.,()") for w in (name or "").split()]
    letters = [w[0] for w in words if w and w[0].isalpha()]
    return ("".join(letters[:2]) or "?").upper()


def plural_events(n: int) -> str:
    return f"{n} оқиға"
