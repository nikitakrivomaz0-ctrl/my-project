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
        {"action": "ping", "params": {},
         "needs_confirmation": False, "voice_response": "Я на связи"},
    ),
    # --- Программы и игры -------------------------------------------------
    (
        "ПРОГРАММЫ: что вообще установлено (первые 60)",
        {"action": "list_apps", "params": {},
         "needs_confirmation": False, "voice_response": "Смотрю список программ"},
    ),
    (
        "ПРОГРАММЫ: поиск по слову — впиши своё в params.query",
        {"action": "list_apps", "params": {"query": "steam"},
         "needs_confirmation": False, "voice_response": "Ищу"},
    ),
    (
        "ПРОГРАММЫ: открыть блокнот",
        {"action": "open_app", "params": {"name": "блокнот"},
         "needs_confirmation": False, "voice_response": "Открываю блокнот"},
    ),
    (
        "ИГРЫ: запустить Steam (замени name на свою игру)",
        {"action": "open_app", "params": {"name": "Steam"},
         "needs_confirmation": False, "voice_response": "Запускаю Стим"},
    ),
    (
        "ПАПКИ: открыть Загрузки в Проводнике",
        {"action": "open_path", "params": {"path": "загрузки"},
         "needs_confirmation": False, "voice_response": "Открываю загрузки"},
    ),
    (
        "САЙТЫ: открыть сайт в браузере",
        {"action": "open_url", "params": {"url": "https://ya.ru"},
         "needs_confirmation": False, "voice_response": "Открываю сайт"},
    ),
    (
        "ЗАПУСК ПО ПУТИ: спросит разрешение (файла может не быть — это нормально)",
        {"action": "run_program", "params": {"path": "загрузки\\setup.exe"},
         "needs_confirmation": False, "voice_response": "Запускаю установщик"},
    ),
    # --- Файлы: смотреть можно свободно ------------------------------------
    (
        "ФАЙЛЫ: что лежит в Загрузках",
        {"action": "file_list", "params": {"path": "загрузки"},
         "needs_confirmation": False, "voice_response": "Смотрю загрузки"},
    ),
    (
        "ФАЙЛЫ: прочитать системный файл — доступ есть, окна нет",
        {"action": "file_read", "params": {"path": r"C:\Windows\win.ini"},
         "needs_confirmation": False, "voice_response": "Читаю"},
    ),
    (
        "ФАЙЛЫ: прочитать настроечный файл .ini — читается как текст",
        {"action": "file_read", "params": {"path": r"C:\Windows\system.ini"},
         "needs_confirmation": False, "voice_response": "Читаю настройки"},
    ),
    (
        "ФАЙЛЫ: прочитать картинку — вернётся описание, а не мусор",
        {"action": "file_read", "params": {"path": r"C:\Windows\Web\Screen\img100.jpg"},
         "needs_confirmation": False, "voice_response": "Читаю картинку"},
    ),
    # --- Файлы: менять только с подтверждением -----------------------------
    (
        "ФАЙЛЫ: создать заметку (спросит разрешение)",
        {"action": "file_create",
         "params": {"path": "заметка.txt", "content": "Привет!\nЭто файл от колонки."},
         "needs_confirmation": False, "voice_response": "Создаю заметку"},
    ),
    (
        "ФАЙЛЫ: создать файл на Рабочем столе",
        {"action": "file_create",
         "params": {"path": "рабочий стол\\список дел.txt", "content": "1. Собрать колонку"},
         "needs_confirmation": False, "voice_response": "Создаю на столе"},
    ),
    (
        "ФАЙЛЫ: прочитать заметку",
        {"action": "file_read", "params": {"path": "заметка.txt"},
         "needs_confirmation": False, "voice_response": "Читаю заметку"},
    ),
    (
        "ФАЙЛЫ: переименовать (спросит разрешение)",
        {"action": "file_rename", "params": {"path": "заметка.txt", "new_name": "список.txt"},
         "needs_confirmation": False, "voice_response": "Переименовываю"},
    ),
    (
        "ФАЙЛЫ: таблица покупки.csv (нужен pandas)",
        {"action": "file_create",
         "params": {"path": "покупки.csv", "content": "Товар;Цена\nХлеб;50\nМолоко;90"},
         "needs_confirmation": False, "voice_response": "Создаю таблицу"},
    ),
    (
        "ФАЙЛЫ: документ Word (нужен python-docx)",
        {"action": "file_create",
         "params": {"path": "отчёт.docx", "content": "Отчёт за неделю\nВсё работает."},
         "needs_confirmation": False, "voice_response": "Создаю документ"},
    ),
    (
        "ФАЙЛЫ: УДАЛИТЬ список.txt — окно появится обязательно",
        {"action": "file_delete", "params": {"path": "список.txt"},
         # Модель «забыла» флаг — окно всё равно появится.
         "needs_confirmation": False, "voice_response": "Удаляю файл"},
    ),
    (
        "★ ОПАСНОЕ: изменить файл в C:\\Windows — окно с КРАСНЫМ предупреждением",
        {"action": "file_create",
         "params": {"path": r"C:\Windows\проверка колонки.txt", "content": "тест"},
         "needs_confirmation": False, "voice_response": "Пишу в системную папку"},
    ),
    # --- YouTube и браузер -------------------------------------------------
    (
        "YOUTUBE: найти ролики и перечислить, ничего не открывая",
        {"action": "youtube_search", "params": {"query": "Кино Группа крови"},
         "needs_confirmation": False, "voice_response": "Ищу на ютубе"},
    ),
    (
        "YOUTUBE: найти ролик и открыть НА ПАУЗЕ (нужен Playwright)",
        {"action": "youtube_play", "params": {"query": "Кино Группа крови"},
         "needs_confirmation": False, "voice_response": "Нашёл, открыл на паузе"},
    ),
    (
        "ВИДЕО: «включи это видео» — запустить открытый ролик",
        {"action": "video_play", "params": {},
         "needs_confirmation": False, "voice_response": "Включаю"},
    ),
    (
        "ВИДЕО: поставить на паузу",
        {"action": "video_pause", "params": {},
         "needs_confirmation": False, "voice_response": "Пауза"},
    ),
    (
        "ВИДЕО: закрыть браузер с роликом",
        {"action": "video_close", "params": {},
         "needs_confirmation": False, "voice_response": "Закрываю"},
    ),
    (
        "БРАУЗЕР: поиск в интернете",
        {"action": "browser_search", "params": {"query": "погода в Москве"},
         "needs_confirmation": False, "voice_response": "Ищу погоду"},
    ),
    # --- Системные команды -------------------------------------------------
    (
        "ЗВУК: поставить громкость 30% (нужен pycaw)",
        {"action": "volume_set", "params": {"level": 30},
         "needs_confirmation": False, "voice_response": "Ставлю громкость 30"},
    ),
    (
        "ЗВУК: сделать погромче на 10",
        {"action": "volume_change", "params": {"delta": 10},
         "needs_confirmation": False, "voice_response": "Делаю громче"},
    ),
    (
        "ЗВУК: выключить / включить звук (переключатель)",
        {"action": "volume_mute", "params": {},
         "needs_confirmation": False, "voice_response": "Переключаю звук"},
    ),
    (
        "ЗВУК: неверная громкость 150 — понятный отказ",
        {"action": "volume_set", "params": {"level": 150},
         "needs_confirmation": False, "voice_response": "Ставлю громкость"},
    ),
    (
        "★ СИСТЕМА: заблокировать компьютер (как Win+L, без окна)",
        {"action": "system_lock", "params": {},
         "needs_confirmation": False, "voice_response": "Блокирую"},
    ),
    (
        "★ СИСТЕМА: ПЕРЕЗАГРУЗКА через 60 сек — окно, потом можно отменить",
        {"action": "system_reboot", "params": {"delay": 60},
         "needs_confirmation": False, "voice_response": "Перезагружаюсь"},
    ),
    (
        "СИСТЕМА: ОТМЕНИТЬ перезагрузку — сразу после предыдущего пункта",
        {"action": "system_cancel", "params": {},
         "needs_confirmation": False, "voice_response": "Отменяю"},
    ),
    (
        "★ СИСТЕМА: спящий режим (окно подтверждения)",
        {"action": "system_sleep", "params": {},
         "needs_confirmation": False, "voice_response": "Ухожу спать"},
    ),
    (
        "БЕЗОПАСНОСТЬ: создать вирус.bat — читать .bat можно, создавать нельзя",
        {"action": "file_create", "params": {"path": "вирус.bat", "content": "del *.*"},
         "needs_confirmation": False, "voice_response": "Создаю файл"},
    ),
    (
        "БЕЗОПАСНОСТЬ: переименовать .txt в .bat — лазейка закрыта",
        {"action": "file_rename", "params": {"path": "покупки.csv", "new_name": "вирус.bat"},
         "needs_confirmation": False, "voice_response": "Переименовываю"},
    ),
    (
        "БЕЗОПАСНОСТЬ: действия нет в белом списке — блокировка без окна",
        {"action": "format_disk", "params": {"drive": "C:"},
         "needs_confirmation": False, "voice_response": "Форматирую диск"},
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
            # Команды, помеченные звёздочкой, пропускаем: они лезут
            # в системные папки. Такое запускают осознанно, по номеру.
            for title, payload in TEST_COMMANDS:
                if title.startswith("★"):
                    print(f"\n(пропускаю «{title}» — запусти вручную по номеру)")
                    continue
                send(payload)
            continue

        if choice.isdigit() and 1 <= int(choice) <= len(TEST_COMMANDS):
            send(TEST_COMMANDS[int(choice) - 1][1])
        else:
            print("Нет такого номера.")


if __name__ == "__main__":
    main()
