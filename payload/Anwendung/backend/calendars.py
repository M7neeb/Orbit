"""Outside calendars: iCloud over CalDAV, Google through its secret iCal address."""
from __future__ import annotations

import datetime as dt
import os
import uuid
import xml.etree.ElementTree as ET
from typing import Optional
from urllib.parse import urljoin

import httpx
import icalendar
import recurring_ical_events

from . import web

ICLOUD = "https://caldav.icloud.com"
TIMEOUT = 20
NS = {"d": "DAV:", "c": "urn:ietf:params:xml:ns:caldav", "a": "http://apple.com/ns/ical/"}
LOGIN_FAILED = "iCloud lehnt die Anmeldung ab. Prüf das App-Passwort."
NO_ANSWER = "iCloud antwortet gerade nicht."
CHANGED = "Der Termin wurde inzwischen auf einem anderen Gerät geändert. Versuch es nach dem nächsten Abgleich noch einmal."
DEFAULT_MINUTES = 60
ICS_BYTES = 10_000_000


class CalendarError(Exception):
    pass


class GoneError(CalendarError):
    """The appointment is not on the server any more (deleted on another device)."""


def base_url() -> str:
    return (os.environ.get("ORBIT_CALDAV_URL") or ICLOUD).rstrip("/")


# reading and writing iCal text --------------------------------------------------------------------
def _local(value, tz) -> tuple[str, Optional[str]]:
    if isinstance(value, dt.datetime):
        if value.tzinfo is not None:
            value = value.astimezone(tz).replace(tzinfo=None) if tz else value.astimezone().replace(tzinfo=None)
        return value.date().isoformat(), value.strftime("%H:%M")
    return value.isoformat(), None


def _calendar(text: str) -> icalendar.Calendar:
    try:
        return icalendar.Calendar.from_ical(text)
    except (ValueError, IndexError, KeyError) as e:
        raise CalendarError("Das ist kein lesbarer Kalender.") from e


def parse_ics(text: str, start: dt.date, end: dt.date, tz=None) -> list[dict]:
    """All appointments from `start` to `end` (local days), series expanded into single dates."""
    cal = _calendar(text)
    series = {str(ev.get("UID")) for ev in cal.walk("VEVENT") if ev.get("RRULE") or ev.get("RDATE") or ev.get("RECURRENCE-ID")}
    try:
        found = recurring_ical_events.of(cal).between(start - dt.timedelta(days=1), end + dt.timedelta(days=2))
    except Exception as e:  # the library raises many kinds on broken rules
        raise CalendarError("Das ist kein lesbarer Kalender.") from e
    events = []
    for ev in found:
        if str(ev.get("STATUS", "")).upper() == "CANCELLED" or "DTSTART" not in ev:
            continue
        day, clock = _local(ev.decoded("DTSTART"), tz)
        if not start.isoformat() <= day <= end.isoformat():
            continue
        uid = str(ev.get("UID") or "")
        recurring = uid in series
        title = " ".join(str(ev.get("SUMMARY") or "").split())
        events.append({"key": f"{uid}|{day}T{clock or ''}" if recurring else uid, "uid": uid, "title": title or "(ohne Titel)",
                       "date": day, "time": clock, "place": " ".join(str(ev.get("LOCATION") or "").split()), "recurring": recurring})
    events.sort(key=lambda e: (e["date"], e["time"] or "", e["title"]))
    return events


def _zone(tz):
    return tz or dt.datetime.now().astimezone().tzinfo


def _utc(day: str, clock: str, tz) -> dt.datetime:
    local = dt.datetime.fromisoformat(f"{day}T{clock}")
    if tz is None:
        return local.astimezone().astimezone(dt.timezone.utc)
    return local.replace(tzinfo=_zone(tz)).astimezone(dt.timezone.utc)


def make_ics(uid: str, title: str, day: str, clock: Optional[str], place: str, lead_min: int, morning: str, tz=None) -> str:
    """An appointment for iCloud with an alarm, so the iPhone reminds as ORBIT would."""
    cal = icalendar.Calendar()
    cal.add("prodid", "-//ORBIT//DE")
    cal.add("version", "2.0")
    ev = icalendar.Event()
    ev.add("uid", uid)
    ev.add("dtstamp", dt.datetime.now(dt.timezone.utc))
    ev.add("summary", title)
    if place:
        ev.add("location", place)
    alarm = icalendar.Alarm()
    alarm.add("action", "DISPLAY")
    alarm.add("description", title)
    if clock:
        begin = _utc(day, clock, tz)
        ev.add("dtstart", begin)
        ev.add("dtend", begin + dt.timedelta(minutes=DEFAULT_MINUTES))
        alarm.add("trigger", dt.timedelta(minutes=-int(lead_min)))
    else:
        first = dt.date.fromisoformat(day)
        ev.add("dtstart", first)
        ev.add("dtend", first + dt.timedelta(days=1))
        hours, minutes = (int(x) for x in morning.split(":"))
        alarm.add("trigger", dt.timedelta(hours=hours, minutes=minutes))
    ev.add_component(alarm)
    cal.add_component(ev)
    return cal.to_ical().decode()


def moved_ics(text: str, day: str, clock: Optional[str], tz=None, title: Optional[str] = None, place: Optional[str] = None) -> str:
    """The same appointment at a new time (and, if given, with a new title or place)."""
    cal = _calendar(text)
    for ev in cal.walk("VEVENT"):
        if ev.get("RECURRENCE-ID"):
            continue
        begin = ev.decoded("DTSTART")
        if "DTEND" in ev:
            length = ev.decoded("DTEND") - begin
        elif "DURATION" in ev:
            length = ev.decoded("DURATION")
        else:
            length = dt.timedelta(minutes=DEFAULT_MINUTES) if isinstance(begin, dt.datetime) else dt.timedelta(days=1)
        for key in ("DTSTART", "DTEND", "DURATION"):
            ev.pop(key, None)
        if clock:
            if not isinstance(begin, dt.datetime):
                length = dt.timedelta(minutes=DEFAULT_MINUTES)
            new = _utc(day, clock, tz)
        else:
            if isinstance(begin, dt.datetime):
                length = dt.timedelta(days=1)
            new = dt.date.fromisoformat(day)
        ev.add("dtstart", new)
        ev.add("dtend", new + length)
        if title is not None:
            ev.pop("SUMMARY", None)
            ev.add("summary", title)
        if place is not None:
            ev.pop("LOCATION", None)
            if place:
                ev.add("location", place)
        ev.pop("DTSTAMP", None)
        ev.add("dtstamp", dt.datetime.now(dt.timezone.utc))
        sequence = int(ev.get("SEQUENCE", 0)) + 1
        ev.pop("SEQUENCE", None)
        ev.add("sequence", sequence)
        break
    return cal.to_ical().decode()


def new_uid() -> str:
    return f"orbit-{uuid.uuid4()}"


# CalDAV -------------------------------------------------------------------------------------------
def _request(method: str, url: str, user: str, password: str, body: str = "", headers: Optional[dict] = None) -> httpx.Response:
    try:
        response = httpx.request(method, url, content=body.encode() if body else None, auth=(user, password), timeout=TIMEOUT,
                                 headers={"Content-Type": "application/xml; charset=utf-8", **(headers or {})})
    except httpx.HTTPError as e:
        raise CalendarError(NO_ANSWER) from e
    if response.status_code == 401:
        raise CalendarError(LOGIN_FAILED)
    if response.status_code == 412:
        raise CalendarError(CHANGED)
    if response.status_code == 403:
        raise CalendarError("In diesen Kalender darf ORBIT nicht schreiben.")
    if response.status_code >= 500:
        raise CalendarError(NO_ANSWER)
    if response.status_code == 404:
        raise GoneError("Diesen Termin gibt es in iCloud nicht mehr.")
    if response.status_code >= 400:
        raise CalendarError(f"iCloud hat das abgelehnt (HTTP {response.status_code}).")
    return response


def _xml(response: httpx.Response) -> ET.Element:
    try:
        return ET.fromstring(response.content)
    except ET.ParseError as e:
        raise CalendarError(NO_ANSWER) from e


def _propfind(url: str, user: str, password: str, props: str, depth: str = "0") -> ET.Element:
    body = f'<?xml version="1.0"?><d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/"><d:prop>{props}</d:prop></d:propfind>'
    return _xml(_request("PROPFIND", url, user, password, body, {"Depth": depth}))


def _href(root: ET.Element, path: str, base: str) -> str:
    found = root.find(f".//{path}/d:href", NS)
    if found is None or not (found.text or "").strip():
        raise CalendarError("iCloud hat keinen Kalender gefunden.")
    return urljoin(base, found.text.strip())


def discover(user: str, password: str) -> list[dict]:
    """The account's calendars that hold appointments (reminder lists are left out)."""
    root_url = base_url() + "/"
    principal = _href(_propfind(root_url, user, password, "<d:current-user-principal/>"), "d:current-user-principal", root_url)
    home = _href(_propfind(principal, user, password, "<c:calendar-home-set/>"), "c:calendar-home-set", principal)
    listing = _propfind(home, user, password, "<d:resourcetype/><d:displayname/><a:calendar-color/><c:supported-calendar-component-set/>"
                        "<d:current-user-privilege-set/>", depth="1")
    found = []
    for entry in listing.findall("d:response", NS):
        if entry.find(".//d:resourcetype/c:calendar", NS) is None:
            continue
        comps = [c.get("name") for c in entry.findall(".//c:supported-calendar-component-set/c:comp", NS)]
        if comps and "VEVENT" not in comps:
            continue
        rights = entry.find(".//d:current-user-privilege-set", NS)
        writable = rights is None or any(rights.find(f".//d:privilege/d:{p}", NS) is not None for p in ("write", "write-content", "all"))
        color = (entry.findtext(".//a:calendar-color", "", NS) or "").strip()[:7]
        found.append({"href": urljoin(home, entry.findtext("d:href", "", NS).strip()),
                      "name": (entry.findtext(".//d:displayname", "", NS) or "").strip() or "Kalender",
                      "color": color if len(color) == 7 and color.startswith("#") else "", "writable": writable})
    return found


def fetch_events(href: str, user: str, password: str, start: dt.date, end: dt.date, tz=None) -> list[dict]:
    span = (f'start="{start:%Y%m%d}T000000Z" end="{end + dt.timedelta(days=2):%Y%m%d}T000000Z"')
    body = ('<?xml version="1.0"?><c:calendar-query xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav">'
            '<d:prop><d:getetag/><c:calendar-data/></d:prop><c:filter><c:comp-filter name="VCALENDAR"><c:comp-filter name="VEVENT">'
            f'<c:time-range {span}/></c:comp-filter></c:comp-filter></c:filter></c:calendar-query>')
    listing = _xml(_request("REPORT", href, user, password, body, {"Depth": "1"}))
    events = []
    for entry in listing.findall("d:response", NS):
        data = entry.findtext(".//c:calendar-data", "", NS)
        if not data.strip():
            continue
        where = urljoin(href, entry.findtext("d:href", "", NS).strip())
        etag = (entry.findtext(".//d:getetag", "", NS) or "").strip()
        try:
            found = parse_ics(data, start, end, tz)
        except CalendarError:
            continue  # one broken appointment does not hide the others
        events += [{**ev, "href": where, "etag": etag} for ev in found]
    return events


def event_href(calendar_href: str, uid: str) -> str:
    return calendar_href.rstrip("/") + "/" + uid + ".ics"


def put_event(href: str, user: str, password: str, ics: str, etag: Optional[str] = None) -> Optional[str]:
    """Writes one appointment; without an ETag only a new one, with one only if nobody changed it meanwhile."""
    response = _request("PUT", href, user, password, ics, {"Content-Type": "text/calendar; charset=utf-8",
                                                           **({"If-Match": etag} if etag else {"If-None-Match": "*"})})
    return response.headers.get("etag")


def get_event(href: str, user: str, password: str) -> tuple[str, str]:
    response = _request("GET", href, user, password)
    return response.text, response.headers.get("etag", "")


def delete_event(href: str, user: str, password: str, etag: Optional[str] = None) -> None:
    try:
        _request("DELETE", href, user, password, headers={"If-Match": etag} if etag else None)
    except GoneError:
        pass  # deleted elsewhere already, which is what was wanted


# Google -------------------------------------------------------------------------------------------
def ics_address(url: str) -> str:
    url = url.strip()
    return "https://" + url[len("webcal://"):] if url.lower().startswith("webcal://") else url


def read_ics_url(url: str) -> str:
    try:
        _, text = web.fetch(ics_address(url), max_bytes=ICS_BYTES)
    except web.WebError as e:
        raise CalendarError(f"Der Kalender lädt nicht: {e}") from e
    if "BEGIN:VCALENDAR" not in text[:2000]:
        raise CalendarError("Unter dieser Adresse liegt kein Kalender.")
    return text
