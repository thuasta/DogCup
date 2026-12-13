"""An exclusive player lease outlives individual velocity commands."""

import secrets
import time
from dataclasses import dataclass

from dogcup.robot import JointTarget
from dogcup.robot.go2 import DT
from dogcup.sdk.protocol import JOINT_TTL_S, ZERO


@dataclass(eq=False)
class Peer:
    host: bool = False
    seat: str | None = None
    kind: str | None = None
    lease: str | None = None
    lease_until: float = 0.0
    command: tuple | JointTarget = ZERO
    until: float = 0.0
    joint_tick: int = 0  # Source tick while driving, minimum acceptable tick after a stop.

    def renew(self):
        self.lease = secrets.token_hex(12)
        self.stop(0)

    def stop(self, min_tick=None):
        self.command = ZERO
        self.until = 0.0
        if min_tick is not None:
            self.joint_tick = min_tick


class Seats:
    def __init__(self, names):
        self.owners: dict[str, Peer | None] = dict.fromkeys(names)

    def claim(self, peer, seat, kind):
        if kind not in ("human", "sdk") or seat not in self.owners:
            raise ValueError("席位或接入方式无效")
        owner = self.owners[seat]
        if owner and owner is not peer:
            if time.monotonic() <= owner.lease_until:
                raise ValueError("席位已被占用")
            self.release(owner)
        self.release(peer)
        self.owners[seat] = peer
        peer.seat, peer.kind = seat, kind
        peer.renew()
        self.heartbeat(peer)

    def release(self, peer):
        if peer.seat and self.owners.get(peer.seat) is peer:
            self.owners[peer.seat] = None
            peer.stop()
            peer.seat = peer.kind = peer.lease = None
            peer.lease_until = 0.0

    def heartbeat(self, peer):
        now = time.monotonic()
        if peer.seat and peer.lease_until and now > peer.lease_until:
            self.release(peer)
        if peer.seat:
            peer.lease_until = now + 5.0

    def commands(self, tick):
        now = time.monotonic()
        actions = {}
        joints = {}
        for seat, owner in self.owners.items():
            if owner is None:
                continue
            if now > owner.lease_until:
                self.release(owner)
            elif now >= owner.until:
                owner.stop()
            elif isinstance(owner.command, JointTarget):
                if (tick - owner.joint_tick) * DT >= JOINT_TTL_S:
                    owner.stop()
                else:
                    joints[seat] = owner.command
            else:
                actions[seat] = owner.command
        return actions, joints
