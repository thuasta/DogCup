"""Public units and conventions shared by the server and Python pilots."""

import math

# Forward (m/s), left (m/s), counterclockwise (rad/s), in the body frame.
VELOCITY_RANGES = ((-1.0, 2.0), (-1.0, 1.0), (-1.0, 1.0))
ZERO = (0.0, 0.0, 0.0)
COMMAND_TTL_S = 0.25
JOINT_TTL_S = 0.10  # Five Go2 control periods; stale joint poses must not latch.


class StaleGaitFrame(ValueError):
    """Inference finished too late or a newer command superseded this frame."""


def focal_length(camera):
    """Square-pixel pinhole focal length from the camera metadata on a seat packet."""
    return camera["height"] / (2 * math.tan(math.radians(camera["fovy_deg"]) / 2))
