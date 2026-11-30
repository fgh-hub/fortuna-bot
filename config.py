import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS","").split(",") if x.split()}
START_BALANCE = int(os.getenv("START_BALANCE", 1000))
DAILY_BONUS = int(os.getenv("DAILY_BONUS", 500))
REF_BONUS = int(os.getenv("REF_BONUS", 300))
MIN_BET = int(os.getenv("MIN_BET", 10))
MAX_BET = int(os.getenv("MAX_BET", 5000))

CRYPTO_PAY_TOKEN = os.getenv("CRYPTO_PAY_TOKEN")
CRYPTO_PAY_API = os.getenv("CRYPTO_PAY_API", "https://pay.crypto.bot/api")
CRYPTO_PAY_WEBHOOK_SECRET = os.getenv("CRYPTO_PAY_WEBHOOK_SECRET", "")
SPONSOR_CHANNEL_ID = int(os.getenv("SPONSOR_CHANNEL_ID", 0))
SPONSOR_CHANNEL_URL = os.getenv("SPONSOR_CHANNEL_URL", "")
BOX_REWARD = int(os.getenv("BOX_REWARD", 1500))

BOX_REWARDS = [
    (10, 20),
    (50, 30),
    (100, 20),
    (250, 15),
    (500, 10),
    (750, 5),
]