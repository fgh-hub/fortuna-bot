import aiosqlite
import random
from datetime import datetime, timedelta, date

DB_PATH = "casino.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    username TEXT,
    balance INTEGER NOT NULL DEFAULT 0,
    ref_by INTEGER,
    ref_earned INTEGER NOT NULL DEFAULT 0,
    last_bonus TEXT,
    last_box TEXT,
    is_banned INTEGER NOT NULL DEFAULT 0,
    completed_tasks TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    game TEXT NOT NULL,
    amount INTEGER NOT NULL,
    win INTEGER NOT NULL,
    result TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    amount INTEGER NOT NULL,
    meta TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_gifts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    gift_name TEXT NOT NULL,
    collection TEXT,
    nft_number INTEGER,
    sell_price INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS processed_invoices (
    invoice_id INTEGER PRIMARY KEY,
    tg_id INTEGER NOT NULL,
    chips INTEGER NOT NULL,
    asset TEXT,
    amount TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bets_user ON bets(tg_id);
CREATE INDEX IF NOT EXISTS idx_bets_date ON bets(created_at);
"""



async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        await db.commit()
    await init_settings()


# ---------- пользователи ----------
async def get_user(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,)) as cur:
            return await cur.fetchone()


async def create_user(tg_id: int, username: str | None, ref_by: int | None, start_balance: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO users (tg_id, username, balance, ref_by, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (tg_id, username, start_balance, ref_by, datetime.utcnow().isoformat()),
        )
        await db.execute(
            "INSERT INTO transactions (tg_id, type, amount, created_at) VALUES (?, 'start', ?, ?)",
            (tg_id, start_balance, datetime.utcnow().isoformat()),
        )
        await db.commit()


async def get_balance(tg_id: int) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT balance FROM users WHERE tg_id = ?", (tg_id,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


async def change_balance(tg_id: int, delta: int, tx_type: str, meta: str = "") -> int | None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("BEGIN IMMEDIATE")
        
        async with db.execute("SELECT balance FROM users WHERE tg_id = ?", (tg_id,)) as cur:
            row = await cur.fetchone()
            
        if row is None:
            await db.rollback()
            return None
            
        new_balance = row[0] + delta
        if new_balance < 0:
            await db.rollback()
            return None
            
        # 1. Обновляем баланс
        await db.execute("UPDATE users SET balance = ? WHERE tg_id = ?", (new_balance, tg_id))
        
        # 2. Записываем транзакцию (историю)
        await db.execute(
            "INSERT INTO transactions (tg_id, type, amount, meta, created_at) VALUES (?, ?, ?, ?, ?)",
            (tg_id, tx_type, delta, meta, datetime.utcnow().isoformat()),
        )
        
        # 3. СОХРАНЯЕМ ИЗМЕНЕНИЯ (Самая важная строка!)
        await db.commit()
        
        return new_balance



async def log_bet(tg_id: int, game: str, amount: int, win: int, result: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO bets (tg_id, game, amount, win, result, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (tg_id, game, amount, win, result, datetime.utcnow().isoformat()),
        )
        await db.commit()


# ---------- бонусы / рефералы ----------
async def claim_daily_box(tg_id: int, rewards_config: list) -> tuple[bool, int]:
    today = date.today().isoformat()
    
    # ЖЕСТКАЯ ПРОВЕРКА: выводим в консоль всё, что происходит
    print(f"=== ЗАПУСК БОКСА: Пользователь {tg_id}, дата {today} ===")
    
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT last_box FROM users WHERE tg_id = ?", (tg_id,)) as cur:
            row = await cur.fetchone()
            
        if row and row[0] == today:
            print("=== ОТКАЗ: Бокс уже открывался сегодня ===")
            return False, 0
            
        await db.execute("UPDATE users SET last_box = ? WHERE tg_id = ?", (today, tg_id))
        await db.commit()
        print("=== УСПЕХ: Дата записана в базу! ===")
    
    import random
    prizes = [r[0] for r in rewards_config]
    weights = [r[1] for r in rewards_config]
    
    won_chips = random.choices(prizes, weights=weights, k=1)[0]
    print(f"=== ВЫПАЛО: {won_chips} фишек ===")
    
    # Начисляем на баланс
    new_bal = await change_balance(tg_id, won_chips, "daily_box")
    
    print(f"=== НОВЫЙ БАЛАНС В БАЗЕ: {new_bal} ===")
    
    return True, won_chips



async def register_referral(new_user_id: int, ref_by: int, bonus: int) -> bool:
    if new_user_id == ref_by:
        return False
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM users WHERE ref_by = ?", (ref_by,)) as cur:
            ref_count = (await cur.fetchone())[0]

        if ref_count >= 3:
            return False

        await db.execute("UPDATE users SET ref_earned = ref_earned + ? WHERE tg_id = ?", (bonus, ref_by))
        await db.commit()

    await change_balance(ref_by, bonus, "ref_bonus", meta=str(new_user_id))
    return True
    


async def top_players(limit: int = 10):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT username, tg_id, balance FROM users ORDER BY balance DESC LIMIT ?", (limit,)
        ) as cur:
            return await cur.fetchall()


# ---------- идемпотентность платежей ----------
async def mark_invoice_processed(invoice_id: int, tg_id: int, chips: int,
                                 asset: str = "", amount: str = "") -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        try:
            await db.execute(
                "INSERT INTO processed_invoices (invoice_id, tg_id, chips, asset, amount, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (invoice_id, tg_id, chips, asset, amount, datetime.utcnow().isoformat()),
            )
            await db.commit()
            return True
        except aiosqlite.IntegrityError:
            return False


# ---------- админ-статистика ----------
async def admin_stats():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        day_ago = (datetime.utcnow() - timedelta(hours=24)).isoformat()

        async with db.execute("SELECT COUNT(*) c FROM users") as c:
            total_users = (await c.fetchone())["c"]

        async with db.execute(
            "SELECT COUNT(DISTINCT tg_id) c FROM bets WHERE created_at > ?", (day_ago,)
        ) as c:
            active_24h = (await c.fetchone())["c"]

        async with db.execute(
            "SELECT COUNT(*) c FROM users WHERE created_at > ?", (day_ago,)
        ) as c:
            new_24h = (await c.fetchone())["c"]

        async with db.execute(
            "SELECT COUNT(*) c, COALESCE(SUM(amount),0) t, COALESCE(SUM(win),0) w FROM bets"
        ) as c:
            row = await c.fetchone()
            total_bets = row["c"]
            turnover = row["t"]
            paid_out = row["w"]

        rtp = (paid_out / turnover * 100) if turnover else 0

        async with db.execute(
            "SELECT COUNT(*) c, COALESCE(SUM(amount),0) s FROM transactions WHERE type='stars_purchase'"
        ) as c:
            row = await c.fetchone()
            stars_count, stars_sum = row["c"], row["s"]

        async with db.execute(
            "SELECT COUNT(*) c, COALESCE(SUM(chips),0) s FROM processed_invoices"
        ) as c:
            row = await c.fetchone()
            crypto_count, crypto_chips = row["c"], row["s"]

        return {
            "total_users": total_users, "active_24h": active_24h, "new_24h": new_24h,
            "total_bets": total_bets, "turnover": turnover, "paid_out": paid_out, "rtp": rtp,
            "stars_count": stars_count, "stars_sum": stars_sum,
            "crypto_count": crypto_count, "crypto_chips": crypto_chips,
        }


async def rtp_by_game():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT game, COUNT(*) bets, COALESCE(SUM(amount),0) turnover, "
            "COALESCE(SUM(win),0) win FROM bets GROUP BY game ORDER BY turnover DESC"
        ) as cur:
            return await cur.fetchall()


async def top_wins(limit: int = 5):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT tg_id, game, win FROM bets WHERE win > 0 ORDER BY win DESC LIMIT ?", (limit,)
        ) as cur:
            return await cur.fetchall()


async def get_bet_history(tg_id: int, limit: int = 15):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT game, amount, win, created_at FROM bets WHERE tg_id = ? "
            "ORDER BY id DESC LIMIT ?", (tg_id, limit)
        ) as cur:
            return await cur.fetchall()


async def ban_user(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET is_banned = 1 WHERE tg_id = ?", (tg_id,))
        await db.commit()


async def unban_user(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE users SET is_banned = 0 WHERE tg_id = ?", (tg_id,))
        await db.commit()


# ---------- рассылка ----------
async def all_user_ids():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT tg_id FROM users WHERE is_banned = 0") as cur:
            return [r[0] for r in await cur.fetchall()]


async def active_user_ids(hours: int = 24):
    since = (datetime.utcnow() - timedelta(hours=hours)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT DISTINCT tg_id FROM bets WHERE created_at > ?", (since,)
        ) as cur:
            return [r[0] for r in await cur.fetchall()]


async def dormant_user_ids(days: int = 7):
    since = (datetime.utcnow() - timedelta(days=days)).isoformat()
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT tg_id FROM users WHERE is_banned = 0 AND tg_id NOT IN "
            "(SELECT DISTINCT tg_id FROM bets WHERE created_at > ?)", (since,)
        ) as cur:
            return [r[0] for r in await cur.fetchall()]

async def get_setting(key: str, default: float) -> float:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else default

async def set_setting(key: str, value: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value)
        )
        await db.commit()

# Функция для инициализации дефолтных настроек при первом запуске
async def init_settings():
    defaults = {
        "rtp_slots": 92.0, # Базовый RTP для слотов (влияет на выплаты)
        "rtp_wheel": 90.0, # Базовый RTP для колеса
        "rtp_dice": 95.0, # Базовый RTP для костей
    }
    for k, v in defaults.items():
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
            await db.commit()

async def get_setting(key: str, default: float) -> float:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else default

async def set_setting(key: str, value: float):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value)
        )
        await db.commit()

async def init_settings():
    defaults = {
        "rtp_slots": 92.0,
        "rtp_wheel":90.0,
        "rtp_dice":95.0,
        "rtp_plinko": 95.0,
    }
    for k, v in defaults.items():
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
            await db.commit()

async def get_top_players(limit: int = 10):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute(
            "SELECT username, tg_id, balance FROM users ORDER BY balance DESC LIMIT ?",
            (limit,)
        ) as cur:
            return await cur.fetchall()

async def get_user_tasks(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute("SELECT completed_tasks FROM users WHERE tg_id = ?", (tg_id,)) as cur:
            row = await cur.fetchone()
            completed = row["completed_tasks"].split(",") if row and row["completed_tasks"] else[]

        async with db.execute("SELECT COUNT(*) c FROM bets WHERE tg_id = ?", (tg_id,)) as cur:
            bets_count = (await cur.fetchone())["c"]

        return completed, bets_count

async def claim_task_reward(tg_id: int, task_id: str, reward: int) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT completed_tasks FROM users WHERE tg_id = ?", (tg_id,)) as cur:
            row = await cur.fetchone()
            completed = row[0].split(",") if row and row[0] else []

        if task_id in completed:
            return False

        completed.append(task_id)
        new_completed_str = ",".join(filter(None, completed))

        await db.execute("UPDATE users SET completed_tasks = ? WHERE tg_id = ?", (new_completed_str, tg_id))
        await db.commit()

    await change_balance(tg_id, reward, f"task_{task_id}")
    return True

async def get_user_stats(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute("SELECT username, balance, created_at, ref_earned FROM users WHERE tg_id = ?", (tg_id,)) as cur:
            user = await cur.fetchone()
            if not user: return None

        async with db.execute(
            "SELECT COUNT(*) as total_bets, COALESCE(SUM(amount), 0) as total_wagered, COALESCE(SUM(win), 0) as total_won FROM bets WHERE tg_id = ?",
            (tg_id,)
        ) as cur:
            stats = await cur.fetchone()

        return {
            "username": user["username"] or f"Игрок_{tg_id % 1000}",
            "balance": user["balance"],
            "created_at": user["created_at"][:10],
            "ref_earned": user["ref_earned"],
            "total_bets": stats["total_bets"],
            "total_wagered": stats["total_wagered"],
            "total_won": stats["total_won"]
        }

async def add_user_gift(tg_id: int, gift_name: str, sell_price: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INCERT INTO user_gifts (tg_id, gift_name, sell_price, created_at) VALUES (?, ?, ?, ?)",
            (tg_id, gift_name, sell_price, datetime.utcnow().isoformat())
        )
        await db.commit()

async def get_user_gifts(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM user_gifts WHERE tg_id = ? ORDER BY id DESC", (tg_id)) as cur:
            return await cur.fetchall()

async def delete_user_gift(gift_id: int, tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("DELETE FROM user_gifts WHERE id = ? AND tg_id = ?", (gift_id, tg_id))
        await db.commit()

async def add_user_gift(tg_id: int, gift_name: str, collection: str, nft_number: int, sell_price: int, image_name: str = ""):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO user_gifts (tg_id, gift_name, collection, nft_number, sell_price, image_name, created_at)"
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (tg_id, gift_name, collection, nft_number, sell_price, image_name, datetime.utcnow().isoformat())
        )
        await db.commit()