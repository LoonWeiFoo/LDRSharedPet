# Coin motor (through the 2N2222 on D11) and passive piezo (D12).
import asyncio
from machine import Pin, PWM


class Haptics:
    def __init__(self, motor_gpio, piezo_gpio, strength=45000):
        self.motor = PWM(Pin(motor_gpio), freq=1000, duty_u16=0)
        self.piezo = PWM(Pin(piezo_gpio), freq=3000, duty_u16=0)
        self.strength = strength          # 0..65535; lower = gentler + less current

    async def buzz(self, pattern):
        """pattern: list of (on_ms, off_ms)."""
        for on_ms, off_ms in pattern:
            self.motor.duty_u16(self.strength)
            await asyncio.sleep_ms(on_ms)
            self.motor.duty_u16(0)
            if off_ms:
                await asyncio.sleep_ms(off_ms)

    async def tone(self, notes):
        """notes: list of (freq_hz, ms); freq 0 = rest. Sweep 2-5 kHz on your piezo to find the loudest."""
        for freq, ms in notes:
            if freq:
                self.piezo.freq(freq)
                self.piezo.duty_u16(32768)
            await asyncio.sleep_ms(ms)
            self.piezo.duty_u16(0)

    async def hug(self):
        await self.buzz([(180, 120), (180, 0)])

    async def tap(self):
        await self.buzz([(60, 0)])

    async def chirp(self):
        await self.tone([(2700, 60), (0, 40), (3300, 80)])

    async def sos_alarm(self, rounds=5):
        for _ in range(rounds):
            await asyncio.gather(self.buzz([(400, 0)]), self.tone([(3500, 200), (2500, 200)]))
            await asyncio.sleep_ms(250)

    def off(self):
        self.motor.duty_u16(0)
        self.piezo.duty_u16(0)
