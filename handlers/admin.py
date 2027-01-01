import os
from aiogram import Router, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

router = Router()
ADMIN_IDS = {6041344172}
ADMIN_URL = os.getenv("ADMIN_URL", "https://fortuna-bot-rg5p.onrender.com/admin")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}

print("DEBUG handlers/admin ADMIN_IDS =", ADMIN_IDS)


@router.message(Command("admin"))
async def cmd_admin(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Доступ запрещён")
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⚙ Открыть админку", web_app=WebAppInfo(url=ADMIN_URL))
    ]])
    await message.answer("Админ-панель FORTUNA:", reply_markup=kb)


@router.message(Command("whoami"))
async def cmd_whoami(message: types.Message):
    u = message.from_user
    await message.answer(
        f"ID: {u.id}\nUsername: @{u.username or '—'}\n"
        f"Admin: {'да' if u.id in ADMIN_IDS else 'нет'}"
    )
