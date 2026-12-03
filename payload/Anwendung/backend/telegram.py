"""Optional Telegram bot: one linked account can chat with ORBIT and gets reminders with buttons.

ORBIT asks Telegram for new messages itself (long polling), so the PC needs no address on the internet.
The bot token is part of every request URL, so errors are reported without the URL.
"""
from __future__ import annotations

import logging
import os
import re
import secrets
from typing import Optional

import httpx

TOKEN_NAME = "telegram_bot_token"
TOKEN_RE = re.compile(r"\d{1,20}:[A-Za-z0-9_-]{30,60}")
START_RE = re.compile(r"/start(?:@\w+)?(?:\s+(\d{6}))?")
BUTTON_RE = re.compile(r"(done|snooze):(task|event):(\d{1,12})")
MAX_TEXT = 4000  # Telegram allows 4096 characters per message
# httpx logs every request URL, and the URL holds the token.
logging.getLogger("httpx").setLevel(logging.WARNING)


class TelegramError(Exception):
    """Telegram could not be reached or refused the request. The text never contains the token."""

    def __init__(self, text: str, unauthorized: bool = False):
        super().__init__(text)
        self.unauthorized = unauthorized


def api_base() -> str:
    return os.environ.get("ORBIT_TELEGRAM_API", "https://api.telegram.org").rstrip("/")


def valid_token(token: str) -> bool:
    return bool(TOKEN_RE.fullmatch(token or ""))


def new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def call(token: str, method: str, payload: Optional[dict] = None, timeout: float = 15.0):
    if not valid_token(token):
        raise TelegramError("ungültiger Schlüssel", unauthorized=True)
    try:
        r = httpx.post(f"{api_base()}/bot{token}/{method}", json=payload or {}, timeout=timeout)
    except httpx.HTTPError as exc:
        raise TelegramError(f"{method}: {type(exc).__name__}") from None
    if r.status_code in (401, 404):
        raise TelegramError(f"{method}: Schlüssel abgelehnt", unauthorized=True)
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code != 200 or not data.get("ok"):
        raise TelegramError(f"{method}: HTTP {r.status_code}")
    return data["result"]


def _name(user: dict) -> str:
    name = (user.get("first_name") or "").strip() or "Telegram"
    return f"{name} (@{user['username']})" if user.get("username") else name


def handle_update(update: dict, state: dict) -> list[tuple]:
    """What one update from Telegram asks for. state: {"chat_id": linked chat or None, "code": link code or None}.

    Before linking only "/start <code>" counts; afterwards only the linked chat is listened to.
    """
    message = update.get("message")
    if message:
        chat = (message.get("chat") or {}).get("id")
        text = (message.get("text") or "").strip()
        if state.get("chat_id") is None:
            start = START_RE.fullmatch(text)
            if not start:
                return []
            code = state.get("code")
            if code and start[1] and secrets.compare_digest(start[1], code):
                return [("link", chat, _name(message.get("from") or {}))]
            return [("wrong_code",)]
        if chat != state["chat_id"] or not text or START_RE.fullmatch(text):
            return []
        return [("chat", text)]
    query = update.get("callback_query")
    if query and state.get("chat_id") is not None:
        chat = ((query.get("message") or {}).get("chat") or {}).get("id")
        if chat != state["chat_id"]:
            return []
        found = BUTTON_RE.fullmatch(query.get("data") or "")
        if not found:
            return [("ack", query.get("id"))]
        return [(found[1], found[2], int(found[3]), query.get("id"), query["message"].get("message_id"))]
    return []


def reminder_message(message: dict) -> tuple[str, Optional[dict]]:
    text = f"{message['title']}\n{message['body']}"
    if not message.get("kind"):
        return text, None
    item = f"{message['kind']}:{message['id']}"
    return text, {"inline_keyboard": [[{"text": "Erledigt", "callback_data": f"done:{item}"},
                                       {"text": "In 1 Stunde", "callback_data": f"snooze:{item}"}]]}


def split_text(text: str) -> list[str]:
    if not text:
        return ["…"]
    return [text[i:i + MAX_TEXT] for i in range(0, len(text), MAX_TEXT)]
