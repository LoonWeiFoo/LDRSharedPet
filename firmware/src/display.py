# OLED (SSD1306, 128x64) - pet face on top, up to 4 lines of 16 characters below.
# Built-in framebuf font is 8x8 px, so a full screen is 16 chars x 8 lines;
# the face uses the top 32 px, leaving 4 lines (~60 chars) for messages.
import time

import ssd1306
import framebuf
from faces import FACES, W as FACE_W, H as FACE_H, TOP as FACE_TOP

W, H = 128, 64
CHARS = 16
_FACE_FB = {}

def _face_fb(mood):
    """Builds each face's framebuffer once, then reuses it."""
    fb = _FACE_FB.get(mood)
    if fb is None:
        data = FACES.get(mood, FACES["calm"])
        fb = framebuf.FrameBuffer(bytearray(data), FACE_W, FACE_H, framebuf.MONO_HLSB)
        _FACE_FB[mood] = fb
    return fb

def wrap(text, width=CHARS, lines=4):
    out, cur = [], ""
    for word in text.split():
        while len(word) > width:                      # hard-split very long words
            if cur:
                out.append(cur)
                cur = ""
            out.append(word[:width])
            word = word[width:]
        if not cur:
            cur = word
        elif len(cur) + 1 + len(word) <= width:
            cur += " " + word
        else:
            out.append(cur)
            cur = word
    if cur:
        out.append(cur)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][: width - 2] + ".."
    return out


def ascii_only(text):
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in text)


class Display:
    def __init__(self, i2c, addr=0x3C, flip=True):
        self.i2c, self.addr, self.flip = i2c, addr, flip
        for _ in range(5):                             # the panel can miss init right after power-up
            try:
                self.oled = ssd1306.SSD1306_I2C(W, H, i2c, addr=addr)
                break
            except OSError:
                time.sleep_ms(100)
        else:
            raise OSError("OLED not responding")
        self._setup()

    def _setup(self):
        time.sleep_ms(20)
        self.oled.init_display()                       # second init catches a half-reset panel
        if self.flip:                                  # OLED is mounted pins-down: turn 180 degrees
            self.oled.write_cmd(0xA0)                  # mirror columns
            self.oled.write_cmd(0xC0)                  # mirror rows

    def _do(self, fn):
        """Run one I2C write. If the panel drops off the bus (loose wire, a power dip
        from the motor), re-initialise it once instead of crashing the whole app."""
        try:
            fn()
            return True
        except OSError:
            pass
        for _ in range(3):
            time.sleep_ms(100)
            try:
                self._setup()
                fn()
                print("oled: recovered")
                return True
            except OSError:
                pass
        print("oled: not responding (check SDA/SCL/VCC wiring)")
        return False

    def on(self):
        self._do(self.oled.poweron)

    def off(self):
        self.oled.fill(0)
        self._do(self.oled.show)
        self._do(self.oled.poweroff)

    # ---- pet face -------------------------------------------------------
    def _face(self, mood, *args, **kwargs):
        # Centred, starting at row FACE_TOP: rows 0-7 stay free for battery / SP.
        self.oled.blit(_face_fb(mood), (128 - FACE_W) // 2, FACE_TOP)

    def _status(self, battery_pct=None, offline=False, space=False):
        o = self.oled
        if battery_pct is not None:
            o.text("%d%%" % battery_pct, 0, 0, 1)
        if space:
            o.text("SP", W - 16, 0, 1)
        elif offline:
            o.text("..", W - 16, 0, 1)

    # ---- screens ----------------------------------------------------------
    def home(self, mood, text="", battery_pct=None, offline=False, space=False):
        o = self.oled
        o.fill(0)
        self._face(mood)
        self._status(battery_pct, offline, space)
        for i, line in enumerate(wrap(ascii_only(text))):
            o.text(line, 0, 32 + 8 * i, 1)
        self._do(o.show)

    def message(self, title, text):
        o = self.oled
        o.fill(0)
        o.text(ascii_only(title)[:CHARS], 0, 0, 1)
        o.hline(0, 10, W, 1)
        for i, line in enumerate(wrap(ascii_only(text), lines=6)):
            o.text(line, 0, 14 + 8 * i, 1)
        self._do(o.show)

    def menu(self, title, items, index):
        o = self.oled
        o.fill(0)
        o.text(title[:CHARS], 0, 0, 1)
        o.hline(0, 10, W, 1)
        start = max(0, min(index - 2, len(items) - 6))
        for row, i in enumerate(range(start, min(start + 6, len(items)))):
            o.text((">" if i == index else " ") + items[i][: CHARS - 1], 0, 14 + 8 * row, 1)
        self._do(o.show)
