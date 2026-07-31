from __future__ import annotations

import asyncio
import calendar
import logging
import os
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
)
from dotenv import load_dotenv

from storage import Idea, Task, TaskStorage


load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
DATABASE_PATH = os.getenv("DATABASE_PATH", "tasks.db")
TIMEZONE_NAME = os.getenv("TIMEZONE", "Asia/Tbilisi")
REMINDER_CHECK_SECONDS = int(os.getenv("REMINDER_CHECK_SECONDS", "60"))
QUIET_HOURS_START = os.getenv("QUIET_HOURS_START", "22:00")
QUIET_HOURS_END = os.getenv("QUIET_HOURS_END", "09:00")

try:
    LOCAL_TIMEZONE = ZoneInfo(TIMEZONE_NAME)
except ZoneInfoNotFoundError as error:
    raise RuntimeError(f"Unknown TIMEZONE: {TIMEZONE_NAME}") from error

storage = TaskStorage(DATABASE_PATH)
dispatcher = Dispatcher()

TASKS_SECTION = "✅ Задачи"
IDEAS_SECTION = "💡 Идеи"
BACK = "← Назад"
ADD_TASK = "➕ Добавить задачу"
LIST_TASKS = "📋 Все задачи"
UPCOMING_TASKS = "🔥 Ближайшие"
MANAGE_TASKS = "⚙️ Управлять"
DONE_TASKS = "✓ Выполненные"
ADD_IDEA = "➕ Добавить идею"
MANAGE_IDEAS = "🗂 Управлять идеями"
CANCEL = "Отмена"
NO_DEADLINE = "Без дедлайна"

IMPORTANCE_LABELS = {
    "low": "🟢 низкая",
    "medium": "🟡 средняя",
    "high": "🔴 высокая",
}

CATEGORY_LABELS = {
    "personal": "🏠 Личные",
    "work": "💼 Рабочие",
}

MONTH_NAMES = {
    1: "Январь",
    2: "Февраль",
    3: "Март",
    4: "Апрель",
    5: "Май",
    6: "Июнь",
    7: "Июль",
    8: "Август",
    9: "Сентябрь",
    10: "Октябрь",
    11: "Ноябрь",
    12: "Декабрь",
}


class AddTask(StatesGroup):
    waiting_for_text = State()
    waiting_for_category = State()
    waiting_for_deadline = State()
    waiting_for_time = State()
    waiting_for_importance = State()


class AddIdea(StatesGroup):
    waiting_for_text = State()


class EditTaskDeadline(StatesGroup):
    waiting_for_deadline = State()
    waiting_for_time = State()


@dispatcher.message(Command("start", "help"))
async def show_help(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "Привет. Я помогу держать задачи и идеи в одном месте.\n\n"
        "Выберите раздел:",
        reply_markup=_main_keyboard(),
    )


@dispatcher.message(Command("cancel"))
@dispatcher.message(F.text == CANCEL)
async def cancel_flow(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Действие отменено.", reply_markup=_main_keyboard())


@dispatcher.message(F.text == BACK)
async def back_to_main_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Главное меню. Куда пойдем?", reply_markup=_main_keyboard())


@dispatcher.message(F.text == TASKS_SECTION)
async def show_tasks_section(message: Message) -> None:
    await message.bot.send_message(
        chat_id=message.chat.id,
        text=_format_tasks(storage.list_tasks(_user_id(message))),
        reply_markup=_tasks_keyboard(),
    )


@dispatcher.message(F.text == IDEAS_SECTION)
async def show_ideas_section(message: Message) -> None:
    await message.answer(
        _format_ideas(storage.list_ideas(_user_id(message))),
        reply_markup=_ideas_keyboard(),
    )


@dispatcher.message(Command("add"))
@dispatcher.message(F.text == ADD_TASK)
async def start_add_task(message: Message, state: FSMContext) -> None:
    await state.set_state(AddTask.waiting_for_text)
    await message.answer("Что нужно сделать?", reply_markup=_cancel_keyboard())


@dispatcher.message(AddTask.waiting_for_text, F.text)
async def receive_task_text(message: Message, state: FSMContext) -> None:
    await _handle_task_text(message, state, _clean_text(message.text))


@dispatcher.message(AddTask.waiting_for_deadline, F.text)
async def receive_task_deadline(message: Message, state: FSMContext) -> None:
    await _handle_task_deadline(message, state, _clean_text(message.text))


@dispatcher.message(EditTaskDeadline.waiting_for_deadline, F.text)
async def receive_new_task_deadline(message: Message, state: FSMContext) -> None:
    await _handle_new_task_deadline(message, state, _clean_text(message.text))


@dispatcher.message(AddIdea.waiting_for_text, F.text)
async def receive_idea_text(message: Message, state: FSMContext) -> None:
    await _handle_idea_text(message, state, _clean_text(message.text))


async def _handle_task_text(message: Message, state: FSMContext, text: str) -> None:
    if not text:
        await message.answer("Напишите задачу текстом, иначе мне нечего сохранять.")
        return

    await state.update_data(task_text=text)
    await state.set_state(AddTask.waiting_for_category)
    await message.answer("К какой категории относится задача?", reply_markup=ReplyKeyboardRemove())
    await message.answer("Категория:", reply_markup=_category_keyboard())


@dispatcher.callback_query(AddTask.waiting_for_category, F.data.startswith("category:"))
async def receive_task_category(callback: CallbackQuery, state: FSMContext) -> None:
    category = callback.data.split(":", maxsplit=1)[1] if callback.data else ""
    if category not in CATEGORY_LABELS:
        await callback.answer("Неизвестная категория")
        return

    await state.update_data(task_category=category)
    await state.set_state(AddTask.waiting_for_deadline)
    await callback.message.answer(
        "Когда дедлайн? Можно выбрать дату или оставить без дедлайна.",
        reply_markup=_deadline_keyboard(),
    )
    today = datetime.now(LOCAL_TIMEZONE).date()
    await callback.message.answer("Дата:", reply_markup=_calendar_keyboard(today.year, today.month))
    await callback.answer()


async def _handle_task_deadline(message: Message, state: FSMContext, deadline_text: str) -> None:
    if deadline_text == NO_DEADLINE:
        await state.update_data(deadline_at=None)
        await _ask_importance(message, state)
        return

    deadline = _parse_deadline(deadline_text)
    if deadline is None or deadline.minute != 0:
        await message.answer(
            "Не смогла распознать дедлайн. Укажите только целый час, например: "
            "25.07 18:00 или завтра 09:00. "
            "Можно нажать «Без дедлайна»."
        )
        return

    await state.update_data(deadline_at=_to_utc_timestamp(deadline))
    await _ask_importance(message, state)


async def _handle_new_task_deadline(message: Message, state: FSMContext, deadline_text: str) -> None:
    if deadline_text == NO_DEADLINE:
        await _save_new_deadline(message, state, None)
        return

    deadline = _parse_deadline(deadline_text)
    if deadline is None or deadline.minute != 0:
        await message.answer(
            "Не смогла разобрать дедлайн. Выберите дату и целый час в календаре, "
            "напишите время с минутами 00 "
            "или нажмите «Без дедлайна»."
        )
        return

    await _save_new_deadline(message, state, _to_utc_timestamp(deadline))


@dispatcher.callback_query(AddTask.waiting_for_deadline, F.data.startswith("cal:"))
@dispatcher.callback_query(EditTaskDeadline.waiting_for_deadline, F.data.startswith("cal:"))
async def select_deadline_date(callback: CallbackQuery, state: FSMContext) -> None:
    parts = (callback.data or "").split(":")
    action = parts[1] if len(parts) > 1 else ""

    if action == "noop":
        await callback.answer()
        return

    if action == "month" and len(parts) == 4:
        year = int(parts[2])
        month = int(parts[3])
        await callback.message.edit_reply_markup(reply_markup=_calendar_keyboard(year, month))
        await callback.answer()
        return

    if action == "date" and len(parts) == 5:
        selected_date = date(int(parts[2]), int(parts[3]), int(parts[4]))
        current_state = await state.get_state()
        if current_state == EditTaskDeadline.waiting_for_deadline.state:
            await state.update_data(edit_deadline_date=selected_date.isoformat())
            await state.set_state(EditTaskDeadline.waiting_for_time)
        else:
            await state.update_data(deadline_date=selected_date.isoformat())
            await state.set_state(AddTask.waiting_for_time)
        await callback.message.answer(
            f"📅 {selected_date.strftime('%d.%m.%Y')}. Теперь выберите время.",
            reply_markup=ReplyKeyboardRemove(),
        )
        await callback.message.answer("Час:", reply_markup=_hour_keyboard())
        await callback.answer()
        return

    await callback.answer("Неизвестное действие")


@dispatcher.callback_query(AddTask.waiting_for_time, F.data.startswith("time:"))
@dispatcher.callback_query(EditTaskDeadline.waiting_for_time, F.data.startswith("time:"))
async def select_deadline_time(callback: CallbackQuery, state: FSMContext) -> None:
    parts = (callback.data or "").split(":")
    action = parts[1] if len(parts) > 1 else ""

    if action == "hour" and len(parts) == 3:
        selected_hour = int(parts[2])
        data = await state.get_data()
        current_state = await state.get_state()
        if current_state == EditTaskDeadline.waiting_for_time.state:
            selected_date = date.fromisoformat(data["edit_deadline_date"])
            selected_time = time(hour=selected_hour)
            await _save_new_deadline(callback.message, state, _deadline_to_timestamp(selected_date, selected_time))
            await callback.answer()
            return

        selected_date = date.fromisoformat(data["deadline_date"])
        selected_time = time(hour=selected_hour)
        deadline = datetime.combine(selected_date, selected_time, tzinfo=LOCAL_TIMEZONE)
        await state.update_data(deadline_at=_to_utc_timestamp(deadline))
        await _ask_importance(callback.message, state)
        await callback.answer()
        return

    await callback.answer("Неизвестное действие")


@dispatcher.callback_query(AddTask.waiting_for_importance, F.data.startswith("importance:"))
async def receive_task_importance(callback: CallbackQuery, state: FSMContext) -> None:
    importance = callback.data.split(":", maxsplit=1)[1] if callback.data else ""
    if importance not in IMPORTANCE_LABELS:
        await callback.answer("Неизвестная важность")
        return

    data = await state.get_data()
    task = storage.add_task(
        user_id=_callback_user_id(callback),
        text=data["task_text"],
        deadline_at=data["deadline_at"],
        importance=importance,
        category=data["task_category"],
    )
    await state.clear()
    await callback.message.answer(
        "Задача добавлена.\n\n" + _format_task(task),
        reply_markup=_tasks_keyboard(),
    )
    await callback.answer()


@dispatcher.message(Command("tasks"))
@dispatcher.message(F.text == LIST_TASKS)
async def list_tasks(message: Message) -> None:
    await message.bot.send_message(
        chat_id=message.chat.id,
        text=_format_tasks(storage.list_tasks(_user_id(message))),
        reply_markup=_tasks_keyboard(),
    )


@dispatcher.message(Command("upcoming"))
@dispatcher.message(F.text == UPCOMING_TASKS)
async def list_upcoming_tasks(message: Message) -> None:
    await message.bot.send_message(
        chat_id=message.chat.id,
        text=_format_tasks(_upcoming_tasks(storage.list_tasks(_user_id(message)))),
        reply_markup=_tasks_keyboard(),
    )


@dispatcher.message(Command("manage"))
@dispatcher.message(F.text == MANAGE_TASKS)
async def manage_tasks(message: Message) -> None:
    await _send_manage_task_list(message, storage.list_tasks(_user_id(message)))


@dispatcher.message(Command("done_tasks"))
@dispatcher.message(F.text == DONE_TASKS)
async def list_done_tasks(message: Message) -> None:
    done_tasks = [
        task
        for task in storage.list_tasks(_user_id(message), include_done=True)
        if task.is_done
    ]
    await _send_done_task_list(message, done_tasks)


@dispatcher.message(Command("all"))
async def list_all_tasks(message: Message) -> None:
    await message.bot.send_message(
        chat_id=message.chat.id,
        text=_format_tasks(storage.list_tasks(_user_id(message), include_done=True)),
        reply_markup=_main_keyboard(),
    )


@dispatcher.message(Command("done"))
async def mark_task_done(message: Message, command: CommandObject) -> None:
    task_id = _parse_id(command.args)
    if task_id is None:
        await message.answer("Укажите ID задачи: /done 3")
        return

    if storage.mark_done(_user_id(message), task_id):
        await message.answer(f"Готово, задача #{task_id} закрыта.")
    else:
        await message.answer(f"Не нашла активную задачу #{task_id}.")


@dispatcher.callback_query(F.data.startswith("task_done:"))
async def mark_task_done_from_button(callback: CallbackQuery) -> None:
    task_id = _parse_callback_id(callback.data, "task_done")
    if task_id is None:
        await callback.answer("Неизвестная задача")
        return

    if storage.mark_done(_callback_user_id(callback), task_id):
        await callback.message.edit_text(f"Готово, задача #{task_id} закрыта.")
        await callback.answer("Готово")
    else:
        await callback.answer("Не нашла активную задачу", show_alert=True)


@dispatcher.callback_query(F.data.startswith("task_edit_deadline:"))
async def start_edit_task_deadline(callback: CallbackQuery, state: FSMContext) -> None:
    task_id = _parse_callback_id(callback.data, "task_edit_deadline")
    if task_id is None:
        await callback.answer("Неизвестная задача")
        return

    await state.update_data(edit_task_id=task_id, edit_user_id=_callback_user_id(callback))
    await state.set_state(EditTaskDeadline.waiting_for_deadline)
    await callback.message.answer(
        f"Выберите новый дедлайн для задачи #{task_id} или оставьте без дедлайна.",
        reply_markup=_deadline_keyboard(),
    )
    today = datetime.now(LOCAL_TIMEZONE).date()
    await callback.message.answer("Дата:", reply_markup=_calendar_keyboard(today.year, today.month))
    await callback.answer()


@dispatcher.callback_query(F.data.startswith("task_restore:"))
async def restore_task_from_button(callback: CallbackQuery) -> None:
    task_id = _parse_callback_id(callback.data, "task_restore")
    if task_id is None:
        await callback.answer("Неизвестная задача")
        return

    if storage.restore_task(_callback_user_id(callback), task_id):
        await callback.message.edit_text(f"Вернула задачу #{task_id} в активные.")
        await callback.answer("Возвращено")
    else:
        await callback.answer("Не нашла выполненную задачу", show_alert=True)


@dispatcher.message(Command("delete"))
async def delete_task(message: Message, command: CommandObject) -> None:
    task_id = _parse_id(command.args)
    if task_id is None:
        await message.answer("Укажите ID задачи: /delete 3")
        return

    if storage.delete_task(_user_id(message), task_id):
        await message.answer(f"Задача #{task_id} удалена.")
    else:
        await message.answer(f"Не нашла задачу #{task_id}.")


@dispatcher.callback_query(F.data.startswith("task_delete:"))
async def delete_task_from_button(callback: CallbackQuery) -> None:
    task_id = _parse_callback_id(callback.data, "task_delete")
    if task_id is None:
        await callback.answer("Неизвестная задача")
        return

    if storage.delete_task(_callback_user_id(callback), task_id):
        await callback.message.edit_text(f"Задача #{task_id} удалена.")
        await callback.answer("Удалено")
    else:
        await callback.answer("Не нашла задачу", show_alert=True)


@dispatcher.message(Command("idea"))
@dispatcher.message(F.text == ADD_IDEA)
async def start_add_idea(message: Message, state: FSMContext) -> None:
    await state.set_state(AddIdea.waiting_for_text)
    await message.answer("Что сохранить в идеи?", reply_markup=_cancel_keyboard())


async def _handle_idea_text(message: Message, state: FSMContext, text: str) -> None:
    if not text:
        await message.answer("Напишите идею текстом, чтобы я могла ее сохранить.")
        return

    idea = storage.add_idea(_user_id(message), text)
    await state.clear()
    await message.answer(f"Идея сохранена.\n\n#{idea.id} {idea.text}", reply_markup=_ideas_keyboard())


@dispatcher.message(Command("ideas"))
async def list_ideas(message: Message) -> None:
    await message.answer(
        _format_ideas(storage.list_ideas(_user_id(message))),
        reply_markup=_ideas_keyboard(),
    )


@dispatcher.message(F.text == MANAGE_IDEAS)
async def manage_ideas(message: Message) -> None:
    await _send_manage_idea_list(message, storage.list_ideas(_user_id(message)))


@dispatcher.callback_query(F.data == "manage_ideas")
async def manage_ideas_from_button(callback: CallbackQuery) -> None:
    await _send_manage_idea_list(callback.message, storage.list_ideas(_callback_user_id(callback)))
    await callback.answer()


@dispatcher.message(Command("delete_idea"))
async def delete_idea(message: Message, command: CommandObject) -> None:
    idea_id = _parse_id(command.args)
    if idea_id is None:
        await message.answer("Укажите ID идеи: /delete_idea 2")
        return

    if storage.delete_idea(_user_id(message), idea_id):
        await message.answer(f"Идея #{idea_id} удалена.")
    else:
        await message.answer(f"Не нашла идею #{idea_id}.")


@dispatcher.callback_query(F.data.startswith("idea_delete:"))
async def delete_idea_from_button(callback: CallbackQuery) -> None:
    idea_id = _parse_callback_id(callback.data, "idea_delete")
    if idea_id is None:
        await callback.answer("Неизвестная идея")
        return

    if storage.delete_idea(_callback_user_id(callback), idea_id):
        await callback.message.edit_text(f"Идея #{idea_id} удалена.")
        await callback.answer("Удалено")
    else:
        await callback.answer("Не нашла идею", show_alert=True)


@dispatcher.message(F.text)
async def fallback_text(message: Message) -> None:
    await message.answer(
        "Что сегодня разбираем: задачи или идеи?",
        reply_markup=_main_keyboard(),
    )


@dispatcher.startup()
async def start_reminder_worker(bot: Bot) -> None:
    asyncio.create_task(_reminder_loop(bot))


async def _reminder_loop(bot: Bot) -> None:
    while True:
        await _send_due_reminders(bot)
        await asyncio.sleep(REMINDER_CHECK_SECONDS)


async def _send_due_reminders(bot: Bot) -> None:
    now = datetime.now(LOCAL_TIMEZONE)
    if _is_quiet_time(now):
        return

    now_timestamp = _to_utc_timestamp(now)
    await _send_task_reminders(
        bot,
        storage.tasks_for_before_reminder(now_timestamp),
        "before",
        "Напоминаю заранее: дедлайн уже через сутки.\n\n",
    )
    await _send_task_reminders(
        bot,
        storage.tasks_for_due_reminder(now_timestamp),
        "due",
        "Ай, дедлайн наступил. Что делаем?\n\n",
    )
    await _send_task_reminders(
        bot,
        storage.tasks_for_after_reminder(now_timestamp),
        "after",
        "Ой-ой, дедлайн уже прошел сутки назад. Давайте решим, что с задачей.\n\n",
    )


async def _send_task_reminders(
    bot: Bot, tasks: list[Task], reminder_kind: str, message_prefix: str
) -> None:
    for task in tasks:
        if not storage.mark_reminder_sent(task.id, reminder_kind):
            continue
        try:
            await bot.send_message(
                chat_id=task.user_id,
                text=message_prefix + _format_task(task),
                reply_markup=_overdue_task_keyboard(task.id),
            )
        except Exception:
            logging.exception("Failed to send %s reminder for task %s", reminder_kind, task.id)


def _main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=TASKS_SECTION), KeyboardButton(text=IDEAS_SECTION)]],
        resize_keyboard=True,
    )


def _tasks_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=ADD_TASK), KeyboardButton(text=UPCOMING_TASKS)],
            [KeyboardButton(text=LIST_TASKS), KeyboardButton(text=MANAGE_TASKS)],
            [KeyboardButton(text=DONE_TASKS), KeyboardButton(text=BACK)],
        ],
        resize_keyboard=True,
    )


def _ideas_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=ADD_IDEA), KeyboardButton(text=MANAGE_IDEAS)],
            [KeyboardButton(text=BACK)],
        ],
        resize_keyboard=True,
    )


def _cancel_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=CANCEL)]],
        resize_keyboard=True,
    )


def _deadline_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=NO_DEADLINE)], [KeyboardButton(text=CANCEL)]],
        resize_keyboard=True,
    )


def _importance_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Низкая", callback_data="importance:low"),
                InlineKeyboardButton(text="Средняя", callback_data="importance:medium"),
                InlineKeyboardButton(text="Высокая", callback_data="importance:high"),
            ]
        ]
    )


def _category_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🏠 Личная", callback_data="category:personal"),
                InlineKeyboardButton(text="💼 Рабочая", callback_data="category:work"),
            ]
        ]
    )


def _calendar_keyboard(year: int, month: int) -> InlineKeyboardMarkup:
    today = datetime.now(LOCAL_TIMEZONE).date()
    previous_year, previous_month = _shift_month(year, month, -1)
    next_year, next_month = _shift_month(year, month, 1)
    month_title = f"{MONTH_NAMES[month]} {year}"

    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(text="<", callback_data=f"cal:month:{previous_year}:{previous_month}"),
            InlineKeyboardButton(text=month_title, callback_data="cal:noop"),
            InlineKeyboardButton(text=">", callback_data=f"cal:month:{next_year}:{next_month}"),
        ],
        [
            InlineKeyboardButton(text=day, callback_data="cal:noop")
            for day in ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
        ],
    ]

    month_calendar = calendar.monthcalendar(year, month)
    for week in month_calendar:
        row = []
        for day in week:
            if day == 0:
                row.append(InlineKeyboardButton(text=" ", callback_data="cal:noop"))
                continue

            current_date = date(year, month, day)
            text = f"[{day}]" if current_date == today else str(day)
            row.append(
                InlineKeyboardButton(
                    text=text,
                    callback_data=f"cal:date:{year}:{month}:{day}",
                )
            )
        rows.append(row)

    return InlineKeyboardMarkup(inline_keyboard=rows)


def _hour_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for start in range(0, 24, 6):
        rows.append(
            [
                InlineKeyboardButton(text=f"{hour:02d}:00", callback_data=f"time:hour:{hour}")
                for hour in range(start, start + 6)
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _task_actions_keyboard(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✓ Выполнено", callback_data=f"task_done:{task_id}"),
                InlineKeyboardButton(text="📅 Изменить", callback_data=f"task_edit_deadline:{task_id}"),
            ],
            [
                InlineKeyboardButton(text="🗑 Удалить", callback_data=f"task_delete:{task_id}"),
            ]
        ]
    )


def _overdue_task_keyboard(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✓ Выполнено", callback_data=f"task_done:{task_id}"),
                InlineKeyboardButton(text="📅 Изменить", callback_data=f"task_edit_deadline:{task_id}"),
            ]
        ]
    )


def _done_task_actions_keyboard(task_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="↩ Вернуть", callback_data=f"task_restore:{task_id}"),
                InlineKeyboardButton(text="🗑 Удалить", callback_data=f"task_delete:{task_id}"),
            ]
        ]
    )


def _ideas_list_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🗂 Управлять идеями", callback_data="manage_ideas")]
        ]
    )


def _idea_actions_keyboard(idea_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"idea_delete:{idea_id}")]
        ]
    )


async def _send_manage_task_list(message: Message, tasks: list[Task]) -> None:
    if not tasks:
        await message.answer("Пока задач нет. Можно добавить первую.", reply_markup=_tasks_keyboard())
        return

    await message.answer("Выберите задачу для действия:", reply_markup=_tasks_keyboard())
    for task in tasks:
        await message.answer(_format_task(task), reply_markup=_task_actions_keyboard(task.id))


async def _send_done_task_list(message: Message, tasks: list[Task]) -> None:
    if not tasks:
        await message.answer("Выполненных задач пока нет.", reply_markup=_tasks_keyboard())
        return

    await message.answer("✓ Выполненные задачи:", reply_markup=_tasks_keyboard())
    for task in tasks:
        await message.answer(_format_task(task), reply_markup=_done_task_actions_keyboard(task.id))


async def _send_manage_idea_list(message: Message, ideas: list[Idea]) -> None:
    if not ideas:
        await message.answer(
            "Пока идей нет. Сюда можно складывать все, что хочется обдумать позже.",
            reply_markup=_ideas_keyboard(),
        )
        return

    await message.answer("Выберите идею для действия:", reply_markup=_ideas_keyboard())
    for idea in ideas:
        await message.answer(f"#{idea.id} {idea.text}", reply_markup=_idea_actions_keyboard(idea.id))


async def _ask_importance(message: Message, state: FSMContext) -> None:
    await state.set_state(AddTask.waiting_for_importance)
    await message.answer("Выберите важность.", reply_markup=ReplyKeyboardRemove())
    await message.answer("Важность:", reply_markup=_importance_keyboard())


async def _save_new_deadline(message: Message, state: FSMContext, deadline_at: int | None) -> None:
    data = await state.get_data()
    task_id = data.get("edit_task_id")
    if not isinstance(task_id, int):
        await state.clear()
        await message.answer("Не нашла задачу для изменения дедлайна.", reply_markup=_tasks_keyboard())
        return

    user_id = data.get("edit_user_id")
    if not isinstance(user_id, int):
        user_id = _user_id(message)

    if storage.update_deadline(user_id, task_id, deadline_at):
        await state.clear()
        deadline_text = _format_deadline(deadline_at)
        await message.answer(
            f"Дедлайн задачи #{task_id} обновлен: {deadline_text}.",
            reply_markup=_tasks_keyboard(),
        )
    else:
        await state.clear()
        await message.answer("Не нашла активную задачу для изменения дедлайна.", reply_markup=_tasks_keyboard())


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    shifted_month = month + delta
    if shifted_month < 1:
        return year - 1, 12
    if shifted_month > 12:
        return year + 1, 1
    return year, shifted_month


def _format_tasks(tasks: list[Task]) -> str:
    if not tasks:
        return "Пока задач нет. Можно добавить первую."

    lines = ["Ваши задачи:"]
    for category in ("personal", "work"):
        category_tasks = [task for task in tasks if task.category == category]
        if not category_tasks:
            continue
        lines.append(CATEGORY_LABELS[category])
        lines.extend(_format_task_for_list(task) for task in category_tasks)

    return "\n\n".join(lines)


def _format_task(task: Task) -> str:
    lines = [f"#{task.id} {task.text}"]
    lines.append(CATEGORY_LABELS.get(task.category, task.category))
    lines.append(f"📅 {_format_deadline(task.deadline_at)}")
    lines.append(IMPORTANCE_LABELS.get(task.importance, task.importance))
    if task.is_done:
        lines.append("✓ выполнена")
    return "\n".join(lines)


def _format_task_for_list(task: Task) -> str:
    lines = [f"#{task.id} {task.text}"]
    lines.append(f"📅 {_format_deadline(task.deadline_at)}")
    lines.append(IMPORTANCE_LABELS.get(task.importance, task.importance))
    if task.is_done:
        lines.append("статус:   выполнена")
    return "\n".join(lines)


def _format_ideas(ideas: list[Idea]) -> str:
    if not ideas:
        return "Пока идей нет. Сюда можно складывать все, что хочется обдумать позже."

    lines = ["💡 Ваши идеи:"]
    for idea in ideas:
        lines.append(f"#{idea.id} {idea.text}")
    return "\n".join(lines)


def _upcoming_tasks(tasks: list[Task]) -> list[Task]:
    week_later = _to_utc_timestamp(datetime.now(LOCAL_TIMEZONE) + timedelta(days=7))
    return [
        task
        for task in tasks
        if task.deadline_at is not None and task.deadline_at <= week_later
    ]


def _parse_deadline(value: str) -> datetime | None:
    lowered = value.lower().strip()
    today = datetime.now(LOCAL_TIMEZONE).date()

    for prefix, day in {"сегодня": today, "завтра": today + timedelta(days=1)}.items():
        if lowered.startswith(prefix + " "):
            time_part = lowered.removeprefix(prefix).strip()
            parsed_time = _parse_time(time_part)
            if parsed_time is None:
                return None
            return datetime.combine(day, parsed_time, tzinfo=LOCAL_TIMEZONE)

    formats = ["%d.%m.%Y %H:%M", "%Y-%m-%d %H:%M"]
    for date_format in formats:
        try:
            return datetime.strptime(value, date_format).replace(tzinfo=LOCAL_TIMEZONE)
        except ValueError:
            pass

    parsed_short = _parse_short_date_time(value)
    if parsed_short is None:
        return None

    parsed = parsed_short.replace(year=today.year, tzinfo=LOCAL_TIMEZONE)
    if parsed.date() < today:
        parsed = parsed.replace(year=today.year + 1)
    return parsed


def _parse_time(value: str):
    try:
        return datetime.strptime(value, "%H:%M").time()
    except ValueError:
        return None


def _is_quiet_time(value: datetime) -> bool:
    start = _parse_quiet_time(QUIET_HOURS_START, "QUIET_HOURS_START")
    end = _parse_quiet_time(QUIET_HOURS_END, "QUIET_HOURS_END")
    current = value.timetz().replace(tzinfo=None)

    if start == end:
        return False
    if start < end:
        return start <= current < end
    return current >= start or current < end


def _parse_quiet_time(value: str, setting_name: str) -> time:
    parsed = _parse_time(value)
    if parsed is None:
        raise RuntimeError(f"Set {setting_name} in HH:MM format")
    return parsed


def _parse_short_date_time(value: str) -> datetime | None:
    try:
        date_part, time_part = value.split(maxsplit=1)
        day_text, month_text = date_part.split(".", maxsplit=1)
        hour_text, minute_text = time_part.split(":", maxsplit=1)
        return datetime(
            year=1900,
            month=int(month_text),
            day=int(day_text),
            hour=int(hour_text),
            minute=int(minute_text),
        )
    except ValueError:
        return None


def _format_deadline(value: int | None) -> str:
    if value is None:
        return "не указан"
    deadline = datetime.fromtimestamp(value, timezone.utc).astimezone(LOCAL_TIMEZONE)
    return deadline.strftime("%d.%m.%Y %H:%M")


def _to_utc_timestamp(value: datetime) -> int:
    return int(value.astimezone(timezone.utc).timestamp())


def _deadline_to_timestamp(selected_date: date, selected_time: time) -> int:
    deadline = datetime.combine(selected_date, selected_time, tzinfo=LOCAL_TIMEZONE)
    return _to_utc_timestamp(deadline)


def _parse_id(value: str | None) -> int | None:
    if not value:
        return None

    first_arg = value.strip().split(maxsplit=1)[0]
    if not first_arg.isdigit():
        return None

    return int(first_arg)


def _parse_callback_id(value: str | None, prefix: str) -> int | None:
    if not value:
        return None

    expected_prefix = prefix + ":"
    if not value.startswith(expected_prefix):
        return None

    task_id = value.removeprefix(expected_prefix)
    if not task_id.isdigit():
        return None

    return int(task_id)


def _clean_text(value: str | None) -> str:
    return (value or "").strip()


def _user_id(message: Message) -> int:
    if message.from_user is None:
        raise ValueError("Message has no sender")
    return message.from_user.id


def _callback_user_id(callback: CallbackQuery) -> int:
    return callback.from_user.id


async def main() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("Set BOT_TOKEN in .env or environment variables")

    logging.basicConfig(level=logging.INFO)
    bot = Bot(BOT_TOKEN)
    await dispatcher.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
