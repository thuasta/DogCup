"""Single-striker skill tasks on the match physics. Gymnasium is an optional dependency."""

import math
from collections import deque

import gymnasium as gym
import numpy as np

from dogcup.GameController import Match, Rules, observe
from dogcup.robot.go2 import DEFAULT, DT, SCALE
from dogcup.robot.state import JointTarget
from dogcup_research.features import IMAGE_SIZE, decode_velocity, encode

SEAT = "blue_1"


class SkillEnv(gym.Env):
    """Approach to 0.55 m, push 0.30 m, or score in the positive-x goal."""

    def __init__(
        self,
        task="push",
        mode="partial",
        length=9.0,
        width=6.0,
        seconds=10,
        control="velocity",
        repeat=None,
        delay=0,
        noise=0.0,
    ):
        if task not in ("approach", "push", "score") or control not in ("velocity", "joints"):
            raise ValueError("Unknown skill or action contract")
        self.task, self.control = task, control
        self.repeat = (1 if control == "joints" else 5) if repeat is None else repeat
        if (
            type(self.repeat) is not int
            or self.repeat < 1
            or type(delay) is not int
            or delay < 0
            or not 0 <= noise < math.inf
        ):
            raise ValueError("Expected positive repeat and nonnegative action delay/noise")
        self.delay, self.noise = delay, noise
        self.match = Match(Rules(length, width, 1, 0, mode, seconds))
        self.ctrl_dt = self.repeat * DT
        self.action_space = gym.spaces.Box(-1.0, 1.0, (3 if control == "velocity" else 12,), np.float32)
        dim = 33 + (3 * math.prod(IMAGE_SIZE) if mode == "camera" else 5)
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, (dim,), np.float32)
        self.done = True

    def _obs(self):
        return encode(observe(self.match, SEAT))

    def _distance(self):
        return math.dist(
            self.match.plants[SEAT].body_position()[:2], self.match.scene.ball_position()[:2]
        )

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        m = self.match
        m.reset(start=True)
        start = m.plants[SEAT].body_position()
        if options and "ball_xy" in options:
            x, y = options["ball_xy"]
        else:
            x = start[0] + self.np_random.uniform(0.75, 1.5)
            y = self.np_random.uniform(-0.35, 0.35)
        if not (
            abs(x) < m.rules.length / 2 - 0.11
            and abs(y) < m.rules.width / 2 - 0.11
            and math.dist((x, y), start[:2]) > 0.5
        ):
            raise ValueError("Ball must start inside the field and clear of the Go2")
        self.initial_x = x
        m.scene.place_ball((x, y, 0.11))
        self.queue = deque(
            np.zeros(self.action_space.shape, dtype=np.float32) for _ in range(self.delay)
        )
        self.done = False
        return self._obs(), {}

    def step(self, action):
        if self.done:
            raise gym.error.ResetNeeded("Reset before stepping a new trial")
        action = np.array(action, dtype=np.float32, copy=True)
        if not self.action_space.contains(action):
            raise ValueError("Expected a finite normalized action in [-1,1]")
        self.queue.append(action)
        action = self.queue.popleft()
        if self.noise:
            action = np.clip(action + self.np_random.normal(0, self.noise, action.shape), -1, 1)
        m = self.match
        before = m.scene.ball_position()[0]
        distance = self._distance()
        if self.control == "joints":
            inputs = {"joint_targets": {SEAT: JointTarget(DEFAULT + SCALE * action)}}
        else:
            inputs = {"commands": {SEAT: decode_velocity(action)}}
        for _ in range(self.repeat):
            call = m.step(**inputs)
            fallen = (
                m.plants[SEAT].base_height() < 0.16 or m.plants[SEAT].read_proprio().upright_cos < 0.5
            )
            ball_x = m.scene.ball_position()[0]
            touched = m.touches[SEAT] > 0
            if self.task == "approach":
                success = self._distance() <= 0.55
            elif self.task == "push":
                success = touched and ball_x - self.initial_x >= 0.30
            else:
                success = touched and m.state.score[0] > 0
            failed = fallen or bool(call and (call.kind != "goal" or call.team != 0))
            success = bool(success and not failed)
            terminated = bool(success or failed or call)
            truncated = m.phase == "finished" and not terminated
            if terminated or truncated:
                break
        self.done = terminated or truncated
        reward = distance - self._distance()
        if self.task != "approach":
            reward = 0.2 * reward + (2 * (ball_x - before) if touched else 0.0)
        reward += 1.0 if success else (-1.0 if terminated else 0.0)
        return self._obs(), float(reward), terminated, truncated, {"success": success}
