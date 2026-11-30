import os
import hashlib
import hmac
import aiohttp
from dotenv import load_dotenv

load_dotenv()

API = os.getenv("CRYPTO_PAY_API", "https://pay.crypt.bot/api")
TOKEN = os.getenv("CRYPTO_PAY_TOKEN")
WEBHOOK_SECRET = os.getenv("CRYPTO_PAY_WEBHOOK_SECRET", "")
HEADERS = {"Crypto-Pay-API-Token": TOKEN}


async def create_invoice(asset: str, amount: str, description: str, payload: str) -> dict:
    async with aiohttp.ClientSession() as s:
        async with s.post(f"{API}/createInvoice", headers=HEADERS, json={
            "asset": asset,
            "amount": amount,
            "description": description,
            "payload": payload,
            "allow_comments": False,
            "allow_anonymous": False,
            "expires_in": 3600,
        }) as r:
            data = await r.json()
            if not data.get("ok"):
                raise RuntimeError(f"CryptoPay: {data}")
            return data["result"]


async def get_invoice(invoice_id: int) -> dict:
    async with aiohttp.ClientSession() as s:
        async with s.post(f"{API}/getInvoices", headers=HEADERS,
                          json={"invoice_ids": str(invoice_id)}) as r:
            data = await r.json()
            items = data.get("result", {}).get("items", [])
            return items[0] if items else {}


def verify_webhook(body: bytes, signature: str) -> bool:
    secret = hashlib.sha256(WEBHOOK_SECRET.encode()).digest()
    calc = hmac.new(secret, body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(calc, signature)

