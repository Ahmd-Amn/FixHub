import logging
import os

import httpx

logger = logging.getLogger(__name__)


def send(message: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        logger.warning("Telegram notification skipped: bot token or chat ID is missing")
        return
    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message},
            timeout=3,
        )
        response.raise_for_status()
        if not response.json().get("ok"):
            logger.warning("Telegram notification failed")
    except (httpx.HTTPError, ValueError):
        logger.warning("Telegram notification failed")
