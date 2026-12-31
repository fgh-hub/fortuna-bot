from aiogram import Router, types
from aiogram.filters import Command

router = Router()

@router.message(Command("games"))
async def cmd_games(message: types.Message):
    await message.answer(
        "Игры доступны в приложении FORTUNA.\n"
        "Нажми /start → «🎮 Играть»."
    )
