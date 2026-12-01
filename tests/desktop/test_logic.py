"""Qt-сыз логика: карта тексеру, форматтау, markdown, сақталатын күй, карта тайлдары, PKCE."""

from datetime import date, datetime

import pytest

from desktop import card, formatting, markdown
from desktop.google_login import challenge_for, make_verifier
from desktop.state import Session, protect, unprotect
from desktop.widgets.map import KZ_BOUNDS, lonlat_to_world, ndvi_url, tile_bbox_3857, tile_in_kz, world_to_lonlat


# ── Банк картасы ──

@pytest.mark.parametrize("number,brand", [("4242424242424242", "visa"), ("5555555555554444", "mastercard"),
                                          ("2223003122003222", "mastercard"), ("6200000000000005", "unionpay"),
                                          ("3530111333300000", "")])
def test_card_brand(number, brand):
    assert card.card_brand(number) == brand


def test_luhn_and_grouping():
    assert card.luhn_ok("4242424242424242") and not card.luhn_ok("4242424242424241")
    assert not card.luhn_ok("4242")
    assert card.group_card("4242 4242-4242x4242") == "4242 4242 4242 4242"
    assert card.format_expiry("1229") == "12/29" and card.format_expiry("1") == "1"
    assert card.mask_for_display("4242") == "4242  ••••  ••••  ••••"


def test_expiry_rules():
    now = datetime(2026, 12, 1)
    assert card.expiry_ok("12/26", now) and card.expiry_ok("01/30", now)
    assert not card.expiry_ok("11/26", now)          # өтіп кеткен
    assert not card.expiry_ok("13/27", now)          # 13-ай жоқ
    assert not card.expiry_ok("01/45", now)          # 15 жылдан алыс
    assert not card.expiry_ok("1226", now)


def test_validate_and_payload_never_include_full_number():
    errors = card.validate("4242 4242 4242 4241", "A", "11/20", "1x", datetime(2026, 12, 1))
    assert set(errors) == {"number", "holder", "expiry", "cvv"}
    assert card.validate(card.TEST_CARD, "Aigerim Seitova", "12/29", "123", datetime(2026, 12, 1)) == {}
    payload = card.safe_payload(card.TEST_CARD, " Aigerim ")
    assert payload == {"card_brand": "visa", "card_last4": "4242", "holder": "Aigerim"}
    assert "4242424242424242" not in str(payload)


# ── Форматтау ──

def test_kazakh_number_formatting():
    assert formatting.group(5000) == "5 000" and formatting.group(12.5, 1) == "12,5"
    assert formatting.number(420.0) == "420" and formatting.number(180.5) == "180,5"
    assert formatting.usd(38250) == "$38 250" and formatting.tenge(49900) == "49 900 ₸"
    assert formatting.day_label(date(2026, 12, 1)) == "Сейсенбі, 1 желтоқсан"
    assert formatting.month_label(date(2026, 12, 1)) == "Желтоқсан 2026"
    assert formatting.dmy("2026-12-31") == "31.12.2026"
    assert formatting.initials("«Жасыл Дала» ШҚ") == "ЖД" and formatting.initials("") == "?"


# ── ИИ жауабы: қауіпсіз markdown ──

def test_markdown_is_escaped_and_structured():
    html = markdown.to_html("**Табыс:** $7 650\n- бидай\n- арпа\n1. бір\n<script>alert(1)</script>")
    assert "<b>Табыс:</b>" in html and html.count("<li") == 3 and "<ul" in html and "<ol" in html
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert markdown.plain("<b>x</b>\ny") == "&lt;b&gt;x&lt;/b&gt;<br>y"


# ── Сақталатын күй ──

def test_token_is_sealed_on_disk(tmp_path):
    s = Session(path=tmp_path / "s.json")
    s.sign_in("secret-token-value-123", remember=True)
    raw = (tmp_path / "s.json").read_text(encoding="utf-8")
    assert "secret-token-value-123" not in raw  # DPAPI (Windows) немесе base64 — ашық мәтін емес
    assert Session.load(tmp_path / "s.json").token == "secret-token-value-123"
    assert unprotect(protect("abc")) == "abc" and unprotect("garbage") is None


def test_token_not_kept_without_remember(tmp_path):
    s = Session(path=tmp_path / "s.json")
    s.sign_in("tok-xyz", remember=False)
    assert Session.load(tmp_path / "s.json").token is None
    s.sign_in("tok-xyz", remember=True)
    s.sign_out()
    assert Session.load(tmp_path / "s.json").token is None


# ── NDVI картасы ──

def test_mercator_roundtrip_and_tiles():
    p = lonlat_to_world(51.13, 71.43, 6)
    lat, lon = world_to_lonlat(p, 6)
    assert abs(lat - 51.13) < 1e-6 and abs(lon - 71.43) < 1e-6
    minx, miny, maxx, maxy = tile_bbox_3857(0, 0, 0)
    assert round(maxx) == 20037508 and round(minx) == -20037508 and maxy > miny
    (s, w), (n, e) = KZ_BOUNDS
    c = lonlat_to_world((s + n) / 2, (w + e) / 2, 6)
    assert tile_in_kz(6, int(c.x() // 256), int(c.y() // 256))
    assert not tile_in_kz(6, 0, 0)


def test_ndvi_urls():
    season = {"date": "2026-07-12", "from": "2026-06-01", "to": "2026-08-31"}
    modis = ndvi_url({"provider": "modis"}, season, 5, 22, 11)
    assert modis.startswith("https://gibs.earthdata.nasa.gov/") and "/2026-07-12/" in modis and modis.endswith("/5/11/22.png")
    sentinel = ndvi_url({"provider": "sentinel", "instance": "id/../x", "layer": "NDVI"}, season, 5, 22, 11)
    assert sentinel.startswith("https://sh.dataspace.copernicus.eu/ogc/wms/id%2F..%2Fx?")
    assert "TIME=2026-06-01%2F2026-08-31" in sentinel and "MAXCC=20" in sentinel


# ── Google: PKCE сервермен сәйкес ──

def test_pkce_challenge_matches_server():
    from app.google_auth import s256

    v = make_verifier()
    assert len(v) >= 43 and challenge_for(v) == s256(v) and len(challenge_for(v)) == 43
