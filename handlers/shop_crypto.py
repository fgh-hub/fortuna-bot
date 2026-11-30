import asyncio
from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from shop import CRYPTO_PACKAGES
from cryptopay import create_invoice, get_invoice
from db import change_balance, get_balance, mark_invoice_processed
from keyboards import crypto_shop_kb, back_menu

router = Router()

CRYPTO_PACKAGES = {
    "ton_1": {"asset": "TON", "amount":"1", "chips": 1000, "label": "1 TON -> 1000 фишек"},
    "ton_3": {"asset": "TON", "amount": "3", "chips": 3200, "label": "3 TON -> 3200 фишек"},
    "usdt_10": {"asset": "USDT", "amount": "10", "chips": 10000, "label": "10 USDT -> 10000 фишек"},
}



@router.callback_query(F.data == "shop_crypto")
async def open_crypto(call: CallbackQuery):
    await call.message.edit_text(
        "💎 Пополнение фишек криптой (CryptoBot):\n"
        "Выбери пакет. После оплаты фишки начислятся автоматически.",
        reply_markup=crypto_shop_kb(),
    )


@router.callback_query(F.data.startswith("cryptobuy_"))
async def buy_crypto(call: CallbackQuery):
    key = call.data.replace("cryptobuy_", "")
    pack = CRYPTO_PACKAGES.get(key)
    if not pack:
        await call.answer("Пакет не найден", show_alert=True)
        return

    payload = f"{key}:{call.from_user.id}"
    inv = await create_invoice(pack["asset"], pack["amount"], pack["label"], payload)

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Оплатить", url=inv["bot_invoice_url"])],
        [InlineKeyboardButton(text="🔄 Я оплатил", callback_data=f"cryptocheck_{inv['invoice_id']}")],
    ])
    await call.message.edit_text(
        f"Счёт создан:\n{pack['label']}\n\n"
        f"1. Оплати по кнопке\n2. Нажми «Я оплатил»\n\nСчёт действует 1 час.",
        reply_markup=kb,
    )


@router.callback_query(F.data.startswith("cryptocheck_"))
async def check_crypto(call: CallbackQuery):
    invoice_id = int(call.data.replace("cryptocheck_", ""))
    inv = await get_invoice(invoice_id)

    if inv.get("status") != "paid":
        await call.answer("Оплата ещё не поступила. Подожди и попробуй снова.", show_alert=True)
        return

    payload = inv.get("payload", "")
    if ":" not in payload:
        await call.answer("Некорректный счёт.", show_alert=True)
        return
    key, uid_str = payload.split(":", 1)
    if int(uid_str) != call.from_user.id:
        await call.answer("Этот счёт принадлежит другому пользователю.", show_alert=True)
        return

    pack = CRYPTO_PACKAGES.get(key)
    if not pack:
        await call.answer("Пакет не найден.", show_alert=True)
        return

    # защита от двойного начисления
    is_new = await mark_invoice_processed(invoice_id, call.from_user.id, pack["chips"],
                                           pack["asset"], pack["amount"])
    if not is_new:
        await call.answer("Этот счёт уже был зачислен.", show_alert=True)
        return

    await change_balance(call.from_user.id, pack["chips"], "crypto_purchase",
                         meta=f"{pack['asset']}:{pack['amount']}")
    bal = await get_balance(call.from_user.id)
    await call.message.edit_text(
        f"✅ Оплата подтверждена!\n+{pack['chips']} фишек\nБаланс: {bal}",
        reply_markup=back_menu(),
    )
