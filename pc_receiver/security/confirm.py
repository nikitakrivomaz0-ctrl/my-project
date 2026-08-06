# -*- coding: utf-8 -*-
"""
confirm.py — ТРЕТИЙ СЛОЙ БЕЗОПАСНОСТИ: окно подтверждения на Tkinter.

Что здесь происходит и почему код выглядит сложнее, чем "показать окошко":

Tkinter (библиотека окон, встроена в Python) умеет работать ТОЛЬКО
в главном потоке программы. А запросы от колонки приходят в других,
фоновых потоках — иначе сервер зависал бы на время показа окна.

Решение — "очередь заявок":
  1. Фоновый поток кладёт заявку в очередь и засыпает, ожидая ответа.
  2. Главный поток раз в 100 мс заглядывает в очередь, находит заявку,
     рисует окно и ждёт клика.
  3. Получив ответ, главный поток будит фоновый поток.

Безопасное поведение по умолчанию: если что-то пошло не так
(таймаут, окно закрыли крестиком, ошибка Tkinter) — ответ всегда
"ЗАПРЕТИТЬ". Молчание никогда не означает согласие.
"""

import logging
import queue
import threading
import tkinter as tk

log = logging.getLogger(__name__)


class _Request:
    """Одна заявка на подтверждение, путешествующая между потоками."""

    def __init__(self, title: str, message: str, timeout_sec: int, warning: str = ""):
        self.title = title
        self.message = message
        self.timeout_sec = timeout_sec

        # Текст красного предупреждения (например, «это системная папка»).
        # Пустая строка — предупреждения нет.
        self.warning = warning

        # Event — это "флажок": фоновый поток ждёт, пока его поднимут.
        self.done = threading.Event()

        # Результат клика. По умолчанию False = запрещено.
        self.allowed = False


class ConfirmationService:
    """Служба подтверждений: принимает заявки и показывает окна.

    Используется так:
        service = ConfirmationService(timeout_sec=30)
        # ... в фоновом потоке:
        if service.ask("Удалить файл", "Удалить report.docx?"):
            ...
        # ... в главном потоке:
        service.run_forever()
    """

    def __init__(self, timeout_sec: int = 30):
        self._queue: "queue.Queue[_Request]" = queue.Queue()
        self._timeout_sec = timeout_sec
        self._root: tk.Tk | None = None
        self._stopping = False

    # -- Часть, вызываемая из ФОНОВОГО потока -------------------------------

    def ask(self, title: str, message: str, warning: str = "") -> bool:
        """Спрашивает у пользователя разрешение. Блокирует вызывающий поток.

        Возвращает True только если человек нажал "Разрешить".
        Во всех остальных случаях (отказ, таймаут, ошибка) — False.

        warning — необязательный текст, который будет показан крупно
        и красным (например, предупреждение о системной папке).
        """
        request = _Request(title, message, self._timeout_sec, warning)
        self._queue.put(request)

        # Ждём ответ. Небольшой запас (+5 сек) к таймауту самого окна нужен,
        # чтобы главный поток успел закрыть окно и записать результат.
        answered = request.done.wait(timeout=self._timeout_sec + 5)

        if not answered:
            log.warning("Подтверждение не получено вовремя — действие запрещено")
            return False

        return request.allowed

    # -- Часть, работающая в ГЛАВНОМ потоке ---------------------------------

    def run_forever(self) -> None:
        """Запускает цикл Tkinter. Вызывать один раз из главного потока.

        Само главное окно спрятано (withdraw): на экране не должно висеть
        ничего лишнего, пока подтверждение не требуется.
        """
        self._root = tk.Tk()
        self._root.withdraw()
        self._root.after(100, self._check_queue)
        self._root.mainloop()

    def stop(self) -> None:
        """Аккуратно завершает цикл Tkinter (вызывается при выключении)."""
        self._stopping = True
        if self._root is not None:
            # after(0, ...) передаёт задачу в главный поток — из другого
            # потока напрямую трогать Tkinter нельзя.
            self._root.after(0, self._root.quit)

    def _check_queue(self) -> None:
        """Раз в 100 мс проверяет, не появилась ли заявка на подтверждение."""
        try:
            while True:
                # get_nowait() забирает заявку, если она есть,
                # и сразу выбрасывает queue.Empty, если очередь пуста.
                request = self._queue.get_nowait()
                self._show_dialog(request)
        except queue.Empty:
            pass
        except Exception:
            # Ни одна ошибка не должна убить главный цикл — иначе
            # программа перестанет реагировать на подтверждения.
            log.exception("Ошибка при обработке очереди подтверждений")

        if not self._stopping and self._root is not None:
            self._root.after(100, self._check_queue)

    def _show_dialog(self, request: _Request) -> None:
        """Рисует само окно с кнопками «Разрешить» и «Запретить»."""
        window = tk.Toplevel(self._root)
        window.title(request.title)
        window.resizable(False, False)

        # Окно всегда поверх остальных и в фокусе — иначе его легко
        # не заметить за развёрнутым браузером и прождать таймаут зря.
        window.attributes("-topmost", True)

        # Хранилище результата: обычная переменная из вложенной функции
        # не изменилась бы, а элемент списка — изменится.
        result = [False]
        # Флаг "окно уже закрывается", чтобы два клика подряд
        # не попытались уничтожить окно дважды.
        closed = [False]

        def finish(allowed: bool) -> None:
            """Общий выход: запомнить ответ, закрыть окно, разбудить поток."""
            if closed[0]:
                return
            closed[0] = True
            result[0] = allowed
            request.allowed = allowed
            try:
                window.destroy()
            finally:
                # set() поднимает "флажок" — фоновый поток просыпается.
                request.done.set()

        # --- Содержимое окна ---
        tk.Label(
            window,
            text=request.message,
            wraplength=420,
            justify="left",
            padx=20,
            pady=20,
            font=("Segoe UI", 11),
        ).pack()

        # Красная полоса с предупреждением — только если оно есть.
        if request.warning:
            tk.Label(
                window,
                text=request.warning,
                wraplength=420,
                justify="left",
                padx=20,
                pady=10,
                font=("Segoe UI", 10, "bold"),
                fg="white",
                bg="#c0392b",   # тёмно-красный фон, чтобы нельзя было не заметить
            ).pack(fill="x", padx=15)

        # Строка обратного отсчёта — видно, сколько осталось времени.
        countdown_label = tk.Label(window, text="", font=("Segoe UI", 9), fg="gray")
        countdown_label.pack()

        buttons = tk.Frame(window)
        buttons.pack(pady=15)

        tk.Button(
            buttons,
            text="Разрешить",
            width=14,
            command=lambda: finish(True),
        ).pack(side="left", padx=8)

        deny_button = tk.Button(
            buttons,
            text="Запретить",
            width=14,
            command=lambda: finish(False),
        )
        deny_button.pack(side="left", padx=8)

        # Крестик в углу окна = запретить (безопасное поведение).
        window.protocol("WM_DELETE_WINDOW", lambda: finish(False))

        # Фокус на "Запретить": случайное нажатие пробела/Enter
        # приведёт к отказу, а не к выполнению действия.
        deny_button.focus_set()

        # --- Обратный отсчёт до автоматического отказа ---
        remaining = [request.timeout_sec]

        def tick() -> None:
            if closed[0]:
                return
            if remaining[0] <= 0:
                log.warning("Истекло время подтверждения — действие запрещено")
                finish(False)
                return
            countdown_label.config(
                text=f"Автоматический отказ через {remaining[0]} сек."
            )
            remaining[0] -= 1
            window.after(1000, tick)

        tick()

        # Центрируем окно на экране, чтобы оно не появилось в углу.
        window.update_idletasks()
        x = (window.winfo_screenwidth() - window.winfo_width()) // 2
        y = (window.winfo_screenheight() - window.winfo_height()) // 3
        window.geometry(f"+{x}+{y}")

        # wait_window блокирует главный поток до закрытия окна.
        # Это нормально: пока ты решаешь, программе всё равно нечего делать.
        self._root.wait_window(window)
