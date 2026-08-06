# -*- coding: utf-8 -*-
"""
paths.py — общая работа с путями для всех остальных модулей.

Зачем отдельный файл: и работа с файлами (files.py), и запуск программ
(apps.py) должны одинаково понимать, что такое «загрузки», «~\\Рабочий стол»
и «D:\\Игры». Если бы каждый разбирал пути по-своему, рано или поздно
в одном месте появилась бы дырка, которой нет в другом. Здесь эта логика
написана ОДИН раз.

Что умеет:
    resolve_path()   — превращает то, что сказал человек, в настоящий путь
    is_sensitive()   — лежит ли путь в системной папке Windows
    describe_size()  — размер файла человеческими словами
"""

import logging
import os
from pathlib import Path

import config

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Понятные имена папок. Человек говорит «загрузки» — мы понимаем,
# что это C:\Users\Имя\Downloads, и ему не нужно диктовать полный путь.
# Дописывай сюда свои: "игры": Path(r"D:\Games") и так далее.
# ---------------------------------------------------------------------------

FOLDER_ALIASES = {
    "загрузки": Path.home() / "Downloads",
    "downloads": Path.home() / "Downloads",
    "скачанное": Path.home() / "Downloads",
    "рабочий стол": Path.home() / "Desktop",
    "стол": Path.home() / "Desktop",
    "desktop": Path.home() / "Desktop",
    "документы": Path.home() / "Documents",
    "documents": Path.home() / "Documents",
    "картинки": Path.home() / "Pictures",
    "изображения": Path.home() / "Pictures",
    "музыка": Path.home() / "Music",
    "видео": Path.home() / "Videos",
    "домашняя папка": Path.home(),
    "моя папка": Path.home(),
}


def resolve_path(raw_path: str) -> Path:
    """Превращает присланную строку в настоящий путь на диске.

    Понимает четыре вида записи:
        "загрузки"              → C:\\Users\\Имя\\Downloads   (из FOLDER_ALIASES)
        "загрузки\\игра.exe"     → то же самое плюс имя файла внутри
        "%USERPROFILE%\\..."     → подставит значение переменной Windows
        "~\\Desktop\\файл.txt"   → «~» это домашняя папка
        "заметка.txt"           → короткое имя → папка из config.DEFAULT_FILES_DIR
        "D:\\Игры\\список.txt"   → полный путь берётся как есть

    resolve() в конце распутывает «..» и ярлыки и приводит путь
    к однозначному виду — дальше с ним уже можно спокойно работать.
    """
    raw_path = str(raw_path).strip().strip('"')
    if not raw_path:
        raise ValueError("Не указан путь (параметр 'path')")

    # Шаг 1: понятное имя папки целиком («загрузки») или её начало
    # («загрузки\игра.exe»). Сравниваем в нижнем регистре.
    lowered = raw_path.lower().replace("/", "\\")
    for alias, folder in FOLDER_ALIASES.items():
        if lowered == alias:
            return folder.resolve()
        if lowered.startswith(alias + "\\"):
            # Отрезаем имя-псевдоним, оставшийся хвост приклеиваем к папке.
            tail = raw_path[len(alias) + 1:]
            return (folder / tail).resolve()

    # Шаг 2: переменные Windows (%USERPROFILE%, %APPDATA%) и знак «~».
    expanded = os.path.expandvars(raw_path)
    expanded = os.path.expanduser(expanded)

    candidate = Path(expanded)

    # Шаг 3: если путь короткий (без диска и без слэша в начале) —
    # считаем его относительно рабочей папки по умолчанию.
    if not candidate.is_absolute():
        config.DEFAULT_FILES_DIR.mkdir(parents=True, exist_ok=True)
        candidate = config.DEFAULT_FILES_DIR / candidate

    return candidate.resolve()


def is_sensitive(path: Path) -> bool:
    """Отвечает, лежит ли путь внутри системной папки Windows.

    ЭТА ФУНКЦИЯ НИЧЕГО НЕ ЗАПРЕЩАЕТ. Доступ есть ко всему компьютеру,
    и она возвращает просто «да» или «нет». Ответ используется в одном
    месте — чтобы окно подтверждения показало красное предупреждение.

    Список папок задан в config.SENSITIVE_FOLDERS.
    """
    for folder in config.SENSITIVE_FOLDERS:
        try:
            resolved = folder.resolve()
        except OSError:
            # Папки нет на этом компьютере — просто пропускаем.
            continue

        # is_relative_to отвечает: «этот путь лежит внутри той папки?»
        if path == resolved or path.is_relative_to(resolved):
            return True

    return False


def sensitive_warning(raw_path: str) -> str:
    """Готовит текст предупреждения для окна подтверждения.

    Возвращает пустую строку, если путь обычный. Вызывается из
    dispatcher.py, когда он собирает текст вопроса «Разрешить?».

    Все ошибки проглатываются намеренно: если путь не разобрался,
    это не повод не показывать окно — предупреждения просто не будет.
    """
    try:
        path = resolve_path(raw_path)
    except (ValueError, OSError):
        return ""

    if is_sensitive(path):
        return "ВНИМАНИЕ: это системная папка Windows. Изменение файлов здесь может нарушить работу компьютера."

    return ""


def describe_size(size_bytes: int) -> str:
    """Переводит размер в байтах в понятную человеку строку: 1.4 МБ."""
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if size_bytes < 1024 or unit == "ГБ":
            # :.0f для байт (дробные байты бессмысленны), :.1f для остального.
            return f"{size_bytes:.0f} {unit}" if unit == "Б" else f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} ГБ"
