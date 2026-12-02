# Software
## Cloud and AI companion (Firestore + Gemini)

The keychains only ever make HTTPS calls to the Cloud Function. The function is the only thing that reads or writes Firestore and calls Gemini, and it holds the Gemini API key. That way, whatever the companion knows stays in the cloud, behind rules you control, and a keychain sends its event and goes back to sleep without waiting for the AI.
<img width="1344" height="742" alt="image" src="https://github.com/user-attachments/assets/d5ebe49a-4c97-48e3-ab7c-86dcc7dfcffc" />

**A sends and goes back to sleep. The function does the AI work, and B collects the reply the next time it wakes. The SOS path (dashed) reaches the function but never goes to Gemini.**

## Firestore Layout
| Path | Holds | Written by |
| --- | --- | --- |
| `users/{deviceId}` | Profile fields, each with its own `shared: true/false` flag; weather city | Phone app or the keychain's menu |
| `pairs/{pairId}/state` | Each user's mood, presence, Space Mode, last seen | Function, on `/event` |
| `pairs/{pairId}/events/{eventId}` | type (mood, hug, check-in, voice, companion, sos), from, to, payload, created, delivered, acked | Function |
| `pairs/{pairId}/memory` | Rolling summary of recent interactions (a few lines) + the last few events | Function, after each companion reply |
| `pairs/{pairId}/sos/{sosId}` | Location from the phone, timestamp | Function, on `/sos` only. The prompt builder never reads it. |

Firestore security rules: deny all direct client access. Only the function (using the Admin SDK) reads and writes. Each keychain sends a per-device token in its requests so the function knows who it is.

## Companion pipeline
1.  Trigger. /event (mood, hug, check-in) or /voice (the recorded WAV).
2.  Guards. If the event is an SOS, skip Gemini entirely. If either person has Space Mode on, deliver the raw event (or nothing) and don't call Gemini.
3.  Build the prompt. It has three parts: the pet persona and output rules, context made only of fields marked shared: true plus the memory summary, and this event.
4.  Call Gemini. Use a fast, low-cost model. For voice notes, send the audio in the same call and ask for JSON with a transcript and a pet_message.
5.  Check the output. The OLED's built-in 8×8 font fits 16 characters × 8 lines, and the pet face takes some of that, so cap the message at about 60 characters. Replace characters the font can't draw. If Gemini errors or times out, use a fallback line.
6.  Store. Write the companion event to the partner's queue and update the memory summary.
7.  Deliver. The partner's keychain picks it up on its next wake or poll, shows it, vibrates and sends an ACK.

Example prompt skeleton:
You are Pip, a small pet shared by two partners in a long-distance relationship.
Write ONE reply of at most 60 characters, warm and playful, plain ASCII.
Only use the facts below. Never mention locations or safety alerts.

Shared facts: {shared_profile_fields}
Recent history: {memory_summary}
Event: {sender_nickname} sent {event_type}: {payload_or_transcript}

## Rules the function enforces 
1. SOS events and location data never go into a prompt or the memory summary.
2. Space Mode blocks both sharing and Gemini calls for that user.
3. Profile fields not marked as shared are never read when building the prompt.
4. The Gemini key lives in the function's secret store, never in the firmware.
5. Cap requests per device per hour. That limits API cost and stops a stuck button draining the battery.

Will test all this first 
a. Run firebase emulator & fake-keychain script 
b. Use stub that carries canned gemini replies until prompt is settled 

