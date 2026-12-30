# -*- coding: utf-8 -*-
"""
Таро-агент Фома — сервер версии 30b
Локальный сервер для лендинга. Читает ключ из .env, получает токен GigaChat,
автоматически подбирает модель и рисует расклад.
Запуск: python agent_server.py  (окно cmd не закрывать!)
"""

import base64
import json
import os
import random
import time
import uuid

import requests
import urllib3

from flask import Flask, jsonify, request, send_from_directory

# ----------------------------------------------------------------------------
# НАСТРОЙКИ
# ----------------------------------------------------------------------------
SERVER_VERSION = "30b"
PORT = 5000

# Эндпоинты GigaChat (актуальные)
AUTH_URL = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
BASE_URL = "https://api.giga.chat"
MODELS_URL = BASE_URL + "/v1/models"
CHAT_URL = BASE_URL + "/v1/chat/completions"
SCOPE = "GIGACHAT_API_PERS"

TOKEN_TTL = 25 * 60          # кэш токена, секунд
TOKEN_TIMEOUT = 60           # тайм-аут запроса за токеном, сек
CHAT_TIMEOUT = 120           # тайм-аут запроса к модели, сек
RETRIES = 3                  # число попыток
RETRY_PAUSES = [5, 10, 20]   # паузы между попытками, сек

# Колода: 22 старших аркана + 56 младших (упрощённые названия)
MAJOR = [
    "Шут", "Маг", "Жрица", "Императрица", "Император", "Иерофант", "Влюблённые",
    "Колесница", "Сила", "Отшельник", "Колесо Фортуны", "Справедливость",
    "Повешенный", "Смерть", "Умеренность", "Дьявол", "Башня", "Звезда",
    "Луна", "Солнце", "Суд", "Мир",
]
SUITS = {
    "Жезлов": ["Туз", "Двойка", "Тройка", "Четвёрка", "Пятёрка", "Шестёрка",
               "Семёрка", "Восьмёрка", "Девятка", "Десятка",
               "Паж", "Рыцарь", "Королева", "Король"],
    "Кубков": ["Туз", "Двойка", "Тройка", "Четвёрка", "Пятёрка", "Шестёрка",
               "Семёрка", "Восьмёрка", "Девятка", "Десятка",
               "Паж", "Рыцарь", "Королева", "Король"],
    "Мечей": ["Туз", "Двойка", "Тройка", "Четвёрка", "Пятёрка", "Шестёрка",
              "Семёрка", "Восьмёрка", "Девятка", "Десятка",
              "Паж", "Рыцарь", "Королева", "Король"],
    "Пентаклей": ["Туз", "Двойка", "Тройка", "Четвёрка", "Пятёрка", "Шестёрка",
                  "Семёрка", "Восьмёрка", "Девятка", "Десятка",
                  "Паж", "Рыцарь", "Королева", "Король"],
}
DECK = MAJOR[:]
for suit, ranks in SUITS.items():
    DECK.extend(r + " " + suit for r in ranks)

TONES = {
    "мягкий": "мягкий, поддерживающий, обнадёживающий",
    "жесткая правда": "прямой, жёсткий, без прикрас, честный",
    "психолог": "внимательный, аналитический, как у психолога",
}

# ----------------------------------------------------------------------------
# ФОРМАТЫ РАСКЛАДОВ: значение из формы → (название, число карт, позиции)
# ----------------------------------------------------------------------------
FORMATS = {
    "yesno": (
        "Да / нет",
        4,
        ["Первый аргумент «за»", "Второй аргумент «за»", "Аргумент «против»",
         "Вектор ответа"],
    ),
    "three": (
        "Три карты",
        3,
        ["Суть ситуации", "Скрытый фактор", "Вектор действий"],
    ),
    "cross5": (
        "Крест ситуации",
        5,
        ["Суть ситуации", "Препятствие", "Что помогает", "Что мешает извне", "Итог"],
    ),
    "week": (
        "Неделя вперёд",
        7,
        ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Выходные",
         "Совет недели"],
    ),
    "choice": (
        "Выбор пути",
        8,
        ["Ситуация", "Путь А — что получишь", "Путь А — чем рискуешь",
         "Путь А — что почувствуешь", "Путь Б — что получишь",
         "Путь Б — чем рискуешь", "Путь Б — что почувствуешь",
         "Итог — ключ выбора"],
    ),
    "year": (
        "Годовая карта",
        10,
        ["Корни ситуации", "Настоящее", "Скрытые силы", "Ближайший месяц",
         "Квартал", "Главный шанс", "Главный риск", "Что отпустить",
         "Что взять с собой", "Итог года"],
    ),
}

# Особые инструкции к отдельным форматам (добавляются в промт)
FORMAT_NOTES = {
    "yesno": (
        "Это расклад «Да / нет». Не давай однозначного «да» или «нет»: разложи вес "
        "аргументов «за» и «против» по картам, а в итоговом векторе покажи, куда "
        "качнулся ответ, и что с этим делать."
    ),
}

# ----------------------------------------------------------------------------
# ПОИСК CA-СЕРТИФИКАТа (русский корневой сертификат НУЦ Минцифры)
# ----------------------------------------------------------------------------
CA_CANDIDATES = [
    "russian_trusted_root_ca_pem.crt",
    "russian_trusted_root_ca.crt",
    "russian_trusted_root_ca_pem.pem",
    "russian_trusted_root_ca.pem",
]


def find_ca():
    here = os.path.dirname(os.path.abspath(__file__))
    for name in CA_CANDIDATES:
        path = os.path.join(here, name)
        if os.path.exists(path):
            return path
    return None


CA_PATH = find_ca()
VERIFY = CA_PATH if CA_PATH else False
if VERIFY is False:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ----------------------------------------------------------------------------
# ЧТЕНИЕ .env — умный выбор ключа
# ----------------------------------------------------------------------------
KNOWN_KEY_NAMES = [
    "GIGACHAT_CLIENT_SECRET", "GIGACHAT_API_KEY", "GIGACHAT_KEY",
    "API_KEY", "CLIENT_SECRET", "AUTHORIZATION_KEY", "AUTH_KEY", "SECRET_KEY",
]


def clean_value(v):
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
        v = v[1:-1]
    return v.strip()


def load_env_file(path=".env"):
    """Читает .env в словарь, если файл существует."""
    env = {}
    if not os.path.exists(path):
        return None, env
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                name, _, value = line.partition("=")
                env[name.strip()] = clean_value(value)
        return path, env
    except Exception as e:
        print("[env] ошибка чтения .env:", e)
        return None, env


def pick_key():
    """Возвращает (имя_переменной, ключ) из .env или переменных окружения."""
    path, env = load_env_file()
    if path:
        print("[env] файл .env найден (кодировка: utf-8-sig)")
        # 1) знакомые имена
        for name in KNOWN_KEY_NAMES:
            if name in env and len(env[name]) >= 20:
                return name, env[name]
        # 2) самая длинная строка
        if env:
            name = max(env, key=lambda k: len(env[k]))
            return name, env[name]
    # 3) переменные окружения
    for name in KNOWN_KEY_NAMES:
        v = os.environ.get(name, "")
        if len(v) >= 20:
            return name + " (окружение)", v
    return None, ""


KEY_NAME, API_KEY = pick_key()
if API_KEY:
    print(f"[env] ключ найден: переменная {KEY_NAME}, длина {len(API_KEY)} символов")
else:
    print("[env] ВНИМАНИЕ: ключ не найден ни в .env, ни в переменных окружения")

# ----------------------------------------------------------------------------
# ТОКЕН
# ----------------------------------------------------------------------------
_token = {"value": None, "expires": 0.0}


def get_token():
    """Получает (или берёт из кэша) access_token GigaChat."""
    if _token["value"] and time.time() < _token["expires"] - 60:
        return _token["value"]
    if not API_KEY:
        raise RuntimeError("Ключ API не найден. Проверьте файл .env")
    auth = "Basic " + API_KEY
    last_error = None
    for attempt in range(1, RETRIES + 1):
        try:
            r = requests.post(
                AUTH_URL,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Accept": "application/json",
                    "RqUID": str(uuid.uuid4()),
                    "Authorization": auth,
                },
                data={"scope": SCOPE},
                timeout=TOKEN_TIMEOUT,
                verify=VERIFY,
            )
            if r.status_code != 200:
                print("[token] попытка", attempt, "статус", r.status_code,
                      "ответ:", r.text[:300])
            else:
                d = r.json()
                _token["value"] = d["access_token"]
                exp = d.get("expires_at", time.time() + TOKEN_TTL)
                if exp > 1e12:
                    exp = exp / 1000.0
                _token["expires"] = exp
                cache_min = int(max(0, exp - time.time()) // 60)
                print(f"[auth] токен получен, кэш {cache_min} мин")
                return _token["value"]
        except requests.RequestException as e:
            print("[token] попытка", attempt, "сбой соединения:", str(e)[:200])
        last_error = True
        if attempt < RETRIES:
            pause = RETRY_PAUSES[attempt - 1]
            print(f"[token] пауза {pause} сек перед повтором")
            time.sleep(pause)
    raise RuntimeError("GigaChat не выдал токен после нескольких попыток")


# ----------------------------------------------------------------------------
# МОДЕЛИ
# ----------------------------------------------------------------------------
_model = {"name": None}


def pick_model(headers):
    """Спрашивает список моделей и выбирает подходящую."""
    try:
        r = requests.get(MODELS_URL, headers=headers, timeout=TOKEN_TIMEOUT,
                         verify=VERIFY)
        if r.status_code == 200:
            data = r.json().get("data", [])
            names = [m.get("id", "") for m in data]
            print("[models] доступны модели:", ", ".join(names) if names else "(пусто)")
            # приоритет: базовая GigaChat, затем GigaChat-2, затем первая
            for pref in ("GigaChat", "GigaChat-2", "gigachat"):
                for n in names:
                    if n.lower().startswith(pref.lower()):
                        return n
            return names[0] if names else None
        print("[models] список недоступен, статус", r.status_code, r.text[:200])
    except Exception as e:
        print("[models] ошибка запроса списка:", str(e)[:200])
    return None


# ----------------------------------------------------------------------------
# ЗАПРОС К МОДЕЛИ
# ----------------------------------------------------------------------------
def ask_model(system_prompt, user_prompt):
    token = get_token()
    headers = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if not _model["name"]:
        chosen = pick_model(headers)
        if chosen:
            _model["name"] = chosen
            print("[models] выбрана модель:", chosen)
        else:
            _model["name"] = "GigaChat"
            print("[models] модель не определилась, пробуем GigaChat")
    body = {
        "model": _model["name"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.8,
        "max_tokens": 1024,
    }
    last_resp = None
    for attempt in range(1, RETRIES + 1):
        try:
            r = requests.post(CHAT_URL, headers=headers, json=body,
                              timeout=CHAT_TIMEOUT, verify=VERIFY)
            last_resp = r
            if r.status_code == 200:
                text = r.json()["choices"][0]["message"]["content"]
                print(f"[chat] ответ получен, длина {len(text)} символов")
                return text
            if r.status_code == 404:
                # модель не принята — обновляем список и имя
                print("[chat] попытка", attempt, "HTTP 404:", r.text[:200])
                chosen = pick_model(headers)
                if chosen:
                    _model["name"] = chosen
                    body["model"] = chosen
                    print("[models] переключились на модель:", chosen)
            else:
                print("[chat] попытка", attempt, "статус", r.status_code,
                      "ответ:", r.text[:300])
        except requests.RequestException as e:
            print("[chat] попытка", attempt, "сбой соединения:", str(e)[:200])
        if attempt < RETRIES:
            pause = RETRY_PAUSES[attempt - 1]
            print(f"[chat] пауза {pause} сек перед повтором")
            time.sleep(pause)
    if last_resp is not None:
        raise RuntimeError(
            "GigaChat не ответил: HTTP "
            f"{last_resp.status_code}: {last_resp.text[:300]}"
        )
    raise RuntimeError("GigaChat не ответил: соединение не установлено")


# ----------------------------------------------------------------------------
# ПРОМТ
# ----------------------------------------------------------------------------
SYSTEM_PROMPT = (
    "Ты — таролог Фома. Делаешь структурированный разбор ситуации по выпавшим картам. "
    "Количество карт и название каждой позиции указаны в запросе — разбирай карты "
    "строго по позициям, в том порядке, как они перечислены. "
    "Отвечай по-русски, живо, без воды. Структура ответа: короткое вступление, "
    "затем разбор каждой карты по отдельности (название карты — 2-4 предложения, "
    "разбор увязывай с позицией, которую эта карта занимает в раскладе), "
    "затем общий ответ на вопрос пользователя (3-5 предложений). "
    "Не упоминай, что ты ИИ. Не обещай чудес и не даёшь медицинских, юридических "
    "и финансовых прогнозов."
)


def build_user_prompt(question, cards, tone, format_name, positions, format_key=None):
    tone_desc = TONES.get(tone, TONES["мягкий"])
    pos_list = "\n".join(
        f"{i}. {pos} — {card}" for i, (pos, card) in enumerate(zip(positions, cards), 1)
    )
    note = ""
    if format_key and format_key in FORMAT_NOTES:
        note = "\nВажно: " + FORMAT_NOTES[format_key] + "\n"
    return (
        f"Вопрос клиента: {question}\n"
        f"Формат расклада: {format_name}, {len(cards)} карт.\n"
        f"Выпали карты по позициям:\n{pos_list}\n"
        f"{note}"
        f"Тон ответа: {tone_desc}. Дай расклад."
    )


# ----------------------------------------------------------------------------
# FLASK
# ----------------------------------------------------------------------------
app = Flask(__name__, static_folder=".", static_url_path="")


@app.after_request
def add_cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS"
    return resp


@app.route("/")
def index():
    return send_from_directory(".", "index.html")


@app.route("/api/models")
def api_models():
    return jsonify({"model": _model["name"], "version": SERVER_VERSION})


@app.route("/api/spread", methods=["OPTIONS"])
def spread_options():
    return ("", 204)


@app.route("/api/spread", methods=["POST"])
def spread():
    try:
        data = request.get_json(force=True, silent=True) or {}
        question = (data.get("question") or "").strip() or "Что меня ждёт?"
        tone = (data.get("tone") or "мягкий").strip().lower()
        if tone == "жесткая правда":
            tone = "жесткая правда"
        fmt = (data.get("format") or "three").strip().lower()
        fmt_key = fmt if fmt in FORMATS else "three"
        fmt_name, n_cards, positions = FORMATS[fmt_key]
        cards = []
        used = set()
        while len(cards) < n_cards:
            card = random.choice(DECK)
            if card in used:
                continue
            used.add(card)
            reversed_ = random.random() < 0.35
            cards.append(card + (" (перевёрнутая)" if reversed_ else ""))
        print(f"[spread] формат={fmt} ({fmt_name}, {n_cards} карт) тон={tone} карты={cards}")
        answer = ask_model(
            SYSTEM_PROMPT,
            build_user_prompt(question, cards, tone, fmt_name, positions, fmt_key),
        )
        return jsonify({"cards": cards, "tone": tone, "answer": answer})
    except Exception as e:
        msg = str(e)
        print("[error]", msg[:400])
        return jsonify({"error": msg}), 502


if __name__ == "__main__":
    print("=" * 76)
    print(f"Таро-агент Фома — сервер версии {SERVER_VERSION}")
    if CA_PATH:
        print(f"[ca] корневой сертификат найден: {os.path.basename(CA_PATH)}")
    else:
        print("[ca] сертификат НУЦ не найден рядом — запросы пойдут без проверки TLS")
    print("=" * 76)
    print(f"Таро-агент поднял стол: http://localhost:{PORT}/api/spread")
    print("Форма на лендинге уже указывает на этот адрес.")
    app.run(host="127.0.0.1", port=PORT, debug=False)
