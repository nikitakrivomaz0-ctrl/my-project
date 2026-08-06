# -*- coding: utf-8 -*-
"""
system.py — системные команды: громкость, сон, перезагрузка, выключение.

Действия:
    volume_set      — «поставь громкость 30»
    volume_change   — «сделай погромче», «потише»
    volume_mute     — «выключи звук», «включи звук»
    system_lock     — «заблокируй компьютер» (мгновенно, безобидно)
    system_sleep    — «усни» — компьютер уходит в спящий режим
    system_reboot   — «перезагрузись» — с задержкой и возможностью отменить
    system_shutdown — «выключись» — так же, с задержкой
    system_cancel   — «отмена!» — отменяет запланированную перезагрузку

ПОЧЕМУ ПЕРЕЗАГРУЗКА С ЗАДЕРЖКОЙ.
Windows умеет откладывать выключение на N секунд и отменять его командой.
Мы этим пользуемся: даже после твоего «Разрешить» остаётся минута, чтобы
сохранить работу или передумать и сказать «отмена». Получается две
ступени защиты вместо одной — окно подтверждения и время на попятную.

Громкостью управляет библиотека pycaw (pip install pycaw comtypes).
Импортируется лениво: без неё приёмник работает, не работает только звук.
"""

import logging
import subprocess
import sys

from .registry import register

log = logging.getLogger(__name__)


# Задержка перед перезагрузкой/выключением по умолчанию — минута.
DEFAULT_DELAY_SEC = 60

# Предел задержки: час. Больше не имеет смысла, а опечатка в духе
# «через 100000 секунд» превратилась бы в непонятно что.
MAX_DELAY_SEC = 3600

# Флаг Windows: «запустить программу без окна консоли».
# Без него при каждой команде на долю секунды мигало бы чёрное окошко,
# а колонка не должна мешать работе за компьютером.
CREATE_NO_WINDOW = 0x08000000


def _check_windows(what: str) -> None:
    """Останавливает выполнение, если мы не на Windows.

    Нужно для проверки кода на других системах: лучше честное сообщение,
    чем вид, будто команда выполнилась.
    """
    if sys.platform != "win32":
        raise RuntimeError(f"Реализовано для Windows. Здесь бы выполнилось: {what}")


def _run_windows_command(args: list[str]) -> None:
    """Запускает системную команду Windows и ждёт результата.

    Список из отдельных слов (а не одна строка) — так Windows не станет
    разбирать содержимое как команду оболочки, и подставить туда что-то
    постороннее невозможно.
    """
    result = subprocess.run(
        args,
        capture_output=True,
        text=True,
        creationflags=CREATE_NO_WINDOW,
    )

    if result.returncode != 0:
        # Текст ошибки от Windows бывает в старой кодировке — на всякий
        # случай отдаём то, что есть, обрезав до вменяемой длины.
        message = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(f"Windows отклонила команду: {message[:200]}")


# ===========================================================================
#                              ГРОМКОСТЬ
# ===========================================================================

def _get_volume_control():
    """Возвращает объект управления громкостью Windows.

    Здесь происходит единственная сложная вещь во всём файле — COM.
    COM это система Windows, через которую программы общаются друг
    с другом; управление звуком доступно только через неё.

    Важная деталь: COM нужно включить в КАЖДОМ потоке, который им
    пользуется. Наш приёмник обрабатывает каждый запрос в отдельном
    потоке, поэтому CoInitialize() вызывается при каждой команде.
    Без этого вторая команда громкости упала бы с непонятной ошибкой.
    """
    try:
        from ctypes import POINTER, cast

        import comtypes
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
    except ImportError:
        raise ValueError(
            "Для управления громкостью нужны библиотеки pycaw и comtypes. "
            "Установи их командой:  pip install pycaw comtypes"
        )

    comtypes.CoInitialize()

    speakers = AudioUtilities.GetSpeakers()
    interface = speakers.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def _read_level(control) -> int:
    """Читает текущую громкость и переводит её в проценты 0-100.

    Windows хранит громкость числом от 0.0 до 1.0, а человеку понятнее
    «шестьдесят процентов», поэтому переводим туда и обратно.
    """
    return round(control.GetMasterVolumeLevelScalar() * 100)


@register("volume_set")
def volume_set(params: dict) -> str:
    """Ставит громкость. params: {"level": 30} — от 0 до 100."""
    level = params.get("level")

    # Модель может прислать число строкой ("30") — это нормально,
    # пробуем превратить в число и только потом ругаемся.
    try:
        level = int(float(level))
    except (TypeError, ValueError):
        raise ValueError("Нужен параметр 'level' — число от 0 до 100")

    if not 0 <= level <= 100:
        raise ValueError(f"Громкость должна быть от 0 до 100, а не {level}")

    _check_windows(f"громкость = {level}%")

    control = _get_volume_control()
    control.SetMasterVolumeLevelScalar(level / 100, None)

    log.info("Громкость установлена: %s%%", level)
    return f"Громкость {level}%"


@register("volume_change")
def volume_change(params: dict) -> str:
    """Меняет громкость на несколько шагов. params: {"delta": 10} или {"delta": -10}

    Для команд «погромче» и «потише»: модель не знает текущую громкость,
    поэтому просит изменить её относительно нынешней.
    """
    delta = params.get("delta")

    try:
        delta = int(float(delta))
    except (TypeError, ValueError):
        raise ValueError("Нужен параметр 'delta' — на сколько изменить, например 10 или -10")

    if not -100 <= delta <= 100:
        raise ValueError(f"Слишком большое изменение: {delta}")

    _check_windows(f"громкость {delta:+}%")

    control = _get_volume_control()
    current = _read_level(control)

    # min/max не дают выйти за границы 0-100: если сейчас 95 и просят
    # «погромче на 10», получится 100, а не 105 с ошибкой.
    new_level = max(0, min(100, current + delta))
    control.SetMasterVolumeLevelScalar(new_level / 100, None)

    log.info("Громкость изменена: %s%% -> %s%%", current, new_level)
    return f"Громкость {new_level}%"


@register("volume_mute")
def volume_mute(params: dict) -> str:
    """Выключает или включает звук. params: {"state": true} — true = без звука

    Без параметра переключает на противоположное: был звук — выключит,
    не было — включит. Это удобно для команды «звук!».
    """
    state = params.get("state")

    _check_windows("выключение звука")

    control = _get_volume_control()

    if state is None:
        # Переключаем: узнаём текущее состояние и ставим обратное.
        # GetMute() отдаёт 0 или 1, поэтому сравниваем с нулём.
        new_state = control.GetMute() == 0
    else:
        new_state = bool(state)

    control.SetMute(1 if new_state else 0, None)

    log.info("Звук %s", "выключен" if new_state else "включён")
    return "Звук выключен" if new_state else "Звук включён"


# ===========================================================================
#                     БЛОКИРОВКА, СОН, ПЕРЕЗАГРУЗКА
# ===========================================================================

@register("system_lock")
def system_lock(params: dict) -> str:
    """Блокирует компьютер — то же, что Win+L.

    Подтверждения не требует: ничего не теряется, все программы
    продолжают работать, достаточно ввести пароль обратно.
    """
    _check_windows("блокировка компьютера")

    # LockWorkStation — готовая функция Windows, вызываем её напрямую.
    _run_windows_command(["rundll32.exe", "user32.dll,LockWorkStation"])

    log.info("Компьютер заблокирован")
    return "Компьютер заблокирован"


@register("system_sleep")
def system_sleep(params: dict) -> str:
    """Отправляет компьютер в спящий режим.

    ВАЖНО про гибернацию: если в Windows включён «гибридный спящий режим»,
    эта команда отправит компьютер в гибернацию (на диск), а не в обычный
    сон. Разница для тебя почти незаметна, но просыпается дольше.
    Выключить гибернацию можно один раз, командой в консоли
    от имени администратора:  powercfg /hibernate off
    """
    _check_windows("спящий режим")

    # SetSuspendState — функция Windows, отвечающая за сон.
    # Три числа после запятой: 0 = сон (а не гибернация), 1 = принудительно,
    # 0 = не запрещать пробуждение по таймеру.
    _run_windows_command(["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"])

    log.info("Компьютер отправлен в спящий режим")
    return "Ухожу в спящий режим"


def _read_delay(params: dict) -> int:
    """Достаёт из параметров задержку в секундах и проверяет её.

    Общая для перезагрузки и выключения, поэтому вынесена отдельно.
    """
    delay = params.get("delay", DEFAULT_DELAY_SEC)

    try:
        delay = int(float(delay))
    except (TypeError, ValueError):
        raise ValueError("Параметр 'delay' должен быть числом секунд")

    if not 0 <= delay <= MAX_DELAY_SEC:
        raise ValueError(f"Задержка должна быть от 0 до {MAX_DELAY_SEC} секунд")

    return delay


@register("system_reboot")
def system_reboot(params: dict) -> str:
    """Перезагружает компьютер. params: {"delay": 60} — через сколько секунд

    Задержка нужна, чтобы успеть сохранить работу или передумать:
    пока она идёт, всё можно отменить действием system_cancel.
    """
    delay = _read_delay(params)

    _check_windows(f"перезагрузка через {delay} сек")

    # /r = перезагрузка, /t = через сколько секунд,
    # /c = текст, который Windows покажет в предупреждении на экране.
    _run_windows_command([
        "shutdown", "/r", "/t", str(delay),
        "/c", "Перезагрузка по команде умной колонки. Отмена: shutdown /a",
    ])

    log.warning("ЗАПЛАНИРОВАНА перезагрузка через %s сек", delay)

    if delay == 0:
        return "Перезагружаюсь"

    return (
        f"Перезагрузка через {delay} секунд. "
        f"Скажи «отмена», если передумал"
    )


@register("system_shutdown")
def system_shutdown(params: dict) -> str:
    """Выключает компьютер. params: {"delay": 60} — через сколько секунд

    Устроено так же, как перезагрузка: задержка и возможность отменить.
    """
    delay = _read_delay(params)

    _check_windows(f"выключение через {delay} сек")

    # /s = выключение (вместо /r у перезагрузки).
    _run_windows_command([
        "shutdown", "/s", "/t", str(delay),
        "/c", "Выключение по команде умной колонки. Отмена: shutdown /a",
    ])

    log.warning("ЗАПЛАНИРОВАНО выключение через %s сек", delay)

    if delay == 0:
        return "Выключаюсь"

    return f"Выключение через {delay} секунд. Скажи «отмена», если передумал"


@register("system_cancel")
def system_cancel(params: dict) -> str:
    """Отменяет запланированную перезагрузку или выключение.

    Подтверждения не требует намеренно: отмена опасного действия
    должна срабатывать мгновенно, без лишних вопросов.
    """
    _check_windows("отмена перезагрузки")

    # /a = abort, отменить запланированное выключение.
    try:
        _run_windows_command(["shutdown", "/a"])
    except RuntimeError:
        # Windows отвечает ошибкой, если отменять нечего.
        # Для человека это не ошибка, а нормальный ответ.
        return "Отменять нечего — перезагрузка не запланирована"

    log.info("Перезагрузка/выключение отменены")
    return "Отменил"
