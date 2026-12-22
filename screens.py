"""Окна справочников, заказов и статистики MotorPlus."""

import sqlite3
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from motorplus import EDITABLE, ROLES, STATUSES, ValidationError, money
from print_order import render_order


def show_error(parent, error):
    if isinstance(error, sqlite3.IntegrityError):
        detail = str(error)
        if "UNIQUE constraint" in detail:
            detail = "Такой госномер, логин или название уже есть в базе."
        elif "FOREIGN KEY constraint" in detail:
            detail = "Запись связана с другими данными. Удаление недоступно либо выбранная запись уже удалена."
    elif isinstance(error, sqlite3.Error):
        detail = "Операция с базой не выполнена. Повторите попытку."
    else:
        detail = str(error)
    messagebox.showwarning("MotorPlus", detail, parent=parent)


class FieldsDialog(tk.Toplevel):
    """Форма с проверкой на месте. После ошибки значения остаются на экране."""

    def __init__(self, parent, title, fields, submit):
        super().__init__(parent)
        self.title(title)
        self.transient(parent.winfo_toplevel())
        self.resizable(False, False)
        panel = ttk.Frame(self, padding=22)
        panel.pack(fill="both", expand=True)
        panel.columnconfigure(0, weight=1)
        widgets = []
        for row, (label, initial, choices, hidden) in enumerate(fields):
            ttk.Label(panel, text=label).grid(row=2 * row, column=0, sticky="w")
            if choices is not None:
                widget = ttk.Combobox(panel, values=tuple(choices), state="readonly", width=42)
                widget.set(initial)
            else:
                widget = ttk.Entry(panel, width=44, show="•" if hidden else "")
                widget.insert(0, initial)
            widget.grid(row=2 * row + 1, column=0, sticky="ew", pady=(3, 10))
            widgets.append((widget, choices))

        def save():
            try:
                values = [choices.get(widget.get()) if choices is not None else widget.get()
                          for widget, choices in widgets]
                submit(*values)
            except (ValidationError, sqlite3.Error) as error:
                show_error(self, error)
            else:
                self.destroy()

        buttons = ttk.Frame(panel)
        buttons.grid(row=2 * len(fields), column=0, sticky="e", pady=(4, 0))
        ttk.Button(buttons, text="Отмена", command=self.destroy).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Сохранить", command=save, style="Primary.TButton").pack(side="left")
        self.bind("<Escape>", lambda _event: self.destroy())
        self.bind("<Return>", lambda _event: save())
        self.wait_visibility()
        self.grab_set()
        widgets[0][0].focus_set()


class RecordTable(ttk.Frame):
    def __init__(self, parent, columns):
        super().__init__(parent, style="Card.TFrame", padding=1)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(self, columns=[key for key, _, _ in columns],
                                 show="headings", selectmode="browse", height=5)
        for key, label, width in columns:
            self.tree.heading(key, text=label)
            self.tree.column(key, width=width, minwidth=42)
        self.tree.tag_configure("alternate", background="#f5f8fc")
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scrollbar.set)

    @property
    def selected(self):
        rows = self.tree.selection()
        return int(rows[0]) if rows else None

    def replace(self, rows, select=None):
        self.tree.delete(*self.tree.get_children())
        for index, (record_id, values) in enumerate(rows):
            tags = ("alternate",) if index % 2 else ()
            self.tree.insert("", "end", iid=str(record_id), values=values, tags=tags)
        if select is not None and self.tree.exists(str(select)):
            self.tree.selection_set(str(select))
            self.tree.see(str(select))


class CatalogTab(ttk.Frame):
    def __init__(self, parent, title, columns, load, list_values):
        super().__init__(parent)
        self.load = load
        self.list_values = list_values
        self.records = {}
        self.toolbar = ttk.Frame(self)
        self.toolbar.pack(fill="x", pady=(0, 10))
        ttk.Label(self.toolbar, text=title, style="Section.TLabel").pack(side="left")
        self.table = RecordTable(self, columns)
        self.table.pack(fill="both", expand=True)
        self.status = tk.StringVar()
        ttk.Label(self, textvariable=self.status, style="Muted.TLabel").pack(anchor="w", pady=(10, 0))

    def refresh(self, select=None):
        records = self.load()
        self.records = {row["id"]: row for row in records}
        self.table.replace(((row["id"], self.list_values(row)) for row in records), select)
        self.status.set(f"Записей: {len(records)}")

    def selection(self):
        row = self.records.get(self.table.selected)
        if row is None:
            messagebox.showinfo("MotorPlus", "Сначала выберите строку в таблице.", parent=self)
        return row

    def edit_buttons(self, add, edit, delete):
        ttk.Button(self.toolbar, text="Удалить", style="Danger.TButton", command=delete).pack(side="right")
        ttk.Button(self.toolbar, text="Изменить", command=edit).pack(side="right", padx=8)
        ttk.Button(self.toolbar, text="Добавить", style="Primary.TButton", command=add).pack(side="right")
        self.table.tree.bind("<Double-1>", lambda _event: edit())

    def delete_selected(self, delete):
        row = self.selection()
        if row is None or not messagebox.askyesno("Подтверждение", "Удалить выбранную запись?", parent=self):
            return
        try:
            delete(row["id"])
            self.refresh()
        except (ValidationError, sqlite3.Error) as error:
            show_error(self, error)


class VehiclesTab(CatalogTab):
    def __init__(self, parent, desk):
        self.desk = desk
        super().__init__(parent, "Автомобили клиентов",
                         (("plate", "Госномер", 120), ("make", "Марка", 120),
                          ("model", "Модель", 130), ("owner", "Владелец", 220)),
                         desk.vehicles, lambda row: (row["registration_number"], row["make"],
                                                     row["model"], row["owner"]))
        self.edit_buttons(lambda: self.open_form(), lambda: self.open_form(edit=True),
                          lambda: self.delete_selected(desk.delete_vehicle))

    def open_form(self, edit=False):
        row = self.selection() if edit else None
        if edit and row is None:
            return
        owners = {f'{c["last_name"]} {c["first_name"]} · № {c["id"]}': c["id"] for c in self.desk.clients()}
        if not owners:
            messagebox.showinfo("Автомобили", "Сначала добавьте клиента.", parent=self)
            return
        selected = next((name for name, key in owners.items() if row and key == row["client_id"]), "")

        def save(owner, make, model, plate):
            if owner is None:
                raise ValidationError("Выберите владельца.")
            record_id = self.desk.save_vehicle(row["id"] if row else None, owner, make, model, plate)
            self.refresh(record_id)

        return FieldsDialog(self, "Карточка автомобиля", (
            ("Владелец", selected, owners, False),
            ("Марка", row["make"] if row else "", None, False),
            ("Модель", row["model"] if row else "", None, False),
            ("Госномер", row["registration_number"] if row else "", None, False),
        ), save)


class ServicesTab(CatalogTab):
    def __init__(self, parent, desk):
        self.desk = desk
        super().__init__(parent, "Прайс-лист",
                         (("name", "Услуга", 400), ("price", "Цена", 150)),
                         desk.services, lambda row: (row["name"], money(row["price_cents"])))
        self.edit_buttons(lambda: self.open_form(), lambda: self.open_form(edit=True),
                          lambda: self.delete_selected(desk.delete_service))

    def open_form(self, edit=False):
        row = self.selection() if edit else None
        if edit and row is None:
            return
        price = "" if row is None else f'{row["price_cents"] // 100},{row["price_cents"] % 100:02d}'

        def save(name, value):
            record_id = self.desk.save_service(row["id"] if row else None, name, value)
            self.refresh(record_id)

        return FieldsDialog(self, "Карточка услуги", (
            ("Название услуги", row["name"] if row else "", None, False),
            ("Цена, руб.", price, None, False),
        ), save)


class EmployeesTab(CatalogTab):
    def __init__(self, parent, desk):
        self.desk = desk
        super().__init__(parent, "Учётные записи сотрудников",
                         (("name", "ФИО", 250), ("login", "Логин", 140), ("role", "Роль", 180)),
                         desk.employees, lambda row: (row["full_name"], row["login"], ROLES[row["role"]]))
        ttk.Button(self.toolbar, text="Добавить сотрудника", style="Primary.TButton",
                   command=self.open_form).pack(side="right")

    def open_form(self):
        def save(name, login, role, password):
            record_id = self.desk.create_employee(name, login, role, password)
            self.refresh(record_id)

        return FieldsDialog(self, "Новый сотрудник", (
            ("ФИО", "", None, False),
            ("Логин", "", None, False),
            ("Роль", "", {label: key for key, label in ROLES.items()}, False),
            ("Пароль, от 12 символов", "", None, True),
        ), save)


class OrdersTab(ttk.Frame):
    def __init__(self, parent, desk):
        super().__init__(parent)
        self.desk = desk
        toolbar = ttk.Frame(self)
        toolbar.pack(fill="x", pady=(0, 10))
        ttk.Label(toolbar, text="Мои заказы" if desk.role == "mechanic" else "Журнал заказов",
                  style="Section.TLabel").pack(side="left")
        ttk.Button(toolbar, text="Открыть заказ", command=self.open_order).pack(side="right")
        if desk.role == "receptionist":
            ttk.Button(toolbar, text="Новый заказ", style="Primary.TButton",
                       command=self.new_order).pack(side="right", padx=(0, 8))

        filters = ttk.Frame(self)
        filters.pack(fill="x", pady=(0, 12))
        self.search = tk.StringVar()
        self.status = tk.StringVar(value="Все")
        self.start = tk.StringVar()
        self.end = tk.StringVar()
        for index, (label, value, width) in enumerate((
            ("Номер, госномер или фамилия", self.search, 24), ("Статус", self.status, 12),
            ("Приём с (ГГГГ-ММ-ДД)", self.start, 14), ("Приём по (ГГГГ-ММ-ДД)", self.end, 14),
        )):
            ttk.Label(filters, text=label).grid(row=0, column=index, sticky="w", padx=(0, 8))
            if value is self.status:
                widget = ttk.Combobox(filters, textvariable=value, width=width,
                                      values=("Все", *STATUSES), state="readonly")
            else:
                widget = ttk.Entry(filters, textvariable=value, width=width)
                widget.bind("<Return>", lambda _event: self.refresh())
            widget.grid(row=1, column=index, sticky="ew", padx=(0, 8), pady=(3, 0))
        ttk.Button(filters, text="Найти", command=self.refresh).grid(row=1, column=4, sticky="ew")
        filters.columnconfigure(0, weight=1)
        self.table = RecordTable(self, (
            ("id", "№", 45), ("date", "Приём", 105), ("plate", "Госномер", 110),
            ("client", "Клиент", 155), ("status", "Статус", 115), ("money", "Сумма", 105),
        ))
        self.table.pack(fill="both", expand=True)
        self.table.tree.bind("<Double-1>", lambda _event: self.open_order())
        self.count = tk.StringVar()
        ttk.Label(self, textvariable=self.count, style="Muted.TLabel").pack(anchor="w", pady=(10, 0))

    def refresh(self, select=None):
        status = "" if self.status.get() == "Все" else self.status.get()
        try:
            rows = self.desk.orders(self.search.get(), status, self.start.get(), self.end.get())
        except (ValidationError, sqlite3.Error) as error:
            show_error(self, error)
            return
        self.table.replace((
            (row["id"], (row["id"], row["received_on"], row["registration_number"],
                         f'{row["last_name"]} {row["first_name"]}', row["status"], money(row["total_cents"])))
            for row in rows
        ), select)
        self.count.set(f"Найдено заказов: {len(rows)}")

    def new_order(self):
        vehicles = {f'{v["registration_number"]} · {v["make"]} {v["model"]}': v["id"]
                    for v in self.desk.vehicles()}
        if not vehicles:
            messagebox.showinfo("Заказы", "Сначала добавьте автомобиль клиента.", parent=self)
            return

        def save(vehicle, received_on, mileage, request):
            if vehicle is None:
                raise ValidationError("Выберите автомобиль.")
            record_id = self.desk.create_order(vehicle, received_on, mileage, request)
            for variable in (self.search, self.start, self.end):
                variable.set("")
            self.status.set("Все")
            self.refresh(record_id)

        return FieldsDialog(self, "Приём автомобиля", (
            ("Автомобиль", "", vehicles, False),
            ("Дата приёма (ГГГГ-ММ-ДД)", date.today().isoformat(), None, False),
            ("Пробег, км", "", None, False),
            ("Причина обращения", "", None, False),
        ), save)

    def open_order(self):
        record_id = self.table.selected
        if record_id is None:
            messagebox.showinfo("Заказы", "Сначала выберите заказ в журнале.", parent=self)
            return
        try:
            return OrderWindow(self, self.desk, record_id)
        except (ValidationError, sqlite3.Error) as error:
            show_error(self, error)


class OrderWindow(tk.Toplevel):
    def __init__(self, parent, desk, record_id):
        row = desk.order(record_id)
        super().__init__(parent)
        self.parent_tab = parent
        self.desk = desk
        self.record_id = record_id
        self.title(f"Заказ-наряд № {record_id}")
        self.transient(parent.winfo_toplevel())
        self.geometry("760x620")
        self.minsize(680, 555)
        panel = ttk.Frame(self, padding=20)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text=f"Заказ-наряд № {record_id}", style="Section.TLabel").pack(anchor="w")
        self.details = ttk.Label(panel, justify="left", wraplength=670)
        self.details.pack(anchor="w", pady=(8, 12))
        self.items = RecordTable(panel, (("service", "Работа", 240), ("qty", "Кол-во", 75),
                                         ("unit", "Цена", 110), ("total", "Сумма", 110)))
        self.items.pack(fill="both", expand=True)
        self.total = ttk.Label(panel, style="Section.TLabel")
        self.total.pack(anchor="e", pady=(8, 10))
        self.actions = ttk.Frame(panel)
        self.actions.pack(fill="x")
        self.refresh(row)
        self.wait_visibility()
        self.grab_set()
        self.bind("<Escape>", lambda _event: self.destroy())

    def refresh(self, row=None):
        row = row if row is not None else self.desk.order(self.record_id)
        self.details.configure(text=(
            f'{row["received_on"]}   •   {row["status"]}   •   {row["mileage_km"]} км\n'
            f'{row["make"]} {row["model"]}   ·   {row["registration_number"]}\n'
            f'{row["last_name"]} {row["first_name"]}   ·   {row["phone"]}\n'
            f'Механик: {row["mechanic"] or "не назначен"}\n{row["request_text"]}'
        ))
        items = self.desk.order_items(self.record_id)
        self.items.replace((item["id"], (item["name"], item["quantity"], money(item["unit_price_cents"]),
                                         money(item["amount_cents"]))) for item in items)
        self.total.configure(text=f'Итого: {money(row["total_cents"])}')
        for widget in self.actions.winfo_children():
            widget.destroy()
        if self.desk.role == "receptionist" and row["status"] in EDITABLE:
            work_actions = ttk.Frame(self.actions)
            work_actions.pack(fill="x", pady=(0, 6))
            for label, fn in (("Добавить работу", self.add_item), ("Убрать работу", self.remove_item),
                              ("Назначить механика", self.assign)):
                ttk.Button(work_actions, text=label, command=fn).pack(side="left", padx=(0, 6))
        order_actions = ttk.Frame(self.actions)
        order_actions.pack(fill="x")
        if self.desk.role == "receptionist":
            ttk.Button(order_actions, text="Сохранить для печати", command=self.export).pack(side="right")
            ttk.Button(order_actions, text="Удалить заказ", style="Danger.TButton",
                       command=self.delete_order).pack(side="left", padx=(0, 6))
        if self.desk.next_statuses(row):
            ttk.Button(order_actions, text="Статус", command=self.change_status,
                       style="Primary.TButton").pack(side="left", padx=(0, 6))
        self.parent_tab.refresh(self.record_id)

    def _dialog(self, title, fields, action):
        def submit(*values):
            action(*values)
            self.refresh()

        dialog = FieldsDialog(self, title, fields, submit)
        dialog.wait_window()
        if self.winfo_exists():
            self.grab_set()

    def assign(self):
        row = self.desk.order(self.record_id)
        choices = {"Не назначен": None}
        choices.update({f'{e["full_name"]} · № {e["id"]}': e["id"] for e in self.desk.mechanics()})
        selected = next((label for label, key in choices.items() if key == row["mechanic_id"]), "Не назначен")
        self._dialog("Назначение механика", (("Механик", selected, choices, False),),
                     lambda mechanic: self.desk.assign_mechanic(self.record_id, mechanic))

    def add_item(self):
        choices = {f'{s["name"]} · {money(s["price_cents"])} · № {s["id"]}': s["id"]
                   for s in self.desk.services()}
        if not choices:
            messagebox.showinfo("Работы", "Попросите руководителя заполнить прайс-лист.", parent=self)
            return

        def save(service, quantity, override):
            if service is None:
                raise ValidationError("Выберите услугу.")
            self.desk.add_order_item(self.record_id, service, quantity, override.strip() or None)

        self._dialog("Позиция заказ-наряда", (
            ("Услуга", "", choices, False),
            ("Количество", "1", None, False),
            ("Согласованная цена, руб. (пусто — по прайсу)", "", None, False),
        ), save)

    def remove_item(self):
        item_id = self.items.selected
        if item_id is None:
            messagebox.showinfo("Работы", "Выберите позицию в таблице.", parent=self)
            return
        if messagebox.askyesno("Работы", "Убрать выбранную работу из заказа?", parent=self):
            try:
                self.desk.delete_order_item(self.record_id, item_id)
                self.refresh()
            except (ValidationError, sqlite3.Error) as error:
                show_error(self, error)

    def change_status(self):
        choices = {status: status for status in self.desk.next_statuses(self.desk.order(self.record_id))}
        self._dialog("Статус заказ-наряда", (("Новый статус", "", choices, False),),
                     lambda status: self.desk.update_status(self.record_id, status))

    def delete_order(self):
        if not messagebox.askyesno("Удаление заказ-наряда",
                                  "Удалить заказ и все его позиции? Отменить удаление нельзя.",
                                  parent=self):
            return
        try:
            self.desk.delete_order(self.record_id)
        except (ValidationError, sqlite3.Error) as error:
            show_error(self, error)
            return
        self.parent_tab.refresh()
        self.destroy()

    def export(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="Сохранить заказ-наряд для печати",
            initialfile=f"motorplus-order-{self.record_id}.html", defaultextension=".html",
            filetypes=(("HTML", "*.html"),),
        )
        if path:
            try:
                Path(path).write_text(render_order(*self.desk.print_data(self.record_id)), encoding="utf-8")
            except (OSError, sqlite3.Error, ValidationError) as error:
                show_error(self, error)
            else:
                messagebox.showinfo("Заказ-наряд", "Файл сохранён. Откройте его в браузере для печати.", parent=self)


class StatisticsTab(ttk.Frame):
    def __init__(self, parent, desk):
        super().__init__(parent)
        self.desk = desk
        ttk.Label(self, text="Закрытые заказ-наряды", style="Section.TLabel").pack(anchor="w")
        filters = ttk.Frame(self)
        filters.pack(fill="x", pady=16)
        self.start, self.end = tk.StringVar(), tk.StringVar()
        for column, (label, variable) in enumerate((("Закрыт с (ГГГГ-ММ-ДД)", self.start),
                                                     ("Закрыт по (ГГГГ-ММ-ДД)", self.end))):
            ttk.Label(filters, text=label).grid(row=0, column=column, sticky="w", padx=(0, 12))
            ttk.Entry(filters, textvariable=variable, width=18).grid(
                row=1, column=column, sticky="ew", padx=(0, 12), pady=(3, 0)
            )
        ttk.Button(filters, text="Рассчитать", style="Primary.TButton", command=self.refresh).grid(row=1, column=2)
        cards = ttk.Frame(self)
        cards.pack(fill="x")
        self.metrics = {}
        for index, (key, caption) in enumerate((("count", "Заказов"), ("average", "Средняя стоимость"),
                                                ("minimum", "Минимум"), ("maximum", "Максимум"))):
            cards.columnconfigure(index, weight=1)
            card = ttk.Frame(cards, style="Card.TFrame", padding=(14, 18))
            card.grid(row=0, column=index, sticky="nsew", padx=(0, 8 if index < 3 else 0))
            ttk.Label(card, text=caption, style="Card.TLabel").pack(anchor="w")
            metric = tk.StringVar()
            self.metrics[key] = metric
            ttk.Label(card, textvariable=metric, style="CardTitle.TLabel").pack(anchor="w", pady=(8, 0))

    def refresh(self):
        try:
            row = self.desk.statistics(self.start.get(), self.end.get())
        except (ValidationError, sqlite3.Error) as error:
            show_error(self, error)
            return
        self.metrics["count"].set(str(row["count"]))
        for key in ("average", "minimum", "maximum"):
            self.metrics[key].set(money(row[key]) if row[key] is not None else "—")
