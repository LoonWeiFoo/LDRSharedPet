# Cloud Function API

One HTTPS function, `api`. Every request sends:

```
X-Device-Id: keychain-a
Authorization: Bearer <device token>
```

The token's SHA-256 must match `users/{deviceId}.token_sha256` ([`tools/register_pair.py`](../tools/register_pair.py)). The phone app authenticates with its own keychain's ID and token. Responses are JSON; errors are `{"error": "..."}` with 400 / 401 / 404 / 429.

| Method + path | Caller | Body / query | Returns |
| --- | --- | --- | --- |
| `POST /event` | Keychain | `{"event_id", "type", "payload"}`; an `sos` payload may carry `{"wifi": [{"macAddress", "signalStrength", "channel"}, ...]}` | `{"ok": true}`, plus `"duplicate": true` on a retried `event_id`, or `"dropped": "space_mode"` |
| `POST /voice?event_id=…` | Keychain | Raw WAV (16 kHz, 16-bit mono), `Content-Type: audio/wav` | `{"ok": true}`; 429 when the hourly AI cap is reached (the keychain keeps the note and retries) |
| `GET /poll` | Keychain | — | `{"events": [{"event_id", "type", "from", "payload", "created"}]}`, oldest first, until acked |
| `POST /ack` | Keychain | `{"event_ids": [...]}` | `{"ok": true, "acked": n}` |
| `POST /sos` | Phone app | `{"event_id", "lat", "lon", "accuracy_m"}` | `{"ok": true}`; stored with `"source": "phone"` |
| `GET /sos/latest` | Partner's phone app | — | `{"sos": {"event_id", "lat", "lon", "accuracy_m", "source", "created"} \| null}` || `POST /profile` | Phone app | `{"fields": {"name": {"value", "shared"}}, "weather_city", "nickname"}` | `{"ok": true}` |
| `GET /weather` | Keychain | — | `{"city", "temp_c", "summary"}` (Open-Meteo, no key needed) |

**SOS locations.** For an `sos` event, the function uses the `wifi` router list only to ask Google's Geolocation API for a position. It saves that position with `"source": "wifi"` and sends the partner a Telegram alert. The event delivered to the partner's keychain has an empty payload, with no location. A later `POST /sos` from the phone overwrites the estimate with its GPS fix (`"source": "phone"`). See [sos.md](sos.md).
**Voice notes and AI mood suggestions.** Each voice note uses one Gemini call. The partner always gets `<event_id>-pet` (the transcript). Then, if Pip is confident about the sender's mood (0.7 or more), the partner gets `<event_id>-mood` (`{"mood", "auto": true}`) and the sender gets `<event_id>-moodset`, a `mood_set` event (`{"mood", "text"}`) they can override with B1. Otherwise the partner gets `<event_id>-pip` (Pip's comment). See [auto-mood.md](auto-mood.md).

## Event types sent by a keychain

| `type` | `payload` | Delivered to partner | Companion (Gemini) reply |
| --- | --- | --- | --- |
| `mood` | `{"mood": "happy" \| "calm" \| "tired" \| "busy" \| "sad"}` | Yes, unless sender is in Space Mode | Yes |
| `presence` | `{"presence": "online" \| "busy" \| "dnd"}` | Yes, unless sender is in Space Mode | No |
| `hug` | `{}` | Yes | No |
| `checkin` | `{"text": "I'm home" \| "I'm safe" \| "Call me"}` | Yes | Yes |
| `space_mode` | `{"on": true \| false}` | No (state only) | — |
| `sos` | `{}` | Yes, as an alarm. Location only ever arrives via `/sos`. | Never |

## Event types a keychain receives from `/poll`

`mood`, `presence`, `hug`, `checkin`, `sos` (as above), `companion`: `{"text": "<= 60 ASCII chars", "kind"?: "voice"}`, and `mood_set` (sent **to the sender**, not the partner): `{"mood", "text"}`. A `mood` event set by the AI also carries `"auto": true`.

A voice note uses one Gemini call and always starts with `<event_id>-pet`, a companion event with the transcript (`Shon: "..."`, or a "couldn't hear it" line if no speech was found). Then one of two things follows:

- **Pip is confident about the sender's mood (0.7 or more):** the partner gets `<event_id>-mood` (their face changes), and the sender gets `<event_id>-moodset`, a `mood_set` notice ("Pip thinks you're tired. Press B1 to change"). Pip doesn't comment.
- **Otherwise:** the partner gets `<event_id>-pip` with Pip's comment, and no mood changes.

In Space Mode only the transcript is sent. See [auto-mood.md](auto-mood.md).

## Reliability rules

- **Idempotent:** the event ID is the Firestore document ID, so a retried event is reported as a duplicate and never delivered twice. Companion replies use `<event_id>-pet` (and `<event_id>-pip` for Pip's reaction to a voice note).
- **At-least-once delivery:** `/poll` keeps returning an event until it's acked. Ack only after the event has been shown or felt.
- **Ordering:** `/poll` sorts by server time, so offline replays arrive in the order they were sent.
- **SOS:** the keychain's Wi-Fi `sos` event and the phone's `/sos` share one `event_id`, so the partner gets one alarm, whichever path arrives first.
