"""Optional Telegram bot: one linked account can chat with ORBIT and gets reminders with buttons.

ORBIT asks Telegram for new messages itself (long polling), so the PC needs no address on the internet.
The bot token is part of every request URL, so errors are reported without the URL.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
from typing import Optional

import httpx

from . import net

TOKEN_NAME = "telegram_bot_token"
TOKEN_RE = re.compile(r"\d{1,20}:[A-Za-z0-9_-]{30,60}")
START_RE = re.compile(r"/start(?:@\w+)?(?:\s+(\d{6}))?")
BUTTON_RE = re.compile(r"(done|snooze):(task|event):(\d{1,12})")
ASK_BUTTON_RE = re.compile(r"ask(yes|no):([0-9a-f]{16})")
PC_BUTTON_RE = re.compile(r"pc(yes|no):([0-9a-f]{16})|pcopen:([0-9a-f]{8}):(\d{1,3})|(pcstop)")
MAX_FILE_BUTTONS = 10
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


def call(token: str, method: str, payload: Optional[dict] = None, timeout: float = 15.0, files: Optional[dict] = None):
    if not valid_token(token):
        raise TelegramError("invalid key", unauthorized=True)
    try:
        url = f"{api_base()}/bot{token}/{method}"
        if files:
            # Uploads go as a form; Telegram reads the other fields as text there.
            fields = {k: v if isinstance(v, str) else json.dumps(v) if isinstance(v, dict) else str(v) for k, v in (payload or {}).items()}
            r = httpx.post(url, data=fields, files=files, timeout=timeout, verify=net.tls())
        else:
            r = httpx.post(url, json=payload or {}, timeout=timeout, verify=net.tls())
    except httpx.HTTPError as exc:
        raise TelegramError(f"{method}: {type(exc).__name__}") from None
    if r.status_code in (401, 404):
        raise TelegramError(f"{method}: key refused", unauthorized=True)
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
        message_id = (query.get("message") or {}).get("message_id")
        ask_button = ASK_BUTTON_RE.fullmatch(query.get("data") or "")
        if ask_button:
            return [("ask", ask_button[2], ask_button[1] == "yes", query.get("id"), message_id)]
        pc_button = PC_BUTTON_RE.fullmatch(query.get("data") or "")
        if pc_button:
            if pc_button[1]:
                return [("pc_confirm", pc_button[2], pc_button[1] == "yes", query.get("id"), message_id)]
            if pc_button[3]:
                return [("pc_open", pc_button[3], int(pc_button[4]), query.get("id"))]
            return [("pc_stop", query.get("id"), message_id)]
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
    return text, {"inline_keyboard": [[{"text": "Done", "callback_data": f"done:{item}"},
                                       {"text": "In 1 hour", "callback_data": f"snooze:{item}"}]]}


def ask_markup(ask: Optional[dict]) -> Optional[dict]:
    """Buttons for a question ORBIT asks before acting: sending a mail, deleting an appointment."""
    if not ask:
        return None
    yes = {"mail": "Send", "calendar_delete": "Delete"}.get(ask.get("kind"), "Yes")
    return {"inline_keyboard": [[{"text": yes, "callback_data": f"askyes:{ask['id']}"},
                                 {"text": "Cancel", "callback_data": f"askno:{ask['id']}"}]]}


def pc_markup(pc: Optional[dict]) -> Optional[dict]:
    """Buttons for a reply that did something on the PC."""
    if not pc:
        return None
    if pc.get("confirm"):
        pending = pc["confirm"]["id"]
        return {"inline_keyboard": [[{"text": "Yes", "callback_data": f"pcyes:{pending}"},
                                     {"text": "Cancel", "callback_data": f"pcno:{pending}"}]]}
    if pc.get("files"):
        return {"inline_keyboard": [[{"text": f"Open: {f['name']}"[:60], "callback_data": f"pcopen:{pc['search']}:{f['index']}"}]
                                    for f in pc["files"][:MAX_FILE_BUTTONS]]}
    if pc.get("cancel_power"):
        return {"inline_keyboard": [[{"text": "Cancel the shutdown", "callback_data": "pcstop"}]]}
    return None


def split_text(text: str) -> list[str]:
    if not text:
        return ["…"]
    return [text[i:i + MAX_TEXT] for i in range(0, len(text), MAX_TEXT)]
