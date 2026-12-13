"""Bounded visual memory with scene-change selection and periodic refresh."""
import base64
import io
import time
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 2_000_000


@dataclass
class Frame:
    jpeg: bytes
    reason: str
    change: float
    color: str
    timestamp: float

    @property
    def data_url(self):
        return "data:image/jpeg;base64," + base64.b64encode(self.jpeg).decode()


class VisualBuffer:
    """Cheap RGB thumbnail difference retains color changes as well as motion.

    This is a visual novelty heuristic, not an object detector. Semantic reasoning
    is performed by the live multimodal model over selected frames.
    """
    def __init__(self, min_interval=0.8, heartbeat=3.0, threshold=0.055):
        self.min_interval, self.heartbeat, self.threshold = min_interval, heartbeat, threshold
        self.previous = None
        self.last_selected = float("-inf")
        self.latest = None
        self.seen = self.selected = 0

    def consider(self, payload: bytes, now=None):
        now = time.monotonic() if now is None else now
        if len(payload) > 150_000:
            raise ValueError("Frame exceeds 150 KB")
        with Image.open(io.BytesIO(payload)) as source:
            if source.width * source.height > 2_000_000:
                raise ValueError("Frame exceeds two megapixels")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((640, 480))
        self.seen += 1
        thumb = np.asarray(image.resize((32, 24)), dtype=np.float32) / 255
        change = 1.0 if self.previous is None else float(np.abs(thumb - self.previous).mean())
        elapsed = now - self.last_selected
        reason = "initial" if self.previous is None else "scene change" if change >= self.threshold else "refresh"
        if elapsed < self.min_interval or (change < self.threshold and elapsed < self.heartbeat):
            return None
        self.previous = thumb
        self.last_selected = now
        self.selected += 1
        color_values = thumb.mean(axis=(0, 1))
        color = ("red", "green", "blue")[int(color_values.argmax())]
        if float(color_values.max() - color_values.min()) < 0.07:
            color = "neutral"
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=65, optimize=True)
        self.latest = Frame(output.getvalue(), reason, change, color, now)
        return self.latest

    def stats(self):
        return {"seen": self.seen, "selected": self.selected,
                "filtered_pct": round(100 * (1 - self.selected / max(1, self.seen)), 1),
                "retained_frames": int(self.latest is not None)}
