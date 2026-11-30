from aiogram import Router, F
from aiogram.types import CallbackQuery

from config import MIN_BET, MAX_BET
from db import get_balance, change_balance, log_bet, get_user
from keyboards import bet_keyboard, main_menu
from rng import spin_slots, calc_slots_win, spin_wheel, roll_dice

router = Router()

GAMES = {"slots": "🎰 Слоты", "wheel": "🎡 Колесо", "dice": "🎲 Кости"}


@router.callback_query(F.data.startswith("play_"))
async def choose_bet(call: CallbackQuery):
    game = call.data.replace("play_", "")
    if game not in GAMES:
        await call.answer("Неизвестная игра")
        return
    user = await get_user(call.from_user.id)
    if user and user["is_banned"]:
        await call.answer("🚫 Ты забанен.", show_alert=True)
        return
    bal = await get_balance(call.from_user.id)
    await call.message.edit_text(
        f"{GAMES[game]}\nБаланс: {bal}\n\nВыбери ставку ({MIN_BET}–{MAX_BET}):",
        reply_markup=bet_keyboard(game),
    )


@router.callback_query(F.data.startswith("bet_"))
async def play(call: CallbackQuery):
    _, game, amount_str = call.data.split("_")
    bet = int(amount_str)

    user = await get_user(call.from_user.id)
    if user and user["is_banned"]:
        await call.answer("🚫 Ты забанен.", show_alert=True)
        return
    if not (MIN_BET <= bet <= MAX_BET):
        await call.answer(f"Ставка от {MIN_BET} до {MAX_BET}", show_alert=True)
        return

    new_bal = await change_balance(call.from_user.id, -bet, "bet", meta=game)
    if new_bal is None:
        await call.answer("Недостаточно фишек!", show_alert=True)
        return

    if game == "slots":
        reels = spin_slots()
        win = await calc_slots_win(reels, bet)
        result = "".join(reels)
        text = f"🎰 {' | '.join(reels)}\n"
    elif game == "wheel":
        mult, win = await spin_wheel(bet)
        result = f"x{mult}"
        text = f"🎡 Колесо: x{mult}\n"
    elif game == "dice":
        roll, win = await roll_dice(bet, "over")
        result = str(roll)
        text = f"🎲 Выпало: {roll}\n"
    else:
        await call.answer("Неизвестная игра")
        return

    if win > 0:
        await change_balance(call.from_user.id, win, "win", meta=game)
        text += f"💰 Выигрыш: +{win} фишек\n"
    else:
        text += "😔 Увы, без выигрыша.\n"

    await log_bet(call.from_user.id, game, bet, win, result)
    bal = await get_balance(call.from_user.id)
    text += f"\nБаланс: {bal} фишек"
    await call.message.edit_text(text, reply_markup=main_menu())
