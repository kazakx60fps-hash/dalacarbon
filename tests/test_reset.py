"""Құпиясөзді қалпына келтіру: API арқылы хат сұрау, бір реттік сілтеме (браузердегі жалғыз бет),
мерзімі, барлық токенді жабу."""

import re

import psycopg
import pytest

import app.auth as auth_module
from app.validators import MESSAGES

USER = {"email": "info@example.kz", "full_name": "«Жасыл Дала» ШҚ", "username": "jasyl_dala",
        "password": "Dala2026soil", "password_confirm": "Dala2026soil", "region": "akmola", "farm_type": "farm"}
NEW_PW = "Steppe2027Carbon"


def csrf(client, path):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


@pytest.fixture()
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(auth_module, "send_mail", lambda to, subject, text: sent.append((to, subject, text)))
    return sent


@pytest.fixture()
def user(client):
    assert client.post("/api/v1/auth/register", json=USER).status_code == 201
    return USER


def ask_reset(client, email):
    return client.post("/api/v1/auth/forgot", json={"email": email})


def reset_path(outbox):
    return re.search(r"http://localhost(/reset/\S+)", outbox[-1][2]).group(1)


def set_password(client, path, password, confirm=None):
    return client.post(path, data={"csrf_token": csrf(client, path), "password": password,
                                   "password_confirm": confirm if confirm is not None else password})


def api_login(client, password):
    return client.post("/api/v1/auth/login", json={"login": USER["username"], "password": password})


def test_full_reset_flow(client, user, outbox):
    res = ask_reset(client, USER["email"])
    assert res.status_code == 202 and "сілтеме жіберілді" in res.get_json()["message"]
    assert outbox and outbox[-1][0] == USER["email"]
    path = reset_path(outbox)
    page = client.get(path)
    assert page.status_code == 200 and "@jasyl_dala" in page.get_data(as_text=True)
    assert page.headers["Referrer-Policy"] == "no-referrer" and page.headers["Cache-Control"] == "no-store"
    done = set_password(client, path, NEW_PW)
    assert done.status_code == 200 and "Құпиясөз жаңартылды" in done.get_data(as_text=True)
    assert api_login(client, USER["password"]).status_code == 401
    assert api_login(client, NEW_PW).status_code == 200


def test_unknown_email_gets_same_answer_and_no_mail(client, user, outbox):
    known = ask_reset(client, USER["email"]).get_json()
    unknown = ask_reset(client, "nobody@example.kz").get_json()
    assert known == unknown
    assert len(outbox) == 1


def test_link_is_single_use(client, user, outbox):
    ask_reset(client, USER["email"])
    path = reset_path(outbox)
    set_password(client, path, NEW_PW)
    again = client.get(path)
    assert again.status_code == 410 and "жарамсыз" in again.get_data(as_text=True)


def test_expired_link_is_refused(client, user, outbox, db_url):
    ask_reset(client, USER["email"])
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("UPDATE password_resets SET expires_at = NOW() - interval '1 minute'")
    assert client.get(reset_path(outbox)).status_code == 410


def test_garbage_token_is_refused(client):
    assert client.get("/reset/short").status_code == 410
    assert client.get("/reset/" + "x" * 40).status_code == 410


def test_token_stored_only_as_hash(client, user, outbox, db_url):
    ask_reset(client, USER["email"])
    token = reset_path(outbox).rsplit("/", 1)[1]
    with psycopg.connect(db_url) as conn:
        stored = conn.execute("SELECT token_hash FROM password_resets").fetchone()[0]
    assert token not in stored and len(stored) == 64


def test_throttle_one_mail_per_minute(client, user, outbox):
    ask_reset(client, USER["email"])
    ask_reset(client, USER["email"])
    assert len(outbox) == 1


def test_new_password_is_validated(client, user, outbox):
    ask_reset(client, USER["email"])
    path = reset_path(outbox)
    res = set_password(client, path, "short")
    assert res.status_code == 422 and MESSAGES["password_short"] in res.get_data(as_text=True)
    res = set_password(client, path, NEW_PW, "Other2027Carbon")
    assert res.status_code == 422 and MESSAGES["confirm_mismatch"] in res.get_data(as_text=True)


def test_reset_form_needs_csrf(client, user, outbox):
    ask_reset(client, USER["email"])
    res = client.post(reset_path(outbox), data={"password": NEW_PW, "password_confirm": NEW_PW})
    assert res.status_code == 400


def test_forgot_validates_email(client):
    res = ask_reset(client, "not-an-email")
    assert res.status_code == 422 and res.get_json()["errors"]["email"]


def test_reset_revokes_all_app_tokens(client, user, outbox):
    token = api_login(client, USER["password"]).get_json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/me", headers=headers).status_code == 200
    ask_reset(client, USER["email"])
    set_password(client, reset_path(outbox), NEW_PW)
    assert client.get("/api/v1/me", headers=headers).status_code == 401


def test_mail_link_uses_app_base_url(app, client, user, outbox):
    app.config["APP_BASE_URL"] = "https://dalacarbon.example"
    client.post("/api/v1/auth/forgot", json={"email": USER["email"]}, headers={"Host": "evil.example"})
    assert outbox, "хат жіберілуі тиіс еді"
    assert "https://dalacarbon.example/reset/" in outbox[-1][2] and "evil.example" not in outbox[-1][2]


def test_dev_mail_survives_cp1251_console(app, monkeypatch):
    """Windows терминалы cp1251 болса да, хат мәтінін шығару сервер қатесіне (500) әкелмейді."""
    import io
    import sys

    from app.mailer import send_mail

    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1251"))
    with app.app_context():
        send_mail("info@example.kz", "Құпиясөз ә ү ұ", "Сілтеме: http://localhost/reset/abc123")
    sys.stdout.flush()
    out = raw.getvalue().decode("cp1251")
    assert "LINK: http://localhost/reset/abc123" in out
