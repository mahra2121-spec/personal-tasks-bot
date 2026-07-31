from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass(frozen=True)
class Task:
    id: int
    user_id: int
    text: str
    category: str
    deadline_at: int | None
    importance: str
    is_done: bool
    reminder_sent_at: str | None
    reminder_before_sent_at: str | None
    reminder_due_sent_at: str | None
    reminder_after_sent_at: str | None
    created_at: str
    done_at: str | None


@dataclass(frozen=True)
class Idea:
    id: int
    user_id: int
    text: str
    created_at: str


class TaskStorage:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_db(self) -> None:
        with closing(self._connect()) as connection, connection:
            if not _table_exists(connection, "tasks"):
                _create_tasks_table(connection)
            elif _column_type(connection, "tasks", "deadline_at") != "INTEGER":
                _migrate_tasks_deadline_to_integer(connection)

            _ensure_column(connection, "tasks", "deadline_at", "INTEGER")
            _ensure_column(connection, "tasks", "importance", "TEXT NOT NULL DEFAULT 'medium'")
            _ensure_column(connection, "tasks", "category", "TEXT NOT NULL DEFAULT 'personal'")
            _ensure_column(connection, "tasks", "reminder_sent_at", "TEXT")
            _ensure_column(connection, "tasks", "reminder_before_sent_at", "TEXT")
            _ensure_column(connection, "tasks", "reminder_due_sent_at", "TEXT")
            _ensure_column(connection, "tasks", "reminder_after_sent_at", "TEXT")
            connection.execute(
                """
                UPDATE tasks
                SET reminder_due_sent_at = reminder_sent_at
                WHERE reminder_sent_at IS NOT NULL AND reminder_due_sent_at IS NULL
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_tasks_user_done_deadline
                ON tasks(user_id, is_done, deadline_at)
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS ideas (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute("CREATE INDEX IF NOT EXISTS idx_ideas_user ON ideas(user_id, id)")

    def add_task(
        self,
        user_id: int,
        text: str,
        deadline_at: int | None,
        importance: str,
        category: str = "personal",
    ) -> Task:
        normalized_text = text.strip()
        if not normalized_text:
            raise ValueError("Task text cannot be empty")
        if importance not in {"low", "medium", "high"}:
            raise ValueError("Unknown task importance")
        if category not in {"personal", "work"}:
            raise ValueError("Unknown task category")

        now = _utc_now()
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                INSERT INTO tasks(user_id, text, category, deadline_at, importance, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, normalized_text, category, deadline_at, importance, now),
            )
            task_id = int(cursor.lastrowid)

        return Task(
            id=task_id,
            user_id=user_id,
            text=normalized_text,
            category=category,
            deadline_at=deadline_at,
            importance=importance,
            is_done=False,
            reminder_sent_at=None,
            reminder_before_sent_at=None,
            reminder_due_sent_at=None,
            reminder_after_sent_at=None,
            created_at=now,
            done_at=None,
        )

    def list_tasks(self, user_id: int, include_done: bool = False) -> list[Task]:
        query = "SELECT * FROM tasks WHERE user_id = ?"
        params: list[int] = [user_id]

        if not include_done:
            query += " AND is_done = 0"

        query += " ORDER BY is_done ASC, deadline_at IS NULL ASC, deadline_at ASC, id ASC"

        with closing(self._connect()) as connection, connection:
            rows = connection.execute(query, params).fetchall()

        return [_row_to_task(row) for row in rows]

    def mark_done(self, user_id: int, task_id: int) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET is_done = 1, done_at = ?
                WHERE id = ? AND user_id = ? AND is_done = 0
                """,
                (_utc_now(), task_id, user_id),
            )
            return cursor.rowcount > 0

    def restore_task(self, user_id: int, task_id: int) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET is_done = 0,
                    done_at = NULL,
                    reminder_sent_at = NULL,
                    reminder_before_sent_at = NULL,
                    reminder_due_sent_at = NULL,
                    reminder_after_sent_at = NULL
                WHERE id = ? AND user_id = ? AND is_done = 1
                """,
                (task_id, user_id),
            )
            return cursor.rowcount > 0

    def update_deadline(self, user_id: int, task_id: int, deadline_at: int | None) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET deadline_at = ?,
                    reminder_sent_at = NULL,
                    reminder_before_sent_at = NULL,
                    reminder_due_sent_at = NULL,
                    reminder_after_sent_at = NULL
                WHERE id = ? AND user_id = ? AND is_done = 0
                """,
                (deadline_at, task_id, user_id),
            )
            return cursor.rowcount > 0

    def delete_task(self, user_id: int, task_id: int) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM tasks WHERE id = ? AND user_id = ?",
                (task_id, user_id),
            )
            return cursor.rowcount > 0

    def tasks_for_before_reminder(self, now: int) -> list[Task]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM tasks
                WHERE is_done = 0
                  AND deadline_at IS NOT NULL
                  AND reminder_before_sent_at IS NULL
                  AND deadline_at - 86400 <= ?
                  AND ? < deadline_at
                ORDER BY deadline_at ASC, id ASC
                """,
                (now, now),
            ).fetchall()

        return [_row_to_task(row) for row in rows]

    def tasks_for_due_reminder(self, now: int) -> list[Task]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM tasks
                WHERE is_done = 0
                  AND deadline_at IS NOT NULL
                  AND reminder_due_sent_at IS NULL
                  AND deadline_at <= ?
                ORDER BY deadline_at ASC, id ASC
                """,
                (now,),
            ).fetchall()

        return [_row_to_task(row) for row in rows]

    def tasks_for_after_reminder(self, now: int) -> list[Task]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                """
                SELECT * FROM tasks
                WHERE is_done = 0
                  AND deadline_at IS NOT NULL
                  AND reminder_due_sent_at IS NOT NULL
                  AND reminder_after_sent_at IS NULL
                  AND deadline_at + 86400 <= ?
                ORDER BY deadline_at ASC, id ASC
                """,
                (now,),
            ).fetchall()

        return [_row_to_task(row) for row in rows]

    def mark_reminder_sent(self, task_id: int, reminder_kind: str) -> bool:
        columns = {
            "before": "reminder_before_sent_at",
            "due": "reminder_due_sent_at",
            "after": "reminder_after_sent_at",
        }
        column = columns.get(reminder_kind)
        if column is None:
            raise ValueError("Unknown reminder kind")

        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                f"UPDATE tasks SET {column} = ? WHERE id = ? AND {column} IS NULL",
                (_utc_now(), task_id),
            )
            return cursor.rowcount > 0

    def add_idea(self, user_id: int, text: str) -> Idea:
        normalized_text = text.strip()
        if not normalized_text:
            raise ValueError("Idea text cannot be empty")

        now = _utc_now()
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "INSERT INTO ideas(user_id, text, created_at) VALUES (?, ?, ?)",
                (user_id, normalized_text, now),
            )
            idea_id = int(cursor.lastrowid)

        return Idea(idea_id, user_id, normalized_text, now)

    def list_ideas(self, user_id: int) -> list[Idea]:
        with closing(self._connect()) as connection, connection:
            rows = connection.execute(
                "SELECT * FROM ideas WHERE user_id = ? ORDER BY id ASC",
                (user_id,),
            ).fetchall()

        return [_row_to_idea(row) for row in rows]

    def delete_idea(self, user_id: int, idea_id: int) -> bool:
        with closing(self._connect()) as connection, connection:
            cursor = connection.execute(
                "DELETE FROM ideas WHERE id = ? AND user_id = ?",
                (idea_id, user_id),
            )
            return cursor.rowcount > 0


def _row_to_task(row: sqlite3.Row) -> Task:
    return Task(
        id=row["id"],
        user_id=row["user_id"],
        text=row["text"],
        category=row["category"],
        deadline_at=row["deadline_at"],
        importance=row["importance"],
        is_done=bool(row["is_done"]),
        reminder_sent_at=row["reminder_sent_at"],
        reminder_before_sent_at=row["reminder_before_sent_at"],
        reminder_due_sent_at=row["reminder_due_sent_at"],
        reminder_after_sent_at=row["reminder_after_sent_at"],
        created_at=row["created_at"],
        done_at=row["done_at"],
    )


def _row_to_idea(row: sqlite3.Row) -> Idea:
    return Idea(
        id=row["id"],
        user_id=row["user_id"],
        text=row["text"],
        created_at=row["created_at"],
    )


def _ensure_column(
    connection: sqlite3.Connection, table_name: str, column_name: str, column_definition: str
) -> None:
    columns = {
        row["name"]
        for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    if column_name not in columns:
        connection.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_definition}")


def _create_tasks_table(connection: sqlite3.Connection) -> None:
    connection.execute(
        """
        CREATE TABLE tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            text TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'personal',
            deadline_at INTEGER,
            importance TEXT NOT NULL DEFAULT 'medium',
            is_done INTEGER NOT NULL DEFAULT 0,
            reminder_sent_at TEXT,
            reminder_before_sent_at TEXT,
            reminder_due_sent_at TEXT,
            reminder_after_sent_at TEXT,
            created_at TEXT NOT NULL,
            done_at TEXT
        )
        """
    )


def _migrate_tasks_deadline_to_integer(connection: sqlite3.Connection) -> None:
    connection.execute("ALTER TABLE tasks RENAME TO tasks_old_deadline_migration")
    _create_tasks_table(connection)

    rows = connection.execute("SELECT * FROM tasks_old_deadline_migration").fetchall()
    for row in rows:
        connection.execute(
            """
            INSERT INTO tasks(
                id, user_id, text, category, deadline_at, importance, is_done,
                reminder_sent_at, reminder_before_sent_at, reminder_due_sent_at,
                reminder_after_sent_at, created_at, done_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["id"],
                row["user_id"],
                row["text"],
                row["category"] if "category" in row.keys() else "personal",
                _deadline_to_timestamp(row["deadline_at"]),
                row["importance"] if "importance" in row.keys() else "medium",
                row["is_done"],
                row["reminder_sent_at"] if "reminder_sent_at" in row.keys() else None,
                row["reminder_before_sent_at"] if "reminder_before_sent_at" in row.keys() else None,
                row["reminder_due_sent_at"] if "reminder_due_sent_at" in row.keys() else (
                    row["reminder_sent_at"] if "reminder_sent_at" in row.keys() else None
                ),
                row["reminder_after_sent_at"] if "reminder_after_sent_at" in row.keys() else None,
                row["created_at"],
                row["done_at"],
            ),
        )

    connection.execute("DROP TABLE tasks_old_deadline_migration")


def _table_exists(connection: sqlite3.Connection, table_name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _column_type(connection: sqlite3.Connection, table_name: str, column_name: str) -> str | None:
    for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall():
        if row["name"] == column_name:
            return str(row["type"]).upper()
    return None


def _deadline_to_timestamp(value: object) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    try:
        return int(str(value))
    except ValueError:
        pass
    try:
        return int(datetime.fromisoformat(str(value)).timestamp())
    except ValueError:
        return None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
