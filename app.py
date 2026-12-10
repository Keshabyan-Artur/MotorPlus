"""Настольное приложение «Автосервис»."""

import sqlite3
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

PROJECT_DIR = Path(__file__).resolve().parent
CLIENT_FIELDS = (
    ("last_name", "Фамилия"),
    ("first_name", "Имя"),
    ("middle_name", "Отчество"),
    ("phone", "Телефон"),
)


def connect_database(directory=PROJECT_DIR):
    connection = sqlite3.connect(directory / "avtoservis.db")
    try:
        # SQLite включает проверку внешних ключей для каждого соединения отдельно.
        connection.execute("PRAGMA foreign_keys = ON")
        schema = (directory / "schema.sql").read_text(encoding="utf-8")
        connection.executescript(schema)
    except (OSError, sqlite3.Error):
        connection.close()
        raise
    return connection


class ClientsTab(ttk.Frame):
    def __init__(self, parent, connection):
        super().__init__(parent, padding=16)
        self.connection = connection
        self.client_id = None
        self.fields = {}
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        table_frame = ttk.Frame(self)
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

        form = ttk.LabelFrame(self, text="Карточка клиента", padding=12)
        form.grid(row=0, column=1, sticky="new")
        form.columnconfigure(0, weight=1)
        for row, (field, label) in enumerate(CLIENT_FIELDS):
            ttk.Label(form, text=label).grid(row=row * 2, column=0, sticky="w")
            entry = ttk.Entry(form, width=25)
            entry.grid(row=row * 2 + 1, column=0, sticky="ew", pady=(2, 8))
            self.fields[field] = entry
        ttk.Button(form, text="Сохранить", command=self.save_client).grid(
            row=8, column=0, sticky="ew", pady=(4, 4)
        )
        ttk.Button(form, text="Новый клиент", command=self.new_client).grid(
            row=9, column=0, sticky="ew", pady=(0, 4)
        )
        self.delete_button = ttk.Button(form, text="Удалить", command=self.delete_client)
        self.delete_button.grid(row=10, column=0, sticky="ew")
        self.delete_button.state(["disabled"])

        self.status_message = tk.StringVar()
        ttk.Label(self, textvariable=self.status_message).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(12, 0)
        )
        self.refresh()

    def refresh(self):
        clients = self.connection.execute(
            """
            SELECT id, last_name, first_name, COALESCE(middle_name, ''), phone
            FROM clients
            """
        ).fetchall()
        # casefold сортирует русские фамилии без учёта регистра.
        clients.sort(key=lambda client: (client[1].casefold(), client[2].casefold(), client[0]))
        self.table.delete(*self.table.get_children())
        for client_id, *values in clients:
            self.table.insert("", "end", iid=str(client_id), values=values)
        if self.client_id is not None and self.table.exists(str(self.client_id)):
            self.table.selection_set(str(self.client_id))
            self.table.see(str(self.client_id))
        self.status_message.set(f"Клиентов в базе: {len(clients)}")

    def show_selected_client(self, _event):
        selected = self.table.selection()
        if not selected:
            return

        client_id = int(selected[0])
        values = self.connection.execute(
            """
            SELECT last_name, first_name, COALESCE(middle_name, ''), phone
            FROM clients WHERE id = ?
            """,
            (client_id,),
        ).fetchone()
        if values is None:
            self.new_client()
            self.refresh()
            return

        self.client_id = client_id
        for entry, value in zip(self.fields.values(), values):
            entry.delete(0, tk.END)
            entry.insert(0, value)
        self.delete_button.state(["!disabled"])

    def new_client(self):
        self.client_id = None
        self.table.selection_remove(*self.table.selection())
        for entry in self.fields.values():
            entry.delete(0, tk.END)
        self.delete_button.state(["disabled"])
        self.fields["last_name"].focus_set()

    def save_client(self):
        last_name, first_name, middle_name, phone = [
            entry.get().strip() for entry in self.fields.values()
        ]
        if not all((last_name, first_name, phone)):
            messagebox.showwarning("Заполните карточку", "Укажите фамилию, имя и телефон.", parent=self)
            return

        values = (last_name, first_name, middle_name or None, phone)
        try:
            with self.connection:
                if self.client_id is None:
                    result = self.connection.execute(
                        "INSERT INTO clients (last_name, first_name, middle_name, phone) VALUES (?, ?, ?, ?)",
                        values,
                    )
                    saved_id = result.lastrowid
                else:
                    result = self.connection.execute(
                        "UPDATE clients SET last_name = ?, first_name = ?, middle_name = ?, phone = ? WHERE id = ?",
                        (*values, self.client_id),
                    )
                    if result.rowcount == 0:
                        self.new_client()
                        self.refresh()
                        self.status_message.set("Клиент уже удалён.")
                        return
                    saved_id = self.client_id
        except sqlite3.Error as error:
            messagebox.showerror("Сохранение клиента", f"Ошибка базы данных. {error}", parent=self)
            return

        self.client_id = saved_id
        self.refresh()
        self.status_message.set("Карточка клиента сохранена.")

    def delete_client(self):
        if self.client_id is None:
            return
        if not messagebox.askyesno("Удаление клиента", "Удалить выбранного клиента?", parent=self):
            return

        try:
            with self.connection:
                result = self.connection.execute("DELETE FROM clients WHERE id = ?", (self.client_id,))
        except sqlite3.IntegrityError:
            messagebox.showwarning(
                "Удаление клиента",
                "К этому клиенту привязан автомобиль. Удаление недоступно.",
                parent=self,
            )
            return
        except sqlite3.Error as error:
            messagebox.showerror("Удаление клиента", f"Ошибка базы данных. {error}", parent=self)
            return

        self.new_client()
        self.refresh()
        self.status_message.set("Клиент удалён." if result.rowcount else "Клиент уже удалён.")


def main():
    root = tk.Tk()
    root.title("Автосервис")
    root.geometry("850x460")
    root.minsize(720, 365)

    try:
        connection = connect_database()
    except (OSError, sqlite3.Error) as error:
        root.withdraw()
        messagebox.showerror("База данных", f"Не удалось открыть базу данных. {error}", parent=root)
        root.destroy()
        return 1

    try:
        notebook = ttk.Notebook(root)
        notebook.pack(fill="both", expand=True)
        notebook.add(ClientsTab(notebook, connection), text="Клиенты")
        root.mainloop()
    finally:
        connection.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
