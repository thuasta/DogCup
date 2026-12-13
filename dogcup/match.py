"""Synchronous 50 Hz match. All callers, including training, step this same world."""

import math
from functools import lru_cache

import mujoco as mj

from ._core.arena.engine import ArenaConfig, MatchEngine, SeatSpec
from ._core.arena.referee import AutoReferee
from ._core.backends.mujoco.touch import TouchTracker
from ._core.contracts.rules import AdminCommand, AdminVerb, MatchPhase
from .config import Rules
from .physics import ASSETS, DT, SUBSTEPS, ZERO, Go2Scene, Walk, velocity


@lru_cache(maxsize=4)
def _ready(gait):
    # Warm up one body once, then rotate the same balanced pose into each formation.
    scene = Go2Scene(Rules(red=0))
    policy = Walk(gait)
    plant = scene.plant("blue_1")
    for _ in range(round(4 / DT)):
        plant.apply_command(policy.target(plant.read_proprio(), ZERO))
        scene.step(SUBSTEPS)
        mj.mj_forward(scene.model, scene.data)
    if plant.base_height() < 0.24 or plant.read_proprio().upright_cos < 0.85:
        raise ValueError("Go2 gait failed the standing check")
    return scene.data.qpos[:19].copy(), policy.last.copy()


class Match:
    def __init__(self, rules=None, gait=ASSETS / "policy.onnx"):
        rules = self.rules = rules or Rules()
        self.scene = Go2Scene(rules)
        self.plants = self.scene.plants
        seats = tuple(SeatSpec(k, self.scene.team_of(k), k) for k in self.plants)
        self.engine = MatchEngine(seats, config=ArenaConfig(half_duration_s=rules.seconds))
        self.referee = AutoReferee(rules.field, team_of=self.scene.team_of, margin_m=0)
        self.tracker = TouchTracker(self.scene)
        self.ball_id = self.scene.model.geom("ball_geom").id
        self.floor_id = self.scene.model.geom("floor").id
        self.gaits = {k: Walk(gait) for k in self.plants}
        self.ready = _ready(gait)
        self.reset()

    def reset(self, *, start=False):
        self.engine.apply_admin(AdminCommand(AdminVerb.RESET_EPISODE))
        self.engine.kickoff()
        self.ticks = 0
        self.events = []
        self.touches = dict.fromkeys(self.plants, 0)
        self.respawn()
        if start:
            self.play()

    def respawn(self):
        model, data = self.scene.model, self.scene.data
        mj.mj_resetData(model, data)
        self.scene.reset()
        pose, last = self.ready
        for name, plant in self.plants.items():
            a = plant.binding.root_qpos_address
            q = data.qpos[a : a + 19]
            q[2], q[7:] = pose[2], pose[7:]
            mj.mju_mulQuat(q[3:7], q[3:7].copy(), pose[3:7])
            self.gaits[name].last[:] = last
        mj.mj_forward(model, data)
        self.tracker.reset()
        self.referee.reset()
        self.contact = set()
        self.fallen = dict.fromkeys(self.plants, 0)
        self.last_velocity = dict.fromkeys(self.plants, ZERO)

    @property
    def phase(self):
        return "paused" if self.engine.paused else self.engine.phase.value

    def play(self):
        if self.engine.paused:
            self.engine.apply_admin(AdminCommand(AdminVerb.PAUSE, {"paused": False}))
        elif not self.engine.set_phase("play"):
            raise ValueError("当前状态不能开球")

    def pause(self):
        if self.phase != "play":
            raise ValueError("比赛未在进行")
        self.engine.apply_admin(AdminCommand(AdminVerb.PAUSE))
        self.last_velocity = dict.fromkeys(self.plants, ZERO)

    def kickoff(self):
        if not self.engine.restart():
            raise ValueError("终场后请开新局")
        self.respawn()
        self.engine.set_phase("play")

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
        """One control frame. Missing actions always mean zero. Joint actions are offline only."""
        if self.phase != "play":
            return None
        commands = commands or {}
        joint_targets = joint_targets or {}
        if (commands.keys() | joint_targets.keys()) - self.plants.keys():
            raise KeyError("unknown seat")
        self.last_velocity = {k: velocity(commands[k]) if k in commands else ZERO for k in self.plants}
        for i, (seat, plant) in enumerate(self.plants.items()):
            if seat in joint_targets:
                output = joint_targets[seat]
            else:
                output = self.gaits[seat].target(plant.read_proprio(), self.last_velocity[seat])
            self.scene.targets[i] = output.q_des
        self.scene.integrate(self._contact)
        self.ticks += 1
        call = self.referee.update(
            self.scene.ball_position(), self.ticks * DT, last_touch=self.tracker.last
        )
        if call:
            self.events.append(
                dict(**call.to_payload(), last_touch=self.tracker.last, touches=self.touches.copy())
            )
            for command in call.commands():
                self.engine.apply_admin(command)
            # Leave the crossing state intact for the caller's reward and replay.
            self.engine.set_phase("play")
        self.engine.tick(self.ticks * DT - self.engine.clock_s)
        if self.engine.phase is MatchPhase.FINISHED:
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
            home = self.rules.spawns()[k]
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
            "score": self.engine.score,
            "elapsed": self.engine.clock_s,
            "generation": self.engine.generation,
            "event": {k: last[k] for k in ("kind", "team", "sim_time_s")} if last else None,
        }
