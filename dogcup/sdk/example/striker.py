"""Example SDK policy. Its only argument is the same packet an external pilot receives."""

import base64
import io
import math

import numpy as np
from PIL import Image, ImageFilter

from dogcup.sdk import focal_length
from dogcup.sdk.rotation import yaw_from_quat


def _ball_column(image, camera):
    if camera.get("renderer") == "three":
        # Look for black patches surrounded by white panels below the stands.
        # Keep the kernel size independent of the host's camera resolution.
        image.draft("RGB", (320, 180))
        small = image.resize((320, 180), Image.Resampling.BILINEAR)
        r, g, b = np.asarray(small)[45:].transpose(2, 0, 1)
        hi = np.maximum(np.maximum(r, g), b)
        lo = np.minimum(np.minimum(r, g), b)
        white = (lo > 105) & (hi - lo < 25)
        neighborhood = Image.fromarray(white.astype(np.uint8) * 255).filter(ImageFilter.BoxBlur(4))
        _, cols = np.where((hi < 60) & (np.asarray(neighborhood) > 65))
        if len(cols) < 8:
            return None
        return (float(np.median(cols)) + 0.5) * camera["width"] / small.width
    r, g, b = np.asarray(image, dtype=np.int16).transpose(2, 0, 1)
    _, cols = np.where((g - r > 65) & (g - b > 65))
    return float(cols.mean()) if len(cols) >= 5 else None


class Striker:
    def __init__(self):
        self.last_seen = -10
        self.turn = 1

    def __call__(self, view):
        if view["phase"] != "play":
            return (0, 0, 0)
        now = view["elapsed"]
        if view["mode"] == "camera":
            camera = view["camera"]
            with Image.open(io.BytesIO(base64.b64decode(view["jpeg"]))) as image:
                column = _ball_column(image, camera)
            if column is None:
                return self._search(now)
            angle = math.atan((camera["width"] / 2 - column) / focal_length(camera))
            speed = 0.85
        else:
            if view["ball"] is None:
                return self._search(now)
            me = view["seat"]
            q = view["robots"][me]["q"]
            bx, by = view["ball"]["q"][:2]
            sign = 1 if me.startswith("blue") else -1
            dx, dy = bx - q[0], by - q[1]
            if view["mode"] == "full" and dx * sign < 0.05:
                # Approach from the side when the ball is behind the striker.
                dx -= sign * 0.6
                if abs(dy) < 0.5:
                    dy += 0.65 if by < 0 else -0.65
            angle = math.remainder(math.atan2(dy, dx) - yaw_from_quat(q[3:7]), math.tau)
            speed = min(1.25, 0.75 + math.hypot(dx, dy) * 0.24)
        self.last_seen = now
        self.turn = 1 if angle >= 0 else -1
        return (
            speed * max(0.0, math.cos(angle)),
            0.22 * math.sin(angle),
            max(-1.0, min(1.0, angle * 1.9)),
        )

    def _search(self, now):
        # Continue through the lens's near blind spot briefly, then scan.
        return (0.8, 0, 0) if 0 <= now - self.last_seen < 0.65 else (0, 0, self.turn * 0.85)
