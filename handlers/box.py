from aiogram import Router, types
from aiogram.filters import Command

router = Router()

@router.message(Command("box"))
async def cmd_box(message: types.Message):
    await message.answer("Кейсы и боксы доступны в приложении FORTUNA.")
