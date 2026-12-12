# LDR Pet — paired keychains for long-distance couples

Columbia EECS E4764 AIoT · Fall 2026 · Group 20 (Loon Wei Foo, Tongxuan Li, Aparnna Ajay)

Two identical ESP32-S3 keychains share mood, presence, haptic hugs, voice notes and a discreet SOS. A shared AI pet, powered by Gemini, delivers short personalised messages between the two partners. It only uses information each person has chosen to share. The two keychains have identical hardware and firmware; only `firmware/config.py` (device ID, partner ID, token) is different on each.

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
4. **Install the phone app:** [App setup](software/app/README.md) ·
   [BLE contract](software/docs/ble-contract.md)
5. **Test the pair:** [End-to-end checklist](TESTING.md)

## What's in one keychain

| Part | Per keychain | Job in the device |
| --- | --- | --- |
| Adafruit Feather ESP32-S3, 4 MB flash / 2 MB PSRAM | 1 | MCU, Wi-Fi, BLE, LiPo charger, battery fuel gauge |
| Hosyond 0.96" I2C OLED, 128×64 | 1 | Pet face, mood, messages, menus |
| 6 mm tactile switches | 4 | Mood, Hug, Menu, Talk (SOS = B1 + B4 held 3 s) |
| INMP441 I2S MEMS mic | 1 | Voice notes for the AI pet |
| 10 mm coin vibration motor | 1 | Hugs, SOS alert |
| 2N2222 transistor + diode + 1 kΩ resistor | 1 set | Motor driver |
| PS1240 passive piezo | 1 | Tones, SOS alarm |
| 3.7 V 500 mAh LiPo, JST-PH | 1 | Power |
| KCD11 2-pin rocker switch | 1 | Off switch (EN to GND) |

The mood colour comes from the NeoPixel on the Feather itself (GPIO 33), so there's no separate RGB LED. The full BOM, including the extra parts, is in [`hardware/bom.csv`](hardware/bom.csv).

## How the system fits together

![Edge-to-cloud flow](software/docs/cloud-flow.png)

The keychains only ever make HTTPS calls to a single Cloud Function. That function is the only thing that reads or writes Firestore and calls Gemini, and it holds the Gemini key. A keychain sends its event and goes back to sleep. The partner's keychain picks up the reply the next time it wakes. SOS goes through the phone app (BLE → GPS → `/sos`) and never reaches Gemini.

## Battery budget

The 2-week target on a 500 mAh cell works out to about **1.5 mA average** (500 mAh ÷ 336 h). That's only reachable if the keychain spends most of its time in deep sleep, with the OLED (GPIO 7), mic (GPIO 15) and NeoPixel (GPIO 21) powered off and Wi-Fi used in short bursts. Delivery is therefore "next wake or poll", not instant. The poll interval is set in `config.py` and tuned using the measurements in [TESTING.md](TESTING.md#round-4--battery-and-enclosure).

## Repository layout

```
ldr-pet/
├── README.md                  ← you are here
├── TESTING.md                 ← end-to-end checklist + power and enclosure tests
├── firmware/                  ← MicroPython for the Feather ESP32-S3
│   ├── README.md              ← tools, flashing, button map, power plan, part tests
│   ├── config.example.py      ← copy to config.py per device (git-ignored)
│   ├── src/                   ← main, buttons, display, haptics, audio, net, ble, power
│   └── tests/bringup.py       ← part-by-part bring-up script
├── hardware/
│   ├── README.md              ← wiring procedure, motor driver, tools
│   ├── bom.csv · pinmap.csv
│   ├── wiring/                ← wiring diagram (+ Fritzing/KiCad files)
│   └── enclosure/             ← 3D-print guide, CAD, STLs
└── software/
    ├── README.md              ← cloud + AI companion, deploy steps
    ├── cloud/                 ← Firebase Cloud Function (Python), rules, prompt
    ├── docs/                  ← api.md, firestore-schema.md, ble-contract.md
    ├── app/                   ← phone app (SOS relay) spec and project
    └── tools/fake_keychain.py ← two simulated keychains for testing without hardware
```

## Secrets

`firmware/config.py`, `software/cloud/.env*` and any service-account JSON are git-ignored. Only `config.example.py` and `.env.example` are committed.
