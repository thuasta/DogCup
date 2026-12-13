"""Example SDK policy. Its only argument is the same packet an external pilot receives."""

import base64
import io
import math

import numpy as np
from PIL import Image

from dogcup.sdk import focal_length
from dogcup.sdk.rotation import yaw_from_quat


class Striker:
    def __init__(self):
        self.last_seen = -10
        self.turn = 1

    def __call__(self, view):
        if view["phase"] != "play":
            return (0, 0, 0)
        now = view["elapsed"]
        if view["mode"] == "camera":
            image = Image.open(io.BytesIO(base64.b64decode(view["jpeg"])))
            r, g, b = np.asarray(image, dtype=np.int16).transpose(2, 0, 1)
            _, cols = np.where((g - r > 65) & (g - b > 65))
            if len(cols) < 5:
                return self._search(now)
            angle = math.atan((image.width / 2 - cols.mean()) / focal_length(view["camera"]))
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
