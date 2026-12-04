# Wi-Fi + HTTPS to the Cloud Function, with an outbox saved to flash so
# nothing is lost while offline. Every event carries a unique event_id so
# the cloud can drop duplicates when an event is retried.
#
# Note: MicroPython's `requests` is blocking; button polling pauses during a
# request. Keep syncs short and batch events into one wake.
import json
import os
import time
from binascii import hexlify

import network
import requests

OUTBOX = "outbox.json"
VOICE_FILE = "voice.wav"
VOICE_META = "voice.json"


def new_event_id(device_id):
    return "%s-%s" % (device_id, hexlify(os.urandom(6)).decode())


def _load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, data):
    with open(path, "w") as f:
        json.dump(data, f)


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


class Net:
    def __init__(self, cfg):
        self.cfg = cfg
        self.wlan = network.WLAN(network.STA_IF)
        self.outbox = _load(OUTBOX, [])

    # ---- Wi-Fi --------------------------------------------------------------
    def connect(self, timeout_s=12):
        self.wlan.active(True)
        if self.wlan.isconnected():
            return True
        for ssid, pw in self.cfg.WIFI:
            self.wlan.connect(ssid, pw)
            t0 = time.ticks_ms()
            while time.ticks_diff(time.ticks_ms(), t0) < timeout_s * 1000:
                if self.wlan.isconnected():
                    return True
                time.sleep_ms(200)
            self.wlan.disconnect()
        return False

    def disconnect(self):
        try:
            self.wlan.disconnect()
        except OSError:
            pass
        self.wlan.active(False)

    # ---- HTTP helpers -----------------------------------------------------
    def _headers(self, ctype="application/json"):
        return {
            "Authorization": "Bearer " + self.cfg.DEVICE_TOKEN,
            "X-Device-Id": self.cfg.DEVICE_ID,
            "Content-Type": ctype,
        }

    def _call(self, method, path, body=None, raw=None, ctype="application/json"):
        url = self.cfg.API_URL + path
        data = raw if raw is not None else (json.dumps(body) if body is not None else None)
        r = requests.request(method, url, data=data, headers=self._headers(ctype))
        try:
            if r.status_code >= 300:
                raise OSError("HTTP %d %s" % (r.status_code, path))
            return r.json() if r.content else {}
        finally:
            r.close()

    # ---- outbox -------------------------------------------------------------
    def queue_event(self, etype, payload=None, event_id=None):
        eid = event_id or new_event_id(self.cfg.DEVICE_ID)
        self.outbox.append({"event_id": eid, "type": etype, "payload": payload or {}})
        _save(OUTBOX, self.outbox)
        return eid

    def flush(self):
        """Send queued events in order; stop at the first failure (retry next sync)."""
        sent = 0
        while self.outbox:
            self._call("POST", "/event", self.outbox[0])
            self.outbox.pop(0)
            _save(OUTBOX, self.outbox)
            sent += 1
        return sent

    # ---- voice --------------------------------------------------------------
    def save_voice(self, wav):
        """Store the recording on flash so it survives deep sleep / no Wi-Fi."""
        with open(VOICE_FILE, "wb") as f:
            f.write(wav)
        eid = new_event_id(self.cfg.DEVICE_ID)
        _save(VOICE_META, {"event_id": eid})
        return eid

    def upload_voice(self):
        if not _exists(VOICE_FILE):
            return None
        meta = _load(VOICE_META, {})
        with open(VOICE_FILE, "rb") as f:
            wav = f.read()
        res = self._call("POST", "/voice?event_id=" + meta.get("event_id", ""), raw=wav,
                         ctype="audio/wav")
        os.remove(VOICE_FILE)
        os.remove(VOICE_META)
        return res

    # ---- inbox ----------------------------------------------------------------
    def poll(self):
        return self._call("GET", "/poll").get("events", [])

    def ack(self, event_ids):
        if event_ids:
            self._call("POST", "/ack", {"event_ids": event_ids})

    def weather(self):
        return self._call("GET", "/weather")
