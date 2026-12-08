"""Serial link to the Uno: frame reception thread, commands, unit conversion."""
from dataclasses import dataclass
import queue
import threading
import time

from .protocol import (Data, DeviceError, Header, ProtocolError, Status, parse_line,
                       recover_frame)

BAUDRATE = 115200


@dataclass(frozen=True)
class ImuSample:
    """One sample in physical units, in the wand frame expected by magic_wand."""
    t: float        # Seconds, Uno clock (unwrapped micros()).
    accel: tuple    # g
    gyro: tuple     # deg/s
    saturated: bool


# GY-521 flat (chip up) at the tip of the wand, its X arrow toward the tip.
DEFAULT_AXES = "-x,-y,z"


class AxisMap:
    """Maps MPU6050 axes to the magic_wand frame, e.g. "-x,-y,z".

    magic_wand draws with the rotations about y and z and compensates the roll
    about x with gravity, so only the sensor axis along the shaft and its sign
    matter. In that frame x points from the tip toward the hand: with the
    reference projection and its training strokes (+y = up), a tip moving down
    must draw downward. Checked by simulating the physical rotations
    (tests/test_link.py): an X arrow toward the tip needs "-x,-y,z".
    """

    def __init__(self, spec=DEFAULT_AXES):
        parts = [p.strip() for p in spec.split(",")]
        if len(parts) != 3:
            raise ValueError("Axis map needs three comma-separated axes")
        self.indices, self.signs = [], []
        for part in parts:
            sign = -1.0 if part.startswith("-") else 1.0
            name = part.lstrip("+-")
            if name not in ("x", "y", "z"):
                raise ValueError(f"Invalid axis {part!r}")
            self.indices.append("xyz".index(name))
            self.signs.append(sign)
        if sorted(self.indices) != [0, 1, 2]:
            raise ValueError("Each sensor axis must be used exactly once")
        self.spec = ",".join(parts)

    def apply(self, vector):
        return tuple(s * vector[i] for i, s in zip(self.indices, self.signs))

    def unapply(self, vector):
        """Inverse of apply: magic_wand frame -> sensor axes."""
        sensor = [0.0, 0.0, 0.0]
        for value, i, s in zip(vector, self.indices, self.signs):
            sensor[i] = s * value
        return tuple(sensor)


class SampleConverter:
    """Converts D frames to ImuSample using the last H header."""

    def __init__(self, header, axis_map=None):
        self.header = header
        self.axis_map = axis_map or AxisMap()
        self.lost_frames = 0
        self._last_seq = None
        self._last_raw_us = None
        self._wraps = 0

    def convert(self, frame):
        if self._last_seq is not None:
            self.lost_frames += (frame.seq - self._last_seq - 1) % 65536
        self._last_seq = frame.seq
        if self._last_raw_us is not None and frame.t_us < self._last_raw_us:
            self._wraps += 1
        self._last_raw_us = frame.t_us
        t = (frame.t_us + self._wraps * 2**32) / 1e6
        accel = tuple(v / self.header.accel_lsb_per_g for v in frame.accel)
        gyro = tuple(v / self.header.gyro_lsb_per_dps for v in frame.gyro)
        return ImuSample(t, self.axis_map.apply(accel), self.axis_map.apply(gyro),
                         frame.saturation != 0)


class SerialLink:
    """Reads frames in a background thread; `transport` replaces pyserial in tests.

    Each received item is (frame, host_time) with host_time = perf_counter().
    Lines that fail parsing are counted in `bad_lines`, never silently used;
    a valid frame (CRC checked) at the end of such a line is still delivered.
    Opening the port resets the Uno, but bytes it sent before the reset can
    still arrive: lines rejected before the first S,boot are counted in
    `stale_lines` instead, and wait_header ignores every frame before it.
    Raw received bytes can be teed to `raw_log` (a binary file) for provenance.
    """

    def __init__(self, port=None, *, transport=None, raw_log=None):
        if transport is None:
            import serial  # pyserial; imported here so tests run without it.
            transport = serial.Serial(port, BAUDRATE, timeout=0.2)  # Opening resets the Uno.
            transport.reset_input_buffer()  # Drop bytes left from before the reset.
        self.transport = transport
        self.raw_log = raw_log
        self.frames = queue.Queue()
        self.bad_lines = 0
        self.stale_lines = 0
        self.booted = False
        self.last_error = None
        self._write_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        return self

    def _run(self):
        while not self._stop.is_set():
            try:
                raw = self.transport.readline()
            except Exception as exc:  # Unplugged cable, closed port.
                self.last_error = exc
                self.frames.put((None, time.perf_counter()))
                return
            if not raw:
                continue
            now = time.perf_counter()
            if self.raw_log:
                self.raw_log.write(raw)
            try:
                frame = parse_line(raw)
            except ProtocolError as exc:
                self.bad_lines += 1  # Counted even when a frame is recovered below.
                self.last_error = exc
                frame = recover_frame(raw)
                if frame is None:
                    continue
            if not self.booted and frame == Status("boot"):
                self.booted = True
                self.stale_lines, self.bad_lines = self.bad_lines, 0
            self.frames.put((frame, now))

    def send(self, command):
        with self._write_lock:
            self.transport.write(command)
            self.transport.flush()
        return time.perf_counter()

    def get(self, timeout=None):
        """Returns (frame, host_time); frame is None if the link died."""
        return self.frames.get(timeout=timeout)

    def wait_header(self, timeout=15.0, on_status=None):
        """Waits for the first H header after the boot (S,boot) of the Uno.

        Frames before S,boot are leftovers from before the reset and are
        skipped. After it, S and E frames go to on_status(frame) and restart
        the timeout: the Uno keeps retrying a missing sensor every 2 s, so the
        wait lasts as long as it reports, e.g. while a wire is being fixed.
        """
        booted = False
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("No H header received from the Uno" if booted else
                                   "The Uno did not report its boot (S,boot) after the port opened")
            try:
                frame, _ = self.get(timeout=remaining)
            except queue.Empty:
                continue
            if frame is None:
                raise ConnectionError(f"Serial link closed: {self.last_error}")
            if frame == Status("boot"):
                booted = True
            if not booted:
                continue
            if isinstance(frame, Header):
                return frame
            if isinstance(frame, (Status, DeviceError)):
                deadline = time.monotonic() + timeout
                if on_status:
                    on_status(frame)

    def close(self):
        self._stop.set()
        self._thread.join(timeout=1.0)
        try:
            self.transport.close()
        finally:
            if self.raw_log:
                self.raw_log.flush()


class SampleStream:
    """Iterates (ImuSample, host_time) over D frames; a new H restarts conversion.

    Non-D frames go to on_frame(frame, host_time). `lost_frames` accumulates
    sequence gaps (lines lost or rejected between the Uno and the PC).
    """

    def __init__(self, link, header, axis_map=None, on_frame=None):
        self.link = link
        self.converter = SampleConverter(header, axis_map)
        self.on_frame = on_frame
        self.lost_before = 0

    @property
    def lost_frames(self):
        return self.lost_before + self.converter.lost_frames

    def _handle(self, frame, host_time):
        if frame is None:
            raise ConnectionError(f"Serial link closed: {self.link.last_error}")
        if isinstance(frame, Data):
            return self.converter.convert(frame), host_time
        if isinstance(frame, Header):
            self.lost_before += self.converter.lost_frames
            self.converter = SampleConverter(frame, self.converter.axis_map)
        if self.on_frame:
            self.on_frame(frame, host_time)
        return None

    def __iter__(self):
        while True:
            item = self._handle(*self.link.get())
            if item:
                yield item

    def drain(self, timeout):
        """Returns the samples available now, waiting up to `timeout` s for the first."""
        items = []
        try:
            entry = self.link.get(timeout=timeout)
            while True:
                item = self._handle(*entry)
                if item:
                    items.append(item)
                entry = self.link.frames.get_nowait()
        except queue.Empty:
            return items
