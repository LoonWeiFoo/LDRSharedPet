<!--
  Remaining TODOs: team names, hero photo, measured battery life / cost, results.
  Keep the ✍️ line in the privacy section in your own words.
-->

# Shared LDR Pet 🐾

**A pair of ESP32-S3 keychains that let long-distance couples share mood and presence through one AI pet they both look after.**

![ESP32-S3](https://img.shields.io/badge/Feather_ESP32--S3-E7352C?style=flat-square&logo=espressif&logoColor=white)
![MicroPython](https://img.shields.io/badge/MicroPython-2B2728?style=flat-square&logo=micropython&logoColor=white)
![Firebase](https://img.shields.io/badge/Firestore_%2B_Cloud_Functions-DD2C00?style=flat-square&logo=firebase&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini_API-8E75B2?style=flat-square&logo=googlegemini&logoColor=white)
![BLE](https://img.shields.io/badge/BLE-0082FC?style=flat-square&logo=bluetooth&logoColor=white)

> Course project for **EECS E4764: Artificial Intelligence of Things**, Columbia University, Fall 2026 (Prof. Fred Jiang).
> Team: Loon Wei Foo, Tongxuan Li, Aparnna Ajay

<p align="center"><!-- TODO: photo or GIF of the two keychains: docs/img/hero.jpg --></p>

---

## The idea

Messaging apps are built for conversation. Couples in long-distance relationships often want something lighter: a sign that the other person is thinking of them. Each partner carries a keychain. You press a button to share your mood or record a short voice note. A shared pet character delivers it to your partner's keychain in its own voice. If your partner is offline, the message waits in the cloud until they come back.

## Features

| | Feature | How it works |
|---|---|---|
| 🎙️ | **Pet courier** | Voice is transcribed, the Gemini API rewrites it in the pet's voice, and the result is stored in Firestore and delivered to the partner. All of this runs asynchronously. |
| 💬 | **Shared AI companion** | Short personalised responses from Gemini, based only on information users choose to share and on interaction history in Firestore |
| 🎨 | **Mood colour** | Your partner's mood shows as a colour on the Feather's built-in NeoPixel, with a gentle buzz from the vibration motor |
| 🆘 | **SOS** | Sends a high-priority alert with geolocation. **It never goes through the LLM**, and the location is never exposed to it. |
| 📶 | **BLE SOS relay** | When the keychain has no Wi-Fi, the SOS is relayed over Bluetooth Low Energy through the phone app |
| 🌙 | **Space Mode** | One switch pauses mood and presence sharing. Added after a professor raised privacy concerns. |
| ⛅ | **Weather** | Shows the partner's local weather on the OLED. The city can be changed after setup. |


## Architecture

<img width="1344" height="742" alt="System architecture: two keychains, phone app, Firebase backend and Gemini" src="https://github.com/user-attachments/assets/0ef7c4b7-43c5-489d-ade1-e9b7f2fe77a9" />

<img width="1344" height="834" alt="Keychain hardware and data flow" src="https://github.com/user-attachments/assets/5c1b4c80-98a1-4179-b9e5-7ab7d8b27c03" />

The two keychains run identical firmware. Only `config.py` differs between them: each holds its own device ID and its partner's ID.

## Hardware

Both keychains are built the same way.

| Component | Part | Notes |
|---|---|---|
| Adafruit Feather ESP32-S3, 4 MB flash / 2 MB PSRAM | 1 | MCU, Wi-Fi, BLE, LiPo charger, battery fuel gauge |
| Hosyond 0.96" I2C OLED, 128×64 | 1 | Pet face, mood, messages, menus |
| 6 mm tactile switches | 4 | Mood, Hug, Menu, Talk (SOS = B1 + B4 held 3 s) |
| INMP441 I2S MEMS mic | 1 | Voice notes for the AI pet |
| 10 mm coin vibration motor | 1 | Hugs, SOS alert |
| 2N2222 transistor + diode + 1 kΩ resistor | 1 set | Motor driver |
| PS1240 passive piezo | 1 | Tones, SOS alarm |
| 3.7 V 500 mAh LiPo, JST-PH | 1 | Power |
| KCD11 2-pin rocker switch | 1 | Off switch (EN to GND) |
**Measured:** <!-- TODO --> |

The mood colour comes from the NeoPixel on the Feather itself (GPIO 33), so there's no separate RGB LED. 
Full parts list: [`hardware/bom.csv`](hardware/bom.csv). Pin assignments: [`hardware/pinmap.csv`](hardware/pinmap.csv). Budget: under US$100 for the pair. **Actual:** <!-- TODO -->

## How the system fits together
![Wiring for one keychain](hardware/wiring/wiring-diagram.png)

![Edge-to-cloud flow](software/docs/cloud-flow.png)

The keychains only ever make HTTPS calls to a single Cloud Function. That function is the only thing that reads or writes Firestore and calls Gemini, and it holds the Gemini key. A keychain sends its event and goes back to sleep. The partner's keychain picks up the reply the next time it wakes. SOS goes through the phone app (BLE → GPS → `/sos`) and never reaches Gemini.

## Privacy by design

The privacy design came from a professor's critique, and I think it's the most interesting part of the project.
- The SOS and location data have their own pipeline. The language model never sees them.
- The companion works only from what users choose to share.
- Space Mode lets either partner go dark without having to explain.

✍️ <!-- A sentence or two in your own words: what the critique was and how it changed the design. -->

## Repository structure

```
LDRSharedPet/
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
## 🚀 Quickstart
![Wiring for one keychain](hardware/wiring/wiring-diagram.png)

1. **Build the hardware:** [Bill of materials](hardware/bom.csv) · [Pin map](hardware/pinmap.csv) · [Wiring steps](hardware/README.md) · [Print the enclosure](hardware/enclosure/README.md)
2. **Flash the firmware:** [Install tools and flash MicroPython](firmware/README.md#flashing) · [Set up config.py](firmware/config.example.py) · [Run the bring-up test](firmware/tests/bringup.py)
3. **Deploy the cloud:** [Set up Firebase and deploy the function](software/README.md#deploy) · [API endpoints](software/docs/api.md)
4. **Install the phone app:** [App setup](software/app/README.md) · [BLE contract](software/docs/ble-contract.md)
5. **Test the pair:** [End-to-end checklist](TESTING.md)

Keep `config.py` and any API keys (Gemini, Firebase service accounts) out of git: list them in `.gitignore` and commit only `config.example.py`.

## Results & lessons
<!-- TODO: what worked, what you measured (battery life on 500 mAh, end-to-end message latency), and what you'd change -->

---
<sub>Part of [Loon Wei Foo's portfolio](https://github.com/YOUR-HANDLE) · conflict data, political economy, defence policy</sub>
