"""The Telegram bot: who it listens to and what its reminder messages look like."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from backend import telegram  # noqa: E402

LINKED = {"chat_id": 42, "code": None}
WAITING = {"chat_id": None, "code": "123456"}


def message(text, chat=42, first="Muneeb", username="muneeb"):
    return {"update_id": 1, "message": {"message_id": 7, "text": text, "chat": {"id": chat, "type": "private"},
                                        "from": {"id": chat, "first_name": first, "username": username}}}


def button(data, chat=42):
    return {"update_id": 2, "callback_query": {"id": "cb1", "data": data, "from": {"id": chat},
                                               "message": {"message_id": 9, "chat": {"id": chat}}}}


class Linking(unittest.TestCase):
    def test_start_with_the_current_code_links_that_chat(self):
        self.assertEqual(telegram.handle_update(message("/start 123456", chat=5), WAITING), [("link", 5, "Muneeb (@muneeb)")])
        self.assertEqual(telegram.handle_update(message("/start   123456 ", chat=5, username=None), WAITING), [("link", 5, "Muneeb")])

    def test_a_wrong_code_links_nothing(self):
        self.assertEqual(telegram.handle_update(message("/start 654321", chat=5), WAITING), [("wrong_code",)])
        self.assertEqual(telegram.handle_update(message("/start", chat=5), WAITING), [("wrong_code",)])
        self.assertEqual(telegram.handle_update(message("Hallo", chat=5), WAITING), [], "nobody is listened to before linking")
        self.assertEqual(telegram.handle_update(message("/start 123456"), {"chat_id": None, "code": None}), [("wrong_code",)])

    def test_once_linked_a_new_start_changes_nothing(self):
        self.assertEqual(telegram.handle_update(message("/start 123456", chat=5), {"chat_id": 42, "code": "123456"}), [])


class Listening(unittest.TestCase):
    def test_messages_from_the_linked_chat_go_to_orbit(self):
        self.assertEqual(telegram.handle_update(message("Neue Aufgabe: Milch kaufen"), LINKED), [("chat", "Neue Aufgabe: Milch kaufen")])

    def test_other_chats_are_ignored(self):
        self.assertEqual(telegram.handle_update(message("Neue Aufgabe: Milch kaufen", chat=99), LINKED), [])
        self.assertEqual(telegram.handle_update(button("done:task:3", chat=99), LINKED), [])

    def test_empty_and_odd_updates_are_ignored(self):
        self.assertEqual(telegram.handle_update({"update_id": 3}, LINKED), [])
        self.assertEqual(telegram.handle_update({"update_id": 4, "message": {"chat": {"id": 42}, "photo": []}}, LINKED), [])
        self.assertEqual(telegram.handle_update(message("   "), LINKED), [])
        self.assertEqual(telegram.handle_update({"update_id": 5, "edited_message": message("x")["message"]}, LINKED), [])


class Buttons(unittest.TestCase):
    def test_reminder_buttons_are_read(self):
        self.assertEqual(telegram.handle_update(button("done:task:3"), LINKED), [("done", "task", 3, "cb1", 9)])
        self.assertEqual(telegram.handle_update(button("snooze:event:12"), LINKED), [("snooze", "event", 12, "cb1", 9)])

    def test_unknown_buttons_are_only_acknowledged(self):
        for data in ("done:note:3", "done:task:x", "delete:task:3", "", "done:task:3:4"):
            self.assertEqual(telegram.handle_update(button(data), LINKED), [("ack", "cb1")], data)

    def test_reminder_message_has_two_buttons(self):
        text, markup = telegram.reminder_message({"title": "Referat", "body": "Fällig um 15:00 Uhr", "kind": "task", "id": 4})
        self.assertEqual(text, "Referat\nFällig um 15:00 Uhr")
        self.assertEqual(markup, {"inline_keyboard": [[{"text": "Erledigt", "callback_data": "done:task:4"},
                                                       {"text": "In 1 Stunde", "callback_data": "snooze:task:4"}]]})
        text, markup = telegram.reminder_message({"title": "3 Erinnerungen verpasst", "body": "A, B, C"})
        self.assertEqual((text, markup), ("3 Erinnerungen verpasst\nA, B, C", None), "a summary has no buttons")


class Token(unittest.TestCase):
    def test_only_real_looking_tokens_are_accepted(self):
        self.assertTrue(telegram.valid_token("123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw"))
        for bad in ("", "abc", "123:short", "123:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw/../x", "123:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw\n"):
            self.assertFalse(telegram.valid_token(bad), bad)

    def test_long_answers_are_split_for_telegram(self):
        parts = telegram.split_text("a" * 5000)
        self.assertEqual([len(p) for p in parts], [4000, 1000])
        self.assertEqual(telegram.split_text("kurz"), ["kurz"])
        self.assertEqual(telegram.split_text(""), ["…"])


if __name__ == "__main__":
    unittest.main()
