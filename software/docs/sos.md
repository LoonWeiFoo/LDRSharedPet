# SOS: instant alert, Wi-Fi positioning and phone GPS

Holding **B1 + B4 for 3 s** raises the alarm. Within a few seconds the partner gets a Telegram message with a map pin, and their keychain goes off at its next check. No phone is needed.

The location comes from one or both of these sources:

| Source | How | Typical accuracy | Needs |
| --- | --- | --- | --- |
| **Wi-Fi positioning** (default) | The keychain scans nearby Wi-Fi routers; the Cloud Function asks Google's Geolocation API where they are | Tens of metres in a city | At least 2 routers Google recognises |
| **Phone GPS** (optional) | The keychain advertises over BLE; a phone reads the SOS, takes a GPS fix and posts it | A few metres | A phone running the SOS relay (or nRF Connect, by hand) |

If both arrive, the phone's GPS fix overwrites the Wi-Fi estimate in Firestore, and the partner gets a second Telegram pin marked "(phone GPS)".

## What happens on one press

```mermaid
sequenceDiagram
    participant K as Keychain A
    participant F as Cloud Function
    participant G as Google Geolocation API
    participant T as Telegram (partner)
    participant B as Keychain B
    participant P as Phone A (optional)

    K->>K: buzz x3, scan nearby Wi-Fi (~2 s)
    K->>F: POST /event (type sos, router list)
    F->>G: routers (considerIp=false)
    G-->>F: lat, lng, accuracy
    F->>F: save to Firestore sos (source=wifi)
    F->>T: SOS from Shon (Wi-Fi estimate) + map pin
    B->>F: GET /poll (next check)
    F-->>B: sos event (no location)
    Note over K,P: Optional - the phone adds a GPS fix over BLE
    K-->>P: BLE advertise, phone reads the event_id
    P->>F: POST /sos (event_id + GPS)
    F->>T: SOS from Shon (phone GPS) + map pin
    P-->>K: BLE ACK with the event_id
```

If Google can't place the routers, the partner still gets "SOS from Shon! No location yet - it will follow if their phone is nearby."

## Where it lives in the code

| File | What it does for SOS |
| --- | --- |
| `firmware/src/main.py` → `sos()` | Buzzes, calls `wifi_scan()`, queues the `sos` event with `{"wifi": [...]}`, syncs **before** the BLE wait, then waits up to 120 s for a phone |
| `firmware/src/net.py` → `wifi_scan()` | Up to 12 strongest routers as `{"macAddress", "signalStrength", "channel"}`; skips networks ending in `_nomap` |
| `firmware/src/ble.py` | BLE SOS service; accepts ACKs up to 128 bytes (see [BLE contract](ble-contract.md)) |
| `software/cloud/main.py` → `route_event` | For `sos`: takes the router list out of the payload, calls `geolocate()`, saves the fix, alerts Telegram. The partner's keychain gets the event **without** any location |
| `software/cloud/main.py` → `geolocate()` | Calls `https://www.googleapis.com/geolocation/v1/geolocate` with `considerIp: false` (otherwise Google would locate the Cloud Function's own server) |
| `software/cloud/main.py` → `route_sos` | Phone GPS path; saves with `source: "phone"` and alerts Telegram |
| `software/cloud/main.py` → `alert_partner()`, `telegram_text()` | Telegram message + map pin; optional ntfy push |

## One-time setup

All commands run from `software/` unless noted. The project ID is `eecs-e4764-aiot`; use your own if you deploy elsewhere.

### 1. Telegram bot (partner alerts)

1. In Telegram, message **@BotFather** → `/newbot` → pick a name and a username ending in `bot`. Keep the **bot token** private.
2. Both partners open the bot (`t.me/<username>`), tap **Start** and send it any message.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` in a browser and note each person's `"chat":{"id": ...}`.
4. Store the token:
   ```bash
   firebase functions:secrets:set TELEGRAM_BOT_TOKEN
   ```

### 2. Google Geolocation API (Wi-Fi positioning)

1. Enable the API:
   ```bash
   gcloud services enable geolocation.googleapis.com --project eecs-e4764-aiot
   ```
2. Console → **APIs & Services → Credentials → Create credentials → API key**. Edit the key → **API restrictions → Restrict key → Geolocation API** → Save.
3. Console → **APIs & Services → Geolocation API → Quotas**: set requests per day to a small cap (e.g. 50).
4. Store the key:
   ```bash
   firebase functions:secrets:set GEOLOCATION_API_KEY
   ```

Pricing: the Geolocation API is an Essentials SKU with 10,000 free requests per month per billing account; one SOS uses one request.

### 3. Who gets alerted (`cloud/.env`)

Each alert goes to the **partner** of the keychain that raised the SOS:

```
TELEGRAM_CHATS=keychain-a:<chat id of A's partner>,keychain-b:<chat id of B's partner>
```

With one phone (demo), put your own chat ID for both. Values only: no spaces, quotes or URLs. `cloud/.env` must stay out of git.

Optional ntfy push: add `NTFY_TOPICS=keychain-a:<topic>,keychain-b:<topic>` and an `NTFY_TOKEN` secret. The free ntfy.sh tier rate-limits by IP, and Cloud Functions share Google's IPs, so expect `429` errors; Telegram is the default.

Every secret listed in `@https_fn.on_request(secrets=[...])` must exist before deploying, even if unused.

### 4. Deploy and flash

```bash
cloud/venv/bin/python -m py_compile cloud/main.py && echo OK
firebase deploy --only functions
```

From the repo root, with the keychain awake:

```bash
mpremote cp firmware/config.py :config.py
mpremote fs cp firmware/src/main.py firmware/src/net.py firmware/src/ble.py :
mpremote reset
```

## Testing

**Wi-Fi scan on its own:**
```bash
mpremote exec "import net; aps = net.wifi_scan(); print(len(aps)); print(aps[:2])"
```

**One-press SOS:** hold B1 + B4 for 3 s. Expect "Alert sent. Looking for phone..." on the screen and a Telegram pin within about 5 s.

**Phone GPS path by hand (nRF Connect):** while the keychain shows "Looking for phone...", connect to `LDRPet-A` → read `6e4c0002-…` and copy the `event_id` → post the location (curl or an iOS Shortcut, with the device token) → write `{"event_id":"…"}` in **UTF8** to `6e4c0003-…`. The keychain shows "SOS sent with location".

**Logs:**
```bash
firebase functions:log --only api | grep -i -E "geolocate|telegram|ntfy" | tail -5
mpremote cat :log.txt | tail -5
```

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `geolocate: 404 … notFound` | Google doesn't recognise enough nearby routers. Try indoors with more Wi-Fi around |
| `geolocate: 403` | API not enabled, or the key isn't restricted to (or allowed for) the Geolocation API |
| No `geolocate` line, keychain log shows `wifi scan found 0` or `1` | Fewer than 2 routers; Google needs at least 2 |
| Telegram text arrives but no pin | Check `telegram alert failed` in the logs |
| `ntfy: 429` | ntfy.sh free-tier IP limit (see above); use Telegram |
| Keychain says "no location" after a phone ACK | ACK too late (120 s window) or doesn't match: curly quotes, wrong ID, or Byte Array instead of UTF8 |
| `401` from the API | The device token is old; re-run `tools/register_pair.py` and update both `config.py` files |

## Privacy and limits

- Router addresses and coordinates go to Google (Geolocation API) and coordinates to Telegram, in addition to Firestore. They are used only for SOS and never reach Gemini or the pet's memory.
- Logs record only HTTP status codes for geolocation and ntfy, never coordinates.
- The BLE link is not bonded yet, so a nearby device could spoof the ACK (it cannot inject a location: `/sos` needs the device token). Planned fix: LE Secure Connections bonding.
- In the shared course project, project administrators can see Firestore and logs. A real deployment would use its own project.
- Delete test locations with `firebase firestore:delete "pairs/pair-1/sos" --recursive --project eecs-e4764-aiot`.
