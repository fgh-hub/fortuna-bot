import os
import logging

from aiogram import Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

log = logging.getLogger("admin_bot")

ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
ADMIN_URL = os.getenv("ADMIN_URL", "https://fortuna-bot-rg5p.onrender.com/admin")


def setup_admin_router(dp: Dispatcher):
    """Регистрирует хендлеры админ-бота в переданный Dispatcher."""

    @dp.message(Command("start"))
    async def cmd_start(message: types.Message):
        u = message.from_user
        if u.id not in ADMIN_IDS:
            await message.answer("⛔ Этот бот только для админов FORTUNA.")
            return

        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(
                text="⚙ Открыть админку",
                web_app=WebAppInfo(url=ADMIN_URL)
            )
        ]])
        await message.answer(
            "👋 Привет, админ.\nНажми кнопку ниже, чтобы открыть панель управления.",
            reply_markup=kb
        )

    @dp.message(Command("admin"))
    async def cmd_admin(message: types.Message):
        await cmd_start(message)

    @dp.message(Command("whoami"))
    async def cmd_whoami(message: types.Message):
        u = message.from_user
        await message.answer(
            f"ID: {u.id}\n"
            f"Username: @{u.username or '—'}\n"
            f"Admin: {'да' if u.id in ADMIN_IDS else 'нет'}\n"
            f"ADMIN_IDS: {sorted(ADMIN_IDS)}"
        )
