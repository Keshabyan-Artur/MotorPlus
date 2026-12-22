"""Локальный API для MotorPlus Mobile. Бизнес-правила общие с настольным клиентом."""

import argparse
import json
import re
import secrets
import sqlite3
import ssl
import time
from contextlib import closing
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlsplit

from motorplus import (
    PROJECT_DIR, AccessError, ServiceDesk, ValidationError, authenticate, connect_database,
)

SESSION_SECONDS = 8 * 60 * 60
MAX_SESSIONS = 128
ORDER_PATH = re.compile(r"/api/orders/([1-9][0-9]{0,17})(/status)?")
ORDER_FIELDS = (
    "id", "received_on", "status", "make", "model", "registration_number",
    "last_name", "first_name", "mileage_km", "mechanic", "request_text", "total_cents",
)


class MobileServer(ThreadingHTTPServer):
    def __init__(self, address, directory, origins):
        self.directory = directory
        self.origins = frozenset(origins)
        self.sessions = {}
        self.session_lock = Lock()
        super().__init__(address, MobileHandler)

    def start_session(self, employee_id):
        now = time.monotonic()
        token = secrets.token_urlsafe(32)
        with self.session_lock:
            self.sessions = {
                key: value for key, value in self.sessions.items() if value[1] > now
            }
            if len(self.sessions) >= MAX_SESSIONS:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[token] = (employee_id, now + SESSION_SECONDS)
        return token

    def employee_for_token(self, token):
        with self.session_lock:
            employee_id, expiry = self.sessions.get(token, (None, 0))
            if expiry > time.monotonic():
                return employee_id
            self.sessions.pop(token, None)
        return None

    def end_session(self, token):
        with self.session_lock:
            self.sessions.pop(token, None)


class MobileHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def reply(self, status, value=None):
        data = b"" if value is None else json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Vary", "Origin")
        origin = self.headers.get("Origin")
        if origin in self.server.origins:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Authorization, Content-Type")
        self.end_headers()
        if data:
            self.wfile.write(data)

    def do_OPTIONS(self):
        self.reply(HTTPStatus.NO_CONTENT if self.headers.get("Origin") in self.server.origins
                   else HTTPStatus.FORBIDDEN)

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def body(self):
        length = self.headers.get("Content-Length", "")
        if self.headers.get_content_type() != "application/json" or not re.fullmatch(r"[0-9]{1,5}", length):
            raise ValidationError("Ожидается запрос JSON.")
        if not 0 < int(length) <= 8192:
            raise ValidationError("Недопустимый размер запроса.")
        try:
            values = json.loads(self.rfile.read(int(length)))
        except (ValueError, UnicodeError) as error:
            raise ValidationError("Не удалось прочитать данные запроса.") from error
        if not isinstance(values, dict) or not all(isinstance(value, str) for value in values.values()):
            raise ValidationError("Передайте текстовые значения полей.")
        return values

    def dispatch(self):
        origin = self.headers.get("Origin")
        if origin is not None and origin not in self.server.origins:
            self.reply(HTTPStatus.FORBIDDEN, {"error": "Источник запроса не разрешён."})
            return
        try:
            self.route()
        except AccessError as error:
            self.reply(HTTPStatus.FORBIDDEN, {"error": str(error)})
        except ValidationError as error:
            self.reply(HTTPStatus.BAD_REQUEST, {"error": str(error)})
        except sqlite3.IntegrityError:
            self.reply(HTTPStatus.BAD_REQUEST, {"error": "Проверьте выбранные записи и обязательные поля."})
        except sqlite3.Error:
            self.reply(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "База временно недоступна. Повторите позже."})

    def route(self):
        try:
            url = urlsplit(self.path)
            parameters = parse_qs(url.query, max_num_fields=12)
        except ValueError as error:
            raise ValidationError("Недопустимый адрес запроса.") from error
        if self.command == "GET" and url.path == "/api/health":
            self.reply(HTTPStatus.OK, {"status": "ok"})
            return
        with closing(connect_database(self.server.directory, initialize=False)) as database:
            if self.command == "POST" and url.path == "/api/session":
                values = self.body()
                try:
                    desk = authenticate(database, values.get("login", ""), values.get("password", ""))
                except AccessError as error:
                    self.reply(HTTPStatus.UNAUTHORIZED, {"error": str(error)})
                    return
                self.reply(HTTPStatus.CREATED, {
                    "token": self.server.start_session(desk.employee_id),
                    "name": desk.full_name,
                    "role": desk.role,
                })
                return

            scheme, _, token = self.headers.get("Authorization", "").partition(" ")
            employee_id = self.server.employee_for_token(token) if scheme.lower() == "bearer" else None
            employee = database.execute(
                "SELECT id, full_name, role FROM employees WHERE id = ?", (employee_id,)
            ).fetchone() if employee_id is not None else None
            if employee is None:
                self.reply(HTTPStatus.UNAUTHORIZED, {"error": "Войдите в MotorPlus."})
                return
            desk = ServiceDesk(database, employee["id"], employee["full_name"], employee["role"])
            self.authorized_route(url.path, parameters, desk, token)

    def authorized_route(self, path, params, desk, token):
        if self.command == "POST" and path == "/api/session/logout":
            self.server.end_session(token)
            self.reply(HTTPStatus.NO_CONTENT)
            return
        if self.command == "GET" and path == "/api/orders":
            rows = desk.orders(*(params.get(key, [""])[0] for key in ("query", "status", "start", "end")))
            self.reply(HTTPStatus.OK, {"orders": [self.order_summary(row) for row in rows]})
            return
        deletion = re.fullmatch(r"/api/orders/([1-9][0-9]{0,17})/delete", path)
        if self.command == "POST" and deletion:
            desk.delete_order(int(deletion[1]))
            self.reply(HTTPStatus.NO_CONTENT)
            return
        if self.command == "GET" and path == "/api/reception":
            self.reply(HTTPStatus.OK, {
                "vehicles": [dict(row) for row in desk.vehicles()],
                "services": [dict(row) for row in desk.services()],
                "mechanics": [dict(row) for row in desk.mechanics()],
            })
            return
        if self.command == "POST" and path == "/api/orders":
            values = self.body()
            order_id = desk.create_order(
                values.get("vehicle_id", ""), values.get("received_on", ""),
                values.get("mileage", ""), values.get("request_text", ""),
            )
            self.reply(HTTPStatus.CREATED, {"id": order_id})
            return
        operation = re.fullmatch(r"/api/orders/([1-9][0-9]{0,17})/(mechanic|items)", path)
        if self.command == "POST" and operation:
            values = self.body()
            order_id = int(operation[1])
            if operation[2] == "mechanic":
                desk.assign_mechanic(order_id, values.get("mechanic_id") or None)
            else:
                desk.add_order_item(order_id, values.get("service_id", ""),
                                    values.get("quantity", ""), values.get("price") or None)
            self.reply(HTTPStatus.OK, {"saved": True})
            return
        if self.command == "GET" and path == "/api/statistics":
            self.reply(HTTPStatus.OK, dict(desk.statistics(
                params.get("start", [""])[0], params.get("end", [""])[0]
            )))
            return
        match = ORDER_PATH.fullmatch(path)
        if match:
            order_id = int(match[1])
            if self.command == "POST" and match[2]:
                desk.update_status(order_id, self.body().get("status", ""))
            elif self.command != "GET" or match[2]:
                self.reply(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "Метод не поддерживается."})
                return
            row = desk.order(order_id)
            self.reply(HTTPStatus.OK, {
                "order": self.order_summary(row),
                "items": [dict(item) for item in desk.order_items(order_id)],
                "nextStatuses": desk.next_statuses(row),
            })
            return
        self.reply(HTTPStatus.NOT_FOUND, {"error": "Команда не найдена."})

    @staticmethod
    def order_summary(row):
        return {key: row[key] for key in ORDER_FIELDS}

    def log_request(self, code="-", size="-"):
        # Поисковый текст может содержать имя клиента или госномер.
        route = self.path.partition("?")[0]
        self.log_message("%s %s %s", self.command, route, code)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--database-directory", type=Path, default=PROJECT_DIR)
    parser.add_argument("--web-origin", action="append", default=["http://localhost:8081", "http://127.0.0.1:8081"])
    parser.add_argument("--certfile", type=Path)
    parser.add_argument("--keyfile", type=Path)
    args = parser.parse_args()
    if bool(args.certfile) != bool(args.keyfile):
        parser.error("Укажите сертификат и ключ вместе.")
    if args.host not in ("localhost", "127.0.0.1") and not args.certfile:
        parser.error("Для доступа с телефона укажите доверенный TLS-сертификат и ключ.")
    with closing(connect_database(args.database_directory)):
        pass
    with MobileServer((args.host, args.port), args.database_directory, args.web_origin) as server:
        protocol = "http"
        if args.certfile:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(args.certfile, args.keyfile)
            server.socket = context.wrap_socket(server.socket, server_side=True)
            protocol = "https"
        print(f"MotorPlus Mobile API: {protocol}://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
