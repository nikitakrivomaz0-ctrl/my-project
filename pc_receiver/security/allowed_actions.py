# -*- coding: utf-8 -*-
"""
allowed_actions.py — ВТОРОЙ СЛОЙ БЕЗОПАСНОСТИ: жёсткий белый список.

Главное правило проекта: выполняется ТОЛЬКО то, что явно перечислено ниже.
Всё остальное — даже если модель Kimi K3 очень уверенно попросила —
блокируется ещё до того, как код доберётся до выполнения.

Файл специально держится отдельно от всей остальной логики:
ты должен уметь открыть его, прочитать глазами за 10 секунд
и понять, что именно твоя колонка может сделать с компьютером.

Как читать одну запись:

    "open_app": ActionRule(
        description="Открыть программу на ПК",
        always_confirm=False,   # спрашивать ли разрешение ВСЕГДА
        allowed_params={"name"} # какие ключи разрешены в params
    )

Про always_confirm:
  False — обычное действие. Окно подтверждения покажется, только если
          модель сама прислала "needs_confirmation": true.
  True  — критическое действие. Окно покажется ВСЕГДА, что бы ни прислала
          модель. Так сделано для удаления файлов, перезагрузки и т.п.
          Даже если модель "забудет" флаг или её кто-то обманет —
          без твоего клика ничего не произойдёт.
"""

from dataclasses import dataclass, field
from typing import Set


@dataclass(frozen=True)
class ActionRule:
    """Правило для одного действия: описание, режим подтверждения, параметры.

    frozen=True делает объект неизменяемым — случайно испортить правило
    из другого места программы не получится.
    """

    # Человеческое описание — показывается в окне подтверждения и в логах.
    description: str

    # True = подтверждение обязательно всегда (критическое действие).
    always_confirm: bool = False

    # Белый список имён параметров. Всё, чего здесь нет, будет отброшено.
    # Пустое множество означает "действие вообще без параметров".
    allowed_params: Set[str] = field(default_factory=set)


# ===========================================================================
#                    ★ БЕЛЫЙ СПИСОК ДЕЙСТВИЙ ★
#         Добавляешь строку сюда — действие становится возможным.
#         Удаляешь/комментируешь строку — действие мгновенно запрещено.
# ===========================================================================

ALLOWED_ACTIONS = {
    # --- 1. Программы, игры, файлы, сайты --------------------------------
    "open_app": ActionRule(
        description="Запустить программу или игру по названию",
        # Без подтверждения: запускается только то, что уже установлено
        # и есть в меню Пуск. Запуск игры ничего не портит.
        always_confirm=False,
        allowed_params={"name"},
    ),
    "list_apps": ActionRule(
        description="Показать установленные программы и игры",
        always_confirm=False,
        allowed_params={"query"},
    ),
    "open_path": ActionRule(
        description="Открыть файл или папку программой по умолчанию",
        always_confirm=False,
        allowed_params={"path"},
    ),
    "run_program": ActionRule(
        description="ЗАПУСТИТЬ программу по полному пути с диска",
        # ★ True осознанно: это единственное действие, которым можно
        # запустить любой файл с диска — например, скачанный установщик.
        # Пусть последнее слово будет за человеком.
        always_confirm=True,
        allowed_params={"path", "args"},
    ),
    "open_url": ActionRule(
        description="Открыть сайт в браузере",
        always_confirm=False,
        allowed_params={"url"},
    ),

    # --- Служебное действие для проверки связи ---------------------------
    "ping": ActionRule(
        description="Проверка связи с колонкой",
        always_confirm=False,
        allowed_params=set(),
    ),

    # --- Демонстрация окна подтверждения ---------------------------------
    # Ничего не делает, только показывает окно "Разрешить".
    # Нужно, чтобы ты мог проверить третий слой защиты, ничем не рискуя.
    "demo_confirm": ActionRule(
        description="Тестовое действие с обязательным подтверждением",
        always_confirm=True,
        allowed_params=set(),
    ),

    # --- 2. Файлы --------------------------------------------------------
    # ГДЕ: весь компьютер. Любые диски и папки, включая C:\Windows.
    #      Запретных путей нет.
    # ЧТО: читать — что угодно (.json, .log, .py, .ini и прочий текст);
    #      изменять — только документы .txt, .md, .docx, .csv, .xlsx.
    #      Список для изменения лежит в actions/files.py
    #      (EDITABLE_SUFFIXES): создать .bat или удалить .dll нельзя.
    # КОГДА СПРАШИВАТЬ: смотреть можно свободно (file_list, file_read),
    #      менять — только с твоим разрешением, поэтому у file_create,
    #      file_rename и file_delete стоит always_confirm=True.
    "file_list": ActionRule(
        description="Показать содержимое папки",
        always_confirm=False,
        allowed_params={"path"},
    ),
    "file_create": ActionRule(
        description="Создать файл (существующий будет перезаписан)",
        # True, потому что создание поверх существующего файла стирает
        # его содержимое. Пусть лучше спросит лишний раз.
        always_confirm=True,
        allowed_params={"path", "content"},
    ),
    "file_read": ActionRule(
        description="Прочитать файл",
        # Чтение ничего не портит, поэтому без подтверждения.
        always_confirm=False,
        allowed_params={"path"},
    ),
    "file_rename": ActionRule(
        description="Переименовать файл",
        # True: переименование — это изменение. Правило простое и без
        # исключений — всё, что меняет файлы, спрашивает разрешение.
        always_confirm=True,
        allowed_params={"path", "new_name"},
    ),
    "file_delete": ActionRule(
        description="УДАЛИТЬ файл (навсегда, мимо Корзины)",
        # ★ НЕ МЕНЯЙ на False. Это то самое правило, из-за которого
        # окно подтверждения появится даже если модель о нём «забудет».
        always_confirm=True,
        allowed_params={"path"},
    ),

    # --- 3. Системные команды --------------------------------------------
    # Громкость и блокировка ничего не теряют и легко отменяются —
    # спрашивать про них незачем. Сон, перезагрузка и выключение
    # прерывают работу, поэтому у них always_confirm=True.
    "volume_set": ActionRule(
        description="Установить громкость",
        always_confirm=False,
        allowed_params={"level"},
    ),
    "volume_change": ActionRule(
        description="Сделать громче или тише",
        always_confirm=False,
        allowed_params={"delta"},
    ),
    "volume_mute": ActionRule(
        description="Выключить или включить звук",
        always_confirm=False,
        allowed_params={"state"},
    ),
    "system_lock": ActionRule(
        description="Заблокировать компьютер (как Win+L)",
        # Без подтверждения: ничего не теряется, программы продолжают
        # работать, достаточно ввести пароль обратно.
        always_confirm=False,
        allowed_params=set(),
    ),
    "system_sleep": ActionRule(
        description="Перевести компьютер в спящий режим",
        always_confirm=True,
        allowed_params=set(),
    ),
    "system_reboot": ActionRule(
        description="ПЕРЕЗАГРУЗИТЬ компьютер",
        # ★ True не убирать. Плюс к окну есть вторая ступень: команда
        # уходит с задержкой, и её можно отменить действием system_cancel.
        always_confirm=True,
        allowed_params={"delay"},
    ),
    "system_shutdown": ActionRule(
        description="ВЫКЛЮЧИТЬ компьютер",
        always_confirm=True,
        allowed_params={"delay"},
    ),
    "system_cancel": ActionRule(
        description="Отменить запланированную перезагрузку или выключение",
        # Без подтверждения намеренно: отмена опасного действия должна
        # срабатывать мгновенно, иначе от неё нет толку.
        always_confirm=False,
        allowed_params=set(),
    ),

    # --- 4. Браузер и YouTube --------------------------------------------
    # Ничего не меняют на компьютере — только открывают браузер
    # и показывают найденное, поэтому подтверждение не требуется.
    "youtube_play": ActionRule(
        description="Найти ролик на YouTube и открыть его на паузе",
        always_confirm=False,
        allowed_params={"query"},
    ),
    "video_play": ActionRule(
        description="Включить открытый ролик («включи это видео»)",
        always_confirm=False,
        allowed_params=set(),
    ),
    "video_pause": ActionRule(
        description="Поставить открытый ролик на паузу",
        always_confirm=False,
        allowed_params=set(),
    ),
    "video_close": ActionRule(
        description="Закрыть браузер с роликом",
        always_confirm=False,
        allowed_params=set(),
    ),
    "youtube_search": ActionRule(
        description="Найти ролики на YouTube и перечислить",
        always_confirm=False,
        allowed_params={"query"},
    ),
    "browser_search": ActionRule(
        description="Найти в интернете и открыть результаты",
        always_confirm=False,
        allowed_params={"query"},
    ),

    # =====================================================================
    # МЕСТО ДЛЯ БУДУЩИХ ДЕЙСТВИЙ (пока намеренно закомментированы —
    # их обработчики ещё не написаны, включим на следующих шагах).
    #
    # "close_app":   ActionRule("Закрыть программу", False, {"name"}),
    # "switch_app":  ActionRule("Переключиться на программу", False, {"name"}),
    #
    # "volume_set":   ActionRule("Изменить громкость", False, {"level"}),
    # "system_sleep": ActionRule("Перевести ПК в сон", True, set()),
    # "system_reboot":ActionRule("ПЕРЕЗАГРУЗИТЬ компьютер", True, set()),
    #
    # ИК-модуль Broadlink RM4 Mini (Часть В, появится позже):
    # "ir_send":      ActionRule("Отправить ИК-команду", False, {"device", "command"}),
    # =====================================================================
}


def is_allowed(action: str) -> bool:
    """Проверяет, есть ли действие в белом списке.

    Отдельная функция (а не прямая проверка словаря по всему коду) нужна,
    чтобы точка принятия решения "можно/нельзя" была ровно одна.
    """
    return action in ALLOWED_ACTIONS


def get_rule(action: str) -> ActionRule:
    """Возвращает правило для действия. Вызывать только после is_allowed()."""
    return ALLOWED_ACTIONS[action]


def filter_params(action: str, params: dict) -> dict:
    """Выбрасывает из params всё, что не разрешено правилом действия.

    Зачем: даже разрешённое действие не должно получать неожиданные поля.
    Если модель пришлёт {"name": "notepad", "run_as_admin": true} —
    лишний ключ будет молча отброшен, а не передан дальше.
    """
    rule = ALLOWED_ACTIONS[action]
    return {key: value for key, value in params.items() if key in rule.allowed_params}
