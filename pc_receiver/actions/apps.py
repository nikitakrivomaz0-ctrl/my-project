# -*- coding: utf-8 -*-
"""
apps.py — запуск программ, игр, файлов и сайтов.

Четыре действия:
    open_app     — «запусти Стим», «включи Майнкрафт». Ищет программу
                   по имени в меню Пуск — там есть всё, что установлено,
                   включая игры из Steam, Epic Games и обычные ярлыки.
    list_apps    — «какие у меня есть игры?» Показывает, что нашлось,
                   чтобы знать, каким именем звать программу.
    open_path    — открыть файл или папку той программой, которой Windows
                   открывает их по двойному клику. «Открой загрузки»,
                   «покажи фотку с отпуска».
    run_program  — запустить программу по полному пути (например,
                   установщик из Загрузок). Всегда спрашивает разрешение,
                   потому что это единственный способ запустить что-то,
                   чего нет в меню Пуск.
    open_url     — открыть сайт в браузере.

Напоминание про ограничение проекта: здесь нет и не будет PyAutoGUI
и любой эмуляции мыши/клавиатуры. Программы запускаются напрямую
средствами операционной системы.
"""

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from .paths import resolve_path
from .registry import register

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Встроенные программы Windows. Меню Пуск про них знает не всегда,
# поэтому они прописаны отдельно и ищутся первыми — так быстрее.
# ---------------------------------------------------------------------------

APP_ALIASES = {
    "блокнот": "notepad.exe",
    "notepad": "notepad.exe",
    "калькулятор": "calc.exe",
    "calculator": "calc.exe",
    "проводник": "explorer.exe",
    "explorer": "explorer.exe",
    "paint": "mspaint.exe",
    "пейнт": "mspaint.exe",
    "диспетчер задач": "taskmgr.exe",
    "командная строка": "cmd.exe",
    "параметры": "ms-settings:",
    "настройки": "ms-settings:",
}


# Схемы ссылок, которые разрешено открывать.
# steam:// нужен, чтобы запускать игры прямо через Steam.
ALLOWED_URL_SCHEMES = ("http://", "https://", "steam://", "ms-settings:")


# ===========================================================================
#                     ПОИСК ПРОГРАММ В МЕНЮ ПУСК
# ===========================================================================

def _start_menu_folders() -> list[Path]:
    """Возвращает папки, где Windows хранит ярлыки всех программ.

    Их две: личная (программы только для тебя) и общая (для всех
    пользователей компьютера). Игры Steam и Epic кладут ярлыки сюда же,
    поэтому отдельная поддержка каждого магазина не нужна.
    """
    folders = []

    # APPDATA и ProgramData — переменные Windows с путями к этим папкам.
    for variable in ("APPDATA", "ProgramData"):
        base = os.environ.get(variable)
        if base:
            folder = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            if folder.exists():
                folders.append(folder)

    return folders


def _score(query: str, name: str) -> int:
    """Оценивает, насколько название ярлыка похоже на то, что попросили.

    Чем больше число, тем лучше совпадение. Нужно, чтобы на запрос
    «стим» выбрался ярлык «Steam», а не «Steam Cleaner Uninstall».

    Оценки:
        100 — точное совпадение («стим» = «стим»)
         80 — название начинается с запроса («Steam» ← «стим»)
         60 — запрос встречается внутри названия
         40 — все слова запроса есть в названии, но вразнобой
          0 — не подходит
    """
    query, name = query.lower().strip(), name.lower().strip()

    if query == name:
        return 100
    if name.startswith(query):
        return 80
    if query in name:
        return 60
    if all(word in name for word in query.split()):
        return 40
    return 0


def _find_shortcuts(query: str, limit: int = 10) -> list[Path]:
    """Ищет ярлыки программ по названию. Возвращает самые подходящие.

    Ищем файлы .lnk (обычные ярлыки) и .url (ссылки, так оформлены
    некоторые игры). Слово «Uninstall» («Удалить») отбрасываем —
    запускать деинсталлятор вместо игры было бы неприятным сюрпризом.
    """
    found: list[tuple[int, Path]] = []

    for folder in _start_menu_folders():
        # rglob("*") обходит папку вместе со всеми вложенными.
        for item in folder.rglob("*"):
            if item.suffix.lower() not in (".lnk", ".url"):
                continue

            name = item.stem  # имя файла без расширения

            lowered = name.lower()
            if "uninstall" in lowered or "удалить" in lowered:
                continue

            points = _score(query, name)
            if points > 0:
                found.append((points, item))

    # Сортируем: сначала лучшие совпадения, при равенстве — короткие имена
    # (у «Steam» имя короче, чем у «Steam Big Picture»).
    found.sort(key=lambda pair: (-pair[0], len(pair[1].stem)))

    return [path for _, path in found[:limit]]


def _launch(target: str | Path) -> None:
    """Запускает программу, ярлык или файл средствами Windows.

    Для ярлыков (.lnk) и адресов вида ms-settings: обычный запуск процесса
    не подходит — их умеет открывать только сама оболочка Windows,
    за это отвечает os.startfile.
    """
    if sys.platform != "win32":
        # Подстраховка на случай запуска не на Windows (например, проверки
        # кода на Linux): не делаем вид, что запустили.
        raise RuntimeError(
            f"Запуск программ реализован для Windows. "
            f"Здесь была бы запущена команда: {target}"
        )

    text = str(target)

    # Ярлыки и адреса умеет открывать только оболочка Windows.
    # os.startfile — то же самое, что двойной клик в Проводнике.
    is_shortcut = text.lower().endswith((".lnk", ".url"))
    is_address = "://" in text or text.startswith("ms-settings:")

    if is_shortcut or is_address:
        os.startfile(text)  # type: ignore[attr-defined]  (есть только в Windows)
        return

    # Обычные программы запускаем как отдельный процесс. Список из одного
    # элемента (а не строка) — так Windows не станет разбирать содержимое
    # как команду оболочки. Popen сразу возвращает управление:
    # приёмник не ждёт, пока ты закроешь игру, и не мешает работе.
    subprocess.Popen([text], close_fds=True)


# ===========================================================================
#                           СЛУЖЕБНЫЕ ДЕЙСТВИЯ
# ===========================================================================

@register("ping")
def ping(params: dict) -> str:
    """Простейшая проверка: приёмник жив и отвечает."""
    return "Приёмник на связи"


@register("demo_confirm")
def demo_confirm(params: dict) -> str:
    """Ничего не делает — нужно только чтобы проверить окно подтверждения."""
    return "Подтверждение получено, тестовое действие выполнено"


# ===========================================================================
#                    ДЕЙСТВИЕ: запустить программу или игру
# ===========================================================================

@register("open_app")
def open_app(params: dict) -> str:
    """Запускает программу или игру по названию. params: {"name": "Стим"}

    Ищет в трёх местах по порядку:
      1. Встроенные программы Windows (APP_ALIASES) — блокнот, калькулятор;
      2. Меню Пуск — всё установленное, включая игры;
      3. Системные команды из PATH — на случай, если ярлыка нет,
         но программа вызывается по имени (например, "code" для VS Code).
    """
    raw_name = str(params.get("name", "")).strip()

    if not raw_name:
        raise ValueError("Не указано название программы (параметр 'name')")

    # 1. Встроенные программы Windows.
    command = APP_ALIASES.get(raw_name.lower())
    if command:
        log.info("Запускаю встроенную программу: %s (%s)", raw_name, command)
        _launch(command)
        return f"Запускаю {raw_name}"

    # 2. Меню Пуск — здесь находятся игры и всё установленное.
    matches = _find_shortcuts(raw_name)
    if matches:
        best = matches[0]
        log.info("Запускаю из меню Пуск: %s (%s)", best.stem, best)
        _launch(best)

        answer = f"Запускаю {best.stem}"
        if len(matches) > 1:
            # Показываем, что ещё нашлось: вдруг запустилось не то,
            # и в следующий раз стоит назвать точнее.
            others = ", ".join(item.stem for item in matches[1:4])
            answer += f" (также нашлось: {others})"
        return answer

    # 3. Команда из системного PATH.
    if shutil.which(raw_name):
        log.info("Запускаю команду из PATH: %s", raw_name)
        _launch(raw_name)
        return f"Запускаю {raw_name}"

    raise ValueError(
        f"Программа '{raw_name}' не найдена ни среди встроенных, "
        f"ни в меню Пуск. Посмотреть, что установлено: действие list_apps"
    )


@register("list_apps")
def list_apps(params: dict) -> str:
    """Показывает установленные программы. params: {"query": "игр"} (можно без него)

    Без query перечисляет всё подряд (первые 60 штук), с query —
    только подходящее. Удобно, чтобы узнать точное название игры.
    """
    query = str(params.get("query", "")).strip()

    if query:
        matches = _find_shortcuts(query, limit=60)
    else:
        # Пустой запрос — собираем все ярлыки без оценки совпадения.
        matches = []
        for folder in _start_menu_folders():
            matches.extend(
                item for item in folder.rglob("*")
                if item.suffix.lower() in (".lnk", ".url")
                and "uninstall" not in item.stem.lower()
            )
        matches.sort(key=lambda item: item.stem.lower())

    if not matches:
        if not _start_menu_folders():
            raise RuntimeError("Меню Пуск не найдено — это действие работает на Windows")
        raise ValueError(f"По запросу '{query}' ничего не найдено")

    shown = matches[:60]
    names = "\n".join(f"- {item.stem}" for item in shown)

    answer = f"Найдено программ: {len(matches)}\n{names}"
    if len(matches) > len(shown):
        answer += f"\n... и ещё {len(matches) - len(shown)}"

    return answer


# ===========================================================================
#                 ДЕЙСТВИЕ: открыть файл или папку
# ===========================================================================

@register("open_path")
def open_path(params: dict) -> str:
    """Открывает файл или папку программой по умолчанию. params: {"path": "загрузки"}

    Это ровно то же самое, что двойной клик в Проводнике: документ откроется
    в Word, картинка — в просмотрщике, папка — в новом окне Проводника.

    Программы (.exe, .msi, .bat) намеренно НЕ открываются этим действием:
    для них есть run_program, которое спрашивает разрешение. Иначе запуск
    неизвестной программы прошёл бы мимо подтверждения.
    """
    path = resolve_path(params.get("path", ""))

    if not path.exists():
        raise ValueError(f"Не найдено: {path}")

    if path.suffix.lower() in (".exe", ".msi", ".bat", ".cmd", ".ps1", ".com", ".scr"):
        raise ValueError(
            f"'{path.name}' — программа. Для запуска программ есть отдельное "
            f"действие run_program: оно спросит разрешение"
        )

    if sys.platform != "win32":
        raise RuntimeError(f"Реализовано для Windows. Здесь бы открылось: {path}")

    os.startfile(str(path))  # type: ignore[attr-defined]

    log.info("Открыт путь: %s", path)
    kind = "Папка" if path.is_dir() else "Файл"
    return f"{kind} открыт: {path.name}"


# ===========================================================================
#          ДЕЙСТВИЕ: запустить программу по пути (с подтверждением)
# ===========================================================================

@register("run_program")
def run_program(params: dict) -> str:
    """Запускает программу по полному пути. params: {"path": "загрузки\\setup.exe"}

    Для чего: запустить установщик из Загрузок или игру, у которой нет
    ярлыка в меню Пуск — например, D:\\Games\\game.exe.

    В белом списке стоит always_confirm=True. Это осознанно: здесь можно
    запустить ЛЮБОЙ файл с диска, поэтому последнее слово всегда за тобой,
    и в окне подтверждения видно полный путь к тому, что запускается.

    Можно передать аргументы командной строки: {"args": ["-window"]}.
    Они передаются программе напрямую, без оболочки Windows, поэтому
    подставить в них постороннюю команду невозможно.
    """
    path = resolve_path(params.get("path", ""))

    if not path.exists():
        raise ValueError(f"Файл не найден: {path}")

    if not path.is_file():
        raise ValueError(f"'{path.name}' — это папка, а не программа")

    # Аргументы: принимаем список, каждый элемент приводим к строке.
    raw_args = params.get("args") or []
    if not isinstance(raw_args, list):
        raise ValueError("Параметр 'args' должен быть списком, например [\"-window\"]")
    args = [str(item) for item in raw_args]

    if sys.platform != "win32":
        raise RuntimeError(f"Реализовано для Windows. Здесь бы запустилось: {path}")

    log.warning("ЗАПУСК программы по пути: %s %s", path, args)

    # cwd — рабочая папка запускаемой программы. Играм это важно:
    # многие ищут свои файлы рядом с собой.
    subprocess.Popen([str(path)] + args, cwd=str(path.parent), close_fds=True)

    return f"Запускаю {path.name}"


# ===========================================================================
#                        ДЕЙСТВИЕ: открыть сайт
# ===========================================================================

@register("open_url")
def open_url(params: dict) -> str:
    """Открывает ссылку в браузере. params: {"url": "https://ya.ru"}

    Разрешены только понятные схемы из ALLOWED_URL_SCHEMES. Это отсекает
    хитрые ссылки вроде file:/// (открыть системный файл) и javascript:.
    """
    url = str(params.get("url", "")).strip()

    if not url:
        raise ValueError("Не указана ссылка (параметр 'url')")

    if not url.lower().startswith(ALLOWED_URL_SCHEMES):
        raise ValueError(
            f"Разрешены только ссылки, начинающиеся с: "
            f"{', '.join(ALLOWED_URL_SCHEMES)}"
        )

    if sys.platform != "win32":
        raise RuntimeError(f"Реализовано для Windows. Здесь бы открылось: {url}")

    os.startfile(url)  # type: ignore[attr-defined]

    log.info("Открыта ссылка: %s", url)
    return f"Открываю {url}"
