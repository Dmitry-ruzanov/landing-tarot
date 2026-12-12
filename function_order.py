import json, uuid, base64, requests

# Вставить ключи из личного кабинета ЮKassa (магазин -> Настройки -> Ключи API)
SHOP_ID = "ВСТАВИТЬ_SHOP_ID_ЮКАССА"
SECRET = "ВСТАВИТЬ_SECRET_KEY_ЮКАССА"

# Заменить на свой домен после привязки к бакету
SITE_DOMAIN = "https://твой-домен.ru"


def handler(event, context):
    body = json.loads(event.get("body", "{}"))
    question = body.get("question", "")[:500]
    order_id = str(uuid.uuid4())

    # Вопрос кодируем в адрес возврата — база данных не нужна
    q = base64.urlsafe_b64encode(question.encode()).decode()
    return_url = f"{SITE_DOMAIN}/result.html?order={order_id}&q={q}"

    r = requests.post(
        "https://api.yookassa.ru/v3/payments",
        auth=(SHOP_ID, SECRET),
        headers={"Idempotence-Key": order_id},
        json={
            "amount": {"value": "300", "currency": "RUB"},
            "capture": True,
            "confirmation": {"type": "redirect", "return_url": return_url},
            "description": f"Расклад Таро, заказ {order_id}",
            "metadata": {"order_id": order_id},
        },
    )
    pay_url = r.json()["confirmation"]["confirmation_url"]

    return {
        "statusCode": 200,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps({"pay_url": pay_url}),
    }
