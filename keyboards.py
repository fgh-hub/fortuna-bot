from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from shop import STAR_PACKAGES, CRYPTO_PACKAGES


def main_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎰 Слоты", callback_data="play_slots")],
        [InlineKeyboardButton(text="🎡 Колесо", callback_data="play_wheel")],
        [InlineKeyboardButton(text="🎲 Кости", callback_data="play_dice")],
        [InlineKeyboardButton(text="🎁 Бесплатный бокс", callback_data="daily"),
         InlineKeyboardButton(text="👥 Рефералка", callback_data="ref")],
        [InlineKeyboardButton(text="🛒 Магазин ⭐", callback_data="shop_stars"),
         InlineKeyboardButton(text="💎 Крипта", callback_data="shop_crypto")],
        [InlineKeyboardButton(text="🏆 Топ", callback_data="top")],
    ])


def bet_keyboard(game: str):
    bets = [10, 50, 100, 500, 1000]
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"{b}", callback_data=f"bet_{game}_{b}") for b in bets[:3]],
        [InlineKeyboardButton(text=f"{b}", callback_data=f"bet_{game}_{b}") for b in bets[3:]],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu")],
    ])


def back_menu():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu")]
    ])


def stars_shop_kb():
    rows = [[InlineKeyboardButton(
        text=f"{p['label']} — ⭐{p['stars']}", callback_data=f"buy_{k}"
    )] for k, p in STAR_PACKAGES.items()]
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def crypto_shop_kb():
    rows = [[InlineKeyboardButton(
        text=p["label"], callback_data=f"cryptobuy_{k}"
    )] for k, p in CRYPTO_PACKAGES.items()]
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu")])
    return InlineKeyboardMarkup(inline_keyboard=rows)

def bottom_menu(is_admin: bool = False):
    keyboard = [
        [KeyboardButton(text="🎰 В меню")],
    ]
    if is_admin:
        keyboard.append([KeyboardButton(text="🛠 Админка")])
        
    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True,
        is_persistent=True
    )