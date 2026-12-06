"""TFLite digit classifier (pretrained magic_wand model or a retrained one)."""
from dataclasses import dataclass
from pathlib import Path
import warnings

import numpy as np

DEFAULT_MODEL = Path(__file__).resolve().parents[2] / "models" / "magic_wand_digits.tflite"
LABELS = tuple(str(d) for d in range(10))
# Threshold used by the official notebook to discard uncertain predictions.
# It is a softmax score, not a calibrated probability, and is not tuned for you.
NOTEBOOK_SCORE_THRESHOLD = 0.75


def _interpreter_class():
    try:
        import tensorflow as tf
        return tf.lite.Interpreter
    except ImportError:
        pass
    try:  # Official successor of tf.lite.Interpreter, same API.
        from ai_edge_litert.interpreter import Interpreter
        return Interpreter
    except ImportError as exc:
        raise ImportError("Install tensorflow (or ai-edge-litert) to run the model") from exc


@dataclass(frozen=True)
class Prediction:
    index: int
    label: str
    score: float      # Dequantized softmax output of the winning class.
    scores: tuple     # All dequantized outputs.
    accepted: bool    # score >= threshold


class DigitModel:
    """Checks the magic_wand tensor contract, then classifies int8 rasters."""

    def __init__(self, path=DEFAULT_MODEL, labels=LABELS, threshold=NOTEBOOK_SCORE_THRESHOLD):
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message=".*tf.lite.Interpreter is deprecated.*")
            self.interpreter = _interpreter_class()(model_path=str(path))
        self.interpreter.allocate_tensors()
        self.input = self.interpreter.get_input_details()[0]
        self.output = self.interpreter.get_output_details()[0]
        self.labels = tuple(labels)
        self.threshold = threshold
        self.path = Path(path)
        # Same checks as magic_wand.ino setup().
        if (list(self.input["shape"]) != [1, 32, 32, 3] or self.input["dtype"] != np.int8
                or tuple(self.input["quantization"]) != (1.0, -128)):
            raise ValueError(f"Unexpected model input: {self.input}")
        if (list(self.output["shape"]) != [1, len(self.labels)]
                or self.output["dtype"] != np.int8):
            raise ValueError(f"Unexpected model output: {self.output}")

    def predict(self, raster):
        """raster: int8 array (32, 32, 3) from raster.rasterize_stroke."""
        if raster.shape != (32, 32, 3) or raster.dtype != np.int8:
            raise ValueError("Expected an int8 (32, 32, 3) raster")
        self.interpreter.set_tensor(self.input["index"], raster[np.newaxis])
        self.interpreter.invoke()
        raw = self.interpreter.get_tensor(self.output["index"])[0].astype(np.float32)
        scale, zero_point = self.output["quantization"]
        scores = (raw - zero_point) * scale
        index = int(np.argmax(scores))  # First maximum, like the reference loop.
        score = float(scores[index])
        return Prediction(index, self.labels[index], score, tuple(float(s) for s in scores),
                          score >= self.threshold)
