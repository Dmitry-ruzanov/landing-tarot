import random, uuid, requests
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
# ---------- КОНФИГ ----------
CLIENT_ID = "01a2a93e-2309-7459-8973-22c686ebef7e"        # вставь сюда Client ID
CLIENT_SECRET = "a95249a0-917b-4a3d-806b-a02e99c88828"    # вставь сюда Client Secret
# Authorization Key = base64 строка "client_id:client_secret" из кабинета

DECK = ["Шут", "Маг", "Верховная жрица", "Императрица", "Император",
        "Иерофант", "Влюблённые", "Колесница", "Сила", "Отшельник",
        "Колесо Фортуны", "Справедливость", "Повешенный", "Смерть",
        "Умеренность", "Дьявол", "Башня", "Звезда", "Луна",
        "Солнце", "Суд", "Мир"]

PROMPT = """Ты — таролог-агент, делаешь расклад «Три карты на ситуацию».
РОЛЬ И ТОН: тёплый, уважительный, без пафоса, обращение на «вы».
Никаких гарантий будущего и предсказаний фактов.
СТРУКТУРА РАСКЛАДА:
1. ПЕРВАЯ КАРТА — суть ситуации.
2. ВТОРАЯ КАРТА — препятствие или скрытый фактор.
3. ТРЕТЬЯ КАРТА — вектор и совет.
ФОРМАТ: три блока (название карты, классическое значение 2-3 предложения,
трактовка под вопрос), затем блок «Сводка» на 3-5 предложений,
затем блок «Совет» с одним конкретным действием.
В конце: «Расклад — взгляд на ситуацию, а не приговор. Решение за вами»

Выпавшие карты (трактуй ТОЛЬКО их, не меняй): {cards}
Вопрос клиента: {question}"""

def get_token():
    r = requests.post(
        "https://ngw.devices.sberbank.ru:9443/api/v2/oauth",
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "Authorization": f"Basic {CLIENT_ID}:{CLIENT_SECRET}".replace(
                     f"Basic {CLIENT_ID}:{CLIENT_SECRET}",
                     "Basic " + __import__("base64").b64encode(
                         f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()),
                 "RqUID": str(uuid.uuid4())},
        data={"scope": "GIGACHAT_API_PERS"},
        verify=False)  # для теста; в проде — сертификаты НУЦ Минцифры
    return r.json()["access_token"]

def ask_gigachat(prompt):
    headers = {"Authorization": f"Bearer {get_token()}"}
    r = requests.post(
        "https://api.giga.chat/v1/chat/completions",
        headers=headers, verify=False,
        json={"model": "GigaChat-3-Ultra", "messages": [{"role": "user", "content": prompt}]})
    return r.json()["choices"][0]["message"]["content"]

# ---------- ЗАПУСК ----------
if __name__ == "__main__":
    question = input("Вопрос клиента: ")
    cards = random.sample(DECK, 3)   # честный рандом — наш, не модели
    print("\nВыпали карты:", ", ".join(cards), "\n")

    prompt = PROMPT.format(cards=", ".join(cards), question=question)

    if CLIENT_ID and CLIENT_SECRET:
        print("--- РАСКЛАД ---\n")
        print(ask_gigachat(prompt))
    else:
        print("--- ДЕМО-РЕЖИМ (ключ не вставлен) ---\n")
        print("Промт, который уйдёт в модель:\n")
        print(prompt)