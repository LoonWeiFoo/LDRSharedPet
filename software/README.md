# Software: cloud, AI companion and phone app

The keychains only ever make HTTPS calls to the Cloud Function. The function is the only thing that reads or writes Firestore and calls Gemini, and it holds the Gemini API key. That way, whatever the companion knows stays in the cloud, behind rules you control, and a keychain sends its event and goes back to sleep without waiting for the AI.

![Edge-to-cloud flow](docs/cloud-flow.png)

A sends and carries on. The function does the AI work, and B collects the result at its next check: within seconds in conversation mode, or within `POLL_MINUTES` from deep sleep (see [Delivery and battery](../README.md#delivery-and-battery)). The SOS path reaches the function but never goes to Gemini: it goes to Google's Geolocation API for a position and to Telegram to alert the partner (see [SOS](#sos)).

| Folder / file | Contents |
| --- | --- |
| [`cloud/main.py`](cloud/main.py) | The Cloud Function: routing, auth, Firestore, Gemini, weather, SOS positioning and alerts |
| [`cloud/prompts/companion.txt`](cloud/prompts/companion.txt) | The pet's prompt template |
| [`cloud/firestore.rules`](cloud/firestore.rules) | Deny-all client rules |
| [`firebase.json`](firebase.json) | Functions + Firestore + emulator config |
| [`docs/api.md`](docs/api.md) | Endpoints and event types |
| [`docs/firestore-schema.md`](docs/firestore-schema.md) | Collections and fields |
| [`docs/auto-mood.md`](docs/auto-mood.md) | AI mood suggestions from voice notes: design, diagram, testing, limits |
| [`docs/sos.md`](docs/sos.md) | SOS: Wi-Fi positioning, Telegram alerts, phone GPS, setup and testing |
| [`docs/ble-contract.md`](docs/ble-contract.md) | Keychain ↔ phone SOS protocol |
| [`app/`](app/README.md) | Phone app spec and project |
| [`tools/register_pair.py`](tools/register_pair.py) | Create the two devices and their tokens |
| [`tools/fake_keychain.py`](tools/fake_keychain.py) | Two simulated keychains that run the cloud checks |

## Firestore layout

| Path | Holds | Written by |
| --- | --- | --- |
| `users/{deviceId}` | Profile fields, each with its own `shared: true/false` flag; weather city; `auto_mood` (optional, `false` turns off AI mood suggestions) | Phone app, the keychain's menu, or the Firebase console |
| `pairs/{pairId}/state` | Each user's mood and who set it (`mood_source`: `manual` for a button press, `ai` for a voice-note suggestion), presence, Space Mode, last seen | Function, on `/event` and on `/voice` |
| `pairs/{pairId}/events/{eventId}` | type (mood, hug, check-in, voice, companion, sos), from, to, payload, created, delivered, acked | Function |
| `pairs/{pairId}/memory` | Rolling summary of recent interactions (a few lines) + the last few events | Function, after each companion reply |
| `pairs/{pairId}/sos/{sosId}` | Location, accuracy, `source` (`wifi` estimate or `phone` GPS), timestamp | Function, on an `sos` event (Wi-Fi estimate) and on `/sos` (phone GPS). The prompt builder never reads it. |

Firestore security rules deny all direct client access. Only the function (using the Admin SDK) reads and writes. Each keychain sends a per-device token in its requests so the function knows who it is. Field-level detail is in [`docs/firestore-schema.md`](docs/firestore-schema.md).

## Companion pipeline

1. **Trigger.** `/event` (mood, check-in) or `/voice` (the recorded WAV). Hugs and presence are delivered as they are, without the AI.
2. **Guards.** If the event is an SOS, skip Gemini entirely. If either person has Space Mode on, deliver the raw event and don't call Gemini. A voice note sent in Space Mode is only transcribed: no mood, no profile, no memory, no persona.
3. **Moods and check-ins.** The prompt has three parts: the pet persona and output rules, context made only of fields marked `shared: true` plus the memory summary, and this event. Gemini writes Pip's reply.
4. **Voice notes: one call, then a branch.** A single Gemini call at temperature 0, with no profile or memory, returns the word-for-word transcript (empty rather than guessed), the speaker's mood (happy, calm, tired, busy, sad or none), a confidence from 0 to 1, and a short Pip comment. The partner always gets the transcript. Then:
    - **Confidence of at least 0.7:** the sender's mood is set (`mood_source: "ai"`), the partner's face changes, and the sender is told "Pip thinks you're tired. Press B1 to change". Pip's comment is not sent.
    - **Otherwise:** the partner gets Pip's comment instead, and no mood changes.

    This **AI mood suggestion** was added after our professor suggested classifying emotions from messages. Because AI can't read emotions reliably from a few words, it only changes a mood when confident, always tells the sender, and a manual B1 press overrides it. Full design: [`docs/auto-mood.md`](docs/auto-mood.md).
5. **Check the output.** The OLED's built-in 8×8 font fits 16 characters × 8 lines, and the pet face takes the top half, so the message is capped at 60 characters. Characters the font can't draw are removed. If Gemini errors or times out, a fallback line is used.
6. **Store.** Write the companion event to the partner's queue (`<event_id>-pet`) and update the memory summary. For a voice note, `<event_id>-pet` carries the transcript (`Shon: "..."`), followed by either `<event_id>-mood` (the partner's face) and `<event_id>-moodset` (the notice to the sender), or `<event_id>-pip` (Pip's comment). The memory only records that a voice note was sent, so the pet can't keep repeating an old line.
7. **Deliver.** The partner's keychain picks it up on its next wake or poll, shows it, vibrates and sends an ACK. The sender's keychain picks up its `mood_set` notice the same way.

The prompt template is [`cloud/prompts/companion.txt`](cloud/prompts/companion.txt).

## SOS

Holding B1 + B4 for 3 s raises the alarm with no phone needed. The keychain scans nearby Wi-Fi routers and sends the list with its `sos` event. The function asks Google's Geolocation API where they are, saves the estimate, and sends the partner a Telegram message with a map pin. The partner's keychain gets the alarm at its next check, without any location.

If a phone is nearby, it can add a more precise GPS fix over Bluetooth (`POST /sos`), which overwrites the estimate and sends a second pin marked "(phone GPS)". If Google can't place the routers, the partner still gets "SOS from …! No location yet".

Sequence diagram, setup, testing and troubleshooting: [`docs/sos.md`](docs/sos.md). BLE details: [`docs/ble-contract.md`](docs/ble-contract.md).

## Rules the function enforces

- SOS events and location data never go into a prompt or the memory summary.
- Space Mode blocks both sharing and Gemini calls for that user.
- Profile fields not marked as shared are never read when building the prompt.
- The Gemini, Telegram and Geolocation keys live in the function's secret store, never in the firmware.
- The Wi-Fi router list is used only for the position lookup and is not delivered to the partner's keychain. Logs record only status codes for these calls, never coordinates.
- Requests are capped per device per hour (20 AI calls; a voice note uses one). That limits API cost and stops a stuck button draining the battery. Over the cap, `/voice` returns 429 and the keychain keeps the note to retry.
- The AI never changes a mood silently: every automatic change is shown to the sender, a manual mood always overrides it, and it never runs in Space Mode or for anyone with `auto_mood: false`.

## Deploy

Prerequisites: Node.js (for the Firebase CLI), Python 3.12, a Firebase project on the Blaze plan (Cloud Functions require it), a Gemini API key, a Telegram bot token and a Google Geolocation API key (both for SOS; see [`docs/sos.md`](docs/sos.md#one-time-setup)).

```bash
npm install -g firebase-tools
firebase login
cd software
cp .firebaserc.example .firebaserc            # put your project id in it
cp cloud/.env.example cloud/.env              # set GEMINI_MODEL and TELEGRAM_CHATS
python3.12 -m venv cloud/venv && cloud/venv/bin/pip install -r cloud/requirements.txt
firebase functions:secrets:set GEMINI_API_KEY
firebase functions:secrets:set TELEGRAM_BOT_TOKEN
firebase functions:secrets:set GEOLOCATION_API_KEY
gcloud services enable geolocation.googleapis.com --project <project-id>
firebase deploy --only functions,firestore:rules
```

Every secret in the function's `secrets=[...]` list must exist before deploying, even if unused (for example `NTFY_TOKEN` when ntfy is switched off). To check the code before a deploy: `cloud/venv/bin/python -m py_compile cloud/main.py`.

The deploy prints the function URL: paste it into each keychain's `config.py` as `API_URL`. Our deployment uses the course project `eecs-e4764-aiot` (see `.firebaserc`). Then register the pair and copy the printed tokens into `config.py` / `config_b.py` and the phone app. Never paste tokens into the repo, a doc or a chat:

```bash
gcloud auth application-default login
GOOGLE_CLOUD_PROJECT=<project-id> cloud/venv/bin/python tools/register_pair.py --a-name Shon --b-name "Partner"
```

The pair ID defaults to `pair-1`; running the script again re-registers the same pair with new tokens.

## Clearing test data

From `software/`. This permanently deletes the history; keep `users/` and the `pairs/pair-1` document, which hold the pairing and tokens.

```bash
firebase firestore:delete "pairs/pair-1/events" --recursive --project eecs-e4764-aiot
firebase firestore:delete "pairs/pair-1/memory" --recursive --project eecs-e4764-aiot
firebase firestore:delete "pairs/pair-1/sos"    --recursive --project eecs-e4764-aiot
firebase firestore:delete "pairs/pair-1/state"  --recursive --project eecs-e4764-aiot   # also clears a stuck Space Mode
```

On each keychain: `mpremote fs rm :outbox.json :voice.wav :voice.json :state.json`, then `mpremote reset`.

## Test locally first (no hardware, no Gemini cost)

```bash
cd software
printf 'GEMINI_MODEL=stub\nGEMINI_STUB=1\n' > cloud/.env.local
printf 'GEMINI_API_KEY=unused\nTELEGRAM_BOT_TOKEN=unused\nGEOLOCATION_API_KEY=unused\nNTFY_TOKEN=unused\n' > cloud/.secret.local
firebase emulators:start --project demo-ldr
# second terminal
FIRESTORE_EMULATOR_HOST=localhost:8080 GOOGLE_CLOUD_PROJECT=demo-ldr \
  python tools/register_pair.py --token-a tokA --token-b tokB
python tools/fake_keychain.py --api http://127.0.0.1:5001/demo-ldr/us-central1/api \
  --token-a tokA --token-b tokB
```

`fake_keychain.py` checks mood + companion, hug, dedupe, offline replay order, Space Mode and SOS, and exits non-zero if any check fails. Its SOS events carry no Wi-Fi scan and no `TELEGRAM_CHATS` is set locally, so no positioning call or Telegram message is made. Once it passes, remove `GEMINI_STUB` to try real Gemini replies, then point the firmware at the deployed URL.
