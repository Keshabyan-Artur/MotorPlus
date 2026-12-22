"""Доступ к данным и правила работы MotorPlus."""

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
ROLES = {
    "receptionist": "Мастер-приёмщик",
    "mechanic": "Механик",
    "manager": "Руководитель",
}
ACCEPTED, IN_PROGRESS, COMPLETE, CLOSED, CANCELLED = STATUSES = (
    "Принят", "В работе", "Выполнен", "Закрыт", "Отменён",
)
EDITABLE = (ACCEPTED, IN_PROGRESS)
ITERATIONS = 600_000
# Для неизвестного логина выполняется такая же работа по вычислению хеша.
EMPTY_DIGEST = f"pbkdf2_sha256${'00' * 16}${'00' * 32}"

ORDER_FIELDS = """
    SELECT o.id, o.received_on, o.mileage_km, o.request_text, o.status, o.closed_on,
           o.vehicle_id, o.mechanic_id, v.registration_number, v.make, v.model,
           c.last_name, c.first_name, c.middle_name, c.phone, e.full_name AS mechanic,
           COALESCE(t.total_cents, 0) AS total_cents
    FROM work_orders AS o
    JOIN vehicles AS v ON v.id = o.vehicle_id
    JOIN clients AS c ON c.id = v.client_id
    LEFT JOIN employees AS e ON e.id = o.mechanic_id
    LEFT JOIN (
        SELECT work_order_id, SUM(quantity * unit_price_cents) AS total_cents
        FROM work_order_items GROUP BY work_order_id
    ) AS t ON t.work_order_id = o.id
"""


class ValidationError(ValueError):
    """Сообщение, которое можно показать пользователю."""


class AccessError(ValidationError):
    """Операция недоступна с текущими правами."""


def connect_database(directory=PROJECT_DIR, *, initialize=True):
    filename = directory / "avtoservis.db"
    if initialize:
        connection = sqlite3.connect(filename)
    else:
        connection = sqlite3.connect(f"{filename.resolve().as_uri()}?mode=rw", uri=True)
    connection.row_factory = sqlite3.Row
    connection.create_function("fold", 1, str.casefold, deterministic=True)
    try:
        if initialize and os.name == "posix":
            filename.chmod(0o600)
        # Внешние ключи включаются для каждого соединения.
        connection.execute("PRAGMA foreign_keys = ON")
        if initialize:
            connection.executescript((PROJECT_DIR / "schema.sql").read_text(encoding="utf-8"))
    except (OSError, sqlite3.Error):
        connection.close()
        raise
    return connection


@contextmanager
def write_transaction(database):
    """Захватить право записи до чтения проверяемых данных."""
    with database:
        database.execute("BEGIN IMMEDIATE")
        yield


def required(value, label, limit=120):
    value = value.strip()
    if not value or len(value) > limit:
        raise ValidationError(f"Заполните поле «{label}» (до {limit} символов).")
    return value


def optional(value, label, limit=120):
    return required(value, label, limit) if value.strip() else None


def number(value, label, minimum, maximum):
    if not re.fullmatch(r"[0-9]{1,10}", str(value).strip()):
        raise ValidationError(f"Поле «{label}» должно содержать целое число.")
    value = int(value)
    if not minimum <= value <= maximum:
        raise ValidationError(f"Поле «{label}» должно быть в диапазоне от {minimum} до {maximum}.")
    return value


def cents(value):
    match = re.fullmatch(r"([0-9]{1,7})(?:[,.]([0-9]{1,2}))?", str(value).strip())
    if not match:
        raise ValidationError("Введите цену от 0 до 9 999 999,99 с точностью до копеек.")
    return int(match[1]) * 100 + int((match[2] or "").ljust(2, "0"))


def money(value):
    return f"{value // 100:,}".replace(",", " ") + f",{value % 100:02d} ₽"


def date_value(value, label):
    value = value.strip()
    try:
        normalized = date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise ValidationError(f"Поле «{label}» заполните в формате ГГГГ-ММ-ДД.") from error
    if normalized != value:
        raise ValidationError(f"Поле «{label}» заполните в формате ГГГГ-ММ-ДД.")
    return normalized


def date_range(start, end):
    start = date_value(start, "С") if start.strip() else ""
    end = date_value(end, "По") if end.strip() else ""
    if start and end and start > end:
        raise ValidationError("Дата «С» должна быть раньше даты «По» или совпадать с ней.")
    return start, end


def normalize_login(login):
    return required(login, "Логин", 40).casefold()


def password_digest(password):
    if not 12 <= len(password) <= 128:
        raise ValidationError("Пароль должен содержать от 12 до 128 символов.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def password_matches(password, stored):
    if len(password) > 128:
        return False
    try:
        algorithm, salt, digest = stored.split("$")
        if algorithm != "pbkdf2_sha256" or len(salt) != 32 or len(digest) != 64:
            return False
        computed = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITERATIONS)
        return hmac.compare_digest(computed, bytes.fromhex(digest))
    except ValueError:
        return False


def has_employees(database):
    return database.execute("SELECT EXISTS(SELECT 1 FROM employees)").fetchone()[0] == 1


def bootstrap_manager(database, full_name, login, password):
    values = (required(full_name, "ФИО"), normalize_login(login), password_digest(password))
    with write_transaction(database):
        if has_employees(database):
            raise AccessError("Руководитель уже создан. Войдите в систему.")
        database.execute(
            "INSERT INTO employees(full_name, login, password_hash, role) VALUES (?, ?, ?, 'manager')",
            values,
        )


def authenticate(database, login, password):
    row = database.execute(
        "SELECT id, full_name, role, password_hash FROM employees WHERE login = ?",
        (login.strip().casefold(),),
    ).fetchone()
    matched = password_matches(password, row["password_hash"] if row else EMPTY_DIGEST)
    if row is None or not matched:
        raise AccessError("Неверный логин или пароль.")
    return ServiceDesk(database, row["id"], row["full_name"], row["role"])


class ServiceDesk:
    """Сеанс сотрудника. Каждая операция проверяет роль независимо от вкладки."""

    def __init__(self, database, employee_id, full_name, role):
        self.database = database
        self.employee_id = employee_id
        self.full_name = full_name
        self.role = role

    def _allow(self, *roles):
        if self.role not in roles:
            raise AccessError("Операция недоступна для вашей роли.")

    def _save(self, record_id, values, insert_sql, update_sql):
        with self.database:
            if record_id is None:
                return self.database.execute(insert_sql, values).lastrowid
            result = self.database.execute(update_sql, (*values, record_id))
            if result.rowcount != 1:
                raise ValidationError("Запись больше не существует.")
            return record_id

    def clients(self):
        self._allow("receptionist")
        return self.database.execute(
            "SELECT id, last_name, first_name, COALESCE(middle_name, '') AS middle_name, phone "
            "FROM clients ORDER BY fold(last_name), fold(first_name), id"
        ).fetchall()

    def save_client(self, record_id, last_name, first_name, middle_name, phone):
        self._allow("receptionist")
        return self._save(
            record_id,
            (required(last_name, "Фамилия"), required(first_name, "Имя"),
             optional(middle_name, "Отчество"), required(phone, "Телефон", 40)),
            "INSERT INTO clients(last_name, first_name, middle_name, phone) VALUES (?, ?, ?, ?)",
            "UPDATE clients SET last_name = ?, first_name = ?, middle_name = ?, phone = ? WHERE id = ?",
        )

    def delete_client(self, record_id):
        self._allow("receptionist")
        with self.database:
            self.database.execute("DELETE FROM clients WHERE id = ?", (record_id,))

    def vehicles(self):
        self._allow("receptionist")
        return self.database.execute("""
            SELECT v.*, c.last_name || ' ' || c.first_name AS owner
            FROM vehicles AS v JOIN clients AS c ON c.id = v.client_id
            ORDER BY v.registration_number
        """).fetchall()

    def save_vehicle(self, record_id, client_id, make, model, registration_number):
        self._allow("receptionist")
        plate = "".join(required(registration_number, "Госномер", 20).upper().split())
        if not re.fullmatch(r"[А-ЯЁA-Z0-9-]{2,16}", plate):
            raise ValidationError("Госномер должен содержать от 2 до 16 букв, цифр или дефисов.")
        values = (client_id, required(make, "Марка"), required(model, "Модель"), plate)
        return self._save(
            record_id, values,
            "INSERT INTO vehicles(client_id, make, model, registration_number) VALUES (?, ?, ?, ?)",
            "UPDATE vehicles SET client_id = ?, make = ?, model = ?, registration_number = ? WHERE id = ?",
        )

    def delete_vehicle(self, record_id):
        self._allow("receptionist")
        with self.database:
            self.database.execute("DELETE FROM vehicles WHERE id = ?", (record_id,))

    def services(self):
        self._allow("manager", "receptionist")
        return self.database.execute("SELECT * FROM services ORDER BY fold(name), id").fetchall()

    def save_service(self, record_id, name, price):
        self._allow("manager")
        return self._save(
            record_id, (required(name, "Название услуги"), cents(price)),
            "INSERT INTO services(name, price_cents) VALUES (?, ?)",
            "UPDATE services SET name = ?, price_cents = ? WHERE id = ?",
        )

    def delete_service(self, record_id):
        self._allow("manager")
        with self.database:
            self.database.execute("DELETE FROM services WHERE id = ?", (record_id,))

    def employees(self):
        self._allow("manager")
        return self.database.execute(
            "SELECT id, full_name, login, role FROM employees ORDER BY fold(full_name), id"
        ).fetchall()

    def create_employee(self, full_name, login, role, password):
        self._allow("manager")
        if role not in ROLES:
            raise ValidationError("Выберите роль сотрудника.")
        with self.database:
            return self.database.execute(
                "INSERT INTO employees(full_name, login, role, password_hash) VALUES (?, ?, ?, ?)",
                (required(full_name, "ФИО"), normalize_login(login), role, password_digest(password)),
            ).lastrowid

    def mechanics(self):
        self._allow("receptionist")
        return self.database.execute(
            "SELECT id, full_name FROM employees WHERE role = 'mechanic' ORDER BY fold(full_name), id"
        ).fetchall()

    def orders(self, query="", status="", start="", end=""):
        self._allow("receptionist", "mechanic")
        start, end = date_range(start, end)
        query = query.strip().casefold()
        mechanic_scope = self.employee_id if self.role == "mechanic" else None
        return self.database.execute(ORDER_FIELDS + """
            WHERE (:mechanic IS NULL OR o.mechanic_id = :mechanic)
              AND (:status = '' OR o.status = :status)
              AND (:start = '' OR o.received_on >= :start)
              AND (:end = '' OR o.received_on <= :end)
              AND (:query = '' OR instr(CAST(o.id AS TEXT), :query) > 0
                   OR instr(fold(v.registration_number), :plate_query) > 0
                   OR instr(fold(c.last_name), :query) > 0)
            ORDER BY o.id DESC
        """, {"mechanic": mechanic_scope, "status": status, "start": start, "end": end,
              "query": query, "plate_query": "".join(query.split())}).fetchall()

    def order(self, record_id):
        self._allow("receptionist", "mechanic")
        mechanic_scope = self.employee_id if self.role == "mechanic" else None
        row = self.database.execute(ORDER_FIELDS + """
            WHERE o.id = ? AND (? IS NULL OR o.mechanic_id = ?)
        """, (record_id, mechanic_scope, mechanic_scope)).fetchone()
        if row is None:
            raise AccessError("Заказ не найден или недоступен.")
        return row

    def create_order(self, vehicle_id, received_on, mileage, request_text):
        self._allow("receptionist")
        received_on = date_value(received_on, "Дата приёма")
        if received_on > date.today().isoformat():
            raise ValidationError("Дата приёма не может быть позже сегодняшней.")
        with self.database:
            return self.database.execute("""
                INSERT INTO work_orders(vehicle_id, received_on, mileage_km, request_text)
                VALUES (?, ?, ?, ?)
            """, (vehicle_id, received_on, number(mileage, "Пробег", 0, 9_999_999),
                  required(request_text, "Причина обращения", 1000))).lastrowid

    def _editable_order(self, record_id):
        order = self.order(record_id)
        if order["status"] not in EDITABLE:
            raise ValidationError("Изменить состав работ или механика можно до завершения работ.")
        return order

    def assign_mechanic(self, record_id, mechanic_id):
        self._allow("receptionist")
        with write_transaction(self.database):
            order = self._editable_order(record_id)
            if mechanic_id is None and order["status"] == IN_PROGRESS:
                raise ValidationError("Для заказа в работе укажите механика.")
            self.database.execute("UPDATE work_orders SET mechanic_id = ? WHERE id = ?",
                                  (mechanic_id, record_id))

    def order_items(self, record_id):
        self.order(record_id)
        return self.database.execute("""
            SELECT i.id, s.name, i.quantity, i.unit_price_cents,
                   i.quantity * i.unit_price_cents AS amount_cents
            FROM work_order_items AS i JOIN services AS s ON s.id = i.service_id
            WHERE i.work_order_id = ? ORDER BY i.id
        """, (record_id,)).fetchall()

    def add_order_item(self, record_id, service_id, quantity, unit_price=None):
        self._allow("receptionist")
        quantity = number(quantity, "Количество", 1, 9999)
        with write_transaction(self.database):
            self._editable_order(record_id)
            service = self.database.execute("SELECT price_cents FROM services WHERE id = ?", (service_id,)).fetchone()
            if service is None:
                raise ValidationError("Услуга больше не существует.")
            price = service["price_cents"] if unit_price is None else cents(unit_price)
            return self.database.execute("""
                INSERT INTO work_order_items(work_order_id, service_id, quantity, unit_price_cents)
                VALUES (?, ?, ?, ?)
            """, (record_id, service_id, quantity, price)).lastrowid

    def delete_order_item(self, record_id, item_id):
        self._allow("receptionist")
        with write_transaction(self.database):
            self._editable_order(record_id)
            self.database.execute("DELETE FROM work_order_items WHERE work_order_id = ? AND id = ?",
                                  (record_id, item_id))

    def delete_order(self, record_id):
        self._allow("receptionist")
        with write_transaction(self.database):
            self.order(record_id)
            self.database.execute("DELETE FROM work_order_items WHERE work_order_id = ?", (record_id,))
            self.database.execute("DELETE FROM work_orders WHERE id = ?", (record_id,))

    def next_statuses(self, order):
        allowed = {
            ("mechanic", ACCEPTED): (IN_PROGRESS,),
            ("mechanic", IN_PROGRESS): (COMPLETE,),
            ("receptionist", ACCEPTED): (CANCELLED,),
            ("receptionist", IN_PROGRESS): (CANCELLED,),
            ("receptionist", COMPLETE): (CLOSED, CANCELLED),
        }
        return allowed.get((self.role, order["status"]), ())

    def update_status(self, record_id, target):
        self._allow("receptionist", "mechanic")
        with write_transaction(self.database):
            order = self.order(record_id)
            if target not in self.next_statuses(order):
                raise ValidationError("Такой переход статуса недоступен.")
            if target in (IN_PROGRESS, COMPLETE):
                if order["mechanic_id"] is None or not self.order_items(record_id):
                    raise ValidationError("Для работ назначьте механика и добавьте хотя бы одну услугу.")
            closed_on = date.today().isoformat() if target == CLOSED else None
            self.database.execute("UPDATE work_orders SET status = ?, closed_on = ? WHERE id = ?",
                                  (target, closed_on, record_id))

    def print_data(self, record_id):
        self._allow("receptionist")
        return self.order(record_id), self.order_items(record_id)

    def statistics(self, start="", end=""):
        self._allow("manager")
        start, end = date_range(start, end)
        return self.database.execute("""
            WITH totals AS (
                SELECT o.id, COALESCE(SUM(i.quantity * i.unit_price_cents), 0) AS total
                FROM work_orders AS o
                LEFT JOIN work_order_items AS i ON i.work_order_id = o.id
                WHERE o.status = 'Закрыт' AND (:start = '' OR o.closed_on >= :start)
                  AND (:end = '' OR o.closed_on <= :end)
                GROUP BY o.id
            )
            SELECT COUNT(*) AS count, CAST(ROUND(AVG(total)) AS INTEGER) AS average,
                   MIN(total) AS minimum, MAX(total) AS maximum FROM totals
        """, {"start": start, "end": end}).fetchone()
