# -*- coding: utf-8 -*-
"""
browser.py — YouTube и поиск в браузере.

Действия:
    youtube_play   — «включи <название>»: находит ролик, открывает YouTube
                     в браузере и оставляет ролик НА ПАУЗЕ, наготове
    video_play     — «включи это видео»: запускает то, что открыто
    video_pause    — «поставь на паузу»
    video_close    — «закрой видео»
    youtube_search — «что есть на ютубе про <тема>»: находит несколько
                     роликов и просто перечисляет их, ничего не открывая
    browser_search — «найди в интернете <запрос>»: открывает страницу
                     поисковика в браузере

ЗАМЫСЕЛ «НАЙТИ ЗАРАНЕЕ, ВКЛЮЧИТЬ ПОТОМ».
Поиск ролика занимает время, а начать смотреть хочется сразу. Поэтому
«включи такое-то видео» ищет ролик фоном и оставляет его открытым
на паузе. Пока ты идёшь к экрану, всё готово: садишься, говоришь
«включи это видео» — и оно идёт с самого начала.
Сам браузер живёт в отдельном файле browser_session.py.

ПОЧЕМУ ПОИСК И ПРОСМОТР РАЗДЕЛЕНЫ.
В исходном плане стояло «через Playwright, headless=True». Headless
означает «браузер работает невидимо, без окна» — в таком браузере
невозможно ни смотреть видео, ни слышать звук. Поэтому работа поделена
на два шага:
    1. ПОИСК идёт невидимо и быстро — нужен только адрес ролика;
    2. НАЙДЕННОЕ открывается в видимом браузере, на паузе — там ты
       его и смотришь, когда скажешь.

КАК ИЩЕТСЯ РОЛИК — два способа, один за другим.
    Способ 1 (основной): обычный запрос страницы результатов YouTube
    и разбор её содержимого. Работает мгновенно, ничего устанавливать
    не нужно, всё на стандартной библиотеке Python.

    Способ 2 (запасной): настоящий браузер Playwright в невидимом
    режиме. Включается сам, если первый способ ничего не нашёл —
    например, YouTube поменял разметку страницы. Нужна установка:
        pip install playwright
        playwright install chromium

Первый способ покрывает почти все случаи, второй — страховка.

МЕСТО ПОД BROWSER-USE НА БУДУЩЕЕ.
Библиотека browser-use водит браузер с помощью отдельной языковой
модели. Для поиска ролика по названию она избыточна: нужен второй ключ
к ИИ, деньги за запросы и секунд десять времени. Она пригодится для
сложных задач вроде «зайди в личный кабинет и скачай счёт за апрель» —
тогда добавь файл actions/browser_agent.py по образцу этого модуля,
здесь ничего менять не придётся.
"""

import json
import logging
import os
import re
import sys
import urllib.parse
import urllib.request

import config

from .browser_session import SESSION, BrowserNotInstalled
from .registry import register

log = logging.getLogger(__name__)


# Заголовки, с которыми ходим на YouTube.
# User-Agent — представляемся обычным браузером, иначе в ответ приходит
# упрощённая страница без результатов.
# Cookie CONSENT — сразу отвечаем «согласен» на окно про cookies,
# которое YouTube показывает в Европе вместо результатов поиска.
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
    "Cookie": "CONSENT=YES+cb",
}

YOUTUBE_SEARCH_URL = "https://www.youtube.com/results?search_query={query}"
YOUTUBE_WATCH_URL = "https://www.youtube.com/watch?v={video_id}"

# Идентификатор ролика на YouTube — всегда ровно 11 символов:
# латинские буквы, цифры, дефис и подчёркивание.
VIDEO_ID_PATTERN = re.compile(r'"videoId":"([\w-]{11})"')

# Название ролика лежит в разметке вот так:
#   "title":{"runs":[{"text":"Название ролика"}
TITLE_PATTERN = re.compile(r'"title":\{"runs":\[\{"text":"(.*?)"\}')


class Video:
    """Один найденный ролик: название и адрес."""

    def __init__(self, video_id: str, title: str):
        self.video_id = video_id
        self.title = title

    @property
    def url(self) -> str:
        return YOUTUBE_WATCH_URL.format(video_id=self.video_id)


# ===========================================================================
#                     СПОСОБ 1: обычный запрос страницы
# ===========================================================================

def _fetch_search_page(query: str) -> str:
    """Скачивает страницу результатов поиска YouTube как обычный текст."""
    url = YOUTUBE_SEARCH_URL.format(query=urllib.parse.quote(query))

    request = urllib.request.Request(url, headers=BROWSER_HEADERS)

    with urllib.request.urlopen(request, timeout=config.BROWSER_TIMEOUT_SEC) as response:
        # errors="replace" — страница огромная, и одна битая буква
        # не должна ронять весь разбор.
        return response.read().decode("utf-8", errors="replace")


def _decode_title(raw_title: str) -> str:
    """Превращает название из вида разметки в читаемый текст.

    В странице русские буквы записаны как \\u0410\\u0411 — это способ
    JSON хранить любые символы. json.loads разворачивает их обратно.
    """
    try:
        return json.loads(f'"{raw_title}"')
    except json.JSONDecodeError:
        # Не разобралось — отдаём как есть, лучше кривое название,
        # чем никакого.
        return raw_title


def _parse_videos(html: str, limit: int) -> list[Video]:
    """Достаёт ролики из скачанной страницы.

    Как устроено: страница YouTube — это одна огромная строка, внутри
    которой описание каждого ролика начинается со слова "videoRenderer".
    Разрезаем страницу по этому слову и в каждом куске ищем номер ролика
    и его название.

    Обрезка chunk[:3000] важна: без неё поиск названия мог бы уехать
    в следующий ролик и склеить чужое имя с чужим адресом.
    """
    videos: list[Video] = []
    seen: set[str] = set()

    for chunk in html.split('"videoRenderer":')[1:]:
        head = chunk[:3000]

        id_match = VIDEO_ID_PATTERN.search(head)
        if not id_match:
            continue

        video_id = id_match.group(1)
        if video_id in seen:
            # YouTube иногда повторяет ролик в разных блоках страницы.
            continue

        title_match = TITLE_PATTERN.search(head)
        title = _decode_title(title_match.group(1)) if title_match else "без названия"

        seen.add(video_id)
        videos.append(Video(video_id, title))

        if len(videos) >= limit:
            break

    return videos


# ===========================================================================
#                   СПОСОБ 2: запасной, настоящий браузер
# ===========================================================================

def _search_with_playwright(query: str, limit: int) -> list[Video]:
    """Ищет ролики настоящим браузером в невидимом режиме.

    Запускается, только если первый способ ничего не нашёл. Медленнее
    (несколько секунд) и требует установки, зато не зависит от того,
    как именно YouTube записал данные внутри страницы.
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise RuntimeError(
            "не установлен Playwright. Установи его двумя командами: "
            "pip install playwright, затем playwright install chromium"
        )

    url = YOUTUBE_SEARCH_URL.format(query=urllib.parse.quote(query))
    videos: list[Video] = []

    log.info("Пробую запасной способ поиска (Playwright)")

    with sync_playwright() as playwright:
        # headless=True — окна браузера не видно, оно и не нужно:
        # мы всего лишь читаем список результатов.
        browser = playwright.chromium.launch(
            headless=True,
            # Путь к Chromium из настроек; пусто = «найди сам».
            **({"executable_path": config.BROWSER_EXECUTABLE}
               if config.BROWSER_EXECUTABLE else {}),
        )
        try:
            page = browser.new_page(extra_http_headers={"Accept-Language": "ru-RU,ru"})
            page.goto(url, timeout=config.BROWSER_TIMEOUT_SEC * 1000)

            # Ждём, пока на странице появятся ссылки на ролики.
            page.wait_for_selector("a#video-title", timeout=config.BROWSER_TIMEOUT_SEC * 1000)

            for element in page.query_selector_all("a#video-title")[:limit]:
                href = element.get_attribute("href") or ""
                title = (element.get_attribute("title") or "").strip()

                # Из ссылки вида /watch?v=XXXXXXXXXXX достаём сам номер.
                match = re.search(r"v=([\w-]{11})", href)
                if match:
                    videos.append(Video(match.group(1), title or "без названия"))
        finally:
            # Браузер закрываем в любом случае, даже если что-то упало —
            # иначе в памяти останется висеть невидимый Chromium.
            browser.close()

    return videos


# ===========================================================================
#                        ОБЩИЙ ПОИСК И ОТКРЫТИЕ
# ===========================================================================

def _search_youtube(query: str, limit: int) -> list[Video]:
    """Ищет ролики: сначала быстрым способом, при неудаче — браузером."""
    query = str(query).strip()

    if not query:
        raise ValueError("Не указано, что искать (параметр 'query')")

    try:
        html = _fetch_search_page(query)
        videos = _parse_videos(html, limit)

        if videos:
            log.info("Найдено роликов быстрым способом: %s", len(videos))
            return videos

        # Страница пришла, но роликов в ней нет — скорее всего YouTube
        # поменял разметку.
        reason = "YouTube вернул страницу без результатов"

    except OSError as error:
        # Нет интернета, YouTube не отвечает или отказался разговаривать
        # с программой (бывает, если он принял нас за робота). Последний
        # случай как раз лечится настоящим браузером, поэтому не сдаёмся
        # сразу, а идём к запасному способу.
        reason = f"страница не скачалась ({error})"

    log.warning("Быстрый поиск не сработал: %s. Пробую Playwright", reason)

    try:
        return _search_with_playwright(query, limit)
    except RuntimeError as playwright_error:
        # Оба способа не сработали. Показываем обе причины разом,
        # иначе непонятно, чинить интернет или ставить библиотеку.
        raise RuntimeError(
            f"Поиск не удался. Быстрый способ: {reason}. "
            f"Запасной способ: {playwright_error}"
        )


def _open_in_browser(url: str) -> None:
    """Открывает адрес в браузере, который стоит у тебя по умолчанию.

    os.startfile — то же самое, что двойной клик по ссылке.
    Отдельная функция, чтобы место запуска было одно на весь модуль.
    """
    if sys.platform != "win32":
        raise RuntimeError(f"Реализовано для Windows. Здесь бы открылось: {url}")

    os.startfile(url)  # type: ignore[attr-defined]  (есть только в Windows)


# ===========================================================================
#                             ДЕЙСТВИЯ
# ===========================================================================

@register("youtube_play")
def youtube_play(params: dict) -> str:
    """Находит ролик и открывает его НА ПАУЗЕ. params: {"query": "Кино Группа крови"}

    Как это выглядит со стороны:
        — «включи Кино Группа крови»
        — колонка молча находит ролик, открывает браузер, заходит
          на YouTube и оставляет ролик наготове, на паузе;
        — ты садишься и говоришь «включи это видео» — ролик пошёл.

    Смысл в том, что поиск занимает время, а начать смотреть хочется
    сразу. Пока ты идёшь к экрану, всё уже открыто.

    Если Playwright не установлен, действие ведёт себя по-старому:
    открывает ролик в обычном браузере, и он сразу начинает играть.
    Переключатель режима — OPEN_VIDEO_PAUSED в config.py.
    """
    query = str(params.get("query", "")).strip()

    # Ищем только первый результат: для «включи такую-то песню»
    # остальные не нужны, а поиск отработает чуть быстрее.
    videos = _search_youtube(query, limit=1)

    if not videos:
        raise ValueError(f"На YouTube ничего не нашлось по запросу '{query}'")

    video = videos[0]
    log.info("Нашёл ролик: %s (%s)", video.title, video.url)

    # Простой режим: открыть ссылку и всё, ролик заиграет сам.
    if not config.OPEN_VIDEO_PAUSED:
        _open_in_browser(video.url)
        return f"Включаю: {video.title}"

    # Режим паузы: открываем в управляемом браузере.
    try:
        SESSION.open_video(video.url, video.title)
    except BrowserNotInstalled as error:
        # Playwright нет — не отказываемся совсем, а открываем как раньше.
        # Лучше играющий ролик, чем ничего.
        log.warning("Режим паузы недоступен: %s", error)
        _open_in_browser(video.url)
        return (
            f"Включаю: {video.title}. "
            f"Чтобы ролик открывался на паузе, {error}"
        )

    return f"Нашёл «{video.title}», открыл на паузе. Скажи «включи это видео»"


# ===========================================================================
#            УПРАВЛЕНИЕ ОТКРЫТЫМ РОЛИКОМ: включить, пауза, закрыть
# ===========================================================================

@register("video_play")
def video_play(params: dict) -> str:
    """Включает открытый ролик. Это и есть «включи это видео».

    Работает с тем роликом, который до этого открыл youtube_play —
    браузер остаётся живым между командами, поэтому включить можно
    хоть через час.
    """
    if not SESSION.has_video():
        raise ValueError(
            "Сейчас ничего не открыто. Сначала попроси что-нибудь включить, "
            "например «включи Кино Группа крови»"
        )

    return SESSION.play()


@register("video_pause")
def video_pause(params: dict) -> str:
    """Ставит открытый ролик на паузу. «Поставь на паузу», «стоп»."""
    if not SESSION.has_video():
        raise ValueError("Сейчас ничего не открыто")

    return SESSION.pause()


@register("video_close")
def video_close(params: dict) -> str:
    """Закрывает управляемый браузер вместе с роликом. «Закрой видео»."""
    return SESSION.close()


@register("youtube_search")
def youtube_search(params: dict) -> str:
    """Ищет ролики и перечисляет их. params: {"query": "рецепт борща"}

    Ничего не открывает — только рассказывает, что нашлось. Нужно для
    «что есть на ютубе про...», когда хочется сначала выбрать.
    """
    query = str(params.get("query", "")).strip()

    videos = _search_youtube(query, limit=config.YOUTUBE_MAX_RESULTS)

    if not videos:
        raise ValueError(f"На YouTube ничего не нашлось по запросу '{query}'")

    # Нумерованный список: колонке удобно зачитать, а тебе — выбрать
    # и сказать «включи второе».
    lines = [f"Нашёл по запросу «{query}»:"]
    for number, video in enumerate(videos, start=1):
        lines.append(f"{number}. {video.title}")
        lines.append(f"   {video.url}")

    return "\n".join(lines)


@register("browser_search")
def browser_search(params: dict) -> str:
    """Ищет в интернете и открывает результаты. params: {"query": "погода в Москве"}

    Какой поисковик использовать, задаётся в config.py (SEARCH_URL).
    """
    query = str(params.get("query", "")).strip()

    if not query:
        raise ValueError("Не указано, что искать (параметр 'query')")

    # quote превращает пробелы и русские буквы в вид, понятный адресной
    # строке: «погода в Москве» → «%D0%BF%D0%BE%D0%B3...».
    url = config.SEARCH_URL.format(query=urllib.parse.quote(query))

    log.info("Открываю поиск: %s", url)
    _open_in_browser(url)

    return f"Ищу «{query}» в браузере"
