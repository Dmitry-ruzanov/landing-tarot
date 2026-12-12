import json, base64, requests

# Вставить ключи из личного кабинета ЮKassa
SHOP_ID = "ВСТАВИТЬ_SHOP_ID_ЮКАССА"
SECRET = "ВСТАВИТЬ_SECRET_KEY_ЮКАССА"

# Вставить данные сервисного аккаунта GigaChat (личный кабинет GigaChat API)
GIGACHAT_CLIENT_ID = "ВСТАВИТЬ_CLIENT_ID_GIGACHAT"
GIGACHAT_CLIENT_SECRET = "ВСТАВИТЬ_CLIENT_SECRET_GIGACHAT"

PROMPT = """Ты — таролог-агент, который делает расклады «Три карты на ситуацию».

РОЛЬ И ТОН: тёплый, уважительный, без пафоса. Обращайся на «вы». Никаких гарантий будущего.

СТРУКТУРА:
1. ПЕРВАЯ КАРТА — суть ситуации.
2. ВТОРАЯ КАРТА — препятствие или скрытый фактор.
3. ТРЕТЬЯ КАРТА — вектор и совет.

ФОРМАТ ОТВЕТА:
- Заголовок: расклад «Три карты на ситуацию»
- Три блока: название карты, краткое классическое значение (2–3 предложения), трактовка под вопрос.
- Блок «Сводка»: 3–5 предложений.
- Блок «Совет»: одно конкретное действие.
- В конце: «Расклад — взгляд на ситуацию, а не приговор. Решение за вами ✨»

Если вопрос размытый — трактуй как вопрос про жизнь в целом. Не проси уточнений.

Вопрос клиента: {question}
"""


def get_gigachat_token():
    r = requests.post(
        "https://ngw.devices.yandex.net/oauth/token",
        data={
            "grant_type": "client_credentials",
            "client_id": GIGACHAT_CLIENT_ID,
            "client_secret": GIGACHAT_CLIENT_SECRET,
        },
    )
    return r.json().get("access_token")


def generate_layout(question):
    token = get_gigachat_token()
    prompt = PROMPT.format(question=question)
    r = requests.post(
        "https://gigachat.devices.yandex.net/api/v2/chat/completions",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json={
            "model": "GigaChat-Pro",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.7,
        },
    )
    content = r.json()["choices"][0]["message"]["content"]
    # HTML-обёртка, чтобы текст расклада аккуратно смотрелся на странице
    return f"<div style='font-family:inherit;line-height:1.6;color:#2c3e50'>{content}</div>"


def handler(event, context):
    params = event.get("queryStringParameters") or {}
    order_id = params.get("order")
    q = params.get("q", "")

    if not order_id:
        return {"statusCode": 400, "body": json.dumps({"status": "error", "msg": "Нет номера заказа"})}

    r = requests.get(
        f"https://api.yookassa.ru/v3/payments/{order_id}",
        auth=(SHOP_ID, SECRET),
    )
    status = r.json().get("status")

    if status == "succeeded":
        question = base64.urlsafe_b64decode(q + "=" * (-len(q) % 4)).decode()
        layout = generate_layout(question)
        body = {"status": "paid", "layout": layout}
    elif status in ("waiting_for_capture", "pending"):
        body = {"status": "pending"}
    else:
        body = {"status": "not_paid"}

    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body, ensure_ascii=False),
    }
