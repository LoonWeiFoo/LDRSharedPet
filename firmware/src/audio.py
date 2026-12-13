# INMP441 I2S microphone -> 16 kHz, 16-bit mono WAV in RAM (PSRAM).
# The mic's VDD is fed from GPIO 15 so it draws nothing while idle.
import asyncio
import struct
import micropython
from machine import Pin, I2S

RATE = 16000
HEADER = 44
CHUNK = 2048            # bytes of 32-bit samples per read (512 samples)


@micropython.viper
def _to16(src: ptr8, dst: ptr8, off: int, n: int):
    # INMP441 sends 24-bit audio left-aligned in 32-bit little-endian frames;
    # keep the top 16 bits of each sample.
    for i in range(n):
        dst[off + 2 * i] = src[4 * i + 2]
        dst[off + 2 * i + 1] = src[4 * i + 3]


@micropython.viper
def _peak(buf: ptr8, start: int, end: int) -> int:
    # loudest 16-bit sample between start and end: ~0-100 means the mic heard nothing
    p = 0
    i = start
    while i < end - 1:
        v = buf[i] | (buf[i + 1] << 8)
        if v & 0x8000:
            v = 0x10000 - v
        if v > p:
            p = v
        i += 2
    return p


def wav_header(n_bytes, rate=RATE):
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + n_bytes, b"WAVE", b"fmt ",
                       16, 1, 1, rate, rate * 2, 2, 16, b"data", n_bytes)


class Mic:
    def __init__(self, pins, max_s=5):
        self.pins = pins
        self.pwr = Pin(pins["MIC_PWR"], Pin.OUT, value=0)
        # Allocate once at boot; with SPIRAM enabled this large buffer lives in PSRAM.
        self.buf = bytearray(HEADER + RATE * 2 * max_s)
        self.chunk = bytearray(CHUNK)

    async def record(self, still_held):
        """Record while still_held() is True (or until the buffer is full).
        Returns a memoryview of a complete WAV file."""
        self.pwr.value(1)
        await asyncio.sleep_ms(100)              # mic start-up time
        i2s = I2S(0, sck=Pin(self.pins["MIC_SCK"]), ws=Pin(self.pins["MIC_WS"]),
                  sd=Pin(self.pins["MIC_SD"]), mode=I2S.RX, bits=32,
                  format=I2S.MONO, rate=RATE, ibuf=8192)
        reader = asyncio.StreamReader(i2s)
        pos, end = HEADER, len(self.buf)
        try:
            while still_held() and pos + CHUNK // 2 <= end:
                n = await reader.readinto(self.chunk)
                k = n // 4
                _to16(self.chunk, self.buf, pos, k)
                pos += 2 * k
        finally:
            i2s.deinit()
            self.pwr.value(0)
        self.buf[0:HEADER] = wav_header(pos - HEADER)
        return memoryview(self.buf)[:pos]

    def peak(self, wav):
        return _peak(self.buf, HEADER, len(wav))

    def seconds(self, wav):
        return (len(wav) - HEADER) / (RATE * 2)
