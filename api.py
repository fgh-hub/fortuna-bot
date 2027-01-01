import os
import json
import time
import hmac
import hashlib
import random
from typing import Optional
from urllib.parse import parse_qsl

import aiosqlite
import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from db import (
    DB_PATH, init_db, get_user, ensure_user,
    add_balance, get_rtp, log_admin
)

load_dotenv()

# ===== ENV =====
BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_BOT_TOKEN = os.getenv("ADMIN_BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}
STAR_RATE = float(os.getenv("STAR_RATE", "0.25"))

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

app = FastAPI(title="FORTUNA API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ===== AUTH =====
def verify_init_data(init_data: str, token: str = None) -> Optional[dict]:
    token = token or BOT_TOKEN
    if not init_data:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash", None)
        if not received_hash:
            return None
        check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret_key = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
        calc_hash = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc_hash, received_hash):
            return None
        auth_date = int(pairs.get("auth_date", "0"))
        if time.time() - auth_date > 86400 * 7:
            return None
        user_json = pairs.get("user")
        if not user_json:
            return None
        return json.loads(user_json)
    except Exception as e:
        print("verify_init_data error:", e)
        return None


def get_current_user(request: Request) -> dict:
    init_data = request.headers.get("X-Init-Data", "")
    # 1) основной токен
    user = verify_init_data(init_data, BOT_TOKEN)
    # 2) админ-бот
    if not user and ADMIN_BOT_TOKEN:
        user = verify_init_data(init_data, ADMIN_BOT_TOKEN)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid initData")
    return user


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    print("require_admin: user.id =", user.get("id"), "ADMIN_IDS =", ADMIN_IDS)
    if user.get("id") not in ADMIN_IDS:
        raise HTTPException(status_code=403, detail="Admin only")
    return user


# ===== MODELS =====
class BetRequest(BaseModel):
    game: str
    bet: float
    win: bool


class StarsInvoiceReq(BaseModel):
    product_id: str
    stars: int


class BanRequest(BaseModel):
    user_id: int
    reason: str = ""
    banned: bool = True


class RtpRequest(BaseModel):
    game: str
    rtp: float


class ShopItemReq(BaseModel):
    id: str
    name: str
    description: str = ""
    price: float
    category: str = "cosmetic"
    payload: str = "{}"
    enabled: int = 1
    sort_order: int = 0


class QuestReq(BaseModel):
    id: str
    name: str
    description: str = ""
    target: int
    reward: float
    type: str = "bets"
    enabled: int = 1


class SettingReq(BaseModel):
    key: str
    value: str


# ===== HEALTH =====
@app.get("/health")
async def health():
    return {
        "ok": True,
        "admin_exists": os.path.exists(os.path.join(STATIC_DIR, "admin.html")),
        "bot_token_set": bool(BOT_TOKEN),
        "admin_bot_token_set": bool(ADMIN_BOT_TOKEN),
        "admin_ids": sorted(ADMIN_IDS),
    }


# ===== GAME API =====
@app.get("/api/balance")
async def api_balance(user: dict = Depends(get_current_user)):
    uid = user["id"]
    await ensure_user(uid, user.get("username", ""), user.get("first_name", ""))
    row = await get_user(uid)
    if row["is_banned"]:
        raise HTTPException(403, f"Banned: {row['ban_reason'] or 'нарушение правил'}")
    return {"balance": row["balance"], "is_banned": False}


@app.post("/api/bet")
async def api_bet(req: BetRequest, user: dict = Depends(get_current_user)):
    uid = user["id"]
    await ensure_user(uid, user.get("username", ""), user.get("first_name", ""))
    row = await get_user(uid)
    if row["is_banned"]:
        raise HTTPException(403, "Banned")
    if row["balance"] < req.bet:
        raise HTTPException(400, "Insufficient funds")

    rtp = await get_rtp(req.game)
    payout = req.bet * (rtp / 100.0) if req.win else 0.0

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance = balance - ? WHERE tg_id = ?", (req.bet, uid))
        if payout > 0:
            await db.execute("UPDATE users SET balance = balance + ? WHERE tg_id = ?", (payout, uid))
        await db.execute(
            "INSERT INTO game_bets(tg_id, game, bet, win, created_at) VALUES (?, ?, ?, ?, ?)",
            (uid, req.game, req.bet, payout, int(time.time())),
        )
        await db.execute(
            "INSERT INTO transactions(tg_id, type, amount, game, created_at) VALUES (?, 'bet', ?, ?, ?)",
            (uid, -req.bet, req.game, int(time.time())),
        )
        if payout > 0:
            await db.execute(
                "INSERT INTO transactions(tg_id, type, amount, game, created_at) VALUES (?, 'win', ?, ?, ?)",
                (uid, payout, req.game, int(time.time())),
            )
        await db.commit()

    new_row = await get_user(uid)
    return {"balance": new_row["balance"], "win": payout}


# ===== QUESTS =====
@app.get("/api/quests")
async def api_quests(user: dict = Depends(get_current_user)):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM quests WHERE enabled = 1 ORDER BY reward")
        rows = [dict(r) for r in await cur.fetchall()]
    return {"quests": rows}


# ===== SHOP =====
@app.get("/api/shop")
async def shop_list(user: dict = Depends(get_current_user)):
    uid = user["id"]
    await ensure_user(uid, user.get("username", ""), user.get("first_name", ""))
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, name, description, price, category, payload "
            "FROM shop_items WHERE enabled = 1 ORDER BY category, sort_order, price"
        )
        items = [dict(r) for r in await cur.fetchall()]
        cur = await db.execute("SELECT item_id FROM user_items WHERE tg_id = ?", (uid,))
        owned = [r["item_id"] for r in await cur.fetchall()]
        cur = await db.execute(
            "SELECT tier, expires_at FROM vip_subscriptions WHERE tg_id = ? AND expires_at > ?",
            (uid, int(time.time())),
        )
        vips = [dict(r) for r in await cur.fetchall()]
    return {"items": items, "owned": owned, "vip": vips}


@app.post("/api/shop/buy")
async def shop_buy(req: dict, user: dict = Depends(get_current_user)):
    item_id = req.get("item_id")
    if not item_id:
        raise HTTPException(400, "item_id required")
    uid = user["id"]
    await ensure_user(uid, user.get("username", ""), user.get("first_name", ""))
    row = await get_user(uid)
    if row["is_banned"]:
        raise HTTPException(403, "Banned")

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM shop_items WHERE id = ? AND enabled = 1", (item_id,))
        item = await cur.fetchone()
        if not item:
            raise HTTPException(404, "Item not found")

        if item["category"] == "cosmetic":
            cur = await db.execute(
                "SELECT 1 FROM user_items WHERE tg_id = ? AND item_id = ?",
                (uid, item_id),
            )
            if await cur.fetchone():
                raise HTTPException(400, "Already owned")

        if row["balance"] < item["price"]:
            raise HTTPException(400, "Insufficient funds")

        await db.execute(
            "UPDATE users SET balance = balance - ? WHERE tg_id = ?",
            (item["price"], uid),
        )

        payload = {}
        try:
            payload = json.loads(item["payload"]) if item["payload"] else {}
        except Exception:
            pass

        result_msg = f"Куплено: {item['name']}"

        if item["category"] == "cosmetic":
            await db.execute(
                "INSERT OR REPLACE INTO user_items(tg_id, item_id, bought_at) VALUES (?, ?, ?)",
                (uid, item_id, int(time.time())),
            )
        elif item["category"] == "ticket":
            chance = float(payload.get("chance", 0.01))
            prize = float(payload.get("prize", 250))
            if random.random() < chance:
                await db.execute(
                    "UPDATE users SET balance = balance + ? WHERE tg_id = ?",
                    (prize, uid),
                )
                result_msg = f"Джекпот! +{prize:.2f} F"
            else:
                result_msg = "Билет пустой"
        elif item["category"] == "vip":
            tier = payload.get("tier", "silver")
            days = int(payload.get("days", 7))
            expires = int(time.time()) + days * 86400
            await db.execute(
                "INSERT OR REPLACE INTO vip_subscriptions(tg_id, tier, expires_at) VALUES (?, ?, ?)",
                (uid, tier, expires),
            )
            result_msg = f"VIP {tier} активирован на {days} дн."

        await db.execute(
            "INSERT INTO transactions(tg_id, type, amount, meta, created_at) "
            "VALUES (?, 'shop', ?, ?, ?)",
            (uid, -item["price"], item_id, int(time.time())),
        )
        await db.commit()

    new_row = await get_user(uid)
    return {"balance": new_row["balance"], "message": result_msg}


@app.get("/api/profile/items")
async def profile_items(user: dict = Depends(get_current_user)):
    uid = user["id"]
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT si.id, si.name, si.category, si.payload "
            "FROM user_items ui JOIN shop_items si ON ui.item_id = si.id "
            "WHERE ui.tg_id = ?",
            (uid,),
        )
        items = [dict(r) for r in await cur.fetchall()]
        cur = await db.execute(
            "SELECT tier, expires_at FROM vip_subscriptions "
            "WHERE tg_id = ? AND expires_at > ? ORDER BY expires_at DESC",
            (uid, int(time.time())),
        )
        vip = [dict(r) for r in await cur.fetchall()]
    return {"items": items, "vip": vip}


# ===== STARS INVOICE =====
@app.post("/api/stars/invoice")
async def create_stars_invoice(req: StarsInvoiceReq, user: dict = Depends(get_current_user)):
    if req.stars < 1 or req.stars > 10000:
        raise HTTPException(400, "Stars must be 1..10000")

    title = "FORTUNA"
    description = f"Пополнение на {req.stars} Stars"
    payload = f"d:{user['id']}:{req.stars}"

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r = await client.post(
                f"https://api.telegram.org/bot{BOT_TOKEN}/createInvoiceLink",
                json={
                    "title": title,
                    "description": description,
                    "payload": payload,
                    "currency": "XTR",
                    "prices": [{"label": f"{req.stars} Stars", "amount": int(req.stars)}],
                },
            )
        data = r.json()
    except Exception as e:
        print("createInvoiceLink exception:", e)
        raise HTTPException(500, f"HTTP error: {e}")

    print("createInvoiceLink response:", data)

    if not data.get("ok"):
        raise HTTPException(500, f"Telegram API: {data.get('description', data)}")

    return {"invoice_link": data["result"]}


# ===== ADMIN =====
@app.get("/api/admin/stats")
async def admin_stats(user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT COUNT(*) c FROM users")
        users = (await cur.fetchone())["c"]
        cur = await db.execute("SELECT COUNT(*) c FROM users WHERE is_banned = 1")
        banned = (await cur.fetchone())["c"]
        cur = await db.execute("SELECT COALESCE(SUM(bet),0) s FROM game_bets")
        turnover = (await cur.fetchone())["s"]
        cur = await db.execute("SELECT COALESCE(SUM(win),0) s FROM game_bets")
        payouts = (await cur.fetchone())["s"]
        cur = await db.execute("SELECT COALESCE(SUM(amount),0) s FROM transactions WHERE type='deposit'")
        deposits = (await cur.fetchone())["s"]
    edge = (turnover - payouts) / turnover * 100 if turnover > 0 else 0
    return {
        "users": users,
        "banned": banned,
        "turnover": round(turnover, 2),
        "payouts": round(payouts, 2),
        "deposits": round(deposits, 2),
        "house_edge": round(edge, 2),
        "profit": round(turnover - payouts, 2),
    }


@app.get("/api/admin/users")
async def admin_users(user: dict = Depends(require_admin), q: str = "", limit: int = 100, offset: int = 0):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        sql = "SELECT * FROM users"
        params = []
        if q:
            sql += " WHERE username LIKE ? OR first_name LIKE ? OR CAST(tg_id AS TEXT) LIKE ?"
            like = f"%{q}%"
            params += [like, like, like]
        sql += " ORDER BY last_seen DESC LIMIT ? OFFSET ?"
        params += [limit, offset]
        cur = await db.execute(sql, params)
        rows = [dict(r) for r in await cur.fetchall()]
    return {"users": rows}


@app.post("/api/admin/ban")
async def admin_ban(req: BanRequest, user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        if req.banned:
            await db.execute(
                "UPDATE users SET is_banned = 1, ban_reason = ?, banned_at = ? WHERE tg_id = ?",
                (req.reason, int(time.time()), req.user_id),
            )
        else:
            await db.execute(
                "UPDATE users SET is_banned = 0, ban_reason = NULL, banned_at = NULL WHERE tg_id = ?",
                (req.user_id,),
            )
        await db.commit()
    await log_admin(user["id"], "ban" if req.banned else "unban", req.user_id, req.reason)
    return {"ok": True}


@app.get("/api/admin/rtp")
async def admin_get_rtp(user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM game_rtp ORDER BY game")
        rows = [dict(r) for r in await cur.fetchall()]
    return {"rtp": rows}


@app.post("/api/admin/rtp")
async def admin_set_rtp(req: RtpRequest, user: dict = Depends(require_admin)):
    if not (0 <= req.rtp <= 100):
        raise HTTPException(400, "RTP must be 0..100")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO game_rtp(game, rtp, enabled) VALUES (?, ?, 1)
               ON CONFLICT(game) DO UPDATE SET rtp = excluded.rtp""",
            (req.game, req.rtp),
        )
        await db.commit()
    await log_admin(user["id"], "set_rtp", None, f"{req.game}={req.rtp}")
    return {"ok": True}


@app.get("/api/admin/transactions")
async def admin_transactions(user: dict = Depends(require_admin), user_id: Optional[int] = None, limit: int = 100):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if user_id:
            cur = await db.execute(
                "SELECT * FROM transactions WHERE tg_id = ? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit),
            )
        else:
            cur = await db.execute(
                "SELECT * FROM transactions ORDER BY created_at DESC LIMIT ?",
                (limit,),
            )
        rows = [dict(r) for r in await cur.fetchall()]
    return {"transactions": rows}


@app.get("/api/admin/quests")
async def admin_quests(user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM quests ORDER BY id")
        rows = [dict(r) for r in await cur.fetchall()]
    return {"quests": rows}


@app.post("/api/admin/quests")
async def admin_quest_upsert(req: QuestReq, user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO quests(id, name, description, target, reward, type, enabled)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                 name=excluded.name,
                 description=excluded.description,
                 target=excluded.target,
                 reward=excluded.reward,
                 type=excluded.type,
                 enabled=excluded.enabled""",
            (req.id, req.name, req.description, req.target, req.reward, req.type, req.enabled),
        )
        await db.commit()
    await log_admin(user["id"], "quest_upsert", None, req.id)
    return {"ok": True}


@app.post("/api/admin/quests/toggle")
async def admin_quest_toggle(req: dict, user: dict = Depends(require_admin)):
    qid = req.get("id")
    enabled = int(req.get("enabled", 1))
    if not qid:
        raise HTTPException(400, "id required")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE quests SET enabled = ? WHERE id = ?", (enabled, qid))
        await db.commit()
    await log_admin(user["id"], "quest_toggle", None, f"{qid}={enabled}")
    return {"ok": True}


@app.get("/api/admin/shop")
async def admin_shop_list(user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM shop_items ORDER BY category, sort_order, price")
        items = [dict(r) for r in await cur.fetchall()]
    return {"items": items}


@app.post("/api/admin/shop")
async def admin_shop_upsert(req: ShopItemReq, user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO shop_items(id, name, description, price, category, payload, enabled, sort_order)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                 name=excluded.name,
                 description=excluded.description,
                 price=excluded.price,
                 category=excluded.category,
                 payload=excluded.payload,
                 enabled=excluded.enabled,
                 sort_order=excluded.sort_order""",
            (req.id, req.name, req.description, req.price, req.category,
             req.payload, req.enabled, req.sort_order),
        )
        await db.commit()
    await log_admin(user["id"], "shop_upsert", None, req.id)
    return {"ok": True}


@app.post("/api/admin/shop/toggle")
async def admin_shop_toggle(req: dict, user: dict = Depends(require_admin)):
    item_id = req.get("id")
    enabled = int(req.get("enabled", 1))
    if not item_id:
        raise HTTPException(400, "id required")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE shop_items SET enabled = ? WHERE id = ?", (enabled, item_id))
        await db.commit()
    await log_admin(user["id"], "shop_toggle", None, f"{item_id}={enabled}")
    return {"ok": True}


@app.get("/api/admin/logs")
async def admin_logs(user: dict = Depends(require_admin), limit: int = 200):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM admin_logs ORDER BY created_at DESC LIMIT ?", (limit,))
        rows = [dict(r) for r in await cur.fetchall()]
    return {"logs": rows}


@app.post("/api/admin/balance")
async def admin_balance(req: dict, user: dict = Depends(require_admin)):
    user_id = int(req.get("user_id"))
    amount = float(req.get("amount", 0))
    reason = req.get("reason", "admin")
    if amount == 0:
        raise HTTPException(400, "amount != 0")
    await add_balance(user_id, amount, "admin", meta=reason)
    await log_admin(user["id"], "balance", user_id, f"{amount} ({reason})")
    row = await get_user(user_id)
    return {"balance": row["balance"]}


@app.get("/api/admin/settings")
async def admin_settings(user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM settings") if False else None
        rows = {}
    return {"settings": rows}


@app.post("/api/admin/setting")
async def admin_setting(req: SettingReq, user: dict = Depends(require_admin)):
    await log_admin(user["id"], "set_setting", None, f"{req.key}={req.value}")
    return {"ok": True}


# ===== FAVICON =====
@app.get("/favicon.ico")
async def favicon():
    return Response(status_code=204)


# ===== STATIC =====
if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def root():
    path = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(path):
        return FileResponse(path)
    return {"ok": True, "message": "FORTUNA API"}


@app.get("/admin")
async def admin_page():
    path = os.path.join(STATIC_DIR, "admin.html")
    if os.path.exists(path):
        return FileResponse(path)
    raise HTTPException(404, "admin.html not found in static/")


@app.on_event("startup")
async def startup():
    await init_db()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
