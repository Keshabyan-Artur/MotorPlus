"""Функциональные и защитные проверки на отдельной временной базе."""

import secrets
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path

from motorplus import (
    ACCEPTED, CANCELLED, CLOSED, COMPLETE, IN_PROGRESS, AccessError, ValidationError,
    authenticate, bootstrap_manager, connect_database, has_employees, password_digest,
    password_matches,
)
from print_order import render_order


class MotorPlusTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.password = secrets.token_urlsafe(24)
        cls.digest = password_digest(cls.password)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.db = connect_database(self.directory)
        self.addCleanup(self.db.close)
        self.db.executemany("INSERT INTO employees(full_name, login, password_hash, role) VALUES (?, ?, ?, ?)", (
            ("Учебный руководитель", "manager", self.digest, "manager"),
            ("Учебный приёмщик", "receptionist", self.digest, "receptionist"),
            ("Учебный механик", "mechanic", self.digest, "mechanic"),
            ("Второй механик", "other", self.digest, "mechanic"),
        ))
        self.db.commit()
        self.today = date.today().isoformat()
        # Учётки и хеш существуют только в базе этого теста.
        self.manager = authenticate(self.db, "manager", self.password)
        self.receptionist = authenticate(self.db, "receptionist", self.password)
        self.mechanic = authenticate(self.db, "mechanic", self.password)

    def new_job(self, issue="Проверка подвески"):
        client = self.receptionist.save_client(None, "Иванов", "Иван", "", "001234567")
        vehicle = self.receptionist.save_vehicle(None, client, "Лада", "Веста", "а001аа 77")
        order = self.receptionist.create_order(vehicle, self.today, "12000", issue)
        return client, vehicle, order

    def close_job(self, order, mechanic_id):
        self.receptionist.assign_mechanic(order, mechanic_id)
        self.mechanic.update_status(order, IN_PROGRESS)
        self.mechanic.update_status(order, COMPLETE)
        with self.assertRaises(ValidationError):
            self.mechanic.update_status(order, CLOSED)
        self.receptionist.update_status(order, CLOSED)

    def test_first_start_creates_only_one_manager(self):
        empty = self.directory / "fresh"
        empty.mkdir()
        with closing(connect_database(empty)) as db:
            self.assertFalse(has_employees(db))
            bootstrap_manager(db, "Руководитель", "NewManager", self.password)
            self.assertEqual(authenticate(db, "newmanager", self.password).role, "manager")
            with self.assertRaises(AccessError):
                bootstrap_manager(db, "Второй", "second", self.password)

    def test_authentication_and_mixed_case_login(self):
        self.assertEqual(authenticate(self.db, " MECHANIC ", self.password).role, "mechanic")
        for login in ("mechanic", "неизвестный"):
            with self.subTest(login=login), self.assertRaisesRegex(AccessError, "Неверный логин или пароль"):
                authenticate(self.db, login, "ошибочный пароль")

    def test_password_has_unique_salt_and_rejects_bad_formats(self):
        another = password_digest(self.password)
        self.assertNotEqual(another, self.digest)
        self.assertNotIn(self.password, another)
        self.assertTrue(password_matches(self.password, another))
        self.assertFalse(password_matches(self.password, "несовместимый формат"))
        with self.assertRaises(ValidationError):
            password_digest("короткий")

    def test_manager_creates_employee_without_returning_digest(self):
        record = self.manager.create_employee("Тестовый приёмщик", " TestReception ", "receptionist", self.password)
        row = next(employee for employee in self.manager.employees() if employee["id"] == record)
        self.assertEqual(row["login"], "testreception")
        self.assertNotIn("password_hash", row.keys())

    def test_client_edit_preserves_phone_leading_zeroes(self):
        client = self.receptionist.save_client(None, "Иванов", "Иван", "", "001234567")
        self.receptionist.save_client(client, "Иванова", "Ирина", "", "001234567")
        row = self.receptionist.clients()[0]
        self.assertEqual((row["last_name"], row["phone"]), ("Иванова", "001234567"))

    def test_assignment_scope_and_permissions(self):
        _, vehicle, order = self.new_job()
        second = self.receptionist.create_order(vehicle, self.today, 12001, "Шум")
        self.receptionist.assign_mechanic(order, self.mechanic.employee_id)
        self.receptionist.assign_mechanic(second, authenticate(self.db, "other", self.password).employee_id)
        self.assertEqual([row["id"] for row in self.mechanic.orders()], [order])
        for operation, arguments in (
            (self.mechanic.order, (second,)),
            (self.mechanic.order_items, (second,)),
            (self.mechanic.clients, ()),
            (self.mechanic.print_data, (order,)),
            (self.mechanic.update_status, (second, IN_PROGRESS)),
            (self.receptionist.save_service, (None, "Работа", "15")),
            (self.receptionist.statistics, ()),
            (self.manager.order, (order,)),
        ):
            with self.subTest(operation=operation.__name__), self.assertRaises(AccessError):
                operation(*arguments)

    def test_full_workflow_freezes_agreed_price_and_calculates_statistics(self):
        _, _, order = self.new_job()
        service = self.manager.save_service(None, "Диагностика", "1250,50")
        self.receptionist.add_order_item(order, service, "2")
        self.manager.save_service(service, "Диагностика", "1800")
        self.assertEqual(self.receptionist.order(order)["total_cents"], 250_100)
        self.assertEqual(self.receptionist.order_items(order)[0]["unit_price_cents"], 125_050)
        self.close_job(order, self.mechanic.employee_id)
        self.assertEqual(self.receptionist.order(order)["status"], CLOSED)
        self.assertEqual(self.receptionist.order(order)["closed_on"], self.today)
        stats = self.manager.statistics(self.today, self.today)
        self.assertEqual(tuple(stats), (1, 250_100, 250_100, 250_100))
        with self.assertRaises(ValidationError):
            self.receptionist.add_order_item(order, service, 1)

    def test_search_matches_number_plate_and_cyrillic_surname(self):
        _, _, order = self.new_job()
        for query in (str(order), "а001аа 77", "иВаНоВ"):
            with self.subTest(query=query):
                result = self.receptionist.orders(query, ACCEPTED, self.today, self.today)
                self.assertEqual([row["id"] for row in result], [order])
        self.assertEqual(self.receptionist.orders(status=CLOSED), [])
        self.assertEqual(self.receptionist.orders(start="2001-01-01", end="2001-01-02"), [])

    def test_unusual_text_is_treated_as_data(self):
        name = "О'Брайен & сыновья"
        self.receptionist.save_client(None, name, "Иван", "", "00123")
        self.assertEqual(self.receptionist.clients()[0]["last_name"], name)
        self.assertEqual(self.receptionist.orders("О'Брайен; 100%"), [])

    def test_print_output_escapes_text_and_totals_items(self):
        _, _, order = self.new_job("Давление < нормы & шум")
        service = self.manager.save_service(None, "Работа A & Б", "12,34")
        self.receptionist.add_order_item(order, service, 2)
        html = render_order(*self.receptionist.print_data(order))
        for expected in ("Давление &lt; нормы &amp; шум", "Работа A &amp; Б", "24,68 ₽", f"№ {order}"):
            self.assertIn(expected, html)
        self.assertNotIn("Давление < нормы & шум", html)

    def test_guards_for_invalid_inputs_and_status(self):
        _, vehicle, order = self.new_job()
        service = self.manager.save_service(None, "Тест", "20")
        with self.assertRaises(ValidationError):
            self.receptionist.add_order_item(order, service, 0)
        with self.assertRaises(ValidationError):
            self.manager.save_service(None, "Другая услуга", "-1")
        with self.assertRaises(ValidationError):
            self.receptionist.create_order(vehicle, "2024-02-31", 1, "Ошибка даты")
        with self.assertRaises(ValidationError):
            self.receptionist.create_order(vehicle, self.today, "-1", "Ошибка пробега")
        with self.assertRaises(ValidationError):
            self.receptionist.update_status(order, CLOSED)
        self.receptionist.assign_mechanic(order, self.mechanic.employee_id)
        with self.assertRaises(ValidationError):
            self.mechanic.update_status(order, IN_PROGRESS)

    def test_linked_records_cannot_be_removed_or_reassigned(self):
        client, vehicle, order = self.new_job()
        other = self.receptionist.save_client(None, "Петров", "Пётр", "", "+70000000001")
        service = self.manager.save_service(None, "Диагностика", "200")
        self.receptionist.add_order_item(order, service, 1)
        for action, args in (
            (self.receptionist.delete_client, (client,)),
            (self.receptionist.delete_vehicle, (vehicle,)),
            (self.manager.delete_service, (service,)),
            (self.receptionist.save_vehicle, (vehicle, other, "Лада", "Веста", "А001АА77")),
            (self.receptionist.assign_mechanic, (order, self.manager.employee_id)),
        ):
            with self.subTest(action=action.__name__), self.assertRaises(sqlite3.IntegrityError):
                action(*args)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_cancelled_order_is_excluded_from_statistics(self):
        _, _, order = self.new_job()
        self.receptionist.update_status(order, CANCELLED)
        self.assertEqual(tuple(self.manager.statistics()), (0, None, None, None))
        self.assertEqual(self.receptionist.order(order)["status"], CANCELLED)


if __name__ == "__main__":
    unittest.main()
