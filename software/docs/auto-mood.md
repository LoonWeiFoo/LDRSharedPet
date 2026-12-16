# AI mood suggestions from voice notes

When you send a voice note, Pip reads what you said and, if it is confident about how you feel, updates your mood for your partner. You are told straight away and can change it with one press of B1.

## Why we added it

Our professor suggested that the pet should do more with Gemini than write replies: it could **classify the emotion in a message and update the sender's mood** on its own, so partners don't have to set their mood by hand every time.

We implemented the suggestion, with one deliberate change. **AI is not reliable at reading emotions from short messages.** It sees only the words, not tone of voice or context. Sarcasm, understatement and private jokes are easy to misread, and the same sentence can mean different things from different people. So the AI only **suggests** a mood:

- It changes a mood only when it is confident (0.7 or more on a 0–1 scale).
- Every automatic change is shown to the sender: "Pip thinks you're tired. Press B1 to change".
- A manual mood always wins. Pressing B1 overrides the AI's choice, exactly like any other mood change.
- It never runs in Space Mode, and each person can switch it off.

Mood stays self-reported by default; the AI saves effort when the message is clear and steps back when it isn't.

## What happens to a voice note

```mermaid
flowchart TD
    A["Hold B4 and speak"] --> B["Keychain uploads the recording: POST /voice"]
    B --> C{"Space Mode on, or auto_mood switched off?"}
    C -- yes --> D["One Gemini call: transcript only"]
    D --> E["Partner sees the transcript"]
    C -- no --> F["One Gemini call, temperature 0:<br/>transcript + mood + confidence + Pip's comment"]
    F --> G["Partner sees the transcript"]
    G --> H{"Mood is happy, calm, tired, busy or sad,<br/>with confidence of at least 0.7?"}
    H -- yes --> I["Sender's mood is set, mood_source = ai"]
    I --> J["Partner's keychain: face changes to that mood"]
    I --> K["Sender's keychain: LED changes and<br/>'Pip thinks you're tired. Press B1 to change'"]
    K --> L{"Is Pip right?"}
    L -- no --> M["Press B1: the manual mood replaces it, mood_source = manual"]
    L -- yes --> N["Nothing to do"]
    H -- no --> O["Partner sees Pip's comment instead"]
```

If the recording has no clear speech, the partner sees "… sent a voice note, but Pip couldn't hear it" and nothing else happens.

## One AI call per voice note

| Situation | What the partner gets | Gemini calls |
| --- | --- | --- |
| Clear mood, e.g. "It's been a really tiring day" | Transcript, and their face changes to *tired* | 1 |
| No clear mood, e.g. "Remember to buy milk" | Transcript, then Pip's comment | 1 |
| Space Mode | Transcript only | 1 |

The single call returns the transcript, the mood, the confidence and a short Pip comment together; the comment is only shown when the mood isn't confident. Each voice note therefore uses one of the 20 AI calls each device gets per hour.

**Why the call has no memory or shared profile:** an earlier version put Pip's persona and conversation history into the same call as the transcription, and Gemini began inventing words from the history (the same greeting repeated in every transcript). This call runs at temperature 0 with no history or profile, which keeps transcripts word for word. The trade-off is that Pip's comments on voice notes are plainer and less personal than its replies to moods and check-ins.

## Where it lives in the code

| File | What it does |
| --- | --- |
| `software/cloud/main.py` → `transcribe()` | The single Gemini call: transcript, plus mood, confidence and `pet_message` when mood suggestions are allowed |
| `software/cloud/main.py` → `route_voice` | Delivers the transcript, then either applies the mood or delivers Pip's comment |
| `software/cloud/main.py` → `apply_auto_mood()` | Sets the sender's state (`mood_source: "ai"`), sends the partner a `mood` event (`auto: true`) and the sender a `mood_set` notice |
| `software/cloud/main.py` → `AUTO_MOODS`, `MOOD_CONFIDENCE` | The five moods and the 0.7 threshold |
| `firmware/src/main.py` → `handle_incoming`, `mood_set` branch | Sets your own mood and LED, shows the notice, and records it as already sent so B1 starts from there |

Event IDs for one voice note: `<event_id>-pet` (transcript), and then either `<event_id>-mood` + `<event_id>-moodset` (confident) or `<event_id>-pip` (Pip's comment).

## Switching it off

Per person, in the Firebase console: **Firestore → `users` → the device (e.g. `keychain-a`) → add field `auto_mood`, type boolean, `false`.** Voice notes then go back to transcript + Pip's comment, and the mood only changes by hand.

## Privacy

- Only the transcript of a voice note the sender chose to send is classified. Moods, check-ins and hugs are never classified.
- The detected mood is stored only as the sender's current mood, the same field a button press sets. The transcript is never stored in Pip's memory; the memory records only that a voice note was sent.
- Function logs record whether a mood was set, never which mood or what was said.
- Nothing runs in Space Mode.

## Testing

1. On keychain A, hold B4 and say "It's been a really tiring day".
   - Keychain B: the transcript, and the face changes to *tired*.
   - Keychain A: "Pip thinks you're tired. Press B1 to change", and the LED turns the *tired* colour.
2. Press B1 on A and pick another mood: B's face follows.
3. Say "Remember to buy milk": B gets the transcript and Pip's comment; no mood changes.
4. Turn on Space Mode and send a voice note: B gets the transcript only.
5. Check the transcripts match exactly what was said.

Logs: `firebase functions:log --only api | grep -i "auto mood"` shows `auto mood: set` or `auto mood: already set`.

## Limitations

- It classifies **words only**. "I'm fine" said in a flat voice is read as fine.
- Five moods are coarse. Mixed feelings ("tired but happy") map to one of them, or to none.
- Confidence scores from a language model are not calibrated probabilities. The 0.7 threshold is a starting point, not a measured accuracy; raise it if Pip changes moods too eagerly.
- That is why the sender always sees the suggestion and can override it.
