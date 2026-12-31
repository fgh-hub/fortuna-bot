import os
import time
import aiosqlite
from pathlib import Path

DB_PATH = Path(os.getenv("DB_PATH", "fortuna.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    balance REAL NOT NULL DEFAULT 0,
    is_banned INTEGER NOT NULL DEFAULT 0,
    ban_reason TEXT,
    banned_at INTEGER,
    created_at INTEGER NOT NULL,
    last_seen INTEGER
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    amount REAL NOT NULL,
    game TEXT,
    meta TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(tg_id);

CREATE TABLE IF NOT EXISTS game_rtp (
    game TEXT PRIMARY KEY,
    rtp REAL NOT NULL DEFAULT 95.0,
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS game_bets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    game TEXT NOT NULL,
    bet REAL NOT NULL,
    win REAL NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS quests (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    target INTEGER NOT NULL,
    reward REAL NOT NULL,
    type TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS user_quests (
    tg_id INTEGER NOT NULL,
    quest_id TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    claimed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (tg_id, quest_id)
);

CREATE TABLE IF NOT EXISTS shop_items (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    price REAL NOT NULL,
    category TEXT NOT NULL,
    payload TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS user_items (
    tg_id INTEGER NOT NULL,
    item_id TEXT NOT NULL,
    bought_at INTEGER NOT NULL,
    PRIMARY KEY (tg_id, item_id)
);

CREATE TABLE IF NOT EXISTS vip_subscriptions (
    tg_id INTEGER NOT NULL,
    tier TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (tg_id, tier)
);

CREATE TABLE IF NOT EXISTS admin_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    target_id INTEGER,
    meta TEXT,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS referrals (
    referrer_id INTEGER NOT NULL,
    referred_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    active INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (referrer_id, referred_id)
);
"""

DEFAULT_RTP = {
    "pvp": 85.5,
    "slots": 76.0,
    "plinko": 81.0,
    "tower": 90.0,
    "dice": 88.8,
    "wheel": 72.0,
}

DEFAULT_QUESTS = [
    ("bet10", "Сделай 10 ставок", "Любая игра", 10, 5.0, "bets"),
    ("bet50", "Сделай 50 ставок", "Любая игра", 50, 20.0, "bets"),
    ("turnover1000", "Оборот 1000 F", "Сумма всех ставок", 1000, 15.0, "turnover"),
    ("ref1", "Пригласи друга", "1 реферал", 1, 20.0, "refs"),
    ("win3", "Выиграй 3 раза", "Любая игра", 3, 10.0, "wins"),
]

DEFAULT_SHOP_ITEMS = [
    ("avatar_neon", "Аватар: Неон", "Светящийся аватар", 25.0, "cosmetic", '{"color":"#00d2ff"}', 0),
    ("avatar_gold", "Аватар: Золото", "Премиальный золотой аватар", 100.0, "cosmetic", '{"color":"#ffd166"}', 0),
    ("frame_gold", "Рамка: Золото", "Золотая рамка вокруг аватара", 50.0, "cosmetic", '{"frame":"gold"}', 0),
    ("badge_highroller", "Значок: Хайроллер", "Для тех, кто не мелочится", 250.0, "cosmetic", '{"badge":"highroller"}', 0),
    ("ticket_1", "Лотерейный билет", "Шанс 1% на 250 F", 5.0, "ticket", '{"chance":0.01,"prize":250}', 0),
    ("vip_silver", "VIP Silver (7 дней)", "+2% к выигрышу", 25.0, "vip", '{"tier":"silver","days":7,"bonus":0.02}', 0),
    ("vip_gold", "VIP Gold (7 дней)", "+5%, золотой ник", 100.0, "vip", '{"tier":"gold","days":7,"bonus":0.05}', 0),
]


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        for game, rtp in DEFAULT_RTP.items():
            await db.execute(
                "INSERT OR IGNORE INTO game_rtp(game, rtp, enabled) VALUES (?, ?, 1)",
                (game, rtp),
            )
        for q in DEFAULT_QUESTS:
            await db.execute(
                "INSERT OR IGNORE INTO quests(id, name, description, target, reward, type) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                q,
            )
        for item in DEFAULT_SHOP_ITEMS:
            await db.execute(
                "INSERT OR IGNORE INTO shop_items(id, name, description, price, category, payload, sort_order) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                item,
            )
        await db.commit()


async def ensure_user(tg_id: int, username: str = "", first_name: str = ""):
    now = int(time.time())
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """INSERT INTO users(tg_id, username, first_name, created_at, last_seen)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(tg_id) DO UPDATE SET
                 username=excluded.username,
                 first_name=excluded.first_name,
                 last_seen=excluded.last_seen""",
            (tg_id, username or "", first_name or "", now, now),
        )
        await db.commit()


async def get_user(tg_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute("SELECT * FROM users WHERE tg_id = ?", (tg_id,))
        row = await cur.fetchone()
        return dict(row) if row else None


async def add_balance(tg_id: int, amount: float, tx_type: str, game: str = None, meta: str = None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE users SET balance = balance + ? WHERE tg_id = ?",
            (amount, tg_id),
        )
        await db.execute(
            "INSERT INTO transactions(tg_id, type, amount, game, meta, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (tg_id, tx_type, amount, game, meta, int(time.time())),
        )
        await db.commit()


async def get_rtp(game: str) -> float:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT rtp FROM game_rtp WHERE game = ?", (game,))
        row = await cur.fetchone()
        return row[0] if row else 90.0


async def log_admin(admin_id: int, action: str, target_id: int = None, meta: str = None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO admin_logs(admin_id, action, target_id, meta, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (admin_id, action, target_id, meta, int(time.time())),
        )
        await db.commit()
