import asyncio
import logging
import uvicorn
import os
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo

from config import BOT_TOKEN
from db import init_db
from handlers import start, games, box, shop_stars, shop_crypto, admin
from webapp import app as fastapi_app

logging.basicConfig(level=logging.INFO)

WEBAPP_URL = "https://3306a60ed6396820-160-119-71-247.serveousercontent.com "

async def main():
    await init_db()
    port = int(os.getenv("PORT", 8000))
    config = uvicorn.Config(fastapi_app, host="0.0.0.0", port=8000, log_level="info")
    server = uvicorn.Server(config)
    asyncio.create_task(server.serve())

    #session = AiohttpSession(proxy="socks5://127.0.0.1:10808")

    bot = Bot(token=BOT_TOKEN) #session=session
    dp = Dispatcher(storage=MemoryStorage())

    dp.include_router(start.router)
    dp.include_router(games.router)
    dp.include_router(box.router)
    dp.include_router(shop_stars.router)
    dp.include_router(shop_crypto.router)
    dp.include_router(admin.router)

    @dp.message(lambda message: message.text == "🎰 Играть")
    async def open_webapp(message):
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Открыть Fortuna", web_app=WebAppInfo(url=WEBAPP_URL))]
        ])
        await message.answer("Нажми на кнопку ниже, чтобы открыть казино:", reply_markup=kb)

    # Очищаем старые обновления и запускаем бота
    await bot.delete_webhook(drop_pending_updates=True)
    
    logging.info("Бот и веб-сервер успешно запущены!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Бот остановлен.")
