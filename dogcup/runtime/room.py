"""One local match; both input types use the same lease and command gates."""

import secrets
import time

import numpy as np

from dogcup.GameController import Match, Rules, observe
from dogcup.protocol import (
    COMMAND_TTL_S,
    JOINT_TTL_S,
    PROTOCOL_VERSION,
    Observation,
    RoomPacket,
    StaleGaitFrame,
)
from dogcup.robot import JointTarget
from dogcup.robot.go2 import DT, JOINTS, velocity
from dogcup.sdk.example import Striker
from dogcup.simulation.scene import kickoff_pose

from .frames import CameraError, Cameras
from .seats import Peer, Seats

BOT_PERIOD = 5


class Room:
    bots: dict[str, Striker]

    def __init__(self, rules=None, *, fill=True, gait=None, allow_client_gaits=False):
        self.key = secrets.token_urlsafe(18)
        self.allow_client_gaits = allow_client_gaits
        self.cameras = Cameras()
        self.seats = Seats(())
        self.gait = {"gait": gait} if gait else {}
        self.revision = 0
        self.load(Match(rules, **self.gait), fill)

    def load(self, match: Match, fill: bool):
        for peer in self.seats.owners.values():
            if peer:
                self.release(peer)
        self.match = match
        if self.allow_client_gaits:
            # All seats use the same Go2. Read limits by name in policy order, not XML order.
            self.joint_limits = np.array([match.scene.model.joint(k).range for k in JOINTS]).T
        self.seats = Seats(match.plants)
        self.fill = fill
        # Stagger partial-view raycasts, keeping matching jerseys in sync on both teams.
        self.bot_phase = {
            k: (int(k.split("_")[1]) - 1) % BOT_PERIOD if match.rules.mode == "partial" else 0
            for k in match.plants
        }
        self.invalidate(bot_seats=match.plants if fill else ())

    def invalidate(self, *, bot_seats=None):
        self.revision += 1
        for peer in self.seats.owners.values():
            if peer:
                peer.stop(0)
        self.bots = {k: Striker() for k in (self.bots if bot_seats is None else bot_seats)}
        self.bot_actions = {}
        self.cameras.clear()

    def roster(self):
        return {
            seat: peer.kind if peer else ("example" if seat in self.bots else "open")
            for seat, peer in self.seats.owners.items()
        }

    def release(self, peer):
        if peer.seat:
            self.cameras.clear(peer.seat)
            self.seats.release(peer)

    def claim(self, peer, seat, kind):
        previous = peer.seat
        self.seats.claim(peer, seat, kind)
        if previous:
            self.cameras.clear(previous)
        # A disconnected human or external pilot must not be replaced by a moving bot.
        self.bots.pop(seat, None)
        self.bot_actions.pop(seat, None)
        self.cameras.clear(seat)

    def tick(self):
        if self.cameras.error:
            raise CameraError(f"前视相机渲染失败：{self.cameras.error}") from self.cameras.error
        m = self.match
        actions, joints = self.seats.commands(m.ticks)
        if m.phase != "play":
            return
        for k, bot in self.bots.items():
            if m.rules.mode == "camera":
                frame = self.cameras.request(m, k)
                if frame and m.ticks - frame.tick < 20:
                    if self.bot_actions.get(k, (None,))[0] != frame.tick:
                        view = observe(m, k, image=False)
                        view["camera"] = self.cameras.lens.copy()
                        view["jpeg"] = frame.jpeg
                        self.bot_actions[k] = frame.tick, bot(view)
                    actions[k] = self.bot_actions[k][1]
            else:
                if k not in self.bot_actions or m.ticks % BOT_PERIOD == self.bot_phase[k]:
                    self.bot_actions[k] = bot(observe(m, k))
                actions[k] = self.bot_actions[k]
        call = m.step(actions, joint_targets=joints)
        if call:
            m.resume_after(call)
            self.invalidate()
        elif m.phase == "finished":
            self.invalidate()
        else:
            for seat in m.recover():
                if source := self.seats.owners[seat]:
                    source.renew()
                if seat in self.bots:
                    self.bots[seat] = Striker()
                self.bot_actions.pop(seat, None)
                self.cameras.clear(seat)

    def packet(self, peer: Peer, *, want_image=False) -> RoomPacket:
        m = self.match
        view: Observation
        if peer.seat or m.rules.mode == "full":
            view = observe(m, peer.seat, image=False)
        else:
            view = {**m.status(), "seat": None, "mode": m.rules.mode}
        packet: RoomPacket = {
            **view,
            "protocol_version": PROTOCOL_VERSION,
            "tick": m.ticks,
            "rules": m.rules.public(),
            "roster": self.roster(),
            "fill": self.fill,
            "revision": self.revision,
            "lease": peer.lease,
            "host": peer.host,
        }
        if not peer.seat:
            return packet
        packet["camera"] = self.cameras.lens.copy()
        if self.allow_client_gaits and peer.kind == "sdk":
            state = m.plants[peer.seat].read_proprio()
            packet["client_gait"] = {
                "period_s": DT,
                "base_ang_vel": state.base_ang_vel.tolist(),
                "projected_gravity": state.projected_gravity.tolist(),
            }
        if m.rules.mode == "camera" or want_image:
            frame = self.cameras.request(m, peer.seat)
            if frame:
                packet["jpeg"] = frame.jpeg
                packet["image_tick"] = frame.tick
                packet["image_age_s"] = (m.ticks - frame.tick) * DT
                packet["image_render_s"] = frame.render_s
        return packet

    def handle(self, peer, req):
        if not isinstance(req, dict):
            raise TypeError("需要 JSON 对象")
        op = req.get("op")
        self.seats.heartbeat(peer)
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
            peer.stop(self.match.ticks + 1)
        elif op in ("move", "joints"):
            if (
                not peer.seat
                or req.get("seat", peer.seat) != peer.seat
                or req.get("lease") != peer.lease
                or req.get("revision") != self.revision
                or self.match.phase != "play"
            ):
                peer.stop()
                raise ValueError("席位或局次失效，或比赛已暂停")
            if op == "joints":
                if not self.allow_client_gaits or peer.kind != "sdk":
                    peer.stop()
                    raise ValueError("本场未开放 SDK 步态控制")
                tick = req.get("tick")
                if type(tick) is not int or not 0 <= tick <= self.match.ticks:
                    peer.stop()
                    raise ValueError("无效的步态观测帧")
                if tick < peer.joint_tick or (self.match.ticks - tick) * DT >= JOINT_TTL_S:
                    raise StaleGaitFrame("步态观测已失效")
                peer.stop()
                q = req.get("q_des")
                if not isinstance(q, list) or not all(type(x) in (int, float) for x in q):
                    raise ValueError("关节目标必须是数字数组")
                target = JointTarget(np.asarray(q, dtype=np.float64))
                limited = np.clip(target.q_des, *self.joint_limits)
                peer.command = JointTarget(limited)
                peer.joint_tick = tick
                peer.until = time.monotonic() + JOINT_TTL_S
                return dict(
                    **self.packet(peer), joints_clipped=not np.array_equal(limited, target.q_des)
                )
            else:
                peer.stop(self.match.ticks + 1)
                peer.command = velocity(req.get("v"))
                peer.until = time.monotonic() + COMMAND_TTL_S
        elif not peer.host:
            raise ValueError("需要主场权限")
        elif op == "preview":
            rules = Rules(**req["rules"])
            pose, _ = self.match.ready
            return {
                "preview": True,
                "robots": {
                    k: {"q": kickoff_pose(spawn, pose).tolist()} for k, spawn in rules.spawns().items()
                },
                "rules": rules.public(),
                "ball": {"q": [0, 0, rules.field.ball_radius, 1, 0, 0, 0]},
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
