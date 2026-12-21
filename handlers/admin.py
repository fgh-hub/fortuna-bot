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
ADMIN_URL = os.getenv("ADMIN_URL", "https://fortuna-bot-rg5p.onrender.com/admin")

bot = Bot(token=ADMIN_BOT_TOKEN)
dp = Dispatcher()


@dp.message(Command("start"))
async def start(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ Этот бот только для админов FORTUNA.")
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text="⚙ Открыть админку",
            web_app=WebAppInfo(url=ADMIN_URL)
        )
    ]])
    await message.answer(
        "👋 Привет, админ.\n\n"
        "Нажми кнопку ниже, чтобы открыть панель управления FORTUNA.",
        reply_markup=kb
    )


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
