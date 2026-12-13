"""Single-striker skill tasks on the match physics. Gymnasium is an optional dependency."""

import base64
import io
import math
from collections import deque

import gymnasium as gym
import numpy as np
from PIL import Image

from ._core.contracts import JointTarget
from .config import Rules
from .match import Match
from .physics import DEFAULT, DT, LIMITS, SCALE
from .vision import observe

SEAT = "blue_1"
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
                success = touched and m.engine.score[0] > 0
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
