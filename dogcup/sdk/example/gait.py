"""Example: shape the command locally before running the reference Go2 policy."""

import numpy as np

from dogcup.robot import Gait, GaitState, JointTarget, Velocity
from dogcup.robot.go2 import DT
from dogcup.robot.locomotion import Walk


class SmoothWalk(Gait):
    def __init__(self) -> None:
        self.walk = Walk()
        self.speed = np.zeros(3)

    def reset(self) -> None:
        self.walk.reset()
        self.speed.fill(0)

    def step(self, state: GaitState, command: Velocity) -> JointTarget:
        self.speed += np.clip(command - self.speed, -2 * DT, 2 * DT)
        return self.walk.step(state, tuple(self.speed))
