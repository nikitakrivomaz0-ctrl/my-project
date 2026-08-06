# -*- coding: utf-8 -*-
"""
send_test_command.py — заменитель колонки на время, пока железо не приехало.

Этот скрипт отправляет приёмнику такие же JSON-команды, какие потом будет
слать Raspberry Pi. Так можно проверить всю Часть Б, не имея ни микрофона,
ни динамика.

Как пользоваться (два окна консоли):
    Окно 1:   cd pc_receiver && python main.py
    Окно 2:   cd pc_receiver && python tools\\send_test_command.py

Появится меню — выбирай номер команды и смотри, что происходит.

Библиотек ставить не нужно: используется встроенный urllib.
"""

import json
import os
import sys
import urllib.error
import urllib.request

# Позволяет запускать скрипт из папки tools и всё равно видеть config.py,
# который лежит на уровень выше.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402

URL = f"http://127.0.0.1:{config.PORT}/command"


# Набор тестовых команд. Каждая — ровно то, что пришлёт модель Kimi K3.
TEST_COMMANDS = [
    (
        "Проверка связи",
        {
            "action": "ping",
            "params": {},
            "needs_confirmation": False,
            "voice_response": "Я на связи",
        },
    ),
    (
        "Открыть блокнот (без подтверждения)",
        {
            "action": "open_app",
            "params": {"name": "блокнот"},
            "needs_confirmation": False,
            "voice_response": "Открываю блокнот",
        },
    ),
    (
        "Открыть калькулятор с подтверждением (модель попросила спросить)",
        {
            "action": "open_app",
            "params": {"name": "калькулятор"},
            "needs_confirmation": True,
            "voice_response": "Открываю калькулятор",
        },
    ),
    (
        "Тест окна подтверждения (always_confirm в белом списке)",
        {
            "action": "demo_confirm",
            "params": {},
            "needs_confirmation": False,
            "voice_response": "Проверяю подтверждение",
        },
    ),
    (
        "ЗАПРЕЩЁННОЕ действие — должно быть заблокировано белым списком",
        {
            "action": "format_disk",
            "params": {"drive": "C:"},
            "needs_confirmation": False,
            "voice_response": "Форматирую диск",
        },
    ),
    (
        "Разрешённое действие с лишним параметром — параметр отбросится",
        {
            "action": "open_app",
            "params": {"name": "блокнот", "run_as_admin": True},
            "needs_confirmation": False,
            "voice_response": "Открываю блокнот",
        },
    ),
    (
        "Неизвестная программа — должна получить понятный отказ",
        {
            "action": "open_app",
            "params": {"name": "секретная программа"},
            "needs_confirmation": False,
            "voice_response": "Открываю",
        },
    ),
    # --- Файлы (появятся в рабочей папке из config.FILES_ROOT) -----------
    (
        "ФАЙЛЫ: создать заметку заметка.txt (спросит подтверждение)",
        {
            "action": "file_create",
            "params": {
                "path": "заметка.txt",
                "content": "Привет!\nЭто файл, который создала колонка.",
            },
            "needs_confirmation": False,
            "voice_response": "Создаю заметку",
        },
    ),
    (
        "ФАЙЛЫ: прочитать заметка.txt",
        {
            "action": "file_read",
            "params": {"path": "заметка.txt"},
            "needs_confirmation": False,
            "voice_response": "Читаю заметку",
        },
    ),
    (
        "ФАЙЛЫ: переименовать заметка.txt в список.txt",
        {
            "action": "file_rename",
            "params": {"path": "заметка.txt", "new_name": "список.txt"},
            "needs_confirmation": False,
            "voice_response": "Переименовываю",
        },
    ),
    (
        "ФАЙЛЫ: создать таблицу покупки.csv (нужен pandas)",
        {
            "action": "file_create",
            "params": {
                "path": "покупки.csv",
                "content": "Товар;Цена\nХлеб;50\nМолоко;90",
            },
            "needs_confirmation": False,
            "voice_response": "Создаю таблицу",
        },
    ),
    (
        "ФАЙЛЫ: создать документ Word отчёт.docx (нужен python-docx)",
        {
            "action": "file_create",
            "params": {
                "path": "отчёт.docx",
                "content": "Отчёт за неделю\nВсё работает.",
            },
            "needs_confirmation": False,
            "voice_response": "Создаю документ",
        },
    ),
    (
        "ФАЙЛЫ: УДАЛИТЬ список.txt — окно появится обязательно",
        {
            "action": "file_delete",
            "params": {"path": "список.txt"},
            # Модель «забыла» флаг — окно всё равно появится,
            # потому что в белом списке стоит always_confirm=True.
            "needs_confirmation": False,
            "voice_response": "Удаляю файл",
        },
    ),
    (
        "ФАЙЛЫ: попытка выйти за рабочую папку — должна быть заблокирована",
        {
            "action": "file_read",
            "params": {"path": "..\\..\\..\\Windows\\win.ini"},
            "needs_confirmation": False,
            "voice_response": "Читаю системный файл",
        },
    ),
    (
        "ФАЙЛЫ: попытка создать .bat — формат не поддерживается",
        {
            "action": "file_create",
            "params": {"path": "вирус.bat", "content": "del *.*"},
            "needs_confirmation": False,
            "voice_response": "Создаю файл",
        },
    ),
]


def send(payload: dict) -> None:
    """Отправляет одну команду приёмнику и печатает ответ."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    request = urllib.request.Request(
        URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "X-Auth-Token": config.AUTH_TOKEN,
        },
    )

    print(f"\n--> Отправляю: {json.dumps(payload, ensure_ascii=False)}")

    try:
        # timeout больше времени ожидания в окне подтверждения,
        # иначе связь оборвётся раньше, чем ты успеешь нажать кнопку.
        with urllib.request.urlopen(request, timeout=config.CONFIRM_TIMEOUT_SEC + 15) as response:
            answer = json.loads(response.read().decode("utf-8"))
            print(f"<-- HTTP {response.status}: {json.dumps(answer, ensure_ascii=False)}")

    except urllib.error.HTTPError as error:
        # Приёмник отвечает кодами 400/401/403/500 — это не сбой связи,
        # а нормальный ответ "нельзя" или "ошибка", тело тоже читаем.
        answer = error.read().decode("utf-8")
        print(f"<-- HTTP {error.code}: {answer}")

    except urllib.error.URLError as error:
        print(f"!!! Нет связи с приёмником ({error.reason}).")
        print(f"!!! Запущен ли main.py? Проверяю адрес {URL}")


def main() -> None:
    print("Тестовый отправитель команд (замена колонке)")
    print(f"Приёмник: {URL}\n")

    for index, (title, _) in enumerate(TEST_COMMANDS, start=1):
        print(f"  {index}. {title}")
    print("  0. Выход")
    print("  a. Отправить все команды подряд")

    while True:
        choice = input("\nНомер команды: ").strip().lower()

        if choice in ("0", "q", "выход", ""):
            return

        if choice == "a":
            for _, payload in TEST_COMMANDS:
                send(payload)
            continue

        if choice.isdigit() and 1 <= int(choice) <= len(TEST_COMMANDS):
            send(TEST_COMMANDS[int(choice) - 1][1])
        else:
            print("Нет такого номера.")


if __name__ == "__main__":
    main()
