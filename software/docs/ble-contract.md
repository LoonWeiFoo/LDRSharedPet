# BLE contract: keychain ↔ phone app (SOS relay)

The firmware ([`firmware/src/ble.py`](../../firmware/src/ble.py)) and the phone app must both match this file. If you change a UUID or field, change both.

The keychain only turns BLE on when an SOS is triggered, to save power. It advertises for up to 30 s.

## GATT

| Item | UUID | Properties | Content |
| --- | --- | --- | --- |
| Service | `6e4c0001-7a1d-4c2b-9f3e-5d0a1b2c3d4e` | — | Advertised in the scan response |
| SOS characteristic | `6e4c0002-7a1d-4c2b-9f3e-5d0a1b2c3d4e` | read, notify | UTF-8 JSON (below) |
| ACK characteristic | `6e4c0003-7a1d-4c2b-9f3e-5d0a1b2c3d4e` | write | UTF-8 JSON `{"event_id": "<same id>"}` |

Advertised name: `BLE_NAME` from `config.py` (`LDRPet-A` / `LDRPet-B`). The app should match on the service UUID and remember its own keychain's name.

## SOS payload

```json
{"v": 1, "type": "sos", "event_id": "keychain-a-1a2b3c4d5e6f", "device": "keychain-a"}
```

## Sequence

1. The user holds B1 + B4 for 3 s. The keychain queues a Wi-Fi `sos` event (no location) and starts advertising.
2. The phone app, scanning in the background for the service UUID, connects.
3. The app **reads** the SOS characteristic. A notification is also sent, but reading avoids a race with subscribing.
4. The app gets a GPS fix and calls `POST /sos` with the same `event_id`, plus `lat`, `lon` and `accuracy_m`.
5. On a 2xx response, the app **writes** `{"event_id": ...}` to the ACK characteristic. The keychain shows "SOS sent with location" and disconnects.
6. If no phone connects within 30 s, the keychain still sends its Wi-Fi SOS and shows "no location".

Location goes only to `pairs/{pairId}/sos/{eventId}`. It is never put into a prompt or into the companion's memory.

## Testing without the app

Use nRF Connect: scan → connect to `LDRPet-A` → read the SOS characteristic → write `{"event_id":"<value read>"}` to ACK. The keychain should report success.
