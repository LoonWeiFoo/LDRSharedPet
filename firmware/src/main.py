# LDR Pet keychain - main state machine.
#   boot / wake -> sync (send outbox, upload voice, poll inbox) -> interact while
#   buttons are in use -> final sync if anything was queued -> deep sleep.
#   Conversation mode: once a message is sent or received, stay live (screen off,
#   Wi-Fi up, polling every LIVE_POLL_S) for CONVO_MINUTES before deep sleep.
#
# Face = partner's last mood, LED = your mood.
# Button map:  B1 short = next mood   B2 short = send hug   B3 = menu
#              B4 hold = record voice note   B1 + B4 held 3 s = SOS
# In the menu:  B3 = next item   B2 = select   B1 = back
#
# Development: create an empty file called "nosleep" on the board
# (mpremote touch :nosleep) to stay awake at the REPL instead of sleeping.
import asyncio
import json
import os
import sys
import time

import neopixel
from machine import I2C, Pin

import config as C
from audio import Mic
from buttons import Buttons
from display import Display
from haptics import Haptics
from net import Net, log, new_event_id
from power import Power
from net import Net, new_event_id, wifi_scan

MOODS = ("happy", "calm", "tired", "busy", "sad")
MOOD_RGB = {"happy": (40, 28, 0), "calm": (0, 20, 40), "tired": (18, 0, 30),
            "busy": (40, 8, 0), "sad": (0, 0, 40)}
PRESENCE = ("online", "busy", "dnd")
CHECKINS = ("I'm home", "I'm safe", "Call me")
STATE_FILE = "state.json"


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def load_state():
    state = {"mood": "calm", "presence": "online", "space": False,
             "partner_mood": "calm", "last_msg": ""}
    try:
        with open(STATE_FILE) as f:
            state.update(json.load(f))
    except (OSError, ValueError):
        pass
    return state


class App:
    def __init__(self):
        p = C.PINS
        self.power = Power(C)                        # I2C pull-ups + NeoPixel on, mic off
        time.sleep_ms(250)                           # let the OLED power up and reset
        self.i2c = I2C(0, scl=Pin(p["SCL"]), sda=Pin(p["SDA"]), freq=400_000)
        try:
            self.disp = Display(self.i2c, flip=getattr(C, "OLED_FLIP", True))
        except OSError as e:                         # no screen: keep working (buzz, LED, sync)
            log("oled: missing at boot -", e)
            self.disp = NoDisplay()
        self.np = neopixel.NeoPixel(Pin(p["NEOPIXEL"]), 1)
        self.hap = Haptics(p["MOTOR"], p["PIEZO"])
        self.btn = Buttons({k: p[k] for k in ("B1", "B2", "B3", "B4")})
        self.mic = Mic(p, C.MAX_RECORD_S)
        self.net = Net(C)
        self.ble = None                              # created on first SOS only
        self.state = load_state()
        self.offline = False
        self.dirty = bool(self.net.outbox)
        self.busy = False
        self.menu_index = None                       # None = menu closed
        self.convo_until = time.ticks_ms()           # conversation mode off
        self.mood_changed_at = None                  # mood picked but not sent yet
        self.sent_note = None                        # "Sent: ..." to show after the send
        self.t_status = None                         # when your own status line went up

    # ---- helpers -------------------------------------------------------------
    def save(self):
        with open(STATE_FILE, "w") as f:
            json.dump(self.state, f)

    def led(self):
        self.np[0] = (0, 0, 0) if self.state["space"] else MOOD_RGB[self.state["mood"]]
        self.np.write()

    def show_home(self, text=None):
        if text is not None:
            self.state["last_msg"] = text
            self.save()
        batt = self.power.battery(self.i2c)
        # The face shows your PARTNER's last known mood; your own mood is the LED colour.
        self.disp.home(self.state["partner_mood"], self.state["last_msg"],
                       batt[1] if batt else None, self.offline, self.state["space"])

    def send(self, etype, payload=None, event_id=None):
        eid = self.net.queue_event(etype, payload, event_id)
        self.dirty = True
        self.start_convo()
        return eid

    # ---- cloud sync ----------------------------------------------------------
    async def sync(self, quiet=False):
        if not quiet:
            log("sync: connecting")
        try:
            online = self.net.connect()
        except Exception as e:
            log("sync: wifi error", repr(e))
            online = False
        if not online:
            log("sync: no Wi-Fi")
            self.offline = True
            return 0
        self.offline = False
        try:
            self.net.flush()
            if self.sent_note:                       # the cloud accepted your mood
                self.status_line(self.sent_note)
                self.sent_note = None
            try:
                self.net.upload_voice()
            except OSError as e:                     # e.g. 429 hourly AI cap: keep the note,
                log("sync: voice kept for later:", e)   # retry next sync, still poll
            events = self.net.poll()
            done = []
            # Show each message for at least READ_S seconds. Older moods replaced by a
            # newer one in the same batch are applied silently; if you start pressing
            # buttons, the rest are applied silently too so the screen is yours.
            read_ms = int(getattr(C, "READ_S", 2) * 1000)
            last_mood = -1
            for i, ev in enumerate(events):
                if ev.get("type") == "mood":
                    last_mood = i
            presses = self.btn.presses
            t_shown = self.t_status                  # when the last message went on screen
            self.t_status = None
            for i, ev in enumerate(events):
                show = not (ev.get("type") == "mood" and i != last_mood)
                if show and t_shown is not None:     # let the previous one be read first
                    left = read_ms - time.ticks_diff(time.ticks_ms(), t_shown)
                    if left > 0:
                        await asyncio.sleep_ms(left)
                if self.btn.presses != presses:      # you started using the buttons
                    show = False
                if show:
                    t_shown = time.ticks_ms()
                await self.handle_incoming(ev, show)
                done.append(ev["event_id"])
            self.net.ack(done)
            self.dirty = bool(self.net.outbox)
            if events or not quiet:
                log("sync: ok,", len(events), "new")
            return len(events)
        except Exception as e:                       # any failure: stay usable, retry later
            log("sync failed:", repr(e))
            self.offline = True
            self.net.disconnect()                    # start the next try from a clean radio
            return 0
        # Wi-Fi stays connected between checks (reconnecting every few seconds costs
        # 2-4 s and more battery); deep sleep switches the radio off anyway.

    async def handle_incoming(self, ev, show=True):
        """Update state for one incoming event. show=False (a newer message is
        already queued, or you started pressing buttons) updates silently."""
        t, pl, who = ev.get("type"), ev.get("payload", {}), C.PARTNER_NAME
        self.start_convo()
        if t == "sos":                                 # an SOS is always shown and sounded
            self.disp.on()
            self.disp.message("SOS", "%s needs you. Check your phone." % who)
            await self.hap.sos_alarm()
            self.state["last_msg"] = "SOS from %s - check phone" % who
            self.save()
            self.btn.last_activity = time.ticks_ms()
            return
        buzz, text = None, None
        if t == "mood":
            self.state["partner_mood"] = pl.get("mood", "calm")
            text, buzz = "%s feels %s" % (who, self.state["partner_mood"]), self.hap.tap
        elif t == "presence":
            text = "%s is %s" % (who, pl.get("presence", "?"))
        elif t == "hug":
            text, buzz = "%s sent you a hug" % who, self.hap.hug
        elif t == "checkin":
            text, buzz = "%s: %s" % (who, pl.get("text", "")), self.hap.tap
        elif t == "companion":
            text, buzz = pl.get("text", ""), self.hap.chirp
        elif t == "mood_set":  # Pip set MY mood from my voice note
            m = pl.get("mood")
            if m in MOODS:
                self.state["mood"] = m
                self.state["sent_mood"] = m  # B1 starts from here and won't re-send it
                self.save()
                self.led()  # LED shows my new mood
            text, buzz = pl.get("text", "Pip updated your mood"), self.hap.tap
        if text is None:
            return
        if text is None:
            return
        if not show:
            self.state["last_msg"] = text
            self.save()
            return
        self.disp.on()                                 # wake the screen before buzzing
        self.show_home(text)
        if buzz:
            await buzz()
        self.btn.last_activity = time.ticks_ms()      # keep the screen up so it can be read

    # ---- actions ---------------------------------------------------------------
    async def next_mood(self):
        i = (MOODS.index(self.state["mood"]) + 1) % len(MOODS)
        self.state["mood"] = MOODS[i]
        self.save()
        self.led()
        self.mood_changed_at = time.ticks_ms()        # sent once you stop on it (commit_mood)
        self.show_home("You feel %s" % self.state["mood"])

    def commit_mood(self, force=False):
        """Send the mood you stopped on, once it has been left alone for
        MOOD_SETTLE_S - cycling through moods sends nothing in between."""
        if self.mood_changed_at is None:
            return
        settle = int(getattr(C, "MOOD_SETTLE_S", 5) * 1000)
        if not force and time.ticks_diff(time.ticks_ms(), self.mood_changed_at) < settle:
            return
        self.mood_changed_at = None
        mood = self.state["mood"]
        if self.state["space"]:
            log("mood: %s kept local (Space Mode is on)" % mood)
            return
        if self.state.get("sent_mood") == mood:
            log("mood: %s already sent - nothing to do" % mood)
            return
        log("mood: locked in", mood)
        self.state["sent_mood"] = mood
        self.send("mood", {"mood": mood})
        self.save()
        self.sent_note = "Sent: you feel %s" % mood   # shown once the cloud has it
        self.status_line("Sending: you feel %s" % mood)

    def status_line(self, text):
        """Your own confirmation line. Incoming messages wait READ_S before replacing it."""
        if self.menu_index is None and not self.busy:
            self.show_home(text)
            self.t_status = time.ticks_ms()

    async def hug(self):
        self.send("hug")
        await self.hap.tap()
        self.show_home("Hug sent!")

    async def talk(self):
        self.disp.message(C.PET_NAME, "Listening... let go of B4 to send")
        # Pressing B1 while recording means the user is going for SOS: stop and discard.
        wav = await self.mic.record(lambda: self.btn.is_down("B4") and not self.btn.is_down("B1"))
        if self.btn.is_down("B1"):
            self.disp.message("SOS", "Keep holding B1 + B4...")
            return
        secs, peak = self.mic.seconds(wav), self.mic.peak(wav)
        log("voice: %.1f s, peak %d (speech is usually 1000+)" % (secs, peak))
        if secs < 0.5:
            self.show_home("Too short - hold B4 while you talk")
            return
        if peak < getattr(C, "MIC_MIN_PEAK", 150):
            self.show_home("Mic heard nothing - check the mic wiring")
            return
        self.net.save_voice(wav)
        self.dirty = True
        self.start_convo()
        self.show_home("Voice note ready to send")

    async def sos(self):
        eid = new_event_id(C.DEVICE_ID)
        self.disp.message("SOS", "Sending... keep your phone near")
        await self.hap.buzz([(100, 100)] * 3)
        aps = wifi_scan()  # nearby routers -> cloud estimates position
        log("sos: wifi scan found", len(aps))
        self.send("sos", {"wifi": aps}, event_id=eid)
        await self.sync()  # send the Wi-Fi SOS now: partner + Telegram alerted at once
        self.disp.message("SOS", "Alert sent. Looking for phone...")
        if self.ble is None:
            from ble import SosLink
            self.ble = SosLink(C)
        phone_ok = await self.ble.send_sos(eid, timeout_s=120)
        log("sos: phone ok =", phone_ok)
        msg = "SOS sent" + (" with location" if phone_ok else " (no phone: no location)")
        log("sos:", msg)
        self.show_home(msg)
        await self.sync()

    # ---- menu ------------------------------------------------------------------
    def menu_items(self):
        return ["Presence: " + self.state["presence"],
                "Space Mode: " + ("on" if self.state["space"] else "off")] + \
               list(CHECKINS) + ["Weather", "Back"]

    async def menu_input(self, name, kind):
        items = self.menu_items()
        if name == "B3" and kind == "short":
            self.menu_index = (self.menu_index + 1) % len(items)
        elif name == "B1" and kind == "short":
            self.menu_index = None
        elif name == "B2" and kind == "short":
            item = items[self.menu_index]
            if item.startswith("Presence"):
                i = (PRESENCE.index(self.state["presence"]) + 1) % len(PRESENCE)
                self.state["presence"] = PRESENCE[i]
                self.save()
                if not self.state["space"]:
                    self.send("presence", {"presence": self.state["presence"]})
            elif item.startswith("Space Mode"):
                self.state["space"] = not self.state["space"]
                self.save()
                self.led()
                self.send("space_mode", {"on": self.state["space"]})
            elif item in CHECKINS:
                self.send("checkin", {"text": item})
                self.menu_index = None
                self.show_home("Sent: " + item)
                return
            elif item == "Weather":
                await self.show_weather()
                return
            else:
                self.menu_index = None
        if self.menu_index is None:
            self.show_home()
        else:
            self.disp.menu("Menu", self.menu_items(), self.menu_index)

    async def show_weather(self):
        self.disp.message("Weather", "Checking...")
        text = "No connection"
        if self.net.connect():
            try:
                w = self.net.weather()
                text = "%s: %s, %dC" % (w.get("city", "?"), w.get("summary", ""), round(w.get("temp_c", 0)))
            except OSError:
                pass
            finally:
                self.net.disconnect()
        self.disp.message("Weather", text)

    # ---- loops -------------------------------------------------------------------
    async def ui(self):
        while True:
            name, kind = await self.btn.get()
            self.busy = True
            try:
                if name == "SOS":
                    self.menu_index = None
                    await self.sos()
                elif self.menu_index is not None:
                    await self.menu_input(name, kind)
                elif name == "B1" and kind in ("short", "long"):
                    await self.next_mood()
                elif name == "B2" and kind in ("short", "long"):
                    await self.hug()
                elif name == "B3":
                    self.menu_index = 0
                    self.disp.menu("Menu", self.menu_items(), 0)
                elif name == "B4" and kind == "talk_start":
                    await self.talk()
            except Exception as e:                    # never let one action kill the UI
                sys.print_exception(e)
            finally:
                self.busy = False

    async def run(self):
        self.led()
        by_timer = self.power.woke_by_timer()
        log("boot:", "timer wake" if by_timer else
            "button wake" if self.power.woke_by_button() else "power-on/reset")
        if not by_timer:
            self.show_home()
        asyncio.create_task(self.btn.run())
        asyncio.create_task(self.ui())

        got = await self.sync()
        if by_timer and got == 0 and not self.btn.queue and not self._any_down():
            return self.sleep()                       # quiet timer wake: straight back to sleep

        if by_timer:
            self.show_home()
        while True:
            await self.awake()                        # screen on, until 20 s without a press
            self.commit_mood(force=True)
            if self.dirty:
                await self.sync()
            nosleep = _exists("nosleep")
            if not nosleep and not self.in_convo():
                return self.sleep()                   # quiet: deep sleep, check every POLL_MINUTES
            # Live idle: screen off, Wi-Fi up, check for messages every LIVE_POLL_S.
            # nosleep (development): forever.  Conversation mode: until it times out.
            self.hap.off()
            self.disp.off()
            log("idle: live (%s) - press a button to wake" %
                  ("nosleep" if nosleep else "conversation"))
            woke = await self.live_idle(None if nosleep else self.convo_until)
            if not woke:
                log("idle: conversation over - deep sleep")
                return self.sleep()
            self.disp.on()
            if self.menu_index is None and not self.busy:
                self.show_home()
            self.dirty = True       # check for messages ~3 s after the wake press, like a real wake

    # ---- conversation mode -------------------------------------------------------
    # After any message is sent or received, stay reachable (live) for CONVO_MINUTES
    # so a back-and-forth arrives in seconds; then go back to deep sleep and
    # check every POLL_MINUTES, which keeps the battery going for days.
    def start_convo(self):
        self.convo_until = time.ticks_add(time.ticks_ms(),
                                          int(getattr(C, "CONVO_MINUTES", 10) * 60_000))

    def in_convo(self):
        return time.ticks_diff(self.convo_until, time.ticks_ms()) > 0

    def live_poll_ms(self):
        if _exists("nosleep") or self.in_convo():
            return getattr(C, "LIVE_POLL_S", 10) * 1000
        return 0

    async def awake(self):
        """Screen on while buttons are in use. Sends a few seconds after the last
        press and, when live, checks for messages every LIVE_POLL_S."""
        send_after = getattr(C, "SEND_AFTER_S", 3) * 1000
        last_try = time.ticks_add(time.ticks_ms(), -60_000)
        while self.busy or self.btn.idle_ms() < C.AWAKE_SECONDS * 1000:
            self.commit_mood()
            since = time.ticks_diff(time.ticks_ms(), last_try)
            live_ms = self.live_poll_ms()
            # Background checks wait until you have left the buttons alone for a while,
            # so a network call (which pauses the buttons) never lands mid-interaction.
            live_due = (live_ms and not self.offline and since > live_ms
                        and self.btn.idle_ms() > max(send_after, 6000))
            if (not self.busy and self.btn.idle_ms() > send_after and not self._any_down() and
                    ((self.dirty and (not self.offline or since > 30_000)) or live_due)):
                last_try = time.ticks_ms()            # offline: retry at most every 30 s
                await self.sync(quiet=not self.dirty)
            await asyncio.sleep_ms(250)

    async def live_idle(self, until):
        """Screen off, polling. Returns True on a button press or an incoming
        message, False when `until` passes."""
        t_poll = time.ticks_ms()
        while not self.btn.queue and self.btn.idle_ms() >= C.AWAKE_SECONDS * 1000:
            if until is not None and time.ticks_diff(until, time.ticks_ms()) <= 0:
                return False
            every = getattr(C, "LIVE_POLL_S", 10) * 1000 or C.POLL_MINUTES * 60_000
            wait = max(every, 60_000) if self.offline else every   # no Wi-Fi: back off
            if time.ticks_diff(time.ticks_ms(), t_poll) > wait and not self._any_down():
                await self.sync(quiet=True)
                t_poll = time.ticks_ms()
            await asyncio.sleep_ms(100)
        return True

    def _any_down(self):
        return any(self.btn.is_down(b) for b in ("B1", "B2", "B3", "B4"))

    def sleep(self):
        self.hap.off()
        self.disp.off()
        if _exists("nosleep"):
            log("nosleep file present - staying awake")
            return
        self.power.sleep()


class NoDisplay:
    """Stands in for the OLED when it is not answering, so the app still runs."""
    def __getattr__(self, name):
        return lambda *a, **k: None


def start():
    try:
        asyncio.run(App().run())
    except KeyboardInterrupt:
        raise
    except Exception as e:
        sys.print_exception(e)
        try:
            log("crash:", repr(e))
        except Exception:
            pass
        if not _exists("nosleep"):
            time.sleep(5)                             # window to Ctrl-C over USB
            try:
                Power(C).sleep(1)                     # buttons can still wake it
            except Exception:
                import machine
                machine.deepsleep(60_000)


start()
