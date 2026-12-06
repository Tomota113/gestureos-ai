"""Port of the magic_wand.ino gesture front end (TFLM, Apache-2.0) to Python.

Gyroscope (deg/s) + accelerometer (g) samples at the reference rate (119 Hz,
the Arduino_LSM9DS1 rate the model was built for) -> integrated orientation ->
stroke detection -> 2D stroke of int8 points in the gravity-aligned plane.

The reference processes one FIFO sample per loop pass; this port does the same
per call, keeping the reference ring buffers (600 samples) and its exact
indexing, including its quirks (e.g. gravity and velocity read the samples
before the newest one). Tests compare it with the compiled reference.
"""
import math

REFERENCE_RATE_HZ = 119.0   # Arduino_LSM9DS1 accelerationSampleRate()/gyroscopeSampleRate().
BUFFER_SAMPLES = 600
STROKE_TRANSMIT_STRIDE = 2
STROKE_TRANSMIT_MAX_LENGTH = 160
STROKE_MAX_LENGTH = STROKE_TRANSMIT_MAX_LENGTH * STROKE_TRANSMIT_STRIDE
MOVING_SAMPLE_COUNT = 50
MOVING_THRESHOLD = 9.0
MINIMUM_STROKE_LENGTH = MOVING_SAMPLE_COUNT + 10
MINIMUM_STROKE_SIZE = 0.2
RANGE_DEG = 45.0
FRICTION_FUDGE = 0.98

WAITING, DRAWING, DONE = 0, 1, 2


def _roundf(value):
    """C roundf: halves away from zero."""
    return math.floor(value + 0.5) if value >= 0 else -math.floor(-value + 0.5)


def _to_int8(value):
    return max(-128, min(127, int(_roundf(value * 128.0))))


class StrokeTracker:
    """Feed one (accel_g, gyro_dps) sample per call at REFERENCE_RATE_HZ."""

    def __init__(self, sample_rate=REFERENCE_RATE_HZ):
        self.sample_rate = sample_rate
        self.accel = [[0.0, 0.0, 0.0] for _ in range(BUFFER_SAMPLES)]
        self.gyro = [[0.0, 0.0, 0.0] for _ in range(BUFFER_SAMPLES)]
        self.orientation = [[0.0, 0.0, 0.0] for _ in range(BUFFER_SAMPLES)]
        self.count = 0                 # Samples written (reference index / 3).
        self.velocity = [0.0, 0.0, 0.0]
        self.gravity = [0.0, 0.0, 0.0]
        self.drift = [0.0, 0.0, 0.0]
        self.state = WAITING
        self.stroke_length = 0
        self.points = []               # Current stroke as int8 (x, y) pairs.

    def update(self, accel, gyro):
        """Returns the finished stroke (list of int8 pairs) when one completes."""
        slot = self.count % BUFFER_SAMPLES
        self.gyro[slot] = [float(v) for v in gyro]
        self.accel[slot] = [float(v) for v in accel]
        self.count += 1
        # Same order as loop(): gyroscope path first, then gravity/velocity.
        self._estimate_gyroscope_drift()
        self._update_orientation()
        done = self._update_stroke()
        self._estimate_gravity_direction()
        self._update_velocity()
        return list(self.points) if done else None

    def _window_mean(self, data, wanted):
        # Reproduces the reference clamp, which compares a sample count with
        # the float index (3 * count) of the buffer.
        samples = min(wanted, 3 * self.count)
        start = self.count - (samples + 1)
        total = [0.0, 0.0, 0.0]
        for i in range(samples):
            entry = data[(start + i) % BUFFER_SAMPLES]
            for axis in range(3):
                total[axis] += entry[axis]
        return [t / samples for t in total]

    def _estimate_gravity_direction(self):
        self.gravity = self._window_mean(self.accel, 100)

    def _update_velocity(self):
        entry = self.accel[(self.count - 2) % BUFFER_SAMPLES]
        for axis in range(3):
            self.velocity[axis] += entry[axis] - self.gravity[axis]
            self.velocity[axis] *= FRICTION_FUDGE

    def _estimate_gyroscope_drift(self):
        if math.sqrt(sum(v * v for v in self.velocity)) > 0.1:
            return
        self.drift = self._window_mean(self.gyro, 20)

    def _update_orientation(self):
        index = (self.count - 1) % BUFFER_SAMPLES
        previous = self.orientation[(index - 1) % BUFFER_SAMPLES]
        reciprocal = 1.0 / self.sample_rate
        self.orientation[index] = [previous[a] + (self.gyro[index][a] - self.drift[a]) * reciprocal
                                   for a in range(3)]

    def _is_moving(self):
        if 3 * self.count < MOVING_SAMPLE_COUNT:
            return False
        start = self.count - MOVING_SAMPLE_COUNT
        total = 0.0
        for i in range(MOVING_SAMPLE_COUNT):
            index = (start + i) % BUFFER_SAMPLES
            current = self.orientation[index]
            previous = self.orientation[(index - 1) % BUFFER_SAMPLES]
            total += sum((current[a] - previous[a]) ** 2 for a in range(3))
        return total > MOVING_THRESHOLD

    def _update_stroke(self):
        moving = self._is_moving()
        old_state = self.state
        if old_state in (WAITING, DONE):
            if moving:
                self.stroke_length = MOVING_SAMPLE_COUNT
                self.state = DRAWING
        elif old_state == DRAWING and not moving:
            if self.stroke_length > MINIMUM_STROKE_LENGTH:
                self.state = DONE
            else:
                self.stroke_length = 0
                self.state = WAITING
        if self.state == WAITING:
            return False

        self.stroke_length = min(self.stroke_length + 1, STROKE_MAX_LENGTH)
        done_just_triggered = old_state != DONE and self.state == DONE
        if not (done_just_triggered or self.state == DRAWING):
            return False

        length = self.stroke_length
        start = self.count - length
        window = [self.orientation[(start + j) % BUFFER_SAMPLES] for j in range(length)]
        y_mean = sum(e[1] for e in window) / length
        z_mean = sum(e[2] for e in window) / length

        gy, gz = self.gravity[1], self.gravity[2]
        gmag = max(math.sqrt(gy * gy + gz * gz), 0.0001)
        ngy, ngz = gy / gmag, gz / gmag
        x_axis_z, x_axis_y = -ngz, -ngy
        y_axis_z, y_axis_y = -ngy, ngz

        points = []
        x_min = y_min = x_max = y_max = 0.0
        for j in range(length // STROKE_TRANSMIT_STRIDE):
            entry = window[j * STROKE_TRANSMIT_STRIDE]
            ny = (entry[1] - y_mean) / RANGE_DEG
            nz = (entry[2] - z_mean) / RANGE_DEG
            x_axis = x_axis_z * nz + x_axis_y * ny
            y_axis = y_axis_z * nz + y_axis_y * ny
            points.append((_to_int8(x_axis), _to_int8(y_axis)))
            if j == 0:
                x_min = x_max = x_axis
                y_min = y_max = y_axis
            else:
                x_min, x_max = min(x_min, x_axis), max(x_max, x_axis)
                y_min, y_max = min(y_min, y_axis), max(y_max, y_axis)
        self.points = points

        if done_just_triggered and (x_max - x_min) < MINIMUM_STROKE_SIZE \
                and (y_max - y_min) < MINIMUM_STROKE_SIZE:
            self.state = WAITING
            self.stroke_length = 0
            self.points = []
            return False
        return done_just_triggered


class Resampler:
    """Linear resampling of timestamped samples onto a fixed grid (100 -> 119 Hz).

    The reference constants (moving window of 50 samples, threshold on summed
    squared per-sample deltas, 320-sample stroke limit) assume 119 Hz, so the
    Uno's 100 Hz stream is resampled instead of rescaling those constants.
    A gap longer than `max_gap` s (lost data) restarts the grid; `gaps` counts them.
    """

    def __init__(self, rate=REFERENCE_RATE_HZ, max_gap=0.05):
        self.period = 1.0 / rate
        self.max_gap = max_gap
        self.previous = None
        self.grid_start = 0.0
        self.grid_index = 0
        self.gaps = 0
        self.dropped = 0

    def push(self, t, accel, gyro):
        """Returns a list of (accel, gyro) samples on the grid up to time t."""
        if self.previous is not None and t <= self.previous[0]:
            self.dropped += 1  # Non-increasing timestamp: never reorder.
            return []
        if self.previous is not None and t - self.previous[0] > self.max_gap:
            self.gaps += 1
            self.previous = None
        if self.previous is None:
            self.previous = (t, tuple(accel), tuple(gyro))
            self.grid_start, self.grid_index = t, 1
            return [(tuple(accel), tuple(gyro))]
        t0, a0, g0 = self.previous
        out = []
        while True:
            grid_t = self.grid_start + self.grid_index * self.period
            if grid_t > t:
                break
            alpha = (grid_t - t0) / (t - t0)
            out.append((tuple(p + alpha * (q - p) for p, q in zip(a0, accel)),
                        tuple(p + alpha * (q - p) for p, q in zip(g0, gyro))))
            self.grid_index += 1
        self.previous = (t, tuple(accel), tuple(gyro))
        return out
