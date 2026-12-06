"""Uno samples -> 119 Hz resampling -> magic_wand stroke -> raster -> model."""
from dataclasses import dataclass

import numpy as np

from .raster import rasterize_stroke
from .stroke import MOVING_SAMPLE_COUNT, MOVING_THRESHOLD, Resampler, StrokeTracker

# Per-sample squared orientation change above which a sample counts as "moving"
# (the reference threshold spread evenly over its 50-sample window).
_PER_SAMPLE_MOTION = MOVING_THRESHOLD / MOVING_SAMPLE_COUNT


@dataclass(frozen=True)
class StrokeResult:
    points: list            # int8 (x, y) stroke points
    raster: np.ndarray      # int8 (32, 32, 3)
    prediction: object      # model.Prediction or None without a model
    t_detect: float         # Uno time (s) of the sample that ended the stroke
    t_last_motion: float    # Uno time (s) of the last clearly moving sample (estimate)
    host_detect: float      # perf_counter() when that Uno sample was received


class Recognizer:
    def __init__(self, model=None):
        self.model = model
        self.resampler = Resampler()
        self.tracker = StrokeTracker()
        self._last_motion_t = None
        self._previous_orientation = None

    @property
    def live_points(self):
        """Stroke being drawn (updated every sample while drawing)."""
        return self.tracker.points

    @property
    def drawing(self):
        return self.tracker.state == 1

    def push(self, sample, host_time):
        """Feeds one ImuSample; returns a StrokeResult when a stroke completes."""
        result = None
        for accel, gyro in self.resampler.push(sample.t, sample.accel, sample.gyro):
            points = self.tracker.update(accel, gyro)
            self._track_motion(sample.t)
            if points is not None:
                raster = rasterize_stroke(points)
                prediction = self.model.predict(raster) if self.model else None
                result = StrokeResult(points, raster, prediction, sample.t,
                                      self._last_motion_t or sample.t, host_time)
        return result

    def _track_motion(self, t):
        index = (self.tracker.count - 1) % len(self.tracker.orientation)
        current = self.tracker.orientation[index]
        if self._previous_orientation is not None:
            delta = sum((a - b) ** 2 for a, b in zip(current, self._previous_orientation))
            if delta > _PER_SAMPLE_MOTION:
                self._last_motion_t = t
        self._previous_orientation = list(current)
