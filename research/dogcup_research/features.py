"""Actor inputs and outputs shared by offline training and live SDK players."""

import base64
import io
import math

import numpy as np
from PIL import Image

from dogcup.sdk import VELOCITY_RANGES

LIMITS = np.asarray(VELOCITY_RANGES).T
IMAGE_SIZE = (64, 36)


def encode(view):
    """The same actor feature function works on a live SDK packet. No Match input."""
    p = view["self"]
    body = np.asarray(
        [
            *p["position_m"],
            p["height_m"],
            *p["velocity_mps"],
            p["yaw_rate_rad_s"],
            *p["rpy_rad"],
            *p["joints"],
            *p["rates"],
        ],
        dtype=np.float32,
    )
    if view["mode"] == "camera":
        with Image.open(io.BytesIO(base64.b64decode(view["jpeg"]))) as im:
            pixels = np.asarray(im.resize(IMAGE_SIZE), dtype=np.float32).transpose(2, 0, 1)
        return np.concatenate((body, pixels.ravel() / 255))
    target = np.zeros(5, dtype=np.float32)
    if view["ball"]:
        me = view["robots"][view["seat"]]
        yaw = p["rpy_rad"][2] + (math.pi if view["seat"].startswith("red") else 0.0)
        c, s = math.cos(yaw), math.sin(yaw)
        for offset, key in ((1, "q"), (3, "v")):
            x, y = np.subtract(view["ball"][key][:2], me[key][:2])
            target[offset : offset + 2] = x * c + y * s, y * c - x * s
        target[0] = 1
    return np.concatenate((body, target))


def decode_velocity(action):
    """Map normalized commands to the asymmetric Go2 policy limits; zero remains stop."""
    v = np.asarray(action, dtype=np.float32)
    return v * np.where(v < 0, -LIMITS[0], LIMITS[1])
