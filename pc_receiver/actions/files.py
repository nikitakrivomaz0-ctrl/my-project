# -*- coding: utf-8 -*-
"""
files.py — действия с файлами: список, создать, прочитать, переименовать, удалить.

ДОСТУП: весь компьютер. Любые диски, любые папки, любые форматы.
Короткое имя («заметка.txt») попадёт в папку из config.DEFAULT_FILES_DIR,
полный путь («D:\\Игры\\сейвы\\save.txt») — ровно туда, куда указан.

Запретных папок нет. Тормозом служит не список путей, а подтверждение:
любое ИЗМЕНЕНИЕ (создать, переименовать, удалить) помечено в белом списке
как always_confirm=True, поэтому окно «Разрешить» появляется всегда.
Чтение и просмотр папок идут без окна — они ничего не портят.

Для системных папок Windows окно дополнительно рисует красное
предупреждение (список папок — config.SENSITIVE_FOLDERS).

Форматы:
    .docx             — документы Word, через python-docx
    .csv, .xlsx       — таблицы, через pandas (+ openpyxl)
    всё остальное     — как обычный текст

Библиотеки импортируются внутри функций («ленивый импорт»), поэтому
приёмник запускается даже без установленных pandas и python-docx.
"""

import logging
from datetime import datetime
from pathlib import Path

import config

from .paths import describe_size, resolve_path
from .registry import register

log = logging.getLogger(__name__)

# Форматы, которые нужно открывать особым способом, а не как текст.
DOCX_SUFFIXES = {".docx"}
TABLE_SUFFIXES = {".csv", ".xlsx"}

# Расширения, которые точно не текст. Их бессмысленно зачитывать вслух,
# поэтому вместо содержимого вернём описание файла (размер, дата).
BINARY_SUFFIXES = {
    ".exe", ".dll", ".msi", ".zip", ".rar", ".7z", ".iso",
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".ico", ".webp",
    ".mp3", ".wav", ".flac", ".mp4", ".avi", ".mkv", ".mov",
    ".pdf", ".pyc", ".bin", ".dat", ".db",
}


def _missing_library(name: str, pip_name: str) -> ValueError:
    """Собирает понятное сообщение, если нужная библиотека не установлена."""
    return ValueError(
        f"Для этого формата нужна библиотека {name}. "
        f"Установи её командой:  pip install {pip_name}"
    )


# ===========================================================================
#                    ДЕЙСТВИЕ: показать содержимое папки
# ===========================================================================

@register("file_list")
def file_list(params: dict) -> str:
    """Показывает, что лежит в папке. params: {"path": "загрузки"}

    Нужно, чтобы колонка могла осмотреться: «что у меня в загрузках?»
    Папки идут первыми, у файлов показывается размер.
    """
    path = resolve_path(params.get("path", "."))

    if not path.exists():
        raise ValueError(f"Папка '{path}' не найдена")

    if not path.is_dir():
        raise ValueError(f"'{path.name}' — это файл, а не папка")

    folders, files = [], []

    # iterdir() перебирает содержимое папки. Внутрь вложенных папок
    # не заходим — иначе на диске C: ответ собирался бы минутами.
    for item in sorted(path.iterdir(), key=lambda p: p.name.lower()):
        try:
            if item.is_dir():
                folders.append(f"[папка] {item.name}")
            else:
                files.append(f"{item.name} ({describe_size(item.stat().st_size)})")
        except OSError:
            # Файл может быть занят другой программой или недоступен —
            # пропускаем его, но не роняем весь список.
            continue

    entries = folders + files
    if not entries:
        return f"Папка '{path}' пустая"

    # Ограничиваем длину: в папке может быть несколько тысяч файлов.
    shown = entries[:60]
    answer = f"В папке {path} — {len(entries)} объектов:\n" + "\n".join(shown)

    if len(entries) > len(shown):
        answer += f"\n... и ещё {len(entries) - len(shown)}"

    log.info("Показано содержимое папки: %s (%s объектов)", path, len(entries))
    return answer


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
        .docx     — каждая строка становится отдельным абзацем Word;
        .csv/.xlsx— строка = строка таблицы, столбцы через точку с запятой,
                    первая строка — заголовки.
                    Пример: "Товар;Цена\\nХлеб;50\\nМолоко;90"
        остальные — текст как есть.
    """
    path = resolve_path(params.get("path", ""))
    content = str(params.get("content", ""))

    if len(content) > config.MAX_FILE_WRITE_CHARS:
        raise ValueError(
            f"Слишком длинный текст: {len(content)} символов, "
            f"разрешено {config.MAX_FILE_WRITE_CHARS}"
        )

    # Если попросили создать файл во вложенной папке — создаём и её.
    path.parent.mkdir(parents=True, exist_ok=True)

    suffix = path.suffix.lower()

    if suffix in DOCX_SUFFIXES:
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

    else:
        # encoding="utf-8" обязателен: без него Windows запишет русский текст
        # в устаревшей кодировке, и файл откроется «кракозябрами».
        path.write_text(content, encoding="utf-8")

    log.info("Создан файл: %s", path)
    return f"Файл создан: {path}"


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
    """Читает файл и возвращает содержимое. params: {"path": "заметка.txt"}

    Читать можно откуда угодно, включая системные папки: чтение ничего
    не портит. Ограничения только практические — размер файла и длина
    ответа, потому что колонка зачитывает его вслух.
    """
    path = resolve_path(params.get("path", ""))

    if not path.exists():
        raise ValueError(f"Файл '{path}' не найден")

    if not path.is_file():
        raise ValueError(f"'{path.name}' — это папка. Список содержимого: file_list")

    size = path.stat().st_size
    suffix = path.suffix.lower()

    # Картинки, музыка, программы — не текст. Вместо мусора на экране
    # возвращаем описание файла.
    if suffix in BINARY_SUFFIXES:
        changed = datetime.fromtimestamp(path.stat().st_mtime)
        return (
            f"Файл '{path.name}' — не текстовый ({suffix}). "
            f"Размер: {describe_size(size)}, изменён: {changed:%d.%m.%Y %H:%M}. "
            f"Открыть его подходящей программой: действие open_path"
        )

    if size > config.MAX_FILE_READ_BYTES:
        raise ValueError(
            f"Файл слишком большой: {describe_size(size)}. "
            f"Предел — {describe_size(config.MAX_FILE_READ_BYTES)}"
        )

    if suffix in DOCX_SUFFIXES:
        try:
            from docx import Document
        except ImportError:
            raise _missing_library("python-docx", "python-docx")

        document = Document(path)
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)

    elif suffix in TABLE_SUFFIXES:
        try:
            import pandas as pd
        except ImportError:
            raise _missing_library("pandas", "pandas openpyxl")

        frame = pd.read_csv(path, sep=";") if suffix == ".csv" else pd.read_excel(path)
        # to_string() рисует таблицу текстом — читаемо и в логе, и вслух.
        text = frame.to_string(index=False)

    else:
        # errors="replace" — если файл вдруг в другой кодировке, программа
        # не упадёт, а покажет непонятные символы вместо части текста.
        text = path.read_text(encoding="utf-8", errors="replace")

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

    new_name — именно ИМЯ, без папок. Переименование меняет название,
    а не перекладывает файл в другое место: так понятнее и предсказуемее.
    """
    path = resolve_path(params.get("path", ""))

    new_name = str(params.get("new_name", "")).strip().strip('"')
    if not new_name:
        raise ValueError("Не указано новое имя (параметр 'new_name')")

    # Path(new_name).name отрезает всё, что похоже на путь:
    # из "..\\..\\Windows\\evil.txt" останется "evil.txt".
    if Path(new_name).name != new_name:
        raise ValueError("Новое имя не должно содержать путь — только имя файла")

    if not path.exists():
        raise ValueError(f"Файл '{path}' не найден")

    target = path.with_name(new_name)

    if target.exists():
        raise ValueError(f"Файл '{new_name}' уже существует — переименование отменено")

    path.rename(target)

    log.info("Переименован файл: %s -> %s", path, target.name)
    return f"Файл '{path.name}' переименован в '{target.name}'"


# ===========================================================================
#                ДЕЙСТВИЕ: удалить файл (всегда с подтверждением)
# ===========================================================================

@register("file_delete")
def file_delete(params: dict) -> str:
    """Удаляет файл. params: {"path": "заметка.txt"}

    Удалить можно файл в любой папке компьютера. Единственный тормоз —
    твой клик, зато он обязателен:
      1. В белом списке стоит always_confirm=True — окно «Разрешить»
         появится ВСЕГДА, даже если модель прислала needs_confirmation:false.
      2. В окне видно полный путь: понятно, что именно удаляется.
      3. Если файл в системной папке Windows — окно покажет красное
         предупреждение об этом.

    Сюда управление попадает уже ПОСЛЕ твоего клика «Разрешить» —
    об этом заботится dispatcher.py, здесь проверок согласия нет.

    Папки не удаляются намеренно: одной командой можно потерять слишком
    много. Если понадобится — это отдельное действие с отдельным правилом.

    Заметка: файл удаляется насовсем, мимо Корзины. Хочешь в Корзину —
    установи `pip install send2trash` и замени path.unlink() на
    send2trash.send2trash(str(path)).
    """
    path = resolve_path(params.get("path", ""))

    if not path.exists():
        raise ValueError(f"Файл '{path}' не найден")

    if not path.is_file():
        raise ValueError(f"'{path.name}' — это папка. Удаление папок запрещено")

    path.unlink()

    log.warning("УДАЛЁН файл: %s", path)
    return f"Файл '{path.name}' удалён"
