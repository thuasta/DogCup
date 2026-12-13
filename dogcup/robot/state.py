from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


def as_vector(value: Any, name: str, size: int | None = None) -> np.ndarray:
    """Coerce ``value`` into a finite 1-D float64 array, validating its length."""

    array = np.asarray(value, dtype=np.float64)
    if array.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional, got shape {array.shape}")
    if size is not None and array.shape != (size,):
        raise ValueError(f"{name} must contain {size} values, got {array.shape[0]}")
    if array.size == 0:
        raise ValueError(f"{name} must not be empty")
    if not np.isfinite(array).all():
        raise ValueError(f"{name} must contain only finite values")
    return array


@dataclass(frozen=True, slots=True)
class WorldPose:
    """Planar pose in field coordinates, in metres and radians."""

    x: float
    y: float
    yaw: float


@dataclass(frozen=True, slots=True)
class ProprioState:
    """High-rate body state in Go2 policy joint order."""

    sim_time: float
    dof_pos: np.ndarray
    dof_vel: np.ndarray
    base_ang_vel: np.ndarray
    projected_gravity: np.ndarray
    base_yaw: float = 0.0
    upright_cos: float = 1.0
    world_pose: WorldPose | None = None

    def __post_init__(self) -> None:
        dof_pos = as_vector(self.dof_pos, "dof_pos")
        object.__setattr__(self, "dof_pos", dof_pos)
        object.__setattr__(self, "dof_vel", as_vector(self.dof_vel, "dof_vel", dof_pos.size))
        object.__setattr__(self, "base_ang_vel", as_vector(self.base_ang_vel, "base_ang_vel", 3))
        object.__setattr__(
            self, "projected_gravity", as_vector(self.projected_gravity, "projected_gravity", 3)
        )
        for field_name in ("sim_time", "base_yaw", "upright_cos"):
            value = float(getattr(self, field_name))
            if not np.isfinite(value):
                raise ValueError(f"ProprioState.{field_name} must be finite")
            object.__setattr__(self, field_name, value)

    @property
    def dof_count(self) -> int:
        return int(self.dof_pos.size)


@dataclass(frozen=True, slots=True)
class JointTarget:
    """Joint-space command; the only low-level output a skill pack may produce."""

    q_des: np.ndarray

    def __post_init__(self) -> None:
        object.__setattr__(self, "q_des", as_vector(self.q_des, "q_des", 12))

    @property
    def dof_count(self) -> int:
        return int(self.q_des.size)
