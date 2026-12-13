import asyncio
import sys
from contextlib import asynccontextmanager, suppress

import numpy as np
import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from dogcup import __main__ as cli
from dogcup.GameController import Match, Rules
from dogcup.runtime import frames, three
from dogcup.runtime.room import Room
from dogcup.runtime.server import run
from dogcup.sdk import Pilot
from dogcup.simulation import camera


def test_camera_failure_after_start_is_not_a_usage_error(monkeypatch, capsys):
    async def fail(room, *_args, **_kwargs):
        async def render(*_):
            raise RuntimeError("renderer disconnected")

        room.cameras.capture = render
        room.cameras.request(room.match, "blue_1")
        await room.cameras.drain()
        room.tick()

    monkeypatch.setattr(cli, "run", fail)
    monkeypatch.setattr(sys, "argv", ["dogcup", "--mode", "camera"])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert exit_info.value.code == 1
    err = capsys.readouterr().err
    assert "renderer disconnected" in err and "usage:" not in err


def test_camera_startup_blocks_early_seats_and_only_auto_can_fall_back(monkeypatch):
    @asynccontextmanager
    async def unavailable(address, match, lens):
        with pytest.raises(InvalidStatus) as error:
            async with connect(address.replace("http:", "ws:") + "ws", proxy=None):
                pytest.fail("Joined before the front camera was ready")
        assert error.value.response.status_code == 503
        raise ValueError("missing browser")
        yield

    async def scenario():
        room = Room(Rules(mode="camera"), fill=False)
        monkeypatch.setattr(three, "offscreen", unavailable)
        with pytest.raises(ValueError, match="missing browser"):
            await run(room, camera_renderer="three", camera_scale=2)
        ready = asyncio.get_running_loop().create_future()
        server = asyncio.create_task(
            run(room, camera_renderer="auto", camera_scale=2, ready=ready.set_result)
        )
        try:
            url = await asyncio.wait_for(ready, 4)

            def check():
                with Pilot(url, "blue_1") as pilot:
                    assert pilot.get_image().startswith(b"\xff\xd8")
                    assert pilot.view["camera"]["renderer"] == "ray"
                    assert pilot.view["camera"]["width"] == 320

            await asyncio.to_thread(check)
        finally:
            server.cancel()
            with suppress(asyncio.CancelledError):
                await server

    asyncio.run(scenario())


def test_optimized_camera_matches_full_raycasts(monkeypatch):
    m = Match(Rules(mode="camera"))
    m.play()
    for i in range(3):
        for _ in range(15):
            m.step({"blue_1": (0.5, 0.1, 0.5)})
        if i == 2:
            m.scene.place_ball((-1.32, 0.2, 0.11))
        optimized = camera.front(m, "blue_1")
        with monkeypatch.context() as patch:
            patch.setattr(camera, "_object_pixels", lambda *_: np.arange(len(camera.RAYS)))
            reference = camera.front(m, "blue_1")
        np.testing.assert_array_equal(optimized, reference)


def test_object_at_the_eye_plane_keeps_full_raycasts():
    m = Match(Rules(red=0, mode="camera"))
    scene = m.scene
    cam = camera.camera_id(m, "blue_1")
    assert len(camera._object_pixels(scene.model, scene.data, cam)) < len(camera.RAYS)
    scene.place_ball(tuple(scene.data.cam_xpos[cam]))
    assert len(camera._object_pixels(scene.model, scene.data, cam)) == len(camera.RAYS)


def test_frame_coalescing_and_reset(monkeypatch):
    async def scenario():
        m = Match(Rules(red=0, mode="camera"))
        m.play()
        cameras = frames.Cameras()
        seat = "blue_1"
        gate = asyncio.Event()

        async def render(*_):
            await gate.wait()
            return "test"

        monkeypatch.setattr(asyncio, "to_thread", render)
        assert cameras.request(m, seat) is None
        old = cameras.pending[seat]
        await asyncio.sleep(0)
        cameras.request(m, seat)
        assert cameras.pending[seat] is old
        cameras.clear(seat)
        gate.set()
        await old
        assert not cameras.latest
        cameras.request(m, seat)
        await cameras.pending[seat]
        assert cameras.request(m, seat).tick == 0
        assert not cameras.pending
        m.step()
        cameras.request(m, seat)
        await cameras.pending[seat]
        assert cameras.latest[seat].tick == 1

    asyncio.run(scenario())
