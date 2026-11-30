import secrets

SLOT_WEIGHTS = {"🍒": 40, "🍋": 30, "🔔": 15, "💎": 10, "7️⃣": 4, "🃏": 1}
SLOT_PAYOUTS = {
    ("🍒", "🍒", "🍒"): 5, ("🍋", "🍋", "🍋"): 8, ("🔔", "🔔", "🔔"): 15,
    ("💎", "💎", "💎"): 40, ("7️⃣", "7️⃣", "7️⃣"): 100, ("🃏", "🃏", "🃏"): 200,
}
WILD = "🃏"
WHEEL = [(0,20),(0.5,18),(1,15),(1.5,12),(2,10),(3,8),(5,5),(10,2),(50,0.5),(100,0.1)]


def weighted(weights: dict) -> str:
    r = secrets.randbelow(sum(weights.values()))
    acc = 0
    for k, w in weights.items():
        acc += w
        if r < acc:
            return k
    return list(weights)[-1]


def slots_round(bet: int) -> int:
    reels = [weighted(SLOT_WEIGHTS) for _ in range(3)]
    line = tuple(reels)
    if line in SLOT_PAYOUTS:
        return bet * SLOT_PAYOUTS[line]
    non_wild = [s for s in line if s != WILD]
    if len(non_wild) == 2 and len(set(non_wild)) == 1:
        return bet * (SLOT_PAYOUTS.get((non_wild[0],)*3, 0) // 2)
    return 0


def wheel_round(bet: int) -> int:
    r = secrets.randbelow(int(sum(w for _, w in WHEEL) * 1000))
    acc = 0
    for mult, w in WHEEL:
        acc += int(w * 1000)
        if r < acc:
            return int(bet * mult)
    return 0


def dice_round(bet: int) -> int:
    roll = secrets.randbelow(100) + 1
    return bet * 2 if roll > 50 else 0


def simulate(name, fn, rounds=1_000_000, bet=100):
    turnover = paid = wins = biggest = 0
    for _ in range(rounds):
        turnover += bet
        w = fn(bet)
        paid += w
        if w > 0:
            wins += 1
            biggest = max(biggest, w)
    rtp = paid / turnover * 100
    print(f"\n=== {name} ===")
    print(f"Раундов: {rounds:,}")
    print(f"Оборот: {turnover:,}")
    print(f"Выплачено: {paid:,}")
    print(f"RTP: {rtp:.2f}%")
    print(f"House edge: {100-rtp:.2f}%")
    print(f"Hit rate: {wins/rounds*100:.2f}%")
    print(f"Макс. выигрыш: {biggest:,}")


if __name__ == "__main__":
    print("Симуляция RTP (1 млн раундов, ставка 100)")
    simulate("Слоты", slots_round)
    simulate("Колесо", wheel_round)
    simulate("Кости", dice_round)
    print("\n⚠️ Целевые RTP: слоты ~92%, колесо ~90%, кости ~95%.")
    print("Расхождение >2% — подгони веса/выплаты в rng.py.")
