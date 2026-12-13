import asyncio

import numpy as np

from dogcup.engine import Match, Rules
from dogcup.runtime import frames
from dogcup.simulation import camera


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
