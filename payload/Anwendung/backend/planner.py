"""ORBIT's own planner: tasks, projects, notes and appointments, and reading them out of German and English sentences.

Everything here is plain functions; main.py owns the database connection and the API. Dates and times
are the PC's local time, stored as "YYYY-MM-DD" and "HH:MM".
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from typing import Optional

PLAN_MARKER = "ORBIT-Planer"
MISSED_AFTER = dt.timedelta(minutes=30)  # a reminder this late counts as missed (PC was off)
FORGET_AFTER = dt.timedelta(days=3)  # older reminders that never fired are dropped quietly
EVENT_LEAD_MIN = 15

WEEKDAYS = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]
MONTHS = ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober",
          "november", "dezember"]
DAY_PARTS = {"früh": "08:00", "morgens": "08:00", "vormittags": "10:00", "mittags": "12:00",
             "nachmittags": "15:00", "abends": "19:00", "am abend": "19:00", "nachts": "22:00"}
NUMBER_WORDS = {"einem": 1, "einer": 1, "einen": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5,
                "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10}

# English. The short forms only count after a word like "on", because "sat" and "sun" are words of their own.
_EN_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_EN_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_EN_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_EN_PARTS = {"morning": "08:00", "afternoon": "15:00", "evening": "19:00", "night": "22:00"}
_EN_WD = "|".join(_EN_DAYS)
_EN_WD_SHORT = r"mon|tues?|wed|thu(?:rs?)?|fri|sat|sun"
_EN_MO = "|".join(f"{m[:3]}(?:{m[3:]})?" if len(m) > 3 else m for m in _EN_MONTHS).replace("sep(?:", "sept?(?:")
_EN_NUM = r"\d+|" + "|".join(_EN_NUMBERS)
_EN_PRE = r"(?:(?:on|by|until|till|due|from|before)\s+)?"

_WD = "|".join(WEEKDAYS)
_MO = "|".join(MONTHS)
_NUM = r"\d+|" + "|".join(NUMBER_WORDS)

LEARN_PROMPT = f"""{PLAN_MARKER}. Heute ist {{today}} ({{weekday}}), es ist {{time}} Uhr.
Entscheide, ob die letzte Nachricht des Nutzers ORBIT bittet, etwas im Planer anzulegen oder zu ändern.
Aktionen: "aufgabe" (etwas zu erledigen, auch Erinnerungen), "termin" (Ereignis zu einer Zeit), "notiz",
"erledigt" (eine bestehende Aufgabe ist fertig), "keine" (normale Frage oder Unterhaltung).
Beziehe dich auf den Gesprächsverlauf, wenn der Nutzer "daran" oder "das" sagt.
Antworte nur mit JSON: {{{{"aktion": "...", "titel": "kurzer Titel", "datum": "YYYY-MM-DD oder null",
"uhrzeit": "HH:MM oder null", "projekt": "Name oder null", "rueckfrage": "Frage, wenn unklar, sonst null"}}}}"""


def init(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS plan_projects (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "name TEXT NOT NULL UNIQUE COLLATE NOCASE, description TEXT NOT NULL DEFAULT '', due_date TEXT, "
                "archived_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS plan_tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, "
                "project_id INTEGER REFERENCES plan_projects(id) ON DELETE SET NULL, due_date TEXT, due_time TEXT, "
                "remind_at TEXT, snooze_until TEXT, reminded_at TEXT, done_at TEXT, source TEXT NOT NULL DEFAULT 'user', "
                "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS plan_events (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, "
                "date TEXT NOT NULL, time TEXT, place TEXT NOT NULL DEFAULT '', remind_before INTEGER, "
                "snooze_until TEXT, reminded_at TEXT, source TEXT NOT NULL DEFAULT 'user', "
                "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    con.execute("CREATE TABLE IF NOT EXISTS plan_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL DEFAULT '', "
                "body TEXT NOT NULL DEFAULT '', project_id INTEGER REFERENCES plan_projects(id) ON DELETE SET NULL, "
                "created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    # The page names a new note itself, so sending it twice still makes only one.
    if "key" not in {row[1] for row in con.execute("PRAGMA table_info(plan_notes)")}:
        con.execute("ALTER TABLE plan_notes ADD COLUMN key TEXT")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_plan_notes_key ON plan_notes(key) WHERE key IS NOT NULL")
    # The PC toast uses reminded_at; phones and Telegram each keep their own record per reminder time.
    con.execute("CREATE TABLE IF NOT EXISTS plan_sent (kind TEXT NOT NULL, item_id INTEGER NOT NULL, channel TEXT NOT NULL, "
                "at TEXT NOT NULL, sent_at TEXT NOT NULL, PRIMARY KEY (kind, item_id, channel, at))")
    con.execute("CREATE INDEX IF NOT EXISTS idx_plan_tasks_open ON plan_tasks(done_at, due_date)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_plan_events_date ON plan_events(date)")
    # 0.13.0: appointments from iCloud and Google live here too, marked by their calendar.
    have = {row[1] for row in con.execute("PRAGMA table_info(plan_events)")}
    for column, kind in (("calendar", "TEXT"), ("remote_key", "TEXT"), ("remote_href", "TEXT"), ("remote_etag", "TEXT"),
                         ("remote_uid", "TEXT"), ("recurring", "INTEGER NOT NULL DEFAULT 0"),
                         # 0.14.0: lessons from WebUntis have an end, can be cancelled or changed, and carry a line of information.
                         ("end_time", "TEXT"), ("status", "TEXT"), ("info", "TEXT")):
        if column not in have:
            con.execute(f"ALTER TABLE plan_events ADD COLUMN {column} {kind}")
    con.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_plan_events_remote ON plan_events(calendar, remote_key) WHERE calendar IS NOT NULL")


# dates and times ----------------------------------------------------------------------------------
def _number(word: str) -> int:
    return int(word) if word.isdigit() else NUMBER_WORDS[word]


def _next_weekday(today: dt.date, index: int) -> dt.date:
    """The next such weekday after today: on a Thursday, "Donnerstag" means next week's."""
    return today + dt.timedelta(days=(index - today.weekday() - 1) % 7 + 1)


def _year_for(today: dt.date, month: int, day: int, year: Optional[str]) -> Optional[dt.date]:
    try:
        if year:
            y = int(year)
            return dt.date(y + 2000 if y < 100 else y, month, day)
        found = dt.date(today.year, month, day)
        # "am 3.1." in December means next January.
        return found if found >= today - dt.timedelta(days=30) else dt.date(today.year + 1, month, day)
    except ValueError:
        return None


def _hhmm(hour: int, minute: int = 0) -> Optional[str]:
    return f"{hour:02d}:{minute:02d}" if 0 <= hour <= 23 and 0 <= minute <= 59 else None


_DATE_RULES: list[tuple[re.Pattern, object]] = []


def _date_rule(pattern: str):
    def wrap(fn):
        _DATE_RULES.append((re.compile(pattern, re.I), fn))
        return fn
    return wrap


def _later(now: dt.datetime, minutes: int) -> tuple[dt.date, Optional[str]]:
    at = dt.datetime.fromtimestamp(now.timestamp() + minutes * 60)  # real time, also in the night the clocks change
    return at.date(), _hhmm(at.hour, at.minute)


@_date_rule(r"\bin\s+(?P<n>" + _NUM + r")\s+(?P<u>minuten?|stunden?)\b")
def _in_clock(m, now):
    return _later(now, _number(m["n"].lower()) * (1 if m["u"].lower().startswith("min") else 60))


@_date_rule(r"\bübermorgen\b")
def _overmorrow(m, now):
    return now.date() + dt.timedelta(days=2), None


@_date_rule(r"\bmorgen\b")
def _tomorrow(m, now):
    return now.date() + dt.timedelta(days=1), None


@_date_rule(r"\bheute\b")
def _today(m, now):
    return now.date(), None


@_date_rule(r"\bin\s+(?P<n>" + _NUM + r")\s+(?P<u>tag(?:en)?|wochen?)\b")
def _in_days(m, now):
    n = _number(m["n"].lower())
    return now.date() + dt.timedelta(days=n * (7 if m["u"].lower().startswith("woch") else 1)), None


@_date_rule(r"\b(?:nächste|kommende)\s+woche\b")
def _next_week(m, now):
    return now.date() + dt.timedelta(days=7 - now.weekday()), None


@_date_rule(r"\bende\s+der\s+woche\b")
def _end_of_week(m, now):
    today = now.date()
    return today + dt.timedelta(days=(4 - today.weekday()) % 7), None


@_date_rule(r"\b(?:am\s+)?wochenende\b")
def _weekend(m, now):
    today = now.date()
    return today + dt.timedelta(days=(5 - today.weekday()) % 7), None


@_date_rule(r"\b(?:am\s+)?(?P<d>\d{1,2})\.\s*(?P<mo>" + _MO + r")(?:\s+(?P<y>\d{4}))?")
def _day_month_name(m, now):
    return _year_for(now.date(), MONTHS.index(m["mo"].lower()) + 1, int(m["d"]), m["y"]), None


@_date_rule(r"\b(?:am\s+)?(?P<d>\d{1,2})\.(?P<mo>\d{1,2})\.(?P<y>\d{2,4})?(?!\d)")
def _day_month(m, now):
    return _year_for(now.date(), int(m["mo"]), int(m["d"]), m["y"]), None


@_date_rule(r"\b(?:(?:am|nächsten|nächster|kommenden|diesen)\s+)?(?P<wd>" + _WD + r")\b")
def _weekday(m, now):
    return _next_weekday(now.date(), WEEKDAYS.index(m["wd"].lower())), None


@_date_rule(r"\bin\s+(?P<n>" + _EN_NUM + r")\s+(?P<u>min(?:ute)?s?|hours?)\b")
def _en_in_clock(m, now):
    return _later(now, _en_number(m["n"]) * (1 if m["u"].lower().startswith("min") else 60))


@_date_rule(r"\b" + _EN_PRE + r"(?:the\s+)?day\s+after\s+tomorrow\b")
def _en_overmorrow(m, now):
    return now.date() + dt.timedelta(days=2), None


@_date_rule(r"\b" + _EN_PRE + r"tomorrow\b")
def _en_tomorrow(m, now):
    return now.date() + dt.timedelta(days=1), None


@_date_rule(r"\b" + _EN_PRE + r"today\b")
def _en_today(m, now):
    return now.date(), None


@_date_rule(r"\bin\s+(?P<n>" + _EN_NUM + r")\s+(?P<u>days?|weeks?)\b")
def _en_in_days(m, now):
    return now.date() + dt.timedelta(days=_en_number(m["n"]) * (7 if m["u"].lower().startswith("week") else 1)), None


@_date_rule(r"\b" + _EN_PRE + r"next\s+week\b")
def _en_next_week(m, now):
    return _next_week(m, now)


@_date_rule(r"\b(?:(?:by|at|until|before)\s+)?(?:the\s+)?end\s+of\s+(?:the|this)\s+week\b")
def _en_end_of_week(m, now):
    return _end_of_week(m, now)


@_date_rule(r"\b(?:(?:on|at|by|this)\s+)(?:the\s+)?weekend\b")
def _en_weekend(m, now):
    return _weekend(m, now)


@_date_rule(r"\b" + _EN_PRE + r"(?P<y>\d{4})-(?P<mo>\d{2})-(?P<d>\d{2})\b")
def _iso(m, now):
    return _year_for(now.date(), int(m["mo"]), int(m["d"]), m["y"]), None


@_date_rule(r"\b" + _EN_PRE + r"(?:the\s+)?(?P<d>\d{1,2})(?:(?:st|nd|rd|th)\s+(?:of\s+)?|\s+)(?P<mo>" + _EN_MO + r")\b\.?(?:,?\s+(?P<y>\d{4})\b)?")
def _en_day_month(m, now):
    return _year_for(now.date(), _en_month(m["mo"]), int(m["d"]), m["y"]), None


@_date_rule(r"\b" + _EN_PRE + r"(?P<mo>" + _EN_MO + r")\.?\s+(?P<d>\d{1,2})(?:st|nd|rd|th)?\b(?!:)(?:,?\s+(?P<y>\d{4})\b)?")
def _en_month_day(m, now):
    return _en_day_month(m, now)


# Day first, as in the rest of Europe. Without "on" or a year, "1/2" may well be a half.
@_date_rule(r"\b(?:on|by|until|due)\s+(?P<d>\d{1,2})/(?P<mo>\d{1,2})(?:/(?P<y>\d{2,4}))?\b|\b(?P<d2>\d{1,2})/(?P<mo2>\d{1,2})/(?P<y2>\d{4})\b")
def _en_slashes(m, now):
    return _year_for(now.date(), int(m["mo"] or m["mo2"]), int(m["d"] or m["d2"]), m["y"] or m["y2"]), None


@_date_rule(r"\b" + _EN_PRE + r"(?:(?:next|this|coming)\s+)?(?P<wd>" + _EN_WD + r")\b|\b(?:on|by|until|till|due|next|this)\s+(?P<wd2>" + _EN_WD_SHORT + r")\b")
def _en_weekday(m, now):
    word = (m["wd"] or m["wd2"]).lower()
    return _next_weekday(now.date(), next(i for i, d in enumerate(_EN_DAYS) if d.startswith(word[:3]))), None


def _en_number(word: str) -> int:
    return int(word) if word.isdigit() else _EN_NUMBERS[word.lower()]


def _en_month(word: str) -> int:
    return next(i for i, name in enumerate(_EN_MONTHS, 1) if name.startswith(word.lower()[:3]))


# What can follow a time. "2 am Laptop" is German and "at 3 options" is not a time at all.
_EN_AFTER = r"(?=\s*(?:$|[,.;:!?)]|(?:in\s+the|on|with|and|for|to|about|this|next|at\s+night|every)\b))"
_EN_TIME = re.compile(r"\b(?:at|by|from)\s+(?P<h0>\d{1,2})(?:[:.](?P<m0>\d{2}))?\s*(?P<half0>am|pm|a\.m\.|p\.m\.)(?!\w)"
                      r"|\b(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?(?:(?P<half>am|pm|a\.m\.|p\.m\.)(?!\w)|\s+(?P<half1>pm|a\.m\.|p\.m\.)(?!\w)|\s+(?P<half2>am)\b" + _EN_AFTER + r")"
                      r"|(?<!look )(?<!looking )\bat\s+(?P<h2>\d{1,2})(?:[:.](?P<m2>\d{2})\b|\s*o'?clock\b|\b(?![%/])" + _EN_AFTER + r")|(?<![\d:])(?<!\bbei )(?<!\bab )(?<!\bvon )(?<!\bminute )(?<!\bto )(?P<h3>\d{1,2}):(?P<m3>\d{2})(?![\d:])"
                      r"|\b(?:(?:at|by)\s+)?(?P<word>noon|midnight)\b", re.I)
_EN_DAY_PART = re.compile(r"\b(?:in\s+the|this)\s+(?P<p>morning|afternoon|evening)\b|\b(?P<n>at\s+night|tonight)\b", re.I)
# "tomorrow evening", but not the evening in "buy an evening dress".
_EN_JOINED = re.compile(r"\b(tomorrow|" + _EN_WD + r")\s+(morning|afternoon|evening)\b|\b(tomorrow|" + _EN_WD + r")\s+night\b", re.I)


def _en_clock(m: re.Match) -> Optional[str]:
    if m["word"]:
        return "12:00" if m["word"].lower() == "noon" else "00:00"
    hour, minute = int(m["h0"] or m["h"] or m["h2"] or m["h3"]), int(m["m0"] or m["m"] or m["m2"] or m["m3"] or 0)
    half = m["half0"] or m["half"] or m["half1"] or m["half2"]
    if half:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half.lower().startswith("p") else 0)
    return _hhmm(hour, minute)


_TIME = re.compile(r"\b(?:um\s+)?(?P<h>\d{1,2})(?:[:.](?P<m>\d{2}))?\s*uhr\b|\bum\s+(?P<h2>\d{1,2})(?:[:.](?P<m2>\d{2}))?\b", re.I)
_DAY_PART = re.compile(r"\b(" + "|".join(sorted(DAY_PARTS, key=len, reverse=True)) + r")\b", re.I)


# Keyboards without umlauts: "fuer", "naechste", "loesche" mean the same. Only these words change,
# so "neue" or "Steuer" in a title stay as they are.
_SPELLED = {"fuer": "für", "ueber": "über", "uebermorgen": "übermorgen", "frueh": "früh", "maerz": "märz", "fuenf": "fünf",
            "faellig": "fällig", "aendern": "ändern", "aendere": "ändere", "fueg": "füg", "fuege": "füge",
            "loesch": "lösch", "loesche": "lösche", "loeschen": "löschen"}
_SPELLED.update({f"naechste{e}": f"nächste{e}" for e in ("", "n", "r", "s", "m")})
_SPELLED_RE = re.compile(r"\b(" + "|".join(sorted(_SPELLED, key=len, reverse=True)) + r")\b", re.I)


def spell(text: str) -> str:
    def same_case(m: re.Match) -> str:
        word = _SPELLED[m[1].lower()]
        return word[:1].upper() + word[1:] if m[1][:1].isupper() else word
    return _SPELLED_RE.sub(same_case, text)


def parse_when(text: str, now: dt.datetime, day_for_time: Optional[dt.date] = None) -> tuple[Optional[dt.date], Optional[str], str]:
    """Find a date and a time in German or English text. Returns (date, "HH:MM", text without them).

    day_for_time is the day a bare time belongs to (the day picked in the calendar)."""
    text = _EN_JOINED.sub(lambda m: f"{m[1]} in the {m[2]}" if m[1] else f"{m[3]} at night", spell(text))
    rest, day, clock = text, None, None
    for pattern, rule in _DATE_RULES:
        m = pattern.search(rest)
        if not m:
            continue
        found_day, found_clock = rule(m, now)
        if found_day is None:
            continue
        day, clock = found_day, found_clock
        rest = rest[:m.start()] + " " + rest[m.end():]
        break
    if clock is None:
        m = _TIME.search(rest)
        if m:
            hour, minute = m["h"] or m["h2"], m["m"] or m["m2"] or "0"
            clock = _hhmm(int(hour), int(minute))
            if clock:
                rest = rest[:m.start()] + " " + rest[m.end():]
    if clock is None:
        m = _EN_TIME.search(rest)
        clock = _en_clock(m) if m else None
        if clock:
            rest = rest[:m.start()] + " " + rest[m.end():]
    m = _DAY_PART.search(rest)
    en = None if m else _EN_DAY_PART.search(rest)
    if m or en:
        part = m[1].lower() if m else (en["p"] or ("evening" if en["n"].lower() == "tonight" else "night")).lower()
        if clock is None:
            clock = DAY_PARTS[part] if m else _EN_PARTS[part]
        elif part in {"nachmittags", "abends", "am abend", "afternoon", "evening"} and 1 <= int(clock[:2]) < 12:
            clock = f"{int(clock[:2]) + 12}{clock[2:]}"  # "at 8 in the evening"
        elif part == "night" and 6 <= int(clock[:2]) < 12:
            clock = f"{int(clock[:2]) + 12}{clock[2:]}"
        if en and en["n"] and en["n"].lower() == "tonight" and day is None:
            day = now.date()
        m = m or en
        rest = rest[:m.start()] + " " + rest[m.end():]
    if clock and day is None and day_for_time:
        day = day_for_time
    elif clock and day is None:
        # Only a time: today if it is still ahead, else tomorrow.
        hour, minute = map(int, clock.split(":"))
        day = now.date() if (hour, minute) > (now.hour, now.minute) else now.date() + dt.timedelta(days=1)
    return day, clock, rest


_LEAD = re.compile(r"^(?:\s|,|:|-|an\b|daran\b|dass\b|zu\b|bis\b|am\b|um\b|für\b|mit\b)+", re.I)
_TAIL = re.compile(r"(?:\s|,|:|-|\bbis\b|\bam\b|\bum\b|\ban\b|\bzu\b)+$", re.I)
_ARTICLE = re.compile(r"^(?:den|die|das|dem|der|meine[mnrs]?|mein)\s+(?=\S)", re.I)


def clean_title(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip().rstrip(".!?").strip()
    for _ in range(3):
        text = _TAIL.sub("", _LEAD.sub("", text)).strip()
    text = _ARTICLE.sub("", text) if len(text.split()) > 1 else text
    return text[:1].upper() + text[1:] if text else ""


_PROJECT_IN = re.compile(r"\s*\(?\b(?:für|im|zum|ins|in\s+das|zu|zum|beim|for|in|to)\s+(?:das\s+|dem\s+|the\s+)?proje[kc]t\s+(?P<p>[^,.;:()]+?)\)?"
                         r"(?=$|[,.;:]|\s+(?:am|um|bis|heute|morgen|übermorgen|on|at|by|until|today|tomorrow|tonight)\b)", re.I)


_ANY_TIME = dt.datetime(2000, 1, 3, 12, 0)


def take_project(text: str) -> tuple[Optional[str], str]:
    text = spell(text)
    m = _PROJECT_IN.search(text)
    if not m:
        return None, text
    name, after = m["p"].strip(), text[m.end():]
    # "für Projekt Englisch nächste Woche": the date words after the name are not part of it.
    words = name.split()
    for i in range(1, len(words)):
        tail = " ".join(words[i:])
        day, clock, rest = parse_when(tail, _ANY_TIME)
        if (day or clock) and not rest.strip().lower().startswith(words[i].lower()):
            name, after = " ".join(words[:i]), " " + tail + after
            break
    return name, text[:m.start()] + " " + after


# chat commands ------------------------------------------------------------------------------------
_PRE = r"^\s*(?:orbit[,:]?\s+)?(?:bitte\s+)?"
_COMMANDS = [
    ("project", re.compile(_PRE + r"(?:leg(?:e)?\s+(?:ein\s+)?|erstell(?:e)?\s+(?:ein\s+)?)?(?:neues\s+)?projekt(?:\s+an)?\s*[:,]\s*(?P<x>.+)$|" + _PRE + r"(?:leg(?:e)?|erstell(?:e)?)\s+(?:ein\s+)?(?:neues\s+)?projekt\s+(?P<y>.+?)(?:\s+an)?\W*$|" + _PRE + r"neues\s+projekt\s+(?P<z>.+)$", re.I | re.S)),
    ("note", re.compile(_PRE + r"(?:(?:neue\s+)?notiz|notier(?:e)?(?:\s+dir)?|schreib(?:e)?\s+(?:dir\s+)?auf)\s*[:,]?\s*(?P<x>.+)$", re.I | re.S)),
    ("event", re.compile(_PRE + r"(?:(?:neuer\s+)?termin|trag(?:e)?\s+(?:einen\s+termin\s+)?ein)\s*[:,]?\s*(?P<x>.+)$", re.I | re.S)),
    ("remind", re.compile(_PRE + r"erinner(?:e)?\s+mich\s*(?P<x>.*)$", re.I | re.S)),
    ("task", re.compile(_PRE + r"(?:(?:neue|eine)\s+)?(?:aufgabe|to-?do)\s*[:,]?\s*(?P<x>.+)$|" + _PRE + r"(?:füg(?:e)?|setz(?:e)?|pack(?:e)?|schreib(?:e)?)\s+(?P<y>.+?)\s+(?:auf|zu|in)\s+(?:die|meine)\s+(?:aufgaben|to-?dos?)(?:liste)?\b(?P<z>.*)$", re.I | re.S)),
    ("done", re.compile(_PRE + r"(?P<x>.+?)\s+(?:ist|sind)\s+(?:jetzt\s+|schon\s+)?(?:erledigt|fertig|gemacht)\W*$|" + _PRE + r"(?:erledigt|abgehakt)\s*[:,]\s*(?P<y>.+)$|" + _PRE + r"hak(?:e)?\s+(?P<z>.+?)\s+ab\W*$", re.I | re.S)),
    ("move", re.compile(_PRE + r"verschieb(?:e)?\s+(?P<x>.+?)\s+auf\s+(?P<w>.+)$", re.I | re.S)),
    ("delete", re.compile(_PRE + r"lösch(?:e)?\s+(?:die\s+(?P<k1>aufgabe|notiz)|den\s+(?P<k2>termin)|das\s+(?P<k3>projekt))\s+(?P<x>.+)$", re.I | re.S)),
    ("list", re.compile(_PRE + r"(?:was\s+steht|was\s+hab(?:e)?\s+ich|was\s+liegt|was\s+muss\s+ich|welche\s+(?:aufgaben|termine)|zeig(?:e)?\s+(?:mir\s+)?(?:meine\s+)?(?:aufgaben|termine|to-?dos?))\b(?P<x>.*)$", re.I | re.S)),
]
_HINT = re.compile(r"\b(?:erinner\w*|aufgabe\w*|termin\w*|notiz\w*|projekt\w*|to-?dos?|erledigt|verschieb\w*|abgabe|deadline)\b|\bmuss\b.*\bbis\b", re.I)
_QUESTION = re.compile(r"^\s*(?:wann|wo|was|welche[mnrs]?|wie|wer|habe?\s+ich|gibt\s+es|ist|sind)\b.*\?\s*$", re.I | re.S)


def parse_command(message: str, now: dt.datetime) -> Optional[dict]:
    """A planner command in a chat message, or None for ordinary chat."""
    text = spell(message.strip())
    for kind, pattern in _COMMANDS:
        m = pattern.match(text)
        if not m:
            continue
        groups = {k: v for k, v in m.groupdict().items() if v is not None}
        x = groups.get("x") or groups.get("y") or ""
        if kind == "task" and groups.get("z"):
            x += " " + groups["z"]
        if kind == "project":
            x = groups.get("x") or groups.get("y") or groups.get("z") or ""
            name = clean_title(x)
            return {"action": "project", "name": name} if name else None
        if kind == "note":
            project, body = take_project(x)
            body = re.sub(r"^[\s:,;-]+", "", body).strip()
            return {"action": "note", "body": body, "project": project} if body else None
        if kind == "delete":
            what = "task" if groups.get("k1", "").lower() == "aufgabe" else "note" if groups.get("k1") else "event" if groups.get("k2") else "project"
            return {"action": "delete", "kind": what, "query": clean_title(x)}
        if kind == "done":
            x = groups.get("x") or groups.get("y") or groups.get("z") or ""
            title = clean_title(x)
            return {"action": "done", "query": title} if title else None
        if kind == "move":
            day, clock, _ = parse_when(groups["w"], now)
            if day is None:
                return None
            return {"action": "move", "query": clean_title(x), "date": day.isoformat(), "time": clock}
        if kind == "list":
            return {"action": "list", **list_range(x, now)}
        project, x = take_project(x)
        day, clock, rest = parse_when(x, now)
        title = clean_title(rest)
        base = {"title": title, "project": project, "date": day.isoformat() if day else None, "time": clock}
        if kind == "event":
            return {"action": "event", **base}
        if kind == "remind":
            # "Erinner mich daran" without saying what: the model reads the conversation.
            return {"action": "remind", **base, "needs_context": not title}
        return {"action": "task", **base}
    return None


def needs_model(message: str) -> bool:
    """Planner words but no clear command: let the model decide. Plain questions go to the chat."""
    message = spell(message)
    return bool(_HINT.search(message)) and not _QUESTION.match(message)


def list_range(text: str, now: dt.datetime) -> dict:
    today = now.date()
    low = spell(text).lower()
    if "morgen" in low and "übermorgen" not in low:
        start = end = today + dt.timedelta(days=1)
        label = "morgen"
    elif "heute" in low:
        start = end = today
        label = "heute"
    elif "nächste woche" in low or "kommende woche" in low:
        start = today + dt.timedelta(days=7 - today.weekday())
        end = start + dt.timedelta(days=6)
        label = "nächste Woche"
    elif "woche" in low:
        start, end = today, today + dt.timedelta(days=6 - today.weekday())
        label = "diese Woche"
    else:
        start, end = today, today + dt.timedelta(days=6)
        label = "in den nächsten 7 Tagen"
    return {"start": start.isoformat(), "end": end.isoformat(), "label": label}


def parse_model_answer(answer: str) -> Optional[dict]:
    try:
        data = json.loads(answer)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    action = str(data.get("aktion") or "keine").lower()
    if action not in {"aufgabe", "termin", "notiz", "erledigt"}:
        return None

    def text(key, limit=200):
        value = data.get(key)
        return value.strip()[:limit] if isinstance(value, str) and value.strip() and value.strip().lower() != "null" else None

    day, clock = text("datum", 10), text("uhrzeit", 5)
    try:
        day = dt.date.fromisoformat(day).isoformat() if day else None
    except ValueError:
        day = None
    if clock and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", clock):
        clock = None
    title = clean_title(text("titel") or "")
    found = {"action": {"aufgabe": "task", "termin": "event", "notiz": "note", "erledigt": "done"}[action],
             "title": title, "date": day, "time": clock, "project": text("projekt", 80), "ask": text("rueckfrage", 300)}
    if found["action"] == "note":
        found["body"] = title
    if found["action"] == "done":
        found["query"] = title
    return found


def model_prompt(now: dt.datetime) -> str:
    return LEARN_PROMPT.format(today=now.date().isoformat(), weekday=WEEKDAYS[now.weekday()].capitalize(), time=now.strftime("%H:%M"))


# reminders ----------------------------------------------------------------------------------------
def _at(day: Optional[str], clock: Optional[str]) -> Optional[dt.datetime]:
    if not day:
        return None
    try:
        return dt.datetime.fromisoformat(f"{day}T{clock or '00:00'}")
    except ValueError:
        return None


def task_reminder(row, morning: str) -> Optional[dt.datetime]:
    if row["done_at"]:
        return None
    if row["snooze_until"]:
        return dt.datetime.fromisoformat(row["snooze_until"])
    if row["remind_at"]:
        return dt.datetime.fromisoformat(row["remind_at"])
    return _at(row["due_date"], row["due_time"] or morning)


def event_reminder(row, morning: str, lead_min: int = EVENT_LEAD_MIN) -> Optional[dt.datetime]:
    if row["snooze_until"]:
        return dt.datetime.fromisoformat(row["snooze_until"])
    if row["time"]:
        start = _at(row["date"], row["time"])
        lead = row["remind_before"] if row["remind_before"] is not None else lead_min
        return start - dt.timedelta(minutes=lead) if start else None
    return _at(row["date"], morning)


def due_reminders(con: sqlite3.Connection, now: dt.datetime, morning: str, lead_min: int = EVENT_LEAD_MIN,
                  channel: str = "pc") -> dict:
    """Reminders whose time has come and that this channel did not deliver yet; very old ones are dropped."""
    due, missed, stale = [], [], []
    pc = channel == "pc"
    shown = "" if not pc else " AND reminded_at IS NULL"
    rows = [("task", r, task_reminder(r, morning)) for r in con.execute("SELECT * FROM plan_tasks WHERE done_at IS NULL" + shown)]
    # Outside calendars remind on the phone themselves.
    rows += [("event", r, event_reminder(r, morning, lead_min)) for r in con.execute("SELECT * FROM plan_events WHERE calendar IS NULL" + shown)]
    sent = set() if pc else {tuple(r) for r in con.execute("SELECT kind, item_id, at FROM plan_sent WHERE channel=?", (channel,))}
    for kind, row, at in rows:
        if at is None or at > now:
            continue
        if now - at > FORGET_AFTER:
            stale.append((kind, row["id"]))
            continue
        if (kind, row["id"], at.isoformat(timespec="minutes")) in sent:
            continue
        item = {"kind": kind, "id": row["id"], "title": row["title"], "at": at.isoformat(timespec="minutes"),
                "text": reminder_text(kind, row)}
        (missed if now - at > MISSED_AFTER else due).append(item)
    for kind, item_id in stale if pc else ():
        mark_reminded(con, kind, item_id, now)
    due.sort(key=lambda i: i["at"])
    missed.sort(key=lambda i: i["at"])
    return {"due": due, "missed": missed}


def reminder_text(kind: str, row) -> str:
    if kind == "event":
        when = f"{row['time']} Uhr" if row["time"] else "heute"
        return f"Termin {when}" + (f" · {row['place']}" if row["place"] else "")
    if row["due_time"]:
        return f"Fällig um {row['due_time']} Uhr"
    return "Heute fällig"


def table(kind: str) -> str:
    return {"task": "plan_tasks", "event": "plan_events"}[kind]


def mark_reminded(con: sqlite3.Connection, kind: str, item_id: int, now: dt.datetime) -> None:
    con.execute(f"UPDATE {table(kind)} SET reminded_at=? WHERE id=?", (now.isoformat(timespec="seconds"), item_id))


OTHER_CHANNELS = ("push", "telegram")


def close_everywhere(con: sqlite3.Connection, kind: str, item_id: int, now: dt.datetime, morning: str,
                     lead_min: int = EVENT_LEAD_MIN) -> None:
    """"Erledigt" on any channel: no channel shows this reminder again."""
    mark_reminded(con, kind, item_id, now)
    row = con.execute(f"SELECT * FROM {table(kind)} WHERE id=?", (item_id,)).fetchone()
    at = row and (task_reminder(row, morning) if kind == "task" else event_reminder(row, morning, lead_min))
    if at:
        item = {"kind": kind, "id": item_id, "at": at.isoformat(timespec="minutes")}
        for channel in OTHER_CHANNELS:
            mark_sent(con, channel, [item], now)


def mark_sent(con: sqlite3.Connection, channel: str, items: list[dict], now: dt.datetime) -> None:
    con.executemany("INSERT OR IGNORE INTO plan_sent(kind, item_id, channel, at, sent_at) VALUES(?,?,?,?,?)",
                    [(i["kind"], i["id"], channel, i["at"], now.isoformat(timespec="seconds")) for i in items])


def snooze(con: sqlite3.Connection, kind: str, item_id: int, until: dt.datetime) -> None:
    con.execute(f"UPDATE {table(kind)} SET snooze_until=?, reminded_at=NULL WHERE id=?", (until.isoformat(timespec="minutes"), item_id))


# formatting for chat replies ----------------------------------------------------------------------
def say_date(day: Optional[str], clock: Optional[str], today: dt.date) -> str:
    if not day:
        return "ohne Datum"
    d = dt.date.fromisoformat(day)
    if d == today:
        word = "heute"
    elif d == today + dt.timedelta(days=1):
        word = "morgen"
    elif d == today + dt.timedelta(days=2):
        word = "übermorgen"
    elif today < d <= today + dt.timedelta(days=6):
        word = WEEKDAYS[d.weekday()].capitalize()
    else:
        word = f"{WEEKDAYS[d.weekday()][:2].capitalize()}, {d.day}.{d.month}." + (f"{d.year}" if d.year != today.year else "")
    return word + (f", {clock} Uhr" if clock else "")


def best_match(rows: list, query: str, field: str = "title") -> Optional[sqlite3.Row]:
    """The row whose title fits the words best; None when nothing fits well enough."""
    wanted = _words(query)
    if not wanted:
        return None
    best, best_score = None, 0.0
    for row in rows:
        have = _words(row[field])
        if not have:
            continue
        hits = sum(1 for w in wanted if any(h.startswith(w[:5]) or w.startswith(h[:5]) for h in have))
        score = hits / len(wanted) + (0.01 if row[field].lower() == query.lower() else 0)
        if score > best_score:
            best, best_score = row, score
    return best if best_score >= 0.5 else None


_STOP = {"der", "die", "das", "den", "dem", "und", "mit", "für", "von", "ein", "eine", "einen", "mein", "meine", "termin", "aufgabe"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w{2,}", (text or "").lower()) if w not in _STOP}
