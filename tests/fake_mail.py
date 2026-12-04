"""A small IMAP and SMTP server on 127.0.0.1, plain TCP, with just the commands ORBIT uses."""
from __future__ import annotations

import base64
import datetime as dt
import re
import socketserver
import threading
from dataclasses import dataclass, field

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@dataclass
class Box:
    users: dict = field(default_factory=dict)  # address -> password
    mails: list = field(default_factory=list)  # {"uid", "raw", "seen", "day"}
    uidvalidity: int | None = 7  # None: a server that leaves it out
    appended: list = field(default_factory=list)  # (mailbox, raw)
    sent: list = field(default_factory=list)  # {"from", "to", "raw"}
    commands: list = field(default_factory=list)
    down: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, raw: bytes, day: dt.date | None = None, seen: bool = False) -> int:
        with self.lock:
            uid = max((m["uid"] for m in self.mails), default=0) + 1
            self.mails.append({"uid": uid, "raw": raw, "seen": seen, "day": day or dt.date.today()})
            return uid


def _tokens(line: str) -> list[str]:
    return [a or b for a, b in re.findall(r'"((?:[^"\\]|\\.)*)"|(\S+)', line)]


class _Imap(socketserver.StreamRequestHandler):
    def send(self, text: str | bytes) -> None:
        self.wfile.write(text if isinstance(text, bytes) else text.encode())

    def handle(self):
        box: Box = self.server.box
        if box.down:
            return
        self.send("* OK fake IMAP ready\r\n")
        user = None
        while line := self.rfile.readline():
            text = line.decode().rstrip("\r\n")
            tag, _, rest = text.partition(" ")
            parts = _tokens(rest)
            cmd = parts[0].upper() if parts else ""
            box.commands.append(("imap", " ".join(parts[:2]) if cmd != "LOGIN" else "LOGIN"))
            if cmd == "CAPABILITY":
                self.send(f"* CAPABILITY IMAP4rev1 AUTH=PLAIN\r\n{tag} OK done\r\n")
            elif cmd == "LOGIN":
                if box.users.get(parts[1]) == parts[2]:
                    user = parts[1]
                    self.send(f"{tag} OK logged in\r\n")
                else:
                    self.send(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials\r\n")
            elif not user and cmd != "LOGOUT":
                self.send(f"{tag} BAD log in first\r\n")
            elif cmd in {"SELECT", "EXAMINE"}:
                nxt = max((m["uid"] for m in box.mails), default=0) + 1
                validity = "" if box.uidvalidity is None else f"* OK [UIDVALIDITY {box.uidvalidity}] ok\r\n"
                self.send(f"* {len(box.mails)} EXISTS\r\n{validity}"
                          f"* OK [UIDNEXT {nxt}] ok\r\n{tag} OK [READ-{'ONLY' if cmd == 'EXAMINE' else 'WRITE'}] done\r\n")
            elif cmd == "UID" and parts[1].upper() == "SEARCH":
                self.send(f"* SEARCH {' '.join(str(u) for u in self.search(parts[2:]))}\r\n{tag} OK done\r\n")
            elif cmd == "UID" and parts[1].upper() == "FETCH":
                wanted = {int(u) for u in parts[2].split(",")}
                for seq, m in enumerate(box.mails, 1):
                    if m["uid"] in wanted:
                        flags = "\\Seen" if m["seen"] else ""
                        self.send(f"* {seq} FETCH (UID {m['uid']} FLAGS ({flags}) BODY[] {{{len(m['raw'])}}}\r\n".encode() + m["raw"] + b")\r\n")
                self.send(f"{tag} OK done\r\n")
            elif cmd == "UID" and parts[1].upper() == "STORE":
                for seq, m in enumerate(box.mails, 1):
                    if str(m["uid"]) == parts[2]:
                        m["seen"] = True
                        self.send(f"* {seq} FETCH (UID {m['uid']} FLAGS (\\Seen))\r\n")
                self.send(f"{tag} OK done\r\n")
            elif cmd == "APPEND":
                size = int(re.search(r"\{(\d+)\}$", text)[1])
                self.send("+ go ahead\r\n")
                raw = self.rfile.read(size)
                self.rfile.readline()
                box.appended.append((parts[1], raw))
                self.send(f"{tag} OK appended\r\n")
            elif cmd == "LOGOUT":
                self.send(f"* BYE\r\n{tag} OK bye\r\n")
                return
            else:
                self.send(f"{tag} BAD unknown\r\n")

    def search(self, criteria: list[str]) -> list[int]:
        box: Box = self.server.box
        found = sorted(m["uid"] for m in box.mails)
        i = 0
        while i < len(criteria):
            word = criteria[i].upper()
            if word == "UID":
                low, _, high = criteria[i + 1].partition(":")
                top = max(found, default=0)
                low = int(low)
                high = top if high == "*" else int(high or low)
                # "n:*" always includes the newest message, even below n (RFC 3501).
                low, high = min(low, high), max(low, high)
                found = [u for u in found if low <= u <= high]
            elif word == "SINCE":
                d, mon, y = criteria[i + 1].split("-")
                since = dt.date(int(y), MONTHS.index(mon) + 1, int(d))
                found = [m["uid"] for m in box.mails if m["uid"] in found and m["day"] >= since]
            i += 2
        return found


class _Smtp(socketserver.StreamRequestHandler):
    def send(self, text: str) -> None:
        self.wfile.write(text.encode() + b"\r\n")

    def handle(self):
        box: Box = self.server.box
        if box.down:
            return
        self.send("220 fake ESMTP")
        user, sender, rcpts = None, None, []
        while line := self.rfile.readline():
            text = line.decode().rstrip("\r\n")
            cmd = text.split(" ")[0].upper()
            box.commands.append(("smtp", cmd))
            if cmd in {"EHLO", "HELO"}:
                self.send("250-fake\r\n250-AUTH PLAIN LOGIN\r\n250 OK")
            elif cmd == "AUTH":
                mech, *initial = text.split(" ")[1:]
                if mech.upper() == "PLAIN":
                    _, name, password = base64.b64decode(initial[0]).decode().split("\0")
                else:
                    self.send("334 VXNlcm5hbWU6")
                    name = base64.b64decode(self.rfile.readline().strip()).decode()
                    self.send("334 UGFzc3dvcmQ6")
                    password = base64.b64decode(self.rfile.readline().strip()).decode()
                if box.users.get(name) == password:
                    user = name
                    self.send("235 ok")
                else:
                    self.send("535 5.7.8 Username and Password not accepted")
            elif cmd == "MAIL":
                if not user:
                    self.send("530 log in first")
                    continue
                sender, rcpts = re.search(r"<(.*?)>", text)[1], []
                self.send("250 ok")
            elif cmd == "RCPT":
                rcpts.append(re.search(r"<(.*?)>", text)[1])
                self.send("250 ok")
            elif cmd == "DATA":
                self.send("354 go")
                lines = []
                while (data := self.rfile.readline()) not in (b".\r\n", b""):
                    lines.append(data[1:] if data.startswith(b"..") else data)
                box.sent.append({"from": sender, "to": rcpts, "raw": b"".join(lines)})
                self.send("250 queued")
            elif cmd in {"RSET", "NOOP"}:
                self.send("250 ok")
            elif cmd == "QUIT":
                self.send("221 bye")
                return
            else:
                self.send("502 unknown")


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


@dataclass
class FakeMail:
    box: Box
    imap_port: int
    smtp_port: int
    servers: list

    def account(self, address="muneeb@icloud.com", kind="icloud", sent_folder="Sent Messages", **extra) -> dict:
        return {"id": extra.pop("id", "acc1"), "kind": kind, "name": "Muneeb Khan", "address": address,
                "imap_host": "127.0.0.1", "imap_port": self.imap_port, "smtp_host": "127.0.0.1", "smtp_port": self.smtp_port,
                "smtp_mode": "starttls" if kind == "icloud" else "ssl", "sent_folder": sent_folder, **extra}

    def stop(self) -> None:
        for server in self.servers:
            server.shutdown()
            server.server_close()


def start() -> FakeMail:
    box = Box()
    servers = []
    for handler in (_Imap, _Smtp):
        server = _Server(("127.0.0.1", 0), handler)
        server.box = box
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        servers.append(server)
    return FakeMail(box, servers[0].server_address[1], servers[1].server_address[1], servers)
