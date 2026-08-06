# -*- coding: utf-8 -*-
"""
registry.py — реестр обработчиков действий.

Идея: код, который ВЫПОЛНЯЕТ действие, не должен ничего знать о сети,
о белом списке и об окнах подтверждения. Он просто говорит:
"я умею действие open_app" — и всё.

Так устроено, чтобы позже добавить ИК-модуль (Broadlink RM4 Mini)
одним новым файлом, вообще не трогая существующий код:
создаёшь actions/ir_remote.py, вешаешь @register("ir_send"),
добавляешь строку в белый список — готово.

Как объявить новое действие:

    from .registry import register

    @register("open_app")
    def open_app(params: dict) -> str:
        ...
        return "Готово"     # текст для лога/ответа колонке
"""

import logging
from typing import Callable, Dict

log = logging.getLogger(__name__)

# Тип обработчика: функция, принимающая словарь params и возвращающая строку.
Handler = Callable[[dict], str]

# Здесь копятся все зарегистрированные обработчики: имя действия -> функция.
_HANDLERS: Dict[str, Handler] = {}


def register(action: str) -> Callable[[Handler], Handler]:
    """Декоратор: помечает функцию как обработчик действия `action`.

    Декоратор — это "наклейка" над функцией (строка со значком @).
    В момент импорта файла Python выполняет её и кладёт функцию в словарь.
    """

    def decorator(func: Handler) -> Handler:
        if action in _HANDLERS:
            # Две функции на одно действие — почти наверняка опечатка.
            raise ValueError(f"Обработчик для действия '{action}' уже зарегистрирован")
        _HANDLERS[action] = func
        log.debug("Зарегистрирован обработчик действия: %s", action)
        return func

    return decorator


def has_handler(action: str) -> bool:
    """Есть ли готовый код для этого действия.

    Действие может быть в белом списке, но ещё не иметь обработчика
    (например, ты раскомментировал строку раньше времени) — тогда
    приёмник честно ответит "не умею", а не упадёт с ошибкой.
    """
    return action in _HANDLERS


def run(action: str, params: dict) -> str:
    """Запускает обработчик действия. Вызывать только после всех проверок."""
    return _HANDLERS[action](params)


def known_actions() -> list[str]:
    """Список всех действий, для которых написан код (для логов при старте)."""
    return sorted(_HANDLERS)
