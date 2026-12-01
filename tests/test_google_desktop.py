"""Google арқылы кіру — жұмыс үстелі қосымшасының ағыны (loopback + PKCE, бір реттік код).

Google-дың өзіне сұраныс жіберілмейді: Authlib клиентінің әдістері алмастырылады.
"""

import secrets
from urllib.parse import parse_qs, urlencode, urlsplit

import psycopg
import pytest
from authlib.integrations.base_client.errors import OAuthError
from flask import redirect

from app import create_app
from app.google_auth import s256, valid_loopback

GOOGLE_USER = {"sub": "1098765432100", "email": "Fermer.Dala@gmail.com", "email_verified": True, "name": "Ерлан Дала"}
LOOPBACK = "http://127.0.0.1:53682/callback"


@pytest.fixture()
def gapp(app, db_url):
    return create_app({
        "TESTING": True, "SECRET_KEY": "test-secret", "DATABASE_URL": db_url, "APP_BASE_URL": "",
        "GOOGLE_CLIENT_ID": "test-client.apps.googleusercontent.com", "GOOGLE_CLIENT_SECRET": "test-secret",
    })


@pytest.fixture()
def google_says(gapp, monkeypatch):
    client = gapp.extensions["dalacarbon_oauth"].create_client("google")
    monkeypatch.setattr(client, "authorize_redirect",
                        lambda uri, **kw: redirect("https://accounts.google.com/o/oauth2/v2/auth?redirect_uri=" + uri))

    def _set(userinfo=None, error=False):
        def fake_token(**kwargs):
            if error:
                raise OAuthError(error="access_denied")
            return {"access_token": "x", "userinfo": userinfo}
        monkeypatch.setattr(client, "authorize_access_token", fake_token)

    return _set


def start(client, verifier, state="state-1234567890abcd", uri=LOOPBACK):
    q = urlencode({"redirect_uri": uri, "code_challenge": s256(verifier), "state": state})
    return client.get(f"/auth/google/desktop?{q}")


def callback_params(client):
    res = client.get("/auth/google/callback")
    assert res.status_code == 302
    loc = urlsplit(res.headers["Location"])
    assert f"{loc.scheme}://{loc.netloc}{loc.path}" == LOOPBACK
    return {k: v[0] for k, v in parse_qs(loc.query).items()}


def login_via_google(gclient, google_says, userinfo=GOOGLE_USER):
    verifier = secrets.token_urlsafe(48)
    google_says(userinfo)
    assert start(gclient, verifier).headers["Location"].startswith("https://accounts.google.com/")
    params = callback_params(gclient)
    return verifier, params


def test_loopback_validation():
    assert valid_loopback("http://127.0.0.1:53682/callback")
    assert valid_loopback("http://localhost:8080/callback")
    for bad in ("https://evil.example/callback", "http://127.0.0.1/callback", "http://127.0.0.1:80/callback",
                "http://127.0.0.1:5000/other", "http://user@127.0.0.1:5000/callback",
                "http://127.0.0.1:5000/callback?x=1", "http://127.0.0.1.evil.example:5000/callback"):
        assert not valid_loopback(bad), bad


def test_start_rejects_foreign_redirect_and_bad_challenge(gapp):
    c = gapp.test_client()
    assert start(c, "v" * 50, uri="https://evil.example/callback").status_code == 400
    q = urlencode({"redirect_uri": LOOPBACK, "code_challenge": "short", "state": "state-1234567890abcd"})
    assert c.get(f"/auth/google/desktop?{q}").status_code == 400
    assert c.get("/auth/google/callback").status_code == 400  # бастамай келген callback


def test_not_configured_returns_error_to_app(client):
    res = start(client, "v" * 50)
    params = {k: v[0] for k, v in parse_qs(urlsplit(res.headers["Location"]).query).items()}
    assert params["error"] == "not_configured" and params["state"] == "state-1234567890abcd"


def test_new_user_exchanges_code_then_completes_profile(gapp, google_says, db_url):
    c = gapp.test_client()
    verifier, params = login_via_google(c, google_says)
    assert params["state"] == "state-1234567890abcd" and params["code"]
    res = c.post("/api/v1/auth/google/exchange", json={"code": params["code"], "verifier": verifier})
    body = res.get_json()
    assert res.status_code == 200 and "token" not in body
    assert body["email"] == "fermer.dala@gmail.com" and body["suggested_username"]
    bad = c.post("/api/v1/auth/google/complete", json={"pending_token": body["pending_token"], "username": "x"})
    assert bad.status_code == 422 and "username" in bad.get_json()["errors"]
    done = c.post("/api/v1/auth/google/complete", json={
        "pending_token": body["pending_token"], "username": "erlan_dala", "full_name": "Ерлан",
        "region": "akmola", "farm_type": "farm"})
    assert done.status_code == 201 and done.get_json()["user"]["login_methods"] == ["google"]
    token = done.get_json()["token"]
    assert c.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    with psycopg.connect(db_url) as conn:
        pw, sub, verified = conn.execute("SELECT password_hash, google_sub, email_verified FROM users").fetchone()
    assert pw is None and sub == GOOGLE_USER["sub"] and verified


def test_returning_user_gets_token_directly(gapp, google_says):
    c = gapp.test_client()
    v, p = login_via_google(c, google_says)
    pend = c.post("/api/v1/auth/google/exchange", json={"code": p["code"], "verifier": v}).get_json()
    c.post("/api/v1/auth/google/complete", json={"pending_token": pend["pending_token"], "username": "erlan_dala",
                                                 "region": "akmola", "farm_type": "farm"})
    v2, p2 = login_via_google(c, google_says)
    res = c.post("/api/v1/auth/google/exchange", json={"code": p2["code"], "verifier": v2})
    assert res.status_code == 200 and res.get_json()["token"] and res.get_json()["user"]["username"] == "erlan_dala"


def test_code_needs_right_verifier_and_works_once(gapp, google_says):
    c = gapp.test_client()
    verifier, params = login_via_google(c, google_says)
    wrong = c.post("/api/v1/auth/google/exchange", json={"code": params["code"], "verifier": "x" * 50})
    assert wrong.status_code == 400  # кодты ұстап алған басқа бағдарлама токен ала алмайды
    ok = c.post("/api/v1/auth/google/exchange", json={"code": params["code"], "verifier": verifier})
    assert ok.status_code == 200
    again = c.post("/api/v1/auth/google/exchange", json={"code": params["code"], "verifier": verifier})
    assert again.status_code == 410
    forged = c.post("/api/v1/auth/google/exchange", json={"code": params["code"][:-4] + "AAAA", "verifier": verifier})
    assert forged.status_code in (400, 410)


def test_failed_or_unverified_google_login_reports_error(gapp, google_says):
    c = gapp.test_client()
    google_says(error=True)
    start(c, "v" * 50)
    assert callback_params(c)["error"] == "failed"
    google_says({**GOOGLE_USER, "email_verified": False})
    start(c, "v" * 50)
    assert callback_params(c)["error"] == "unverified"


def test_existing_password_account_gets_linked(gapp, google_says, db_url):
    c = gapp.test_client()
    c.post("/api/v1/auth/register", json={"email": "fermer.dala@gmail.com", "username": "jasyl_dala",
                                           "password": "Dala2026soil", "password_confirm": "Dala2026soil",
                                           "region": "akmola", "farm_type": "farm"})
    verifier, params = login_via_google(c, google_says)
    res = c.post("/api/v1/auth/google/exchange", json={"code": params["code"], "verifier": verifier})
    assert res.status_code == 200 and res.get_json()["user"]["username"] == "jasyl_dala"
    with psycopg.connect(db_url) as conn:
        pw, sub = conn.execute("SELECT password_hash, google_sub FROM users").fetchone()
    # Email тіркелуде расталмаған — бөтен адам ашқан болуы мүмкін, сондықтан құпиясөз өшірілді.
    assert sub == GOOGLE_USER["sub"] and pw is None


def test_pending_token_cannot_be_forged(client):
    res = client.post("/api/v1/auth/google/complete", json={"pending_token": "forged", "username": "abcd"})
    assert res.status_code == 410


def test_link_closes_attackers_sessions_and_tokens(gapp, google_says):
    """Account pre-hijacking: бөтен адам email-ді тіркеп қойған — Google иесі кіргенде оның токендері жабылады."""
    attacker = gapp.test_client()
    attacker.post("/api/v1/auth/register", json={"email": "fermer.dala@gmail.com", "username": "jasyl_dala",
                                                  "password": "Dala2026soil", "password_confirm": "Dala2026soil",
                                                  "region": "akmola", "farm_type": "farm"})
    stolen = attacker.post("/api/v1/auth/login", json={"login": "jasyl_dala", "password": "Dala2026soil"})
    headers = {"Authorization": f"Bearer {stolen.get_json()['token']}"}
    assert attacker.get("/api/v1/me", headers=headers).status_code == 200
    owner = gapp.test_client()
    verifier, params = login_via_google(owner, google_says)
    assert owner.post("/api/v1/auth/google/exchange", json={"code": params["code"], "verifier": verifier}).status_code == 200
    assert attacker.get("/api/v1/me", headers=headers).status_code == 401
    assert attacker.post("/api/v1/auth/login", json={"login": "jasyl_dala", "password": "Dala2026soil"}).status_code == 401


def test_link_to_verified_account_keeps_password(gapp, google_says, db_url):
    c = gapp.test_client()
    c.post("/api/v1/auth/register", json={"email": "fermer.dala@gmail.com", "username": "jasyl_dala",
                                           "password": "Dala2026soil", "password_confirm": "Dala2026soil",
                                           "region": "akmola", "farm_type": "farm"})
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE users SET email_verified = TRUE")  # мысалы, хаттағы сілтеме арқылы растаған
    login_via_google(c, google_says)
    with psycopg.connect(db_url) as conn:
        pw, sub = conn.execute("SELECT password_hash, google_sub FROM users").fetchone()
    assert pw.startswith("$argon2id$") and sub == GOOGLE_USER["sub"]
