"""Настольное приложение MotorPlus Auto Service."""

import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from motorplus import ROLES, ValidationError, authenticate, bootstrap_manager, connect_database, has_employees
from screens import EmployeesTab, OrdersTab, ServicesTab, StatisticsTab, VehiclesTab, show_error

CLIENT_FIELDS = (
    ("last_name", "Фамилия"),
    ("first_name", "Имя"),
    ("middle_name", "Отчество"),
    ("phone", "Телефон"),
)
CANVAS = "#edf2f7"
PAPER = "#ffffff"
INK = "#162437"
MUTED = "#506278"
LINE = "#d1dce8"
NAVY = "#122338"
AMBER = "#ffca72"


def configure_style(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    body = ("Helvetica", 13)
    bold = ("Helvetica", 13, "bold")

    style.configure(".", font=body, background=CANVAS, foreground=INK)
    style.configure("TFrame", background=CANVAS)
    style.configure("Brand.TFrame", background=NAVY)
    style.configure("Brand.TLabel", background=NAVY, foreground=PAPER, font=("Helvetica", 25, "bold"))
    style.configure("BrandDetail.TLabel", background=NAVY, foreground=AMBER, font=bold)
    style.configure("Card.TFrame", background=PAPER, bordercolor=LINE, borderwidth=1, relief="solid")
    style.configure("Card.TLabel", background=PAPER)
    style.configure("CardTitle.TLabel", background=PAPER, foreground=INK, font=("Helvetica", 19, "bold"))
    style.configure("Section.TLabel", background=CANVAS, foreground=INK, font=("Helvetica", 19, "bold"))
    style.configure("Session.TLabel", background=NAVY, foreground=PAPER)
    style.configure("Muted.TLabel", background=CANVAS, foreground=MUTED)
    style.configure("Empty.TLabel", background=PAPER, foreground=MUTED, justify="center")

    style.configure("TNotebook", background=CANVAS, borderwidth=0, tabmargins=(0, 0, 0, 10))
    style.configure("TNotebook.Tab", padding=(18, 8), font=bold, borderwidth=0)
    style.map(
        "TNotebook.Tab",
        background=[("selected", NAVY), ("active", LINE)],
        foreground=[("selected", PAPER)],
        expand=[("selected", (0, 0, 0, 0))],
    )

    style.configure("Treeview", background=PAPER, fieldbackground=PAPER, foreground=INK,
                    rowheight=36, borderwidth=0)
    style.map("Treeview", background=[("selected", "#dce9ff")], foreground=[("selected", INK)])
    style.configure("Treeview.Heading", padding=(8, 10), font=bold, background="#e5edf6",
                    foreground=INK, borderwidth=0)
    style.map("Treeview.Heading", background=[("active", "#dce8f4")])
    style.configure("TEntry", padding=(9, 6), fieldbackground=PAPER, bordercolor=LINE,
                    lightcolor=LINE, darkcolor=LINE, insertcolor=INK, foreground=INK)
    style.map("TEntry", bordercolor=[("focus", "#416baf")],
              lightcolor=[("focus", "#416baf")], darkcolor=[("focus", "#416baf")])

    style.configure("TButton", font=bold, padding=(12, 8), background="#edf2f8",
                    bordercolor=LINE, lightcolor=LINE, darkcolor=LINE, focuscolor="#507bc0")
    style.map("TButton", background=[("pressed", LINE), ("active", "#e0e9f4")])
    style.configure("Primary.TButton", background=AMBER, bordercolor=AMBER,
                    lightcolor=AMBER, darkcolor=AMBER)
    style.map("Primary.TButton", background=[("pressed", "#edab48"), ("active", "#ffda99")])
    style.configure("Danger.TButton", foreground="#982b3e", background=PAPER)
    style.map("Danger.TButton", background=[("active", "#fff0f2")],
              foreground=[("disabled", MUTED), ("!disabled", "#982b3e")])


class ClientsTab(ttk.Frame):
    def __init__(self, parent, desk):
        super().__init__(parent)
        self.desk = desk
        self.clients = {}
        self.client_id = None
        self.fields = {}
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        table_frame = ttk.Frame(self, style="Card.TFrame", padding=1)
        table_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 16))
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)

        columns = [field for field, _ in CLIENT_FIELDS]
        self.table = ttk.Treeview(table_frame, columns=columns, show="headings", selectmode="browse")
        for (field, label), width in zip(CLIENT_FIELDS, (125, 100, 120, 150)):
            self.table.heading(field, text=label)
            self.table.column(field, width=width, minwidth=70)
        self.table.grid(row=0, column=0, sticky="nsew")
        scrollbar = ttk.Scrollbar(table_frame, orient="vertical", command=self.table.yview)
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.table.configure(yscrollcommand=scrollbar.set)
        self.table.bind("<<TreeviewSelect>>", self.show_selected_client)
        self.table.tag_configure("alternate", background="#f5f8fc")
        self.empty_message = ttk.Label(
            table_frame,
            text="Клиентов пока нет\nДобавьте первого клиента через карточку справа.",
            style="Empty.TLabel",
        )

        form = ttk.Frame(self, style="Card.TFrame", padding=(18, 16))
        form.grid(row=0, column=1, sticky="new")
        form.columnconfigure(0, weight=1)
        form.columnconfigure(1, weight=1)
        ttk.Label(form, text="Карточка клиента", style="CardTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10)
        )
        for row, (field, label) in enumerate(CLIENT_FIELDS):
            label_row = row * 2 + 1
            ttk.Label(form, text=label, style="Card.TLabel").grid(
                row=label_row, column=0, columnspan=2, sticky="w"
            )
            entry = ttk.Entry(form, width=26)
            entry.grid(row=label_row + 1, column=0, columnspan=2, sticky="ew", pady=(3, 7))
            self.fields[field] = entry
        ttk.Button(form, text="Сохранить", style="Primary.TButton", command=self.save_client).grid(
            row=9, column=0, columnspan=2, sticky="ew", pady=(6, 6)
        )
        ttk.Button(form, text="Новый клиент", command=self.new_client).grid(
            row=10, column=0, sticky="ew", padx=(0, 6)
        )
        self.delete_button = ttk.Button(
            form, text="Удалить", style="Danger.TButton", command=self.delete_client
        )
        self.delete_button.grid(row=10, column=1, sticky="ew")
        self.delete_button.state(["disabled"])

        self.status_message = tk.StringVar()
        ttk.Label(self, textvariable=self.status_message, style="Muted.TLabel").grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(12, 0)
        )
        self.refresh()

    def refresh(self):
        clients = self.desk.clients()
        self.clients = {client["id"]: client for client in clients}
        self.table.delete(*self.table.get_children())
        for index, client in enumerate(clients):
            tags = ("alternate",) if index % 2 else ()
            self.table.insert("", "end", iid=str(client["id"]),
                              values=[client[field] for field in self.fields], tags=tags)
        if clients:
            self.empty_message.place_forget()
        else:
            self.empty_message.place(relx=0.5, rely=0.48, anchor="center")
        if self.client_id is not None and self.table.exists(str(self.client_id)):
            self.table.selection_set(str(self.client_id))
            self.table.see(str(self.client_id))
        elif self.client_id is not None:
            self.new_client()
        self.status_message.set(f"Клиентов в базе: {len(clients)}")

    def show_selected_client(self, _event):
        selected = self.table.selection()
        if not selected:
            return

        client_id = int(selected[0])
        client = self.clients[client_id]
        self.client_id = client_id
        for field, entry in self.fields.items():
            entry.delete(0, tk.END)
            entry.insert(0, client[field])
        self.delete_button.state(["!disabled"])

    def new_client(self):
        self.client_id = None
        self.table.selection_remove(*self.table.selection())
        for entry in self.fields.values():
            entry.delete(0, tk.END)
        self.delete_button.state(["disabled"])
        self.fields["last_name"].focus_set()

    def save_client(self):
        try:
            self.client_id = self.desk.save_client(
                self.client_id, *(entry.get() for entry in self.fields.values())
            )
        except (ValidationError, sqlite3.Error) as error:
            show_error(self, error)
            return

        self.refresh()
        self.status_message.set("Карточка клиента сохранена.")

    def delete_client(self):
        if self.client_id is None:
            return
        if not messagebox.askyesno("Удаление клиента", "Удалить выбранного клиента?", parent=self):
            return

        try:
            self.desk.delete_client(self.client_id)
        except sqlite3.IntegrityError:
            messagebox.showwarning(
                "Удаление клиента",
                "К этому клиенту привязан автомобиль. Удаление недоступно.",
                parent=self,
            )
            return
        except (ValidationError, sqlite3.Error) as error:
            show_error(self, error)
            return

        self.new_client()
        self.refresh()
        self.status_message.set("Клиент удалён.")


class MotorPlus:
    def __init__(self, root, database):
        self.root = root
        self.database = database
        header = ttk.Frame(root, style="Brand.TFrame", padding=(24, 12))
        header.pack(fill="x")
        ttk.Label(header, text="MotorPlus", style="Brand.TLabel").pack(side="left")
        ttk.Label(header, text="Auto Service", style="BrandDetail.TLabel").pack(
            side="left", padx=(12, 0), pady=(5, 0)
        )
        self.sign_out = ttk.Button(header, text="Выйти", command=self.show_login)
        self.session = ttk.Label(header, style="Session.TLabel")
        self.content = ttk.Frame(root)
        self.content.pack(fill="both", expand=True, padx=24, pady=(12, 16))
        self.show_login()

    def clear_content(self):
        for widget in self.content.winfo_children():
            widget.destroy()

    def show_login(self):
        self.sign_out.pack_forget()
        self.session.pack_forget()
        self.clear_content()
        setup = not has_employees(self.database)
        form = ttk.Frame(self.content, style="Card.TFrame", padding=(28, 22))
        form.place(relx=0.5, rely=0.46, anchor="center")
        ttk.Label(form, text="Первый запуск" if setup else "Вход сотрудника",
                  style="CardTitle.TLabel").pack(anchor="w", pady=(0, 10))
        if setup:
            ttk.Label(form, style="Card.TLabel", text="Создайте учётную запись руководителя.").pack(
                anchor="w", pady=(0, 12)
            )
        labels = ("ФИО", "Логин", "Пароль, от 12 символов", "Повторите пароль") if setup else ("Логин", "Пароль")
        entries = []
        for label in labels:
            ttk.Label(form, text=label, style="Card.TLabel").pack(anchor="w")
            entry = ttk.Entry(form, width=35, show="•" if "пароль" in label.lower() else "")
            entry.pack(fill="x", pady=(3, 10))
            entries.append(entry)

        def submit(_event=None):
            try:
                values = [entry.get() for entry in entries]
                if setup:
                    name, login, password, confirm = values
                    if password != confirm:
                        raise ValidationError("Пароли не совпадают.")
                    bootstrap_manager(self.database, name, login, password)
                else:
                    login, password = values
                desk = authenticate(self.database, login, password)
            except (ValidationError, sqlite3.Error) as error:
                show_error(form, error)
                return
            self.show_workspace(desk)

        ttk.Button(form, text="Создать руководителя" if setup else "Войти",
                   style="Primary.TButton", command=submit).pack(fill="x", pady=(6, 0))
        for entry in entries:
            entry.bind("<Return>", submit)
        entries[0].focus_set()

    def show_workspace(self, desk):
        self.clear_content()
        self.sign_out.pack(side="right")
        self.session.configure(text=f"{desk.full_name}  ·  {ROLES[desk.role]}")
        self.session.pack(side="right", padx=(0, 14))
        notebook = ttk.Notebook(self.content)
        notebook.pack(fill="both", expand=True)
        pages = {
            "receptionist": (("Клиенты", ClientsTab), ("Автомобили", VehiclesTab), ("Заказы", OrdersTab)),
            "mechanic": (("Мои заказы", OrdersTab),),
            "manager": (("Услуги", ServicesTab), ("Сотрудники", EmployeesTab), ("Статистика", StatisticsTab)),
        }
        for title, panel in pages[desk.role]:
            notebook.add(panel(notebook, desk), text=title)

        def refresh_tab(_event=None):
            selected = notebook.select()
            if selected:
                try:
                    notebook.nametowidget(selected).refresh()
                except (ValidationError, sqlite3.Error) as error:
                    show_error(notebook, error)

        notebook.bind("<<NotebookTabChanged>>", refresh_tab)
        refresh_tab()


def main():
    root = tk.Tk()
    root.title("MotorPlus Auto Service")
    root.geometry("1010x640")
    root.minsize(820, 620)
    configure_style(root)
    root.configure(background=CANVAS)

    try:
        connection = connect_database()
    except (OSError, sqlite3.Error) as error:
        root.withdraw()
        messagebox.showerror("База данных", f"Не удалось открыть базу данных. {error}", parent=root)
        root.destroy()
        return 1

    try:
        MotorPlus(root, connection)
        root.mainloop()
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
