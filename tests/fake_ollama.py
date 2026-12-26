"""Small stand-in for the Ollama API so tests run without a model or a GPU.

Besides the real endpoints it has /test/* endpoints that let a test put the fake into a given state
(for example "another program has a model loaded").
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import re
from email.parser import BytesParser
from email.policy import default as email_policy

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

MODELS = {"testmodell:latest": 8_000_000_000, "grossmodell:latest": 20_000_000_000}
app = FastAPI()
state = {"loaded": {}, "vram_share": 1.0, "unloads": [], "chats": [], "dev_answer": None, "dev_delay": 0,
         "facts": [], "plan": None, "pc": None, "web": None, "web_asks": 0, "searches": [], "search_status": 200,
         "search_results": [], "pages": {}, "weather_asks": [], "plan_asks": 0, "prompts": [], "last_messages": [], "embed_missing": False, "embeds": 0, "pulls": [],
         "pushes": [], "push_status": {}, "tg_token": None, "tg_updates": [], "tg_calls": [], "tg_status": 200,
         "mail_intent": None, "mail_asks": 0, "draft": None, "drafts": [],
         "untis": None, "github_zips": {}, "skill": None, "skill_asks": 0, "skill_step": None, "skill_steps": 0, "api_calls": [],
         "no_tools": False, "tool_calls": None, "last_body": None}
# A few words that mean the same, so "search by meaning" can be tested without a real embedding model.
SAME_MEANING = {"prüfung": "klausur", "prüfungen": "klausur", "klausuren": "klausur", "test": "klausur", "espresso": "kaffee"}


def vector(text: str) -> list[float]:
    values = [0.0] * 64
    for word in re.findall(r"\w{3,}", text.lower()):
        word = SAME_MEANING.get(word, word)
        values[int(hashlib.md5(word.encode()).hexdigest(), 16) % 64] += 1.0
    return values


@app.post("/api/embed")
async def embed(body: dict):
    from fastapi.responses import JSONResponse
    if state["embed_missing"]:
        return JSONResponse({"error": f"model \"{body.get('model')}\" not found, try pulling it first"}, status_code=404)
    texts = body["input"] if isinstance(body["input"], list) else [body["input"]]
    state["embeds"] += len(texts)
    return {"model": body.get("model"), "embeddings": [vector(t) for t in texts]}


@app.post("/api/pull")
async def pull(body: dict):
    state["pulls"].append(body.get("model"))
    state["embed_missing"] = False
    return {"status": "success"}


@app.get("/api/version")
async def version():
    return {"version": "0.0.0-test"}


@app.get("/api/tags")
async def tags():
    return {"models": [{"name": n, "size": s} for n, s in MODELS.items()]}


@app.get("/api/ps")
async def ps():
    return {"models": [{"name": n, "size": s, "size_vram": int(s * state["vram_share"])} for n, s in state["loaded"].items()]}


@app.post("/api/generate")
async def generate(body: dict):
    if body.get("keep_alive") == 0:
        state["loaded"].pop(body.get("model"), None)
        state["unloads"].append(body.get("model"))
    return {"done": True}


@app.post("/api/chat")
async def chat(body: dict):
    model = body.get("model")
    if body.get("tools") and state["no_tools"]:
        return JSONResponse({"error": f"registry.ollama.ai/library/{model} does not support tools"}, status_code=400)
    state["last_body"] = body
    state["chats"].append({"model": model, "loaded_before": sorted(state["loaded"]), "num_ctx": body.get("options", {}).get("num_ctx")})
    state["loaded"][model] = MODELS.get(model, 1)
    last = body["messages"][-1]["content"].split("</notes>\n\n")[-1]
    prefix = "Antwort auf: "
    system = body["messages"][0]["content"] if body["messages"][0]["role"] == "system" else ""
    state["prompts"].append(system)
    if body.get("format") != "json":
        state["last_messages"] = [m["content"] for m in body["messages"]]
    if body.get("format") == "json" and "ORBIT-Langzeitgedächtnis" in system:
        await asyncio.sleep(state["dev_delay"])
        prefix, last = "", json.dumps({"fakten": state["facts"]})
    elif body.get("format") == "json" and "ORBIT-Planer" in system:
        state["plan_asks"] += 1
        state["plan_messages"] = [m["content"] for m in body["messages"]]
        prefix, last = "", json.dumps(state["plan"] or {"aktion": "keine"})
    elif body.get("format") == "json" and "ORBIT-Websuche" in system:
        state["web_asks"] += 1
        prefix, last = "", json.dumps(state["web"] or {"suche": False})
    elif body.get("format") == "json" and "ORBIT-Mail:" in system:
        state["mail_asks"] += 1
        prefix, last = "", json.dumps(state["mail_intent"] or {"aktion": "keine"})
    elif body.get("format") == "json" and "ORBIT-Entwurf:" in system:
        state["drafts"].append([m["content"] for m in body["messages"]])
        prefix, last = "", json.dumps(state["draft"] or {"betreff": "Kurze Nachricht", "text": "Hallo,\n" + last.split("Wunsch: ", 1)[-1].split("\n")[0] + "\nMuneeb"})
    elif body.get("format") == "json" and "ORBIT-Skill-Schritt" in system:
        state["skill_steps"] += 1
        prefix, last = "", json.dumps(state["skill_step"] or {})
    elif body.get("format") == "json" and "ORBIT-Skill:" in system:
        state["skill_asks"] += 1
        prefix, last = "", json.dumps(state["skill"] or {"skill": None})
    elif body.get("format") == "json" and "PC-Aktion von ORBIT" in system:
        prefix, last = "", json.dumps(state["pc"] or {"action": "none"})
    elif body.get("format") == "json":
        # Self-development asks for JSON: answer with what the test set up, after "thinking" a while.
        await asyncio.sleep(state["dev_delay"])
        if state["dev_answer"] is not None:
            prefix, last = "", json.dumps(state["dev_answer"])

    if body.get("tools") and state["tool_calls"] and body["messages"][-1]["role"] != "tool":
        calls = [{"function": {"name": name, "arguments": arguments}} for name, arguments in state["tool_calls"]]
        return StreamingResponse(iter([json.dumps({"message": {"content": "", "tool_calls": calls}, "done": True, "done_reason": "stop"}) + "\n"]), media_type="application/x-ndjson")

    def stream():
        for part in (prefix, last):
            yield json.dumps({"message": {"content": part}, "done": False}) + "\n"
        yield json.dumps({"message": {"content": ""}, "done": True, "done_reason": "stop"}) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


@app.post("/v1/chat/completions")
async def openai_chat(body: dict, request: Request):
    """Any other program with an OpenAI-style address, such as LM Studio."""
    state["api_calls"].append({"key": request.headers.get("authorization"), "body": body})

    def lines():
        for piece in ("Other program: ", str(body["messages"][-1]["content"])):
            yield "data: " + json.dumps({"choices": [{"delta": {"content": piece}}]}) + "\n\n"
        yield "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}) + "\n\ndata: [DONE]\n\n"

    return StreamingResponse(lines(), media_type="text/event-stream")


@app.get("/search")
async def web_search(q: str):
    """Stands in for DuckDuckGo."""
    state["searches"].append(q)
    if state["search_status"] != 200:
        return Response(status_code=state["search_status"])
    return state["search_results"]


@app.get("/pages/{name}")
async def web_page(name: str):
    page = state["pages"].get(name)
    if page is None:
        return Response("nicht da", status_code=404)
    if page.get("redirect"):
        return Response(status_code=302, headers={"Location": page["redirect"]})
    return Response(page.get("html", ""), status_code=page.get("status", 200), media_type="text/html")


FORECAST = {"current": {"time": "2026-12-04T09:00", "temperature_2m": 5.4, "weather_code": 2},
            "daily": {"time": [], "weather_code": [2, 61, 0, 3, 71, 95, 45], "temperature_2m_max": [8.2, 9.4, 6.0, 5.1, 1.2, 7.7, 4.0],
                      "temperature_2m_min": [2.6, 4.1, -1.4, 0.2, -3.5, 3.0, 1.0], "precipitation_probability_max": [20, 80, 0, 10, 60, 90, 5],
                      "precipitation_sum": [0.0, 6.2, 0.0, 0.0, 2.0, 12.5, 0.0]}}


@app.get("/weather/v1/forecast")
async def weather_forecast(latitude: float, longitude: float):
    """Stands in for Open-Meteo; the days start today, whatever today is."""
    import datetime as dt
    state["weather_asks"].append([latitude, longitude])
    today = dt.date.today()
    data = json.loads(json.dumps(FORECAST))
    data["daily"]["time"] = [(today + dt.timedelta(days=i)).isoformat() for i in range(7)]
    return data


@app.get("/geo/v1/search")
async def geocode(name: str):
    places = {"hamburg": ("Hamburg", 53.55, 9.99), "rom": ("Rom", 41.89, 12.48)}
    found = places.get(name.lower())
    return {"results": [{"name": found[0], "latitude": found[1], "longitude": found[2], "country": "Deutschland"}]} if found else {}


def fresh_caldav() -> dict:
    return {"user": "muneeb@icloud.com", "password": "abcd-efgh-ijkl-mnop", "down": False, "calls": [], "fail_put": False, "garbage": False, "slow": 0, "lose_put_answer": False,
            "calendars": {"home": {"name": "Privat", "color": "#34AADCFF", "comp": ["VEVENT"], "write": True, "events": {}},
                          "work": {"name": "Schule", "color": "#FF2968FF", "comp": ["VEVENT"], "write": True, "events": {}},
                          "tasks": {"name": "Erinnerungen", "color": "#CC73E1FF", "comp": ["VTODO"], "write": True, "events": {}},
                          "shared": {"name": "Familie", "color": "#FFCC00FF", "comp": ["VEVENT"], "write": False, "events": {}}},
            "ics": {}}


state["caldav"] = fresh_caldav()
DAV = 'xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/"'


def multistatus(parts: list[str]) -> Response:
    body = f'<?xml version="1.0"?><d:multistatus {DAV}>' + "".join(parts) + "</d:multistatus>"
    return Response(body, status_code=207, media_type="application/xml")


def dav_entry(href: str, props: str) -> str:
    return f"<d:response><d:href>{href}</d:href><d:propstat><d:prop>{props}</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"


@app.api_route("/caldav/{path:path}", methods=["PROPFIND", "REPORT", "GET", "PUT", "DELETE"])
async def caldav(path: str, request: Request):
    """Stands in for iCloud's CalDAV server (the parts ORBIT uses)."""
    dav = state["caldav"]
    dav["calls"].append([request.method, "/caldav/" + path])
    if dav["down"]:
        return Response("down", status_code=503)
    if dav["garbage"]:
        return Response("<<< kein XML", status_code=207, media_type="application/xml")
    auth = request.headers.get("authorization", "")
    if auth != "Basic " + base64.b64encode(f"{dav['user']}:{dav['password']}".encode()).decode():
        return Response("no", status_code=401)
    parts = path.strip("/").split("/")
    if request.method == "PROPFIND" and parts == [""]:
        return multistatus([dav_entry("/caldav/", "<d:current-user-principal><d:href>/caldav/p1/principal/</d:href></d:current-user-principal>")])
    if request.method == "PROPFIND" and parts == ["p1", "principal"]:
        home = str(request.base_url) + "caldav/p1/calendars/"
        return multistatus([dav_entry("/caldav/p1/principal/", f"<c:calendar-home-set><d:href>{home}</d:href></c:calendar-home-set>")])
    if request.method == "PROPFIND" and parts == ["p1", "calendars"]:
        entries = [dav_entry("/caldav/p1/calendars/", "<d:resourcetype><d:collection/></d:resourcetype>")]
        for name, cal in dav["calendars"].items():
            comps = "".join(f'<c:comp name="{c}"/>' for c in cal["comp"])
            rights = "<d:privilege><d:read/></d:privilege>" + ("<d:privilege><d:write/></d:privilege>" if cal["write"] else "")
            entries.append(dav_entry(f"/caldav/p1/calendars/{name}/",
                                     f"<d:resourcetype><d:collection/><c:calendar/></d:resourcetype><d:displayname>{cal['name']}</d:displayname>"
                                     f"<a:calendar-color>{cal['color']}</a:calendar-color><c:supported-calendar-component-set>{comps}</c:supported-calendar-component-set>"
                                     f"<d:current-user-privilege-set>{rights}</d:current-user-privilege-set>"))
        return multistatus(entries)
    if len(parts) >= 3 and parts[:2] == ["p1", "calendars"] and parts[2] in dav["calendars"]:
        cal = dav["calendars"][parts[2]]
        if request.method == "REPORT":
            answer = multistatus([dav_entry(f"/caldav/p1/calendars/{parts[2]}/{name}",
                                            f"<d:getetag>{ev['etag']}</d:getetag><c:calendar-data>{xml_escape(ev['ics'])}</c:calendar-data>")
                                  for name, ev in cal["events"].items()])
            await asyncio.sleep(dav["slow"])  # a slow server: the answer is what was there when asked
            return answer
        name = parts[3] if len(parts) == 4 else ""
        current = cal["events"].get(name)
        if request.method == "GET":
            return Response(current["ics"], media_type="text/calendar", headers={"ETag": current["etag"]}) if current else Response(status_code=404)
        if not cal["write"]:
            return Response(status_code=403)
        match = request.headers.get("if-match")
        if request.method == "DELETE":
            if not current:
                return Response(status_code=404)
            if match and match != current["etag"]:
                return Response(status_code=412)
            del cal["events"][name]
            return Response(status_code=204)
        if request.method == "PUT":
            if dav["fail_put"]:
                return Response(status_code=500)
            if (request.headers.get("if-none-match") == "*" and current) or (match and (not current or match != current["etag"])):
                return Response(status_code=412)
            etag = f'"{hashlib.sha1((await request.body())).hexdigest()[:10]}"'
            cal["events"][name] = {"ics": (await request.body()).decode(), "etag": etag}
            if dav["lose_put_answer"]:
                return Response(status_code=504)  # saved, but the answer never reached ORBIT
            return Response(status_code=204 if current else 201, headers={"ETag": etag})
    return Response(status_code=404)


def xml_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@app.get("/ics/{name}")
async def ics_feed(name: str):
    """Stands in for Google's secret iCal address."""
    feed = state["caldav"]["ics"].get(name)
    return Response(feed, media_type="text/calendar") if feed is not None else Response("nicht da", status_code=404)


@app.post("/test/state")
async def set_state(body: dict):
    if "loaded" in body:
        state["loaded"] = {n: MODELS.get(n, 1) for n in body["loaded"]}
    if "vram_share" in body:
        state["vram_share"] = body["vram_share"]
    if "tg_update" in body:
        state["tg_updates"].append({**body["tg_update"], "update_id": len(state["tg_updates"]) + 1})
    if "untis" in body:
        state["untis"] = None if body["untis"] is None else {**fresh_untis(), **body["untis"]}
    for key in ("no_tools", "tool_calls", "github_zips", "skill", "skill_step", "mail_intent", "draft", "dev_answer", "dev_delay", "facts", "embed_missing", "plan", "pc", "web", "search_status", "search_results", "pages", "push_status", "tg_token", "tg_status"):
        if key in body:
            state[key] = body[key]
    if "caldav" in body:
        for key, value in body["caldav"].items():
            if key == "events":
                for cal, events in value.items():
                    state["caldav"]["calendars"][cal]["events"] = events
            else:
                state["caldav"][key] = value
    if body.get("reset"):
        state["caldav"] = fresh_caldav()
        state["mail_intent"], state["mail_asks"], state["draft"] = None, 0, None
        state["drafts"].clear()
        state["unloads"].clear()
        state["chats"].clear()
        state["dev_answer"], state["dev_delay"] = None, 0
        state["facts"], state["embed_missing"] = [], False
        state["plan"], state["plan_asks"], state["pc"] = None, 0, None
        state["web"], state["web_asks"], state["search_status"] = None, 0, 200
        state["searches"].clear()
        state["search_results"], state["pages"] = [], {}
        state["weather_asks"].clear()
        state["prompts"].clear()
        state["pulls"].clear()
        state["pushes"].clear()
        state["push_status"] = {}
        state["tg_token"], state["tg_status"] = None, 200
        state["tg_updates"].clear()
        state["tg_calls"].clear()
        state["untis"] = None
        state["github_zips"], state["skill"], state["skill_asks"] = {}, None, 0
        state["skill_step"], state["skill_steps"] = None, 0
        state["api_calls"].clear()
        state["no_tools"], state["tool_calls"] = False, None
    return state


# WebUntis ----------------------------------------------------------------------------------------
# One weekly plan for every weekday; "changes" keyed "YYYY-MM-DD HH:MM" cancel a lesson, swap its room or teacher.
UNTIS_WEEK = [("M", "Mathematik", "08:00", "08:45", "112", "Mül"), ("D", "Deutsch", "09:45", "10:30", "204", "Sch"),
              ("E", "Englisch", "11:30", "12:15", "112", "Bau")]
UNTIS_SUBJECTS = {code: n for n, (code, *_) in enumerate(UNTIS_WEEK, 1)}
UNTIS_ROOMS = {"112": 1, "204": 2, "301": 3}
UNTIS_TEACHERS = {"Mül": 1, "Sch": 2, "Bau": 3, "Ver": 4}


def fresh_untis() -> dict:
    return {"school": "gym-muster", "user": "muneeb.khan", "key": "JBSWY3DPEHPK3PXP", "password": "schule123", "parent": False,
            "children": [], "changes": {}, "down": False, "calls": [], "int_types": False, "elem_id": 77, "weekend": False}


def untis_totp(key: str, at: float) -> str:
    import hmac
    import struct
    secret = base64.b32decode(key.upper() + "=" * (-len(key) % 8))
    digest = hmac.new(secret, struct.pack(">Q", int(at) // 30), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    return f"{(struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def untis_lessons(start: str, end: str) -> list[dict]:
    import datetime as dt
    day, last, out = dt.date.fromisoformat(start), dt.date.fromisoformat(end), []
    while day <= last:
        if day.weekday() < 5 or state["untis"]["weekend"]:
            for code, name, begin, finish, room, teacher in UNTIS_WEEK:
                change = state["untis"]["changes"].get(f"{day.isoformat()} {begin}", {})
                out.append({"id": int(day.strftime("%Y%m%d")) * 10 + UNTIS_SUBJECTS[code], "date": day.isoformat(), "start": begin, "end": finish,
                            "code": code, "name": name, "room": change.get("room", room), "org_room": room, "teacher": change.get("teacher", teacher),
                            "org_teacher": teacher, "cancelled": bool(change.get("cancelled")), "info": change.get("info", "")})
        day += dt.timedelta(days=1)
    return out


def untis_error(rid, code, message):
    return {"id": rid, "jsonrpc": "2.0", "error": {"code": code, "message": message}}


@app.post("/untis/WebUntis/jsonrpc_intern.do")
async def untis_intern(request: Request, m: str = "", school: str = ""):
    body = await request.json()
    untis = state["untis"]
    if untis is None or untis["down"]:
        return Response("Service Unavailable", status_code=503)
    untis["calls"].append(m)
    params = body["params"][0]
    auth = params.get("auth") or {}
    if school != untis["school"]:
        return untis_error(body["id"], -8500, "invalid schoolname")
    now = auth.get("clientTime", 0) / 1000
    good = {untis_totp(untis["key"], now + shift) for shift in (-30, 0, 30)}
    if auth.get("user") != untis["user"] or f"{int(auth.get('otp', -1)):06d}" not in good:
        return untis_error(body["id"], -8504, "bad credentials")
    kind = (lambda name, number: number if untis["int_types"] else name)
    master = {"timeStamp": 1, "subjects": [{"id": n, "name": c, "longName": UNTIS_WEEK[n - 1][1]} for c, n in UNTIS_SUBJECTS.items()],
              "rooms": [{"id": n, "name": r, "longName": f"Raum {r}"} for r, n in UNTIS_ROOMS.items()],
              "teachers": [{"id": n, "name": t, "firstName": "", "lastName": t} for t, n in UNTIS_TEACHERS.items()]}
    if m == "getUserData2017":
        user = {"elemId": 0 if untis["parent"] else untis["elem_id"], "elemType": kind("LEGAL_GUARDIAN", 12) if untis["parent"] else kind("STUDENT", 5),
                "displayName": "Elternteil Khan" if untis["parent"] else "Muneeb Khan", "children": untis["children"]}
        return {"id": body["id"], "jsonrpc": "2.0", "result": {"masterData": master, "userData": user}}
    if m == "getTimetable2017":
        untis["asked_for"] = {"id": params["id"], "type": params["type"]}
        periods = []
        for lesson in untis_lessons(params["startDate"], params["endDate"]):
            states = ["CANCELLED"] if lesson["cancelled"] else ["REGULAR"]
            periods.append({"id": lesson["id"], "lessonId": lesson["id"] // 10, "startDateTime": f"{lesson['date']}T{lesson['start']}",
                            "endDateTime": f"{lesson['date']}T{lesson['end']}", "text": {"lesson": "", "substitution": lesson["info"], "info": ""},
                            "elements": [{"type": kind("CLASS", 1), "id": 9, "orgId": 9},
                                         {"type": kind("TEACHER", 2), "id": UNTIS_TEACHERS[lesson["teacher"]], "orgId": UNTIS_TEACHERS[lesson["org_teacher"]]},
                                         {"type": kind("SUBJECT", 3), "id": UNTIS_SUBJECTS[lesson["code"]], "orgId": UNTIS_SUBJECTS[lesson["code"]]},
                                         {"type": kind("ROOM", 4), "id": UNTIS_ROOMS[lesson["room"]], "orgId": UNTIS_ROOMS[lesson["org_room"]]}],
                            "is": states, "can": []})
        periods.append({"id": 1, "lessonId": 1, "startDateTime": f"{params['startDate']}T10:30", "endDateTime": f"{params['startDate']}T10:45",
                        "text": {}, "elements": [], "is": ["BREAK_SUPERVISION"], "can": []})
        return {"id": body["id"], "jsonrpc": "2.0", "result": {"timetable": {"periods": periods}, "masterData": master}}
    return untis_error(body["id"], -32601, "method not found")


@app.post("/untis/WebUntis/jsonrpc.do")
async def untis_public(request: Request, school: str = ""):
    body = await request.json()
    untis = state["untis"]
    if untis is None or untis["down"]:
        return Response("Service Unavailable", status_code=503)
    method, params = body["method"], body.get("params") or {}
    untis["calls"].append(method)
    session = request.cookies.get("JSESSIONID")
    if method == "authenticate":
        if school != untis["school"] or params.get("user") != untis["user"] or params.get("password") != untis["password"]:
            return untis_error(body["id"], -8504, "bad credentials")
        response = Response(json.dumps({"id": body["id"], "jsonrpc": "2.0", "result": {
            "sessionId": "S1", "personType": 12 if untis["parent"] else 5, "personId": untis["elem_id"]}}), media_type="application/json")
        response.set_cookie("JSESSIONID", "S1")
        return response
    if session != "S1":
        return untis_error(body["id"], -8520, "not authenticated")
    if method == "logout":
        return {"id": body["id"], "jsonrpc": "2.0", "result": None}
    if method == "getTimetable":
        options = params["options"]
        to_iso = lambda v: f"{str(v)[:4]}-{str(v)[4:6]}-{str(v)[6:]}"  # noqa: E731
        untis["asked_for"] = options["element"]
        lessons = []
        for lesson in untis_lessons(to_iso(options["startDate"]), to_iso(options["endDate"])):
            room = {"id": UNTIS_ROOMS[lesson["room"]], "name": lesson["room"], "longname": f"Raum {lesson['room']}"}
            if lesson["room"] != lesson["org_room"]:
                room.update(orgid=UNTIS_ROOMS[lesson["org_room"]], orgname=lesson["org_room"])
            entry = {"id": lesson["id"], "date": int(lesson["date"].replace("-", "")), "startTime": int(lesson["start"].replace(":", "")),
                     "endTime": int(lesson["end"].replace(":", "")), "su": [{"id": UNTIS_SUBJECTS[lesson["code"]], "name": lesson["code"], "longname": lesson["name"]}],
                     "ro": [room], "te": [{"id": UNTIS_TEACHERS[lesson["teacher"]], "name": lesson["teacher"]}]}
            if lesson["cancelled"]:
                entry["code"] = "cancelled"
            elif lesson["teacher"] != lesson["org_teacher"]:
                entry["code"] = "irregular"
                entry["substText"] = lesson["info"]
            lessons.append(entry)
        return {"id": body["id"], "jsonrpc": "2.0", "result": lessons}
    return untis_error(body["id"], -32601, "method not found")


@app.get("/github/repos/{owner}/{repo}/zipball/{ref:path}")
@app.get("/github/repos/{owner}/{repo}/zipball")
async def github_zipball(owner: str, repo: str, ref: str = ""):
    """Stands in for GitHub's download of a repository as a zip."""
    found = state["github_zips"].get(f"{owner}/{repo}")
    if found is None:
        return Response("Not Found", status_code=404)
    return Response(base64.b64decode(found), media_type="application/zip")


@app.api_route("/api-test/{name}", methods=["GET", "POST"])
async def api_test(name: str, request: Request):
    """A web service a skill may call; it keeps what it was sent so a test can look at the headers."""
    body = (await request.body()).decode() or None
    state["api_calls"].append({"name": name, "method": request.method, "headers": dict(request.headers), "body": body})
    return {"name": name, "wetter": "sonnig", "got": body}


@app.get("/test/state")
async def get_state():
    return state


@app.post("/test/push/{name}")
async def push_service(name: str, request: Request):
    """Stands in for Apple's and Google's push services: keeps the encrypted body for the test to open."""
    status = state["push_status"].get(name, 201)
    if status < 300:
        state["pushes"].append({"name": name, "body": base64.b64encode(await request.body()).decode(),
                                "headers": {k.lower(): v for k, v in request.headers.items()}})
    return Response(status_code=status)


@app.post("/tg/bot{token}/{method}")
async def telegram(token: str, method: str, request: Request):
    """Stands in for Telegram's Bot API. Long polls return within a second so tests stay quick."""
    if state["tg_status"] != 200:
        return Response(status_code=state["tg_status"])
    if token != state["tg_token"]:
        return Response('{"ok":false,"error_code":401,"description":"Unauthorized"}', status_code=401, media_type="application/json")
    raw = await request.body()
    if request.headers.get("content-type", "").startswith("multipart/form-data"):
        # sendPhoto: keep the text fields and how big the upload was.
        form = BytesParser(policy=email_policy).parsebytes(b"Content-Type: " + request.headers["content-type"].encode() + b"\r\n\r\n" + raw)
        parts = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True) for p in form.iter_parts()}
        body = {k: v.decode() for k, v in parts.items() if k != "photo"}
        body["size"] = len(parts.get("photo") or b"")
    else:
        body = json.loads(raw) if raw else {}
    if method == "getMe":
        return {"ok": True, "result": {"id": 1, "is_bot": True, "first_name": "ORBIT", "username": "orbit_test_bot"}}
    if method == "getUpdates":
        for _ in range(10):
            new = [u for u in state["tg_updates"] if u["update_id"] >= (body.get("offset") or 0)]
            if new or state["tg_status"] != 200:
                break
            await asyncio.sleep(0.1)
        return {"ok": True, "result": new}
    state["tg_calls"].append({"method": method, "body": body})
    return {"ok": True, "result": {"message_id": len(state["tg_calls"])} if method == "sendMessage" else True}
