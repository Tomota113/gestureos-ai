"""J4: full chain on a SIMULATED board (synthetic motion, public strokes).

These tests check the software chain (serial link -> resampling -> stroke ->
raster -> model -> LCD command -> ack). Their scores come from synthetic
motion and are never hardware or user accuracy measurements.
"""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))

from magicwand.datasets import PUBLIC_DIGITS, public_strokes  # noqa: E402
from magicwand.link import AxisMap, ImuSample, SampleStream, SerialLink  # noqa: E402
from magicwand.recognizer import Recognizer  # noqa: E402
from magicwand.simulator import FakeUno, digit_motion  # noqa: E402
from tests.test_model import MODEL_AVAILABLE  # noqa: E402

if MODEL_AVAILABLE:
    from magicwand.live import LiveSession
    from magicwand.model import DigitModel


def strokes_by_label(count):
    by_label = {}
    for stroke in public_strokes():
        by_label.setdefault(stroke["label"], [])
        if len(by_label[stroke["label"]]) < count:
            by_label[stroke["label"]].append(stroke["points"])
    return by_label


@unittest.skipUnless(MODEL_AVAILABLE and PUBLIC_DIGITS.is_dir(),
                     "needs tensorflow and the public digits (tools/fetch_upstream.py)")
class SimulatedChainTest(unittest.TestCase):
    def test_isolated_simulated_strokes(self):
        model = DigitModel()
        single = correct = total = 0
        for label, strokes in strokes_by_label(4).items():
            for points in strokes:
                recognizer = Recognizer(model)
                axes = AxisMap()  # digit_motion returns sensor readings.
                results = [r for k, (a, g) in enumerate(digit_motion(points))
                           if (r := recognizer.push(ImuSample(k / 100, axes.apply(a),
                                                              axes.apply(g), False), 0.0))]
                total += 1
                single += len(results) == 1
                correct += len(results) == 1 and results[0].prediction.label == label
        self.assertEqual(total, 40)
        self.assertGreaterEqual(single, 38)
        self.assertGreaterEqual(correct, 34)

    def test_live_session_drives_the_lcd_and_measures_acks(self):
        model = DigitModel()
        by_label = strokes_by_label(1)
        motion = [m for label in "147" for m in digit_motion(by_label[label][0], rest_after=3)]
        fake = FakeUno(motion, max_frames=len(motion))
        link = SerialLink(transport=fake).start()
        try:
            header = link.wait_header(timeout=2)
            session = LiveSession(link, model, verbose=False)
            stream = SampleStream(link, header, on_frame=session.on_frame)
            while True:
                items = stream.drain(timeout=0.3)
                if not items and not session.pending:
                    break
                for sample, host_time in items:
                    session.handle(sample, host_time)
        finally:
            link.close()
        texts = [text for _, text, _, _ in session.completed]
        self.assertEqual(texts, fake.shown)       # Every result reached the LCD, in order.
        self.assertEqual(texts, ["CHIFFRE : 1", "CHIFFRE : 4", "CHIFFRE : 7"])
        for result, _, host_send, host_ack in session.completed:
            self.assertLessEqual(result.host_detect, host_send)
            self.assertLess(host_send, host_ack)
            self.assertGreaterEqual(result.t_detect, result.t_last_motion)
        self.assertEqual(stream.lost_frames, 0)
        self.assertEqual(link.bad_lines, 0)


class PlotSmokeTest(unittest.TestCase):
    def test_live_plot_renders_offscreen(self):
        import warnings
        import matplotlib
        matplotlib.use("Agg")
        import numpy as np
        from magicwand.plot import LivePlot
        from magicwand.recognizer import StrokeResult
        plot = LivePlot([str(d) for d in range(10)])
        plot.show_stroke([(0, 0), (40, 40)], True)
        result = StrokeResult([(0, 0), (40, -20)], np.full((32, 32, 3), -128, np.int8),
                              None, 1.0, 0.8, 0.0)
        plot.show_result(result, "3")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # Agg cannot show a window.
            plot.refresh()
        self.assertEqual(plot.status.get_text(), "3")


if __name__ == "__main__":
    unittest.main()
