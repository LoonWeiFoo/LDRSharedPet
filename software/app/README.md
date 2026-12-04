# Phone app (SOS relay + settings)

The app has three jobs:

1. **SOS relay:** receive the keychain's SOS over BLE, add the phone's GPS location, and post it to `/sos` ([BLE contract](../docs/ble-contract.md)).
2. **Partner SOS view:** when the partner's keychain alarms, fetch `GET /sos/latest` and show the location on a map.
3. **Settings:** the nickname, the weather city (changeable at any time) and the profile fields the AI companion may use. Each field has its own share toggle, and they're sent with `POST /profile`.

## Choose a toolkit

| Option | Good for | BLE + GPS |
| --- | --- | --- |
| Flutter | One codebase for iOS and Android; background scanning | `flutter_blue_plus`, `geolocator`, `http` |
| MIT App Inventor | Fastest to get working on Android for the demo | BluetoothLE extension + LocationSensor + Web component |

Put the project in this folder: `flutter create .` here, or export the `.aia` here.

## Settings the app stores

| Setting | Example | Used for |
| --- | --- | --- |
| API URL | `https://…/api` | All calls |
| Device ID | `keychain-a` | `X-Device-Id` header and matching its own keychain |
| Device token | from `register_pair.py` | `Authorization: Bearer …` |
| Keychain BLE name | `LDRPet-A` | Scanning |

## Checklist

- [ ] Scans for service `6e4c0001-…` and connects to its own keychain only
- [ ] Reads the SOS characteristic, gets a GPS fix, posts `/sos`, writes the ACK
- [ ] Works with the screen off (background BLE permission on iOS / foreground service on Android)
- [ ] Shows the partner's latest SOS location
- [ ] Profile editor sends `shared: true/false` per field; weather city can be changed after setup
- [ ] Location permission is requested with a clear reason, and is only used for SOS
