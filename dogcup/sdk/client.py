"""Synchronous Python pilot. No renderer, MuJoCo, ROS or vendor runtime imported here."""

import base64
import json
import math
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Iterable
from contextlib import ExitStack
from itertools import islice
from numbers import Real
from typing import Generic, TypeVar
from urllib.parse import urlsplit

from websockets.sync.client import connect

from dogcup.protocol import PROTOCOL_VERSION, PlayerPacket, RoomPacket, StaleGaitFrame

Packet = TypeVar("Packet", bound=PlayerPacket)


def _component(value):
    # Send invalid input as null so both hosts reject it and cancel the last move.
    if isinstance(value, bool) or not isinstance(value, Real):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


class Player(ABC, Generic[Packet]):
    """Seat-only API shared by network pilots and local lockstep trials."""

    seat: str

    @abstractmethod
    def _call(self, op, **params) -> Packet:
        """Return a filtered seat packet."""

    def observe(self) -> Packet:
        return self._call("observe")

    def move(self, vx, vy=0.0, vyaw=0.0) -> Packet:
        return self._call("move", v=[_component(x) for x in (vx, vy, vyaw)])

    def stop(self) -> Packet:
        return self._call("stop")

    def get_image(self, timeout=2.0, *, max_age_s=0.5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            packet = self._call("observe", image=True)
            if packet.get("jpeg") and packet["image_age_s"] <= max_age_s:
                return base64.b64decode(packet["jpeg"])
            time.sleep(0.01)
        raise TimeoutError("No fresh front frame")

    # Success means accepted by the simulator, not physically settled.
    def Move(self, vx, vy, vyaw):
        self.move(vx, vy, vyaw)
        return 0

    def StopMove(self):
        self.stop()
        return 0

    def GetImageSample(self):
        return 0, self.get_image()


class Pilot(Player[RoomPacket]):
    view: RoomPacket

    def __init__(self, url, seat):
        addr = urlsplit(url)
        scheme = "wss" if addr.scheme in ("wss", "https") else "ws"
        self._resources = ExitStack()
        self.ws = self._resources.enter_context(
            connect(f"{scheme}://{addr.netloc}/ws", proxy=None, open_timeout=3, close_timeout=1)
        )
        self.lock = threading.Lock()
        self.seat = seat
        try:
            self._call("claim", seat=seat, kind="sdk")
        except Exception:
            self.close()
            raise

    def joints(self, q_des: Iterable[float], *, view: RoomPacket) -> RoomPacket:
        """Send joint angles tied to the exact seat observation used for inference."""
        try:
            angles = [_component(x) for x in islice(q_des, 13)]
        except TypeError:
            angles = None
        return self._call(
            "joints",
            q_des=angles,
            seat=view["seat"],
            tick=view["tick"],
            revision=view["revision"],
            lease=view["lease"],
        )

    def _call(self, op, **params) -> RoomPacket:
        with self.lock:
            if op == "move":
                params.update(revision=self.view["revision"], lease=self.view["lease"])
            self.ws.send(json.dumps(dict(op=op, **params), allow_nan=False))
            try:
                view = json.loads(self.ws.recv(timeout=3))
            except TimeoutError:
                self.close()
                raise
            if "error" in view:
                if view.get("code") == "stale_gait_frame":
                    raise StaleGaitFrame(view["error"])
                raise ValueError(view["error"])
            version = view.setdefault("protocol_version", 1)
            if type(version) is not int or version != PROTOCOL_VERSION:
                self.close()
                raise RuntimeError(f"Unsupported DogCup protocol version: {version}")
            if view["seat"] != self.seat:
                raise RuntimeError("Seat released. Join the new match explicitly.")
            self.view = view
            return view

    def close(self):
        self._resources.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
