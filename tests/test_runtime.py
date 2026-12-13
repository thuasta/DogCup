import asyncio
import time
from contextlib import suppress

import numpy as np
import pytest

from dogcup.GameController import Rules
from dogcup.runtime.room import Room
from dogcup.runtime.seats import Peer
from dogcup.runtime.server import run
from dogcup.sdk import Pilot
from dogcup.sdk.protocol import ZERO


def test_claim_stop_expiry_and_generation():
    r = Room(fill=False)
    p = Peer()
    r.claim(p, "blue_1", "sdk")
    with pytest.raises(ValueError):
        r.claim(Peer(), "blue_1", "human")
    with pytest.raises(ValueError):
        r.handle(p, {"op": "play"})
    host = Peer(host=True)
    r.handle(host, {"op": "play"})
    req = {"op": "move", "revision": r.revision, "lease": p.lease, "v": [0.4, 0, 0]}
    r.handle(p, req)
    r.tick()
    assert r.match.last_velocity["blue_1"][0] == 0.4
    p.until = time.monotonic() - 1
    r.tick()
    assert r.match.last_velocity["blue_1"] == ZERO
    for v in ([True, 0, 0], [float("nan"), 0, 0], [4, 0, 0]):
        with pytest.raises(ValueError):
            r.handle(p, dict(req, v=v))
    r.handle(p, req)
    r.handle(host, {"op": "pause"})
    r.handle(host, {"op": "play"})
    assert p.command == ZERO
    with pytest.raises(ValueError):
        r.handle(p, req)
    r.release(p)
    assert r.roster()["blue_1"] == "open"


def test_expiry_and_new_room_require_explicit_claim():
    room = Room(fill=False)
    player = Peer()
    room.claim(player, "blue_1", "sdk")
    lease = player.lease
    player.lease_until = time.monotonic() - 1
    assert room.handle(player, {"op": "observe"})["seat"] is None
    assert room.roster()["blue_1"] == "open"
    room.claim(player, "blue_1", "sdk")
    assert player.lease != lease
    room.handle(Peer(host=True), {"op": "new", "rules": {"red": 0}, "fill": False})
    assert player.seat is None and player.lease is None and player.command == ZERO
    assert room.roster() == {"blue_1": "open"}


def test_lease_changes_on_transfer_and_recovery():
    r = Room(fill=False)
    r.match.play()
    p = Peer()
    r.claim(p, "blue_1", "sdk")
    req = {"op": "move", "revision": r.revision, "lease": p.lease, "v": [0.4, 0, 0]}
    r.claim(p, "red_1", "sdk")
    with pytest.raises(ValueError):
        r.handle(p, req)
    req["lease"] = p.lease
    r.handle(p, req)
    m = r.match
    m.fallen["red_1"] = 49
    m.scene.data.qpos[m.plants["red_1"].binding.root_qpos_address] = 9.0
    r.tick()
    assert p.command == ZERO and p.lease != req["lease"]
    with pytest.raises(ValueError):
        r.handle(p, req)


def test_wire():
    async def scenario():
        r = Room(Rules(mode="camera"), fill=False)
        r.match.play()
        ready = asyncio.get_running_loop().create_future()
        task = asyncio.create_task(run(r, ready=ready.set_result))
        try:
            url = await asyncio.wait_for(ready, 3)

            def drive():
                with Pilot(url, "red_1") as p:
                    assert "robots" not in p.observe()
                    assert p.GetImageSample()[1].startswith(b"\xff\xd8")
                    for bad in (True, np.nan, "0.2", 10**400):
                        p.move(np.float32(0.4))
                        assert r.seats.owners[p.seat].command[0] == pytest.approx(0.4)
                        with pytest.raises(ValueError):
                            p.move(bad)
                        assert r.seats.owners[p.seat].command == ZERO
                    for _ in range(12):
                        assert p.Move(0.5, 0.0, 0.0) == 0
                        time.sleep(0.05)
                    assert p.StopMove() == 0
                    assert p.observe()["self"]["position_m"][0] > 0.04

            await asyncio.to_thread(drive)
            await asyncio.sleep(0.08)
            assert r.roster()["red_1"] == "open"
            assert r.match.last_velocity["red_1"] == ZERO
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())
