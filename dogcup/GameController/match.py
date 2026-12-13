"""Synchronous 50 Hz match. All callers, including training, step this same world."""

import math
from functools import lru_cache

from dogcup.robot.go2 import ASSETS, DT, velocity
from dogcup.robot.locomotion import Walk
from dogcup.sdk.protocol import ZERO
from dogcup.simulation.scene import Go2Scene
from dogcup.simulation.touch import TouchTracker

from .referee import AutoReferee
from .rules import Rules
from .state import MatchState


@lru_cache(maxsize=4)
def _ready(gait):
    # Warm up one body once, then rotate the same balanced pose into each formation.
    scene = Go2Scene(Rules(red=0))
    policy = Walk(gait)
    plant = scene.plants["blue_1"]
    for _ in range(round(4 / DT)):
        scene.targets[0] = policy.step(plant.read_proprio(), ZERO).q_des
        scene.integrate()
    if plant.base_height() < 0.24 or plant.read_proprio().upright_cos < 0.85:
        raise ValueError("Go2 gait failed the standing check")
    return scene.data.qpos[:19].copy(), policy.last.copy()


class Match:
    def __init__(self, rules=None, gait=ASSETS / "policy.onnx"):
        rules = self.rules = rules or Rules()
        self.scene = Go2Scene(rules)
        self.plants = self.scene.plants
        self.state = MatchState(rules.seconds)
        self.referee = AutoReferee(rules.field, team_of=lambda k: int(k.startswith("red")), margin_m=0)
        self.tracker = TouchTracker(self.scene)
        self.ball_id = self.scene.model.geom("ball_geom").id
        self.floor_id = self.scene.model.geom("floor").id
        self.gaits = {k: Walk(gait) for k in self.plants}
        self.ready = _ready(gait)
        self.reset()

    def reset(self, *, start=False):
        self.state.reset()
        self.ticks = 0
        self.events = []
        self.touches = dict.fromkeys(self.plants, 0)
        self.respawn()
        if start:
            self.play()

    def respawn(self):
        pose, last = self.ready
        self.scene.reset(ready_pose=pose)
        for gait in self.gaits.values():
            gait.last[:] = last
        self.tracker.reset()
        self.referee.reset()
        self.contact = set()
        self.fallen = dict.fromkeys(self.plants, 0)
        self.last_velocity = dict.fromkeys(self.plants, ZERO)
        self._joint_control = set()

    @property
    def phase(self):
        return self.state.phase

    def play(self):
        self.state.play()

    def pause(self):
        self.state.pause()
        self.last_velocity = dict.fromkeys(self.plants, ZERO)

    def kickoff(self):
        self.state.restart()
        self.respawn()

    def _contact(self):
        pairs = self.scene.data.contact.geom
        if not ((pairs == self.ball_id).any(axis=1) & (pairs != self.floor_id).all(axis=1)).any():
            self.contact.clear()
            return
        touching = set(self.tracker.touching())
        for seat in sorted(touching - self.contact):
            self.touches[seat] += 1
        if touching:
            self.tracker.update()
        self.contact = touching

    def step(self, commands=None, *, joint_targets=None):
        """One control frame. Each seat uses either velocity or a joint target."""
        if self.phase != "play":
            return None
        commands = commands or {}
        joint_targets = joint_targets or {}
        if (commands.keys() | joint_targets.keys()) - self.plants.keys():
            raise KeyError("unknown seat")
        if commands.keys() & joint_targets.keys():
            raise ValueError("Cannot combine joint and velocity commands for one seat")
        self.last_velocity = {k: velocity(commands[k]) if k in commands else ZERO for k in self.plants}
        for i, (seat, plant) in enumerate(self.plants.items()):
            if seat in joint_targets:
                output = joint_targets[seat]
            else:
                if seat in self._joint_control:
                    self.gaits[seat].reset()
                output = self.gaits[seat].step(plant.read_proprio(), self.last_velocity[seat])
            self.scene.targets[i] = output.q_des
        self._joint_control = set(joint_targets)
        self.scene.integrate(self._contact)
        self.ticks += 1
        call = self.referee.update(
            self.scene.ball_position(), self.ticks * DT, last_touch=self.tracker.last
        )
        if call:
            self.events.append(
                dict(**call.to_payload(), last_touch=self.tracker.last, touches=self.touches.copy())
            )
        # Leave the crossing state intact for the caller's reward and replay.
        self.state.advance(self.ticks * DT, call)
        if self.phase == "finished":
            self.last_velocity = dict.fromkeys(self.plants, ZERO)
        return call

    def resume_after(self, call):
        """Free-play restart after a call. The decision itself belongs to the referee."""
        if not call or self.phase == "finished":
            return
        if call.kind == "goal":
            self.respawn()
        else:
            self.scene.place_ball(call.restart_position)
            self.contact.clear()
            self.tracker.reset()
            self.referee.reset()
        self.last_velocity = dict.fromkeys(self.plants, ZERO)

    def recover(self):
        """Interactive games only: return a downed or runaway dog to a clear spawn."""
        recovered = []
        for k, p in self.plants.items():
            x, y, h = p.body_position()
            down = h < 0.16 or self.scene.data.xmat[p.binding.root_body_id, 8] < 0.5
            out = abs(x) > self.rules.length / 2 + 1.2 or abs(y) > self.rules.width / 2 + 1.2
            self.fallen[k] = self.fallen[k] + 1 if down or out else 0
            if self.fallen[k] < 50:
                continue
            home = self.scene.spawns[k]
            occupied = [b.body_position() for b in self.plants.values() if b is not p]
            occupied.append(self.scene.ball_position())
            if all(math.hypot(home.x - i[0], home.y - i[1]) > 0.8 for i in occupied):
                p.reset(home)
                self.gaits[k].reset()
                self.fallen[k] = 0
                self.last_velocity[k] = ZERO
                recovered.append(k)
        return recovered

    def status(self):
        last = self.events[-1] if self.events else None
        return {
            "phase": self.phase,
            "score": self.state.score,
            "elapsed": self.state.clock_s,
            "generation": self.state.generation,
            "event": {k: last[k] for k in ("kind", "team", "sim_time_s")} if last else None,
        }
