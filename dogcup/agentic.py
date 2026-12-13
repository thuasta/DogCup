"""Offline AgenticCyberdog tool backend. This module never loads the vendor SDK."""

import hashlib
import math
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .config import Rules
from .match import Match
from .physics import ASSETS, CAMERA, DT, ZERO, velocity
from .vision import front, jpeg, proprio

SEAT = "blue_1"


class DogCupBackend:
    # Core uses this compatibility tag for its walking-policy tool schema and settling window.
    name = "minepilot"
    profile = "dogcup-go2"
    robot_id = "unitree_go2"
    motion = "dogcup-velocity-flat"
    lockstep = True
    period = DT

    def __init__(self, ball_xy=(0.9, 0.0)):
        self.camera = CAMERA.copy()
        self.match = Match(Rules(red=0, mode="camera", seconds=600))
        self.scene = self.match.scene
        x, y = ball_xy
        sx, sy, _ = self.match.plants[SEAT].body_position()
        if not (math.isfinite(x) and math.isfinite(y) and abs(sx + x) < 4.39 and abs(sy + y) < 2.89):
            raise ValueError("Ball must start inside the pitch")
        if math.hypot(max(abs(x) - 0.33, 0), max(abs(y) - 0.17, 0)) < 0.11:
            raise ValueError("Ball overlaps the Go2")
        self.scene.place_ball((sx + x, sy + y, 0.11))
        self.match.play()
        self.pack_sha256 = hashlib.sha256((ASSETS / "manifest.yaml").read_bytes()).hexdigest()
        self.avoid = True  # Only a simulator API flag, never an obstacle planner.
        self.closed = False
        self.after_tick = None
        self.command = ZERO
        self.expires = 0.0
        self.ticks = 0

    def start(self):
        if self.closed:
            raise RuntimeError("Simulation closed")

    def close(self):
        self.sport_stop()
        self.closed = True

    def now(self):
        return self.ticks * DT

    monotonic = now
    stamp = property(now)

    def sleep(self, seconds):
        for _ in range(math.ceil(seconds / DT - 1e-9)):
            if self.closed or self.match.phase != "play":
                raise RuntimeError("Trial ended")
            v = self.command if self.now() < self.expires else ZERO
            self.match.step({SEAT: v})
            self.ticks += 1
            if self.after_tick:
                self.after_tick(self)

    def snapshot(self):
        p = proprio(self.match, SEAT)
        stamp = self.now()
        return {
            "sport": {
                "t": stamp,
                "code": 100 if p["posture"] == "standing" else 0,
                "position": p["position_m"] + [p["height_m"]],
                "height": p["height_m"],
                "velocity": p["velocity_mps"] + [0.0],
                "rpy": p["rpy_rad"],
                "yaw_speed": p["yaw_rate_rad_s"],
            },
            "remote": {"t": stamp, "keys": 0, "axes": [0.0] * 4, "soc": 100},
        }

    def ground_truth(self):
        """For the offline judge only, never passed to a candidate program."""
        return {
            "position": list(self.match.plants[SEAT].body_position()),
            "yaw": proprio(self.match, SEAT)["rpy_rad"][2],
            "ball_position": list(self.scene.ball_position()),
            "sim_time": self.now(),
        }

    def sport_move(self, vx, vy, vyaw):
        if self.closed or (any((vx, vy, vyaw)) and self.snapshot()["sport"]["code"] != 100):
            return -1
        self.command = velocity((vx, vy, vyaw))
        self.expires = self.now() + 0.25
        return 0

    def sport_stop(self):
        self.command = ZERO
        self.expires = 0.0
        return 0

    def sport_call(self, *args):
        return -1

    def avoid_set(self, on):
        self.avoid = on
        return 0

    def avoid_get(self):
        return self.avoid

    def get_image(self):
        return 0, jpeg(front(self.match, SEAT))


@contextmanager
def world(directory, ball_xy=(0.9, 0.0)):
    """Create an isolated lockstep Core from a sibling AgenticCyberdog checkout."""
    from go2_mcp_lite.server import Core

    with tempfile.TemporaryDirectory(prefix="dogcup-") as tmp:
        backend = DogCupBackend(ball_xy)
        core = Core(backend, str(directory), str(Path(tmp) / "lock"), str(Path(tmp) / "estop"))
        core.server.update(engine="DogCup", pack_hash_source="dogcup/assets/manifest.yaml")
        core.instructions = core.instructions.replace(
            "MinePilot walking policy", "DogCup Go2 ONNX walking policy"
        )
        core.agent = {"name": "dogcup", "version": "0.1.0"}
        try:
            state, _ = core.call("get_state", {})
            if not state["ok"] or not state["state"]["fresh"]:
                raise RuntimeError("No fresh initial simulation state")
            yield core
        finally:
            core.shutdown("end_dogcup_trial")


def evaluate(directory, steps=None, ball_xy=(0.9, 0.0)):
    """Run an existing Agentic program with only the camera/odometry tool interface."""
    from embodied_agent.feedback import feedback_capability
    from embodied_agent.lab import check_program, judge
    from embodied_agent.robot import execute, feedback_step
    from go2_mcp_lite.backend_sim import PACKS

    goal = {"kind": "push_ball"}
    with world(directory, ball_xy) as core:
        backend = core.backend
        camera = core.server["camera"]
        if steps is None:
            pack = PACKS["go2"]
            steps = [feedback_capability(camera, pack.approach_mps, pack.push_s)["step"]]
        check_program(steps, core.schemas, goal)
        before = backend.ground_truth()
        trace, error = execute(
            core.call, camera, steps, goal, feedback=lambda spec: feedback_step(core, spec)
        )
        passed, metrics = judge(goal, before, backend.ground_truth())
        touches = backend.match.touches[SEAT]
        stopped = any(t.get("stop_confirmed") for t in trace) and all(
            t.get("stop_confirmed") for t in trace if t["tool"] in ("feedback", "move")
        )
        if not error:
            if not stopped or backend.command != ZERO:
                error = "stop_unconfirmed"
            elif not touches or not passed:
                error = "goal_missed"
            elif any(e["kind"] == "out" for e in backend.match.events):
                error = "out_of_bounds"
        return {
            "ok": not error,
            "failure": error,
            "metrics": dict(**metrics, touches=touches, stop_confirmed=stopped, sim_s=backend.now()),
            "ball_xy": ball_xy,
            "engine": core.server["engine"],
            "manifest_sha256": backend.pack_sha256,
            "upstream_sha256": core.server["code_sha256"],
            "trace": trace,
        }
