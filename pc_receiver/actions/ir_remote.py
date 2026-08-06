# -*- coding: utf-8 -*-
"""
ir_remote.py — ЗАГОТОВКА под ИК-модуль Broadlink RM4 Mini.

Реализовывать сейчас ничего не нужно — этот файл лежит здесь только чтобы
показать, что архитектура готова к добавлению модуля. Существующий код
менять не придётся вообще.

Файл НЕ загружается программой: main.py его не импортирует, а действия
"ir_send" нет в белом списке. То есть прямо сейчас он полностью безвреден.

Чтобы включить ИК-управление, когда приедет RM4 Mini, нужно ровно 3 шага:

    1. Установить библиотеку:            pip install broadlink
    2. В security/allowed_actions.py раскомментировать строку "ir_send"
    3. В main.py дописать строку:        from actions import ir_remote  # noqa: F401

Именно так и задумано: белый список остаётся единственным местом,
где решается, что колонке разрешено делать с домом.
"""

import logging

from .registry import register

log = logging.getLogger(__name__)


# Словарь ИК-команд: понятное имя -> заранее записанный код кнопки.
# Коды снимаются с настоящего пульта функцией обучения RM4 Mini
# и записываются сюда один раз.
IR_COMMANDS: dict[str, dict[str, str]] = {
    # "телевизор": {"включить": "JgBQAAAB...", "громче": "JgBQAAAB..."},
    # "кондиционер": {"включить": "JgBQAAAB..."},
}


@register("ir_send")
def ir_send(params: dict) -> str:
    """Отправляет ИК-команду на устройство через Broadlink RM4 Mini.

    params: {"device": "телевизор", "command": "включить"}

    Пока это заглушка — она честно сообщает, что модуль не подключён,
    вместо того чтобы делать вид, будто команда ушла.
    """
    device = str(params.get("device", "")).strip().lower()
    command = str(params.get("command", "")).strip().lower()

    if not device or not command:
        raise ValueError("Нужны параметры 'device' и 'command'")

    log.info("Запрошена ИК-команда: %s -> %s", device, command)

    raise RuntimeError(
        "ИК-модуль Broadlink RM4 Mini ещё не подключён. "
        "См. инструкцию в начале файла actions/ir_remote.py"
    )

    # --- Так будет выглядеть настоящая реализация (пример на будущее) ------
    #
    # import broadlink
    # import config
    #
    # codes = IR_COMMANDS.get(device)
    # if codes is None or command not in codes:
    #     raise ValueError(f"Не знаю команду '{command}' для устройства '{device}'")
    #
    # device_obj = broadlink.hello(config.IR_DEVICE_IP)
    # device_obj.auth()
    # device_obj.send_data(bytes.fromhex(codes[command]))
    # return f"ИК-команда '{command}' отправлена устройству '{device}'"
