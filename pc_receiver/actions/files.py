# -*- coding: utf-8 -*-
"""
files.py — действия с файлами: список, создать, прочитать, переименовать, удалить.

ГДЕ работает: на всём компьютере. Любые диски, любые папки, включая
C:\\Windows. Запретных путей нет. Короткое имя («заметка.txt») попадёт
в папку из config.DEFAULT_FILES_DIR, полный путь («D:\\Игры\\save.txt») —
ровно туда, куда указан.

С ЧЕМ работает — тут разница между «посмотреть» и «изменить»:

    ЧИТАТЬ можно что угодно. Никакого списка расширений: .json, .log,
    .ini, .py, .xml, .bat — всё это обычный текст, он читается.
    Картинки, программы и архивы содержимым не выдаются (там не текст) —
    вместо него приходит описание файла: размер и дата.

    ИЗМЕНЯТЬ можно только документы из списка EDITABLE_SUFFIXES:
    .txt, .md, .docx, .csv, .xlsx. Это и есть та самая защита —
    создать .bat со зловредной командой или снести .dll не получится.

КОГДА спрашивает: любое ИЗМЕНЕНИЕ (создать, переименовать, удалить)
помечено в белом списке как always_confirm=True, поэтому окно
«Разрешить» появляется всегда. Чтение и просмотр папок — без окна.
Для системных папок Windows окно рисует красное предупреждение
(список — config.SENSITIVE_FOLDERS).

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
TEXT_SUFFIXES = {".txt", ".md"}
DOCX_SUFFIXES = {".docx"}          # Word, нужен python-docx
TABLE_SUFFIXES = {".csv", ".xlsx"}  # таблицы, нужен pandas

# ===========================================================================
#  ★ СПИСОК ФОРМАТОВ, КОТОРЫЕ МОЖНО СОЗДАВАТЬ И УДАЛЯТЬ
#
#  Касается ТОЛЬКО изменения файлов: file_create, file_rename, file_delete.
#  На чтение не влияет — читать можно любой текстовый файл, см. ниже.
#
#  Именно этот список не даёт колонке создать .bat со зловредной командой,
#  переписать .exe установленной программы или снести .dll из системы.
#
#  Добавлять сюда .exe, .bat, .cmd, .ps1 не стоит: запускать программы
#  и так можно действием run_program (оно спрашивает разрешение),
#  а вот создавать их голосом незачем.
# ===========================================================================
EDITABLE_SUFFIXES = TEXT_SUFFIXES | DOCX_SUFFIXES | TABLE_SUFFIXES


# Форматы, которые заведомо не текст. Их даже не пробуем открывать —
# сразу отвечаем описанием файла (размер, дата изменения).
BINARY_SUFFIXES = {
    ".exe", ".dll", ".sys", ".msi", ".bin", ".iso", ".pyc",
    ".zip", ".rar", ".7z", ".gz", ".tar", ".cab",
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".ico", ".webp", ".psd",
    ".mp3", ".wav", ".flac", ".ogg", ".mp4", ".avi", ".mkv", ".mov",
    ".pdf", ".ttf", ".otf", ".db", ".sqlite", ".lnk",
}

# Кодировки, которыми пробуем прочитать текст, по порядку.
# utf-8 — современный стандарт; cp1251 — старая русская кодировка Windows,
# в ней сохранены многие .txt и .ini, созданные давно.
TEXT_ENCODINGS = ("utf-8", "cp1251")

# Сколько байт файла читаем максимум. Даже у гигантского лога нам нужно
# только начало: колонка всё равно зачитывает вслух пару абзацев.
READ_CHUNK_BYTES = 1024 * 1024  # 1 МБ


def _check_editable(path: Path) -> None:
    """Проверяет, можно ли ИЗМЕНЯТЬ файл с таким расширением.

    Ничего не возвращает: либо молча пропускает, либо бросает ValueError.
    Вызывается из file_create, file_rename и file_delete — чтобы правило
    было одно и его нельзя было обойти через какое-то одно действие.

    В file_read эта проверка НЕ вызывается: читать можно что угодно.
    """
    suffix = path.suffix.lower()

    if suffix not in EDITABLE_SUFFIXES:
        raise ValueError(
            f"Файлы формата '{suffix or 'без расширения'}' изменять нельзя. "
            f"Создавать, переименовывать и удалять можно только: "
            f"{', '.join(sorted(EDITABLE_SUFFIXES))}. "
            f"Прочитать такой файл можно (file_read), открыть программой — "
            f"open_path, запустить — run_program"
        )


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
    _check_editable(path)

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
#              ЧТЕНИЕ: определить, текст это или нет
# ===========================================================================

def _read_as_text(path: Path) -> str | None:
    """Пробует прочитать файл как текст.

    Возвращает текст или None, если внутри не текст (картинка, программа,
    архив с незнакомым расширением). None — это не ошибка: вызывающий код
    просто покажет описание файла вместо содержимого.

    Как определяется «не текст»: в двоичных файлах почти всегда есть
    нулевые байты (\\x00), а в тексте их не бывает никогда. Это простой
    и надёжный признак, тем же способом пользуются архиваторы и Git.
    """
    # Читаем не весь файл, а только начало: у лога на 2 ГБ нам нужны
    # первые строки, а не всё содержимое в памяти.
    with path.open("rb") as file:
        chunk = file.read(READ_CHUNK_BYTES)

    if b"\x00" in chunk:
        return None

    for encoding in TEXT_ENCODINGS:
        try:
            return chunk.decode(encoding)
        except UnicodeDecodeError:
            # Не эта кодировка — пробуем следующую.
            continue

    # Ни одна кодировка не подошла — считаем файл двоичным.
    return None


def _describe_file(path: Path) -> str:
    """Возвращает описание файла вместо содержимого.

    Нужно для картинок, программ и архивов: зачитывать их вслух
    бессмысленно, а вот узнать размер и дату — полезно.
    """
    info = path.stat()
    changed = datetime.fromtimestamp(info.st_mtime)

    return (
        f"Файл '{path.name}' — не текстовый ({path.suffix or 'без расширения'}). "
        f"Размер: {describe_size(info.st_size)}, "
        f"изменён: {changed:%d.%m.%Y %H:%M}. "
        f"Открыть его подходящей программой: действие open_path"
    )


# ===========================================================================
#                        ДЕЙСТВИЕ: прочитать файл
# ===========================================================================

@register("file_read")
def file_read(params: dict) -> str:
    """Читает файл и возвращает содержимое. params: {"path": "настройки.json"}

    ЧИТАТЬ МОЖНО ЧТО УГОДНО: любой файл в любой папке компьютера.
    Списка разрешённых расширений здесь нет намеренно — иначе пришлось бы
    бесконечно дописывать в него .json, .log, .ini, .py, .xml и так далее.
    Чтение ничего не портит, поэтому и окно подтверждения не показывается.

    Формат определяется сам:
        .docx        — текст абзацев через python-docx;
        .csv/.xlsx   — таблица через pandas;
        картинки,
        программы,
        архивы       — содержимое не выдаётся (это не текст), вместо него
                       приходит описание: размер и дата изменения;
        всё прочее   — читается как текст, кодировка подбирается сама
                       (utf-8, затем старая русская cp1251).
    """
    path = resolve_path(params.get("path", ""))

    if not path.exists():
        raise ValueError(f"Файл '{path}' не найден")

    if not path.is_file():
        raise ValueError(f"'{path.name}' — это папка. Список содержимого: file_list")

    suffix = path.suffix.lower()

    # Заведомо не текст — даже не открываем, сразу описание.
    if suffix in BINARY_SUFFIXES:
        return _describe_file(path)

    if suffix in DOCX_SUFFIXES or suffix in TABLE_SUFFIXES:
        # Word и таблицы читаются целиком, поэтому для них ограничение
        # по размеру остаётся: библиотека загрузит файл в память.
        size = path.stat().st_size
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
        # Любой другой файл пробуем прочитать как текст: .json, .log, .ini,
        # .py, .xml, .bat и всё остальное. Если внутри окажется не текст —
        # вернём описание файла вместо мусора на экране.
        text = _read_as_text(path)
        if text is None:
            return _describe_file(path)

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
    _check_editable(path)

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

    # Новое имя проверяем отдельно! Иначе переименованием «заметка.txt»
    # в «вирус.bat» можно было бы обойти список форматов и получить
    # исполняемый файл в обход всех правил.
    _check_editable(target)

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

    Удалить можно документ в любой папке компьютера — но только документ:
    расширение проверяется по SUPPORTED_SUFFIXES, поэтому снести .exe
    или .dll этим действием не получится.

    Защита от случайного удаления:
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
    _check_editable(path)

    if not path.exists():
        raise ValueError(f"Файл '{path}' не найден")

    if not path.is_file():
        raise ValueError(f"'{path.name}' — это папка. Удаление папок запрещено")

    path.unlink()

    log.warning("УДАЛЁН файл: %s", path)
    return f"Файл '{path.name}' удалён"
