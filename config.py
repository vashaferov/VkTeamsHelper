import os
import logging
from dotenv import load_dotenv

load_dotenv()

GROUP_ID = int(os.getenv("GROUP_ID"))
GROUP_TOKEN = os.getenv("GROUP_TOKEN")
RELOAD_CHECK_INTERVAL = int(os.getenv("RELOAD_CHECK_INTERVAL", "30"))

if not GROUP_ID or not GROUP_TOKEN:
    raise ValueError("GROUP_ID и GROUP_TOKEN не найдены в .env файле")

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.FileHandler("bot.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)