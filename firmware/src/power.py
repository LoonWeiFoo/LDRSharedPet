# Deep sleep, wake sources, peripheral power and the battery fuel gauge.
#
# Budget: 500 mAh over 2 weeks = ~1.5 mA average, so the board sleeps between
# interactions with the NeoPixel (GPIO 21) and mic (GPIO 15) unpowered. The OLED is
# wired to the always-on 3V rail, so main.py puts it to sleep (Display.off) before this runs.
import esp32
import machine
from machine import Pin

MAX17048 = 0x36
LC709203F = 0x0B


class Power:
    def __init__(self, cfg):
        self.cfg = cfg
        p = cfg.PINS
        self.i2c_pwr = Pin(p["I2C_POWER"], Pin.OUT, value=1)
        self.neo_pwr = Pin(p["NEOPIXEL_POWER"], Pin.OUT, value=1)
        self.mic_pwr = Pin(p["MIC_PWR"], Pin.OUT, value=0)

    # ---- wake reason --------------------------------------------------------
    def woke_from_sleep(self):
        return machine.reset_cause() == machine.DEEPSLEEP_RESET

    def woke_by_button(self):
        return self.woke_from_sleep() and machine.wake_reason() == machine.EXT1_WAKE

    def woke_by_timer(self):
        return self.woke_from_sleep() and machine.wake_reason() == machine.TIMER_WAKE

    # ---- battery ------------------------------------------------------------
    def battery(self, i2c):
        """Returns (volts, percent) or None. MAX17048 only; for an older board
        with the LC709203F (0x0B), add that chip's register reads here."""
        try:
            if MAX17048 not in i2c.scan():
                return None
            v = i2c.readfrom_mem(MAX17048, 0x02, 2)          # VCELL, 78.125 uV/LSB
            s = i2c.readfrom_mem(MAX17048, 0x04, 2)          # SOC, 1/256 % per LSB
            volts = ((v[0] << 8) | v[1]) * 78.125e-6
            pct = min(100, s[0] + s[1] / 256)
            return volts, int(pct)
        except OSError:
            return None

    # ---- sleep -------------------------------------------------------------
    def sleep(self, minutes=None):
        minutes = self.cfg.POLL_MINUTES if minutes is None else minutes
        self.mic_pwr.value(0)
        self.neo_pwr.value(0)
        self.i2c_pwr.value(0)
        p = self.cfg.PINS
        # GPIO 5/6/9/10 are RTC-capable on the ESP32-S3. If wake is unreliable,
        # fit external 10 kOhm pull-ups to 3V (the regulator stays on in sleep).
        buttons = tuple(Pin(p[b], Pin.IN, Pin.PULL_UP) for b in ("B1", "B2", "B3", "B4"))
        # MicroPython has no WAKEUP_ANY_LOW constant. On the ESP32-S3, ESP-IDF treats
        # "all low" as "any low" (the all-low mode only exists on the original ESP32),
        # so WAKEUP_ALL_LOW wakes the board when any one button is pressed.
        level = getattr(esp32, "WAKEUP_ANY_LOW", esp32.WAKEUP_ALL_LOW)
        esp32.wake_on_ext1(pins=buttons, level=level)
        machine.deepsleep(int(minutes * 60_000))
