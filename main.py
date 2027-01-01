import os
import asyncio
import logging

import uvicorn
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "6041344172").split(",") if x.strip()}
PORT = int(os.getenv("PORT", "8000"))

if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN не задан в Environment")

from db import init_db
from api import app as fastapi_app
from handlers import start, games, box, shop_stars, shop_crypto, admin

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("fortuna")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

dp.include_router(start.router)
dp.include_router(games.router)
dp.include_router(box.router)
dp.include_router(shop_stars.router)
dp.include_router(shop_crypto.router)
dp.include_router(admin.router)


async def run_bot():
    log.info("Starting bot polling...")
    await dp.start_polling(bot)


async def run_api():
    log.info("Starting FastAPI on port %s...", PORT)
    config = uvicorn.Config(fastapi_app, host="0.0.0.0", port=PORT, log_level="info")
    server = uvicorn.Server(config)
    await server.serve()


async def main():
    log.info("FORTUNA starting...")
    log.info("ADMIN_IDS: %s", ADMIN_IDS)
    await init_db()
    log.info("DB initialized")
    await asyncio.gather(run_bot(), run_api())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("Stopped.")
