# -*- coding: utf-8 -*-
"""
browser_session.py — живой браузер, которым колонка управляет.

ЗАЧЕМ ЭТОТ ФАЙЛ.
Просто открыть ссылку мало. Нужно, чтобы ролик открылся НА ПАУЗЕ и ждал,
пока ты не скажешь «включи это видео». А значит, браузером надо управлять:
нажимать паузу, нажимать воспроизведение. Для этого браузер должен
оставаться живым между командами — открыли сейчас, включили через час.

Здесь и живёт этот единственный на всю программу браузер.

ГЛАВНАЯ СЛОЖНОСТЬ — ПОТОКИ.
Playwright устроен так, что все обращения к браузеру должны идти
из ОДНОГО потока — того самого, в котором браузер был запущен.
А наш приёмник обрабатывает каждую команду в отдельном потоке.

Решение то же, что и у окон подтверждения (см. security/confirm.py):
у браузера свой личный поток и очередь заданий.

    1. Команда из любого потока кладёт задание в очередь и засыпает.
    2. Поток браузера берёт задание, выполняет его, кладёт результат.
    3. Спящий поток просыпается и забирает результат.

Так браузер всегда видит обращения из одного потока и не ломается.

КАК ПОЛУЧАЕТСЯ ПАУЗА.
Chromium запускается с настройкой autoplay-policy — она запрещает
страницам включать видео самим, без действий человека. YouTube
открывается, ролик готов, но стоит. Звук при этом не успевает пикнуть.

А когда ты говоришь «включи», код нажимает настоящую кнопку
воспроизведения — Playwright умеет кликать по-настоящему, и для
браузера это выглядит как твой собственный клик мышью. Именно поэтому
запрет на самостоятельное включение не мешает: включаешь-то фактически ты.
"""

import logging
import queue
import threading

import config

log = logging.getLogger(__name__)


# Настройки, с которыми запускается браузер.
CHROMIUM_ARGS = [
    # ★ Главная строчка всего файла: страницам запрещено включать видео
    # самостоятельно. Благодаря ей ролик и открывается на паузе.
    "--autoplay-policy=document-user-activation-required",

    # Убирает признак «браузером управляет программа». Без этого YouTube
    # иногда просит доказать, что ты не робот.
    "--disable-blink-features=AutomationControlled",
]

# Видно ли окно браузера. False — окно на экране, так и должно быть:
# иначе ролик не посмотреть. True ставится только в проверках кода,
# когда экрана нет вовсе.
HEADLESS = False

# Сколько ждать выполнения задания в браузере, секунд.
OPEN_TIMEOUT = 90    # открытие страницы, первый запуск браузера долгий
SHORT_TIMEOUT = 30   # нажать паузу, нажать воспроизведение, закрыть


class BrowserNotInstalled(RuntimeError):
    """Playwright не установлен. Отдельный вид ошибки, чтобы вызывающий
    код мог поступить иначе — например, открыть ссылку обычным способом."""


class BrowserSession:
    """Единственный управляемый браузер программы.

    Пользоваться из любого потока — все методы сами перекладывают работу
    в поток браузера.
    """

    def __init__(self):
        # Очередь заданий для потока браузера.
        self._jobs: queue.Queue = queue.Queue()

        # Замок, чтобы две одновременные команды не запустили два потока.
        self._start_lock = threading.Lock()
        self._thread: threading.Thread | None = None

        # ↓↓↓ Всё, что ниже, трогает ТОЛЬКО поток браузера. ↓↓↓
        self._playwright = None
        self._context = None
        self._page = None

        # Что сейчас открыто — нужно, чтобы отвечать «включаю такой-то ролик».
        self.current_title = ""
        self.current_url = ""

    # -- Часть, вызываемая ИЗ ЛЮБОГО потока ---------------------------------

    @staticmethod
    def is_available() -> bool:
        """Установлен ли Playwright. Проверка без запуска браузера."""
        try:
            import playwright.sync_api  # noqa: F401
            return True
        except ImportError:
            return False

    def has_video(self) -> bool:
        """Открыт ли сейчас ролик (и не закрыл ли ты браузер вручную)."""
        return bool(self.current_url) and self._thread is not None and self._thread.is_alive()

    def open_video(self, url: str, title: str) -> str:
        """Открывает ролик в браузере и оставляет его на паузе."""
        return self._run(lambda: self._open_video(url, title), OPEN_TIMEOUT)

    def play(self) -> str:
        """Запускает воспроизведение открытого ролика."""
        return self._run(self._play, SHORT_TIMEOUT)

    def pause(self) -> str:
        """Ставит открытый ролик на паузу."""
        return self._run(self._pause, SHORT_TIMEOUT)

    def close(self) -> str:
        """Закрывает браузер. Вызывается и при выходе из программы."""
        if self._thread is None or not self._thread.is_alive():
            return "Браузер и так не запущен"
        return self._run(self._close, SHORT_TIMEOUT)

    # -- Устройство очереди -------------------------------------------------

    def _run(self, job, timeout: int):
        """Передаёт задание в поток браузера и ждёт результата.

        job — маленькая функция без аргументов, которую нужно выполнить
        «там». Всё общение с браузером идёт только через этот метод.
        """
        self._ensure_thread()

        # Коробка для результата и «флажок» готовности — тот же приём,
        # что и в окнах подтверждения.
        box: dict = {}
        done = threading.Event()

        self._jobs.put((job, box, done))

        if not done.wait(timeout):
            raise RuntimeError(
                f"Браузер не ответил за {timeout} секунд. "
                f"Возможно, он завис — попробуй действие video_close"
            )

        if "error" in box:
            # Ошибку, случившуюся в потоке браузера, поднимаем здесь —
            # чтобы диспетчер обработал её как обычно.
            raise box["error"]

        return box["value"]

    def _ensure_thread(self) -> None:
        """Запускает поток браузера, если он ещё не работает."""
        with self._start_lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._loop, name="browser-session", daemon=True
                )
                self._thread.start()
                log.debug("Запущен поток браузера")

    def _loop(self) -> None:
        """Вечный цикл потока браузера: бери задание, выполняй, отвечай."""
        while True:
            job, box, done = self._jobs.get()
            try:
                box["value"] = job()
            except Exception as error:
                box["error"] = error
            finally:
                # Будим того, кто ждёт, что бы ни случилось.
                done.set()

    # -- Часть, работающая ВНУТРИ потока браузера ---------------------------

    def _ensure_browser(self) -> None:
        """Запускает браузер, если он ещё не запущен или его закрыли."""
        # Браузер могли закрыть крестиком — тогда начинаем заново.
        if self._page is not None and not self._page.is_closed():
            return

        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise BrowserNotInstalled(
                "не установлен Playwright. Установи его двумя командами: "
                "pip install playwright, затем playwright install chromium"
            )

        log.info("Запускаю браузер...")

        self._playwright = sync_playwright().start()

        # Папка профиля: в ней браузер хранит cookies и согласия.
        # Благодаря ей окно «принимаете cookies?» появится один раз
        # за всю жизнь, а не при каждом запуске.
        profile_dir = config.BROWSER_PROFILE_DIR
        profile_dir.mkdir(parents=True, exist_ok=True)

        # launch_persistent_context = запустить браузер с этой папкой профиля.
        # headless=False — окно видимое, иначе смотреть было бы нечего.
        # no_viewport=True — обычный размер окна, а не «как в тестах».
        self._context = self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=HEADLESS,
            args=CHROMIUM_ARGS,
            no_viewport=True,
            locale="ru-RU",
            # Путь к самому Chromium. Пустая строка в config.py означает
            # «найди сам» — так обычно и бывает на Windows после
            # playwright install chromium.
            **({"executable_path": config.BROWSER_EXECUTABLE}
               if config.BROWSER_EXECUTABLE else {}),
        )

        # В свежем профиле уже есть одна пустая вкладка — берём её,
        # чтобы не открывать вторую.
        self._page = self._context.pages[0] if self._context.pages else self._context.new_page()

        log.info("Браузер запущен")

    def _video_state(self) -> str | None:
        """Спрашивает у страницы, что с видео: 'играет', 'пауза' или None.

        None означает, что видео на странице ещё нет — например, YouTube
        не успел его загрузить.
        """
        state = self._page.evaluate(
            """() => {
                const video = document.querySelector('video');
                if (!video) return null;
                return video.paused ? 'пауза' : 'играет';
            }"""
        )
        return state

    def _open_video(self, url: str, title: str) -> str:
        """Открывает ролик и убеждается, что он стоит на паузе."""
        self._ensure_browser()

        log.info("Открываю в браузере: %s", url)
        self._page.goto(url, timeout=config.BROWSER_TIMEOUT_SEC * 1000)

        # Ждём, пока на странице появится сам проигрыватель.
        try:
            self._page.wait_for_selector("video", timeout=config.BROWSER_TIMEOUT_SEC * 1000)
        except Exception:
            # Не дождались — ролик всё равно открыт, человек увидит страницу.
            log.warning("Проигрыватель не появился за отведённое время")

        self.current_title = title
        self.current_url = url

        # Проверяем и, если надо, дожимаем паузу. Обычно она уже стоит
        # благодаря настройке autoplay-policy, но YouTube иногда хитрит.
        state = self._video_state()
        if state == "играет":
            log.info("Ролик начал играть сам — ставлю на паузу")
            self._page.evaluate("document.querySelector('video').pause()")

        # Перематываем в начало: если ролик всё-таки успел проиграть
        # секунду, начать смотреть хочется с нуля.
        self._page.evaluate(
            "() => { const v = document.querySelector('video'); if (v) v.currentTime = 0; }"
        )

        return f"Открыл на паузе: {title}"

    def _play(self) -> str:
        """Нажимает воспроизведение — по-настоящему, кнопкой."""
        if self._page is None or self._page.is_closed():
            raise RuntimeError("Браузер закрыт — сначала попроси что-нибудь включить")

        state = self._video_state()

        if state is None:
            raise RuntimeError("На странице нет видео")

        if state == "играет":
            return f"Уже играет: {self.current_title}"

        # Кликаем по кнопке проигрывателя. Для браузера это неотличимо
        # от твоего клика мышью, поэтому запрет на самостоятельное
        # включение не мешает.
        button = self._page.query_selector(".ytp-play-button")

        if button is not None:
            button.click()
        else:
            # Кнопки нет (другой сайт или другой вид плеера) —
            # пробуем пробел... точнее, клавишу «k»: на YouTube это
            # воспроизведение/пауза, и она не прокручивает страницу.
            self._page.keyboard.press("k")

        # Проверяем, получилось ли. Если нет — просим само видео
        # включиться. Этот путь запасной: он может не сработать
        # из-за запрета автовоспроизведения, но хуже не сделает.
        if self._video_state() != "играет":
            self._page.evaluate(
                "() => { const v = document.querySelector('video'); if (v) v.play(); }"
            )

        log.info("Воспроизведение включено: %s", self.current_title)
        return f"Включаю: {self.current_title}"

    def _pause(self) -> str:
        """Ставит ролик на паузу."""
        if self._page is None or self._page.is_closed():
            raise RuntimeError("Браузер закрыт — ставить на паузу нечего")

        state = self._video_state()

        if state is None:
            raise RuntimeError("На странице нет видео")

        if state == "пауза":
            return "Уже на паузе"

        self._page.evaluate("document.querySelector('video').pause()")

        log.info("Пауза: %s", self.current_title)
        return f"Поставил на паузу: {self.current_title}"

    def _close(self) -> str:
        """Закрывает браузер и забывает, что было открыто."""
        title = self.current_title

        self.current_title = ""
        self.current_url = ""

        # Закрываем по очереди, каждый шаг отдельно: если один упадёт,
        # остальные всё равно выполнятся и ничего не зависнет в памяти.
        for closer in (self._context, self._playwright):
            if closer is None:
                continue
            try:
                closer.close() if closer is self._context else closer.stop()
            except Exception:
                log.exception("Ошибка при закрытии браузера")

        self._context = None
        self._playwright = None
        self._page = None

        log.info("Браузер закрыт")
        return f"Закрыл{': ' + title if title else ' браузер'}"


# Единственный экземпляр на всю программу. Именно его используют действия
# из browser.py — поэтому «включи это видео» попадает в тот же браузер,
# в котором ролик был открыт полчаса назад.
SESSION = BrowserSession()
