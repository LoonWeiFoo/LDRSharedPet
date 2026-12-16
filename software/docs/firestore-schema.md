# Firestore schema

| Path | Holds | Written by |
| --- | --- | --- |
| `users/{deviceId}` | Profile fields, each with its own `shared: true/false` flag; weather city; optional `auto_mood` switch | Phone app, the keychain's menu, or the Firebase console |
| `pairs/{pairId}/state` | Each user's mood and who set it (`mood_source`), presence, Space Mode, last seen | Function, on `/event` and on `/voice` (AI mood suggestion) |
| `pairs/{pairId}/events/{eventId}` | type (mood, presence, hug, check-in, companion, sos, mood_set), from, to, payload, created, delivered, acked | Function |
| `pairs/{pairId}/memory` | Rolling summary of recent interactions (a few lines) + the last few events | Function, after each companion reply |
| `pairs/{pairId}/sos/{eventId}` | Location, accuracy, `source` (`wifi` estimate or `phone` GPS), timestamp | Function, on an `sos` event (Wi-Fi estimate) and on `/sos` (phone GPS). The prompt builder never reads it. |

Firestore security rules ([`cloud/firestore.rules`](../cloud/firestore.rules)) deny all direct client access. Only the function, using the Admin SDK, reads and writes.

## Document shapes as implemented

```text
users/{deviceId}
  token_sha256: string          # set by tools/register_pair.py
  pair_id: string               # e.g. "pair-1"
  partner_id: string            # the other device id
  nickname: string
  weather_city: string
  profile: { <field>: { value: any, shared: bool } }   # only shared:true reaches Gemini
  ai_usage: { hour: "YYYYMMDDHH", n: int }            # hourly rate limit (a voice note uses one call)
  auto_mood: bool               # optional; false = never set this person's mood from a voice note

pairs/{pairId}
  members: [deviceA, deviceB]

pairs/{pairId}/state/{deviceId}
  mood, presence, space_mode: bool, last_seen: timestamp
  mood_source: "manual" | "ai"   # ai = suggested from a voice note (see auto-mood.md); a button press sets manual

pairs/{pairId}/events/{eventId}            # eventId comes from the keychain (dedupe key)
  type, from, to, payload: map, created: timestamp, delivered: bool, acked: bool
  # a voice note creates <id>-pet (transcript), then <id>-mood + <id>-moodset (AI mood) or <id>-pip (Pip's comment)
  # mood_set events go to the sender (to == from): {"mood", "text"}; AI-set mood events carry "auto": true

pairs/{pairId}/memory/summary
  recent: [string]   # last 8 lines: "<event> -> Pip: <reply>", or "<name> sent a voice note"; never transcripts, SOS or location
  updated: timestamp

pairs/{pairId}/sos/{eventId}               # same id as the sos event, so both location sources land in one document
  from, lat, lon, accuracy_m, created
  source: "wifi" | "phone"                # Wi-Fi positioning estimate, or the phone's GPS fix (overwrites the estimate)
```

`/poll` queries `to == device AND acked == false`. Both filters are equality filters, so Firestore serves them from single-field indexes and no composite index is needed. Sorting by `created` happens in the function.
