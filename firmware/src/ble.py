# BLE link to the owner's phone for SOS. Contract: software/docs/ble-contract.md
#
# On SOS the keychain advertises; the phone app connects, READS the SOS
# characteristic, posts /sos with the phone's GPS location, then WRITES the
# event_id back to the ACK characteristic. Reading (instead of relying on a
# notification) avoids a race with the phone's subscription.
import asyncio
import json

import aioble
import bluetooth

SERVICE_UUID = bluetooth.UUID("6e4c0001-7a1d-4c2b-9f3e-5d0a1b2c3d4e")
SOS_UUID = bluetooth.UUID("6e4c0002-7a1d-4c2b-9f3e-5d0a1b2c3d4e")   # read + notify
ACK_UUID = bluetooth.UUID("6e4c0003-7a1d-4c2b-9f3e-5d0a1b2c3d4e")   # write


class SosLink:
    def __init__(self, cfg):
        self.cfg = cfg
        svc = aioble.Service(SERVICE_UUID)
        self.sos = aioble.Characteristic(svc, SOS_UUID, read=True, notify=True)
        self.ack = aioble.Characteristic(svc, ACK_UUID, write=True, capture=True)
        aioble.register_services(svc)

    async def send_sos(self, event_id, timeout_s=60):
        """Returns True once the phone confirms it has posted the SOS."""
        payload = json.dumps({"v": 1, "type": "sos", "event_id": event_id,
                              "device": self.cfg.DEVICE_ID})
        self.sos.write(payload.encode())
        deadline_ms = timeout_s * 1000
        try:
            conn = await aioble.advertise(250_000, name=self.cfg.BLE_NAME,
                                          services=[SERVICE_UUID], timeout_ms=deadline_ms)
        except asyncio.TimeoutError:
            return False
        try:
            try:
                self.sos.notify(conn, payload.encode())
            except Exception:
                pass                                   # phone may not be subscribed; it reads instead
            _, data = await asyncio.wait_for(self.ack.written(), timeout_s)
            return json.loads(data).get("event_id") == event_id
        except (asyncio.TimeoutError, ValueError):
            return False
        finally:
            try:
                await conn.disconnect()
            except Exception:
                pass
