# LDR Pet — paired keychains for long-distance couples

Columbia EECS E4764 AIoT · Fall 2026 · Group 20 (Loon Wei Foo, Tongxuan Li, Aparnna Ajay)

Two identical ESP32-S3 keychains share mood, presence, haptic hugs, voice notes and a discreet SOS. A shared AI pet (we called it Pip for easy reference in this repo), powered by Gemini, delivers short personalised messages between the two partners, and can **suggest a mood from what you say in a voice note**, which you can always change. It only uses information each person has chosen to share. The two keychains have identical hardware and firmware; only `firmware/config.py` (device ID, partner ID, token) is different on each.

![Wiring for one keychain](hardware/wiring/wiring-diagram.png)

## Quick start

1. **Build the hardware:** [Bill of materials](hardware/bom.csv) ·
   [Pin map](hardware/pinmap.csv) · [Wiring steps](hardware/README.md) ·
   [Print the enclosure](hardware/enclosure/README.md)
2. **Flash the firmware:** [Install tools and flash MicroPython](firmware/README.md#flashing) ·
   [Set up config.py](firmware/config.example.py) ·
   [Run the bring-up test](firmware/tests/bringup.py)
3. **Deploy the cloud:** [Set up Firebase and deploy the function](software/README.md#deploy) ·
   [API endpoints](software/docs/api.md)
4. **Set up the SOS:** [Telegram alerts and Wi-Fi positioning](software/docs/sos.md#one-time-setup) ·
   optional phone GPS relay: [App setup](software/app/README.md) · [BLE contract](software/docs/ble-contract.md)
5. **Test the pair:** [End-to-end checklist](TESTING.md)

## What's in one keychain

| Part | Per keychain | Job in the device |
| --- | --- | --- |
| Adafruit Feather ESP32-S3, 4 MB flash / 2 MB PSRAM | 1 | MCU, Wi-Fi, BLE, LiPo charger, battery fuel gauge |
| Hosyond 0.96" I2C OLED, 128×64 | 1 | Pet face, mood, messages, menus |
| 6 mm tactile switches | 4 | Mood (also overrides a mood Pip suggested), Hug, Menu, Talk (SOS = B1 + B4 held 3 s) |
| INMP441 I2S MEMS mic | 1 | Voice notes for the AI pet |
| 10 mm coin vibration motor | 1 | Hugs, SOS alert |
| MPS2222A transistor + BAT46 diode + 1 kΩ and 100 Ω resistors | 1 set | Motor driver, piezo resistor |
| PS1240 passive piezo | 1 | Tones, SOS alarm |
| 3.7 V 500 mAh LiPo, JST-PH | 1 | Power |
| KCD11 2-pin rocker switch | 1 | Off switch (EN to GND) |

The mood colour comes from the NeoPixel on the Feather itself (GPIO 33), so there's no separate RGB LED. The full BOM, including the extra parts, is in [`hardware/bom.csv`](hardware/bom.csv).

## How the system fits together

![Edge-to-cloud flow](software/docs/cloud-flow.png)

The keychains only ever make HTTPS calls to a single Cloud Function. That function is the only thing that reads or writes Firestore and calls Gemini, and it holds the Gemini key. A keychain sends its event and carries on; the partner's keychain picks it up at its next check (see [Delivery and battery](#delivery-and-battery)). SOS never reaches Gemini: it uses Wi-Fi positioning and Telegram instead (see [SOS](#sos)). Voice notes take one Gemini call, which can also update the sender's mood (see [AI mood suggestions](#ai-mood-suggestions)).

## AI mood suggestions

*Added in response to our professor's suggestion to use AI to classify emotions from messages.*

Normally you set your mood with B1. When you send a **voice note**, Pip can now do it for you:

1. One Gemini call transcribes the note and classifies how you sound in it: happy, calm, tired, busy or sad, with a confidence from 0 to 1.
2. **If it is confident (0.7 or more)**, your partner's face changes to that mood, and your keychain tells you: "Pip thinks you're tired. Press B1 to change".
3. **If it isn't**, nothing changes, and Pip comments on your message instead.

**Why the manual option stays.** AI can't classify emotions reliably from a few words: it only sees the text, not your tone, and misses sarcasm and context. So we implemented the suggestion with flexibility built in:

- the AI only acts when confident
- it always tells you what it set
- one press of B1 overrides it
- it is off in Space Mode
- each person can turn it off entirely

Design, flow diagram, privacy and limits: [`software/docs/auto-mood.md`](software/docs/auto-mood.md).

## SOS

Hold **B1 + B4 for 3 s**. No phone is needed:

1. The keychain buzzes and scans the Wi-Fi routers around it (about 2 s).
2. It sends the SOS with that router list to the Cloud Function.
3. The function asks Google's Geolocation API where those routers are (typically tens of metres in a city) and sends the partner a **Telegram message with a map pin** within seconds.
4. The partner's keychain buzzes with the SOS alarm at its next check.

If a phone is nearby, it can add a more precise GPS fix over Bluetooth, which sends a second pin marked "(phone GPS)". If Google can't place the routers, the partner still gets the alert, without a location.

Router addresses and the location go only to Google (for the lookup), Telegram (for the alert) and Firestore. They never reach Gemini, the pet's memory or the logs. Sequence diagram, setup, testing and limits: [`software/docs/sos.md`](software/docs/sos.md).

## Delivery and battery

A keychain can only receive a message while its Wi-Fi radio is on, and Wi-Fi is the main drain on a 500 mAh cell. So each keychain moves between three states:

| State | Screen | Wi-Fi | Checks for messages | Ends when |
| --- | --- | --- | --- | --- |
| **Awake** | on | on | every `LIVE_POLL_S` while live | `AWAKE_SECONDS` (20 s) with no press or message |
| **Conversation mode** | off | on | every `LIVE_POLL_S` (3–10 s) | `CONVO_MINUTES` (10 min) with no message sent or received |
| **Deep sleep** | off | off | wakes every `POLL_MINUTES` (1–2 min) | a button press or the timer |

Sending or receiving anything starts (or restarts) conversation mode. In practice the first message after a quiet spell arrives within `POLL_MINUTES`, and replies during an exchange arrive in seconds. Instant delivery *and* weeks of battery would need the radio to sleep between router beacons ("auto light sleep"), which stock MicroPython does not offer.

The original 2-week target (about **1.5 mA average**, 500 mAh ÷ 336 h) needs a long `POLL_MINUTES`. With checks every 1–2 minutes we expect days rather than weeks; [TESTING.md](TESTING.md#round-4--battery-and-enclosure) has the current log to measure it and pick the final settings. A `nosleep` file on the board keeps it in conversation mode permanently (development and demos).

## Repository layout

```
ldr-pet/
├── README.md                  ← you are here
├── TESTING.md                 ← end-to-end checklist + power and enclosure tests
├── firmware/                  ← MicroPython for the Feather ESP32-S3
│   ├── README.md              ← tools, flashing, button map, power plan, part tests
│   ├── config.example.py      ← copy to config.py per device (git-ignored)
│   ├── src/                   ← main, buttons, display, haptics, audio, net, ble, power
│   └── tests/                 ← bringup.py (part by part), mic_debug.py, tls_test.py
├── hardware/
│   ├── README.md              ← wiring procedure, motor driver, tools
│   ├── bom.csv · pinmap.csv
│   ├── wiring/                ← wiring diagram (+ Fritzing/KiCad files)
│   └── enclosure/             ← 3D-print guide, CAD, STLs
└── software/
    ├── README.md              ← cloud + AI companion, deploy steps
    ├── cloud/                 ← Firebase Cloud Function (Python), rules, prompt
    ├── docs/                  ← auto-mood.md, sos.md, api.md, firestore-schema.md, ble-contract.md
    ├── app/                   ← phone app (optional SOS GPS relay) spec and project
    └── tools/fake_keychain.py ← two simulated keychains for testing without hardware
```

## Secrets

`firmware/config.py`, `firmware/config_b.py`, `software/cloud/.env*` and any service-account JSON are git-ignored. Only `config.example.py` and `.env.example` are committed. Device tokens, the Wi-Fi password, the Gemini key, the Telegram bot token and the Geolocation API key must never be committed: this repository is public. Keys live in the function's secret store (`firebase functions:secrets:set`); Telegram chat IDs go in `software/cloud/.env`.
