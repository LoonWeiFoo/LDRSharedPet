# Firmware (MicroPython, Feather ESP32-S3)

The same code runs on both keychains. Only `config.py`, copied from [`config.example.py`](config.example.py), is different on each.

## Tools

| Tool | What it's for |
| --- | --- |
| MicroPython firmware: `ESP32_GENERIC_S3`, **standard** build ([micropython.org/download](https://micropython.org/download/ESP32_GENERIC_S3/)) | Runs on the Feather. Use the standard build, not `SPIRAM_OCT`: the Feather's 2 MB PSRAM is quad-SPI, not octal. |
| `esptool` v5 (`pip install esptool`) | Erase and flash the firmware (v5 uses hyphenated commands: `erase-flash`, `write-flash`) |
| Thonny, or VS Code + MicroPico | Editor, REPL and file upload. Thonny is the quickest to get going. |
| `mpremote` (`pip install mpremote`, or `uv tool install mpremote`) | Copy files, run scripts and install libraries from the command line |
| Wokwi ([wokwi.com](https://wokwi.com)), MicroPython on ESP32-S3 | Simulate the OLED UI, buttons and buzzer logic. Use an LED to stand in for the motor. As far as we know, Wokwi has no INMP441 part. |
| nRF Connect app (iOS/Android) | Check the keychain's BLE service before the phone app exists |

Libraries: `machine.I2S`, `neopixel`, `bluetooth`, `asyncio`, `requests` are built in or frozen. `ssd1306` and `aioble` come from micropython-lib (see Flashing step 4).

## Flashing

1. **Enter the bootloader.** Plug in USB-C, hold **BOOT**, tap **RST**, then release BOOT.
2. **Erase and flash** (replace the port and file name with yours):
   ```bash
   esptool --chip esp32s3 --port /dev/cu.usbmodem* erase-flash
   esptool --chip esp32s3 --port /dev/cu.usbmodem* write-flash 0 ESP32_GENERIC_S3-<version>.bin
   ```
   Press RST afterwards. Check with `mpremote exec "import gc; print(gc.mem_free())"`; with PSRAM working this should report well over 1 MB free.
3. **Run the bring-up test** before copying the app (see Round 1 below). `mpremote run` can garble larger files, so copy it and import it instead:
   ```bash
   mpremote fs cp firmware/tests/bringup.py :bringup.py
   mpremote exec "import bringup"
   ```
4. **Install libraries:**
   ```bash
   mpremote mip install ssd1306
   mpremote mip install aioble
   mpremote exec "import requests" || mpremote mip install requests
   ```
5. **Create this device's config** and copy everything over:
   ```bash
   cp firmware/config.example.py firmware/config.py     # A: IDs, token, Wi-Fi, API URL
   cp firmware/config.example.py firmware/config_b.py   # B: the same with B's IDs and token
   mpremote fs cp firmware/src/*.py :
   mpremote fs cp firmware/config.py :config.py          # on B: firmware/config_b.py :config.py
   mpremote reset
   ```
   On the board the file is always called `config.py`. Check which unit you're on with `mpremote exec "import config; print(config.DEVICE_ID)"`.

## Working with a running keychain

- **mpremote stops the app** whenever it copies a file or runs a command. Run `mpremote reset` (or Ctrl-D in the REPL) afterwards, or the buttons will do nothing.
- **A sleeping keychain doesn't show up over USB** ("no device found"). Press a button and run the command within about 20 s. After a crash there is a 5-second window before it sleeps again.
- **Development mode:** `mpremote fs touch :nosleep` keeps the keychain awake and live; `mpremote fs rm :nosleep` returns to deep sleep and conversation mode.
- **Log:** every status line is also appended to `log.txt` on the board (rotated at 12 KB to `log.old`), so you can see what happened while it was unplugged: `mpremote cat :log.txt | tail -25`. Close the REPL with Ctrl-X; the keychain keeps running.
- **Renaming:** `mpremote fs mv` will not replace an existing file on this board. To stop `main.py` auto-running while you copy files, use `mpremote fs mv :main.py :app_main.py` only when no `app_main.py` exists, and `mpremote fs rm :main.py` before moving it back. Copying straight over `main.py` with `fs cp` also works.
- **Check sizes** with `mpremote fs ls` after copying; a truncated file usually shows up as a SyntaxError on a line that keeps moving.

## Code layout

| File | Job |
| --- | --- |
| `config.py` | Device ID, partner ID, token, Wi-Fi/hotspot credentials, API URL, pin map, timings (see [`config.example.py`](config.example.py)) |
| `src/main.py` | `asyncio` state machine: wake → sync → awake → conversation mode → deep sleep; mood lock-in; menu; incoming messages shown one at a time for `READ_S` |
| `src/buttons.py` | Debounce; short press, long press, B4 hold-to-talk, B1 + B4 SOS combination; pin interrupts catch taps made while a network call blocks the loop |
| `src/display.py` | SSD1306 pet faces, home screen, message view, menus (16 chars × 8 lines; face uses the top half); turns the image 180° and re-initialises the panel if it drops off the bus |
| `src/haptics.py` | Motor patterns (tap, hug, SOS) and piezo tones |
| `src/audio.py` | Record from the INMP441 into a PSRAM buffer as 16 kHz 16-bit WAV; mic powered only while recording; reports the peak level so silent recordings aren't sent |
| `src/net.py` | Wi-Fi connect (with radio reset), HTTPS to the Cloud Function with a timeout, outbox saved to flash, event IDs, voice upload, poll/ack, weather, `log()` to `log.txt` |
| `src/ble.py` | GATT service the phone app uses for SOS ([contract](../software/docs/ble-contract.md)) |
| `src/power.py` | Deep sleep, wake sources (buttons + timer), peripheral power, MAX17048 fuel gauge |
| `tests/` | `bringup.py` (part by part), `mic_debug.py` (which I2S channel has data), `tls_test.py` (times Wi-Fi, DNS, TCP and the HTTPS handshake to the cloud) |

## Button map

| Input | Action |
| --- | --- |
| **B1** short | Cycle your mood (happy → calm → tired → busy → sad). The NeoPixel shows *your* mood; the face shows your *partner's* last mood. Only the mood you stop on is sent, `MOOD_SETTLE_S` (5 s) after your last press: "Sending…", then "Sent: you feel …". B1 also overrides a mood Pip suggested from a voice note (see [AI mood suggestions](../software/docs/auto-mood.md)). |
| **B2** short | Send a hug |
| **B3** | Open the menu: presence, Space Mode, check-ins (I'm home / I'm safe / Call me), weather |
| **B4** hold | Record a voice note (up to `MAX_RECORD_S`); release to send it. The partner sees the transcript, then Pip's reaction |
| **B1 + B4** held 3 s | SOS: alarm on the partner's keychain, location from your phone over BLE. Never goes through the LLM. |
| In the menu | B3 = next item, B2 = select, B1 = back |

## Power plan and timing

See [Delivery and battery](../README.md#delivery-and-battery) for the three states (awake, conversation mode, deep sleep). The settings, all in `config.py`:

| Setting | Default | What it does |
| --- | --- | --- |
| `POLL_MINUTES` | 1 | Deep sleep: wake this often to check for messages. 2 roughly doubles battery life. |
| `AWAKE_SECONDS` | 20 | Screen stays on this long after the last press or message |
| `CONVO_MINUTES` | 10 | Stay live this long after a message is sent or received |
| `LIVE_POLL_S` | 10 | While live, check this often (3 = snappier replies, more power) |
| `SEND_AFTER_S` | 3 | Send hugs and other events this long after the last press |
| `MOOD_SETTLE_S` | 5 | A mood is sent only after you leave it this long |
| `READ_S` | 2 | Each incoming message stays on screen at least this long |

Before deep sleep the keychain puts the OLED to sleep, cuts power to the NeoPixel (GPIO 21) and mic (GPIO 15), and arms wake-on-button (ext1 on GPIO 5/6/9/10, all RTC-capable). MicroPython has no `WAKEUP_ANY_LOW` constant; on the ESP32-S3, `WAKEUP_ALL_LOW` means "any button pressed". Wi-Fi stays connected between checks while live, since reconnecting every few seconds costs time and battery.

## Round 1 — part-by-part bring-up

Run [`tests/bringup.py`](tests/bringup.py) after each part is added on the breadboard, again after soldering, and again after the parts go into the shell.

| Part | Pass when | If it fails |
| --- | --- | --- |
| OLED | 0x3c shows in the scan; `ssd1306` draws text | Check W22a/W22b (SCL 4, SDA 3) are not swapped, W22c/W22d give it 3V and GND, and GPIO 7 is HIGH (it powers the pull-ups). If it only fails with the case closed, the case is pressing on it. |
| Fuel gauge | 0x36 or 0x0b shows in the scan; voltage reads 3.7–4.2 V on battery | The battery must be plugged in for a sensible reading |
| Buttons | Each one reads 0 only while pressed | You used two legs that are always connected; move to diagonal legs |
| NeoPixel | Turns blue | GPIO 21 is not HIGH |
| Motor | Short buzz you can feel | Transistor legs in the wrong order, or the diode is backwards (the motor won't run and the diode may get hot) |
| Piezo | Audible beep; note the loudest frequency in the sweep | Check it's the passive type and driven by PWM |
| Mic | Peak level jumps when you talk; a 3 s WAV played on a laptop sounds like your voice | Run `tests/mic_debug.py` to see which channel has data; swap WS/SCK; check L/R is on GND |
| BLE | nRF Connect sees the keychain's service and can read a test SOS | Check the UUIDs against the [BLE contract](../software/docs/ble-contract.md) |

## Known limits of this starter code

- `requests` is blocking, so the buttons pause for 1–3 s during a cloud call. Taps made then are caught by pin interrupts and handled afterwards, and routine checks wait until the buttons have been idle for 6 s.
- A phone hotspot must have "Allow Others to Join" and "Maximize Compatibility" (2.4 GHz) on. An iPhone turns its hotspot off a minute or two after the last device leaves, which a sleeping keychain can't prevent; keep the hotspot screen open or another device connected while testing.
- Delivery is never instant while a keychain is in deep sleep: see [Delivery and battery](../README.md#delivery-and-battery).
- Only the MAX17048 fuel gauge is read. Older boards with the LC709203F (0x0B) need that chip's registers added in `power.py`.
- Weather-city changes are made from the phone app or the cloud (`/profile`), not from the keychain menu.
