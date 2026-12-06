"""Strict parser/encoder of the "mw1" serial protocol (docs/protocol.md)."""
from dataclasses import dataclass
import re
import zlib

PROTOCOL = "mw1"
MAX_LINE = 128
MAX_TEXT = 16
MAX_COMMAND = 31

_FRAME = re.compile(rb"([ -)+-~]+)\*([0-9a-f]{8})\r?\n\Z")  # Body excludes '*'.
_INT = r"(-?(?:0|[1-9][0-9]*))"
_UINT = r"(0|[1-9][0-9]*)"
_PATTERNS = {
    "S": re.compile(r"S,([a-z_]{1,20})\Z"),
    "H": re.compile(rf"H,(mw1),{_UINT},{_UINT},{_UINT},{_INT},{_INT},{_INT},(ok|fail)\Z"),
    "D": re.compile(rf"D,{_UINT},{_UINT},{_INT},{_INT},{_INT},{_INT},{_INT},{_INT},{_UINT}\Z"),
    "A": re.compile(rf"A,{_UINT},{_UINT}\Z"),
    "E": re.compile(r"E,([a-z0-9_]{1,20})\Z"),
}


class ProtocolError(ValueError):
    pass


@dataclass(frozen=True)
class Status:
    state: str


@dataclass(frozen=True)
class Header:
    rate_hz: int
    accel_lsb_per_g: int
    gyro_lsb_per_dps: float
    gyro_offset: tuple
    calibrated: bool


@dataclass(frozen=True)
class Data:
    seq: int
    t_us: int
    accel: tuple
    gyro: tuple
    saturation: int


@dataclass(frozen=True)
class Ack:
    id: int
    t_us: int


@dataclass(frozen=True)
class DeviceError:
    code: str


def _check(value, low, high, name):
    if not low <= value <= high:
        raise ProtocolError(f"{name} out of range: {value}")
    return value


def parse_line(raw):
    """Parses one received line (bytes, '\\n' included) into a frame object."""
    if len(raw) > MAX_LINE:
        raise ProtocolError("Line too long")
    match = _FRAME.fullmatch(raw)
    if not match:
        raise ProtocolError("Malformed frame")
    body, crc = match.group(1), match.group(2)
    if f"{zlib.crc32(body):08x}".encode() != crc:
        raise ProtocolError("CRC mismatch")
    text = body.decode("ascii")
    kind = text[:1]
    pattern = _PATTERNS.get(kind)
    fields = pattern.fullmatch(text) if pattern else None
    if not fields:
        raise ProtocolError(f"Unknown or malformed {kind!r} frame")
    values = fields.groups()
    if kind == "D":
        seq, t_us, *axes, sat = map(int, values)
        accel = tuple(_check(v, -32768, 32767, "accel") for v in axes[:3])
        gyro = tuple(_check(v, -65536, 65535, "gyro") for v in axes[3:])
        return Data(_check(seq, 0, 65535, "seq"), _check(t_us, 0, 2**32 - 1, "t_us"),
                    accel, gyro, _check(sat, 0, 63, "saturation"))
    if kind == "H":
        _, rate, acc, gyro_x10, *offset, calib = values
        offsets = tuple(_check(int(v), -32768, 32767, "offset") for v in offset)
        return Header(_check(int(rate), 1, 1000, "rate"), _check(int(acc), 1, 65535, "accel"),
                      _check(int(gyro_x10), 1, 65535, "gyro") / 10, offsets, calib == "ok")
    if kind == "A":
        return Ack(_check(int(values[0]), 0, 65535, "id"),
                   _check(int(values[1]), 0, 2**32 - 1, "t_us"))
    if kind == "S":
        return Status(values[0])
    return DeviceError(values[0])


def recover_frame(raw):
    """Finds a valid frame at the end of a rejected line, or returns None.

    Seen on the real board: noise received during a reset arrives without a
    newline and sticks in front of the next frame (e.g. before S,boot). The
    CRC must still match, so the prefix is dropped, never misread.
    """
    for start in range(1, len(raw) - 1):
        if raw[start:start + 1] in (b"S", b"H", b"D", b"A", b"E") and raw[start + 1] == ord(","):
            try:
                return parse_line(raw[start:])
            except ProtocolError:
                continue
    return None


def _check_id(command_id):
    if type(command_id) is not int or not 0 <= command_id <= 65535:
        raise ValueError("Command id must be an int in 0..65535")
    return command_id


def command_show(command_id, text):
    """'G,<id>,<text>': shows text (1..16 printable ASCII) on LCD row 2."""
    if not 1 <= len(text) <= MAX_TEXT or not all(" " <= c <= "~" for c in text):
        raise ValueError("LCD text must be 1..16 printable ASCII characters")
    line = f"G,{_check_id(command_id)},{text}"
    assert len(line) <= MAX_COMMAND
    return (line + "\n").encode("ascii")


def command_ping(command_id):
    return f"P,{_check_id(command_id)}\n".encode("ascii")


def command_calibrate():
    return b"C\n"


def seal(body):
    """Builds a sealed Uno->PC line. Used by the simulator and the tests."""
    raw = body.encode("ascii")
    return raw + f"*{zlib.crc32(raw):08x}\n".encode("ascii")
