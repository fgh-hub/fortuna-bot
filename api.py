import os
import json
import time
import hmac
import hashlib
import random
from typing import Optional
from urllib.parse import unquote

import aiosqlite
from dotenv import load_dotenv
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from database import DB_PATH, STAR_RATE, init_db, get_setting, set_setting, log_admin

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}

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


# ====== AUTH (Telegram initData) ======
def verify_init_data(init_data: str) -> Optional[dict]:
    if not init_data:
        return None
    try:
        pairs = [p.split("=", 1) for p in init_data.split("&")]
        data = {k: v for k, v in pairs}
        received_hash = data.pop("hash", None)
        if not received_hash:
            return None
        check_string = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc_hash = hmac.new(secret_key, check_string.encode(), hashlib.sha256).hexdigest()
        if calc_hash != received_hash:
            return None
        auth_date = int(data.get("auth_date", "0"))
        if time.time() - auth_date > 86400:
            return None
        user_json = data.get("user")
        if not user_json:
            return None
        return json.loads(unquote(user_json))
    except Exception:
        return None


def get_current_user(request: Request) -> dict:
    init_data = request.headers.get("X-Init-Data", "")
    user = verify_init_data(init_data)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid initData")
    return user


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user.get("id") not in ADMIN_IDS:
        raise HTTPException(status_code=403, detail="Admin only")
    return user


# ====== MODELS ======
class BetRequest(BaseModel):
    game: str
    bet: float
    win: bool


class DepositRequest(BaseModel):
    stars: int


class BanRequest(BaseModel):
    user_id: int
    reason: str = ""
    banned: bool = True


class RtpRequest(BaseModel):
    game: str
    rtp: float


class SettingRequest(BaseModel):
    key: str
    value: str


class ShopItemReq(BaseModel):
    id: str
    name: str
    description: str = ""
    price: float
    category: str = "cosmetic"
    payload: str = "{}"
    enabled: int = 1
    sort_order: int = 0


# ====== DB HELPERS ======
async def ensure_user(user: dict):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO users(user_id, username, first_name, created_at, last_seen)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET
                 username=excluded.username,
                 first_name=excluded.first_name,
                 last_seen=excluded.last_seen""",
            (
                user["id"],
                user.get("username", ""),
                user.get("first_name", ""),
                int(time.time()),
                int(time.time()),
            ),
        )
        await db.commit()


async def get_user_row(user_id: int) -> Optional[dict]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def add_balance(user_id: int, amount: float, tx_type: str, game: str = None, meta: str = None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = balance + ? WHERE user_id = ?",
            (amount, user_id),
        )
        await db.execute(
            "INSERT INTO transactions(user_id, type, amount, game, meta, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, tx_type, amount, game, meta, int(time.time())),
        )
        await db.commit()


async def get_rtp(game: str) -> float:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT rtp FROM game_rtp WHERE game = ?", (game,))
        row = await cur.fetchone()
        return row[0] if row else 90.0


# ====== HEALTH ======
@app.get("/health")
async def health():
    return {"ok": True, "admin_exists": os.path.exists(os.path.join(STATIC_DIR, "admin.html"))}


# ====== GAME API ======
@app.get("/api/balance")
async def api_balance(user: dict = Depends(get_current_user)):
    await ensure_user(user)
    row = await get_user_row(user["id"])
    if row["is_banned"]:
        raise HTTPException(status_code=403, detail=f"Banned: {row['ban_reason'] or 'нарушение правил'}")
    return {"balance": row["balance"], "is_banned": False}


@app.post("/api/bet")
async def api_bet(req: BetRequest, user: dict = Depends(get_current_user)):
    await ensure_user(user)
    row = await get_user_row(user["id"])
    if row["is_banned"]:
        raise HTTPException(status_code=403, detail="Banned")
    if row["balance"] < req.bet:
        raise HTTPException(status_code=400, detail="Insufficient funds")

    rtp = await get_rtp(req.game)
    payout = req.bet * (rtp / 100.0) if req.win else 0.0

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET balance = balance - ? WHERE user_id = ?", (req.bet, user["id"]))
        if payout > 0:
            await db.execute("UPDATE users SET balance = balance + ? WHERE user_id = ?", (payout, user["id"]))
        await db.execute(
            "INSERT INTO game_bets(user_id, game, bet, win, created_at) VALUES (?, ?, ?, ?, ?)",
            (user["id"], req.game, req.bet, payout, int(time.time())),
        )
        await db.execute(
            "INSERT INTO transactions(user_id, type, amount, game, created_at) VALUES (?, 'bet', ?, ?, ?)",
            (user["id"], -req.bet, req.game, int(time.time())),
        )
        if payout > 0:
            await db.execute(
                "INSERT INTO transactions(user_id, type, amount, game, created_at) VALUES (?, 'win', ?, ?, ?)",
                (user["id"], payout, req.game, int(time.time())),
            )
        await db.commit()

    new_row = await get_user_row(user["id"])
    return {"balance": new_row["balance"], "win": payout}


@app.post("/api/deposit")
async def api_deposit(req: DepositRequest, user: dict = Depends(get_current_user)):
    await ensure_user(user)
    amount = round(req.stars * STAR_RATE, 2)
    await add_balance(user["id"], amount, "deposit", meta=f"stars={req.stars}")
    row = await get_user_row(user["id"])
    return {"balance": row["balance"], "amount": amount}


# ====== SHOP API ======
@app.get("/api/shop")
async def shop_list(user: dict = Depends(get_current_user)):
    await ensure_user(user)
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, name, description, price, category, payload "
            "FROM shop_items WHERE enabled = 1 ORDER BY category, sort_order, price"
        )
        items = [dict(r) for r in await cur.fetchall()]
        cur = await db.execute("SELECT item_id FROM user_items WHERE user_id = ?", (user["id"],))
        owned = [r["item_id"] for r in await cur.fetchall()]
        cur = await db.execute(
            "SELECT tier, expires_at FROM vip_subscriptions WHERE user_id = ? AND expires_at > ?",
            (user["id"], int(time.time())),
        )
        vips = [dict(r) for r in await cur.fetchall()]
    return {"items": items, "owned": owned, "vip": vips}


@app.post("/api/shop/buy")
async def shop_buy(req: dict, user: dict = Depends(get_current_user)):
    item_id = req.get("item_id")
    if not item_id:
        raise HTTPException(400, "item_id required")
    await ensure_user(user)
    row = await get_user_row(user["id"])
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
                "SELECT 1 FROM user_items WHERE user_id = ? AND item_id = ?",
                (user["id"], item_id),
            )
            if await cur.fetchone():
                raise HTTPException(400, "Already owned")

        if row["balance"] < item["price"]:
            raise HTTPException(400, "Insufficient funds")

        await db.execute(
            "UPDATE users SET balance = balance - ? WHERE user_id = ?",
            (item["price"], user["id"]),
        )

        payload = {}
        try:
            payload = json.loads(item["payload"]) if item["payload"] else {}
        except Exception:
            pass

        if item["category"] == "cosmetic":
            await db.execute(
                "INSERT OR REPLACE INTO user_items(user_id, item_id, bought_at) VALUES (?, ?, ?)",
                (user["id"], item_id, int(time.time())),
            )
            result_msg = f"Куплено: {item['name']}"

        elif item["category"] == "ticket":
            chance = float(payload.get("chance", 0.01))
            prize = float(payload.get("prize", 250))
            if random.random() < chance:
                await db.execute(
                    "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                    (prize, user["id"]),
                )
                await db.execute(
                    "INSERT INTO transactions(user_id, type, amount, meta, created_at) "
                    "VALUES (?, 'ticket_win', ?, ?, ?)",
                    (user["id"], prize, item_id, int(time.time())),
                )
                result_msg = f"🎉 Джекпот! +{prize:.2f} F"
            else:
                result_msg = "Билет пустой"

        elif item["category"] == "vip":
            tier = payload.get("tier", "silver")
            days = int(payload.get("days", 7))
            expires = int(time.time()) + days * 86400
            await db.execute(
                "INSERT OR REPLACE INTO vip_subscriptions(user_id, tier, expires_at) VALUES (?, ?, ?)",
                (user["id"], tier, expires),
            )
            result_msg = f"VIP {tier} активирован на {days} дн."
        else:
            result_msg = f"Куплено: {item['name']}"

        await db.execute(
            "INSERT INTO transactions(user_id, type, amount, meta, created_at) "
            "VALUES (?, 'shop', ?, ?, ?)",
            (user["id"], -item["price"], item_id, int(time.time())),
        )
        await db.commit()

    new_row = await get_user_row(user["id"])
    return {"balance": new_row["balance"], "message": result_msg}


@app.get("/api/profile/items")
async def profile_items(user: dict = Depends(get_current_user)):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT si.id, si.name, si.category, si.payload "
            "FROM user_items ui JOIN shop_items si ON ui.item_id = si.id "
            "WHERE ui.user_id = ?",
            (user["id"],),
        )
        items = [dict(r) for r in await cur.fetchall()]
        cur = await db.execute(
            "SELECT tier, expires_at FROM vip_subscriptions "
            "WHERE user_id = ? AND expires_at > ? ORDER BY expires_at DESC",
            (user["id"], int(time.time())),
        )
        vip = [dict(r) for r in await cur.fetchall()]
    return {"items": items, "vip": vip}


# ====== ADMIN API ======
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
async def admin_users(
    user: dict = Depends(require_admin),
    q: str = "",
    limit: int = 100,
    offset: int = 0,
):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        sql = "SELECT * FROM users"
        params = []
        if q:
            sql += " WHERE username LIKE ? OR first_name LIKE ? OR CAST(user_id AS TEXT) LIKE ?"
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
                "UPDATE users SET is_banned = 1, ban_reason = ?, banned_at = ? WHERE user_id = ?",
                (req.reason, int(time.time()), req.user_id),
            )
        else:
            await db.execute(
                "UPDATE users SET is_banned = 0, ban_reason = NULL, banned_at = NULL WHERE user_id = ?",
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
        # UPSERT — если игры ещё нет в таблице, она создастся
        await db.execute(
            """INSERT INTO game_rtp(game, rtp, enabled)
               VALUES (?, ?, 1)
               ON CONFLICT(game) DO UPDATE SET rtp = excluded.rtp""",
            (req.game, req.rtp),
        )
        await db.commit()
    await log_admin(user["id"], "set_rtp", None, f"{req.game}={req.rtp}")
    return {"ok": True, "game": req.game, "rtp": req.rtp}



@app.post("/api/admin/rtp")
async def admin_set_rtp(req: RtpRequest, user: dict = Depends(require_admin)):
    if not (0 <= req.rtp <= 100):
        raise HTTPException(400, "RTP must be 0..100")
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE game_rtp SET rtp = ? WHERE game = ?", (req.rtp, req.game))
        await db.commit()
    await log_admin(user["id"], "set_rtp", None, f"{req.game}={req.rtp}")
    return {"ok": True}


@app.get("/api/admin/transactions")
async def admin_transactions(
    user: dict = Depends(require_admin),
    user_id: Optional[int] = None,
    limit: int = 100,
):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if user_id:
            cur = await db.execute(
                "SELECT * FROM transactions WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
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
        cur = await db.execute("SELECT * FROM quests")
        rows = [dict(r) for r in await cur.fetchall()]
    return {"quests": rows}


@app.get("/api/admin/settings")
async def admin_settings(user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM settings")
        rows = {r["key"]: r["value"] for r in await cur.fetchall()}
    return {"settings": rows}


@app.post("/api/admin/setting")
async def admin_setting(req: SettingRequest, user: dict = Depends(require_admin)):
    await set_setting(req.key, req.value)
    await log_admin(user["id"], "set_setting", None, f"{req.key}={req.value}")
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
    row = await get_user_row(user_id)
    return {"balance": row["balance"]}


# ====== STATIC / PAGES ======
if os.path.isdir(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def root():
    path = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(path):
        return FileResponse(path)
    return {"ok": True, "message": "FORTUNA API"}


class QuestReq(BaseModel):
    id: str
    name: str
    description: str = ""
    target: int
    reward: float
    type: str = "bets"
    enabled: int = 1


@app.get("/api/quests")
async def api_quests(user: dict = Depends(get_current_user)):
    """Публичный список активных квестов для фронта."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM quests WHERE enabled = 1 ORDER BY reward")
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


@app.get("/api/admin/quests")
async def admin_quests(user: dict = Depends(require_admin)):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM quests ORDER BY id")
        rows = [dict(r) for r in await cur.fetchall()]
    return {"quests": rows}



@app.get("/admin")
async def admin_page():
    path = os.path.join(STATIC_DIR, "admin.html")
    if os.path.exists(path):
        return FileResponse(path)
    raise HTTPException(status_code=404, detail="admin.html not found in static/")


@app.on_event("startup")
async def startup():
    await init_db()


import httpx
from pydantic import BaseModel

class StarsInvoiceReq(BaseModel):
    product_id: str
    stars: int


@app.post("/api/stars/invoice")
async def create_stars_invoice(req: StarsInvoiceReq, user: dict = Depends(get_current_user)):
    if req.stars < 1 or req.stars > 100000:
        raise HTTPException(400, "Invalid stars amount")

    title = "FORTUNA — пополнение"
    description = f"{req.stars} Stars → {round(req.stars * STAR_RATE, 2)} F"
    payload = f"deposit:{user['id']}:{req.stars}"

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
    if not data.get("ok"):
        raise HTTPException(500, f"Telegram API: {data.get('description', 'unknown error')}")
    return {"invoice_link": data["result"]}



if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
