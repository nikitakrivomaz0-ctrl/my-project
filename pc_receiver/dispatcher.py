# -*- coding: utf-8 -*-
"""
dispatcher.py — "мозг" приёмника: единственный путь от JSON к действию.

Здесь собраны вместе все проверки, в строгом порядке:

    1. JSON вообще похож на команду? (есть строковое поле action)
    2. Действие есть в белом списке ALLOWED_ACTIONS?      ← слой 2
    3. Лишние параметры выброшены?
    4. Нужно подтверждение? Если да — окно Tkinter.        ← слой 3
    5. Есть ли написанный обработчик?
    6. Только теперь — выполнение.

Ни один другой файл не имеет права выполнять действия в обход этой цепочки.
"""

import logging

from actions import paths, registry
from security import allowed_actions
from security.confirm import ConfirmationService

log = logging.getLogger(__name__)


class Result:
    """Результат обработки команды — то, что уедет обратно на колонку.

    status:
        "ok"       — выполнено
        "denied"   — запрещено (белым списком или отказом в окне)
        "error"    — команда правильная, но выполнить не удалось
        "bad_request" — присланный JSON некорректен
    """

    def __init__(self, status: str, message: str, voice_response: str = ""):
        self.status = status
        self.message = message
        # Что колонке произнести вслух. Если модель прислала свой текст —
        # используем его, иначе колонка может озвучить message.
        self.voice_response = voice_response

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "message": self.message,
            "voice_response": self.voice_response,
        }


class Dispatcher:
    """Принимает разобранный JSON и проводит его через все слои защиты."""

    def __init__(self, confirmation: ConfirmationService):
        # Служба подтверждений передаётся снаружи, а не создаётся здесь:
        # так её легко подменить в тестах на "всегда разрешать".
        self._confirmation = confirmation

    def handle(self, payload: dict) -> Result:
        """Главная функция. Возвращает Result, никогда не бросает исключений."""

        # --- Шаг 1: проверяем форму запроса ---------------------------------
        action = payload.get("action")
        if not isinstance(action, str) or not action.strip():
            log.warning("Запрос без поля 'action': %r", payload)
            return Result("bad_request", "В команде нет поля 'action'")

        action = action.strip()

        params = payload.get("params") or {}
        if not isinstance(params, dict):
            log.warning("Поле 'params' не является объектом: %r", params)
            return Result("bad_request", "Поле 'params' должно быть объектом JSON")

        # Текст для озвучки берём из команды модели (может быть пустым).
        voice = payload.get("voice_response")
        voice = voice if isinstance(voice, str) else ""

        # --- Шаг 2: БЕЛЫЙ СПИСОК (второй слой защиты) ----------------------
        if not allowed_actions.is_allowed(action):
            log.warning("ЗАБЛОКИРОВАНО белым списком: действие '%s'", action)
            return Result(
                "denied",
                f"Действие '{action}' отсутствует в белом списке и заблокировано",
                "Это действие мне не разрешено.",
            )

        rule = allowed_actions.get_rule(action)

        # --- Шаг 3: чистим параметры ---------------------------------------
        safe_params = allowed_actions.filter_params(action, params)
        dropped = set(params) - set(safe_params)
        if dropped:
            log.warning(
                "Отброшены неразрешённые параметры действия '%s': %s",
                action,
                ", ".join(sorted(dropped)),
            )

        # --- Шаг 4: ПОДТВЕРЖДЕНИЕ (третий слой защиты) ---------------------
        # Подтверждение требуется, если ЛИБО правило помечено как критическое,
        # ЛИБО модель сама попросила спросить. Достаточно одного из условий —
        # так безопаснее: ошибка модели не отменяет правило из белого списка.
        model_asked = payload.get("needs_confirmation") is True
        if rule.always_confirm or model_asked:
            reason = "правило белого списка" if rule.always_confirm else "запрос модели"
            log.info("Требуется подтверждение действия '%s' (%s)", action, reason)

            approved = self._confirmation.ask(
                title="Подтверждение действия",
                message=self._build_confirm_text(rule.description, action, safe_params),
                # Красная полоса в окне, если действие трогает системную
                # папку Windows. Ничего не запрещает — просто предупреждает.
                warning=paths.sensitive_warning(str(safe_params.get("path", ""))),
            )

            if not approved:
                log.warning("Пользователь НЕ разрешил действие '%s'", action)
                return Result(
                    "denied",
                    f"Действие '{action}' отклонено пользователем",
                    "Хорошо, отменяю.",
                )

            log.info("Пользователь разрешил действие '%s'", action)

        # --- Шаг 5: есть ли код для этого действия -------------------------
        if not registry.has_handler(action):
            log.error("Действие '%s' разрешено, но обработчик не написан", action)
            return Result(
                "error",
                f"Действие '{action}' пока не реализовано",
                "Я пока не умею это делать.",
            )

        # --- Шаг 6: выполняем ----------------------------------------------
        try:
            message = registry.run(action, safe_params)
            log.info("Действие '%s' выполнено: %s", action, message)
            return Result("ok", message, voice or message)

        except (ValueError, RuntimeError) as error:
            # Два вида ОЖИДАЕМЫХ неудач, обе — не поломка программы:
            #   ValueError   — команда пришла кривая: нет параметра,
            #                  громкость 150, неизвестная программа;
            #   RuntimeError — выполнить не вышло: Windows отклонила
            #                  команду, нужная библиотека не установлена.
            # Пишем их одной строкой в лог, без пугающей трассировки,
            # и передаём человеку понятный текст как есть.
            log.warning("Действие '%s' не выполнено: %s", action, error)
            return Result("error", str(error), "Не получилось выполнить.")

        except Exception as error:
            # Всё остальное — неожиданная ошибка. Пишем полную трассировку
            # в лог, но наружу отдаём короткий текст.
            log.exception("Ошибка при выполнении действия '%s'", action)
            return Result(
                "error",
                f"Внутренняя ошибка: {error}",
                "Произошла ошибка при выполнении.",
            )

    @staticmethod
    def _build_confirm_text(description: str, action: str, params: dict) -> str:
        """Собирает понятный текст для окна подтверждения.

        Человек должен видеть, ЧТО именно он разрешает, а не просто
        "разрешить действие?" — иначе кнопка нажимается не глядя.
        """
        lines = [
            "Колонка просит выполнить действие:",
            "",
            f"    {description}",
            f"    (код действия: {action})",
        ]

        if params:
            lines.append("")
            lines.append("Параметры:")
            for key, value in sorted(params.items()):
                if key == "path":
                    # Показываем полный путь. Иначе в окне было бы написано
                    # «заметка.txt», и непонятно, какой именно файл на диске
                    # ты сейчас разрешаешь удалить.
                    value = Dispatcher._full_path_or_raw(str(value))

                # Длинный текст (содержимое файла) обрезаем — окно не должно
                # растянуться на весь экран.
                text = str(value)
                if len(text) > 200:
                    text = text[:200] + "..."

                lines.append(f"    {key} = {text}")

        lines.append("")
        lines.append("Разрешить выполнение?")
        return "\n".join(lines)

    @staticmethod
    def _full_path_or_raw(raw_path: str) -> str:
        """Превращает короткое имя файла в полный путь для показа в окне.

        Если путь почему-то не разбирается — показываем как прислали.
        Окно подтверждения должно появиться в любом случае: сбой разбора
        пути не повод молча пропускать действие.
        """
        try:
            return str(paths.resolve_path(raw_path))
        except (ValueError, OSError):
            return raw_path
