"""Live digit recognition: Uno IMU stream -> magic_wand pipeline -> LCD.

    python -m magicwand.live --port /dev/ttyACM0
    python -m magicwand.live --simulate 3,7,1     # SIMULATED board, no hardware
"""
import argparse
import itertools
import re
import time

from .link import DEFAULT_AXES, AxisMap, SampleStream, SerialLink
from .model import DEFAULT_MODEL, NOTEBOOK_SCORE_THRESHOLD, DigitModel
from .protocol import Ack, DeviceError, Header, Status, command_show
from .recognizer import Recognizer

UNKNOWN_TEXT = "INCONNU"


def add_common_arguments(parser):
    parser.add_argument("--port", help="Serial port of the Uno (e.g. /dev/ttyACM0, COM3)")
    parser.add_argument("--axes", default=DEFAULT_AXES,
                        help=f"MPU6050 -> magic_wand axis map (default {DEFAULT_AXES}: GY-521 "
                             "flat, X arrow toward the tip; see README)")
    parser.add_argument("--simulate", metavar="DIGITS",
                        help="Use a SIMULATED board drawing these public digits, e.g. 3,7,1")


def open_link(args, raw_log=None):
    if args.simulate:
        from .datasets import public_strokes
        from .simulator import FakeUno, digit_motion
        wanted = [d.strip() for d in args.simulate.split(",") if d.strip()]
        strokes = {}
        for stroke in public_strokes():
            strokes.setdefault(stroke["label"], stroke["points"])
        missing = [d for d in wanted if d not in strokes]
        if missing:
            raise SystemExit(f"No public stroke for {missing}")
        motion = itertools.chain.from_iterable(
            digit_motion(strokes[d]) for d in itertools.cycle(wanted))
        print("*** SIMULATION: synthetic board and motion, not a hardware measurement ***")
        return SerialLink(transport=FakeUno(motion, realtime=True), raw_log=raw_log).start()
    if not args.port:
        raise SystemExit("--port is required (or --simulate)")
    return SerialLink(args.port, raw_log=raw_log).start()


_LINES = {"sda": "SDA (A4)", "scl": "SCL (A5)"}


def describe_device_frame(frame):
    """French console explanation of an S or E frame sent while waiting for H."""
    if isinstance(frame, Status):
        return {"boot": "Uno redémarré.",
                "calibrating": "Calibration du gyroscope : ne bougez pas la baguette.",
                "calib_retry": "Mouvement pendant la calibration : posez la baguette, reprise.",
                }.get(frame.state, f"Uno : état {frame.state}")
    code = frame.code
    match = re.fullmatch(r"imu_noack_sda([01l])scl([01l])", code)
    if match:
        states = dict(zip(("sda", "scl"), match.groups()))
        held = [_LINES[n] for n, v in states.items() if v == "l"]
        floating = [_LINES[n] for n, v in states.items() if v == "0"]
        causes = []
        if held:
            causes.append(f"{' et '.join(held)} maintenue à 0 V : capteur bloqué après un "
                          "redémarrage, court-circuit à GND ou SDA/SCL inversés")
        if floating:
            causes.append(f"{' et '.join(floating)} sans résistance de rappel : aucun module "
                          "relié sur cette ligne, fil débranché ou mauvais contact")
        if not causes:
            causes.append("lignes I2C tirées au 5 V par un module (GY-521 ou LCD) : vérifiez "
                          "les 4 fils du GY-521 (VCC, GND, SDA, SCL) et que AD0 est libre")
        return (f"ERREUR capteur : le MPU6050 ne répond pas ({' ; '.join(causes)}). "
                "Nouvel essai toutes les 2 s.")
    match = re.fullmatch(r"imu_id_([0-9a-f]{2})", code)
    if match:
        return (f"ERREUR capteur : WHO_AM_I = 0x{match.group(1)} au lieu de 0x68 "
                "(ce n'est pas un MPU6050).")
    return {"imu_config": "ERREUR capteur : configuration refusée (contact I2C instable ?).",
            "lcd_noack": "LCD I2C introuvable (adresses 0x20-0x27, 0x38-0x3F) : vérifiez ses "
                         "4 fils (GND, VCC, SDA sur A4, SCL sur A5). Le flux continue sans "
                         "affichage ; nouvel essai toutes les 2 s.",
            "lcd_i2c": "LCD I2C : écriture refusée (faux contact ?). Nouvel essai toutes les 2 s.",
            "i2c": "ERREUR I2C répétée en cours de flux (contact instable ?), redétection.",
            }.get(code, f"ERREUR Uno : {code}")


def report_device_frame(frame):
    print(describe_device_frame(frame), flush=True)


def describe_header(header):
    state = "OK" if header.calibrated else "ÉCHEC (décalages à 0, dérive estimée par le PC)"
    return (f"Uno prêt : {header.rate_hz} Hz, gyro offsets {header.gyro_offset} LSB, "
            f"calibration {state}")


class LiveSession:
    """Sends each recognized digit to the LCD and measures detection -> ack latency."""

    def __init__(self, link, model, plot=None, verbose=True):
        self.link = link
        self.recognizer = Recognizer(model)
        self.plot = plot
        self.verbose = verbose
        self.next_id = 0
        self.pending = {}   # command id -> (result, host_send)
        self.completed = []  # (result, text, host_send, host_ack)

    def on_frame(self, frame, host_time):
        if isinstance(frame, Ack) and frame.id in self.pending:
            result, host_send = self.pending.pop(frame.id)
            text = self._text(result)
            self.completed.append((result, text, host_send, host_time))
            if self.verbose:
                print(f"    LCD « {text} » : détection→envoi {1e3 * (host_send - result.host_detect):.1f} ms, "
                      f"envoi→accusé {1e3 * (host_time - host_send):.1f} ms, "
                      f"fin du mouvement (estimée)→détection "
                      f"{result.t_detect - result.t_last_motion:.2f} s")
        elif isinstance(frame, Header):
            print(describe_header(frame))
        elif isinstance(frame, (Status, DeviceError)):
            print(f"Uno : {frame}")

    @staticmethod
    def _text(result):
        p = result.prediction
        return f"CHIFFRE : {p.label}" if p.accepted else UNKNOWN_TEXT

    def handle(self, sample, host_time):
        result = self.recognizer.push(sample, host_time)
        if result is None:
            return None
        text = self._text(result)
        command_id = self.next_id
        self.next_id = (self.next_id + 1) % 65536
        host_send = self.link.send(command_show(command_id, text))
        self.pending[command_id] = (result, host_send)
        p = result.prediction
        if self.verbose:
            print(f"[{time.strftime('%H:%M:%S')}] chiffre {p.label} score {p.score:.2f}"
                  f"{'' if p.accepted else ' < seuil'} -> « {text} » ({len(result.points)} points)")
        if self.plot:
            self.plot.show_result(result, f"{text}  (classe {p.label}, score {p.score:.2f})")
        return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Magic Wand IA: live digit recognition")
    add_common_arguments(parser)
    parser.add_argument("--model", default=str(DEFAULT_MODEL))
    parser.add_argument("--threshold", type=float, default=NOTEBOOK_SCORE_THRESHOLD,
                        help="Minimum softmax score, else INCONNU (default: notebook 0.75)")
    parser.add_argument("--no-plot", action="store_true", help="Console only")
    args = parser.parse_args(argv)

    model = DigitModel(args.model, threshold=args.threshold)
    plot = None
    if not args.no_plot:
        from .plot import LivePlot
        plot = LivePlot(model.labels)
    link = open_link(args)
    stream = None
    try:
        header = link.wait_header(on_status=report_device_frame)
        print(describe_header(header))
        session = LiveSession(link, model, plot)
        stream = SampleStream(link, header, AxisMap(args.axes), on_frame=session.on_frame)
        print("Tracez un chiffre, puis gardez la baguette immobile. Ctrl+C pour quitter.")
        last_refresh = 0.0
        while plot is None or plot.open:
            for sample, host_time in stream.drain(timeout=0.05):
                session.handle(sample, host_time)
            if plot and time.perf_counter() - last_refresh > 0.05:
                if session.recognizer.drawing:
                    plot.show_stroke(session.recognizer.live_points, True)
                plot.refresh()
                last_refresh = time.perf_counter()
    except KeyboardInterrupt:
        pass
    finally:
        link.close()
        print(f"Trames perdues : {stream.lost_frames if stream else 0}, "
              f"lignes rejetées : {link.bad_lines}")


if __name__ == "__main__":
    main()
