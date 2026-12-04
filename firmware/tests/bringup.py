# Round 1 part-by-part bring-up. Run from a computer with:
#   mpremote run firmware/tests/bringup.py
# It does not need config.py or any other file on the board.
# Pass criteria for each part are in firmware/README.md.
from machine import Pin, I2C, PWM, I2S
import neopixel
import time

Pin(7, Pin.OUT, value=1)    # STEMMA QT (OLED) power on
Pin(21, Pin.OUT, value=1)   # NeoPixel power on
time.sleep_ms(50)

# I2C: expect 0x3c (OLED) + 0x36 or 0xb (fuel gauge)
i2c = I2C(0, scl=Pin(4), sda=Pin(3), freq=400000)
print("I2C devices:", [hex(a) for a in i2c.scan()])

# NeoPixel: should turn blue
np = neopixel.NeoPixel(Pin(33), 1)
np[0] = (0, 0, 40)
np.write()

# Motor: short buzz you can feel
m = PWM(Pin(11), freq=1000, duty_u16=40000)
time.sleep(0.3)
m.duty_u16(0)

# Piezo: beep, then a 2-5 kHz sweep - note the loudest frequency
bz = PWM(Pin(12), freq=3000, duty_u16=32768)
time.sleep(0.2)
for f in range(2000, 5001, 250):
    bz.freq(f)
    time.sleep_ms(120)
bz.duty_u16(0)

# Mic: power it, read one block, print the peak level
Pin(15, Pin.OUT, value=1)
time.sleep_ms(100)
mic = I2S(0, sck=Pin(18), ws=Pin(17), sd=Pin(16), mode=I2S.RX,
          bits=32, format=I2S.MONO, rate=16000, ibuf=16000)
buf = bytearray(4096)
n = mic.readinto(buf)
peak = 0
for i in range(0, n, 4):
    s = int.from_bytes(buf[i + 2:i + 4], "little")
    s = s - 65536 if s > 32767 else s
    peak = max(peak, abs(s))
print("mic bytes:", n, "peak:", peak, "(talk near it and rerun: peak should jump)")
mic.deinit()
Pin(15, Pin.OUT, value=0)

# Buttons: each should read 0 only while pressed (Ctrl-C to stop)
btns = {n: Pin(g, Pin.IN, Pin.PULL_UP) for n, g in (("B1", 5), ("B2", 6), ("B3", 9), ("B4", 10))}
while True:
    print({n: p.value() for n, p in btns.items()})
    time.sleep(0.2)
