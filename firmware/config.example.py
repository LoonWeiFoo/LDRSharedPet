# Copy this file to config.py (git-ignored) and fill it in for EACH keychain.
# Upload it to the board next to the files in src/.

DEVICE_ID = "keychain-a"        # "keychain-b" on the other unit
PARTNER_ID = "keychain-b"       # "keychain-a" on the other unit
DEVICE_TOKEN = "change-me"      # must match the token registered for this device (software/README.md)
PARTNER_NAME = "Partner"        # shown on screen, e.g. "Yun" / "Shon"
PET_NAME = "Pip"
BLE_NAME = "LDRPet-A"           # "LDRPet-B" on the other unit

# Wi-Fi networks tried in order (phone hotspot first)
WIFI = [
    ("PhoneHotspot", "password"),
]

# Paste the function URL printed by `firebase deploy` (no trailing slash)
API_URL = "https://REGION-PROJECT.cloudfunctions.net/api"

# Power behaviour (tune with the measurements in TESTING.md)
POLL_MINUTES = 5        # timer wake to check for messages
AWAKE_SECONDS = 20      # stay awake this long after the last button press
MAX_RECORD_S = 5        # longest voice note

# Pin map (GPIO numbers) - see hardware/pinmap.csv
PINS = {
    "SDA": 3, "SCL": 4, "I2C_POWER": 7,
    "NEOPIXEL": 33, "NEOPIXEL_POWER": 21,
    "B1": 5, "B2": 6, "B3": 9, "B4": 10,
    "MOTOR": 11, "PIEZO": 12,
    "MIC_PWR": 15, "MIC_SCK": 18, "MIC_WS": 17, "MIC_SD": 16,
}

OLED_FLIP = True
