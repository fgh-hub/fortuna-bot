import asyncio
from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery, Message,
    InlineKeyboardMarkup, InlineKeyboardButton,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from db import get_setting, set_setting
from config import ADMIN_IDS, DAILY_BONUS, MIN_BET, MAX_BET
from db import (
    get_user, get_balance, change_balance,
    admin_stats, rtp_by_game, top_wins, get_bet_history,
    ban_user, unban_user, all_user_ids, active_user_ids, dormant_user_ids,
)

router = Router()


def is_admin(tg_id: int) -> bool:
    return tg_id in ADMIN_IDS


class AdminStates(StatesGroup):
    waiting_user_id = State()
    waiting_amount = State()
    waiting_broadcast = State()
    waiting_broadcast_confirm = State()
    waiting_rtp_value = State()


def admin_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Статистика", callback_data="adm_stats")],
        [InlineKeyboardButton(text="👤 Пользователи", callback_data="adm_users")],
        [InlineKeyboardButton(text="🎰 Игры / RTP", callback_data="adm_games")],
        [InlineKeyboardButton(text="📢 Рассылка", callback_data="adm_broadcast")],
        [InlineKeyboardButton(text="⚙️ Настройки RTP", callback_data="adm_rtp")],
    ])


def back_admin():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ В админку", callback_data="adm_menu")]
    ])


def users_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔍 Найти по ID", callback_data="adm_find")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="adm_menu")],
    ])


def user_card_kb(tg_id: int, banned: bool):
    rows = [
        [InlineKeyboardButton(text="➕ Начислить", callback_data=f"adm_add_{tg_id}"),
         InlineKeyboardButton(text="➖ Списать", callback_data=f"adm_sub_{tg_id}")],
        [InlineKeyboardButton(text="📜 История ставок", callback_data=f"adm_bets_{tg_id}")],
    ]
    if banned:
        rows.append([InlineKeyboardButton(text="✅ Разбанить", callback_data=f"adm_unban_{tg_id}")])
    else:
        rows.append([InlineKeyboardButton(text="🚫 Забанить", callback_data=f"adm_ban_{tg_id}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="adm_users")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def broadcast_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Всем", callback_data="adm_bc_all")],
        [InlineKeyboardButton(text="🔥 Активным (24ч)", callback_data="adm_bc_active")],
        [InlineKeyboardButton(text="😴 Спящим (7д+)", callback_data="adm_bc_dormant")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="adm_menu")],
    ])


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🛠 Админ-панель", reply_markup=admin_menu())


@router.callback_query(F.data == "adm_menu")
async def back_to_admin(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        await call.answer("Нет доступа", show_alert=True)
        return
    await call.message.edit_text("🛠 Админ-панель", reply_markup=admin_menu())


@router.callback_query(F.data == "adm_stats")
async def stats(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    s = await admin_stats()
    text = (
        "📊 <b>Статистика</b>\n\n"
        f"👥 Всего: <b>{s['total_users']}</b>\n"
        f"🔥 Активных 24ч: <b>{s['active_24h']}</b>\n"
        f"🆕 Новых 24ч: <b>{s['new_24h']}</b>\n\n"
        f"🎰 Ставок: <b>{s['total_bets']}</b>\n"
        f"💵 Оборот: <b>{s['turnover']:,}</b>\n"
        f"🏆 Выплачено: <b>{s['paid_out']:,}</b>\n"
        f"📈 Факт. RTP: <b>{s['rtp']:.2f}%</b>\n"
        f"🏦 House edge: <b>{100 - s['rtp']:.2f}%</b>\n\n"
        f"⭐ Stars: <b>{s['stars_count']}</b> на <b>{s['stars_sum']}</b> ⭐\n"
        f"💎 Крипта: <b>{s['crypto_count']}</b> на <b>{s['crypto_chips']}</b> фишек"
    )
    await call.message.edit_text(text, reply_markup=back_admin(), parse_mode="HTML")


@router.callback_query(F.data == "adm_games")
async def games_rtp(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    rows = await rtp_by_game()
    lines = ["🎰 <b>RTP по играм</b>\n"]
    for r in rows:
        rtp = (r["win"] / r["turnover"] * 100) if r["turnover"] else 0
        lines.append(
            f"\n<b>{r['game']}</b>\n"
            f" ставок: {r['bets']:,}\n"
            f" оборот: {r['turnover']:,}\n"
            f" выплачено: {r['win']:,}\n"
            f" RTP: <b>{rtp:.2f}%</b>"
        )
    top = await top_wins(5)
    if top:
        lines.append("\n\n🏆 <b>Топ выигрышей</b>")
        for t in top:
            lines.append(f"\n{t['tg_id']} — +{t['win']:,} ({t['game']})")
    await call.message.edit_text("\n".join(lines), reply_markup=back_admin(), parse_mode="HTML")


@router.callback_query(F.data == "adm_users")
async def users(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    await call.message.edit_text("👤 Управление пользователями", reply_markup=users_menu())


@router.callback_query(F.data == "adm_find")
async def find_user(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return
    await state.set_state(AdminStates.waiting_user_id)
    await call.message.edit_text("Введи Telegram ID пользователя:", reply_markup=back_admin())


@router.message(AdminStates.waiting_user_id)
async def show_user(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    if not message.text.isdigit():
        await message.answer("ID должен быть числом.")
        return
    tg_id = int(message.text)
    user = await get_user(tg_id)
    if not user:
        await message.answer("Пользователь не найден.", reply_markup=users_menu())
        await state.clear()
        return

    bal = await get_balance(tg_id)
    text = (
        f"👤 <b>{user['username'] or 'без username'}</b>\n"
        f"ID: <code>{tg_id}</code>\n"
        f"💰 Баланс: <b>{bal}</b>\n"
        f"🎁 Бонус: {user['last_bonus'] or 'не получал'}\n"
        f"📅 Регистрация: {user['created_at'][:10]}\n"
        f"🚫 Бан: {'да' if user['is_banned'] else 'нет'}"
    )
    await message.answer(text, reply_markup=user_card_kb(tg_id, bool(user["is_banned"])),
                         parse_mode="HTML")
    await state.clear()


@router.callback_query(F.data.startswith("adm_add_"))
async def add_balance_start(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return
    tg_id = int(call.data.replace("adm_add_", ""))
    await state.update_data(target=tg_id, op="add")
    await state.set_state(AdminStates.waiting_amount)
    await call.message.edit_text(f"Сколько начислить пользователю {tg_id}?", reply_markup=back_admin())


@router.callback_query(F.data.startswith("adm_sub_"))
async def sub_balance_start(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return
    tg_id = int(call.data.replace("adm_sub_", ""))
    await state.update_data(target=tg_id, op="sub")
    await state.set_state(AdminStates.waiting_amount)
    await call.message.edit_text(f"Сколько списать у пользователя {tg_id}?", reply_markup=back_admin())


@router.message(AdminStates.waiting_amount)
async def apply_amount(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    if not message.text.lstrip("-").isdigit():
        await message.answer("Введи число.")
        return
    amount = int(message.text)
    data = await state.get_data()
    tg_id, op = data["target"], data["op"]
    delta = amount if op == "add" else -amount

    new_bal = await change_balance(tg_id, delta, f"admin_{op}")
    if new_bal is None:
        await message.answer("Недостаточно средств у пользователя.", reply_markup=back_admin())
    else:
        await message.answer(f"✅ {tg_id}: {delta:+d}, баланс {new_bal}", reply_markup=back_admin())
    await state.clear()


@router.callback_query(F.data.startswith("adm_ban_"))
async def ban(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    tg_id = int(call.data.replace("adm_ban_", ""))
    await ban_user(tg_id)
    await call.message.edit_text(f"🚫 {tg_id} забанен.", reply_markup=back_admin())


@router.callback_query(F.data.startswith("adm_unban_"))
async def unban(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    tg_id = int(call.data.replace("adm_unban_", ""))
    await unban_user(tg_id)
    await call.message.edit_text(f"✅ {tg_id} разбанен.", reply_markup=back_admin())


@router.callback_query(F.data.startswith("adm_bets_"))
async def bets_history(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    tg_id = int(call.data.replace("adm_bets_", ""))
    bets = await get_bet_history(tg_id, 15)
    if not bets:
        await call.message.edit_text("Ставок нет.", reply_markup=back_admin())
        return
    lines = [f"📜 <b>История {tg_id}</b>"]
    for b in bets:
        lines.append(f"\n{b['created_at'][:16]} | {b['game']} | ставка {b['amount']} | выигрыш {b['win']}")
    await call.message.edit_text("\n".join(lines), reply_markup=back_admin(), parse_mode="HTML")


# ---------- рассылка ----------
@router.callback_query(F.data == "adm_broadcast")
async def broadcast(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    await call.message.edit_text("📢 Кому рассылать?", reply_markup=broadcast_menu())


@router.callback_query(F.data.startswith("adm_bc_"))
async def broadcast_segment(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id):
        return
    seg = call.data.replace("adm_bc_", "")
    if seg == "go":
        return
    await state.update_data(segment=seg)
    await state.set_state(AdminStates.waiting_broadcast)
    await call.message.edit_text("Отправь текст рассылки (HTML). /cancel — отмена.",
                                 reply_markup=back_admin())


@router.message(AdminStates.waiting_broadcast)
async def broadcast_preview(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    if message.text == "/cancel":
        await state.clear()
        await message.answer("Отменено.", reply_markup=admin_menu())
        return

    data = await state.get_data()
    seg = data["segment"]
    await state.update_data(text=message.html_text)
    await state.set_state(AdminStates.waiting_broadcast_confirm)

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Отправить", callback_data="adm_bc_go")],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="adm_menu")],
    ])
    await message.answer(f"Предпросмотр ({seg}):\n\n{message.html_text}\n\nОтправить?",
                         reply_markup=kb, parse_mode="HTML")


@router.callback_query(F.data == "adm_bc_go")
async def broadcast_go(call: CallbackQuery, state: FSMContext, bot):
    if not is_admin(call.from_user.id):
        return
    data = await state.get_data()
    seg, text = data["segment"], data["text"]

    if seg == "all":
        ids = await all_user_ids()
    elif seg == "active":
        ids = await active_user_ids(24)
    else:
        ids = await dormant_user_ids(7)

    await call.message.edit_text(f"📤 Рассылка {len(ids)} юзерам...")
    sent, failed = 0, 0
    for i, uid in enumerate(ids, 1):
        try:
            await bot.send_message(uid, text, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
        if i % 25 == 0:
            await asyncio.sleep(1)

    await call.message.answer(f"✅ Готово.\nОтправлено: {sent}\nОшибок: {failed}",
                              reply_markup=admin_menu())
    await state.clear()


@router.callback_query(F.data == "adm_settings")
async def settings(call: CallbackQuery):
    if not is_admin(call.from_user.id):
        return
    text = (
        "⚙️ <b>Текущие настройки</b>\n\n"
        f"Мин. ставка: {MIN_BET}\n"
        f"Макс. ставка: {MAX_BET}\n"
        f"Дневной бонус: {DAILY_BONUS}\n\n"
        "Менять — через .env и рестарт."
    )
    await call.message.edit_text(text, reply_markup=back_admin(), parse_mode="HTML")


def rtp_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎰 Слоты", callback_data="adm_setrtp_rtp_slots")],
        [InlineKeyboardButton(text="🎡 Колесо", callback_data="adm_setrtp_rtp_wheel")],
        [InlineKeyboardButton(text="🎲 Кости", callback_data="adm_setrtp_rtp_dice")],
        [InlineKeyboardButton(text="🟡 Plinko", callback_data="adm_setrtp_rtp_plinko")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="adm_menu")],
    ])

@router.callback_query(F.data == "adm_rtp")
async def manage_rtp(call: CallbackQuery):
    if not is_admin(call.from_user.id): return
    
    s_rtp = await get_setting("rtp_slots", 92.0)
    w_rtp = await get_setting("rtp_wheel", 90.0)
    d_rtp = await get_setting("rtp_dice", 95.0)
    p_rtp = await get_setting("rtp_plinko", 95.0)
    
    text = (
        "🎛 <b>Управление RTP</b>\n\n"
        f"🎰 Слоты: <b>{s_rtp}%</b>\n"
        f"🎡 Колесо: <b>{w_rtp}%</b>\n"
        f"🎲 Кости: <b>{d_rtp}%</b>\n"
        f"🟡 Plinko: <b>{p_rtp}%</b>\n\n"
        "Выбери игру для изменения:"
    )
    await call.message.edit_text(text, reply_markup=rtp_menu(), parse_mode="HTML")

@router.callback_query(F.data.startswith("adm_setrtp_"))
async def ask_rtp_value(call: CallbackQuery, state: FSMContext):
    if not is_admin(call.from_user.id): return
    setting_key = call.data.replace("adm_setrtp_", "")
    
    await state.update_data(setting_key=setting_key)
    await state.set_state(AdminStates.waiting_rtp_value)
    
    await call.message.edit_text(
        f"Введи новое значение RTP для <code>{setting_key}</code> (от 50 до 99).\n"
        "Например: <code>85.5</code>",
        reply_markup=back_admin(),
        parse_mode="HTML"
    )

@router.message(AdminStates.waiting_rtp_value)
async def save_rtp_value(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id): return
    
    try:
        val = float(message.text.replace(",", "."))
        if not (50 <= val <= 99):
            await message.answer("Ошибка: RTP должен быть от 50 до 99.")
            return
    except ValueError:
        await message.answer("Ошибка: введи число (например, 90.5).")
        return

    data = await state.get_data()
    key = data["setting_key"]
    
    await set_setting(key, val)
    await state.clear()
    
    await message.answer(
        f"✅ RTP для <b>{key}</b> изменен на <b>{val}%</b>.\n"
        "Изменения вступят в силу при следующей игре.",
        reply_markup=admin_menu(),
        parse_mode="HTML"
    )

from aiogram import F

@router.message(F.text == "🛠 Админка")
async def btn_admin(message: Message):
    if not is_admin(message.from_user.id):
        return
    await message.answer("🛠 Админ-панель", reply_markup=admin_menu())
