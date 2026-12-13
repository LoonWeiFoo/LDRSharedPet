# Hardware

Both keychains are wired identically. Everything runs from the Feather's 3V and GND pins. The mic is powered from a GPIO pin so it is off when idle. The OLED is soldered with four wires (W22a–d) to the driver board's 3V and GND rails and the Feather's SCL/SDA, and is put to sleep in software (GPIO 7 still powers the I2C pull-ups). Adafruit notes that on this board no pins are shared and none are special bootstrapping pins, so every pin used here is safe to use. GPIO numbers come from Espressif's Arduino pin file for this Feather ([source](https://github.com/espressif/arduino-esp32/blob/master/variants/adafruit_feather_esp32s3/pins_arduino.h)).

- **Bill of materials:** [`bom.csv`](bom.csv) (what was ordered + extras not on the original BOM)
- **Pin map:** [`pinmap.csv`](pinmap.csv)
- **Enclosure:** [`enclosure/README.md`](enclosure/README.md)

![Wiring for one keychain](wiring/wiring-diagram.png)

## Pin map

| Part | Part pin | Feather pin | GPIO | Notes |
| --- | --- | --- | --- | --- |
| OLED | VCC / GND / SCL / SDA | W22c to 3V rail, W22d to GND rail, W22a SCL, W22b SDA | SCL 4, SDA 3 | Address usually 0x3C. Mounted pins-down, so the firmware turns the image 180° (`OLED_FLIP` in config.py). |
| INMP441 mic | VDD | A3 | 15 | HIGH only while recording |
| INMP441 mic | GND, L/R | GND | | L/R to GND = left channel |
| INMP441 mic | SCK | A0 | 18 | Keep I2S wires under ~10 cm |
| INMP441 mic | WS | A1 | 17 | |
| INMP441 mic | SD | A2 | 16 | |
| B1 Mood | one leg | D5 | 5 | Diagonal leg to GND; wakes from deep sleep |
| B2 Hug | one leg | D6 | 6 | Same |
| B3 Menu | one leg | D9 | 9 | Same |
| B4 Talk | one leg | D10 | 10 | Same; B1 + B4 held 3 s = SOS |
| Motor driver | 1 kΩ (R1) → MPS2222A base | D11 | 11 | PWM sets strength; BAT46 (D1) across the motor, stripe to 3V |
| Piezo | either pin, through 100 Ω (R2) | D12 | 12 | Other pin to GND; the PS1240 has no polarity |
| NeoPixel (on board) | | | data 33, power 21 | GPIO 21 HIGH to power it |
| KCD11 rocker | both terminals | EN and GND | | Closed = off; the printed "I" side means off |
| Battery | JST-PH | Battery jack | | Fuel gauge: MAX17048 at 0x36 (or LC709203F at 0x0B) |

Still free for later: the BOOT button (GPIO 0), D13 (red LED), A4, A5, SCK/MOSI/MISO, RX/TX.

## Motor driver

- D11 → 1 kΩ → transistor **base**
- Transistor **emitter** → GND
- Transistor **collector** → motor black (–) wire
- Motor red (+) wire → 3V
- Diode across the motor: **striped end (cathode) to 3V**, other end to the collector. It absorbs the voltage spike when the motor switches off.

The leg order differs between 2222 versions. The MPS2222A and PN2222A are usually E-B-C with the flat face toward you, and the P2N2222A is C-B-E. Check the datasheet for the exact part you received, then confirm with the multimeter's diode mode. Base-to-emitter and base-to-collector should each read about 0.6–0.7 V.

## Off switch

The KCD11 rocker goes between **EN** and **GND**. Closing it disables the 3.3 V regulator, so the keychain turns off when the switch is closed. That means the printed "I" side means off: mount it upside down or ignore the markings. USB charging keeps working with the switch off.

## Wiring procedure

1. **Bench-build one keychain on a breadboard, one part at a time.** Order: OLED → buttons → NeoPixel → piezo → motor driver → mic. Run that part's test in [`firmware/tests/bringup.py`](../firmware/tests/bringup.py) before adding the next.
2. **Build the second keychain** the same way on the second breadboard, and run the two-device tests in [`TESTING.md`](../TESTING.md) while everything is still easy to probe.
3. **Lay out the perfboard** to match the lid. Put the 4 switches where the lid holes are, the motor driver (transistor, diode, 1 kΩ) beside them, and pull-ups only if you need them.
4. **Cut wires to length inside a printed shell.** Solder straight to the Feather's pads (no headers) to save height. Use silicone wire for anything that bends when the lid opens.
5. **Insulate.** Heat-shrink every joint. Put Kapton on the underside of the Feather where the battery sits.
6. **Check with the multimeter before powering up.** Confirm there's no short between 3V and GND, and between BAT and GND. Confirm every connection in the pin map.
7. **First power-up on USB with the battery unplugged.** Run the I2C scan and the part tests. Plug in the battery only after that.
8. **Mount the parts.** Battery foam-taped at the back, Feather on its rails with USB-C lined up, OLED in the lid ledge, motor glued to the wall, mic port and piezo grille lined up, then screw the shell shut.

## Tools

Soldering iron and solder, flush cutters, wire strippers, multimeter, calipers, helping hands, and an inline USB-C power meter (the easiest way to measure current for the battery tests).
