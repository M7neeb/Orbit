"""IMAP and SMTP against the fake mail server: fetching new mail once, marking read, sending, errors."""
from __future__ import annotations

import datetime as dt
import sys
from email.message import EmailMessage
from pathlib import Path

import fake_mail
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "payload" / "Anwendung"))
from backend import mail_client  # noqa: E402

PASSWORD = "abcd-efgh-ijkl-mnop"


def note(subject: str, sender: str = "lisa@example.org") -> bytes:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, "muneeb@icloud.com", subject
    msg.set_content(f"Text zu {subject}\n.\nEnde")
    return msg.as_bytes()


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("ORBIT_MAIL_PLAIN", "1")
    fake = fake_mail.start()
    fake.box.users = {"muneeb@icloud.com": PASSWORD, "muneeb@gmail.com": PASSWORD}
    yield fake
    fake.stop()


def test_check_accepts_the_right_password_and_names_the_wrong_one(server):
    mail_client.check(server.account(), PASSWORD)
    with pytest.raises(mail_client.MailError) as err:
        mail_client.check(server.account(), "falsch")
    assert str(err.value) == "Anmeldung abgelehnt. Prüf die Adresse und das App-Passwort."


def test_fetch_returns_new_mail_once(server):
    old = server.box.add(note("Alt"), day=dt.date.today() - dt.timedelta(days=40))
    first = server.box.add(note("Eins"), seen=True)
    second = server.box.add(note("Zwei"))
    state, got = mail_client.fetch(server.account(), PASSWORD, {})
    assert [(uid, seen) for uid, _, seen in got] == [(first, True), (second, False)]
    assert b"Subject: Zwei" in got[1][1]
    assert state == {"uidvalidity": 7, "last_uid": second}
    assert old not in [uid for uid, *_ in got], "older than 30 days is left out"

    state, got = mail_client.fetch(server.account(), PASSWORD, state)
    assert got == [], "the newest mail is not fetched again although n:* includes it"
    third = server.box.add(note("Drei"))
    state, got = mail_client.fetch(server.account(), PASSWORD, state)
    assert [uid for uid, *_ in got] == [third] and state["last_uid"] == third
    assert server.box.mails[-1]["seen"] is False, "fetching does not mark mail as read"


def test_fetch_keeps_only_the_newest_up_to_the_limit(server):
    for n in range(5):
        server.box.add(note(f"Nr {n}"))
    state, got = mail_client.fetch(server.account(), PASSWORD, {}, limit=3)
    assert [uid for uid, *_ in got] == [3, 4, 5] and state["last_uid"] == 5


def test_new_uidvalidity_fetches_again(server):
    server.box.add(note("Eins"))
    state, _ = mail_client.fetch(server.account(), PASSWORD, {})
    server.box.uidvalidity = 8
    state, got = mail_client.fetch(server.account(), PASSWORD, state)
    assert [uid for uid, *_ in got] == [1] and state["uidvalidity"] == 8


def test_mark_seen(server):
    uid = server.box.add(note("Eins"))
    mail_client.mark_seen(server.account(), PASSWORD, uid)
    assert server.box.mails[0]["seen"] is True


def message(account: dict) -> EmailMessage:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = account["address"], "Lisa <lisa@example.org>", "Hallo"
    msg.set_content("Bis morgen\n.\nPunkt allein")
    return msg


def test_send_icloud_copies_to_sent(server):
    account = server.account()
    mail_client.send(account, PASSWORD, message(account))
    assert len(server.box.sent) == 1
    sent = server.box.sent[0]
    assert sent["from"] == "muneeb@icloud.com" and sent["to"] == ["lisa@example.org"]
    assert b"Punkt allein" in sent["raw"] and b"\r\n.\r\nPunkt" in sent["raw"]
    assert [box for box, _ in server.box.appended] == ["Sent Messages"]
    assert b"Subject: Hallo" in server.box.appended[0][1]


def test_send_gmail_leaves_sent_to_google(server):
    account = server.account("muneeb@gmail.com", kind="gmail", sent_folder=None)
    mail_client.send(account, PASSWORD, message(account))
    assert len(server.box.sent) == 1 and server.box.appended == []


def test_send_with_wrong_password_sends_nothing(server):
    account = server.account()
    with pytest.raises(mail_client.MailError):
        mail_client.send(account, "falsch", message(account))
    assert server.box.sent == []


def test_server_down(server):
    server.box.down = True
    with pytest.raises(mail_client.MailError) as err:
        mail_client.fetch(server.account(), PASSWORD, {})
    assert str(err.value) == "Der Mailserver antwortet nicht."


def test_plain_mode_only_for_this_machine(server):
    account = {**server.account(), "imap_host": "imap.mail.me.com"}
    with pytest.raises(mail_client.MailError):
        mail_client.check(account, PASSWORD)
    assert server.box.commands == []
