# -*- coding: utf-8 -*-
"""
files.py — действия с файлами: создать, прочитать, переименовать, удалить.

ГЛАВНОЕ ПРАВИЛО ЭТОГО ФАЙЛА — «песочница».
Колонка работает только внутри одной папки (config.FILES_ROOT).
Любая попытка выйти за её пределы отклоняется, даже если модель пришлёт
полный путь C:\\Windows\\... или хитрый относительный путь ..\\..\\...
Проверкой занимается функция _safe_path() — читай её первой, это самое
важное место в файле.

Поддерживаемые форматы:
    .txt, .md         — обычный текст, работает без доп. библиотек
    .docx             — документы Word, нужна библиотека python-docx
    .csv, .xlsx       — таблицы, нужна библиотека pandas (+ openpyxl для xlsx)

Библиотеки импортируются не сверху файла, а внутри функций («ленивый
импорт»). Так приёмник запускается даже без установленных pandas и
python-docx: не работать будут только соответствующие форматы,
и ты увидишь понятное сообщение с командой установки.
"""

import logging
from pathlib import Path

import config

from .registry import register

log = logging.getLogger(__name__)

# Расширения, которые умеет обрабатывать этот модуль.
# Всё остальное (.exe, .bat, .ps1 и прочее) не создать и не прочитать.
TEXT_SUFFIXES = {".txt", ".md"}
DOCX_SUFFIXES = {".docx"}
TABLE_SUFFIXES = {".csv", ".xlsx"}
SUPPORTED_SUFFIXES = TEXT_SUFFIXES | DOCX_SUFFIXES | TABLE_SUFFIXES


# ===========================================================================
#                        ЗАЩИТА: проверка пути
# ===========================================================================

def _safe_path(raw_path: str) -> Path:
    """Превращает присланную строку в безопасный путь внутри рабочей папки.

    Пошагово:
      1. Отбрасываем пустую строку.
      2. Приклеиваем присланный путь к рабочей папке FILES_ROOT.
         Если пришёл абсолютный путь (C:\\...), Python подставит именно его —
         поэтому дальше идёт обязательная проверка.
      3. resolve() распутывает «..», ярлыки и приводит путь к каноническому
         виду. Без этого шага "..\\..\\Windows\\notes.txt" выглядел бы
         как обычное имя файла.
      4. Сверяем: получившийся путь действительно лежит внутри FILES_ROOT?
         Если нет — отказ.
      5. Проверяем расширение по списку разрешённых.

    Возвращает готовый Path или бросает ValueError с понятным текстом.
    """
    raw_path = str(raw_path).strip()
    if not raw_path:
        raise ValueError("Не указано имя файла (параметр 'path')")

    root = config.FILES_ROOT.resolve()

    # Папка может ещё не существовать (первый запуск) — создаём.
    # parents=True создаст и промежуточные папки, exist_ok=True не ругнётся,
    # если папка уже есть.
    root.mkdir(parents=True, exist_ok=True)

    candidate = (root / raw_path).resolve()

    # is_relative_to отвечает на вопрос «этот путь лежит внутри той папки?».
    if not candidate.is_relative_to(root):
        log.warning("ЗАБЛОКИРОВАН выход за рабочую папку: %r", raw_path)
        raise ValueError(
            f"Доступ разрешён только внутри папки: {root}. "
            f"Путь '{raw_path}' находится за её пределами"
        )

    suffix = candidate.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(
            f"Формат '{suffix or 'без расширения'}' не поддерживается. "
            f"Доступны: {', '.join(sorted(SUPPORTED_SUFFIXES))}"
        )

    return candidate


def _missing_library(name: str, pip_name: str) -> ValueError:
    """Собирает понятное сообщение, если нужная библиотека не установлена."""
    return ValueError(
        f"Для этого формата нужна библиотека {name}. "
        f"Установи её командой:  pip install {pip_name}"
    )


# ===========================================================================
#                        ДЕЙСТВИЕ: создать файл
# ===========================================================================

@register("file_create")
def file_create(params: dict) -> str:
    """Создаёт файл с текстом. params: {"path": "заметка.txt", "content": "..."}

    Если файл уже существует — он будет перезаписан, поэтому в белом списке
    у этого действия стоит always_confirm=True: терять чужой текст молча
    нельзя.

    Как содержимое ложится в разные форматы:
        .txt/.md  — текст как есть;
        .docx     — каждая строка становится отдельным абзацем Word;
        .csv/.xlsx— каждая строка это строка таблицы, столбцы разделяются
                    точкой с запятой, первая строка — заголовки.
                    Пример content: "Товар;Цена\\nХлеб;50\\nМолоко;90"
    """
    path = _safe_path(params.get("path", ""))
    content = str(params.get("content", ""))

    if len(content) > config.MAX_FILE_WRITE_CHARS:
        raise ValueError(
            f"Слишком длинный текст: {len(content)} символов, "
            f"разрешено {config.MAX_FILE_WRITE_CHARS}"
        )

    # Если попросили создать файл во вложенной папке — создаём и её.
    path.parent.mkdir(parents=True, exist_ok=True)

    suffix = path.suffix.lower()

    if suffix in TEXT_SUFFIXES:
        # encoding="utf-8" обязателен: без него Windows запишет русский текст
        # в устаревшей кодировке, и файл откроется «кракозябрами».
        path.write_text(content, encoding="utf-8")

    elif suffix in DOCX_SUFFIXES:
        try:
            from docx import Document  # библиотека python-docx
        except ImportError:
            raise _missing_library("python-docx", "python-docx")

        document = Document()
        for line in content.split("\n"):
            document.add_paragraph(line)
        document.save(path)

    elif suffix in TABLE_SUFFIXES:
        frame = _text_to_table(content)
        if suffix == ".csv":
            # sep=";" — Excel на русской Windows ждёт именно точку с запятой.
            # encoding="utf-8-sig" добавляет метку, по которой Excel понимает,
            # что внутри UTF-8, и не портит русские буквы.
            frame.to_csv(path, sep=";", index=False, encoding="utf-8-sig")
        else:
            frame.to_excel(path, index=False)

    log.info("Создан файл: %s", path)
    return f"Файл '{path.name}' создан"


def _text_to_table(content: str):
    """Превращает текст со строками «а;б;в» в таблицу pandas.

    Вынесено в отдельную функцию, чтобы file_create оставался читаемым.
    """
    try:
        import pandas as pd
    except ImportError:
        raise _missing_library("pandas", "pandas openpyxl")

    # Разбираем текст: непустые строки → списки ячеек.
    rows = [line.split(";") for line in content.split("\n") if line.strip()]

    if not rows:
        raise ValueError("Для таблицы нужен текст: первая строка — заголовки")

    header, data = rows[0], rows[1:]
    return pd.DataFrame(data, columns=header)


# ===========================================================================
#                        ДЕЙСТВИЕ: прочитать файл
# ===========================================================================

@register("file_read")
def file_read(params: dict) -> str:
    """Читает файл и возвращает его содержимое. params: {"path": "заметка.txt"}

    Длинный текст обрезается до config.MAX_FILE_READ_CHARS: колонке
    всё равно нечего делать с десятью страницами — она их зачитает вслух.
    """
    path = _safe_path(params.get("path", ""))

    if not path.exists():
        raise ValueError(f"Файл '{path.name}' не найден в рабочей папке")

    if not path.is_file():
        raise ValueError(f"'{path.name}' — это папка, а не файл")

    suffix = path.suffix.lower()

    if suffix in TEXT_SUFFIXES:
        # errors="replace" — если файл вдруг в другой кодировке, программа
        # не упадёт, а покажет непонятные символы вместо части текста.
        text = path.read_text(encoding="utf-8", errors="replace")

    elif suffix in DOCX_SUFFIXES:
        try:
            from docx import Document
        except ImportError:
            raise _missing_library("python-docx", "python-docx")

        document = Document(path)
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)

    else:  # .csv или .xlsx
        try:
            import pandas as pd
        except ImportError:
            raise _missing_library("pandas", "pandas openpyxl")

        frame = pd.read_csv(path, sep=";") if suffix == ".csv" else pd.read_excel(path)
        # to_string() рисует таблицу текстом — читаемо и в логе, и вслух.
        text = frame.to_string(index=False)

    if len(text) > config.MAX_FILE_READ_CHARS:
        text = text[: config.MAX_FILE_READ_CHARS] + "\n... (текст обрезан)"

    log.info("Прочитан файл: %s (%s символов)", path, len(text))

    if not text.strip():
        return f"Файл '{path.name}' пустой"

    return text


# ===========================================================================
#                     ДЕЙСТВИЕ: переименовать файл
# ===========================================================================

@register("file_rename")
def file_rename(params: dict) -> str:
    """Переименовывает файл. params: {"path": "старое.txt", "new_name": "новое.txt"}

    new_name — именно ИМЯ, без папок: переименование не должно превращаться
    в способ переместить файл куда-нибудь в системную папку.
    """
    path = _safe_path(params.get("path", ""))

    new_name = str(params.get("new_name", "")).strip()
    if not new_name:
        raise ValueError("Не указано новое имя (параметр 'new_name')")

    # Path(new_name).name отрезает всё, что похоже на путь:
    # из "..\\..\\Windows\\evil.txt" останется "evil.txt".
    if Path(new_name).name != new_name:
        raise ValueError("Новое имя не должно содержать путь — только имя файла")

    if not path.exists():
        raise ValueError(f"Файл '{path.name}' не найден в рабочей папке")

    # Новый путь тоже проходит полную проверку (папка + расширение).
    target = _safe_path(str(path.parent.relative_to(config.FILES_ROOT.resolve()) / new_name))

    if target.exists():
        raise ValueError(f"Файл '{new_name}' уже существует — переименование отменено")

    path.rename(target)

    log.info("Переименован файл: %s -> %s", path.name, target.name)
    return f"Файл '{path.name}' переименован в '{target.name}'"


# ===========================================================================
#                ДЕЙСТВИЕ: удалить файл (всегда с подтверждением)
# ===========================================================================

@register("file_delete")
def file_delete(params: dict) -> str:
    """Удаляет файл. params: {"path": "заметка.txt"}

    Самое опасное действие в проекте, поэтому оно защищено дважды:
      1. В белом списке стоит always_confirm=True — окно «Разрешить»
         появится ВСЕГДА, даже если модель прислала needs_confirmation:false.
      2. Удалять можно только внутри рабочей папки (общая проверка _safe_path).

    Сюда управление попадает уже ПОСЛЕ твоего клика «Разрешить» —
    об этом заботится dispatcher.py, здесь никаких проверок согласия нет.

    Заметка на будущее: файл удаляется насовсем, мимо Корзины. Если захочешь
    в Корзину — установи `pip install send2trash` и замени path.unlink()
    на send2trash.send2trash(str(path)).
    """
    path = _safe_path(params.get("path", ""))

    if not path.exists():
        raise ValueError(f"Файл '{path.name}' не найден в рабочей папке")

    if not path.is_file():
        raise ValueError(f"'{path.name}' — это папка. Удаление папок запрещено")

    path.unlink()

    log.warning("УДАЛЁН файл: %s", path)
    return f"Файл '{path.name}' удалён"
