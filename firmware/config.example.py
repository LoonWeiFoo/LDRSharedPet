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
POLL_MINUTES = 1        # deep sleep: wake this often to check for messages (2 = longer battery)
AWAKE_SECONDS = 20      # screen stays on this long after the last button press
CONVO_MINUTES = 10      # after a message is sent or received, stay live this long
LIVE_POLL_S = 10        # while live (conversation or nosleep): check this often (0 = off)
SEND_AFTER_S = 3        # send queued hugs etc. this long after the last press
MOOD_SETTLE_S = 5       # a mood is sent only after you leave it this long (no spam while cycling)
READ_S = 2              # each incoming message stays on screen at least this long
MAX_RECORD_S = 5        # longest voice note

# Display
OLED_FLIP = True        # OLED mounted pins-down; set False if the image shows upside down

# Pin map (GPIO numbers) - see hardware/pinmap.csv
PINS = {
    "SDA": 3, "SCL": 4, "I2C_POWER": 7,     # GPIO 7 powers the I2C pull-ups
    "NEOPIXEL": 33, "NEOPIXEL_POWER": 21,
    "B1": 5, "B2": 6, "B3": 9, "B4": 10,
    "MOTOR": 11, "PIEZO": 12,
    "MIC_PWR": 15, "MIC_SCK": 18, "MIC_WS": 17, "MIC_SD": 16,
}
