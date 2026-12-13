"""Latest-only asynchronous front cameras, with bounded work across seats."""

import asyncio
import base64
import time
from dataclasses import dataclass

import mujoco as mj

from dogcup.robot.go2 import CAMERA
from dogcup.simulation.camera import camera_id, jpeg, rgb


class CameraError(RuntimeError):
    """The selected renderer failed after the room started accepting players."""


@dataclass(frozen=True)
class Frame:
    tick: int
    jpeg: str
    render_s: float


def _render(model, qpos, cam, field):
    data = mj.MjData(model)
    data.qpos[:] = qpos
    mj.mj_forward(model, data)
    return base64.b64encode(jpeg(rgb(model, data, cam, field))).decode("ascii")


class Cameras:
    def __init__(self):
        self.slots = asyncio.Semaphore(3)
        self.latest = {}
        self.pending = {}
        self.capture = None
        self.lens = CAMERA.copy()
        self.error = None

    async def drain(self):
        await asyncio.gather(*self.pending.values(), return_exceptions=True)

    def clear(self, seat=None):
        # A running native call cannot be cancelled. Keep its slot until it exits,
        # but discard its result after any seat change, reset or new game.
        if seat is None:
            self.latest.clear()
            self.pending.clear()
        else:
            self.latest.pop(seat, None)
            self.pending.pop(seat, None)

    def request(self, match, seat):
        frame = self.latest.get(seat)
        if seat not in self.pending and (frame is None or frame.tick < match.ticks):
            self.pending[seat] = asyncio.create_task(self._publish(match, seat))
        return frame

    async def _publish(self, match, seat):
        job = asyncio.current_task()
        try:
            async with self.slots:
                if self.pending.get(seat) is not job:
                    return
                # Snapshot after acquiring a worker, never at queue entry.
                tick, start = match.ticks, time.monotonic()
                if self.capture:
                    encoded = await self.capture(match, seat)
                else:
                    encoded = await asyncio.to_thread(
                        _render,
                        match.scene.model,
                        match.scene.data.qpos.copy(),
                        camera_id(match, seat),
                        match.rules.field,
                    )
                if self.pending.get(seat) is job:
                    self.latest[seat] = Frame(tick, encoded, time.monotonic() - start)
        except (RuntimeError, OSError, ValueError) as exc:
            if self.pending.get(seat) is job:
                self.error = exc
        finally:
            if self.pending.get(seat) is job:
                del self.pending[seat]
