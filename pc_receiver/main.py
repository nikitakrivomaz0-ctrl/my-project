# -*- coding: utf-8 -*-
"""
main.py — точка входа ПК-приёмника. Именно этот файл ты запускаешь:

    python main.py

Что происходит при старте:
    1. Настраивается запись логов (в консоль и в файл receiver.log).
    2. Импортируются модули с действиями — они сами регистрируются в реестре.
    3. Создаётся служба подтверждений (окна Tkinter).
    4. HTTP-сервер уходит работать в фоновый поток.
    5. Главный поток остаётся за Tkinter — он рисует окна подтверждения.

Остановка — Ctrl+C в окне консоли.
"""

import logging
import socket
import sys

import config
from actions import registry
from dispatcher import Dispatcher
from security import allowed_actions
from security.confirm import ConfirmationService
from server import create_server, serve_in_background

# ВАЖНО: этот импорт выглядит "лишним" (мы нигде не зовём apps по имени),
# но без него декораторы @register внутри файла не выполнятся и приёмник
# не будет знать ни одного действия. Новый модуль с действиями —
# новая строка импорта здесь.
from actions import apps   # noqa: F401  запуск программ
from actions import files   # noqa: F401  создать / прочитать / переименовать / удалить
from actions import system  # noqa: F401  громкость, сон, перезагрузка
from actions import browser # noqa: F401  YouTube и поиск в браузере


def setup_logging() -> None:
    """Настраивает вывод логов сразу в двух местах: консоль и файл.

    Файл нужен, чтобы потом можно было спокойно посмотреть,
    какая команда пришла и почему была заблокирована.
    """
    formatter = logging.Formatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)

    file_handler = logging.FileHandler(config.LOG_FILE, encoding="utf-8")
    file_handler.setFormatter(formatter)

    root = logging.getLogger()
    root.setLevel(config.LOG_LEVEL)
    root.addHandler(console)
    root.addHandler(file_handler)


def local_ip() -> str:
    """Пытается узнать IP этого компьютера в домашней сети.

    Нужен, чтобы ты знал, какой адрес потом вписать в колонку.
    Реального подключения не происходит: UDP-сокет просто выбирает
    сетевой интерфейс, через который ушёл бы пакет наружу.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "не определён"


def print_startup_banner(log: logging.Logger) -> None:
    """Печатает при старте всё, что полезно видеть глазами."""
    log.info("=" * 62)
    log.info("ПК-приёмник умной колонки запущен")
    log.info("Адрес для колонки:  http://%s:%s/command", local_ip(), config.PORT)
    log.info("Проверка в браузере: http://localhost:%s/", config.PORT)
    log.info("Доступ: весь компьютер. Изменения — только с подтверждением")
    log.info("Папка для коротких имён файлов: %s", config.DEFAULT_FILES_DIR)
    log.info("Разрешено действий (белый список): %s",
             ", ".join(sorted(allowed_actions.ALLOWED_ACTIONS)))
    log.info("Реализовано действий (есть код):   %s",
             ", ".join(registry.known_actions()))

    if config.AUTH_TOKEN == "CHANGE-ME-please":
        log.warning("Используется токен по умолчанию! Задай свой: "
                    "$env:SPEAKER_TOKEN = \"свой-секрет\"")

    log.info("Остановить: Ctrl+C")
    log.info("=" * 62)


def main() -> int:
    """Собирает все части вместе и запускает приёмник."""
    setup_logging()
    log = logging.getLogger("main")

    # Служба подтверждений создаётся до сервера: диспетчер получит её сразу.
    confirmation = ConfirmationService(timeout_sec=config.CONFIRM_TIMEOUT_SEC)
    dispatcher = Dispatcher(confirmation)

    try:
        server = create_server(config.HOST, config.PORT, config.AUTH_TOKEN, dispatcher)
    except OSError as error:
        # Самая частая причина — порт уже занят другой копией программы.
        log.error("Не удалось занять порт %s: %s", config.PORT, error)
        log.error("Закрой предыдущую копию программы или смени PORT в config.py")
        return 1

    serve_in_background(server)
    print_startup_banner(log)

    try:
        # Главный поток уходит в цикл Tkinter и остаётся там до конца работы.
        confirmation.run_forever()
    except KeyboardInterrupt:
        log.info("Получен Ctrl+C, останавливаюсь...")
    finally:
        confirmation.stop()
        server.shutdown()
        server.server_close()

        # Управляемый браузер живёт в своём потоке и сам не закроется —
        # закрываем явно, иначе окно останется висеть после Ctrl+C.
        try:
            browser.SESSION.close()
        except Exception:
            log.debug("Браузер уже закрыт")

        log.info("Приёмник остановлен")

    return 0


# Эта проверка означает "код ниже выполняется, только если файл запущен
# напрямую". При импорте из другого файла ничего не запустится.
if __name__ == "__main__":
    sys.exit(main())
