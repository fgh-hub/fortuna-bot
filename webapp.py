import hmac
import hashlib
import json
import os
import random
import secrets
from urllib.parse import parse_qsl
from datetime import datetime
from typing import Optional

from fastapi import FastAPI, Request, Header, HTTPException, Depends
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from aiogram import Bot
from aiogram.types import LabeledPrice

# Импорты из твоих файлов
from config import BOT_TOKEN, SPONSOR_CHANNEL_ID, BOX_REWARDS
from db import (
    get_balance, change_balance, get_user, log_bet, get_setting,
    create_user, get_top_players, get_user_stats, get_user_tasks, claim_task_reward,
    claim_daily_box
)
from rng import spin_slots, calc_slots_win, spin_wheel, roll_dice, spin_plinko
from cryptopay import create_invoice
from shop import CRYPTO_PACKAGES

app = FastAPI()

# Инициализируем бота для создания инвойсов и проверки подписок
bot = Bot(token=BOT_TOKEN)

# Разрешаем FastAPI отдавать статические файлы (HTML, CSS, картинки)
if not os.path.exists("static"):
    os.makedirs("static")
app.mount("/static", StaticFiles(directory="static"), name="static")


# ==========================================
# АВТОРИЗАЦИЯ TELEGRAM
# ==========================================
def verify_init_data(init_data: str) -> int:
    """Проверяет подпись Telegram и возвращает ID пользователя"""
    try:
        parsed_data = dict(parse_qsl(init_data))
        if "hash" not in parsed_data:
            return None
            
        received_hash = parsed_data.pop("hash")
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(parsed_data.items()))
        
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calculated_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        
        if calculated_hash == received_hash:
            user_data = json.loads(parsed_data["user"])
            return user_data["id"]
    except Exception:
        pass
    return None


def verify_admin(init_data: str):
    from config import ADMIN_IDS
    user_id = verify_init_data(init_data)
    if not user_id or int(user_id) not in ADMIN_IDS:
        raise HTTPException(status_code=403, detail="Доступ запрещен")
    return user_id


# ==========================================
# БАЗОВЫЕ ЭНДПОИНТЫ
# ==========================================
@app.get("/", response_class=HTMLResponse)
async def get_webapp():
    # Отдаем HTML файл Mini App
    with open("static/index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.get("/api/balance")
async def api_balance(x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id:
        raise HTTPException(status_code=401, detail="Unauthorized")
    
    # Если юзера нет в базе, создаем его
    user = await get_user(user_id)
    if not user:
        await create_user(user_id, None, None, 0)
        
    balance = await get_balance(user_id)
    return {"balance": balance}


# ==========================================
# ПРОФИЛЬ И СТАТИСТИКА
# ==========================================
@app.get("/api/profile")
async def api_get_profile(x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")
    
    stats = await get_user_stats(user_id)
    if not stats:
        raise HTTPException(404, "Пользователь не найден")
        
    return stats


@app.get("/api/top")
async def api_top_players():
    players = await get_top_players(10)
    
    result = []
    for i, p in enumerate(players):
        name = p["username"] if p["username"] else f"Игрок_{p['tg_id'] % 1000}"
        result.append({
            "place": i + 1,
            "name": name,
            "balance": p["balance"]
        })
        
    return result


# ==========================================
# ЗАДАНИЯ
# ==========================================
TASKS_DB = [
    {"id": "first_steps", "title": "Сделать 10 ставок", "reward": 500, "target": 10, "type": "bets"},
    {"id": "active_player", "title": "Сделать 50 ставок", "reward": 2000, "target": 50, "type": "bets"},
    {"id": "high_roller", "title": "Сделать 100 ставок", "reward": 5000, "target": 100, "type": "bets"},
]

@app.get("/api/tasks")
async def api_get_tasks(x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    completed, bets_count = await get_user_tasks(user_id)
    
    result = []
    for task in TASKS_DB:
        is_completed = task["id"] in completed
        is_reachable = bets_count >= task["target"]
        
        result.append({
            "id": task["id"],
            "title": task["title"],
            "reward": task["reward"],
            "target": task["target"],
            "progress": min(bets_count, task["target"]),
            "is_completed": is_completed,
            "is_reachable": is_reachable
        })
        
    return result

class TaskClaimReq(BaseModel):
    task_id: str

@app.post("/api/tasks/claim")
async def api_claim_task(req: TaskClaimReq, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    task = next((t for t in TASKS_DB if t["id"] == req.task_id), None)
    if not task:
        raise HTTPException(400, "Задание не найдено")

    _, bets_count = await get_user_tasks(user_id)
    if bets_count < task["target"]:
        raise HTTPException(400, "Условия задания еще не выполнены")

    success = await claim_task_reward(user_id, task["id"], task["reward"])
    
    if success:
        new_balance = await get_balance(user_id)
        return {"status": "success", "reward": task["reward"], "balance": new_balance}
    else:
        raise HTTPException(400, "Награда уже получена")


# ==========================================
# БЕСПЛАТНОЕ КОЛЕСО (БОКС)
# ==========================================
@app.post("/api/claim_box")
async def api_claim_box(x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    # 1. Проверяем подписку
    try:
        member = await bot.get_chat_member(chat_id=SPONSOR_CHANNEL_ID, user_id=user_id)
        is_subscribed = member.status in ["member", "administrator", "creator"]
    except Exception:
        is_subscribed = False

    if not is_subscribed:
        return {"status": "not_subscribed", "message": "Сначала подпишись на канал!"}

    # 2. Пытаемся выдать награду
    success, won_amount = await claim_daily_box(user_id, BOX_REWARDS)
    new_balance = await get_balance(user_id)

    if success:
        return {"status": "success", "win": won_amount, "balance": new_balance}
    else:
        return {"status": "already_claimed", "message": "Ты уже открывал бокс сегодня!", "balance": new_balance}


# ==========================================
# ОПЛАТА ЗВЕЗДАМИ И КРИПТОЙ
# ==========================================
STARS_PACKAGES = {
    "pack_1000": {"stars": 50, "chips": 1000, "label": "1 000 фишек"},
    "pack_5000": {"stars": 200, "chips": 5000, "label": "5 000 фишек"},
    "pack_20000": {"stars": 700, "chips": 20000, "label": "20 000 фишек"},
}

@app.post("/api/buy_stars/{pack_key}")
async def api_buy_stars(pack_key: str, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")
        
    pack = STARS_PACKAGES.get(pack_key)
    if not pack: raise HTTPException(400, "Пакет не найден")

    invoice_link = await bot.create_invoice_link(
        title=f"Покупка: {pack['label']}",
        description=f"Начисление {pack['chips']} виртуальных фишек",
        payload=f"{pack_key}:{user_id}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=pack['label'], amount=pack['stars'])]
    )
    return {"invoice_link": invoice_link}


class CustomStarsRequest(BaseModel):
    chips: int
    stars: int

@app.post("/api/buy_custom_stars")
async def api_buy_custom_stars(req: CustomStarsRequest, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    if req.chips < 100 or req.chips > 100000:
        raise HTTPException(status_code=400, detail="Сумма от 100 до 100 000 фишек")
    
    calculated_stars = int(req.chips * 0.05)
    if calculated_stars < 1: calculated_stars = 1

    invoice_link = await bot.create_invoice_link(
        title=f"Покупка: {req.chips} фишек",
        description=f"Начисление {req.chips} виртуальных фишек",
        payload=f"custom:{req.chips}:{user_id}", 
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=f"{req.chips} фишек", amount=calculated_stars)]
    )
    return {"invoice_link": invoice_link}


class CryptoBuyRequest(BaseModel):
    pack_key: str

@app.post("/api/buy_crypto")
async def api_buy_crypto(req: CryptoBuyRequest, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    pack = CRYPTO_PACKAGES.get(req.pack_key)
    if not pack: raise HTTPException(400, "Пакет не найден")

    payload = f"{req.pack_key}:{user_id}"
    inv = await create_invoice(pack["asset"], pack["amount"], pack["label"], payload)

    return {"pay_url": inv["bot_invoice_url"], "invoice_id": inv["invoice_id"]}


# ==========================================
# РЕФЕРАЛЬНАЯ СИСТЕМА
# ==========================================
@app.get("/api/ref_link")
async def api_ref_link(x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    bot_info = await bot.get_me()
    ref_link = f"https://t.me/{bot_info.username}?start={user_id}"
    
    return {"link": ref_link}


# ==========================================
# PVP МАТЧМЕЙКИНГ
# ==========================================
pvp_queue = {}
pvp_results = {}

class PvPRequest(BaseModel):
    bet: int

@app.post("/api/pvp/join_queue")
async def api_pvp_join(req: PvPRequest, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    user = await get_user(user_id)
    if not user or user["balance"] < req.bet:
        raise HTTPException(400, "Недостаточно фишек")

    opponent_id = None
    for uid, bet in list(pvp_queue.items()):
        if bet == req.bet and uid != user_id:
            opponent_id = uid
            del pvp_queue[uid]
            break

    if opponent_id:
        await change_balance(user_id, -req.bet, "pvp_bet")
        
        winner = random.choice([user_id, opponent_id])
        win_amount = int(req.bet * 2 * 0.95)
        
        await change_balance(winner, win_amount, "pvp_win")

        pvp_results[opponent_id] = {
            "status": "finished",
            "winner_id": winner,
            "win_amount": win_amount
        }
        
        return {"status": "matched", "winner_id": winner}
    else:
        await change_balance(user_id, -req.bet, "pvp_bet")
        pvp_queue[user_id] = req.bet
        return {"status": "waiting"}

@app.get("/api/pvp/check_status")
async def api_pvp_check(x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    if user_id in pvp_results:
        result = pvp_results[user_id]
        del pvp_results[user_id]
        return result

    if user_id in pvp_queue:
        return {"status": "waiting"}
        
    return {"status": "idle"}

@app.post("/api/pvp/cancel")
async def api_pvp_cancel(x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")
    
    if user_id in pvp_queue:
        bet = pvp_queue[user_id]
        await change_balance(user_id, bet, "pvp_refund")
        del pvp_queue[user_id]
        return {"status": "cancelled"}
    return {"status": "error"}


# ==========================================
# АДМИНКА
# ==========================================
@app.get("/api/admin/stats")
async def api_admin_stats(x_init_data: str = Header(None)):
    await verify_admin(x_init_data)
    
    import aiosqlite
    from db import DB_PATH
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        
        async with db.execute("SELECT COUNT(*) c FROM users") as c:
            users = (await c.fetchone())["c"]
            
        async with db.execute("SELECT COUNT(*) c, COALESCE(SUM(amount),0) t FROM bets") as c:
            row = await c.fetchone()
            bets, turnover = row["c"], row["t"]
            
        async with db.execute("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE type='stars_purchase'") as c:
            stars_income = (await c.fetchone())["s"]
            
    return {
        "total_users": users,
        "total_bets": bets,
        "turnover": turnover,
        "stars_income": stars_income
    }

@app.get("/api/admin/users")
async def api_admin_users(x_init_data: str = Header(None)):
    await verify_admin(x_init_data)
    
    import aiosqlite
    from db import DB_PATH
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT tg_id, username, balance, is_banned FROM users ORDER BY balance DESC LIMIT 50") as cur:
            users = await cur.fetchall()
            return [dict(u) for u in users]

class AdminActionReq(BaseModel):
    action: str
    tg_id: int
    amount: int = 0

@app.post("/api/admin/action")
async def api_admin_action(req: AdminActionReq, x_init_data: str = Header(None)):
    await verify_admin(x_init_data)
    
    from db import ban_user, unban_user
    if req.action == "ban":
        await ban_user(req.tg_id)
    elif req.action == "unban":
        await unban_user(req.tg_id)
    elif req.action == "add_balance":
        await change_balance(req.tg_id, req.amount, "admin_add")
        
    return {"status": "ok"}


# ==========================================
# ИГРОВОЙ ПРОЦЕСС (API PLAY)
# ==========================================
class BetRequest(BaseModel):
    game: str
    bet: int

@app.post("/api/play")
async def api_play(req: BetRequest, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")
        
    user = await get_user(user_id)
    if user and user["is_banned"]:
        raise HTTPException(status_code=403, detail="Banned")

    if req.bet < 10:
        raise HTTPException(status_code=400, detail="Минимальная ставка: 10 фишек")
    if req.bet > 10000:
        raise HTTPException(status_code=400, detail="Максимальная ставка: 10 000 фишек")

    # Списываем ставку
    new_bal = await change_balance(user_id, -req.bet, "bet", meta=req.game)
    if new_bal is None:
        raise HTTPException(status_code=400, detail="Недостаточно фишек")

    win = 0
    result_data = {}

    if req.game == "slots":
        reels = spin_slots()
        win = await calc_slots_win(reels, req.bet)
        result_data = {"reels": reels}
        
    elif req.game == "wheel":
       wheel_multipliers = [0, 0.5, 1, 1.5, 2, 3, 5, 10, 50]
       sector = secrets.randbelow(len(wheel_multipliers))
       mult = wheel_multipliers[sector]
       result_data = {"mult": mult, "sector": sector}

    elif req.game == "dice":
        roll, win = await roll_dice(req.bet, "over")
        result_data = {"roll": roll}
        
    elif req.game == "plinko":
        # ОБНОВЛЕННАЯ ЛОГИКА ПЛИНКО С ОТРИЦАТЕЛЬНЫМИ КОЭФФИЦИЕНТАМИ
        position = secrets.randbelow(9)
        multipliers = [-2.5, -1.2, 0.5, 1.5, 5.0, 1.5, 0.5, -1.2, -2.5] 
        mult = multipliers[position]
        
        win = int(req.bet * mult)
        
        # Если кэф отрицательный, игрок просто теряет ставку (выигрыш 0)
        if mult < 0:
            win = 0 
            
        result_data = {"position": position, "mult": mult}

    else:
        raise HTTPException(status_code=400, detail="Неизвестная игра")

    # Начисляем выигрыш
    if win > 0:
        await change_balance(user_id, win, "win", meta=req.game)

    await log_bet(user_id, req.game, req.bet, win, str(result_data))

    final_balance = await get_balance(user_id)
    return {"win": win, "result": result_data, "balance": final_balance}

@app.post("/api/shop/gift")
async def api_buy_gift(request: Request, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    data = await request.json()
    gift_id = data.get("gift_id")
    cost = data.get("cost")
    currency = data.get("currency")

    return {"status": "success", "message": "Подарок отправлен!"}

from db import add_user_gift, get_user_gifts, delete_user_gift

@app.post("/api/shop/gift")
async def api_buy_gift(request: Request, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")
    
    data = await request.json()
    gift_id = data.get("gift_id")
    cost = data.get("cost")
    currency = data.get("currency")
    
    # Словарь с названиями и ценами продажи подарков
    gifts_db = {
        "starter": {"name": "🎒 Пакет 'Новичок'", "sell": 500},
        "pro": {"name": "🎁 Пакет 'Профи'", "sell": 2000},
        "vip": {"name": "💎 Пакет 'VIP'", "sell": 10000},
        "emperor": {"name": "👑 Пакет 'Император'", "sell": 50000}
    }
    
    if gift_id not in gifts_db:
        raise HTTPException(400, "Подарок не найден")

    # Списываем Stars или Gram (заглушка для реальной оплаты)
    # await change_balance(user_id, -cost, f"buy_gift_{currency}")
    
    # Выдаем подарок в инвентарь
    gift_info = gifts_db[gift_id]
    await add_user_gift(user_id, gift_info["name"], gift_info["sell"])
    
    return {"status": "success", "message": "Подарок добавлен в инвентарь!"}

# --- ПРОДАЖА ПОДАРКА ---
class SellGiftRequest(BaseModel):
    gift_id: int

@app.post("/api/profile/sell_gift")
async def api_sell_gift(req: SellGiftRequest, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    gifts = await get_user_gifts(user_id)
    gift = next((g for g in gifts if g["id"] == req.gift_id), None)
    
    if not gift:
        raise HTTPException(404, "Подарок не найден в инвентаре")

    # Начисляем фишки за продажу
    await change_balance(user_id, gift["sell_price"], "sell_gift")
    await delete_user_gift(req.gift_id, user_id)
    
    new_balance = await get_balance(user_id)
    return {"status": "success", "balance": new_balance}

@app.get("/api/profile/inventory")
async def api_get_inventory(x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")
    gifts = await get_user_gifts(user_id)
    return [dict(g) for g in gifts]

import random

# --- ИГРА TOWER RUSH ---
class TowerRequest(BaseModel):
    bet: int
    level: int # Текущий этаж (начинается с 1)

@app.post("/api/tower/play")
async def api_tower_play(req: TowerRequest, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")

    # Проверка баланса
    user = await get_user(user_id)
    if not user or user["balance"] < req.bet:
        raise HTTPException(400, "Недостаточно фишек")

    # Если это первый шаг (уровень 1), списываем ставку
    if req.level == 1:
        await change_balance(user_id, -req.bet, "tower_bet")

    # Шанс обрушения растёт с каждым этажом.
    # На 1 этаже шанс 5%, на 10 этаже - 50% и т.д.
    crash_chance = 5 + (req.level * 4.5) 
    
    # Если рандом меньше шанса - башня падает
    if random.randint(1, 100) <= crash_chance:
        return {
            "status": "crash", 
            "message": "Башня обрушилась!",
            "win": 0
        }
    
    # Если не упала - считаем новый коэффициент
    # Коэффициент растёт с каждым этажом (например, на 15%)
    current_multiplier = round(1.15 ** req.level, 2)
    potential_win = int(req.bet * current_multiplier)

    return {
        "status": "success",
        "multiplier": current_multiplier,
        "potential_win": potential_win,
        "next_level": req.level + 1
    }

# Эндпоинт для забора выигрыша (Cash Out)
@app.post("/api/tower/cashout")
async def api_tower_cashout(request: Request, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")
    
    data = await request.json()
    win_amount = data.get("win")
    
    if win_amount > 0:
        await change_balance(user_id, win_amount, "tower_win")
        
    new_bal = await get_balance(user_id)
    return {"status": "success", "balance": new_bal}

@app.post("/api/shop/buy_case")
async def api_buy_case(request: Request, x_init_data: str = Header(None)):
    user_id = verify_init_data(x_init_data)
    if not user_id: raise HTTPException(401, "Unauthorized")
    
    data = await request.json()
    case_type = data.get("case_type")
    cost = data.get("cost")
    
    new_bal = await change_balance(user_id, -cost, "buy_case")
    if new_bal is None: raise HTTPException(400, "Недостаточно фишек")
    
    # Списки NFT-подарков (Эмуляция реальных коллекций Telegram)
    cases_db = {
        "cheap": [
            {"name": "🌹 Роза", "collection": "Rose", "img": "rose.png", "price": 50},
            {"name": "❤️ Сердце", "collection": "Heart", "img": "heart.png", "price": 100},
            {"name": "🧸 Мишка", "collection": "Bear", "img": "bear.png", "price": 150}
        ],
        "mid": [
            {"name": "🍾 Шампанское", "collection": "Champagne", "img": "champagne.png", "price": 1500},
            {"name": "🚀 Ракета", "collection": "Rocket", "img": "rocket.png", "price": 3000},
            {"name": "🎩 Шляпа Дурова", "collection": "Durov's Cap", "img": "cap.png", "price": 5000}
        ],
        "expensive": [
            {"name": "🐸 Плюшевый Пепе", "collection": "Plush Pepe", "img": "pepe.png", "price": 50000},
            {"name": "💎 Алмаз", "collection": "Diamond", "img": "diamond.png", "price": 25000}
        ]
    }
    
    # Выбираем случайный подарок
    won_gift = random.choice(cases_db.get(case_type, cases_db["cheap"]))
    
    # Генерируем случайный NFT-номер (от 1 до 10000)
    nft_number = random.randint(1, 10000)
    
    # Сохраняем в БД с NFT-данными
    await add_user_gift(
        user_id, 
        won_gift["name"], 
        won_gift["collection"], 
        nft_number, 
        won_gift["price"], 
        won_gift["img"]
    )
    
    return {
        "status": "success", 
        "gift": won_gift["name"], 
        "collection": won_gift["collection"],
        "nft_number": nft_number,
        "img": won_gift["img"],
        "price": won_gift["price"],
        "balance": new_bal
    }
