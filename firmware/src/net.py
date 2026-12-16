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
HTTP_TIMEOUT_S = 20      # never hang forever on a stalled connection
VOICE_FILE = "voice.wav"
VOICE_META = "voice.json"


LOG = "log.txt"
LOG_MAX = 12000          # bytes; the previous log is kept as log.old


def log(*args):
    """Print, and also append to log.txt so you can read what happened while the
    keychain was asleep / unplugged:  mpremote cat :log.txt"""
    msg = " ".join(str(a) for a in args)
    print(msg)
    try:
        try:
            if os.stat(LOG)[6] > LOG_MAX:
                try:
                    os.remove("log.old")
                except OSError:
                    pass
                os.rename(LOG, "log.old")
        except OSError:
            pass
        with open(LOG, "a") as f:
            f.write("%d %s\n" % (time.time(), msg))
    except OSError:
        pass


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
    def _reset_radio(self):
        # A soft reboot (Ctrl-D, or a restart after a crash) leaves the radio in
        # whatever state it was in; a half-finished connect then makes the next
        # connect() fail with "Wifi Internal State Error". Power-cycle the radio.
        try:
            self.wlan.disconnect()
        except OSError:
            pass
        self.wlan.active(False)
        time.sleep_ms(300)
        self.wlan.active(True)
        time.sleep_ms(300)

    def connect(self, timeout_s=12):
        try:
            self.wlan.active(True)
            if self.wlan.isconnected():
                return True
        except OSError:
            self._reset_radio()
        for ssid, pw in self.cfg.WIFI:
            for attempt in range(2):
                try:
                    self.wlan.connect(ssid, pw)
                except OSError as e:                 # radio busy: reset it and try once more
                    log("wifi:", e, "- resetting radio")
                    self._reset_radio()
                    continue
                t0 = time.ticks_ms()
                while time.ticks_diff(time.ticks_ms(), t0) < timeout_s * 1000:
                    if self.wlan.isconnected():
                        log("wifi: connected to", ssid, "ip", self.wlan.ifconfig()[0])
                        return True
                    time.sleep_ms(200)
                log("wifi: no connection to", ssid, "status", self.wlan.status())
                try:
                    self.wlan.disconnect()
                except OSError:
                    pass
                break
        return False

    def disconnect(self):
        try:
            self.wlan.disconnect()
        except OSError:
            pass
        self.wlan.active(False)

    def cfg_verbose(self):
        return getattr(self.cfg, "VERBOSE", False)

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
        t0 = time.ticks_ms()
        try:
            r = requests.request(method, url, data=data, headers=self._headers(ctype),
                                 timeout=HTTP_TIMEOUT_S)
        except TypeError:                      # older requests without timeout=
            r = requests.request(method, url, data=data, headers=self._headers(ctype))
        if r.status_code != 200 or path != "/poll" or self.cfg_verbose():
            log("http:", method, path, "->", r.status_code, "in",
                  time.ticks_diff(time.ticks_ms(), t0), "ms")
        try:
            if r.status_code >= 300:
                raise OSError("HTTP %d %s" % (r.status_code, path))
            try:
                return r.json() if r.content else {}
            except ValueError:
                raise OSError("bad reply from %s (not JSON)" % path)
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

def wifi_scan(max_aps=12):
    """Nearby Wi-Fi routers for Google's Geolocation API. Takes about 2 s."""
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    try:
        nets = wlan.scan()          # (ssid, bssid, channel, rssi, security, hidden)
    except OSError:
        return []
    nets.sort(key=lambda n: n[3], reverse=True)          # strongest first
    aps = []
    for n in nets:
        if n[0].endswith(b"_nomap"):                     # owner opted out of location services
            continue
        aps.append({"macAddress": ":".join("%02x" % b for b in n[1]),
                    "signalStrength": n[3], "channel": n[2]})
        if len(aps) >= max_aps:
            break
    return aps