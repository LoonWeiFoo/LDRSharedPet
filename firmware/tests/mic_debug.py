# mic_debug.py - find out why the INMP441 test fails
# Run from the repo root:  mpremote run firmware/tests/mic_debug.py
# Talk or clap for the whole run.

from machine import Pin, I2S
import time, struct

PIN_MIC_VDD, PIN_SCK, PIN_WS, PIN_SD = 15, 18, 17, 16

vdd = Pin(PIN_MIC_VDD, Pin.OUT, value=1, drive=Pin.DRIVE_3)
time.sleep_ms(200)

# 1. Is anything arriving on SD? Read without I2S: SD should change while clocks run.
sd = Pin(PIN_SD, Pin.IN)
print("SD idle level (no clock):", sd.value())

# 2. Read BOTH channels, to see whether L/R is really tied to GND.
mic = I2S(0, sck=Pin(PIN_SCK), ws=Pin(PIN_WS), sd=Pin(PIN_SD), mode=I2S.RX,
          bits=32, format=I2S.STEREO, rate=16000, ibuf=8000)
buf = bytearray(2048)
time.sleep_ms(300)                       # the mic needs ~85 ms to start after clocks begin

left_peak = right_peak = 0
raw_nonzero = 0
t0 = time.time()
while time.time() - t0 < 4:
    n = mic.readinto(buf)
    for i in range(0, n, 8):             # stereo: left word, then right word
        l = struct.unpack_from("<i", buf, i)[0]
        r = struct.unpack_from("<i", buf, i + 4)[0]
        if l or r:
            raw_nonzero += 1
        left_peak = max(left_peak, abs(l >> 8))
        right_peak = max(right_peak, abs(r >> 8))
mic.deinit()
vdd.value(0)

print("non-zero frames:", raw_nonzero)
print("left peak :", left_peak)
print("right peak:", right_peak)

if raw_nonzero == 0:
    print("RESULT: nothing at all on SD.")
    print(" - Check W09 SD goes to A2, W07 SCK to A0, W08 WS to A1 (not swapped).")
    print(" - Check the mic has power: W10 VDD on A3, W11 GND on driver A2.")
    print(" - Try powering VDD from the 3V rail instead of A3 to rule out the GPIO.")
elif right_peak > 4 * max(left_peak, 1):
    print("RESULT: data is on the RIGHT channel, so L/R is not tied to GND.")
    print(" - Fix W12 (L/R to GND), or keep it and read the right channel in firmware.")
elif left_peak > 4 * max(right_peak, 1):
    print("RESULT: left channel works. If the bring-up test still failed,")
    print(" the mic was simply too quiet then: speak closer or clap and rerun.")
else:
    print("RESULT: data on both channels at similar level: likely noise.")
    print(" - SCK and WS may be swapped, or a joint is intermittent. Reflow W07-W09.")
