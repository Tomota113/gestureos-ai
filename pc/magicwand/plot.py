"""Live matplotlib view: current stroke, model input image and class scores."""
import matplotlib.pyplot as plt
import numpy as np

from .raster import to_uint8_image


class LivePlot:
    def __init__(self, labels, title="Magic Wand IA"):
        plt.ion()
        self.figure, (self.ax_stroke, self.ax_raster, self.ax_scores) = plt.subplots(
            1, 3, figsize=(13, 4.4))
        self.figure.canvas.manager.set_window_title(title)
        self.ax_stroke.set_title("Trait (plan aligné sur la gravité)")
        self.ax_stroke.set_xlim(-1.05, 1.05)
        self.ax_stroke.set_ylim(-1.05, 1.05)
        self.ax_stroke.set_aspect("equal")
        self.ax_stroke.add_patch(plt.Rectangle((-0.6, -0.6), 1.2, 1.2, fill=False, ls=":",
                                               ec="grey"))  # Rasterized area (range 0.6).
        self.line, = self.ax_stroke.plot([], [], lw=2)
        self.ax_raster.set_title("Entrée du modèle 32x32")
        self.image = self.ax_raster.imshow(np.zeros((32, 32, 3), dtype=np.uint8))
        self.ax_raster.axis("off")
        self.ax_scores.set_title("Scores softmax (non calibrés)")
        self.bars = self.ax_scores.bar(labels, np.zeros(len(labels)))
        self.ax_scores.set_ylim(0, 1)
        self.status = self.figure.suptitle("En attente d'un tracé…")
        self.figure.tight_layout()

    @property
    def open(self):
        return plt.fignum_exists(self.figure.number)

    def show_stroke(self, points, drawing):
        if points:
            xy = np.array(points, dtype=float) / 128
            self.line.set_data(xy[:, 0], xy[:, 1])
        self.line.set_color("tab:orange" if drawing else "tab:blue")

    def show_result(self, result, text):
        self.show_stroke(result.points, False)
        self.image.set_data(to_uint8_image(result.raster))
        if result.prediction:
            for bar, score in zip(self.bars, result.prediction.scores):
                bar.set_height(score)
        self.status.set_text(text)

    def refresh(self):
        self.figure.canvas.draw_idle()
        plt.pause(0.001)
