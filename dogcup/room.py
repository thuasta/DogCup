"""One local match; both input types use the same lease and command gates."""

import asyncio
import base64
import secrets
import time
from dataclasses import dataclass, field

import mujoco as mj

from ._core.contracts import BackendKind, PilotIdentity, PilotKind
from ._core.robot.authority import SingleSourceAuthority
from .config import Rules
from .match import Match
from .physics import ASSET, DT, ZERO, velocity
from .pilot import Striker
from .vision import camera_id, jpeg, observe, rgb


@dataclass(eq=False)
class Peer:
    host: bool = False
    seat: str | None = None
    lease: str | None = None
    command: tuple = ZERO
    until: float = 0.0
    identity: PilotIdentity = field(
        default_factory=lambda: PilotIdentity(secrets.token_hex(12), PilotKind.HUMAN)
    )

    def on_claimed(self, capabilities):
        self.seat = capabilities.robot_id
        self.renew()

    def renew(self):
        self.lease = secrets.token_hex(12)
        self.stop()

    def stop(self):
        self.command = ZERO
        self.until = 0.0

    def on_released(self, reason):
        self.stop()
        self.seat = None
        self.lease = None


class Room:
    def __init__(self, rules=None, *, fill=True, gait=None):
        self.key = secrets.token_urlsafe(18)
        self.render_slots = asyncio.Semaphore(3)
        self.gait = {"gait": gait} if gait else {}
        self.revision = 0
        self.load(Match(rules, **self.gait), fill)

    def load(self, match, fill):
        for lease in getattr(self, "leases", {}).values():
            if lease.active_identity:
                lease.release(lease.active_identity.pilot_id)
        self.match = match
        self.leases = {
            k: SingleSourceAuthority(
                ASSET.capabilities(backend=BackendKind.MUJOCO, skills={}, robot_id=k),
                lease_timeout_s=5.0,
            )
            for k in match.plants
        }
        self.fill = fill
        self.bots = {k: Striker() for k in self.leases if fill}
        self.invalidate()

    def invalidate(self):
        self.revision += 1
        for lease in self.leases.values():
            if lease.active_source:
                lease.active_source.stop()
        self.bots = {k: Striker() for k in self.bots}
        self.bot_actions = {}
        for seat in list(getattr(self, "frames", {})):
            self.clear_frame(seat)
        self.frames = {}

    def clear_frame(self, seat):
        frame = self.frames.pop(seat, None)
        if frame and frame[2]:
            frame[2].cancel()

    def roster(self):
        return {
            k: ("human" if lease.active_identity.kind == PilotKind.HUMAN else "sdk")
            if lease.active_identity
            else "example"
            if k in self.bots
            else "open"
            for k, lease in self.leases.items()
        }

    def release(self, peer):
        if peer.seat:
            self.leases[peer.seat].release(peer.identity.pilot_id)

    def claim(self, peer, seat, kind):
        if kind not in ("human", "sdk") or seat not in self.leases:
            raise ValueError("席位或接入方式无效")
        lease = self.leases[seat]
        lease.expire_if_stale()
        if lease.active_source and lease.active_source is not peer:
            raise ValueError("席位已被占用")
        self.release(peer)
        peer.identity = PilotIdentity(
            peer.identity.pilot_id, PilotKind.HUMAN if kind == "human" else PilotKind.SCRIPTED
        )
        lease.claim(peer)
        # A disconnected human or external pilot must not be replaced by a moving bot.
        self.bots.pop(seat, None)
        self.bot_actions.pop(seat, None)
        self.clear_frame(seat)

    def tick(self):
        now = time.monotonic()
        actions = {}
        for name, lease in self.leases.items():
            lease.expire_if_stale()
            peer = lease.active_source
            if peer and now < peer.until:
                actions[name] = peer.command
        m = self.match
        if m.phase != "play":
            return
        for k, bot in self.bots.items():
            if m.rules.mode == "camera":
                self.request_frame(k)
                frame = self.frames.get(k)
                if frame and frame[1] and m.ticks - frame[0] < 20:
                    view = observe(m, k, image=False)
                    view["jpeg"] = frame[1]
                    if self.bot_actions.get(k, (None,))[0] != frame[0]:
                        self.bot_actions[k] = frame[0], bot(view)
                    actions[k] = self.bot_actions[k][1]
            else:
                if m.ticks % 5 == 0 or k not in self.bot_actions:
                    self.bot_actions[k] = bot(observe(m, k))
                actions[k] = self.bot_actions[k]
        call = m.step(actions)
        if call:
            m.resume_after(call)
            self.invalidate()
        elif m.phase == "finished":
            self.invalidate()
        else:
            for seat in m.recover():
                if source := self.leases[seat].active_source:
                    source.renew()
                if seat in self.bots:
                    self.bots[seat] = Striker()
                self.bot_actions.pop(seat, None)
                self.clear_frame(seat)

    def request_frame(self, seat):
        m = self.match
        tick, last, pending = self.frames.get(seat, (-100, None, None))
        if pending or (last and m.ticks - tick < 5):
            return
        model = m.scene.model
        cam = camera_id(m, seat)
        frames = self.frames

        def render(qpos):
            data = mj.MjData(model)
            data.qpos[:] = qpos
            mj.mj_forward(model, data)
            return base64.b64encode(jpeg(rgb(model, data, cam, m.rules.field))).decode("ascii")

        async def publish():
            try:
                async with self.render_slots:
                    # Sample only after a worker is available; don't queue stale poses.
                    stamp = m.ticks
                    encoded = await asyncio.to_thread(render, m.scene.data.qpos.copy())
            except Exception:
                frames.pop(seat, None)
                raise
            frames[seat] = stamp, encoded, None

        frames[seat] = tick, last, asyncio.create_task(publish())

    def packet(self, peer, *, want_image=False):
        m = self.match
        if peer.seat or m.rules.mode == "full":
            view = observe(m, peer.seat, image=False)
            if peer.seat and (m.rules.mode == "camera" or want_image):
                self.request_frame(peer.seat)
                tick, encoded, _ = self.frames[peer.seat]
                if encoded:
                    view.update(jpeg=encoded, image_tick=tick, image_age_s=(m.ticks - tick) * DT)
        else:
            view = dict(**m.status(), seat=None, mode=m.rules.mode)
        return dict(
            **view,
            tick=m.ticks,
            rules=m.rules.public(),
            roster=self.roster(),
            fill=self.fill,
            revision=self.revision,
            lease=peer.lease,
            host=peer.host,
        )

    def handle(self, peer, req):
        if not isinstance(req, dict):
            raise TypeError("需要 JSON 对象")
        op = req.get("op")
        if peer.seat:
            lease = self.leases[peer.seat]
            if not lease.expire_if_stale():
                lease.heartbeat()
        if op == "hello":
            key = req.get("key", "")
            peer.host = isinstance(key, str) and key.isascii() and secrets.compare_digest(self.key, key)
        elif op == "claim":
            self.claim(peer, req.get("seat"), req.get("kind"))
        elif op == "leave":
            self.release(peer)
        elif op == "observe":
            pass
        elif op == "stop":
            peer.stop()
        elif op == "move":
            peer.stop()
            if (
                not peer.seat
                or req.get("lease") != peer.lease
                or req.get("revision") != self.revision
                or self.match.phase != "play"
            ):
                raise ValueError("席位或局次失效，或比赛已暂停")
            peer.command = velocity(req.get("v"))
            peer.until = time.monotonic() + 0.25
        elif not peer.host:
            raise ValueError("需要主场权限")
        elif op == "preview":
            rules = Rules(**req["rules"])
            pose, _ = self.match.ready
            robots = {}
            for k, spawn in rules.spawns().items():
                q = pose.copy()
                q[:2] = spawn.x, spawn.y
                if spawn.yaw:
                    mj.mju_mulQuat(q[3:7], [0, 0, 0, 1], pose[3:7])
                robots[k] = {"q": q.tolist()}
            return {
                "preview": True,
                "robots": robots,
                "rules": rules.public(),
                "ball": {"q": [0, 0, 0.11, 1, 0, 0, 0]},
            }
        elif op == "new":
            rules = Rules(**req["rules"])
            if type(req["fill"]) is not bool:
                raise ValueError("无效的补位选项")
            seat = req.get("seat")
            if seat is not None and seat not in rules.spawns():
                raise ValueError("席位不在新阵容中")
            self.load(Match(rules, **self.gait), req["fill"])
            if seat:
                self.claim(peer, seat, "human")
            if req.get("play"):
                self.match.play()
        elif op in ("play", "pause", "kickoff", "reset"):
            getattr(self.match, op)()
            self.invalidate()
        else:
            raise ValueError("未知操作")
        return self.packet(peer, want_image=req.get("image") is True)
