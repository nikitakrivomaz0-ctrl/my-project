# -*- coding: utf-8 -*-
"""
server.py — приём JSON-команд по сети (HTTP).

Почему HTTP, а не что-то хитрее: он встроен в Python (модуль http.server),
не требует установки библиотек, легко проверяется из браузера и curl,
и Raspberry Pi сможет слать команды одной строкой кода.

Как колонка будет присылать команду:

    POST http://<ip-компьютера>:8765/command
    Заголовки: Content-Type: application/json
               X-Auth-Token: <секрет из config.py>
    Тело:
    {
      "action": "open_app",
      "params": {"name": "блокнот"},
      "needs_confirmation": false,
      "voice_response": "Открываю блокнот"
    }

Сервер отвечает JSON-ом вида:
    {"status": "ok", "message": "...", "voice_response": "..."}
"""

import hmac
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dispatcher import Dispatcher

log = logging.getLogger(__name__)

# Ограничение на размер тела запроса (64 КБ). Защита от случайного или
# намеренного отправления гигантского файла, который съест всю память.
MAX_BODY_BYTES = 64 * 1024


class _CommandHandler(BaseHTTPRequestHandler):
    """Обрабатывает один входящий HTTP-запрос.

    Объект этого класса создаётся заново на каждый запрос — поэтому
    диспетчер и токен кладутся в атрибуты класса (общие для всех).
    """

    # Заполняются в create_server() перед запуском.
    dispatcher: Dispatcher = None      # type: ignore[assignment]
    auth_token: str = ""

    # Убираем стандартную подпись "BaseHTTP/0.6 Python/3.12" —
    # незачем сообщать в сеть лишние подробности о себе.
    server_version = "SmartSpeakerReceiver"
    sys_version = ""

    def do_POST(self) -> None:  # noqa: N802 (имя задано библиотекой)
        """Обрабатывает POST-запросы — единственный способ прислать команду."""
        if self.path.rstrip("/") != "/command":
            self._send_json(404, {"status": "error", "message": "Неизвестный адрес"})
            return

        # --- Проверка секретного токена ------------------------------------
        # compare_digest сравнивает строки за одинаковое время независимо от
        # того, где они различаются. Обычное "==" теоретически позволяет
        # подобрать токен по времени ответа.
        received_token = self.headers.get("X-Auth-Token", "")
        if not hmac.compare_digest(received_token, self.auth_token):
            log.warning("Отклонён запрос с неверным токеном от %s", self.client_address[0])
            self._send_json(401, {"status": "denied", "message": "Неверный токен"})
            return

        # --- Читаем тело запроса -------------------------------------------
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0

        if length <= 0:
            self._send_json(400, {"status": "bad_request", "message": "Пустое тело запроса"})
            return

        if length > MAX_BODY_BYTES:
            self._send_json(413, {"status": "bad_request", "message": "Слишком большой запрос"})
            return

        raw_body = self.rfile.read(length)

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            log.warning("Не удалось разобрать JSON: %s", error)
            self._send_json(400, {"status": "bad_request", "message": "Некорректный JSON"})
            return

        if not isinstance(payload, dict):
            self._send_json(400, {"status": "bad_request", "message": "Ожидался объект JSON"})
            return

        log.info("Получена команда от %s: %s", self.client_address[0], payload)

        # --- Отдаём команду диспетчеру (там все три слоя защиты) -----------
        result = self.dispatcher.handle(payload)

        # HTTP-код подбираем по результату, чтобы колонке было легко понять,
        # что произошло, даже не читая тело ответа.
        http_code = {
            "ok": 200,
            "denied": 403,
            "error": 500,
            "bad_request": 400,
        }.get(result.status, 500)

        self._send_json(http_code, result.to_dict())

    def do_GET(self) -> None:  # noqa: N802
        """Простая страница проверки: открой http://localhost:8765/ в браузере.

        Токен здесь не нужен — никакой команды не выполняется,
        отдаётся только слово "жив".
        """
        if self.path.rstrip("/") in ("", "/health"):
            self._send_json(200, {"status": "ok", "message": "Приёмник работает"})
        else:
            self._send_json(404, {"status": "error", "message": "Неизвестный адрес"})

    def _send_json(self, code: int, data: dict) -> None:
        """Отправляет ответ в формате JSON с правильными заголовками."""
        # ensure_ascii=False — чтобы русский текст в ответе оставался читаемым.
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        """Перенаправляет служебные сообщения сервера в общий лог.

        По умолчанию http.server печатает их прямо в консоль в своём формате;
        нам удобнее, чтобы всё шло через logging и попадало в файл.
        """
        log.debug("HTTP %s — %s", self.client_address[0], format % args)


def create_server(host: str, port: int, token: str, dispatcher: Dispatcher) -> ThreadingHTTPServer:
    """Создаёт (но пока не запускает) HTTP-сервер.

    ThreadingHTTPServer обрабатывает каждый запрос в отдельном потоке.
    Это важно: пока висит окно подтверждения по одной команде,
    сервер продолжает принимать остальные и не "замерзает".
    """
    _CommandHandler.dispatcher = dispatcher
    _CommandHandler.auth_token = token

    server = ThreadingHTTPServer((host, port), _CommandHandler)

    # Потоки-обработчики помечены как daemon: они не помешают
    # программе закрыться, если ты нажмёшь Ctrl+C.
    server.daemon_threads = True
    return server


def serve_in_background(server: ThreadingHTTPServer) -> threading.Thread:
    """Запускает сервер в фоновом потоке и возвращает этот поток.

    Главный поток должен остаться свободным для Tkinter —
    подробности в комментариях к security/confirm.py.
    """
    thread = threading.Thread(target=server.serve_forever, name="http-server", daemon=True)
    thread.start()
    return thread
