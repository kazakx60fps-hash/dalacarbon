"""Сервер енді тек API: сайт беттері жоқ, ал бұрынғы бет тексерулері API арқылы сақталған
(тіркелу, алқап, NDVI баптауы, Қазақстан шекарасы, қауіпсіздік тақырыптары)."""

import json

import psycopg
import pytest

from app.validators import PARCEL_MESSAGES

USER = {"email": "info@example.kz", "full_name": "«Жасыл Дала» ШҚ", "username": "jasyl_dala",
        "password": "Dala2026soil", "password_confirm": "Dala2026soil", "region": "akmola", "farm_type": "farm"}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def token(client):
    return client.post("/api/v1/auth/register", json=USER).get_json()["token"]


@pytest.mark.parametrize("path", ["/login", "/register", "/forgot", "/dashboard", "/logout",
                                  "/dashboard/assistant", "/static/js/dash3.js", "/static/css/dash3.css"])
def test_website_pages_are_gone(client, path):
    assert client.get(path).status_code in (404, 405)


def test_root_describes_the_api(client):
    data = client.get("/").get_json()
    assert data["api"] == "/api/v1" and "desktop" in data["apps"]


def test_registration_stores_argon2_hash(client, db_url):
    assert client.post("/api/v1/auth/register", json=USER).status_code == 201
    with psycopg.connect(db_url) as conn:
        pw_hash, newsletter = conn.execute("SELECT password_hash, newsletter FROM users").fetchone()
    assert pw_hash.startswith("$argon2id$") and USER["password"] not in pw_hash
    assert newsletter is False


def test_duplicate_username_and_email_are_polite(client, token):
    res = client.post("/api/v1/auth/register", json={**USER, "username": "JASYL_DALA", "email": "INFO@example.kz"})
    errors = res.get_json()["errors"]
    assert res.status_code == 422 and "бос емес" in errors["username"] and "бұрыннан" in errors["email"]


def test_sql_injection_attempt_is_just_an_invalid_login(client, token):
    res = client.post("/api/v1/auth/login", json={"login": "' OR 1=1 --", "password": "x' OR '1'='1"})
    assert res.status_code == 401
    res = client.post("/api/v1/auth/register", json={**USER, "username": "x'; DROP TABLE users;--"})
    assert res.status_code == 422 and "username" in res.get_json()["errors"]


def test_add_parcel_estimate_and_validation(client, token):
    res = client.post("/api/v1/parcels", json={"name": "Солтүстік", "area_ha": "120,5", "crop": "wheat",
                                               "practice": "notill"}, headers=bearer(token))
    p = res.get_json()["parcel"]
    assert res.status_code == 201 and p["area_ha"] == 120.5 and p["tonnes"] == 76.8 and p["farmer_usd"] == 922
    bad = client.post("/api/v1/parcels", json={"name": "", "area_ha": "0", "crop": "x", "practice": ""},
                      headers=bearer(token)).get_json()["errors"]
    assert bad["name"] == PARCEL_MESSAGES["name_required"] and bad["area_ha"] == PARCEL_MESSAGES["area_invalid"]


def test_ndvi_config_modis_without_key_and_sentinel_with_key(app, client, token):
    ndvi = client.get("/api/v1/dashboard", headers=bearer(token)).get_json()["data"]["ndvi"]
    assert ndvi["provider"] == "modis" and ndvi["instance"] == "" and ndvi["region"] == "akmola"
    assert len(ndvi["regions"]) == 17 and len(ndvi["seasons"]) == 3
    assert ndvi["border"].startswith("/static/data/kazakhstan.geojson")
    app.config["SENTINEL_HUB_INSTANCE_ID"] = "test-instance-id"
    ndvi = client.get("/api/v1/dashboard", headers=bearer(token)).get_json()["data"]["ndvi"]
    assert ndvi["provider"] == "sentinel" and ndvi["instance"] == "test-instance-id"


def test_kazakhstan_border_is_served(client):
    res = client.get("/static/data/kazakhstan.geojson")
    geom = json.loads(res.get_data(as_text=True))["features"][0]["geometry"]
    assert geom["type"] in ("Polygon", "MultiPolygon")


def test_security_headers_on_every_response(client):
    headers = client.get("/").headers
    assert headers["X-Frame-Options"] == "DENY" and headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in headers["Content-Security-Policy"]


def test_unknown_api_path_is_json(client):
    res = client.get("/api/v1/nope")
    assert res.status_code == 404 and res.get_json()["ok"] is False
