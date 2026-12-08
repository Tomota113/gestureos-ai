"""J2: mw1 parsing (cross-checked with the real C++ encoder), units, serial link."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))

from magicwand.link import (AxisMap, ImuSample, SampleConverter, SampleStream,  # noqa: E402
                            SerialLink)
from magicwand.protocol import (Ack, Data, DeviceError, Header, ProtocolError,  # noqa: E402
                                Status, command_calibrate, command_ping,
                                command_show, parse_line, seal)
from magicwand.recognizer import Recognizer  # noqa: E402
from magicwand.simulator import FakeUno  # noqa: E402
from tests.test_firmware_core import build_native_test  # noqa: E402

HEADER = Header(100, 8192, 16.4, (0, 0, 0), True)


class ParseTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "g++ not available")
    def test_accepts_frames_from_the_cpp_encoder(self):
        with tempfile.TemporaryDirectory() as directory:
            out = subprocess.run([str(build_native_test(directory)), "--emit"],
                                 capture_output=True, check=True).stdout
        data_line, header_line = out.splitlines(keepends=True)
        self.assertEqual(parse_line(data_line),
                         Data(7, 123456789, (120, -340, 8190), (-16, 1640, -32800), 32))
        self.assertEqual(parse_line(header_line),
                         Header(100, 8192, 16.4, (-12, 7, 30), True))

    def test_frame_kinds(self):
        self.assertEqual(parse_line(seal("S,calib_retry")), Status("calib_retry"))
        self.assertEqual(parse_line(seal("A,65535,4294967295")), Ack(65535, 2**32 - 1))
        self.assertEqual(parse_line(seal("E,imu_noack")), DeviceError("imu_noack"))
        self.assertEqual(parse_line(seal("E,imu_id_70")), DeviceError("imu_id_70"))
        self.assertFalse(parse_line(seal("H,mw1,100,8192,164,0,0,0,fail")).calibrated)

    def test_rejections(self):
        good = seal("D,1,10,0,0,8192,0,0,0,0")
        bad = [
            good.replace(b"8192", b"8193"),             # CRC mismatch
            good[:-1],                                  # no newline
            seal("D,1,10,0,0,8192,0,0,0"),              # missing field
            seal("D,65536,10,0,0,0,0,0,0,0"),           # seq range
            seal("D,1,10,40000,0,0,0,0,0,0"),           # accel range
            seal("D,1,10,0,0,0,0,0,0,64"),              # saturation mask
            seal("D,01,10,0,0,0,0,0,0,0"),              # leading zero
            seal("D,1,-10,0,0,0,0,0,0,0"),              # negative time
            seal("H,mw2,100,8192,164,0,0,0,ok"),        # protocol version
            seal("X,1"),                                # unknown type
            b"D,1*2*00000000\n",                        # '*' in body
            seal("S," + "a" * 200),                     # too long
        ]
        for raw in bad:
            with self.subTest(raw=raw), self.assertRaises(ProtocolError):
                parse_line(raw)

    def test_commands(self):
        self.assertEqual(command_show(42, "3"), b"G,42,3\n")
        self.assertEqual(command_show(65535, "INCONNU"), b"G,65535,INCONNU\n")
        self.assertEqual(command_ping(0), b"P,0\n")
        self.assertEqual(command_calibrate(), b"C\n")
        for text in ("", "x" * 17, "é", "a\nb"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                command_show(1, text)
        with self.assertRaises(ValueError):
            command_ping(65536)


class ConversionTest(unittest.TestCase):
    def test_axis_map(self):
        self.assertEqual(AxisMap("x,-y,z").apply((1, 2, 3)), (1, -2, 3))
        self.assertEqual(AxisMap("-z, x, y").apply((1, 2, 3)), (-3, 1, 2))
        for spec in ("x,y", "x,x,z", "x,y,w", "x,y,z,x"):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                AxisMap(spec)

    def test_units_wrap_and_lost_frames(self):
        converter = SampleConverter(HEADER, AxisMap("x,y,z"))
        a = converter.convert(Data(65534, 2**32 - 5000, (8192, 0, -4096), (164, -1640, 0), 0))
        b = converter.convert(Data(1, 5000, (0, 0, 8192), (0, 0, 0), 8))
        self.assertEqual(a.accel, (1.0, 0.0, -0.5))
        for value, expected in zip(a.gyro, (10.0, -100.0, 0.0)):
            self.assertAlmostEqual(value, expected)
        self.assertAlmostEqual(b.t - a.t, 0.010)   # micros() wrap unrolled
        self.assertEqual(converter.lost_frames, 2)  # 65535 and 0 missing
        self.assertTrue(b.saturated)


class SimulatedLinkTest(unittest.TestCase):
    """Uses FakeUno: a SIMULATION of the board, not a hardware test."""

    def test_header_samples_ack_and_bad_lines(self):
        motion = [((0, 0, 1), (0, 0, 50))] * 3
        fake = FakeUno(motion, max_frames=200)
        fake.inject(b"garbage\n")
        link = SerialLink(transport=fake).start()
        try:
            header = link.wait_header(timeout=2)
            self.assertTrue(header.calibrated)
            stream = SampleStream(link, header)
            samples = [sample for _, sample in zip(range(200), stream)]
            self.assertAlmostEqual(samples[0][0].gyro[2], 50.0, places=1)
            self.assertEqual(samples[-1][0].gyro, (0.0, 0.0, 0.0))
            link.send(command_show(5, "7"))
            frame, _ = link.get(timeout=2)
            self.assertEqual(frame, Ack(5, 3_000_000 + 200 * 10_000))
            self.assertEqual(fake.lcd, ["MAGIC WAND IA", "7"])
            self.assertEqual(link.bad_lines, 1)
            self.assertEqual(stream.lost_frames, 0)
        finally:
            link.close()


class PhysicalAxesTest(unittest.TestCase):
    """Physical rotations of the wand -> stroke direction, for each mounting of
    the README table. World: F forward (toward the wall), L left, U up; the
    GY-521 lies flat, chip up. A tip moving down is a rotation about +L, a tip
    moving right a rotation about -U; at rest the accelerometer reads +1 g on U.
    Strokes use +y = up (the training strokes: a "1" goes from y>0 to y<0)."""

    F, L, U = (1, 0, 0), (0, 1, 0), (0, 0, 1)
    NEG = staticmethod(lambda v: tuple(-c for c in v))
    # Sensor axes (x, y, z) in world coordinates, with the --axes to use.
    MOUNTINGS = {
        "X toward the tip": ((F, L, U), "-x,-y,z"),
        "X toward the hand": (((-1, 0, 0), (0, -1, 0), U), "x,y,z"),
        "Y toward the tip": (((0, -1, 0), F, U), "-y,x,z"),
        "Y toward the hand": ((L, (-1, 0, 0), U), "y,-x,z"),
    }

    @staticmethod
    def stroke(axes_world, spec, rotation_axis):
        def sensor(vector):
            return tuple(sum(a * b for a, b in zip(axis, vector)) for axis in axes_world)
        gravity = sensor((0, 0, 1))
        moving = sensor(tuple(60 * c for c in rotation_axis))
        rest = (0.0, 0.0, 0.0)
        mapping, recognizer, result = AxisMap(spec), Recognizer(), None
        motion = [rest] * 150 + [moving] * 60 + [rest] * 150
        for k, gyro in enumerate(motion):
            sample = ImuSample(k / 100, mapping.apply(gravity), mapping.apply(gyro), False)
            result = recognizer.push(sample, 0.0) or result
        return result.points[0], result.points[-1]

    def test_mountings_draw_upright(self):
        for name, (axes_world, spec) in self.MOUNTINGS.items():
            with self.subTest(name):
                start, end = self.stroke(axes_world, spec, self.L)        # Tip down.
                self.assertLess(end[1] - start[1], -80)
                self.assertLess(abs(end[0] - start[0]), 5)
                start, end = self.stroke(axes_world, spec, self.NEG(self.U))  # Tip right.
                self.assertGreater(end[0] - start[0], 80)
                self.assertLess(abs(end[1] - start[1]), 5)

    def test_default_is_x_toward_the_tip(self):
        self.assertEqual(AxisMap().spec, self.MOUNTINGS["X toward the tip"][1])
        mapping = AxisMap("-y, x, z")
        self.assertEqual(mapping.unapply(mapping.apply((1, 2, 3))), (1, 2, 3))


class ScriptedTransport:
    """Replays fixed lines, then stays silent like a serial timeout."""

    def __init__(self, lines):
        self.lines = list(lines)

    def readline(self):
        if self.lines:
            return self.lines.pop(0)
        time.sleep(0.005)
        return b""

    def close(self):
        pass


class WaitHeaderTest(unittest.TestCase):
    def test_skips_pre_reset_lines_and_reports_status(self):
        # As captured on the real Uno: tail of the previous run, then the reset.
        stale = [b"mu_noack_sda0scl1*d29d502c\n", seal("H,mw1,100,8192,164,1,2,3,ok"),
                 b"D,45,19230632,1\n"]
        boot = [b"\xb2q,\xa4\xe1!" + seal("S,boot"),  # Reset noise glued to S,boot.
                seal("E,imu_noack_sda0scl1"), seal("S,calibrating"),
                seal("H,mw1,100,8192,164,-63,-151,-8,ok")]
        link = SerialLink(transport=ScriptedTransport(stale + boot)).start()
        reported = []
        try:
            header = link.wait_header(timeout=2, on_status=reported.append)
        finally:
            link.close()
        self.assertEqual(header.gyro_offset, (-63, -151, -8))
        self.assertEqual(reported, [Status("boot"), DeviceError("imu_noack_sda0scl1"),
                                    Status("calibrating")])
        self.assertEqual((link.stale_lines, link.bad_lines), (3, 0))

    def test_timeout_without_boot(self):
        link = SerialLink(transport=ScriptedTransport([seal("H,mw1,100,8192,164,0,0,0,ok")])).start()
        try:
            with self.assertRaisesRegex(TimeoutError, "S,boot"):
                link.wait_header(timeout=0.2)
        finally:
            link.close()

    def test_device_messages(self):
        from magicwand.live import describe_device_frame
        self.assertIn("SDA (A4)", describe_device_frame(DeviceError("imu_noack_sda0scl1")))
        self.assertNotIn("SCL", describe_device_frame(DeviceError("imu_noack_sda0scl1")))
        self.assertIn("SDA (A4) maintenue", describe_device_frame(DeviceError("imu_noack_sdalscl1")))
        self.assertIn("4 fils du GY-521", describe_device_frame(DeviceError("imu_noack_sda1scl1")))
        self.assertIn("0x70", describe_device_frame(DeviceError("imu_id_70")))
        self.assertIn("A4", describe_device_frame(DeviceError("lcd_noack")))
        self.assertIn("bad_cmd", describe_device_frame(DeviceError("bad_cmd")))


if __name__ == "__main__":
    unittest.main()
