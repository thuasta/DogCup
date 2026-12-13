"""One camera-only player on the ordinary match physics. No contestant code runs here."""

import math

from dogcup.GameController import Match, Rules, observe, proprio
from dogcup.protocol import COMMAND_TTL_S, ZERO, PlayerPacket
from dogcup.robot.go2 import DT, velocity
from dogcup.sdk import Player

SEAT = "blue_1"


class _TrialPlayer(Player[PlayerPacket]):
    seat = SEAT

    def __init__(self, exchange):
        self._exchange = exchange

    def _call(self, op, **params):
        return self._exchange(op, **params)


class PushBallTrial:
    """The host advances simulation and scores; only ``player`` is a seat interface."""

    period = DT

    def __init__(self, ball_xy=(0.9, 0.0), *, seconds=600):
        m = self._match = Match(Rules(red=0, mode="camera", seconds=seconds))
        x, y = ball_xy
        sx, sy, _ = m.plants[SEAT].body_position()
        field = m.rules.field
        r = field.ball_radius
        if not (abs(sx + x) < field.half_length - r and abs(sy + y) < field.half_width - r):
            raise ValueError("Ball must start inside the pitch")
        if math.hypot(max(abs(x) - 0.33, 0), max(abs(y) - 0.17, 0)) < r:
            raise ValueError("Ball overlaps the Go2")
        m.scene.place_ball((sx + x, sy + y, r))
        if m.tracker.touching():
            raise ValueError("Ball overlaps the Go2")
        self._start = m.scene.ball_position()
        self._yaw = proprio(m, SEAT)["rpy_rad"][2]
        self._command = ZERO
        self._expires = 0.0
        self._quiet = 0
        self._stop_requested = False
        self._errors = 0
        self.player: Player[PlayerPacket] = _TrialPlayer(self._exchange)
        m.play()

    @property
    def elapsed(self):
        return self._match.ticks * DT

    def _exchange(self, op, *, v=None, image=False) -> PlayerPacket:
        m = self._match
        if op in ("move", "stop"):
            self._command = ZERO
            if op == "move":
                try:
                    self._command = velocity(v)
                except ValueError:
                    self._errors += 1
                    raise
                if m.phase != "play":
                    self._command = ZERO
                    raise ValueError("Trial ended")
            self._expires = self.elapsed + COMMAND_TTL_S
            self._stop_requested = self._command == ZERO
            if not self._stop_requested:
                self._quiet = 0
        elif op != "observe":
            raise ValueError("Unknown player request")
        view: PlayerPacket = {
            **observe(m, SEAT, image=image or op == "observe"),
            "tick": m.ticks,
            "rules": m.rules.public(),
        }
        if "jpeg" in view:
            view["image_tick"] = m.ticks
            view["image_age_s"] = 0.0
        return view

    def advance(self, seconds):
        """Step whole control periods, rounding up as for a lockstep sleep."""
        if not math.isfinite(seconds) or seconds < 0:
            raise ValueError("Expected nonnegative finite seconds")
        m = self._match
        for _ in range(math.ceil(seconds / DT - 1e-9)):
            if m.phase != "play":
                raise RuntimeError("Trial ended")
            command = self._command if self.elapsed < self._expires else ZERO
            m.step({SEAT: command})
            if self._stop_requested:
                state = proprio(m, SEAT)
                quiet = (
                    state["posture"] == "standing"
                    and math.hypot(*state["velocity_mps"]) < 0.05
                    and abs(state["yaw_rate_rad_s"]) < 0.1
                )
                self._quiet = self._quiet + 1 if quiet else 0

    def result(self):
        """Score measured world state only. A read never advances the clock."""
        m = self._match
        x, y, _ = m.scene.ball_position()
        forward = (x - self._start[0]) * math.cos(self._yaw) + (y - self._start[1]) * math.sin(
            self._yaw
        )
        touches = m.touches[SEAT]
        stopped = self._stop_requested and self._quiet >= 3
        failure = None
        if self._errors:
            failure = "command_failed"
        elif any(e["kind"] == "out" for e in m.events):
            failure = "out_of_bounds"
        elif not stopped:
            failure = "stop_unconfirmed"
        elif not touches or forward < 0.30:
            failure = "goal_missed"
        return {
            "ok": failure is None,
            "failure": failure,
            "metrics": {
                "ball_forward_m": round(forward, 4),
                "touches": touches,
                "stop_confirmed": stopped,
                "command_errors": self._errors,
                "sim_s": self.elapsed,
            },
        }
