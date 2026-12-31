from aiogram import Router, types
from aiogram.filters import Command

router = Router()

@router.message(Command("ton"))
async def cmd_ton(message: types.Message):
    await message.answer(
        "Оплата TON — внутри приложения FORTUNA.\n"
        "Нажми /start → «🎮 Играть» → иконка кошелька."
    )
