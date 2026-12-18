CREATE TABLE IF NOT EXISTS users (
    tg_id INTEGER PRIMARY KEY,
    username TEXT,
    balance REAL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_spin TIMESTAMP,
    wheel_subscribed INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS owned_packs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    pack_id TEXT NOT NULL,
    bought_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (tg_id) REFERENCES users(tg_id),
    UNIQUE(tg_id, pack_id)
);

CREATE TABLE IF NOT EXISTS owned_stickers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    sticker_id TEXT NOT NULL,
    pack_id TEXT NOT NULL,
    is_neon INTEGER DEFAULT 0,
    color TEXT,
    obtained_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (tg_id) REFERENCES users(tg_id)
);

CREATE TABLE IF NOT EXISTS card_stickers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_id INTEGER NOT NULL,
    sticker_id TEXT NOT NULL,
    pack_id TEXT NOT NULL,
    is_neon INTEGER DEFAULT 0,
    color TEXT,
    x REAL DEFAULT 50,
    y REAL DEFAULT 50,
    rot REAL DEFAULT 0,
    side TEXT DEFAULT 'front',
    FOREIGN KEY (tg_id) REFERENCES users(tg_id)
);

CREATE TABLE IF NOT EXISTS stats (
    tg_id INTEGER PRIMARY KEY,
    total_bets INTEGER DEFAULT 0,
    total_wagered REAL DEFAULT 0,
    total_won REAL DEFAULT 0,
    FOREIGN KEY (tg_id) REFERENCES users(tg_id)
);