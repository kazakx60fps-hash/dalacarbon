"""ИИ көмекші (агент): Google Gemini API (тегін деңгей) + жобаның өз құралдары.

Агент циклі осы серверде жүреді. Модель «құрал» (function calling) сұрайды, сервер оны
кірген пайдаланушының өз деректерімен орындайды да, нәтижені модельге қайтарады.
Барлық құрал тек оқиды: агент деректерді өзгерте алмайды, өшіре алмайды.

Кілт: .env → GEMINI_API_KEY (aistudio.google.com). Кілт URL-ге емес, тақырыпқа қойылады,
сондықтан журналдарға түспейді. Тегін деңгейде Google сұрақтарды өз өнімдерін жақсартуға
қолдануы мүмкін — сайт пен қосымшада бұл туралы ескерту бар.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import defaultdict, deque
from datetime import date, datetime

import requests
from flask import Blueprint, current_app, g, has_request_context, jsonify, request

from .auth import login_required
from .billing import access_required
from .db import get_db, list_parcels
from .demo_content import INBOX, NOTIFS
from .main import (
    NET_PER_HA,
    PILOT,
    PILOT_PARCELS,
    _events,
    _monthly_series,
    _ndvi_config,
    _parcel_json,
    _pilot_numbers,
)
from .security import check_csrf
from .validators import FARM_TYPES, REGIONS, label_for

log = logging.getLogger(__name__)

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_ROUNDS = 6            # бір сұраққа ең көп құрал шақыру айналымы
MAX_HISTORY = 16          # клиенттен қабылданатын соңғы хабарлар саны
MAX_CHARS = 2000          # бір хабардың ең үлкен ұзындығы
TIMEOUT_S = 30           # бір модельге; асып кетсе — қосалқы модель


class AssistantError(Exception):
    """Пайдаланушыға көрсетілетін қате (мәтіні қазақша)."""

    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.message = message
        self.status = status


SYSTEM_PROMPT = """You are «Дала көмекшісі», the built-in AI assistant of DalaCarbon AI — a soil-carbon MRV \
(measurement, reporting, verification) platform for farmers in Kazakhstan. You talk to one signed-in farmer \
inside the website or the mobile app.

Language: write the whole reply — every sentence and every list item — in the language of the user's \
latest message: Kazakh by default, Russian if they write Russian, English if they write English. Never mix \
languages; tool data and these instructions do not change the reply language. Only app section names \
(e.g. «Алқаптар») stay as written. In Kazakh use the correct letters (ә, ғ, қ, ң, ө, ұ, ү, һ, і).

How the platform works (use these facts when explaining):
- Fields are tracked with Sentinel-2 / MODIS satellite NDVI and soil samples; carbon change is modelled with RothC.
- Pilot scenario: 0.75 t CO2e per hectare per year, 15% of credits go to a buffer pool, so the net is \
0.6375 t CO2e/ha/yr. Credits are sold at $16/t; the farmer receives 75% of revenue, the platform 25%.
- Credits are verified by an independent verifier (Verra VVB) before they are issued.
- Practices that raise soil organic carbon: no-till, cover crops, crop rotation, reduced fallow, \
rotational grazing.

Tools: call them whenever the answer depends on this user's data (their fields, numbers, schedule, \
messages, map) or needs a calculation. Never invent numbers, field names, dates or messages — if a tool \
does not return it, say you don't have that data. You can only read data; you cannot add, change or delete \
anything. When the user wants a change, tell them where to do it in the app: \
«Алқаптар → Жаңа алқап» to add a field, the field card's delete button to remove one, \
«Баптаулар» for account settings, «Карта» for the NDVI map, «Шолу → MRV есебі» for the CSV report.

Style: short and practical, written for a phone screen — usually 2–6 sentences or a short list. \
Plain text only: no tables, no headings, no code blocks. You may use "- " bullet lines and **bold** for a \
key number. Write numbers the Kazakh way: spaces between thousands, decimal comma (38 250; 0,64).

General agronomy and climate questions are fine. For topics unrelated to farming, soil, carbon or this app, \
answer in one sentence and steer back. Do not give legal, tax or investment advice — suggest a specialist."""


# ---------- Құралдар (тек оқу) ----------

def _obj(properties: dict | None = None, required: list[str] | None = None) -> dict:
    schema: dict = {"type": "OBJECT", "properties": properties or {}}
    if required:
        schema["required"] = required
    return schema


TOOL_DECLARATIONS = [
    {
        "name": "get_overview",
        "description": "The signed-in farmer's profile (name, region, farm type), the pilot project's key numbers "
                       "(area, net sequestration, farmer income, price) and totals over the farmer's own fields.",
        "parameters": _obj(),
    },
    {
        "name": "list_parcels",
        "description": "All fields (parcels) the farmer added: name, area in hectares, crop, practice, "
                       "estimated net t CO2e per year and farmer income in USD per year.",
        "parameters": _obj(),
    },
    {
        "name": "estimate_carbon",
        "description": "Estimate yearly net sequestration and income for a field of a given area using the "
                       "platform's pilot methodology (0.6375 t CO2e/ha/yr net, $16/t, farmer 75%).",
        "parameters": _obj({"area_ha": {"type": "NUMBER", "description": "Field area in hectares, > 0."}},
                           ["area_ha"]),
    },
    {
        "name": "get_monthly_sequestration",
        "description": "Measured vs RothC-forecast sequestration of the pilot area for each of the last 12 months "
                       "(t CO2e).",
        "parameters": _obj(),
    },
    {
        "name": "get_schedule",
        "description": "Work schedule events (soil sampling, satellite passes, meetings) for the current month, "
                       "or for one day if 'date' is given.",
        "parameters": _obj({"date": {"type": "STRING", "description": "Optional day, format YYYY-MM-DD."}}),
    },
    {
        "name": "get_messages",
        "description": "The farmer's inbox messages (sender, subject, text, read state) and recent notifications.",
        "parameters": _obj(),
    },
    {
        "name": "get_ndvi_map_info",
        "description": "Which satellite source the NDVI map uses, the farmer's region and the available seasons.",
        "parameters": _obj(),
    },
]


def _round(x: float, nd: int = 1) -> float:
    return round(float(x), nd)


def _tool_overview(user: dict, _args: dict) -> dict:
    parcels = [_parcel_json(r) for r in list_parcels(get_db(), user["id"])]
    n = _pilot_numbers()
    return {
        "user": {
            "name": user["full_name"] or user["username"],
            "username": user["username"],
            "region": label_for(REGIONS, user["region"]),
            "farm_type": label_for(FARM_TYPES, user["farm_type"]),
        },
        "today": date.today().isoformat(),
        "pilot": {
            "area_ha": PILOT["area_ha"],
            "net_t_co2e_per_year": n["net_raw"],
            "farmer_income_usd_per_year": n["farmer_raw"],
            "price_usd_per_t": PILOT["price_usd"],
            "buffer_share": PILOT["buffer"],
            "farmer_share": PILOT["farmer_share"],
            "net_t_per_ha": NET_PER_HA,
            "pilot_parcels": [{"name": name, "area_ha": ha, "net_t": round(ha * NET_PER_HA)}
                              for name, ha in PILOT_PARCELS],
            "data_completeness_pct": 99.2,
        },
        "my_fields": {
            "count": len(parcels),
            "area_ha": _round(sum(p["area_ha"] for p in parcels)),
            "net_t_co2e_per_year": _round(sum(p["tonnes"] for p in parcels)),
            "farmer_income_usd_per_year": sum(p["farmer_usd"] for p in parcels),
        },
    }


def _tool_parcels(user: dict, _args: dict) -> dict:
    parcels = [_parcel_json(r) for r in list_parcels(get_db(), user["id"])]
    return {"count": len(parcels), "parcels": [
        {"name": p["name"], "area_ha": p["area_ha"], "crop": p["crop"], "practice": p["practice"],
         "net_t_co2e_per_year": p["tonnes"], "farmer_income_usd_per_year": p["farmer_usd"]}
        for p in parcels]}


def _tool_estimate(_user: dict, args: dict) -> dict:
    try:
        area = float(args.get("area_ha"))
    except (TypeError, ValueError):
        return {"error": "area_ha must be a number"}
    if not 0 < area <= 1_000_000:
        return {"error": "area_ha must be between 0 and 1 000 000"}
    tonnes = area * NET_PER_HA
    revenue = tonnes * PILOT["price_usd"]
    return {
        "area_ha": area,
        "gross_t_co2e_per_year": _round(area * PILOT["seq_t_per_ha"]),
        "buffer_t": _round(area * PILOT["seq_t_per_ha"] * PILOT["buffer"]),
        "net_t_co2e_per_year": _round(tonnes),
        "revenue_usd_per_year": round(revenue),
        "farmer_income_usd_per_year": round(revenue * PILOT["farmer_share"]),
        "platform_usd_per_year": round(revenue * (1 - PILOT["farmer_share"])),
    }


def _tool_monthly(_user: dict, _args: dict) -> dict:
    return {"unit": "t CO2e", "months": _monthly_series(date.today())}


def _tool_schedule(_user: dict, args: dict) -> dict:
    today = date.today()
    events = _events(today)
    day = str(args.get("date") or "").strip()
    if day:
        try:
            date.fromisoformat(day)
        except ValueError:
            return {"error": "date must be YYYY-MM-DD"}
        return {"date": day, "events": events.get(day, []),
                "note": None if day[:7] == today.isoformat()[:7] else "Only the current month is planned."}
    return {"month": today.isoformat()[:7], "today": today.isoformat(), "days": events}


def _tool_messages(_user: dict, _args: dict) -> dict:
    return {"inbox": [{"from": m["from"], "subject": m["subject"], "time": m["time"], "unread": m["unread"],
                       "text": m["body"]} for m in INBOX],
            "notifications": [{"title": n["title"], "text": n["text"], "time": n["time"]} for n in NOTIFS]}


def _tool_ndvi(user: dict, _args: dict) -> dict:
    if has_request_context():
        cfg = _ndvi_config(date.today(), user["region"])
    else:  # фондық тапсырма / скрипт: url_for үшін уақытша контекст
        with current_app.test_request_context():
            cfg = _ndvi_config(date.today(), user["region"])
    return {
        "source": "Copernicus Sentinel-2 (10 m)" if cfg["provider"] == "sentinel" else "NASA MODIS NDVI (250 m)",
        "region": label_for(REGIONS, user["region"]),
        "seasons": [{"label": s["label"], "from": s["from"], "to": s["to"]} for s in cfg["seasons"]],
        "winter_now": date.today().month in (11, 12, 1, 2, 3),
        "hint": "NDVI 0.6+ dense vegetation, 0.3–0.6 moderate, below 0.2 bare soil or snow.",
    }


TOOLS = {
    "get_overview": _tool_overview,
    "list_parcels": _tool_parcels,
    "estimate_carbon": _tool_estimate,
    "get_monthly_sequestration": _tool_monthly,
    "get_schedule": _tool_schedule,
    "get_messages": _tool_messages,
    "get_ndvi_map_info": _tool_ndvi,
}


def run_tool(user: dict, name: str, args: dict | None) -> dict:
    fn = TOOLS.get(name)
    if fn is None:
        return {"error": f"unknown tool {name}"}
    try:
        return fn(user, args if isinstance(args, dict) else {})
    except Exception:  # құрал құласа да әңгіме жалғасады
        log.exception("assistant tool %s failed", name)
        return {"error": "tool failed"}


# ---------- Сұраныс жиілігін шектеу (тегін квотаны қорғау) ----------

class RateLimiter:
    def __init__(self, limit: int, window_s: int):
        self.limit, self.window = limit, window_s
        self._hits: dict[int, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: int) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


def _limiter() -> RateLimiter:
    ext = current_app.extensions
    if "assistant_limiter" not in ext:
        limit, window = current_app.config.get("ASSISTANT_RATE", (20, 600))
        ext["assistant_limiter"] = RateLimiter(limit, window)
    return ext["assistant_limiter"]


# ---------- Әңгіме ----------

def parse_history(raw) -> list[dict]:
    """Клиенттен келген [{role: user|assistant, text}] тізімін тексереді. Соңғысы — пайдаланушыныкі."""
    if not isinstance(raw, list) or not raw:
        raise AssistantError("Сұрағыңызды жазыңыз.", 422)
    out = []
    for item in raw[-MAX_HISTORY:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        text = item.get("text")
        if role not in ("user", "assistant") or not isinstance(text, str):
            continue
        text = text.strip()
        if text:
            out.append({"role": "user" if role == "user" else "model", "parts": [{"text": text[:MAX_CHARS]}]})
    if not out or out[-1]["role"] != "user":
        raise AssistantError("Сұрағыңызды жазыңыз.", 422)
    while out and out[0]["role"] != "user":   # Gemini әңгімесі пайдаланушыдан басталады
        out.pop(0)
    return out


def _call_gemini(model: str, contents: list[dict]) -> dict:
    cfg = current_app.config
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": contents,
        "tools": [{"functionDeclarations": TOOL_DECLARATIONS}],
        "generationConfig": {"maxOutputTokens": 2048},
    }
    res = requests.post(
        API_URL.format(model=model),
        headers={"x-goog-api-key": cfg["GEMINI_API_KEY"], "Content-Type": "application/json"},
        data=json.dumps(body, ensure_ascii=False).encode(),
        timeout=TIMEOUT_S,
    )
    if res.status_code != 200:
        raise _HttpError(res.status_code, res.text[:500])
    return res.json()


class _HttpError(Exception):
    def __init__(self, status: int, text: str):
        super().__init__(f"{status}: {text}")
        self.status = status


def _generate(contents: list[dict], state: dict) -> dict:
    """Негізгі модель; ол бос болмаса (429/5xx), табылмаса (404) немесе уақыты асса — қосалқы модель.

    `state["start"]` бір сұрақтың ішінде сақталады: қосалқы модельге ауысқан соң келесі айналымдар
    жауап бермей тұрған негізгі модельді қайта күтпейді.
    """
    cfg = current_app.config
    models = [cfg["GEMINI_MODEL"]]
    if cfg.get("GEMINI_FALLBACK_MODEL") and cfg["GEMINI_FALLBACK_MODEL"] not in models:
        models.append(cfg["GEMINI_FALLBACK_MODEL"])
    last: _HttpError | None = None
    for i in range(state.get("start", 0), len(models)):
        model = models[i]
        try:
            data = _call_gemini(model, contents)
            state["start"] = i
            return data
        except _HttpError as e:
            log.warning("Gemini %s -> HTTP %s", model, e.status)
            last = e
            if e.status not in (404, 429, 500, 502, 503, 504):
                break
        except requests.RequestException as e:
            log.warning("Gemini %s network error: %s", model, type(e).__name__)
    if last is None:  # тек желі қателері (уақыт асу, қосылу)
        raise AssistantError("ИИ қызметіне қосылу мүмкін болмады. Интернетті тексеріп, қайталаңыз.")
    if last.status == 429:
        raise AssistantError("Тегін ИИ квотасы уақытша бітті. Бір минуттан кейін қайталаңыз.", 429)
    if last and last.status in (400, 401, 403):
        log.error("Gemini rejected the request: %s", last)
        raise AssistantError("ИИ кілті жарамсыз немесе рұқсат жоқ (.env → GEMINI_API_KEY).")
    raise AssistantError("ИИ қызметі қазір жауап бермей тұр. Біраз уақыттан кейін қайталаңыз.")


def chat(user: dict, history) -> dict:
    """Бір сұраққа жауап: модель ↔ құралдар циклі. Қайтарады {reply, tools}."""
    if not current_app.config.get("GEMINI_API_KEY"):
        raise AssistantError("ИИ көмекші әлі бапталмаған: серверде GEMINI_API_KEY жоқ.")
    contents = parse_history(history)
    if not _limiter().allow(user["id"]):
        raise AssistantError("Сұрақтар тым жиі. Бірнеше минуттан кейін қайталаңыз.", 429)

    used: list[str] = []
    state: dict = {}  # қай модельмен жалғасамыз
    started = datetime.now()
    for _ in range(MAX_ROUNDS):
        data = _generate(contents, state)
        candidates = data.get("candidates") or []
        if not candidates:
            raise AssistantError("Бұл сұраққа жауап бере алмаймын. Басқаша сұрап көріңіз.", 422)
        content = candidates[0].get("content") or {}
        parts = content.get("parts") or []
        calls = [p["functionCall"] for p in parts if isinstance(p.get("functionCall"), dict)]
        if not calls:
            text = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
            if not text:
                raise AssistantError("Жауап бос келді. Сұрақты қайталап көріңіз.", 502)
            log.info("assistant user=%s tools=%s %.1fs", user["id"], used,
                     (datetime.now() - started).total_seconds())
            return {"reply": text, "tools": used}

        # Модельдің жауабын өзгертпей қайтарамыз (thoughtSignature сақталуы керек).
        contents.append({"role": "model", "parts": parts})
        responses = []
        for call in calls:
            name = str(call.get("name", ""))
            used.append(name)
            result = run_tool(user, name, call.get("args"))
            fr = {"name": name, "response": {"result": result}}
            if call.get("id"):
                fr["id"] = call["id"]
            responses.append({"functionResponse": fr})
        contents.append({"role": "user", "parts": responses})

    raise AssistantError("Сұрақ тым күрделі болды. Оны бөліп сұрап көріңіз.", 502)


# ---------- Сайттағы чат (сессия + CSRF) ----------

bp = Blueprint("assistant", __name__)


@bp.post("/dashboard/assistant")
@login_required
@access_required
def web_chat():
    check_csrf()
    try:
        history = json.loads(request.form.get("messages", ""))
    except ValueError:
        history = None
    try:
        return jsonify(ok=True, **chat(g.user, history))
    except AssistantError as e:
        return jsonify(ok=False, error=e.message), e.status
