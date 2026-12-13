# Button input: debounce by polling, and turn raw presses into events.
#
# Events put on the queue as (name, kind):
#   ("B1".."B4", "short" | "long")   normal presses
#   ("B4", "talk_start" / "talk_end" / "talk_cancel")   hold B4 to record
#   ("SOS", "combo")                 B1 + B4 held together for sos_ms
import asyncio
import time
from machine import Pin


class Buttons:
    def __init__(self, pin_map, long_ms=600, sos_ms=3000, poll_ms=20):
        self._pins = {name: Pin(gpio, Pin.IN, Pin.PULL_UP) for name, gpio in pin_map.items()}
        # A network call blocks this polling loop for 1-3 s. An interrupt on each
        # button records the press time, so a quick tap during that block is not lost.
        self._names = list(self._pins)
        self._edge = [0] * len(self._names)      # ticks_ms of the last falling edge, 0 = none
        self._released = {}                      # name -> ticks_ms of the last release seen
        for i, name in enumerate(self._names):
            self._pins[name].irq(trigger=Pin.IRQ_FALLING, handler=self._make_irq(i))
        self.long_ms = long_ms
        self.sos_ms = sos_ms
        self.poll_ms = poll_ms
        self._down = {}          # name -> ticks_ms when pressed
        self._used = set()       # buttons already consumed by talk / SOS
        self._talking = False
        self._sos_sent = False
        self.queue = []
        self.presses = 0          # counts every press, so main.py can tell you started pressing
        self._ready = asyncio.Event()
        self.last_activity = time.ticks_ms()

    def _make_irq(self, i):
        def handler(_pin):
            self._edge[i] = time.ticks_ms() or 1
        return handler

    def is_down(self, name):
        return self._pins[name].value() == 0

    def idle_ms(self):
        return time.ticks_diff(time.ticks_ms(), self.last_activity)

    def _emit(self, name, kind):
        self.queue.append((name, kind))
        self.presses += 1
        self._ready.set()
        self.last_activity = time.ticks_ms()

    async def get(self):
        while not self.queue:
            self._ready.clear()
            await self._ready.wait()
        return self.queue.pop(0)

    async def run(self):
        while True:
            now = time.ticks_ms()
            for i, name in enumerate(self._names):
                pressed = self._pins[name].value() == 0
                edge = self._edge[i]
                if pressed and name not in self._down:
                    self._down[name] = now
                    self.last_activity = now
                    self._edge[i] = 0
                elif (not pressed and name not in self._down and edge
                      and time.ticks_diff(edge, self._released.get(name, edge - 1000)) > 80):
                    # pressed and released while we were blocked: count it as a tap
                    self._edge[i] = 0
                    self._emit(name, "short")
                elif not pressed and name in self._down:
                    self._released[name] = now
                    self._edge[i] = 0
                    held = time.ticks_diff(now, self._down.pop(name))
                    if name == "B4" and self._talking:
                        self._talking = False
                        self._emit("B4", "talk_end")
                    elif name not in self._used:
                        self._emit(name, "long" if held >= self.long_ms else "short")
                    self._used.discard(name)

            if "B1" in self._down and "B4" in self._down:
                # Both held: this is (becoming) an SOS, never a talk.
                self._used.update(("B1", "B4"))
                if self._talking:
                    self._talking = False
                    self._emit("B4", "talk_cancel")
                both_ms = min(time.ticks_diff(now, self._down["B1"]),
                              time.ticks_diff(now, self._down["B4"]))
                if both_ms >= self.sos_ms and not self._sos_sent:
                    self._sos_sent = True
                    self._emit("SOS", "combo")
            elif ("B4" in self._down and not self._talking and "B4" not in self._used
                  and time.ticks_diff(now, self._down["B4"]) >= self.long_ms):
                self._talking = True
                self._used.add("B4")
                self._emit("B4", "talk_start")

            if not self._down:
                self._sos_sent = False
            await asyncio.sleep_ms(self.poll_ms)
