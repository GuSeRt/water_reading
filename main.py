import sqlite3
import tkinter as tk
from datetime import date, datetime
from tkinter import messagebox, ttk

from storage import Reading, ReadingChangedError, ReadingStore, database_path, format_volume, parse_volume


DATE_FORMAT = "%d.%m.%Y"
BACKGROUND = "#f1f5f9"
SURFACE = "#ffffff"
INK = "#14253c"
MUTED = "#4a5e75"
BLUE = "#1558b0"


class WaterMeterApp:
    def __init__(self, root: tk.Tk, store: ReadingStore) -> None:
        self.root = root
        self.store = store
        self.day = tk.StringVar(root, date.today().strftime(DATE_FORMAT))
        self.cold = tk.StringVar(root)
        self.hot = tk.StringVar(root)
        self.status = tk.StringVar(root)
        self.editing: Reading | None = None
        self.rows: dict[str, Reading] = {}

        root.title("Счётчики воды")
        root.geometry("860x570")
        root.minsize(760, 510)
        root.configure(bg=BACKGROUND)
        self._set_styles()

        content = ttk.Frame(root, padding=24)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="Счётчики воды", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            content, text="Показания холодной и горячей воды", style="Muted.TLabel"
        ).pack(anchor="w", pady=(2, 18))

        self._build_form(content)
        ttk.Label(content, textvariable=self.status, style="Muted.TLabel").pack(
            anchor="w", pady=(8, 14)
        )
        self._build_history(content)
        self._refresh_history()
        self.cold_entry.focus_set()

    def _set_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", font=("Segoe UI", 10), foreground=INK)
        style.configure("TFrame", background=BACKGROUND)
        style.configure("TLabel", background=BACKGROUND)
        style.configure("Title.TLabel", font=("Segoe UI", 25, "bold"))
        style.configure("Section.TLabel", font=("Segoe UI", 13, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED)
        style.configure("Card.TFrame", background=SURFACE)
        style.configure("Card.TLabel", background=SURFACE, foreground=MUTED)
        style.configure("TEntry", padding=(8, 5), fieldbackground=SURFACE, bordercolor="#8599b0")
        style.configure("TButton", padding=(12, 6))
        style.configure(
            "Primary.TButton", background=BLUE, foreground=SURFACE, bordercolor=BLUE,
            lightcolor=BLUE, darkcolor=BLUE, focuscolor=SURFACE,
        )
        style.map(
            "Primary.TButton", background=[("pressed", "#104282"), ("active", "#124b95")],
            foreground=[("disabled", "#cddcf0")],
        )
        style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, rowheight=32)
        style.configure(
            "Treeview.Heading", background="#dce8f5", font=("Segoe UI", 10, "bold"), padding=6
        )
        style.map("Treeview", background=[("selected", BLUE)], foreground=[("selected", SURFACE)])

    def _build_form(self, parent: ttk.Frame) -> None:
        form = ttk.Frame(parent, style="Card.TFrame", padding=16)
        form.pack(fill="x")

        fields = (
            ("Дата (ДД.ММ.ГГГГ)", self.day),
            ("Холодная вода (м³)", self.cold),
            ("Горячая вода (м³)", self.hot),
        )
        for column, (label, variable) in enumerate(fields):
            form.columnconfigure(column, weight=1)
            ttk.Label(form, text=label, style="Card.TLabel").grid(row=0, column=column, sticky="w")
            field = ttk.Entry(form, textvariable=variable, width=16)
            field.grid(row=1, column=column, sticky="ew", padx=(0, 12), pady=(5, 0))
            field.bind("<Return>", lambda _event: self.save_reading())
            if variable is self.cold:
                self.cold_entry = field

        self.save_button = ttk.Button(
            form, text="Добавить", style="Primary.TButton", command=self.save_reading
        )
        self.save_button.grid(row=1, column=3, sticky="ew", pady=(5, 0))
        self.cancel_button = ttk.Button(form, text="Отмена", command=self._reset_form)
        self.cancel_button.grid(row=1, column=4, sticky="ew", padx=(8, 0), pady=(5, 0))
        self.cancel_button.grid_remove()

    def _build_history(self, parent: ttk.Frame) -> None:
        toolbar = ttk.Frame(parent)
        toolbar.pack(fill="x")
        ttk.Label(toolbar, text="Журнал показаний", style="Section.TLabel").pack(side="left")
        self.delete_button = ttk.Button(toolbar, text="Удалить", command=self.delete_reading)
        self.delete_button.pack(side="right")
        self.edit_button = ttk.Button(toolbar, text="Изменить", command=self.edit_reading)
        self.edit_button.pack(side="right", padx=(0, 8))

        table = ttk.Frame(parent)
        table.pack(fill="both", expand=True, pady=(8, 0))
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        columns = (
            ("day", "Дата"),
            ("cold", "Холодная, м³"),
            ("hot", "Горячая, м³"),
            ("cold_used", "Расход хол., м³"),
            ("hot_used", "Расход гор., м³"),
        )
        self.history = ttk.Treeview(
            table, columns=[key for key, _ in columns], show="headings", selectmode="browse"
        )
        self.history.grid(row=0, column=0, sticky="nsew")
        self.history.bind("<<TreeviewSelect>>", lambda _event: self._update_actions())
        for key, label in columns:
            self.history.heading(key, text=label)
            self.history.column(key, width=126, minwidth=110, anchor="center")
        self.history.tag_configure("stripe", background="#f2f6fc")

        scroll = ttk.Scrollbar(table, orient="vertical", command=self.history.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.history.configure(yscrollcommand=scroll.set)

        self.history_note = tk.StringVar(self.root)
        ttk.Label(parent, textvariable=self.history_note, style="Muted.TLabel").pack(
            anchor="w", pady=(7, 0)
        )
        self._update_actions()

    def _refresh_history(self) -> None:
        try:
            rows = self.store.all()
        except sqlite3.Error:
            messagebox.showerror("Ошибка базы данных", "Не удалось загрузить журнал.", parent=self.root)
            return

        self.rows = {str(reading.id): reading for reading in rows}
        self.history.delete(*self.history.get_children())
        for index, reading in enumerate(rows):
            previous = rows[index + 1] if index + 1 < len(rows) else None
            values = (
                reading.day.strftime(DATE_FORMAT),
                format_volume(reading.cold),
                format_volume(reading.hot),
                format_volume(reading.cold - previous.cold) if previous else "—",
                format_volume(reading.hot - previous.hot) if previous else "—",
            )
            tag = ("stripe",) if index % 2 else ()
            self.history.insert("", "end", iid=str(reading.id), values=values, tags=tag)

        self.history_note.set(
            "Расход считается от предыдущей записи по дате." if rows else "Журнал пока пуст."
        )
        self._update_actions()

    def _selected_reading(self) -> Reading | None:
        selection = self.history.selection()
        return self.rows.get(selection[0]) if selection else None

    def _update_actions(self) -> None:
        state = "normal" if self.editing is None and self._selected_reading() else "disabled"
        self.edit_button.configure(state=state)
        self.delete_button.configure(state=state)

    def edit_reading(self) -> None:
        reading = self._selected_reading()
        if reading is None:
            return

        self.editing = reading
        self.day.set(reading.day.strftime(DATE_FORMAT))
        self.cold.set(format_volume(reading.cold))
        self.hot.set(format_volume(reading.hot))
        self.save_button.configure(text="Сохранить")
        self.cancel_button.grid()
        self.status.set(f"Редактирование показаний за {reading.day:{DATE_FORMAT}}.")
        self._update_actions()
        self.cold_entry.focus_set()

    def _reset_form(self) -> None:
        self.editing = None
        self.day.set(date.today().strftime(DATE_FORMAT))
        self.cold.set("")
        self.hot.set("")
        self.status.set("")
        self.save_button.configure(text="Добавить")
        self.cancel_button.grid_remove()
        self._update_actions()
        self.cold_entry.focus_set()

    def delete_reading(self) -> None:
        reading = self._selected_reading()
        if reading is None or not messagebox.askyesno(
            "Удаление показаний", f"Удалить показания за {reading.day:{DATE_FORMAT}}?", parent=self.root
        ):
            return

        try:
            self.store.delete(reading)
        except ReadingChangedError as error:
            messagebox.showerror("Не удалось удалить показания", str(error), parent=self.root)
            self._refresh_history()
            return
        except sqlite3.Error:
            messagebox.showerror("Ошибка базы данных", "Не удалось удалить показания.", parent=self.root)
            return

        self._refresh_history()
        self.status.set(f"Показания за {reading.day:{DATE_FORMAT}} удалены.")

    def save_reading(self) -> None:
        try:
            day = datetime.strptime(self.day.get().strip(), DATE_FORMAT).date()
        except ValueError:
            messagebox.showerror("Проверьте дату", "Введите дату в формате ДД.ММ.ГГГГ.", parent=self.root)
            return

        try:
            cold = parse_volume(self.cold.get())
            hot = parse_volume(self.hot.get())
            if self.editing is None:
                self.store.add(day, cold, hot)
            else:
                self.store.update(self.editing, day, cold, hot)
        except ReadingChangedError as error:
            messagebox.showerror("Не удалось сохранить показания", str(error), parent=self.root)
            self._reset_form()
            self._refresh_history()
            return
        except ValueError as error:
            messagebox.showerror("Проверьте показания", str(error), parent=self.root)
            return
        except sqlite3.Error:
            messagebox.showerror("Ошибка базы данных", "Не удалось сохранить показания.", parent=self.root)
            return

        self._reset_form()
        self.status.set(f"Показания за {day:{DATE_FORMAT}} сохранены.")
        self._refresh_history()


def main() -> None:
    root = tk.Tk()
    path = database_path()
    try:
        WaterMeterApp(root, ReadingStore(path))
    except (OSError, sqlite3.Error):
        root.withdraw()
        messagebox.showerror("Ошибка базы данных", f"Не удалось открыть файл:\n{path}", parent=root)
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
