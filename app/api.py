"""Мобильді қосымшаға арналған JSON API (/api/v1).

Кіру: `Authorization: Bearer <токен>`. Токен 30 күн жарамды, базада тек SHA-256 хеші сақталады.
Құпиясөз қалпына келтірілсе (users.session_epoch өседі) барлық токендер жарамсыз болады.
Cookie қолданылмайды, сондықтан CSRF токені қажет емес — браузер Bearer тақырыбын өзі жібермейді.
Тексеру ережелері мен қате мәтіндері сайттағымен бірдей (validators.py).
"""

from __future__ import annotations

import hashlib
import secrets
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, request

from .assistant import AssistantError, chat
from .auth import (
    forgot_wait,
    login_failed,
    login_succeeded,
    login_wait,
    register_done,
    register_wait,
    request_password_reset,
)
from .billing import BillingError, billing_context, pay, quote, subscription_status
from .db import (
    DuplicateUserError,
    create_api_token,
    delete_api_token,
    delete_parcel,
    find_api_token_user,
    find_taken_fields,
    find_user_by_login,
    get_db,
    get_user,
    insert_google_user,
    insert_parcel,
    insert_user,
    list_all_parcels,
    list_parcels,
    list_users,
    update_password_hash,
    update_user_role,
)
from .google_auth import GoogleCodeError, pending_token, read_code, read_pending
from .main import _parcel_json, csv_response, dashboard_context
from .security import hash_password, needs_rehash, verify_dummy, verify_password, wait_message
from .validators import (
    CROPS,
    FARM_TYPES,
    MESSAGES,
    PRACTICES,
    REGIONS,
    label_for,
    suggest_username,
    validate_google_profile,
    validate_login,
    validate_parcel,
    validate_registration,
    validate_reset_request,
)

bp = Blueprint("api", __name__, url_prefix="/api/v1")

TOKEN_DAYS = 30
ADMIN_REQUIRED = "Бұл әрекетке рұқсатыңыз жоқ."


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _form() -> dict[str, str]:
    """JSON денесін валидаторлар күтетін «форма» түріне келтіреді (true → "on", сандар → мәтін)."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return {}
    out: dict[str, str] = {}
    for key, value in payload.items():
        if isinstance(value, bool):
            out[key] = "on" if value else ""
        elif value is None:
            out[key] = ""
        else:
            out[key] = str(value)
    return out


def _error(message: str, status: int, **extra):
    return jsonify(ok=False, error=message, **extra), status


def _too_many(seconds: int):
    resp = jsonify(ok=False, error=wait_message(seconds), retry_after=seconds)
    resp.headers["Retry-After"] = str(seconds)
    return resp, 429


def _bearer() -> str | None:
    header = request.headers.get("Authorization", "")
    if header.startswith("Bearer "):
        token = header[7:].strip()
        if 20 <= len(token) <= 128:
            return token
    return None


def token_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        token = _bearer()
        user = find_api_token_user(get_db(), _hash(token)) if token else None
        if user is None:
            return _error("Кіру мерзімі өтті. Қайта кіріңіз.", 401)
        g.api_user = user
        g.api_token = token
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.api_user["role"] != "admin":
            return _error(ADMIN_REQUIRED, 403)
        return view(*args, **kwargs)

    return wrapped


def access_required(view):
    """Тегін кезең біткен және төлемеген болса — 402 (мобильді қосымша төлем экранын ашады)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        status = subscription_status(g.api_user)
        if status["state"] == "expired":
            return _error("Тегін кезең аяқталды. Жалғастыру үшін жазылымды төлеңіз.", 402, subscription=status)
        return view(*args, **kwargs)

    return wrapped


def _user_json(user: dict) -> dict:
    name = user["full_name"] or user["username"]
    methods = []
    if user["password_hash"]:
        methods.append("password")
    if user["google_sub"]:
        methods.append("google")
    return {
        "id": user["id"],
        "username": user["username"],
        "email": user["email"],
        "full_name": user["full_name"],
        "display_name": name,
        "role": user["role"],
        "region": user["region"],
        "region_label": label_for(REGIONS, user["region"]),
        "farm_type": user["farm_type"],
        "farm_type_label": label_for(FARM_TYPES, user["farm_type"]),
        "login_methods": methods,
        "created_at": user["created_at"].date().isoformat(),
    }


def _issue_token(user: dict) -> str:
    token = secrets.token_urlsafe(32)
    device = (request.headers.get("User-Agent") or "")[:80]
    create_api_token(get_db(), user, _hash(token), TOKEN_DAYS, device)
    return token


# ---------- Кіру / тіркелу ----------

@bp.post("/auth/login")
def login():
    data, errors = validate_login(_form())
    if errors:
        return _error("Өрістерді толтырыңыз", 422, errors=errors)
    wait = login_wait(data["login"])
    if wait:
        return _too_many(wait)
    conn = get_db()
    user = find_user_by_login(conn, data["login"])
    if user is None:
        verify_dummy(data["password"])  # жауап уақыты бойынша айырмашылық болмасын
        ok = False
    else:
        ok = verify_password(user["password_hash"], data["password"])
    if not ok:
        login_failed(data["login"])
        return _error(MESSAGES["invalid_credentials"], 401)  # OWASP: бірдей жауап
    login_succeeded(data["login"])
    if needs_rehash(user["password_hash"]):
        update_password_hash(conn, user["id"], hash_password(data["password"]))
    return jsonify(ok=True, token=_issue_token(user), user=_user_json(user))


@bp.post("/auth/register")
def register():
    wait = register_wait()
    if wait:
        return _too_many(wait)
    data, errors = validate_registration(_form())
    conn = get_db()
    if not errors:
        for field in find_taken_fields(conn, data["email"], data["username"]):
            errors[field] = MESSAGES[f"{field}_taken"]
    if not errors:
        try:
            insert_user(
                conn,
                email=data["email"],
                username=data["username"],
                full_name=data["full_name"],
                password_hash=hash_password(data["password"]),
                region=data["region"],
                farm_type=data["farm_type"],
                newsletter=data["newsletter"],
            )
        except DuplicateUserError as exc:
            for field in exc.fields:
                errors[field] = MESSAGES[f"{field}_taken"]
    if errors:
        return _error("Белгіленген өрістерді тексеріңіз", 422, errors=errors)
    register_done()
    user = find_user_by_login(conn, data["username"])
    return jsonify(ok=True, token=_issue_token(user), user=_user_json(user)), 201


@bp.post("/auth/forgot")
def forgot():
    email, error = validate_reset_request(_form())
    if error:
        return _error(error, 422, errors={"email": error})
    wait = forgot_wait()
    if wait:
        return _too_many(wait)
    request_password_reset(email)
    # Email тіркелген бе, жоқ па — жауап бірдей.
    return jsonify(ok=True, message="Егер бұл email тіркелген болса, оған сілтеме жіберілді."), 202


@bp.post("/auth/google/exchange")
def google_exchange():
    """Жұмыс үстелі қосымшасы: Google-дан келген бір реттік кодты (+ PKCE verifier) токенге айырбастау."""
    p = request.get_json(silent=True) or {}
    try:
        data = read_code(str(p.get("code", "")), str(p.get("verifier", "")))
    except GoogleCodeError as e:
        return _error(e.message, e.status)
    if "uid" in data:
        user = get_user(get_db(), int(data["uid"]))
        if user is None:
            return _error("Аккаунт табылмады", 404)
        return jsonify(ok=True, token=_issue_token(user), user=_user_json(user))
    pend = data.get("pending") or {}
    return jsonify(ok=True, pending_token=pending_token(pend), email=pend.get("email", ""),
                   name=pend.get("name", ""), suggested_username=suggest_username(pend.get("email", "")))


@bp.post("/auth/google/complete")
def google_complete():
    """Google арқылы бірінші рет кірген адам: логин, облыс, шаруашылық түрі → аккаунт + токен."""
    form = _form()
    try:
        pend = read_pending(form.get("pending_token", ""))
    except GoogleCodeError as e:
        return _error(e.message, e.status)
    data, errors = validate_google_profile(form)
    conn = get_db()
    if not errors and "username" in find_taken_fields(conn, pend["email"], data["username"]):
        errors["username"] = MESSAGES["username_taken"]
    if errors:
        return _error("Белгіленген өрістерді тексеріңіз", 422, errors=errors)
    try:
        user_id = insert_google_user(conn, email=pend["email"], username=data["username"],
                                     full_name=data["full_name"], google_sub=pend["sub"], region=data["region"],
                                     farm_type=data["farm_type"], newsletter=data["newsletter"])
    except DuplicateUserError as exc:
        if "username" in exc.fields:
            return _error("Белгіленген өрістерді тексеріңіз", 422, errors={"username": MESSAGES["username_taken"]})
        return _error("Бұл Google аккаунты немесе email бұрыннан тіркелген. Қайта кіріңіз.", 409)
    user = get_user(conn, user_id)
    return jsonify(ok=True, token=_issue_token(user), user=_user_json(user)), 201


@bp.post("/auth/logout")
@token_required
def logout():
    delete_api_token(get_db(), _hash(g.api_token))
    return "", 204


@bp.get("/meta")
def meta():
    """Тіркелу формасына керек тізімдер (кірмей-ақ)."""
    return jsonify(
        regions=[{"key": k, "label": v} for k, v in REGIONS],
        farm_types=[{"key": k, "label": v} for k, v in FARM_TYPES],
        crops=[{"key": k, "label": v} for k, v in CROPS],
        practices=[{"key": k, "label": v} for k, v in PRACTICES],
    )


# ---------- Деректер ----------

@bp.get("/me")
@token_required
def me():
    return jsonify(ok=True, user=_user_json(g.api_user), subscription=subscription_status(g.api_user))


@bp.get("/admin/users")
@token_required
@admin_required
def admin_users():
    return jsonify(ok=True, users=list_users(get_db()))


@bp.patch("/admin/users/<int:user_id>/role")
@token_required
@admin_required
def admin_change_role(user_id: int):
    role = _form().get("role")
    if role not in ("admin", "user"):
        return _error("Admin немесе User рөлін таңдаңыз.", 422)
    admin_id = g.api_user["id"]
    if user_id == admin_id:
        return _error("Рөліңізді басқа Admin өзгерте алады.", 403)
    try:
        user = update_user_role(get_db(), admin_id, user_id, role)
    except PermissionError:
        return _error(ADMIN_REQUIRED, 403)
    if user is None:
        return _error("Пайдаланушы табылмады.", 404)
    return jsonify(ok=True, user=user)


@bp.get("/admin/parcels")
@token_required
@admin_required
def admin_parcels():
    rows = list_all_parcels(get_db())
    return jsonify(ok=True, parcels=[
        {**_parcel_json(row), "owner_name": row["owner_name"], "owner_username": row["owner_username"]}
        for row in rows
    ])


@bp.get("/dashboard")
@token_required
@access_required
def dashboard():
    ctx = dashboard_context(g.api_user)
    return jsonify(
        ok=True,
        user=_user_json(g.api_user),
        greeting=ctx["greeting"],
        today_label=ctx["today_label"],
        month_label=ctx["month_label"],
        initials=ctx["initials"],
        numbers=ctx["n"],
        inbox=ctx["inbox"],
        notifs=ctx["notifs"],
        activity=ctx["activity"],
        crops=[{"key": k, "label": v} for k, v in CROPS],
        practices=[{"key": k, "label": v} for k, v in PRACTICES],
        data=ctx["data"],
        assistant=bool(current_app.config.get("GEMINI_API_KEY")),
        subscription=subscription_status(g.api_user),
    )


@bp.get("/parcels")
@token_required
@access_required
def parcels():
    rows = list_parcels(get_db(), g.api_user["id"])
    return jsonify(ok=True, parcels=[_parcel_json(r) for r in rows])


@bp.post("/parcels")
@token_required
@access_required
def add_parcel():
    parcel, errors = validate_parcel(_form())
    if errors:
        return _error("Белгіленген өрістерді тексеріңіз", 422, errors=errors)
    row = insert_parcel(get_db(), g.api_user["id"], parcel)
    return jsonify(ok=True, parcel=_parcel_json(row)), 201


@bp.delete("/parcels/<int:parcel_id>")
@token_required
@access_required
def remove_parcel(parcel_id: int):
    if not delete_parcel(get_db(), g.api_user["id"], parcel_id):
        return _error("Алқап табылмады", 404)
    return jsonify(ok=True)


@bp.post("/assistant")
@token_required
@access_required
def assistant():
    """ИИ көмекші. Денесі: {"messages": [{"role": "user"|"assistant", "text": "..."}]}."""
    payload = request.get_json(silent=True)
    history = payload.get("messages") if isinstance(payload, dict) else None
    try:
        return jsonify(ok=True, **chat(g.api_user, history))
    except AssistantError as e:
        return _error(e.message, e.status)


@bp.get("/billing")
@token_required
def billing():
    """Баға, жазылым күйі (тегін кезең / белсенді / аяқталды), төлем тарихы (демо)."""
    return jsonify(ok=True, **billing_context(g.api_user))


@bp.post("/billing/quote")
@token_required
def billing_quote():
    p = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=True, quote=quote(str(p.get("period", "")), p.get("promo")))
    except BillingError as e:
        return _error(e.message, e.status, errors=e.errors)


@bp.post("/billing/pay")
@token_required
def billing_pay():
    """Демо төлем. Денесінде карта нөмірі/CVV болмауы тиіс — тек card_brand және card_last4."""
    p = request.get_json(silent=True)
    if not isinstance(p, dict):
        return _error("JSON керек", 400)
    if p.get("card_number") or p.get("cvv"):
        return _error("Карта нөмірі серверге жіберілмеуі тиіс", 400)
    try:
        return jsonify(ok=True, receipt=pay(g.api_user, p), billing=billing_context(g.api_user)), 201
    except BillingError as e:
        return _error(e.message, e.status, errors=e.errors)


@bp.get("/report.csv")
@token_required
@access_required
def report():
    return csv_response(g.api_user)
