import os
import unittest
from unittest.mock import patch

import httpx

from fixhub.notifications.telegram import send


class NotificationTests(unittest.TestCase):
    @patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token", "TELEGRAM_CHAT_ID": "123"})
    @patch("fixhub.notifications.telegram.httpx.post")
    def test_sends_message_to_configured_chat(self, post):
        post.return_value.json.return_value = {"ok": True}
        send("Booking created")
        post.assert_called_once_with(
            "https://api.telegram.org/bottest-token/sendMessage",
            json={"chat_id": "123", "text": "Booking created"},
            timeout=3,
        )

    @patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token", "TELEGRAM_CHAT_ID": "123"})
    @patch("fixhub.notifications.telegram.httpx.post", side_effect=httpx.ConnectError("offline"))
    def test_delivery_failure_does_not_raise(self, post):
        with self.assertLogs("fixhub.notifications.telegram", level="WARNING"):
            send("Booking created")


if __name__ == "__main__":
    unittest.main()
