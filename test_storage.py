import tempfile
import unittest
import sqlite3
from pathlib import Path

from storage import TaskStorage


class TaskStorageTest(unittest.TestCase):
    def test_add_and_list_active_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")

            first = storage.add_task(
                user_id=1,
                text="Buy milk",
                deadline_at=1783692000,
                importance="medium",
            )
            storage.add_task(
                user_id=2,
                text="Other user task",
                deadline_at=1783692000,
                importance="low",
            )

            tasks = storage.list_tasks(user_id=1)

            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0].id, first.id)
            self.assertEqual(tasks[0].text, "Buy milk")
            self.assertEqual(tasks[0].deadline_at, 1783692000)
            self.assertEqual(tasks[0].importance, "medium")
            self.assertFalse(tasks[0].is_done)
            self.assertEqual(tasks[0].category, "personal")

    def test_tasks_can_be_split_into_personal_and_work(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")
            personal = storage.add_task(
                user_id=1,
                text="Book dentist",
                deadline_at=None,
                importance="medium",
                category="personal",
            )
            work = storage.add_task(
                user_id=1,
                text="Send report",
                deadline_at=None,
                importance="high",
                category="work",
            )

            tasks = storage.list_tasks(user_id=1)

            self.assertEqual(
                {task.id: task.category for task in tasks},
                {personal.id: "personal", work.id: "work"},
            )

    def test_tasks_are_sorted_by_deadline_with_empty_deadlines_last(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")

            no_deadline = storage.add_task(
                user_id=1,
                text="No deadline",
                deadline_at=None,
                importance="low",
            )
            later = storage.add_task(
                user_id=1,
                text="Later",
                deadline_at=1783695600,
                importance="medium",
            )
            earlier = storage.add_task(
                user_id=1,
                text="Earlier",
                deadline_at=1783692000,
                importance="high",
            )

            tasks = storage.list_tasks(user_id=1)

            self.assertEqual([task.id for task in tasks], [earlier.id, later.id, no_deadline.id])

    def test_mark_done_hides_task_from_active_list(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")
            task = storage.add_task(
                user_id=1,
                text="Pay bills",
                deadline_at=1783692000,
                importance="high",
            )

            self.assertTrue(storage.mark_done(user_id=1, task_id=task.id))

            self.assertEqual(storage.list_tasks(user_id=1), [])
            all_tasks = storage.list_tasks(user_id=1, include_done=True)
            self.assertEqual(len(all_tasks), 1)
            self.assertTrue(all_tasks[0].is_done)

    def test_delete_task(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")
            task = storage.add_task(
                user_id=1,
                text="Delete me",
                deadline_at=None,
                importance="low",
            )

            self.assertTrue(storage.delete_task(user_id=1, task_id=task.id))
            self.assertEqual(storage.list_tasks(user_id=1, include_done=True), [])

    def test_restore_task_returns_done_task_to_active_list(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")
            task = storage.add_task(
                user_id=1,
                text="Restore me",
                deadline_at=1783692000,
                importance="medium",
            )

            self.assertTrue(storage.mark_done(user_id=1, task_id=task.id))
            self.assertEqual(storage.list_tasks(user_id=1), [])

            self.assertTrue(storage.restore_task(user_id=1, task_id=task.id))
            restored_tasks = storage.list_tasks(user_id=1)
            self.assertEqual([restored.id for restored in restored_tasks], [task.id])
            self.assertFalse(restored_tasks[0].is_done)

    def test_update_deadline_changes_active_task_deadline(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")
            task = storage.add_task(
                user_id=1,
                text="Move deadline",
                deadline_at=1783692000,
                importance="medium",
            )

            self.assertTrue(storage.update_deadline(user_id=1, task_id=task.id, deadline_at=1783778400))

            updated_task = storage.list_tasks(user_id=1)[0]
            self.assertEqual(updated_task.deadline_at, 1783778400)
            self.assertIsNone(updated_task.reminder_sent_at)
            self.assertIsNone(updated_task.reminder_before_sent_at)
            self.assertIsNone(updated_task.reminder_due_sent_at)
            self.assertIsNone(updated_task.reminder_after_sent_at)

    def test_three_reminder_stages(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")
            task = storage.add_task(
                user_id=1,
                text="Task with staged reminders",
                deadline_at=1783692000,
                importance="high",
            )

            self.assertEqual(
                storage.tasks_for_before_reminder(1783605599),
                [],
            )
            before_tasks = storage.tasks_for_before_reminder(1783605601)
            self.assertEqual([before.id for before in before_tasks], [task.id])
            self.assertTrue(storage.mark_reminder_sent(task.id, "before"))
            self.assertEqual(storage.tasks_for_before_reminder(1783605601), [])

            due_tasks = storage.tasks_for_due_reminder(1783692000)
            self.assertEqual([due.id for due in due_tasks], [task.id])
            self.assertTrue(storage.mark_reminder_sent(task.id, "due"))
            self.assertEqual(storage.tasks_for_due_reminder(1783692000), [])

            after_tasks = storage.tasks_for_after_reminder(1783778400)
            self.assertEqual([after.id for after in after_tasks], [task.id])
            self.assertTrue(storage.mark_reminder_sent(task.id, "after"))
            self.assertEqual(storage.tasks_for_after_reminder(1783778400), [])

    def test_reminders_skip_tasks_without_deadline(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")
            storage.add_task(
                user_id=1,
                text="No deadline task",
                deadline_at=None,
                importance="medium",
            )

            self.assertEqual(
                storage.tasks_for_before_reminder(1783693800)
                + storage.tasks_for_due_reminder(1783693800)
                + storage.tasks_for_after_reminder(1783693800),
                []
            )

    def test_add_list_and_delete_ideas(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            storage = TaskStorage(Path(directory) / "tasks.db")
            idea = storage.add_idea(user_id=1, text="Build weekly planning flow")
            storage.add_idea(user_id=2, text="Other user idea")

            ideas = storage.list_ideas(user_id=1)

            self.assertEqual(len(ideas), 1)
            self.assertEqual(ideas[0].id, idea.id)
            self.assertEqual(ideas[0].text, "Build weekly planning flow")
            self.assertTrue(storage.delete_idea(user_id=1, idea_id=idea.id))
            self.assertEqual(storage.list_ideas(user_id=1), [])

    def test_migrates_text_deadline_to_integer_deadline(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "tasks.db"
            with sqlite3.connect(database_path) as connection:
                connection.execute(
                    """
                    CREATE TABLE tasks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        text TEXT NOT NULL,
                        deadline_at TEXT,
                        importance TEXT NOT NULL DEFAULT 'medium',
                        is_done INTEGER NOT NULL DEFAULT 0,
                        reminder_sent_at TEXT,
                        created_at TEXT NOT NULL,
                        done_at TEXT
                    )
                    """
                )
                connection.execute(
                    """
                    INSERT INTO tasks(
                        user_id, text, deadline_at, importance, is_done, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        1,
                        "Old deadline",
                        "2026-07-10T14:00:00+00:00",
                        "medium",
                        0,
                        "2026-07-09T14:00:00+00:00",
                    ),
                )

            storage = TaskStorage(database_path)
            task = storage.list_tasks(user_id=1)[0]
            with sqlite3.connect(database_path) as connection:
                deadline_column = [
                    row[2]
                    for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
                    if row[1] == "deadline_at"
                ][0]

            self.assertEqual(deadline_column, "INTEGER")
            self.assertEqual(task.deadline_at, 1783692000)


if __name__ == "__main__":
    unittest.main()
