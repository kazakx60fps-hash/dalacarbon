"""Қауіпсіздік: кіруді таңдап көруге шектеу, тіркелу/қалпына келтіру спамы, хаттағы сілтеменің хосты,
email растау, HTTPS баптаулары. (Google байланысы — test_google_desktop.py.)"""

import re

import psycopg
import pytest

import app.auth as auth_module
from app import create_app
from app.security import RateLimiter

USER = {"email": "info@example.kz", "full_name": "«Жасыл Дала» ШҚ", "username": "jasyl_dala",
        "password": "Dala2026soil", "password_confirm": "Dala2026soil", "region": "akmola", "farm_type": "farm"}


def api_login(client, password, login="jasyl_dala"):
    return client.post("/api/v1/auth/login", json={"login": login, "password": password})


@pytest.fixture()
def user(client):
    assert client.post("/api/v1/auth/register", json=USER).status_code == 201
    return USER


@pytest.fixture()
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(auth_module, "send_mail", lambda to, subject, text: sent.append((to, subject, text)))
    return sent


# ---------- RateLimiter ----------

def test_rate_limiter_counts_waits_and_resets(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("app.security.time.monotonic", lambda: now[0])
    rl = RateLimiter(2, 60)
    assert rl.allow("a") and rl.allow("a") and not rl.allow("a")
    assert rl.retry_after("a") == 60 and rl.retry_after("b") == 0
    now[0] += 61
    assert rl.retry_after("a") == 0 and "a" not in rl._hits  # ескі жазбалар жадтан өшеді
    rl.record("a")
    rl.record("a")
    rl.reset("a")
    assert rl.retry_after("a") == 0


# ---------- Кіру ----------

def test_login_locks_after_repeated_failures(app, client, user):
    app.config["LOGIN_USER_RATE"] = (3, 900)
    for _ in range(3):
        assert api_login(client, "Wrong2026pass").status_code == 401
    res = api_login(client, USER["password"])  # дұрыс құпиясөз де уақытша қабылданбайды
    assert res.status_code == 429
    assert int(res.headers["Retry-After"]) > 0 and "минуттан соң" in res.get_json()["error"]
    assert api_login(client, "Wrong2026pass", login="other_user").status_code == 401  # басқа логин ашық


def test_login_lock_ignores_letter_case(app, client, user):
    app.config["LOGIN_USER_RATE"] = (3, 900)
    api_login(client, "Wrong2026pass")
    api_login(client, "Wrong2026pass", login="JASYL_DALA")
    api_login(client, "Wrong2026pass", login="Jasyl_Dala")
    assert api_login(client, USER["password"]).status_code == 429


def test_successful_login_clears_the_counter(app, client, user):
    app.config["LOGIN_USER_RATE"] = (3, 900)
    api_login(client, "Wrong2026pass")
    api_login(client, "Wrong2026pass")
    assert api_login(client, USER["password"]).status_code == 200
    api_login(client, "Wrong2026pass")
    api_login(client, "Wrong2026pass")
    assert api_login(client, USER["password"]).status_code == 200


def test_login_limited_per_ip_across_many_logins(app, client, user):
    app.config["LOGIN_IP_RATE"] = (3, 900)
    for name in ("user_one", "user_two", "user_three"):
        assert api_login(client, "Wrong2026pass", login=name).status_code == 401
    assert api_login(client, USER["password"]).status_code == 429


# ---------- Тіркелу және қалпына келтіру ----------

def test_registration_limited_per_ip(app, client):
    app.config["REGISTER_RATE"] = (1, 3600)
    assert client.post("/api/v1/auth/register", json=USER).status_code == 201
    other = {**USER, "email": "two@example.kz", "username": "second_farm"}
    res = client.post("/api/v1/auth/register", json=other)
    assert res.status_code == 429 and "минуттан соң" in res.get_json()["error"]


def test_failed_validation_does_not_use_up_registration_limit(app, client):
    app.config["REGISTER_RATE"] = (1, 3600)
    assert client.post("/api/v1/auth/register", json={**USER, "password_confirm": "x"}).status_code == 422
    assert client.post("/api/v1/auth/register", json=USER).status_code == 201


def test_forgot_limited_per_ip(app, client, user, outbox):
    app.config["FORGOT_RATE"] = (2, 3600)
    for _ in range(2):
        assert client.post("/api/v1/auth/forgot", json={"email": "nobody@example.kz"}).status_code == 202
    assert client.post("/api/v1/auth/forgot", json={"email": USER["email"]}).status_code == 429
    assert not outbox


# ---------- Хаттағы сілтеме (Host тақырыбын бұрмалау) ----------

def _reset_rows(db_url):
    with psycopg.connect(db_url) as conn:
        return conn.execute("SELECT COUNT(*) FROM password_resets").fetchone()[0]


def test_reset_link_not_built_from_foreign_host(client, user, outbox, db_url):
    client.post("/api/v1/auth/forgot", json={"email": USER["email"]}, headers={"Host": "evil.example"})
    assert not outbox and _reset_rows(db_url) == 0


@pytest.mark.parametrize("host", ["localhost:5000", "127.0.0.1:5000", "10.0.2.2:5000", "192.168.18.98:5000"])
def test_reset_link_works_in_local_development(client, user, outbox, host):
    client.post("/api/v1/auth/forgot", json={"email": USER["email"]}, headers={"Host": host})
    assert outbox and f"http://{host}/reset/" in outbox[-1][2]


def test_password_reset_marks_email_verified(client, user, outbox, db_url):
    client.post("/api/v1/auth/forgot", json={"email": USER["email"]})
    path = re.search(r"http://localhost(/reset/\S+)", outbox[-1][2]).group(1)
    html = client.get(path).get_data(as_text=True)
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)
    client.post(path, data={"csrf_token": csrf, "password": "Jana2026soil", "password_confirm": "Jana2026soil"})
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT email_verified FROM users").fetchone()[0] is True


# ---------- HTTPS ----------

def test_hsts_only_over_https(client):
    assert "Strict-Transport-Security" not in client.get("/").headers
    res = client.get("/", base_url="https://localhost")
    assert res.headers["Strict-Transport-Security"].startswith("max-age=31536000")


def test_secure_cookie_when_base_url_is_https(db_url):
    common = {"TESTING": True, "SECRET_KEY": "test-secret", "DATABASE_URL": db_url}
    assert create_app({**common, "APP_BASE_URL": ""}).config["SESSION_COOKIE_SECURE"] is False
    assert create_app({**common, "APP_BASE_URL": "https://dalacarbon.kz"}).config["SESSION_COOKIE_SECURE"] is True
