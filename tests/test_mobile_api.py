"""Интеграционные проверки двух клиентов на общей временной базе."""

import json
import secrets
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from mobile_api import MobileServer
from motorplus import CLOSED, COMPLETE, IN_PROGRESS, authenticate, bootstrap_manager, connect_database


class MobileApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        directory = Path(temp.name)
        cls.db = connect_database(directory)
        cls.addClassCleanup(cls.db.close)
        cls.password = secrets.token_urlsafe(24)
        bootstrap_manager(cls.db, "Учебный руководитель", "manager", cls.password)
        cls.manager = authenticate(cls.db, "manager", cls.password)
        cls.manager.create_employee("Учебный приёмщик", "reception", "receptionist", cls.password)
        cls.manager.create_employee("Учебный механик", "mechanic", "mechanic", cls.password)
        cls.manager.create_employee("Другой механик", "other", "mechanic", cls.password)
        cls.desk = authenticate(cls.db, "reception", cls.password)
        cls.mechanic = authenticate(cls.db, "mechanic", cls.password)
        cls.service = cls.manager.save_service(None, "Диагностика", "1250,50")
        client = cls.desk.save_client(None, "Учебный", "Клиент", "", "000")
        cls.car = cls.desk.save_vehicle(None, client, "Лада", "Веста", "А001АА77")
        cls.server = MobileServer(("127.0.0.1", 0), directory, ["http://localhost:8081"])
        thread = threading.Thread(target=cls.server.serve_forever)
        thread.start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(thread.join)
        cls.addClassCleanup(cls.server.shutdown)

    def call(self, path, data=None, token=None, origin=None):
        headers = {}
        if data is not None:
            data = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if origin:
            headers["Origin"] = origin
        request = Request(f"http://127.0.0.1:{self.server.server_port}/api{path}", data, headers)
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            payload = response.read()
            return response.status, json.loads(payload) if payload else None

    def sign_in(self, login):
        status, session = self.call("/session", {"login": login, "password": self.password})
        self.assertEqual(status, 201)
        return session["token"]

    def new_order(self):
        order_id = self.desk.create_order(self.car, date.today().isoformat(), 500, "Проверка двигателя")
        self.desk.assign_mechanic(order_id, self.mechanic.employee_id)
        self.desk.add_order_item(order_id, self.service, 2)
        return order_id

    def test_mobile_status_is_visible_on_desktop(self):
        order_id = self.new_order()
        token = self.sign_in("mechanic")
        status, response = self.call("/orders", token=token)
        self.assertEqual(status, 200)
        self.assertIn(order_id, {order["id"] for order in response["orders"]})
        for next_status in (IN_PROGRESS, COMPLETE):
            code, result = self.call(f"/orders/{order_id}/status", {"status": next_status}, token)
            self.assertEqual(code, 200)
            self.assertEqual(result["order"]["status"], next_status)
            self.assertEqual(self.desk.order(order_id)["status"], next_status)
            self.assertEqual(result["order"]["total_cents"], 250100)
        self.desk.update_status(order_id, CLOSED)
        _, details = self.call(f"/orders/{order_id}", token=token)
        self.assertEqual(details["order"]["status"], CLOSED)

    def test_role_checks_and_scope_apply_through_http(self):
        order_id = self.new_order()
        other = self.sign_in("other")
        self.assertEqual(self.call("/orders", token=other), (200, {"orders": []}))
        self.assertEqual(self.call(f"/orders/{order_id}", token=other)[0], 403)
        self.assertEqual(self.call("/statistics", token=other)[0], 403)
        manager = self.sign_in("manager")
        self.assertEqual(self.call("/orders", token=manager)[0], 403)
        self.assertEqual(self.call("/statistics", token=manager)[0], 200)

    def test_create_and_delete_order_with_items(self):
        token = self.sign_in("reception")
        status, result = self.call("/orders", {
            "vehicle_id": str(self.car), "received_on": date.today().isoformat(),
            "mileage": "700", "request_text": "Проверка создания и удаления",
        }, token)
        self.assertEqual(status, 201)
        record_id = result["id"]
        self.desk.add_order_item(record_id, self.service, 1)
        mechanic = self.sign_in("mechanic")
        self.assertEqual(self.call(f"/orders/{record_id}/delete", {}, mechanic)[0], 403)
        self.assertEqual(self.call(f"/orders/{record_id}/delete", {}, token), (204, None))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM work_order_items WHERE work_order_id = ?",
                                        (record_id,)).fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM work_orders WHERE id = ?",
                                        (record_id,)).fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM vehicles WHERE id = ?",
                                        (self.car,)).fetchone()[0], 1)

    def test_session_and_origin(self):
        self.assertEqual(self.call("/orders")[0], 401)
        self.assertEqual(self.call("/health", origin="http://localhost:8081")[0], 200)
        self.assertEqual(self.call("/health", origin="http://other.local")[0], 403)
        token = self.sign_in("reception")
        self.assertEqual(self.call("/session/logout", {}, token), (204, None))
        self.assertEqual(self.call("/orders", token=token)[0], 401)


if __name__ == "__main__":
    unittest.main()
