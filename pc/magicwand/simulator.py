"""SIMULATED Uno speaking the mw1 protocol, for tests and hardware-free demos.

Everything produced here is synthetic. It is never a hardware measurement and
must never be reported as one.
"""
import re
import threading
import time

from .protocol import seal

RATE_HZ = 100
ACCEL_LSB_PER_G = 8192
GYRO_LSB_PER_DPS = 16.4
_SHOW = re.compile(r"G,(0|[1-9][0-9]{0,4}),([ -~]{1,16})\Z")
_PING = re.compile(r"P,(0|[1-9][0-9]{0,4})\Z")


def _clamp(value, low, high):
    return max(low, min(high, value))


class FakeUno:
    """File-like transport (readline/write/flush/close) usable by SerialLink.

    `motion` yields (accel_g, gyro_dps) tuples, one per 10 ms; once exhausted
    the simulated wand rests with gravity `rest_accel`. With realtime=True the
    frames are paced at 100 Hz like the real board. After `max_frames` D
    frames the board goes silent (readline returns b"" like a serial timeout).
    """

    def __init__(self, motion=(), *, realtime=False, start_us=3_000_000,
                 rest_accel=(0.0, 0.0, 1.0), gyro_offset=(0, 0, 0), max_frames=None):
        self.motion = iter(motion)
        self.realtime = realtime
        self.rest_accel = rest_accel
        self.max_frames = max_frames
        self.frames_sent = 0
        self.t_us = start_us
        self.seq = 0
        self.lcd = ["MAGIC WAND IA", "PRET - TRACEZ"]
        self.shown = []
        self._pending = [seal("S,boot"), seal("S,calibrating"),
                         seal("H,mw1,100,8192,164,{},{},{},ok".format(*gyro_offset))]
        self._input = b""
        self._lock = threading.Lock()
        self._closed = False
        self._next_time = time.perf_counter()

    def _data_frame(self):
        accel, gyro = next(self.motion, (self.rest_accel, (0.0, 0.0, 0.0)))
        raw_accel = [_clamp(round(a * ACCEL_LSB_PER_G), -32768, 32767) for a in accel]
        raw_gyro = [_clamp(round(g * GYRO_LSB_PER_DPS), -32768, 32767) for g in gyro]
        saturation = sum(1 << i for i, v in enumerate(raw_accel + raw_gyro)
                         if v in (-32768, 32767))
        line = seal("D,{},{},{},{},{},{},{},{},{}".format(
            self.seq, self.t_us % 2**32, *raw_accel, *raw_gyro, saturation))
        self.seq = (self.seq + 1) % 65536
        self.t_us += 1_000_000 // RATE_HZ
        return line

    def readline(self):
        if self._closed:
            raise OSError("FakeUno closed")
        with self._lock:
            if self._pending:
                return self._pending.pop(0)
        if self.max_frames is not None and self.frames_sent >= self.max_frames:
            time.sleep(0.005)
            return b""
        self.frames_sent += 1
        if self.realtime:
            self._next_time += 1 / RATE_HZ
            delay = self._next_time - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
        return self._data_frame()

    def write(self, data):
        with self._lock:
            self._input += bytes(data)
            while b"\n" in self._input:
                line, self._input = self._input.split(b"\n", 1)
                self._pending.append(self._handle(line.rstrip(b"\r").decode("ascii", "replace")))
        return len(data)

    def _handle(self, line):
        if len(line) > 31:
            return seal("E,cmd_too_long")
        show, ping = _SHOW.fullmatch(line), _PING.fullmatch(line)
        if show and int(show.group(1)) <= 65535:
            self.lcd = ["RESULTAT :", show.group(2)]
            self.shown.append(show.group(2))
            return seal(f"A,{show.group(1)},{self.t_us % 2**32}")
        if ping and int(ping.group(1)) <= 65535:
            return seal(f"A,{ping.group(1)},{self.t_us % 2**32}")
        if line == "C":
            self.seq = 0
            return seal("H,mw1,100,8192,164,0,0,0,ok")
        return seal("E,bad_cmd")

    def inject(self, raw):
        """Queues raw bytes as if received from the board (corruption tests)."""
        with self._lock:
            self._pending.append(raw)

    def flush(self):
        pass

    def close(self):
        self._closed = True
