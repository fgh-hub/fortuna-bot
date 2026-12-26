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

WEBAPP_URL = "https://fortuna-bot-rg5p.onrender.com"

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
import os, json, hashlib, hmac, sqlite3
from urllib.parse import parse_qsl
from fastapi import FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
START_BALANCE = float(os.getenv("START_BALANCE", "250"))
DB_PATH = "database.db"

app = FastAPI()

# --- Инициализация БД ---
def init_db():
    with open("schema.sql", "r", encoding="utf-8") as f:
        sql = f.read()
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(sql)
    conn.commit()
    conn.close()

init_db()

# --- Валидация initData ---
def validate(init_data: str):
    try:
        data = dict(parse_qsl(init_data))
        h = data.pop("hash")
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if calc != h:
            return None
        return json.loads(data["user"])
    except Exception:
        return None

# --- Получить/создать пользователя ---
def get_user(tg_id: int, username: str = "Player"):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
    row = cur.fetchone()
    if not row:
        cur.execute(
            "INSERT INTO users (tg_id, username, balance) VALUES (?, ?, ?)",
            (tg_id, username, START_BALANCE)
        )
        cur.execute(
            "INSERT INTO stats (tg_id, total_bets, total_wagered, total_won) VALUES (?, 0, 0, 0)",
            (tg_id,)
        )
        conn.commit()
        cur.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
        row = cur.fetchone()
    conn.close()
    return dict(row)

# ==========================================
# API
# ==========================================

@app.get("/api/balance")
async def api_balance(x_init_data: str = Header(None)):
    user = validate(x_init_data)
    if not user:
        raise HTTPException(403, "Invalid init data")
    u = get_user(user["id"], user.get("first_name", "Player"))
    return {"balance": u["balance"]}

@app.get("/api/top")
async def api_top():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT tg_id, username, balance FROM users ORDER BY balance DESC LIMIT 10")
    rows = cur.fetchall()
    conn.close()
    return [
        {"place": i + 1, "name": r["username"], "balance": r["balance"]}
        for i, r in enumerate(rows)
    ]

@app.post("/api/buy_pack")
async def api_buy_pack(body: dict, x_init_data: str = Header(None)):
    user = validate(x_init_data)
    if not user: raise HTTPException(403)
    tg_id = user["id"]
    pack_id = body.get("pack_id")
    price = float(body.get("price", 0))

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
    row = cur.fetchone()
    if not row: raise HTTPException(404, "User not found")
    if row["balance"] < price:
        conn.close()
        raise HTTPException(400, "Недостаточно средств")

    cur.execute("UPDATE users SET balance = balance - ? WHERE tg_id = ?", (price, tg_id))
    cur.execute("INSERT OR IGNORE INTO owned_packs (tg_id, pack_id) VALUES (?, ?)", (tg_id, pack_id))
    conn.commit()
    cur.execute("SELECT balance FROM users WHERE tg_id = ?", (tg_id,))
    new_balance = cur.fetchone()["balance"]
    conn.close()
    return {"success": True, "balance": new_balance}

@app.get("/api/owned_packs")
async def api_owned_packs(x_init_data: str = Header(None)):
    user = validate(x_init_data)
    if not user: raise HTTPException(403)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT pack_id FROM owned_packs WHERE tg_id = ?", (user["id"],))
    rows = cur.fetchall()
    conn.close()
    return {"packs": [r[0] for r in rows]}

@app.get("/api/owned_stickers")
async def api_owned_stickers(x_init_data: str = Header(None)):
    user = validate(x_init_data)
    if not user: raise HTTPException(403)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM owned_stickers WHERE tg_id = ?", (user["id"],))
    rows = cur.fetchall()
    conn.close()
    return {"stickers": [dict(r) for r in rows]}

@app.post("/api/owned_stickers")
async def api_add_sticker(body: dict, x_init_data: str = Header(None)):
    """Добавить стикер после рулетки"""
    user = validate(x_init_data)
    if not user: raise HTTPException(403)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO owned_stickers (tg_id, sticker_id, pack_id, is_neon, color) VALUES (?, ?, ?, ?, ?)",
        (user["id"], body["sticker_id"], body["pack_id"], int(body.get("is_neon", 0)), body.get("color"))
    )
    conn.commit()
    conn.close()
    return {"success": True}

@app.get("/api/card_stickers")
async def api_card_stickers(x_init_data: str = Header(None)):
    user = validate(x_init_data)
    if not user: raise HTTPException(403)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("SELECT * FROM card_stickers WHERE tg_id = ?", (user["id"],))
    rows = cur.fetchall()
    conn.close()
    return {"card_stickers": [dict(r) for r in rows]}

@app.post("/api/card_stickers")
async def api_add_card_sticker(body: dict, x_init_data: str = Header(None)):
    user = validate(x_init_data)
    if not user: raise HTTPException(403)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO card_stickers (tg_id, sticker_id, pack_id, is_neon, color, x, y, rot, side) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (user["id"], body["sticker_id"], body["pack_id"], int(body.get("is_neon", 0)),
         body.get("color"), body.get("x", 50), body.get("y", 50), body.get("rot", 0), body.get("side", "front"))
    )
    conn.commit()
    conn.close()
    return {"success": True}

@app.delete("/api/card_stickers")
async def api_clear_card_stickers(x_init_data: str = Header(None)):
    user = validate(x_init_data)
    if not user: raise HTTPException(403)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("DELETE FROM card_stickers WHERE tg_id = ?", (user["id"],))
    conn.commit()
    conn.close()
    return {"success": True}

# Статика (HTML, стикеры)
app.mount("/", StaticFiles(directory=".", html=True), name="static")

import asyncio
import uvicorn
from aiogram import Bot, Dispatcher
from server import app # твой FastAPI из server.py
from handlers import start, games, admin

async def run_bot():
    bot = Bot(token=os.getenv("BOT_TOKEN"))
    dp = Dispatcher()
    dp.include_router(start.router)
    dp.include_router(games.router)
    dp.include_router(admin.router)
    await dp.start_polling(bot)

async def run_api():
    config = uvicorn.Config(app, host="0.0.0.0", port=int(os.getenv("PORT", 8000)))
    server = uvicorn.Server(config)
    await server.serve()

async def main():
    await asyncio.gather(run_bot(), run_api())

if __name__ == "__main__":
    asyncio.run(main())

import os
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

@app.get("/")
async def root():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))

@app.get("/admin")
async def admin_page():
    return FileResponse(os.path.join(STATIC_DIR, "admin.html"))

import asyncio
import os
import uvicorn
from aiogram import Bot, Dispatcher
from api import app
from handlers import start, games, box, shop_stars, shop_crypto, admin

async def run_bot():
    bot = Bot(token=os.getenv("BOT_TOKEN"))
    dp = Dispatcher()
    dp.include_router(start.router)
    dp.include_router(games.router)
    dp.include_router(box.router)
    dp.include_router(shop_stars.router)
    dp.include_router(shop_crypto.router)
    dp.include_router(admin.router)
    await dp.start_polling(bot)

async def run_api():
    config = uvicorn.Config(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
    server = uvicorn.Server(config)
    await server.serve()

async def main():
    await asyncio.gather(run_bot(), run_api())

if __name__ == "__main__":
    asyncio.run(main())

from fastapi.responses import FileResponse
import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

@app.get("/admin")
async def admin_page():
    path = os.path.join(STATIC_DIR, "admin.html")
    if os.path.exists(path):
        return FileResponse(path)
    return {"error": "admin.html not found", "path": path}




