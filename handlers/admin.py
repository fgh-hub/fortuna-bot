import os
import asyncio
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from aiogram import Router

router = Router()

load_dotenv()

ADMIN_BOT_TOKEN = os.getenv("ADMIN_BOT_TOKEN", "9234580597:AAFAb0PY1NfsFwbme7SnbWi2L5Rl-zQIqLU")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}

bot = Bot(token=ADMIN_BOT_TOKEN)
dp = Dispatcher()

ADMIN_URL = "https://fortuna-bot-rg5p.onrender.com/admin"

@router.message(Command("admin"))
async def admin(message: types.Message):
    # проверка прав
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Доступ запрещён")
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="⚙ Открыть админку",
            web_app=WebAppInfo(url=ADMIN_URL)
        )
    ]])
    await message.answer("Админ-панель FORTUNA:", reply_markup=kb)


@dp.message(Command("admin"))
async def admin_cmd(message: types.Message):
    await start(message)


@dp.message(Command("whoami"))
async def whoami(message: types.Message):
    """Помощник: показывает твой user_id (для добавления в ADMIN_IDS)."""
    await message.answer(
        f"Твой user_id: `{message.from_user.id}`\n"
        f"Username: @{message.from_user.username or '—'}\n"
        f"В ADMIN_IDS: {'да' if message.from_user.id in ADMIN_IDS else 'нет'}",
        parse_mode="Markdown"
    )


async def main():
    print("Admin bot started")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
