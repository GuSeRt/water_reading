import os
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from pathlib import Path


MAX_LITERS = 999_999_999_999


def database_path() -> Path:
    app_data = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME")
    data_home = Path(app_data) if app_data else Path.home() / ".local" / "share"
    return data_home / "WaterMeterReadings" / "readings.sqlite3"


def parse_volume(text: str) -> int:
    value = text.strip().replace(",", ".")
    match = re.fullmatch(r"([0-9]{1,9})(?:\.([0-9]{1,3}))?", value)
    if not match:
        raise ValueError("Введите число от 0 до 999999999,999 с точностью до трёх знаков.")
    whole, fraction = match.groups()
    return int(whole) * 1000 + int((fraction or "").ljust(3, "0"))


def format_volume(liters: int) -> str:
    whole, fraction = divmod(liters, 1000)
    return f"{whole},{fraction:03d}"


@dataclass(frozen=True)
class Reading:
    id: int
    day: date
    cold: int
    hot: int


class ReadingChangedError(ValueError):
    """The selected reading was modified in another window."""


class ReadingStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                """
                CREATE TABLE IF NOT EXISTS readings (
                    id INTEGER PRIMARY KEY,
                    day TEXT NOT NULL UNIQUE,
                    cold INTEGER NOT NULL CHECK (cold BETWEEN 0 AND 999999999999),
                    hot INTEGER NOT NULL CHECK (hot BETWEEN 0 AND 999999999999)
                )
                """
            )

    def all(self) -> list[Reading]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id, day, cold, hot FROM readings ORDER BY day DESC")
            return [Reading(id_, date.fromisoformat(day), cold, hot) for id_, day, cold, hot in rows]

    def add(self, day: date, cold: int, hot: int) -> int:
        iso_day = day.isoformat()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self._validate(db, iso_day, cold, hot)
            entry = db.execute(
                "INSERT INTO readings (day, cold, hot) VALUES (?, ?, ?)", (iso_day, cold, hot)
            )
            return entry.lastrowid

    def update(self, original: Reading, day: date, cold: int, hot: int) -> None:
        iso_day = day.isoformat()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old_values = (original.day.isoformat(), original.cold, original.hot)
            current = db.execute(
                "SELECT day, cold, hot FROM readings WHERE id = ?", (original.id,)
            ).fetchone()
            if current != old_values:
                raise ReadingChangedError("Запись уже изменена или удалена. Журнал будет обновлён.")
            self._validate(db, iso_day, cold, hot, exclude_id=original.id)
            db.execute(
                "UPDATE readings SET day = ?, cold = ?, hot = ? WHERE id = ?",
                (iso_day, cold, hot, original.id),
            )

    def delete(self, reading: Reading) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            result = db.execute(
                "DELETE FROM readings WHERE id = ? AND day = ? AND cold = ? AND hot = ?",
                (reading.id, reading.day.isoformat(), reading.cold, reading.hot),
            )
            if result.rowcount == 0:
                raise ReadingChangedError("Запись уже изменена или удалена. Журнал будет обновлён.")

    @staticmethod
    def _validate(
        db: sqlite3.Connection, day: str, cold: int, hot: int, exclude_id: int | None = None
    ) -> None:
        if not (0 <= cold <= MAX_LITERS and 0 <= hot <= MAX_LITERS):
            raise ValueError("Показания выходят за допустимый диапазон.")
        same_day = db.execute(
            "SELECT 1 FROM readings WHERE day = ? AND id IS NOT ?", (day, exclude_id)
        ).fetchone()
        if same_day:
            raise ValueError("Показания за эту дату уже есть в журнале.")

        previous = db.execute(
            "SELECT day, cold, hot FROM readings WHERE day < ? AND id IS NOT ? ORDER BY day DESC LIMIT 1",
            (day, exclude_id),
        ).fetchone()
        following = db.execute(
            "SELECT day, cold, hot FROM readings WHERE day > ? AND id IS NOT ? ORDER BY day ASC LIMIT 1",
            (day, exclude_id),
        ).fetchone()

        if previous and (cold < previous[1] or hot < previous[2]):
            neighbor = date.fromisoformat(previous[0])
            raise ValueError(f"Показания не могут быть меньше значений за {neighbor:%d.%m.%Y}.")
        if following and (cold > following[1] or hot > following[2]):
            neighbor = date.fromisoformat(following[0])
            raise ValueError(f"Показания не могут быть больше значений за {neighbor:%d.%m.%Y}.")
