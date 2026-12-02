"""Экрандар нақты API-мен (Flask тест клиенті арқылы) құрылады: кіру, басқару тақтасы, төлем, ИИ."""

import pytest
import requests

from desktop.api import Api, ApiError

USER = {"email": "info@example.kz", "full_name": "«Жасыл Дала» ШҚ", "username": "jasyl_dala",
        "password": "Dala2026soil", "password_confirm": "Dala2026soil", "region": "akmola", "farm_type": "farm"}


class FlaskSession(requests.Session):
    """requests.Session-ның орнына: сұраныстарды Flask тест клиентіне бағыттайды (желі жоқ)."""

    def __init__(self, client):
        super().__init__()
        self.client = client

    def request(self, method, url, json=None, params=None, headers=None, timeout=None, **_kw):
        path = url.split("://", 1)[1].split("/", 1)[1]
        res = self.client.open("/" + path, method=method, json=json, query_string=params, headers=headers)
        out = requests.Response()
        out.status_code = res.status_code
        out._content = res.get_data()
        out.headers.update(dict(res.headers))
        return out


@pytest.fixture()
def api(client):
    return Api("http://testserver", session=FlaskSession(client))


@pytest.fixture()
def logged_in(api):
    api.token = api.register(USER)["token"]
    return api


def test_api_errors_carry_status_and_field_errors(api):
    with pytest.raises(ApiError) as e:
        api.login("nobody", "wrong")
    assert e.value.status == 401 and e.value.is_auth
    with pytest.raises(ApiError) as e:
        api.register({**USER, "email": "bad"})
    assert e.value.status == 422 and "email" in e.value.errors
    with pytest.raises(ValueError):
        api.pay({"card_number": "4242424242424242"})  # клиент өзі тоқтатады


def test_login_page_signs_in(qapp, session, api, sync_jobs, monkeypatch):
    from desktop.screens.auth import AuthWindow

    api.register(USER)
    monkeypatch.setattr(AuthWindow, "api", lambda self: api)
    win = AuthWindow(session, intro=False)
    page = win.pages["login"]
    results = []
    win.authenticated.connect(lambda res, remember: results.append((res, remember)))
    page.login.setText("jasyl_dala")
    page.password.setText("Wrong2026pass")
    page._submit()
    assert page.alert.isVisibleTo(win) and "Кіру сәтсіз" in page.alert.text.text() and not results
    page.password.setText(USER["password"])
    page._submit()
    assert results and results[0][0]["token"] and results[0][0]["user"]["username"] == "jasyl_dala"
    assert page.password.text() == ""  # құпиясөз өрісте қалмайды


def test_register_page_shows_server_field_errors(qapp, session, api, sync_jobs, monkeypatch):
    from desktop.screens.auth import AuthWindow

    monkeypatch.setattr(AuthWindow, "api", lambda self: api)
    win = AuthWindow(session, intro=False)
    win.meta = api.meta()
    win.go("register", animate=False)
    page = win.pages["register"]
    page.email.setText("not-an-email")
    page.username.setText("ab")
    page._submit()
    assert page.fields["email"].error.text() and page.fields["username"].error.text()
    assert page.region.count() == 18  # «Облыс» + 17 облыс


def test_password_meter_levels(qapp):
    from desktop.screens.auth import PasswordMeter

    m = PasswordMeter()
    m.update_for("")
    assert m.score == 0
    m.update_for("abc")
    assert m.score == 1
    m.update_for("Dala2026soil!")
    assert m.score == 4 and all(m.checks.values())


def test_dashboard_builds_every_view(qapp, session, logged_in, sync_jobs):
    from desktop.screens.dashboard import DashboardWindow

    data = logged_in.dashboard()
    win = DashboardWindow(session, logged_in, data)
    win.resize(1440, 900)
    for key in win.views:
        win.go(key)
        assert win.stack.currentWidget() is win.views[key]
    assert win.sidebar.links["parcels"].badge.text() == "0"
    titles = [it[1] for it in win.palette.items]
    assert "Төлем және жазылым" in titles and "NDVI картасы" in titles


def test_role_controls_follow_the_session(qapp, session, logged_in, db_url, sync_jobs, monkeypatch):
    import psycopg

    from desktop.screens import views_admin
    from desktop.screens.dashboard import DashboardWindow

    monkeypatch.setattr(views_admin, "run_async", sync_jobs)
    win = DashboardWindow(session, logged_in, logged_in.dashboard())
    assert session.current_user["role"] == "user"
    assert win.sidebar.user_role.text() == "User" and win.sidebar.links["admin"].isHidden()
    messages = []
    monkeypatch.setattr(win, "toast", lambda message, kind: messages.append((message, kind)))
    win.go("admin")
    assert win.current == "overview" and messages[-1][1] == "err"

    with psycopg.connect(db_url) as conn:
        conn.execute("UPDATE users SET role = 'admin' WHERE username = %s", (USER["username"],))
    win.reload()
    assert session.current_user["role"] == "admin" and win.sidebar.user_role.text() == "Admin"
    assert not win.sidebar.links["admin"].isHidden()
    win.go("admin")
    assert win.current == "admin" and win.views["admin"].tabs.widget(0).table.rowCount() == 1
    with psycopg.connect(db_url) as conn:
        conn.execute("UPDATE users SET role = 'user' WHERE username = %s", (USER["username"],))
    win.reload()
    assert win.current == "overview" and win.sidebar.links["admin"].isHidden()
    logged_in.logout()
    session.sign_out()
    assert session.token is None and session.current_user is None


def test_add_and_delete_parcel_through_dialog(qapp, session, logged_in, sync_jobs):
    from desktop.screens.dashboard import DashboardWindow

    win = DashboardWindow(session, logged_in, logged_in.dashboard())
    dlg = win.parcel_overlay
    dlg.open()
    dlg.name.setText("Солтүстік")
    dlg.area.setText("100")
    assert "т CO₂e/жыл · фермерге $765" in dlg.estimate.text()
    dlg._submit()
    assert dlg.fields["crop"].error.text()  # дақыл таңдалмаған — сервер қатесі өрісте
    dlg.crop.setCurrentIndex(1)
    dlg.practice.setCurrentIndex(1)
    dlg._submit()
    parcels = win.data["data"]["parcels"]
    assert len(parcels) == 1 and win.current == "parcels"
    assert f"{parcels[0]['tonnes']:.1f}".replace(".", ",") in dlg.estimate.text()  # бағалау = сервер есебі
    win.delete_parcel(win.data["data"]["parcels"][0])
    assert win.data["data"]["parcels"] == []


def test_checkout_validates_card_and_pays_without_sending_number(qapp, session, logged_in, sync_jobs, monkeypatch):
    from desktop.screens.checkout import CheckoutOverlay
    from desktop.screens.dashboard import DashboardWindow

    sent = []
    original = logged_in.pay
    monkeypatch.setattr(logged_in, "pay", lambda payload: (sent.append(payload), original(payload))[1])
    win = DashboardWindow(session, logged_in, logged_in.dashboard())
    co = CheckoutOverlay(win, logged_in, session, payer="«Жасыл Дала» ШҚ", email=USER["email"])
    co.open()
    assert co.quote["total"] == 4990 and not co.pay_btn.isEnabled()
    co.holder.setText("Aigerim Seitova")
    co.number.setText("4242 4242 4242 4242")
    co._on_number(co.number.text())
    co.expiry.setText("12/29")
    co._on_expiry(co.expiry.text())
    co.cvv.setText("123")
    co._on_cvv("123")
    assert co.pay_btn.isEnabled()
    monkeypatch.setattr("desktop.screens.checkout.QTimer.singleShot", lambda _ms, fn: fn())
    co._pay()
    assert sent and set(sent[0]) == {"card_brand", "card_last4", "holder", "period", "promo", "expected_total",
                                     "email_receipt"}
    assert "Төлем қабылданды" in co.status_title.text()
    assert co.number.text() == "" and co.cvv.text() == ""  # карта деректері жадта қалмайды


def test_locked_checkout_cannot_be_dismissed(qapp, session, logged_in):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QWidget

    from desktop.screens.checkout import CheckoutOverlay

    host = QWidget()
    host.resize(1300, 900)
    co = CheckoutOverlay(host, logged_in, session, locked=True)
    host.show()
    co.place()
    co.show()
    co.keyPressEvent(QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert co.isVisible() and not co.closable


def test_assistant_renders_reply_and_tools(qapp, session, logged_in, sync_jobs, monkeypatch):
    from desktop.screens.dashboard import DashboardWindow

    win = DashboardWindow(session, logged_in, logged_in.dashboard())
    monkeypatch.setattr(logged_in, "assistant", lambda messages: {"reply": "**3** алқап", "tools": ["list_parcels"]})
    win.open_assistant()
    panel = win.assistant
    panel.ask("Алқаптарым қанша?")
    assert [m["role"] for m in panel.history] == ["user", "assistant"]
    assert not panel.busy and panel.send_btn.isEnabled()
