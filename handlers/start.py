from aiogram import Router
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, CallbackQuery

from config import START_BALANCE, REF_BONUS
from db import get_user, create_user, get_balance, register_referral, top_players
from keyboards import main_menu, bottom_menu

router = Router()


from config import ADMIN_IDS
from keyboards import main_menu, bottom_menu # <-- добавили bottom_menu

from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
# ... (остальные импорты)

@router.message(CommandStart())
async def cmd_start(message: Message):
    args = message.text.split(maxsplit=1)
    ref_by = None
    if len(args) > 1 and args[1].isdigit():
        ref_by = int(args[1])

    is_admin = message.from_user.id in ADMIN_IDS
    user = await get_user(message.from_user.id)
    
    if user is None:
        await create_user(message.from_user.id, message.from_user.username, ref_by, START_BALANCE)
        if ref_by:
           success = await register_referral(message.from_user.id, ref_by, REF_BONUS)
           if success:
            try:
                   await message.bot.send_message(ref_by, f"По твоей ссылке зашел новый игрок! Тебе начислено {REF_BONUS} фишек.")
            except:
                pass
            else:
                print(f"Пользователь {ref_by} достиг лимита рефералов (3) или пытался пригласить себя.")
            
        text = (
            f"👋 <b>Привет, {message.from_user.first_name}!</b>\n\n"
            f"Добро пожаловать в <b>FORTUNA</b> — твое виртуальное казино прямо в Telegram! 🎰\n\n"
            f"🎁 Тебе начислен стартовый бонус: <b>{START_BALANCE} фишек</b>.\n"
            f"Используй их с умом, чтобы сорвать куш!\n\n"
            f"👇 Нажми на кнопку ниже, чтобы открыть игру."
        )
    else:
        bal = await get_balance(message.from_user.id)
        text = (
            f"👋 <b>С возвращением, {message.from_user.first_name}!</b>\n\n"
            f"💰 Твой текущий баланс: <b>{bal} фишек</b>\n\n"
            f"Готов испытать удачу снова?"
        )

    # --- СОЗДАЕМ КНОПКУ ДЛЯ ОТКРЫТИЯ САЙТА ---
    # Вставь сюда ту самую ссылку из Cloudflare, которую ты указывал в BotFather
    WEBAPP_URL = " https://fabric-holes-cds-currencies.trycloudflare.com" 
    
    webapp_kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎰 Открыть Fortuna", web_app=WebAppInfo(url=WEBAPP_URL))]
    ])

    # Отправляем сообщение с инлайн-кнопкой
    await message.answer(text, reply_markup=webapp_kb, parse_mode="HTML")
    
    # А это отправляет нижнее текстовое меню (если оно тебе нужно)
    await message.answer("Выбирай раздел:", reply_markup=bottom_menu(is_admin=is_admin))




