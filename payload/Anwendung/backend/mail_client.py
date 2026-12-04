"""Talking to the mail servers: IMAP for the inbox, SMTP for sending."""
from __future__ import annotations

import datetime as dt
import imaplib
import os
import re
import smtplib
import socket
import ssl
from contextlib import contextmanager
from email.message import EmailMessage
from typing import Iterator

LOGIN_FAILED = "Anmeldung abgelehnt. Prüf die Adresse und das App-Passwort."
NO_ANSWER = "Der Mailserver antwortet nicht."
TIMEOUT = 20
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
NETWORK = (OSError, socket.timeout, ssl.SSLError, imaplib.IMAP4.abort, smtplib.SMTPServerDisconnected, EOFError)


class MailError(Exception):
    pass


def _plain(host: str) -> bool:
    """Tests talk to a fake server without TLS; that is never allowed to leave this machine."""
    if os.environ.get("ORBIT_MAIL_PLAIN") != "1":
        return False
    if host != "127.0.0.1":
        raise MailError("Ohne Verschlüsselung geht nur ein Testserver auf diesem PC.")
    return True


def _user(account: dict) -> str:
    return account.get("user") or account["address"]


@contextmanager
def _imap(account: dict, password: str) -> Iterator[imaplib.IMAP4]:
    host, port = account["imap_host"], int(account["imap_port"])
    plain = _plain(host)
    try:
        box = imaplib.IMAP4(host, port, timeout=TIMEOUT) if plain else \
            imaplib.IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(), timeout=TIMEOUT)
    except (*NETWORK, imaplib.IMAP4.error) as e:
        raise MailError(NO_ANSWER) from e
    try:
        try:
            box.login(_user(account), password)
        except imaplib.IMAP4.abort as e:
            raise MailError(NO_ANSWER) from e
        except imaplib.IMAP4.error as e:
            raise MailError(LOGIN_FAILED) from e
        yield box
    except NETWORK as e:
        raise MailError(NO_ANSWER) from e
    except imaplib.IMAP4.error as e:
        raise MailError(NO_ANSWER) from e
    finally:
        try:
            box.logout()
        except Exception:
            pass


@contextmanager
def _smtp(account: dict, password: str) -> Iterator[smtplib.SMTP]:
    host, port = account["smtp_host"], int(account["smtp_port"])
    plain = _plain(host)
    try:
        if plain or account.get("smtp_mode") == "starttls":
            server = smtplib.SMTP(host, port, timeout=TIMEOUT)
            if not plain:
                server.starttls(context=ssl.create_default_context())
        else:
            server = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=ssl.create_default_context())
    except (*NETWORK, smtplib.SMTPException) as e:
        raise MailError(NO_ANSWER) from e
    try:
        try:
            server.login(_user(account), password)
        except smtplib.SMTPAuthenticationError as e:
            raise MailError(LOGIN_FAILED) from e
        yield server
    except smtplib.SMTPRecipientsRefused as e:
        raise MailError("Der Mailserver nimmt diese Adresse nicht an: " + ", ".join(e.recipients)) from e
    except (*NETWORK, smtplib.SMTPException) as e:
        raise MailError(NO_ANSWER) from e
    finally:
        try:
            server.quit()
        except Exception:
            server.close()


def check(account: dict, password: str) -> None:
    with _imap(account, password):
        pass
    with _smtp(account, password):
        pass


def _since(days: int) -> str:
    day = dt.date.today() - dt.timedelta(days=days)
    return f"{day.day:02d}-{MONTHS[day.month - 1]}-{day.year}"


def fetch(account: dict, password: str, state: dict, days: int = 30, limit: int = 200) -> tuple[dict, list[tuple[int, bytes, bool]]]:
    """New inbox mail since the last call (by UID), never older than `days`, at most the newest `limit`."""
    with _imap(account, password) as box:
        box.select("INBOX", readonly=True)
        validity = int(box.response("UIDVALIDITY")[1][0])
        last = int(state.get("last_uid") or 0) if state.get("uidvalidity") == validity else 0
        criteria = (["UID", f"{last + 1}:*"] if last else []) + ["SINCE", _since(days)]
        _, found = box.uid("SEARCH", *criteria)
        uids = sorted(u for u in (int(x) for x in (found[0] or b"").split()) if u > last)[-limit:]
        mails = []
        for start in range(0, len(uids), 50):
            _, data = box.uid("FETCH", ",".join(map(str, uids[start:start + 50])), "(UID FLAGS BODY.PEEK[])")
            for item in data:
                if isinstance(item, tuple):
                    head = item[0].decode(errors="replace")
                    uid = re.search(r"UID (\d+)", head)
                    flags = re.search(r"FLAGS \(([^)]*)\)", head)
                    if uid:
                        mails.append((int(uid[1]), item[1], bool(flags and "\\Seen" in flags[1])))
        mails.sort()
        return {"uidvalidity": validity, "last_uid": max([last, *uids])}, mails


def mark_seen(account: dict, password: str, uid: int) -> None:
    with _imap(account, password) as box:
        box.select("INBOX")
        box.uid("STORE", str(uid), "+FLAGS", "(\\Seen)")


def send(account: dict, password: str, msg: EmailMessage) -> None:
    with _smtp(account, password) as server:
        server.send_message(msg)
    if account.get("sent_folder"):
        # Gmail files sent mail by itself; iCloud needs the copy put in "Sent Messages".
        folder = '"' + account["sent_folder"].replace("\\", "\\\\").replace('"', '\\"') + '"'
        try:
            with _imap(account, password) as box:
                box.append(folder, "(\\Seen)", None, msg.as_bytes())
        except MailError:
            pass  # the mail is out; a missing copy in Sent is not worth an error
