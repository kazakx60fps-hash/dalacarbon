"""Қауіпсіздік: кіруді таңдап көруге шектеу, тіркелу/қалпына келтіру спамы, Google байланысы,
хаттағы сілтеменің хосты, HTTPS баптаулары."""

import re

import psycopg
import pytest

import app.auth as auth_module
from app import create_app
from app.security import RateLimiter

USER = {"email": "info@example.kz", "full_name": "«Жасыл Дала» ШҚ", "username": "jasyl_dala",
        "password": "Dala2026soil", "password_confirm": "Dala2026soil", "region": "akmola", "farm_type": "farm"}
GOOGLE_USER = {"sub": "1098765432100", "email": "info@example.kz", "email_verified": True, "name": "Ерлан"}


def csrf(client, path, **kw):
    html = client.get(path, **kw).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def web_login(client, password, login="jasyl_dala"):
    return client.post("/login", data={"csrf_token": csrf(client, "/login"), "login": login, "password": password})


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
    rl.record("a"), rl.record("a")
    rl.reset("a")
    assert rl.retry_after("a") == 0


# ---------- Кіру ----------

def test_web_login_locks_after_repeated_failures(app, client, user):
    app.config["LOGIN_USER_RATE"] = (3, 900)
    for _ in range(3):
        assert web_login(client, "Wrong2026pass").status_code == 401
    res = web_login(client, USER["password"])  # дұрыс құпиясөз де уақытша қабылданбайды
    assert res.status_code == 429
    assert "Кіру уақытша жабық" in res.get_data(as_text=True)
    assert web_login(client, "Wrong2026pass", login="other_user").status_code == 401  # басқа логин ашық


def test_successful_login_clears_the_counter(app, client, user):
    app.config["LOGIN_USER_RATE"] = (3, 900)
    web_login(client, "Wrong2026pass")
    web_login(client, "Wrong2026pass")
    assert web_login(client, USER["password"]).status_code == 303
    client.post("/logout", data={"csrf_token": csrf(client, "/dashboard")})
    web_login(client, "Wrong2026pass")
    web_login(client, "Wrong2026pass")
    assert web_login(client, USER["password"]).status_code == 303


def test_api_login_lock_is_shared_with_website(app, client, user):
    app.config["LOGIN_USER_RATE"] = (3, 900)
    web_login(client, "Wrong2026pass")
    api_login(client, "Wrong2026pass")
    api_login(client, "Wrong2026pass", login="JASYL_DALA")  # регистр есепті айналып өтпейді
    res = api_login(client, USER["password"])
    assert res.status_code == 429
    assert int(res.headers["Retry-After"]) > 0 and "минуттан соң" in res.get_json()["error"]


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
    assert client.post("/api/v1/auth/register", json=other).status_code == 429
    client.post("/logout", data={"csrf_token": csrf(client, "/login")})
    res = client.post("/register", data={**other, "csrf_token": csrf(client, "/register")})
    assert res.status_code == 429 and "минуттан соң" in res.get_data(as_text=True)


def test_failed_validation_does_not_use_up_registration_limit(app, client):
    app.config["REGISTER_RATE"] = (1, 3600)
    assert client.post("/api/v1/auth/register", json={**USER, "password_confirm": "x"}).status_code == 422
    assert client.post("/api/v1/auth/register", json=USER).status_code == 201


def test_forgot_limited_per_ip(app, client, user, outbox):
    app.config["FORGOT_RATE"] = (2, 3600)
    for _ in range(2):
        assert client.post("/api/v1/auth/forgot", json={"email": "nobody@example.kz"}).status_code == 202
    assert client.post("/api/v1/auth/forgot", json={"email": USER["email"]}).status_code == 429
    res = client.post("/forgot", data={"csrf_token": csrf(client, "/forgot"), "email": USER["email"]})
    assert res.status_code == 429
    assert not outbox


# ---------- Хаттағы сілтеме (Host тақырыбын бұрмалау) ----------

def _reset_rows(db_url):
    with psycopg.connect(db_url) as conn:
        return conn.execute("SELECT COUNT(*) FROM password_resets").fetchone()[0]


def test_reset_link_not_built_from_foreign_host(client, user, outbox, db_url):
    evil = {"Host": "evil.example"}
    client.post("/forgot", data={"csrf_token": csrf(client, "/forgot", headers=evil), "email": USER["email"]},
                headers=evil)
    assert not outbox and _reset_rows(db_url) == 0


@pytest.mark.parametrize("host", ["localhost:5000", "127.0.0.1:5000", "10.0.2.2:5000", "192.168.18.98:5000"])
def test_reset_link_works_in_local_development(client, user, outbox, host):
    h = {"Host": host}
    client.post("/forgot", data={"csrf_token": csrf(client, "/forgot", headers=h), "email": USER["email"]}, headers=h)
    assert outbox and f"http://{host}/reset/" in outbox[-1][2]


# ---------- Google: бөтен адам ашқан аккаунт (account pre-hijacking) ----------

@pytest.fixture()
def google(app, db_url, monkeypatch):
    gapp = create_app({
        "TESTING": True, "SECRET_KEY": "test-secret", "DATABASE_URL": db_url,
        "GOOGLE_CLIENT_ID": "test-client.apps.googleusercontent.com", "GOOGLE_CLIENT_SECRET": "test-secret",
        "APP_BASE_URL": "",
    })
    oauth_client = gapp.extensions["dalacarbon_oauth"].create_client("google")
    monkeypatch.setattr(oauth_client, "authorize_access_token",
                        lambda **kw: {"access_token": "x", "userinfo": GOOGLE_USER})
    return gapp


def _user(db_url):
    with psycopg.connect(db_url) as conn:
        return conn.execute("SELECT password_hash, google_sub, email_verified FROM users").fetchone()


def test_google_link_to_unverified_account_drops_password_and_sessions(google, db_url):
    attacker = google.test_client()
    assert attacker.post("/api/v1/auth/register", json=USER).status_code == 201  # бөтен email-мен
    api_token = api_login(attacker, USER["password"]).get_json()["token"]
    web_login(attacker, USER["password"])
    assert attacker.get("/dashboard").status_code == 200

    owner = google.test_client()  # email-дің нақты иесі Google арқылы кіреді
    assert owner.get("/auth/google/callback").headers["Location"].endswith("/dashboard")
    assert owner.get("/dashboard").status_code == 200

    pw_hash, sub, verified = _user(db_url)
    assert pw_hash is None and sub == GOOGLE_USER["sub"] and verified
    assert attacker.get("/dashboard").status_code == 302  # шабуылдаушының сессиясы жабылды
    assert attacker.get("/api/v1/me", headers={"Authorization": f"Bearer {api_token}"}).status_code == 401
    assert api_login(attacker, USER["password"]).status_code == 401  # ескі құпиясөз жарамсыз


def test_google_link_to_verified_account_keeps_password(google, db_url):
    client = google.test_client()
    assert client.post("/api/v1/auth/register", json=USER).status_code == 201
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE users SET email_verified = TRUE")  # мысалы, хаттағы сілтеме арқылы растаған
    assert client.get("/auth/google/callback").headers["Location"].endswith("/dashboard")
    pw_hash, sub, _ = _user(db_url)
    assert pw_hash.startswith("$argon2id$") and sub == GOOGLE_USER["sub"]


def test_password_reset_marks_email_verified(client, user, outbox, db_url):
    client.post("/forgot", data={"csrf_token": csrf(client, "/forgot"), "email": USER["email"]})
    path = re.search(r"http://localhost(/reset/\S+)", outbox[-1][2]).group(1)
    client.post(path, data={"csrf_token": csrf(client, path), "password": "Jana2026soil",
                            "password_confirm": "Jana2026soil"})
    assert _user(db_url)[2] is True


# ---------- HTTPS ----------

def test_hsts_only_over_https(client):
    assert "Strict-Transport-Security" not in client.get("/login").headers
    res = client.get("/login", base_url="https://localhost")
    assert res.headers["Strict-Transport-Security"].startswith("max-age=31536000")


def test_secure_cookie_when_base_url_is_https(db_url):
    common = {"TESTING": True, "SECRET_KEY": "test-secret", "DATABASE_URL": db_url}
    assert create_app({**common, "APP_BASE_URL": ""}).config["SESSION_COOKIE_SECURE"] is False
    assert create_app({**common, "APP_BASE_URL": "https://dalacarbon.kz"}).config["SESSION_COOKIE_SECURE"] is True
