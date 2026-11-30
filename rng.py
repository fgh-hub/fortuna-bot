import secrets
import random
from db import get_setting

# ---------- СЛОТЫ ----------
SLOT_WEIGHTS = {"🍒": 40, "🍋": 30, "🔔": 15, "💎": 10, "7️⃣": 4, "🃏": 1}
WILD = "🃏"

# Базовые выплаты (при RTP 92%)
BASE_SLOT_PAYOUTS = {
    ("🍒", "🍒", "🍒"): 5,
    ("🍋", "🍋", "🍋"): 8,
    ("🔔", "🔔", "🔔"): 15,
    ("💎", "💎", "💎"): 40,
    ("7️⃣", "7️⃣", "7️⃣"): 100,
    ("🃏", "🃏", "🃏"): 200,
}

def _weighted_choice(weights: dict) -> str:
    total = sum(weights.values())
    r = secrets.randbelow(total)
    acc = 0
    for sym, w in weights.items():
        acc += w
        if r < acc:
            return sym
    return list(weights)[-1]

def spin_slots() -> list[str]:
    return [_weighted_choice(SLOT_WEIGHTS) for _ in range(3)]

async def calc_slots_win(reels: list[str], bet: int) -> int:
    # Получаем текущий RTP из БД
    current_rtp = await get_setting("rtp_slots", 92.0)
    # Считаем коэффициент (если RTP 100, коэф 1.0; если 90, коэф 0.97...)
    # Чем выше RTP, тем больше платим.
    multiplier = current_rtp / 92.0 

    line = tuple(reels)
    win = 0
    if line in BASE_SLOT_PAYOUTS:
        win = bet * BASE_SLOT_PAYOUTS[line]
    else:
        non_wild = [s for s in line if s != WILD]
        if len(non_wild) == 2 and len(set(non_wild)) == 1:
            sym = non_wild[0]
            base = BASE_SLOT_PAYOUTS.get((sym, sym, sym), 0)
            win = bet * (base // 2)
            
    return int(win * multiplier)


# ---------- КОЛЕСО ----------
WHEEL_SEGMENTS = [
    (0, 20), (0.5, 18), (1, 15), (1.5, 12), (2, 10),
    (3, 8), (5, 5), (10, 2), (50, 0.5), (100, 0.1),
]

async def spin_wheel(bet: int) -> tuple[float, int]:
    current_rtp = await get_setting("rtp_wheel", 90.0)
    multiplier = current_rtp / 90.0

    total = sum(w for _, w in WHEEL_SEGMENTS) * 1000
    r = secrets.randbelow(int(total))
    acc = 0
    for mult, w in WHEEL_SEGMENTS:
        acc += int(w * 1000)
        if r < acc:
            return mult, int(bet * mult * multiplier)
    return 0, 0


# ---------- КОСТИ ----------
async def roll_dice(bet: int, choice: str) -> tuple[int, int]:
    current_rtp = await get_setting("rtp_dice", 95.0)
    # Для костей базовый шанс 50/50 (выплата x2), но мы можем добавить бонусный множитель
    multiplier = current_rtp / 95.0

    roll = secrets.randbelow(100) + 1
    if choice == "over" and roll > 50:
        return roll, int(bet * 2 * multiplier)
    if choice == "under" and roll < 50:
        return roll, int(bet * 2 * multiplier)
    return roll, 0



async def spin_plinko(bet: int) -> tuple[int, int]:
    current_rtp = await get_setting("rtp_plinko", 95.0)
    multiplier = current_rtp / 95.0

    position = secrets.randbelow(9)
    multipliers = [10, 3, 1.5, 0.5, 0.2, 0.5, 1.5, 3, 10]
    mult = multipliers[position]

    return position, int(bet * mult * multiplier)
