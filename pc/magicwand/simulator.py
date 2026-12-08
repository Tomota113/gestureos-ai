"""SIMULATED Uno speaking the mw1 protocol, for tests and hardware-free demos.

Everything produced here is synthetic. It is never a hardware measurement and
must never be reported as one.
"""
import math
import re
import threading
import time

from .link import DEFAULT_AXES, AxisMap
from .protocol import seal

RATE_HZ = 100
ACCEL_LSB_PER_G = 8192
GYRO_LSB_PER_DPS = 16.4
_SHOW = re.compile(r"G,(0|[1-9][0-9]{0,4}),([ -~]{1,16})\Z")
_PING = re.compile(r"P,(0|[1-9][0-9]{0,4})\Z")


def _clamp(value, low, high):
    return max(low, min(high, value))


def digit_motion(points, *, rest_before=1.5, rest_after=1.5, gravity=(0.0, 0.0, 1.0),
                 roll_dps=60.0, radius_m=0.25, axes=DEFAULT_AXES):
    """SYNTHETIC wand motion that redraws a 2D stroke (int8 points, 119 Hz / 2).

    Built in the magic_wand frame (x from the tip toward the hand, `gravity`
    in that frame), then returned as the readings of a GY-521 mounted as
    `axes` describes (default: flat, X arrow toward the tip).

    Inverts the magic_wand projection for gravity read as +1 g on z: the stroke
    x maps to -45 deg about z and y to +45 deg about y. Points are spaced
    2/119 s apart, the timing of the reference stroke buffer. Returns
    (accel_g, gyro_dps) tuples at 100 Hz.

    A constant roll about the shaft (x, `roll_dps`) is added while drawing: the
    reference motion detector sums all three axes and a real wrist rolls, but
    the stroke projection ignores x, so the 2D stroke is unchanged. The
    centripetal (x) and tangential (y, z) accelerations of a sensor `radius_m`
    from the wrist (at x = -radius_m) are added too: without accelerometer
    motion the reference would keep re-estimating the gyroscope drift during
    the stroke.
    """
    if len(points) < 2:
        raise ValueError("A stroke needs at least two points")
    step = 2 / 119.0
    angles = [(45.0 * y / 128.0, -45.0 * x / 128.0) for x, y in points]
    duration = (len(points) - 1) * step
    period = 1 / RATE_HZ

    def angle_at(t):
        position = min(t / step, len(points) - 1.000001)
        i = int(position)
        f = position - i
        return tuple(a + f * (b - a) for a, b in zip(angles[i], angles[i + 1]))

    motion = [(gravity, (0.0, 0.0, 0.0))] * int(rest_before * RATE_HZ)
    previous = angle_at(0.0)
    previous_gyro = (0.0, 0.0, 0.0)
    for k in range(1, int(duration / period) + 1):
        current = angle_at(k * period)
        gyro = (roll_dps, (current[0] - previous[0]) / period,
                (current[1] - previous[1]) / period)
        omega_squared = math.radians(gyro[1]) ** 2 + math.radians(gyro[2]) ** 2
        alpha_y = math.radians(gyro[1] - previous_gyro[1]) / period
        alpha_z = math.radians(gyro[2] - previous_gyro[2]) / period
        # Specific force of a point at (-radius_m, 0, 0): centripetal toward the
        # wrist (+x) and tangential alpha x r = (0, -R alpha_z, R alpha_y).
        accel = (gravity[0] + radius_m * omega_squared / 9.81,
                 gravity[1] - radius_m * alpha_z / 9.81,
                 gravity[2] + radius_m * alpha_y / 9.81)
        motion.append((accel, gyro))
        previous_gyro = gyro
        previous = current
    motion += [(gravity, (0.0, 0.0, 0.0))] * int(rest_after * RATE_HZ)
    mounting = AxisMap(axes)
    return [(mounting.unapply(accel), mounting.unapply(gyro)) for accel, gyro in motion]


class FakeUno:
    """File-like transport (readline/write/flush/close) usable by SerialLink.

    `motion` yields (accel_g, gyro_dps) tuples, one per 10 ms; once exhausted
    the simulated wand rests with gravity `rest_accel`. With realtime=True the
    frames are paced at 100 Hz like the real board (`speed` times faster in
    tests; the timestamps stay at 100 Hz). After `max_frames` D
    frames the board goes silent (readline returns b"" like a serial timeout).
    """

    def __init__(self, motion=(), *, realtime=False, start_us=3_000_000,
                 rest_accel=(0.0, 0.0, 1.0), gyro_offset=(0, 0, 0), max_frames=None,
                 speed=1.0):
        self.motion = iter(motion)
        self.realtime = realtime
        self.speed = speed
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
            self._next_time += 1 / (RATE_HZ * self.speed)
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
            self.lcd = ["MAGIC WAND IA", show.group(2)]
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
