import os
import aiosqlite
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

DB_PATH = Path("fortuna.db")
STAR_RATE = float(os.getenv("STAR_RATE", "0.25"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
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
    user_id INTEGER NOT NULL,
    type TEXT NOT NULL, -- deposit, bet, win, quest, booster, shop, admin
    amount REAL NOT NULL,
    game TEXT,
    meta TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_tx_created ON transactions(created_at);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS game_rtp (
    game TEXT PRIMARY KEY, -- pvp, slots, plinko, tower, dice, wheel
    rtp REAL NOT NULL DEFAULT 95.0, -- % возврата игроку
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS game_bets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    game TEXT NOT NULL,
    bet REAL NOT NULL,
    win REAL NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bets_game ON game_bets(game, created_at);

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
    user_id INTEGER NOT NULL,
    quest_id TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    claimed INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, quest_id)
);

CREATE TABLE IF NOT EXISTS boosters (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    price REAL NOT NULL,
    duration_h INTEGER NOT NULL,
    effect_type TEXT NOT NULL,
    effect_value REAL NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS user_boosters (
    user_id INTEGER NOT NULL,
    booster_id TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, booster_id)
);

CREATE TABLE IF NOT EXISTS shop_items (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT,
    price REAL NOT NULL,
    category TEXT NOT NULL, -- cosmetic, booster, ticket, vip
    payload TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS user_items (
    user_id INTEGER NOT NULL,
    item_id TEXT NOT NULL,
    bought_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, item_id)
);

CREATE TABLE IF NOT EXISTS vip_subscriptions (
    user_id INTEGER NOT NULL,
    tier TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, tier)
);

CREATE TABLE IF NOT EXISTS admin_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    target_id INTEGER,
    meta TEXT,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_admin_logs_created ON admin_logs(created_at);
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

DEFAULT_BOOSTERS = [
    ("mult10", "Кэф +5%", "Увеличивает выигрыш на 5%", 8.0, 12, "mult", 0.05),
    ("bet5", "Ставка -3%", "Ставка списывается на 3% меньше", 9.0, 12, "bet_discount", 0.03),
    ("lucky", "Удача +3%", "Повышает шанс победы на 3%", 15.0, 12, "win_chance", 0.03),
    ("vip", "VIP", "Все бонусы +15%", 40.0, 24, "mult", 0.15),
    ("premium", "Премиум", "+20% на 24ч + значок", 5.0, 24, "mult", 0.20),
]

DEFAULT_SHOP_ITEMS = [
    ("avatar_neon", "Аватар: Неон", "Светящийся голубой аватар", 25.0, "cosmetic", '{"color":"#00d2ff"}', 0),
    ("avatar_gold", "Аватар: Золото", "Премиальный золотой аватар", 100.0, "cosmetic", '{"color":"#ffd166"}', 0),
    ("avatar_purple", "Аватар: Индиго", "Мистический фиолетовый аватар", 75.0, "cosmetic", '{"color":"#7b5cff"}', 0),
    ("frame_gold", "Рамка профиля: Золото", "Золотая рамка вокруг аватара", 50.0, "cosmetic", '{"frame":"gold"}', 0),
    ("frame_cyan", "Рамка профиля: Циан", "Неоновая голубая рамка", 40.0, "cosmetic", '{"frame":"cyan"}', 0),
    ("badge_highroller", "Значок: Хайроллер", "Для тех, кто не мелочится", 250.0, "cosmetic", '{"badge":"highroller"}', 0),
    ("badge_lucky", "Значок: Счастливчик", "Говорят, приносит удачу", 150.0, "cosmetic", '{"badge":"lucky"}', 0),
    ("ticket_1", "Лотерейный билет", "Шанс 1% на 250 F", 5.0, "ticket", '{"chance":0.01,"prize":250}', 0),
    ("ticket_5", "Набор билетов (5 шт)", "5 билетов — шанс 5%", 22.5, "ticket", '{"chance":0.05,"prize":250,"count":5}', 0),
    ("vip_silver", "VIP Silver (7 дней)", "+2% к выигрышу, зелёный ник", 25.0, "vip", '{"tier":"silver","days":7,"bonus":0.02}', 0),
    ("vip_gold", "VIP Gold (7 дней)", "+5%, золотой ник, приоритет в дуэли", 100.0, "vip", '{"tier":"gold","days":7,"bonus":0.05}', 0),
    ("vip_diamond", "VIP Diamond (7 дней)", "+10%, анимированный ник", 500.0, "vip", '{"tier":"diamond","days":7,"bonus":0.10}', 0),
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
        for b in DEFAULT_BOOSTERS:
            await db.execute(
                "INSERT OR IGNORE INTO boosters(id, name, description, price, duration_h, effect_type, effect_value) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                b,
            )
        for item in DEFAULT_SHOP_ITEMS:
            await db.execute(
                "INSERT OR IGNORE INTO shop_items(id, name, description, price, category, payload, sort_order) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                item,
            )
        await db.commit()


async def get_setting(key: str, default: str = "") -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        cur = await db.execute("SELECT value FROM settings WHERE key = ?", (key,))
        row = await cur.fetchone()
        return row[0] if row else default


async def set_setting(key: str, value: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await db.commit()


async def log_admin(admin_id: int, action: str, target_id: int = None, meta: str = None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO admin_logs(admin_id, action, target_id, meta, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (admin_id, action, target_id, meta, int(__import__("time").time())),
        )
        await db.commit()
