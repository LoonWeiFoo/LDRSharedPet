# LDRSharedPet

## Overview
The two keychains are built the same way. Only config.py differs between them (device ID, partner ID). Each one has a Feather ESP32-S3, a 0.96" OLED, 4 buttons, an INMP441 mic, a coin vibration motor driven through a 2N2222, a piezo buzzer and a 500 mAh LiPo. The BOM has no separate RGB LED, so the mood colour uses the NeoPixel already on the Feather (GPIO 33).

Diagrams: 
<img width="1344" height="742" alt="Tab 1 widget" src="https://github.com/user-attachments/assets/0ef7c4b7-43c5-489d-ade1-e9b7f2fe77a9" />

<img width="1344" height="834" alt="Tab 1 widget (3)" src="https://github.com/user-attachments/assets/5c1b4c80-98a1-4179-b9e5-7ab7d8b27c03" />

**Folder Directory**

firmware/: the code that runs on the ESP32-S3 keychains (Arduino or PlatformIO sketches)

hardware/: wiring diagrams, schematics, pin maps, the parts list, enclosure or 3D-print files

software/: everything off the device, such as the phone app, Firebase/Firestore config and rules, and Gemini backend code

Quick-start Links: 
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

