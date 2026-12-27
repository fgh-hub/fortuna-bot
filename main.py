import os
import asyncio
import logging

import uvicorn
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

# ===== Загружаем .env =====
load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_BOT_TOKEN = os.getenv("ADMIN_BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
PORT = int(os.getenv("PORT", "8000"))

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN не задан в Environment")

# ===== Импортируем FastAPI-приложение (API + админка) =====
from api import app as fastapi_app

# ===== Импортируем роутеры бота =====
from handlers import start, games, box, shop_stars, shop_crypto, admin

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("fortuna")


# ===== Бот =====
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

# Подключаем все роутеры
dp.include_router(start.router)
dp.include_router(games.router)
dp.include_router(box.router)
dp.include_router(shop_stars.router)
dp.include_router(shop_crypto.router)
dp.include_router(admin.router)


# ===== Запуск бота =====
async def run_bot():
    log.info("Starting bot polling...")
    try:
        await dp.start_polling(bot)
    except Exception as e:
        log.exception("Bot polling error: %s", e)


# ===== Запуск FastAPI (API + админка) =====
async def run_api():
    log.info("Starting FastAPI on port %s...", PORT)
    config = uvicorn.Config(
        fastapi_app,
        host="0.0.0.0",
        port=PORT,
        log_level="info",
    )
    server = uvicorn.Server(config)
    await server.serve()


# ===== Главный вход =====
async def main():
    log.info("FORTUNA starting...")
    log.info("ADMIN_IDS: %s", ADMIN_IDS)
    log.info("PORT: %s", PORT)

    await asyncio.gather(
        run_bot(),
        run_api(),
    )


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("Stopped.")
