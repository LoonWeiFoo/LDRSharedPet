# LDR Pet keychain - main state machine.
#   boot / wake -> sync (send outbox, upload voice, poll inbox) -> interact while
#   buttons are in use -> final sync if anything was queued -> deep sleep.
#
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
from net import Net, new_event_id
from power import Power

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
        self.disp = Display(self.i2c, flip=getattr(C, "OLED_FLIP", True))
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
        self.disp.home(self.state["mood"], self.state["last_msg"],
                       batt[1] if batt else None, self.offline, self.state["space"])

    def send(self, etype, payload=None, event_id=None):
        eid = self.net.queue_event(etype, payload, event_id)
        self.dirty = True
        return eid

    # ---- cloud sync ----------------------------------------------------------
    async def sync(self):
        if not self.net.connect():
            self.offline = True
            return 0
        self.offline = False
        try:
            self.net.flush()
            self.net.upload_voice()
            events = self.net.poll()
            done = []
            for ev in events:
                await self.handle_incoming(ev)
                done.append(ev["event_id"])
            self.net.ack(done)
            self.dirty = bool(self.net.outbox)
            return len(events)
        except OSError as e:
            print("sync failed:", e)
            self.offline = True
            return 0
        finally:
            self.net.disconnect()

    async def handle_incoming(self, ev):
        t, pl, who = ev.get("type"), ev.get("payload", {}), C.PARTNER_NAME
        if t == "mood":
            self.state["partner_mood"] = pl.get("mood", "calm")
            self.show_home("%s feels %s" % (who, self.state["partner_mood"]))
            await self.hap.tap()
        elif t == "presence":
            self.show_home("%s is %s" % (who, pl.get("presence", "?")))
        elif t == "hug":
            self.show_home("%s sent you a hug" % who)
            await self.hap.hug()
        elif t == "checkin":
            self.show_home("%s: %s" % (who, pl.get("text", "")))
            await self.hap.tap()
        elif t == "companion":
            self.show_home(pl.get("text", ""))
            await self.hap.chirp()
        elif t == "sos":
            self.disp.message("SOS", "%s needs you. Check your phone." % who)
            await self.hap.sos_alarm()
            self.state["last_msg"] = "SOS from %s - check phone" % who
            self.save()
        self.btn.last_activity = time.ticks_ms()      # keep the screen up so it can be read

    # ---- actions ---------------------------------------------------------------
    async def next_mood(self):
        i = (MOODS.index(self.state["mood"]) + 1) % len(MOODS)
        self.state["mood"] = MOODS[i]
        self.save()
        self.led()
        if not self.state["space"]:
            self.send("mood", {"mood": self.state["mood"]})
        self.show_home("Mood: %s" % self.state["mood"])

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
        if self.mic.seconds(wav) < 0.5:
            self.show_home("Too short - hold B4 while you talk")
            return
        self.net.save_voice(wav)
        self.dirty = True
        self.show_home("Voice note ready to send")

    async def sos(self):
        eid = new_event_id(C.DEVICE_ID)
        self.send("sos", {}, event_id=eid)            # Wi-Fi path, no location
        self.disp.message("SOS", "Sending... keep your phone near")
        await self.hap.buzz([(100, 100)] * 3)
        if self.ble is None:
            from ble import SosLink
            self.ble = SosLink(C)
        phone_ok = await self.ble.send_sos(eid, timeout_s=30)
        await self.sync()
        msg = "SOS sent" + (" with location" if phone_ok else " (no phone: no location)")
        self.show_home(msg)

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
                elif name == "B1" and kind == "short":
                    await self.next_mood()
                elif name == "B2" and kind == "short":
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
            while self.busy or self.btn.idle_ms() < C.AWAKE_SECONDS * 1000:
                await asyncio.sleep_ms(250)
            if self.dirty:
                await self.sync()
            if not _exists("nosleep"):
                return self.sleep()
            # Development mode: instead of deep sleep, blank the screen and keep the
            # app running. A button press wakes it; it still polls every POLL_MINUTES.
            self.hap.off()
            self.disp.off()
            print("nosleep: idle - press a button to wake (Ctrl-C to stop)")
            t_idle = time.ticks_ms()
            while not self.btn.queue and self.btn.idle_ms() >= C.AWAKE_SECONDS * 1000:
                if time.ticks_diff(time.ticks_ms(), t_idle) > C.POLL_MINUTES * 60_000:
                    await self.sync()
                    t_idle = time.ticks_ms()
                await asyncio.sleep_ms(100)
            self.disp.on()
            if self.menu_index is None and not self.busy:
                self.show_home()

    def _any_down(self):
        return any(self.btn.is_down(b) for b in ("B1", "B2", "B3", "B4"))

    def sleep(self):
        self.hap.off()
        self.disp.off()
        if _exists("nosleep"):
            print("nosleep file present - staying awake")
            return
        self.power.sleep()


def start():
    try:
        asyncio.run(App().run())
    except KeyboardInterrupt:
        raise
    except Exception as e:
        sys.print_exception(e)
        if not _exists("nosleep"):
            time.sleep(5)                             # window to Ctrl-C over USB
            import machine
            machine.deepsleep(60_000)


start()
