# LDRSharedPet

## Overview
The two keychains are built the same way. Only config.py differs between them (device ID, partner ID). Each one has a Feather ESP32-S3, a 0.96" OLED, 4 buttons, an INMP441 mic, a coin vibration motor driven through a 2N2222, a piezo buzzer and a 500 mAh LiPo. The BOM has no separate RGB LED, so the mood colour uses the NeoPixel already on the Feather (GPIO 33).

