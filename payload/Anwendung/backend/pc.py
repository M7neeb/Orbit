"""PC commands from the chat: the fixed list of actions, the German wording for them, and which ones ask first.

Only actions in ACTIONS ever run. A model answer is checked against the list before anything happens.
"""
from __future__ import annotations

import json
import ntpath
import posixpath
import re
from pathlib import PurePath, PureWindowsPath
from typing import Callable, Mapping, Optional
from urllib.parse import urlsplit

from . import planner as plan

SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "wikipedia": "https://de.wikipedia.org",
    "netflix": "https://www.netflix.com", "twitch": "https://www.twitch.tv", "reddit": "https://www.reddit.com",
    "github": "https://github.com", "amazon": "https://www.amazon.de", "gmail": "https://mail.google.com",
    "whatsapp": "https://web.whatsapp.com", "instagram": "https://www.instagram.com",
}


def _text(value) -> bool:
    return isinstance(value, str) and 0 < len(value.strip()) <= 300 and not re.search(r"[\x00-\x1f\x7f]", value)


def _url(value) -> bool:
    if not isinstance(value, str) or len(value) > 2000 or re.search(r"\s", value):
        return False
    parts = urlsplit(value)
    return parts.scheme in ("http", "https") and bool(parts.netloc)


def _one_of(*allowed: str) -> Callable:
    return lambda value: value in allowed


def _index(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 1000


def _percent(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 100


ACTIONS: dict[str, dict[str, Callable]] = {
    "open_app": {"name": _text},
    "open_site": {"url": _url},
    "find_files": {"query": _text},
    "open_found": {"index": _index},
    "volume": {"mode": _one_of("up", "down", "mute", "unmute", "set"), "value": _percent},
    "media": {"key": _one_of("playpause", "next", "prev")},
    "screenshot": {},
    "power": {"mode": _one_of("shutdown", "restart", "sleep", "signout")},
    "cancel_power": {},
    "close_app": {"name": _text},
    "delete_path": {"path": _text},
    "move_path": {"path": _text, "to": _text},
    "rename_path": {"path": _text, "to": _text},
    "install": {"name": _text},
}
OPTIONAL = {("volume", "value")}
ALWAYS_ASK = {"power", "close_app", "install"}
PATH_ACTIONS = {"delete_path", "move_path", "rename_path"}

_PC = r"(?:pc|computer|rechner)"
_DOWN = r"(?:herunter|runter)"
_OBJ = r"(?:die |den |das )?(?:datei|ordner)"
_PATH = r"[a-z]:\\\S.*|[a-z]:\\"
_FIXED: list[tuple[str, dict]] = [
    (rf"(?:brich|breche?) (?:das |den )?(?:{_DOWN}fahren|neustart)(?: ab)?|nicht {_DOWN}fahren|nicht neu starten|"
     rf"{_DOWN}fahren abbrechen", {"action": "cancel_power"}),
    (rf"(?:fahre?) (?:den )?{_PC} {_DOWN}|{_PC} {_DOWN}fahren|{_DOWN}fahren", {"action": "power", "mode": "shutdown"}),
    (rf"starte? (?:den )?{_PC} neu|{_PC} neu starten|neustart", {"action": "power", "mode": "restart"}),
    (rf"ruhezustand|energiesparmodus|(?:leg|schick)e? (?:den )?{_PC} schlafen", {"action": "power", "mode": "sleep"}),
    (r"melde? mich ab|(?:von windows )?abmelden", {"action": "power", "mode": "signout"}),
    (r"(?:(?:mach|nimm|erstell)e? (?:einen |ein )?)?(?:screenshot|bildschirmfoto)", {"action": "screenshot"}),
    (r"(?:(?:mach|dreh)e? )?(?:es |den ton |die musik )?lauter", {"action": "volume", "mode": "up"}),
    (r"(?:(?:mach|dreh)e? )?(?:es |den ton |die musik )?leiser", {"action": "volume", "mode": "down"}),
    (r"ton aus|stumm(?:schalten)?|mute", {"action": "volume", "mode": "mute"}),
    (r"ton (?:wieder )?an|stumm aus", {"action": "volume", "mode": "unmute"}),
    (r"pause|musik (?:pausieren|anhalten|stoppen)|musik weiter|spiele? (?:die )?musik(?: weiter)?",
     {"action": "media", "key": "playpause"}),
    (r"nächste[sr]? (?:lied|song|titel)|lied überspringen", {"action": "media", "key": "next"}),
    (r"(?:vorherige[sr]?|vorige[sr]?|letzte[sr]?) (?:lied|song|titel)", {"action": "media", "key": "prev"}),
]
_VOLUME_SET = re.compile(r"(?:lautstärke|lautstaerke|ton) auf (\d{1,3}) ?(?:%|prozent)?", re.I)
_DELETE = re.compile(rf"(?:lösch|lösche|entfern|entferne) (?:{_OBJ} (.+)|({_PATH}))", re.I)
_MOVE = re.compile(rf"verschiebe? (?:{_OBJ} (.+?)|({_PATH}?)) nach (.+)", re.I)
_RENAME = re.compile(rf"benenne? (?:{_OBJ} )?(.+?) um in (.+)", re.I)
_FIND = re.compile(r"(?:suche?|finde?) (?:nach )?(?:der |die )?datei (.+)|wo ist (?:die datei )?(\S+\.\w{1,5})", re.I)
_CLOSE = re.compile(r"(?:schließe?|schliesse?|beende) (.+)", re.I)
_INSTALL = re.compile(r"installiere? (.+)", re.I)
_GOTO = re.compile(r"(?:geh|gehe) (?:auf|zu) (.+)", re.I)
_OPEN = re.compile(r"(?:öffne|starte?) (.+)|mache? (.+) auf", re.I)
_DOMAIN = re.compile(r"[\w-]+(?:\.[\w-]+)+(?:/\S*)?", re.I)
_PC_WORDS = re.compile(r"\b(?:öffne\w*|aufmachen|starte\w*|lauter|leiser|lautstärke\w*|musik|lied|song|screenshot|bildschirmfoto|"
                       r"herunterfahren|runterfahren|neustart|installier\w*|schlie(?:ß|ss)\w*|datei\w*|ordner|programm\w*|app)\b", re.I)


def _clean(message: str) -> str:
    text = plan.spell(message).strip().rstrip("?!. ")
    text = re.sub(r"\b(?:bitte|mal)\b", " ", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def _site(target: str) -> Optional[str]:
    if _url(target):
        return target
    key = target.lower()
    if key in SITES:
        return SITES[key]
    if _DOMAIN.fullmatch(target):
        return "https://" + target
    return None


def parse(message: str) -> Optional[dict]:
    text = _clean(message)
    if not text:
        return None
    # These need "Datei", "Ordner" or a drive path, so planner words like "verschieb" cannot collide.
    if found := _DELETE.fullmatch(text):
        return {"action": "delete_path", "path": (found[1] or found[2]).strip()}
    if found := _MOVE.fullmatch(text):
        return {"action": "move_path", "path": (found[1] or found[2]).strip(), "to": found[3].strip()}
    if found := _RENAME.fullmatch(text):
        return {"action": "rename_path", "path": found[1].strip(), "to": found[2].strip()}
    if found := _FIND.fullmatch(text):
        return {"action": "find_files", "query": (found[1] or found[2]).strip()}
    if plan._HINT.search(text):
        return None
    for pattern, action in _FIXED:
        if re.fullmatch(pattern, text, re.I):
            return dict(action)
    found = _VOLUME_SET.fullmatch(text)
    if found:
        value = int(found[1])
        return {"action": "volume", "mode": "set", "value": value} if value <= 100 else None
    if found := _CLOSE.fullmatch(text):
        return {"action": "close_app", "name": found[1].strip()}
    if found := _INSTALL.fullmatch(text):
        return {"action": "install", "name": found[1].strip()}
    if found := _GOTO.fullmatch(text):
        url = _site(found[1].strip())
        return {"action": "open_site", "url": url} if url else None
    if found := _OPEN.fullmatch(text):
        target = (found[1] or found[2]).strip()
        url = _site(target)
        return {"action": "open_site", "url": url} if url else {"action": "open_app", "name": target}
    return None


def needs_model(message: str) -> bool:
    """PC words without a clear command: the model picks one action from the list."""
    text = plan.spell(message)
    return bool(_PC_WORDS.search(text)) and not plan._HINT.search(text) and parse(message) is None


def model_prompt() -> str:
    lines = [
        "Du übersetzt einen Wunsch des Nutzers in genau eine PC-Aktion von ORBIT. Antworte nur mit JSON.",
        'Erlaubt sind nur diese Aktionen (Feld "action" plus genau die genannten Felder):',
        '- open_app: name (Programmname) · open_site: url (https://...) · find_files: query (Dateiname)',
        '- volume: mode = up | down | mute | unmute | set, bei set auch value (0 bis 100) · media: key = playpause | next | prev',
        '- screenshot · power: mode = shutdown | restart | sleep | signout · cancel_power',
        '- close_app: name · delete_path: path · move_path: path, to · rename_path: path, to · install: name',
        'Passt nichts davon, antworte {"action": "none"}.',
        'Beispiel: "mach die Musik leiser" -> {"action": "volume", "mode": "down"}',
    ]
    return "\n".join(lines)


def parse_model_answer(answer: str) -> Optional[dict]:
    try:
        data = json.loads(answer)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("action") not in ACTIONS:
        return None
    name = data["action"]
    args = {k: v for k, v in data.items() if k != "action"}
    spec = ACTIONS[name]
    if set(args) - set(spec):
        return None
    for key, check in spec.items():
        if key not in args:
            if (name, key) in OPTIONAL:
                continue
            return None
        if not check(args[key]):
            return None
    if name == "volume" and (args["mode"] == "set") != ("value" in args):
        return None
    return {"action": name, **args}


def _norm(path: PurePath) -> PurePath:
    joiner = ntpath if isinstance(path, PureWindowsPath) else posixpath
    return type(path)(joiner.normpath(str(path)))


def _within(path: PurePath, base: PurePath) -> bool:
    windows = isinstance(path, PureWindowsPath)
    have = [p.lower() if windows else p for p in _norm(path).parts]
    want = [p.lower() if windows else p for p in _norm(base).parts]
    return have[:len(want)] == want


def orbit_area(root: PurePath, system_drive: str) -> PurePath:
    """Where ORBIT may change files without asking: its own drive, or only its folder when that is the system drive."""
    if isinstance(root, PureWindowsPath) and root.drive:
        if root.drive.lower() == system_drive.lower().rstrip("\\/"):
            return root
        return type(root)(root.drive + "\\")
    return root


def forbidden(path: PurePath, env: Mapping[str, str]) -> bool:
    path = _norm(path)
    if path.anchor and len(path.parts) <= 1:
        return True
    for key in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData"):
        if env.get(key) and _within(path, type(path)(env[key])):
            return True
    return False


def is_risky(action: dict, area: PurePath) -> bool:
    name = action["action"]
    if name in ALWAYS_ASK:
        return True
    if name not in PATH_ACTIONS:
        return False
    paths = [action["path"]] + ([action["to"]] if name == "move_path" else [])
    for raw in paths:
        path = type(area)(raw)
        if not path.is_absolute() or not _within(path, area):
            return True
    return False


def describe(action: dict) -> str:
    name = action["action"]
    if name == "power":
        return {"shutdown": "PC in 30 Sekunden herunterfahren?", "restart": "PC in 30 Sekunden neu starten?",
                "sleep": "PC in den Ruhezustand schicken?", "signout": "Von Windows abmelden?"}[action["mode"]]
    if name == "close_app":
        return f"„{action['name']}“ schließen? Was nicht gespeichert ist, geht verloren."
    if name == "delete_path":
        return f"„{action['path']}“ in den Papierkorb legen?"
    if name == "move_path":
        return f"„{action['path']}“ nach „{action['to']}“ verschieben?"
    if name == "rename_path":
        return f"„{action['path']}“ in „{action['to']}“ umbenennen?"
    if name == "install":
        return f"„{action['name']}“ mit winget installieren?"
    return "Ausführen?"


def split_path(path: str) -> tuple[str, str]:
    """Folder and name of a Windows or posix path, whichever system ORBIT runs on."""
    cut = max(path.rfind("\\"), path.rfind("/"))
    folder = path[:cut]
    if not folder or folder.endswith(":"):
        folder = path[:cut + 1]
    return folder, path[cut + 1:]
