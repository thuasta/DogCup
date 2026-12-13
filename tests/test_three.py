"""Exercise the optional private renderer through the ordinary SDK wire protocol."""

import asyncio
import io
from contextlib import suppress

import pytest
from PIL import Image

from dogcup.GameController import Rules
from dogcup.runtime.room import Room
from dogcup.runtime.server import run
from dogcup.sdk import Pilot
from dogcup.sdk.example import Striker

pytest.importorskip("playwright.async_api")


def test_offscreen_camera_uses_only_pixels_to_find_the_ball():
    async def scenario():
        room = Room(Rules(mode="camera"), fill=False)
        ready = asyncio.get_running_loop().create_future()
        server = asyncio.create_task(
            run(room, camera_renderer="three", camera_scale=2, ready=ready.set_result)
        )
        try:
            await asyncio.wait([server, ready], return_when=asyncio.FIRST_COMPLETED, timeout=30)
            if server.done() and "Executable doesn't exist" in str(server.exception()):
                pytest.skip("Install Playwright Chromium to run the optional sensor test")
            if server.done():
                server.result()
            url = ready.result()
            room.match.play()

            def inspect():
                with Pilot(url, "blue_1") as pilot:
                    with Image.open(io.BytesIO(pilot.get_image())) as image:
                        assert image.size == (640, 360)
                    view = pilot.view
                    assert view["camera"]["renderer"] == "three"
                    assert "robots" not in view and "ball" not in view
                    return Striker()(view)

            for x, y in ((0, 0), (-1.1, 0.2), (-1.1, -0.2), (-3, 0)):
                room.match.scene.place_ball((x, y, 0.11))
                room.cameras.clear()
                vx, _, turn = await asyncio.to_thread(inspect)
                if x == -3:
                    assert vx == 0 and turn != 0
                elif y == 0:
                    assert vx > 0 and abs(turn) < 0.1
                else:
                    assert vx > 0 and turn * y > 0
        finally:
            if not server.done():
                server.cancel()
                with suppress(asyncio.CancelledError):
                    await server

    asyncio.run(scenario())
