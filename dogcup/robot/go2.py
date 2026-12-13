"""Single Go2 deployment. No policy runtime or physics engine is loaded here."""

import math
from pathlib import Path

import numpy as np
import yaml

from dogcup.protocol import Camera, focal_length

ASSETS = Path(__file__).parent / "assets"
DEPLOY = yaml.safe_load((ASSETS / "deploy.yaml").read_text(encoding="utf-8"))
DT = DEPLOY["step_dt"]
SUBSTEPS = 10
DEFAULT = np.array(DEPLOY["default_joint_pos"], dtype=np.float32)
RESET_JOINTS = np.array(DEPLOY["default_joint_pos"], dtype=np.float64)
RESET_HEIGHT = 0.32
# The flat-ground policy was calibrated with identical gains on all twelve joints.
KP, KD = 20.0, 1.0
SCALE = np.array(DEPLOY["actions"]["JointPositionAction"]["scale"], dtype=np.float32)
JOINTS = tuple(
    f"{leg}_{part}_joint" for leg in ("FL", "FR", "RL", "RR") for part in ("hip", "thigh", "calf")
)
CAMERA: Camera = {
    "x_m": 0.33,
    "z_m": 0.04,
    "pitch_deg": 24.0,
    "fovy_deg": 75.0,
    "width": 320,
    "height": 180,
    "renderer": "ray",
}
PITCH = math.radians(CAMERA["pitch_deg"])
FOCAL = focal_length(CAMERA)
MOUNT = (CAMERA["x_m"], 0.0, CAMERA["z_m"])
AXES = [0, -1, 0, math.sin(PITCH), 0, math.cos(PITCH)]
RANGES = DEPLOY["commands"]["base_velocity"]["ranges"]
LIMITS = np.array([RANGES[k] for k in ("lin_vel_x", "lin_vel_y", "ang_vel_z")]).T


def velocity(values):
    if not isinstance(values, (tuple, list, np.ndarray)) or np.shape(values) != (3,):
        raise ValueError("expected [vx, vy, vyaw]")
    if any(isinstance(x, (bool, np.bool_)) for x in values):
        raise ValueError("boolean velocity")
    v = np.asarray(values)
    if (
        v.dtype.kind not in "fiu"
        or not np.isfinite(v).all()
        or (v < LIMITS[0]).any()
        or (v > LIMITS[1]).any()
    ):
        raise ValueError("velocity outside Go2 policy limits")
    return tuple(map(float, v))
