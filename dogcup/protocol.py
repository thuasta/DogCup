"""Public units and conventions shared by the server and Python pilots."""

import math
from typing import NotRequired, TypedDict

PROTOCOL_VERSION = 1

# Forward (m/s), left (m/s), counterclockwise (rad/s), in the body frame.
VELOCITY_RANGES = ((-1.0, 2.0), (-1.0, 1.0), (-1.0, 1.0))
ZERO = (0.0, 0.0, 0.0)
COMMAND_TTL_S = 0.25
JOINT_TTL_S = 0.10  # Five Go2 control periods; stale joint poses must not latch.


class StaleGaitFrame(ValueError):
    """Inference finished too late or a newer command superseded this frame."""


class Camera(TypedDict):
    x_m: float
    z_m: float
    pitch_deg: float
    fovy_deg: float
    width: int
    height: int
    renderer: str


class Proprio(TypedDict):
    position_m: list[float]
    height_m: float
    velocity_mps: list[float]
    yaw_rate_rad_s: float
    rpy_rad: list[float]
    posture: str
    joints: list[float]
    rates: list[float]


class Body(TypedDict):
    q: list[float]
    v: list[float]


class ClientGait(TypedDict):
    period_s: float
    base_ang_vel: list[float]
    projected_gravity: list[float]


class MatchStatus(TypedDict):
    phase: str
    score: tuple[int, int] | list[int]
    elapsed: float
    generation: int
    event: dict[str, str | int | float | None] | None


class Observation(MatchStatus):
    mode: str
    seat: str | None
    self: NotRequired[Proprio]
    camera: NotRequired[Camera]
    robots: NotRequired[dict[str, Body]]
    ball: NotRequired[Body | None]
    jpeg: NotRequired[str]


class PlayerPacket(Observation):
    """Common to live seats and lockstep players. Images are not synchronous on the wire."""

    tick: int
    rules: dict[str, str | int | float]
    image_tick: NotRequired[int]
    image_age_s: NotRequired[float]


class RoomPacket(PlayerPacket):
    protocol_version: int
    revision: int
    lease: str | None
    host: bool
    roster: dict[str, str]
    fill: bool
    image_render_s: NotRequired[float]
    client_gait: NotRequired[ClientGait]
    joints_clipped: NotRequired[bool]


def focal_length(camera):
    """Square-pixel pinhole focal length from the camera metadata on a seat packet."""
    return camera["height"] / (2 * math.tan(math.radians(camera["fovy_deg"]) / 2))
