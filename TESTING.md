# Testing

Test in four rounds: each part on its own, one whole keychain, the pair end to end, then battery and enclosure. Repeat Round 1 after soldering and again after the parts go into the shell, since that's when wires break.

- **Round 1 — parts:** see [`firmware/README.md`](firmware/README.md#round-1--part-by-part-bring-up) and [`firmware/tests/bringup.py`](firmware/tests/bringup.py)
- **Cloud without hardware:** see [`software/tools/fake_keychain.py`](software/tools/fake_keychain.py)

## Round 2 — One keychain on its own

- [ ] Buttons stay responsive while an upload is running: a tap during a cloud call is handled as soon as the call ends, not lost
- [ ] Short press, long press and the B1 + B4 SOS combination are told apart reliably over 20 tries each
- [ ] A button wakes it from deep sleep, the wake reason is right (`boot: button wake` in `log.txt`), and it goes back to sleep on its own after `CONVO_MINUTES` (`idle: conversation over - deep sleep`)
- [ ] Brownout check: motor + Wi-Fi + piezo all at once on battery doesn't reset the board

## Round 3 — Two keychains end to end

- [ ] Mood and presence changed on A show on B's face; only the mood A stops on is sent. Time it: from deep sleep (≤ `POLL_MINUTES`) and in conversation mode (≤ `LIVE_POLL_S` + a few seconds)
- [ ] A hug from A vibrates B; B's reply hug reaches A and receipt is confirmed
- [ ] A voice note on A shows on B as the transcript of what was said, then Pip's reaction, each on screen for at least `READ_S`; a silent recording is not sent
- [ ] SOS on A: B alarms (motor + piezo), the location comes from A's phone over BLE, and no SOS data reaches the LLM
- [ ] Space Mode on A stops mood/presence sharing; SOS still works
- [ ] Weather city can be changed after setup and the forecast updates
- [ ] Offline replay: turn off B's hotspot, send 3 events from A, reconnect B. All 3 arrive once each, in order (dedupe by event ID).
- [ ] Swap `config.py` between the units: the pairing follows the config, not the hardware
- [ ] Voice note with a clear mood ("It's been a really tiring day"): B shows the transcript and its face changes to tired; A shows "Pip thinks you're tired. Press B1 to change" and its LED changes
- [ ] B1 on A after an AI suggestion: the chosen mood replaces it on B, and Firestore shows `mood_source: manual`
- [ ] Voice note with no mood ("Remember to buy milk"): B gets the transcript and Pip's comment; no mood changes
- [ ] Voice note in Space Mode: transcript only, no mood change
- [ ] Transcripts match exactly what was said

## Round 4 — Battery and enclosure

| Test | How | Target |
| --- | --- | --- |
| Current in each state | USB-C power meter, or a multimeter in series with the battery through a JST adapter: deep sleep, idle with OLED on, Wi-Fi sync, recording, motor on | Keep a table (below); work out the average for your poll interval and usage |
| Projected battery life | 500 mAh ÷ average mA | At most about 1.5 mA average for 2 weeks, 0.7 mA for 4 weeks |
| Real rundown | Full charge, normal use, log the fuel-gauge % to the cloud every hour | Matches the projection within about 20% |
| Charging when closed | Plug in with the shell shut | CHG LED visible, and the case doesn't get noticeably warm |
| Drop | From about 1 m onto a hard floor, 5 times | Still boots; battery doesn't move; lid stays on |
| Usability | Feel the motor in a pocket; read the OLED outdoors; record through the mic port | Hug can be felt; screen is readable; speech comes through clearly |

### Current log (fill in)

| State | Keychain A (mA) | Keychain B (mA) | Typical seconds per day |
| --- | --- | --- | --- |
| Deep sleep | | | |
| Awake, OLED on, Wi-Fi off | | | |
| Wi-Fi connect + sync | | | |
| Recording a voice note | | | |
| Motor on | | | |

Average mA = Σ(mA × seconds per day) ÷ 86 400.

If the projected life comes out short, the levers in order of payoff are: a longer poll interval, OLED and mic powered off between uses, NeoPixel off, shorter Wi-Fi sessions (batch events into one sync), and lower motor duty.
