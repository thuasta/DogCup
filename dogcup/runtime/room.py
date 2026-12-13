"""One local match; both input types use the same lease and command gates."""

import secrets
import time

import mujoco as mj

from dogcup.engine import Match, Rules, observe
from dogcup.players import Striker
from dogcup.robot.go2 import DT, velocity
from dogcup.sdk.protocol import COMMAND_TTL_S

from .frames import Cameras
from .seats import Seats


class Room:
    def __init__(self, rules=None, *, fill=True, gait=None):
        self.key = secrets.token_urlsafe(18)
        self.cameras = Cameras()
        self.seats = Seats(())
        self.gait = {"gait": gait} if gait else {}
        self.revision = 0
        self.load(Match(rules, **self.gait), fill)

    def load(self, match, fill):
        for peer in self.seats.owners.values():
            if peer:
                self.release(peer)
        self.match = match
        self.seats = Seats(match.plants)
        self.fill = fill
        self.bots = dict.fromkeys(match.plants) if fill else {}
        self.invalidate()

    def invalidate(self):
        self.revision += 1
        for peer in self.seats.owners.values():
            if peer:
                peer.stop()
        self.bots = {k: Striker() for k in self.bots}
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
        actions = self.seats.commands()
        m = self.match
        if m.phase != "play":
            return
        for k, bot in self.bots.items():
            if m.rules.mode == "camera":
                frame = self.cameras.request(m, k)
                if frame and m.ticks - frame.tick < 20:
                    if self.bot_actions.get(k, (None,))[0] != frame.tick:
                        view = observe(m, k, image=False)
                        view["jpeg"] = frame.jpeg
                        self.bot_actions[k] = frame.tick, bot(view)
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
                if source := self.seats.owners[seat]:
                    source.renew()
                if seat in self.bots:
                    self.bots[seat] = Striker()
                self.bot_actions.pop(seat, None)
                self.cameras.clear(seat)

    def packet(self, peer, *, want_image=False):
        m = self.match
        if peer.seat or m.rules.mode == "full":
            view = observe(m, peer.seat, image=False)
            if peer.seat and (m.rules.mode == "camera" or want_image):
                frame = self.cameras.request(m, peer.seat)
                if frame:
                    view.update(
                        jpeg=frame.jpeg,
                        image_tick=frame.tick,
                        image_age_s=(m.ticks - frame.tick) * DT,
                        image_render_s=frame.render_s,
                    )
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
            peer.until = time.monotonic() + COMMAND_TTL_S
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
