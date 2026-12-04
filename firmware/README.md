# Firmware (MicroPython, Feather ESP32-S3)

The same code runs on both keychains. Only `config.py`, copied from [`config.example.py`](config.example.py), is different on each.

## Tools

| Tool | What it's for |
| --- | --- |
| MicroPython firmware: `ESP32_GENERIC_S3`, **standard** build ([micropython.org/download](https://micropython.org/download/ESP32_GENERIC_S3/)) | Runs on the Feather. Use the standard build, not `SPIRAM_OCT`: the Feather's 2 MB PSRAM is quad-SPI, not octal. |
| `esptool` (`pip install esptool`) | Erase and flash the firmware |
| Thonny, or VS Code + MicroPico | Editor, REPL and file upload. Thonny is the quickest to get going. |
| `mpremote` (`pip install mpremote`) | Copy files, run scripts and install libraries from the command line |
| Wokwi ([wokwi.com](https://wokwi.com)), MicroPython on ESP32-S3 | Simulate the OLED UI, buttons and buzzer logic. Use an LED to stand in for the motor. As far as we know, Wokwi has no INMP441 part. |
| nRF Connect app (iOS/Android) | Check the keychain's BLE service before the phone app exists |

Libraries: `machine.I2S`, `neopixel`, `bluetooth`, `asyncio`, `requests` are built in or frozen. `ssd1306` and `aioble` come from micropython-lib (see Flashing step 4).

## Flashing

1. **Enter the bootloader.** Plug in USB-C, hold **BOOT**, tap **RST**, then release BOOT.
2. **Erase and flash** (replace the port and file name with yours):
   ```bash
   esptool.py --chip esp32s3 --port /dev/tty.usbmodem* erase_flash
   esptool.py --chip esp32s3 --port /dev/tty.usbmodem* write_flash -z 0 ESP32_GENERIC_S3-<version>.bin
   ```
   Press RST afterwards. Check with `mpremote exec "import gc; print(gc.mem_free())"`; with PSRAM working this should report well over 1 MB free.
3. **Run the bring-up test** before copying the app: `mpremote run firmware/tests/bringup.py` (see Round 1 below).
4. **Install libraries:**
   ```bash
   mpremote mip install ssd1306
   mpremote mip install aioble
   mpremote exec "import requests" || mpremote mip install requests
   ```
5. **Create this device's config** and copy everything over:
   ```bash
   cp firmware/config.example.py firmware/config.py     # edit it: IDs, token, Wi-Fi, API URL
   mpremote cp firmware/config.py :config.py
   mpremote cp firmware/src/*.py :
   mpremote touch :nosleep      # while developing: stay awake at the REPL
   mpremote reset
   ```
   Delete `nosleep` (`mpremote rm :nosleep`) when you want real deep sleep.

> A board in deep sleep doesn't show up over USB. Press RST and connect within the 5-second window after a crash, or press a button to wake it, then hit Ctrl-C in `mpremote`.

## Code layout

| File | Job |
| --- | --- |
| `config.py` | Device ID, partner ID, token, Wi-Fi/hotspot credentials, API URL, pin map, timings |
| `src/main.py` | `asyncio` state machine: wake → sync → interact → sync → sleep; menu; incoming event handling |
| `src/buttons.py` | Debounce; short press, long press, B4 hold-to-talk, B1 + B4 SOS combination |
| `src/display.py` | SSD1306 pet faces, home screen, message view, menus (16 chars × 8 lines; face uses the top half) |
| `src/haptics.py` | Motor patterns (tap, hug, SOS) and piezo tones |
| `src/audio.py` | Record from the INMP441 into a PSRAM buffer as 16 kHz 16-bit WAV; mic powered only while recording |
| `src/net.py` | Wi-Fi connect, HTTPS to the Cloud Function, outbox saved to flash, event IDs, voice upload, poll/ack, weather |
| `src/ble.py` | GATT service the phone app uses for SOS ([contract](../software/docs/ble-contract.md)) |
| `src/power.py` | Deep sleep, wake sources (buttons + timer), peripheral power, MAX17048 fuel gauge |

## Button map

| Input | Action |
| --- | --- |
| **B1** short | Cycle your mood (happy → calm → tired → busy → sad); NeoPixel shows the colour |
| **B2** short | Send a hug |
| **B3** | Open the menu: presence, Space Mode, check-ins (I'm home / I'm safe / Call me), weather |
| **B4** hold | Record a voice note (up to `MAX_RECORD_S`); release to queue it |
| **B1 + B4** held 3 s | SOS: alarm on the partner's keychain, location from your phone over BLE. Never goes through the LLM. |
| In the menu | B3 = next item, B2 = select, B1 = back |

## Power plan

Two weeks on 500 mAh means about 1.5 mA on average. So the keychain:

- Sleeps between interactions and wakes on any button (ext1, ANY_LOW, on GPIO 5/6/9/10, which are all RTC-capable) or on a timer every `POLL_MINUTES` to check for messages.
- Goes straight back to sleep after a timer wake with nothing new.
- Cuts power to the OLED (GPIO 7), NeoPixel (GPIO 21) and mic (GPIO 15) before sleeping.
- Batches everything queued into one Wi-Fi session per wake.

Real-time delivery and battery life pull against each other. `POLL_MINUTES` is the trade-off; pick the final value from the measurements in [TESTING.md](../TESTING.md#round-4--battery-and-enclosure).

## Round 1 — part-by-part bring-up

Run [`tests/bringup.py`](tests/bringup.py) after each part is added on the breadboard, again after soldering, and again after the parts go into the shell.

| Part | Pass when | If it fails |
| --- | --- | --- |
| OLED | 0x3c shows in the scan; `ssd1306` draws text | Check SDA/SCL are not swapped and GPIO 7 is HIGH |
| Fuel gauge | 0x36 or 0x0b shows in the scan; voltage reads 3.7–4.2 V on battery | The battery must be plugged in for a sensible reading |
| Buttons | Each one reads 0 only while pressed | You used two legs that are always connected; move to diagonal legs |
| NeoPixel | Turns blue | GPIO 21 is not HIGH |
| Motor | Short buzz you can feel | Transistor legs in the wrong order, or the diode is backwards (the motor won't run and the diode may get hot) |
| Piezo | Audible beep; note the loudest frequency in the sweep | Check it's the passive type and driven by PWM |
| Mic | Peak level jumps when you talk; a 3 s WAV played on a laptop sounds like your voice | Swap WS/SCK; check L/R is on GND |
| BLE | nRF Connect sees the keychain's service and can read a test SOS | Check the UUIDs against the [BLE contract](../software/docs/ble-contract.md) |

## Known limits of this starter code

- `requests` is blocking, so button polling pauses during a sync. Keep syncs short.
- Only the MAX17048 fuel gauge is read. Older boards with the LC709203F (0x0B) need that chip's registers added in `power.py`.
- Weather-city changes are made from the phone app or the cloud (`/profile`), not from the keychain menu.
