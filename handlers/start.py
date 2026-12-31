import os
from aiogram import Router, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

from db import ensure_user, get_user

router = Router()

GAME_URL = os.getenv("GAME_URL", "https://fortuna-bot-rg5p.onrender.com/")
ADMIN_URL = os.getenv("ADMIN_URL", "https://fortuna-bot-rg5p.onrender.com/admin")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}


@router.message(Command("start"))
async def cmd_start(message: types.Message):
    u = message.from_user
    await ensure_user(u.id, u.username or "", u.first_name or "")

    buttons = [
        [InlineKeyboardButton(text="🎮 Играть в FORTUNA", web_app=WebAppInfo(url=GAME_URL))]
    ]
    if u.id in ADMIN_IDS:
        buttons.append([InlineKeyboardButton(text="⚙ Админка", web_app=WebAppInfo(url=ADMIN_URL))])

    kb = InlineKeyboardMarkup(inline_keyboard=buttons)
    await message.answer(
        f"Добро пожаловать, {u.first_name or 'игрок'}!\n"
        "Нажми кнопку ниже, чтобы начать.",
        reply_markup=kb,
    )
