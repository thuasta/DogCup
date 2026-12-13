from __future__ import annotations

import math

import mujoco
import numpy as np

from dogcup.robot.go2 import RESET_HEIGHT, RESET_JOINTS
from dogcup.robot.state import ProprioState, WorldPose
from dogcup.sdk.rotation import quat_wxyz_to_matrix, yaw_from_quat

from .binding import RobotModelBinding

SENSOR_NAMES = ("position", "orientation", "linear-velocity", "angular-velocity")


class MujocoPlant:
    """A single articulated robot inside a MuJoCo model."""

    def __init__(self, model, data, prefix):
        self.model, self.data = model, data
        self.binding = RobotModelBinding.bind(model, prefix)
        self._sensor_ids = {name: model.sensor(prefix + name).id for name in SENSOR_NAMES}
        self._qpos_adr = np.asarray(self.binding.qpos_addresses)
        self._qvel_adr = np.asarray(self.binding.qvel_addresses)

    @property
    def sim_time(self) -> float:
        return float(self.data.time)

    def reset(self, body_pose: WorldPose, *, forward: bool = True) -> None:
        root = self.binding.root_qpos_address
        half = body_pose.yaw * 0.5
        self.data.qpos[root : root + 7] = (
            body_pose.x,
            body_pose.y,
            RESET_HEIGHT,
            math.cos(half),
            0.0,
            0.0,
            math.sin(half),
        )
        self.data.qpos[self._qpos_adr] = RESET_JOINTS
        root_qvel = self.binding.root_qvel_address
        self.data.qvel[root_qvel : root_qvel + 6] = 0.0
        self.data.qvel[self._qvel_adr] = 0.0
        self.data.ctrl[list(self.binding.actuator_ids)] = 0.0
        if forward:
            mujoco.mj_forward(self.model, self.data)

    def body_position(self) -> tuple[float, float, float]:
        """World position of the robot's root body."""

        position = self.data.xpos[self.binding.root_body_id]
        return (float(position[0]), float(position[1]), float(position[2]))

    # -- sensing ---------------------------------------------------------
    def read_proprio(self) -> ProprioState:
        position = np.asarray(self.data.sensor(self._sensor_ids["position"]).data, dtype=np.float64)
        orientation = np.asarray(
            self.data.sensor(self._sensor_ids["orientation"]).data, dtype=np.float64
        )
        angular_velocity = np.asarray(
            self.data.sensor(self._sensor_ids["angular-velocity"]).data, dtype=np.float64
        )
        rotation = quat_wxyz_to_matrix(orientation)
        projected_gravity = rotation.T @ np.asarray((0.0, 0.0, -1.0), dtype=np.float64)
        yaw = yaw_from_quat(orientation)
        return ProprioState(
            sim_time=self.sim_time,
            dof_pos=np.asarray(self.data.qpos[self._qpos_adr], dtype=np.float64),
            dof_vel=np.asarray(self.data.qvel[self._qvel_adr], dtype=np.float64),
            base_ang_vel=angular_velocity,
            projected_gravity=projected_gravity,
            base_yaw=yaw,
            upright_cos=float(-projected_gravity[2]),
            world_pose=WorldPose(
                x=float(position[0]),
                y=float(position[1]),
                yaw=yaw,
            ),
        )

    def base_height(self) -> float:
        return float(self.data.qpos[self.binding.root_qpos_address + 2])
