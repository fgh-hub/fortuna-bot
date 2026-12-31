from aiogram import Router, types
from aiogram.filters import Command

router = Router()

@router.message(Command("stars"))
async def cmd_stars(message: types.Message):
    await message.answer(
        "Пополнение Stars — внутри приложения FORTUNA.\n"
        "Нажми /start → «🎮 Играть» → «+»."
    )
