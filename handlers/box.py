from config import SPONSOR_CHANNEL_ID, SPONSOR_CHANNEL_URL, BOX_REWARDS
from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.exceptions import TelegramBadRequest

from config import SPONSOR_CHANNEL_ID, SPONSOR_CHANNEL_URL, BOX_REWARD
from db import claim_daily_box, get_balance
from keyboards import back_menu
# ... (функция check_subscription остается без изменений) ...

router = Router()

@router.callback_query(F.data == "daily_box")
async def open_box(call: CallbackQuery):
    is_subscribed = await check_subscription(call.bot, call.from_user.id)
    
    if not is_subscribed:
        # ... (код с кнопкой подписки остается без изменений) ...
        return

    # Пытаемся выдать награду (передаем конфиг призов)
    success, won_amount = await claim_daily_box(call.from_user.id, BOX_REWARDS)
    bal = await get_balance(call.from_user.id)
    
    if success:
        # Красиво оформляем победный текст
        if won_amount >= 5000:
            text = (
                f"🔥🔥🔥 <b>ДЖЕКПОТ!</b> 🔥🔥🔥\n\n"
                f"Из бокса выпал супер-приз: <b>+{won_amount} фишек</b>!\n\n"
                f"Твой баланс: <b>{bal}</b>"
            )
        else:
            text = (
                f"🎁 <b>Бокс открыт!</b>\n\n"
                f"Тебе выпало: <b>+{won_amount} фишек</b>\n\n"
                f"Твой баланс: <b>{bal}</b>"
            )
    else:
        text = f"⏳ <b>Ты уже открывал бокс сегодня!</b>\n\nВозвращайся завтра.\nТвой баланс: <b>{bal}</b>"

    await call.message.edit_text(text, reply_markup=back_menu(), parse_mode="HTML")

async def check_subscription(bot, user_id: int) -> bool:
    """Проверяет, подписан ли пользователь на канал"""
    try:
        member = await bot.get_chat_member(chat_id=SPONSOR_CHANNEL_ID, user_id=user_id)
        # Если статус участник, админ или создатель — значит подписан
        if member.status in ["member", "administrator", "creator"]:
            return True
    except TelegramBadRequest as e:
        print(f"Ошибка проверки подписки: {e}")
    return False

@router.callback_query(F.data == "daily_box")
async def open_box(call: CallbackQuery):
    # 1. Проверяем подписку
    is_subscribed = await check_subscription(call.bot, call.from_user.id)
    
    if not is_subscribed:
        # Если не подписан, даем кнопку перейти на канал
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📢 Подписаться на канал", url=SPONSOR_CHANNEL_URL)],
            [InlineKeyboardButton(text="✅ Я подписался, проверить", callback_data="daily_box")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu")]
        ])
        await call.message.edit_text(
            "🎁 <b>Бесплатный бокс</b>\n\n"
            "Чтобы открыть бокс и получить фишки, подпишись на наш спонсорский канал!\n\n"
            "👇 Нажми на кнопку, подпишись, а потом вернись и нажми «Я подписался».",
            reply_markup=kb,
            parse_mode="HTML"
        )
        return

    # 2. Если подписан, пытаемся выдать награду
    success = await claim_daily_box(call.from_user.id, BOX_REWARD)
    bal = await get_balance(call.from_user.id)
    
    if success:
        text = f"🎉 <b>Бокс открыт!</b>\n\nТы получил: <b>+{BOX_REWARD} фишек</b>\n\nТвой баланс: <b>{bal}</b>"
    else:
        text = f"⏳ <b>Ты уже открывал бокс сегодня!</b>\n\nВозвращайся завтра.\nТвой баланс: <b>{bal}</b>"

    await call.message.edit_text(text, reply_markup=back_menu(), parse_mode="HTML")

