# bringup.py - part-by-part bring-up for the soldered Shared LDR Pet keychain
# Board: Adafruit Feather ESP32-S3 (MicroPython, ESP32_GENERIC_S3 build)

# Wiring this matches (the soldered prototype, not the old STEMMA QT plan): we conceptualized the tests ourselves, AI organised this
#   OLED    VCC -> driver 3V rail (W22c), GND -> driver GND rail (W22d)
#           SCL -> GPIO4 (W22a), SDA -> GPIO3 (W22b); mounted pins-down, so the image is turned 180 degrees (OLED_FLIP)
#   Mic     SCK A0/GPIO18, WS A1/GPIO17, SD A2/GPIO16, VDD A3/GPIO15 (GPIO-powered), L/R -> GND
#   Buttons B1 Mood D5/5, B2 Hug D6/6, B3 Menu D9/9, B4 Talk D10/10 (to GND, internal pull-ups)
#   Motor   D11/GPIO11 -> 1 k -> MPS2222A base (BAT46 across the motor)
#   Piezo   D12/GPIO12 -> 100 R -> PS1240 -> GND
#   Rocker  EN to GND (closed = off) - checked by hand, not in software
#
# Needs ssd1306 on the board:  mpremote mip install ssd1306
# Run:                          mpremote run bringup.py
# Each test catches its own errors, so one failure doesn't stop the rest.

from machine import Pin, I2C, PWM, I2S
import time, struct

PIN_I2C_PWR = 7 # powers the Feather's I2C pull-ups
PIN_SCL, PIN_SDA = 4, 3
PIN_MIC_VDD = 15
PIN_SCK, PIN_WS, PIN_SD = 18, 17, 16
BUTTONS = (("B1 Mood", 5), ("B2 Hug", 6), ("B3 Menu", 9), ("B4 Talk", 10))
PIN_MOTOR, PIN_PIEZO = 11, 12
PIN_NEO_PWR, PIN_NEO = 21, 33
FUEL_GAUGE = 0x36 # MAX17048 on the Feather
OLED_FLIP = True # mounted pins-down: turn the image 180 degrees

results = {}
i2c = None
oled = None


def step(name):
    print("\n=== " + name + " ===")


def record(name, ok, note=""):
    results[name] = ok
    print(("PASS " if ok else "FAIL ") + name + (" - " + note if note else ""))


def say(*lines):
    if oled is None:
        return
    oled.fill(0)
    for i, s in enumerate(lines[:6]):
        oled.text(s, 0, i * 10)
    oled.show()


# 1. I2C bus
def test_i2c():
    global i2c
    step("I2C scan")
    Pin(PIN_I2C_PWR, Pin.OUT, value=1)
    time.sleep_ms(50)
    i2c = I2C(0, scl=Pin(PIN_SCL), sda=Pin(PIN_SDA), freq=400000)
    found = i2c.scan()
    print("found:", [hex(a) for a in found])
    record("fuel gauge 0x36", FUEL_GAUGE in found)
    record("OLED on I2C", 0x3C in found or 0x3D in found,
           "" if (0x3C in found or 0x3D in found) else "check W22a-d and the OLED pads")


# 2. OLED
def test_oled():
    global oled
    step("OLED")
    found = i2c.scan()
    addr = 0x3D if 0x3D in found else 0x3C
    import ssd1306
    oled = ssd1306.SSD1306_I2C(128, 64, i2c, addr=addr)
    if OLED_FLIP:
        oled.write_cmd(0xA0)  # mirror columns
        oled.write_cmd(0xC0)# mirror rows -> 180 degree turn
        # (ssd1306.rotate(True) is the driver's normal orientation, so it doesn't flip)
    oled.fill(0)
    oled.rect(0, 0, 128, 64, 1)
    oled.text("LDR Pet", 36, 20)
    oled.text("bring-up", 32, 34)
    oled.show()
    record("OLED draws", True, "frame and text should be upright in the window")


# 3. Fuel gauge
def test_battery():
    step("Battery / fuel gauge")
    raw = i2c.readfrom_mem(FUEL_GAUGE, 0x02, 2)
    volts = ((raw[0] << 8) | raw[1]) * 78.125e-6
    soc = i2c.readfrom_mem(FUEL_GAUGE, 0x04, 2)[0]
    print("cell %.2f V, about %d %%" % (volts, soc))
    ok = 3.0 < volts < 4.4
    record("LiPo reading", ok, "" if ok else "no battery, or JST not plugged in")
    say("Battery", "%.2f V" % volts, "%d %%" % soc)


# 4. Buttons
def test_buttons(timeout_s=20):
    step("Buttons")
    pins = [(n, Pin(g, Pin.IN, Pin.PULL_UP)) for n, g in BUTTONS]
    time.sleep_ms(20)
    stuck = [n for n, p in pins if p.value() == 0]
    if stuck:
        record("buttons idle high", False, "reads pressed: " + ", ".join(stuck) +
               " (wrong leg pair, or touching the GND bus)")
        return
    print("Press each button once (B1 to B4) within", timeout_s, "s")
    seen = []
    t0 = time.time()
    while len(seen) < len(pins) and time.time() - t0 < timeout_s:
        for n, p in pins:
            if p.value() == 0 and n not in seen:
                seen.append(n)
                print("  ", n)
                say("Buttons", *seen)
        time.sleep_ms(15)
    missing = [n for n, _ in pins if n not in seen]
    record("all 4 buttons", not missing, "" if not missing else "not seen: " + ", ".join(missing))


# 5. Piezo
def test_piezo():
    step("Piezo")
    say("Piezo", "listen...")
    p = PWM(Pin(PIN_PIEZO), freq=2000, duty_u16=0)
    try:
        for f in (1500, 2700, 4000):
            p.freq(f)
            p.duty_u16(32768)
            time.sleep_ms(150)
            p.duty_u16(0)
            time.sleep_ms(60)
    finally:
        p.deinit()
        Pin(PIN_PIEZO, Pin.OUT, value=0)
    record("piezo", True, "you should have heard three rising beeps")


# 6. Motor
def test_motor():
    step("Motor")
    say("Motor", "feel it...")
    m = PWM(Pin(PIN_MOTOR), freq=1000, duty_u16=0)
    try:
        for duty in (30000, 50000, 65535):
            m.duty_u16(duty)
            time.sleep_ms(300)
            m.duty_u16(0)
            time.sleep_ms(200)
    finally:
        m.deinit()
        Pin(PIN_MOTOR, Pin.OUT, value=0)
    record("motor", True, "three buzzes, getting stronger; board must not reset")


# 7. NeoPixel
def test_neopixel():
    step("NeoPixel")
    import neopixel
    Pin(PIN_NEO_PWR, Pin.OUT, value=1)
    np = neopixel.NeoPixel(Pin(PIN_NEO), 1)
    for c in ((40, 0, 0), (0, 40, 0), (0, 0, 40)):
        np[0] = c
        np.write()
        time.sleep_ms(300)
    np[0] = (0, 0, 0)
    np.write()
    Pin(PIN_NEO_PWR, Pin.OUT, value=0)
    record("NeoPixel", True, "red, green, blue")


# 8. Mic
def test_mic(seconds=6):
    step("Mic")
    vdd = Pin(PIN_MIC_VDD, Pin.OUT, value=1, drive=Pin.DRIVE_3)
    time.sleep_ms(100)
    mic = I2S(0, sck=Pin(PIN_SCK), ws=Pin(PIN_WS), sd=Pin(PIN_SD), mode=I2S.RX,
              bits=32, format=I2S.MONO, rate=16000, ibuf=8000)
    buf = bytearray(1024)
    # The INMP441 sends junk for its first ~85 ms after the clocks start; throw away half a second so it doesn't count as "quiet".
    t_warm = time.ticks_ms()
    while time.ticks_diff(time.ticks_ms(), t_warm) < 500:
        mic.readinto(buf)
    quiet, loud = None, 0
    print("Stay quiet 2 s, then talk or clap")
    t0 = time.time()
    try:
        while time.time() - t0 < seconds:
            n = mic.readinto(buf)
            # Level = average distance from this buffer's mean (ignores any DC offset)
            vals = [struct.unpack_from("<i", buf, i)[0] >> 8 for i in range(0, n, 4)]
            mean = sum(vals) // len(vals)
            peak = sum(abs(v - mean) for v in vals) // len(vals)
            if time.time() - t0 < 2:
                quiet = peak if quiet is None else max(quiet, peak)
            else:
                loud = max(loud, peak)
            if oled:
                oled.fill(0)
                oled.text("Mic", 0, 0)
                oled.fill_rect(0, 30, min(128, peak >> 10), 12, 1)
                oled.show()
    finally:
        mic.deinit()
        vdd.value(0)
    print("quiet peak", quiet, " loud peak", loud)
    if loud == 0:
        record("mic", False, "all zeros: check SD (A2), VDD (A3), GND, L/R")
    else:
        record("mic", loud > 3 * max(quiet or 1, 1), "loud should be well above quiet")


TESTS = (test_i2c, test_oled, test_battery, test_buttons,
         test_piezo, test_motor, test_neopixel, test_mic)

for t in TESTS:
    try:
        t()
    except Exception as e:
        record(t.__name__, False, repr(e))
        if t is test_i2c:
            print("I2C failed, so the OLED and battery tests are skipped")
            break

print("\n=== Summary ===")
for name, ok in results.items():
    print(("PASS " if ok else "FAIL ") + name)
fails = [n for n, ok in results.items() if not ok]
say("Bring-up done", "%d fail(s)" % len(fails), *fails[:4])
print("\nRocker (by hand): flip it - the board should switch off; flip back - it boots again.")
