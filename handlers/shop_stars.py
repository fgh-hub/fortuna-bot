from aiogram import Router, F
from aiogram.types import CallbackQuery, Message, LabeledPrice, PreCheckoutQuery

from shop import STAR_PACKAGES
from db import change_balance, get_balance
from keyboards import stars_shop_kb, back_menu

router = Router()


@router.callback_query(F.data == "shop_stars")
async def open_shop(call: CallbackQuery):
    bal = await get_balance(call.from_user.id)
    await call.message.edit_text(
        f"🛒 Магазин фишек\nБаланс: {bal}\n\nОплата в ⭐ Telegram Stars:",
        reply_markup=stars_shop_kb(),
    )


@router.callback_query(F.data.startswith("buy_"))
async def buy_pack(call: CallbackQuery):
    key = call.data.replace("buy_", "")
    pack = STAR_PACKAGES.get(key)
    if not pack:
        await call.answer("Пакет не найден", show_alert=True)
        return

    await call.message.answer_invoice(
        title=f"Покупка: {pack['label']}",
        description=f"Начисление {pack['chips']} виртуальных фишек",
        payload=f"{key}:{call.from_user.id}", # Формат: pack_1000:123456
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=pack["label"], amount=pack["stars"])],
    )
    await call.answer()


@router.pre_checkout_query()
async def pre_checkout(q: PreCheckoutQuery):
    # Обязательно нужно подтверждать платеж, иначе Telegram его отклонит
    await q.answer(ok=True)


@router.message(F.successful_payment)
async def on_paid(message: Message):
    payload = message.successful_payment.invoice_payload
    
    chips_to_add = 0
    meta_info = ""

    try:
        if payload.startswith("custom:"):
            # Обработка кастомной суммы из Mini App (custom:5000:12345)
            parts = payload.split(":")
            if len(parts) == 3:
                chips_to_add = int(parts[1])
                meta_info = f"stars_custom={message.successful_payment.total_amount}"
            else:
                await message.answer("⚠️ Ошибка формата данных (custom).")
                return
                
        elif ":" in payload:
            # Обработка старых пакетов из бота (pack_1000:12345)
            key, _uid = payload.split(":")
            pack = STAR_PACKAGES.get(key)
            if pack:
                chips_to_add = pack["chips"]
                meta_info = f"stars_pack={pack['stars']}"
            else:
                await message.answer("⚠️ Пакет не найден.")
                return
        else:
            await message.answer("⚠️ Неизвестный формат платежа.")
            return

        # Начисляем фишки
        if chips_to_add > 0:
            await change_balance(message.from_user.id, chips_to_add, "stars_purchase", meta=meta_info)
            bal = await get_balance(message.from_user.id)
            
            await message.answer(
                f"✅ <b>Оплата успешно получена!</b>\n\n"
                f"Тебе начислено: <b>+{chips_to_add} фишек</b> 🪙\n"
                f"Твой баланс: <b>{bal}</b>",
                reply_markup=back_menu(),
                parse_mode="HTML"
            )
            
    except Exception as e:
        print(f"Ошибка при обработке платежа: {e}")
        await message.answer("⚠️ Платеж получен, но произошла ошибка при начислении. Напишите в поддержку.")

   