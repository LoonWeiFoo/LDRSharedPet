"""LDR Pet - Cloud Function (Firebase, Python).

The single edge-to-cloud interface. Keychains and phone apps only ever call
this function; it alone reads/writes Firestore and calls Gemini.

Routes (all under the function URL, e.g. .../api/event):
  POST /event      keychain event (mood, presence, hug, checkin, space_mode, sos)
  POST /voice      raw WAV body, ?event_id=...  -> transcript + pet message for partner
  GET  /poll       undelivered events for the calling device
  POST /ack        {"event_ids": [...]}
  POST /sos        phone app: {"event_id", "lat", "lon", "accuracy_m"}
  GET  /sos/latest phone app: partner's most recent SOS with location
  POST /profile    {"fields": {name: {"value", "shared"}}, "weather_city", "nickname"}
  GET  /weather    current weather for the device's weather city

Auth: every request carries `X-Device-Id` and `Authorization: Bearer <token>`;
the token's SHA-256 must match users/{deviceId}.token_sha256 (see tools/register_pair.py).
"""
import hashlib
import json
import os
import string
import time
from pathlib import Path

import requests
from firebase_admin import firestore, initialize_app
from firebase_functions import https_fn, options
from firebase_functions.params import SecretParam, StringParam
from google.api_core.exceptions import AlreadyExists
from google.cloud.firestore import SERVER_TIMESTAMP

initialize_app()
options.set_global_options(max_instances=5)

GEMINI_API_KEY = SecretParam("GEMINI_API_KEY")
GEMINI_MODEL = StringParam("GEMINI_MODEL")          # set in .env to a current fast Gemini model id
TELEGRAM_BOT_TOKEN = SecretParam("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHATS = StringParam("TELEGRAM_CHATS", default="")   # "keychain-a:123,keychain-b:456"
NTFY_TOPICS = StringParam("NTFY_TOPICS", default="")         # "keychain-a:topic,keychain-b:topic"
NTFY_TOKEN = SecretParam("NTFY_TOKEN")
GEOLOCATION_API_KEY = SecretParam("GEOLOCATION_API_KEY")

KEYCHAIN_TYPES = {"mood", "presence", "hug", "checkin", "space_mode", "sos"}
COMPANION_TYPES = {"mood", "checkin"}                # voice is handled by /voice
MAX_CHARS = 60                                       # OLED: 16 chars x 4 lines under the face
AI_CALLS_PER_HOUR = 20
MEMORY_LINES = 8
FALLBACK = "Pip passes on a little hello!"
PROMPT = string.Template((Path(__file__).parent / "prompts" / "companion.txt").read_text())

_db = None
_genai = None


# --------------------------------------------------------------------------- helpers
def db():
    global _db
    if _db is None:
        _db = firestore.client()
    return _db


def reply(obj, status=200):
    return https_fn.Response(json.dumps(obj, default=str), status=status, mimetype="application/json")


class HttpError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


def authenticate(req):
    device = req.headers.get("X-Device-Id", "")
    token = req.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    if not device or not token:
        raise HttpError(401, "missing credentials")
    snap = db().collection("users").document(device).get()
    if not snap.exists:
        raise HttpError(401, "unknown device")
    user = snap.to_dict()
    if hashlib.sha256(token.encode()).hexdigest() != user.get("token_sha256"):
        raise HttpError(401, "bad token")
    user["id"] = device
    return user


def pair_ref(user):
    return db().collection("pairs").document(user["pair_id"])


def get_user(device_id):
    snap = db().collection("users").document(device_id).get()
    return snap.to_dict() or {}


def space_mode(pair, device_id):
    state = pair.collection("state").document(device_id).get().to_dict() or {}
    return bool(state.get("space_mode"))


def ascii_clip(text, limit=MAX_CHARS):
    text = " ".join(str(text).split())
    text = "".join(c if 32 <= ord(c) < 127 else "" for c in text)
    return text if len(text) <= limit else text[: limit - 2].rstrip() + ".."


def deliver(pair, event_id, sender, to, etype, payload):
    """Create the event for the partner; returns False if it already existed (duplicate)."""
    try:
        pair.collection("events").document(event_id).create({
            "type": etype, "from": sender, "to": to, "payload": payload,
            "created": SERVER_TIMESTAMP, "delivered": False, "acked": False,
        })
        return True
    except AlreadyExists:
        return False


# --------------------------------------------------------------------------- Gemini
def ai_allowed(device_id):
    """Per-device hourly cap: limits API cost and a stuck button draining the battery."""
    ref = db().collection("users").document(device_id)
    hour = time.strftime("%Y%m%d%H", time.gmtime())
    usage = (ref.get().to_dict() or {}).get("ai_usage", {})
    n = usage.get("n", 0) if usage.get("hour") == hour else 0
    if n >= AI_CALLS_PER_HOUR:
        return False
    ref.set({"ai_usage": {"hour": hour, "n": n + 1}}, merge=True)
    return True


TRANSCRIBE_PROMPT = (
    "Transcribe the attached voice note word for word, in the language spoken. "
    "Do not summarise, translate, greet or add anything. If there is no clear speech "
    "(silence, noise, or too quiet), return an empty transcript. Never guess. "
    'Reply as JSON: {"transcript": "..."}')


def ask_gemini(prompt, audio=None, temperature=0.8):
    """Returns the parsed JSON reply. GEMINI_STUB=1 (in .env.local) returns canned text."""
    if os.environ.get("GEMINI_STUB") == "1":
        return {"transcript": "(stub transcript)", "pet_message": "Pip says: thinking of you!"}
    global _genai
    from google import genai
    from google.genai import types
    if _genai is None:
        _genai = genai.Client(api_key=GEMINI_API_KEY.value)
    contents = [prompt]
    if audio:
        contents.append(types.Part.from_bytes(data=audio, mime_type="audio/wav"))
    resp = _genai.models.generate_content(
        model=GEMINI_MODEL.value,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json", max_output_tokens=256, temperature=temperature),
    )
    return json.loads(resp.text)


def build_prompt(pair, sender_id, event_text, has_audio=False):
    """Only fields marked shared:true, plus the rolling memory. Never SOS or location."""
    sender = get_user(sender_id)
    shared = {k: v.get("value") for k, v in (sender.get("profile") or {}).items()
              if isinstance(v, dict) and v.get("shared") is True}
    memory = (pair.collection("memory").document("summary").get().to_dict() or {}).get("recent", [])
    return PROMPT.substitute(
        pet_name="Pip",
        max_chars=MAX_CHARS,
        shared_facts=json.dumps(shared) if shared else "none shared",
        memory="\n".join(memory) if memory else "no history yet",
        sender=sender.get("nickname", "your partner"),
        event=event_text,
        audio_note="The voice note is attached as audio; transcribe it first." if has_audio else "",
    )


def remember(pair, line):
    ref = pair.collection("memory").document("summary")
    recent = (ref.get().to_dict() or {}).get("recent", [])
    recent = (recent + [ascii_clip(line, 120)])[-MEMORY_LINES:]
    ref.set({"recent": recent, "updated": SERVER_TIMESTAMP})


def companion(pair, sender_id, to_id, event_id, event_text):
    if space_mode(pair, sender_id) or space_mode(pair, to_id) or not ai_allowed(sender_id):
        return
    try:
        out = ask_gemini(build_prompt(pair, sender_id, event_text))
        text = ascii_clip(out.get("pet_message") or FALLBACK)
    except Exception as e:                                  # timeout, quota, bad JSON
        print("gemini failed:", e)
        text = FALLBACK
    deliver(pair, event_id + "-pet", sender_id, to_id, "companion", {"text": text})
    remember(pair, f"{event_text} -> Pip: {text}")


# --------------------------------------------------------------------------- routes
def route_event(req, user):
    body = req.get_json(silent=True) or {}
    eid, etype, payload = body.get("event_id"), body.get("type"), body.get("payload") or {}
    if not eid or etype not in KEYCHAIN_TYPES:
        raise HttpError(400, "event_id and a valid type are required")
    pair, me, partner = pair_ref(user), user["id"], user["partner_id"]
    state = pair.collection("state").document(me)

    if etype == "space_mode":
        state.set({"space_mode": bool(payload.get("on")), "last_seen": SERVER_TIMESTAMP}, merge=True)
        return {"ok": True}
    if etype in ("mood", "presence"):
        if space_mode(pair, me):
            return {"ok": True, "dropped": "space_mode"}
        update = {etype: payload.get(etype), "last_seen": SERVER_TIMESTAMP}
        if etype == "mood":
            update["mood_source"] = "manual"                # a button press; AI suggestions set "ai"
        state.set(update, merge=True)
    wifi = []
    if etype == "sos":
        wifi = payload.get("wifi") or []                    # router list, used only for the lookup below
        payload = {}                                        # the partner's keychain still gets no location

    if not deliver(pair, eid, me, partner, etype, payload):
        return {"ok": True, "duplicate": True}
    if etype == "sos":
        name = user.get("nickname") or me
        fix = geolocate(wifi)
        if fix:
            lat, lon, acc = fix
            pair.collection("sos").document(eid).set({
                "from": me, "lat": lat, "lon": lon, "accuracy_m": acc,
                "source": "wifi", "created": SERVER_TIMESTAMP,
            }, merge=True)
            alert_partner(name, partner, lat, lon, note=f" (Wi-Fi estimate, about {int(acc or 0)} m)")
        else:
            telegram_text(partner, f"SOS from {name}! No location yet - it will follow if their phone is nearby.")
    if etype in COMPANION_TYPES:
        name = user.get("nickname", "Your partner")
        text = f"{name} feels {payload.get('mood')}" if etype == "mood" else f"{name}: {payload.get('text')}"
        companion(pair, me, partner, eid, text)
    return {"ok": True}

AUTO_MOODS = ("happy", "calm", "tired", "busy", "sad")
MOOD_CONFIDENCE = 0.7          # below this, Pip doesn't change anyone's mood

def transcribe(audio, with_mood):
    """Call 1: word-for-word transcript, plus a mood guess from it. No persona, no memory."""
    if os.environ.get("GEMINI_STUB") == "1":
        return {"transcript": "(stub transcript)", "mood": "none", "confidence": 0.0}
    global _genai
    from google import genai
    from google.genai import types
    if _genai is None:
        _genai = genai.Client(api_key=GEMINI_API_KEY.value)
    prompt = ("Transcribe the attached voice note word for word. Do not guess, add or correct words. "
              "If there is no clear speech, return an empty transcript.\n")
    if with_mood:
        prompt += ("Then, based only on that transcript, classify how the speaker feels right now as "
                   "exactly one of: happy, calm, tired, busy, sad, or none if no mood is expressed, "
                   "with your confidence from 0.0 to 1.0.\n"
                   'Reply as JSON: {"transcript": "...", "mood": "...", "confidence": 0.0}')
    else:
        prompt += 'Reply as JSON: {"transcript": "..."}'
    resp = _genai.models.generate_content(
        model=GEMINI_MODEL.value,
        contents=[prompt, types.Part.from_bytes(data=audio, mime_type="audio/wav")],
        config=types.GenerateContentConfig(response_mime_type="application/json",
                                           max_output_tokens=256, temperature=0))
    return json.loads(resp.text)


def apply_auto_mood(pair, me, partner, eid, mood):
    """Set the sender's mood, update the partner's face, and tell the sender so they can change it."""
    state = pair.collection("state").document(me)
    if (state.get().to_dict() or {}).get("mood") == mood:
        print("auto mood: already set")
        return
    state.set({"mood": mood, "mood_source": "ai", "last_seen": SERVER_TIMESTAMP}, merge=True)
    deliver(pair, eid + "-mood", me, partner, "mood", {"mood": mood, "auto": True})
    deliver(pair, eid + "-moodset", me, me, "mood_set",
            {"mood": mood, "text": ascii_clip(f"Pip thinks you're {mood}. Press B1 to change")})
    print("auto mood: set")

def route_voice(req, user):
    eid = req.args.get("event_id")
    audio = req.get_data()
    if not eid or not audio:
        raise HttpError(400, "event_id and a WAV body are required")
    pair, me, partner = pair_ref(user), user["id"], user["partner_id"]
    name = user.get("nickname") or "Your partner"
    if pair.collection("events").document(eid + "-pet").get().exists:
        return {"ok": True, "duplicate": True}
    if not ai_allowed(me):
        raise HttpError(429, "hourly AI limit reached")          # keychain keeps the note and retries

    private = space_mode(pair, me) or space_mode(pair, partner)
    with_mood = not private and user.get("auto_mood") is not False

    # Call 1: transcript (+ mood guess)
    try:
        out = transcribe(audio, with_mood)
    except Exception as e:
        print("transcribe failed:", type(e).__name__)
        deliver(pair, eid + "-pet", me, partner, "companion",
                {"text": ascii_clip(f"{name} sent a voice note (try again later)"), "kind": "voice"})
        return {"ok": True}
    transcript = " ".join(str(out.get("transcript") or "").split())
    if not transcript:
        deliver(pair, eid + "-pet", me, partner, "companion",
                {"text": ascii_clip(f"{name} sent a voice note, but Pip couldn't hear it"), "kind": "voice"})
        return {"ok": True}
    deliver(pair, eid + "-pet", me, partner, "companion",
            {"text": ascii_clip(f'{name}: "{transcript}"'), "kind": "voice"})
    if private:
        return {"ok": True}                                       # Space Mode: transcript only
    remember(pair, f"{name} sent a voice note")                   # never the transcript itself

    # Confident about the mood: set it and stop here (1 call in total)
    mood = str(out.get("mood", "")).lower().strip()
    try:
        conf = float(out.get("confidence") or 0)
    except (TypeError, ValueError):
        conf = 0.0
    if with_mood and mood in AUTO_MOODS and conf >= MOOD_CONFIDENCE:
        apply_auto_mood(pair, me, partner, eid, mood)
        return {"ok": True}

    # Not sure: Pip reacts instead (call 2), if there's AI budget left
    if ai_allowed(me):
        try:
            r = ask_gemini(build_prompt(pair, me, f'{name} said: "{transcript}"'))
            text = ascii_clip(r.get("pet_message") or FALLBACK)
        except Exception as e:
            print("pip reaction failed:", type(e).__name__)
            text = FALLBACK
        deliver(pair, eid + "-pip", me, partner, "companion", {"text": text})
    return {"ok": True}

def route_poll(req, user):
    q = (pair_ref(user).collection("events")
         .where("to", "==", user["id"]).where("acked", "==", False).limit(20).stream())
    events = []
    for snap in q:
        d = snap.to_dict()
        events.append({"event_id": snap.id, "type": d["type"], "from": d["from"],
                       "payload": d.get("payload", {}), "created": d.get("created")})
        if not d.get("delivered"):
            snap.reference.update({"delivered": True})
    events.sort(key=lambda e: (e["created"] is None, e["created"] or 0))
    pair_ref(user).collection("state").document(user["id"]).set(
        {"last_seen": SERVER_TIMESTAMP}, merge=True)
    return {"events": events}


def route_ack(req, user):
    ids = (req.get_json(silent=True) or {}).get("event_ids", [])
    events = pair_ref(user).collection("events")
    for eid in ids:
        ref = events.document(eid)
        snap = ref.get()
        if snap.exists and snap.to_dict().get("to") == user["id"]:
            ref.update({"acked": True})
    return {"ok": True, "acked": len(ids)}

def _lookup(param, device):
    for item in (param.value or "").split(","):
        key, _, val = item.strip().partition(":")
        if key == device and val:
            return val
    return None


def alert_partner(sender, partner_id, lat, lon, note=""):
    """Telegram + ntfy alert with a map link. A failure never blocks the SOS."""
    maps = f"https://maps.google.com/?q={lat},{lon}"
    text = f"SOS from {sender}{note}"
    chat = _lookup(TELEGRAM_CHATS, partner_id)
    if chat:
        try:
            base = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN.value}"
            requests.post(base + "/sendMessage", json={"chat_id": chat, "text": f"{text}\n{maps}"}, timeout=8)
            requests.post(base + "/sendLocation", json={"chat_id": chat, "latitude": lat, "longitude": lon}, timeout=8)
        except Exception as e:
            print("telegram alert failed:", e)
    topic = _lookup(NTFY_TOPICS, partner_id)
    if topic:
        try:
            r = requests.post(f"https://ntfy.sh/{topic}", data=f"{text}. Tap to open the map.".encode(),
                              headers={"Title": "LDR Pet SOS", "Priority": "urgent", "Tags": "rotating_light",
                                       "Click": maps, "Authorization": f"Bearer {NTFY_TOKEN.value}"}, timeout=8)
            print("ntfy:", r.status_code)
        except Exception as e:
            print("ntfy alert failed:", e)

def telegram_text(partner_id, text):
    chat = _lookup(TELEGRAM_CHATS, partner_id)
    if not chat:
        return
    try:
        requests.post(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN.value}/sendMessage",
                      json={"chat_id": chat, "text": text}, timeout=8)
    except Exception as e:
        print("telegram alert failed:", e)

def geolocate(aps):
    """Wi-Fi scan -> (lat, lon, accuracy_m), or None if Google can't place it."""
    if len(aps) < 2:                                     # Google needs at least two routers
        return None
    try:
        r = requests.post("https://www.googleapis.com/geolocation/v1/geolocate",
                          params={"key": GEOLOCATION_API_KEY.value},
                          json={"considerIp": False, "wifiAccessPoints": aps[:15]}, timeout=8)
        print("geolocate:", r.status_code, r.text[:200])
        if r.status_code != 200:
            return None
        j = r.json()
        return j["location"]["lat"], j["location"]["lng"], j.get("accuracy")
    except Exception as e:
        print("geolocate failed:", e)
        return None

def route_sos(req, user):
    body = req.get_json(silent=True) or {}
    eid = body.get("event_id")
    if not eid:
        raise HttpError(400, "event_id required")
    pair, me, partner = pair_ref(user), user["id"], user["partner_id"]
    pair.collection("sos").document(eid).set({
        "from": me, "lat": body.get("lat"), "lon": body.get("lon"),
        "accuracy_m": body.get("accuracy_m"), "source": "phone", "created": SERVER_TIMESTAMP,
    }, merge=True)
    deliver(pair, eid, me, partner, "sos", {})              # no-op if the keychain already sent it
    if body.get("lat") is not None and body.get("lon") is not None:
        alert_partner(user.get("nickname") or me, partner, body["lat"], body["lon"],
                      note=" (phone GPS)")
    return {"ok": True}


def route_sos_latest(req, user):
    q = pair_ref(user).collection("sos").where("from", "==", user["partner_id"]).stream()
    docs = sorted((s.to_dict() | {"event_id": s.id} for s in q),
                  key=lambda d: (d.get("created") is not None, d.get("created") or 0), reverse=True)
    return {"sos": docs[0] if docs else None}


def route_profile(req, user):
    body = req.get_json(silent=True) or {}
    update = {}
    if "fields" in body:
        update["profile"] = {k: {"value": v.get("value"), "shared": bool(v.get("shared"))}
                             for k, v in body["fields"].items() if isinstance(v, dict)}
    for key in ("weather_city", "nickname"):
        if key in body:
            update[key] = body[key]
    db().collection("users").document(user["id"]).set(update, merge=True)
    return {"ok": True}


WEATHER_CODES = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "fog",
                 48: "fog", 51: "drizzle", 53: "drizzle", 55: "drizzle", 61: "rain", 63: "rain",
                 65: "heavy rain", 71: "snow", 73: "snow", 75: "heavy snow", 80: "showers",
                 81: "showers", 82: "storms", 95: "thunder"}


def route_weather(req, user):
    city = user.get("weather_city")
    if not city:
        raise HttpError(404, "no weather_city set - POST /profile first")
    geo = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                       params={"name": city, "count": 1}, timeout=8).json()
    if not geo.get("results"):
        raise HttpError(404, f"city not found: {city}")
    place = geo["results"][0]
    cur = requests.get("https://api.open-meteo.com/v1/forecast",
                       params={"latitude": place["latitude"], "longitude": place["longitude"],
                               "current": "temperature_2m,weather_code"}, timeout=8).json()["current"]
    return {"city": place["name"], "temp_c": cur["temperature_2m"],
            "summary": WEATHER_CODES.get(cur["weather_code"], "mixed")}


ROUTES = {
    ("POST", "/event"): route_event,
    ("POST", "/voice"): route_voice,
    ("GET", "/poll"): route_poll,
    ("POST", "/ack"): route_ack,
    ("POST", "/sos"): route_sos,
    ("GET", "/sos/latest"): route_sos_latest,
    ("POST", "/profile"): route_profile,
    ("GET", "/weather"): route_weather,
}


@https_fn.on_request(secrets=[GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, NTFY_TOKEN, GEOLOCATION_API_KEY], timeout_sec=60, memory=options.MemoryOption.MB_512)
def api(req: https_fn.Request) -> https_fn.Response:
    path = req.path.removeprefix("/api") or "/"
    handler = ROUTES.get((req.method, path))
    if handler is None:
        return reply({"error": "not found"}, 404)
    try:
        return reply(handler(req, authenticate(req)))
    except HttpError as e:
        return reply({"error": str(e)}, e.status)
