import asyncio
import time
from contextlib import suppress

import numpy as np
import pytest

from dogcup.config import Rules
from dogcup.match import Match
from dogcup.physics import ASSETS, PROFILE, ZERO
from dogcup.room import Peer, Room
from dogcup.sdk import Pilot
from dogcup.server import run
from dogcup.vision import front, observe


def test_layout_and_model():
    PROFILE.manifest(ASSETS).validate(ASSETS, require_ready=True, verify_hashes=True)
    for n in range(1, 12):
        poses = list(Rules(blue=n, red=0).spawns().values())
        for i, p in enumerate(poses):
            assert all(np.hypot(p.x - q.x, p.y - q.y) >= 0.899 for q in poses[i + 1 :])
    assert len(Rules(3, 2.8, 3, 0).spawns()) == 3
    for kwargs in (
        {"blue": 0, "red": 0},
        {"mode": "bad"},
        {"width": float("nan")},
        {"length": 3, "width": 2, "blue": 5},
    ):
        with pytest.raises(ValueError):
            Rules(**kwargs)
    m = Match(Rules(12, 8, 3, 2))
    assert m.scene.model.nu == 60
    assert m.scene.model.nq == 102
    assert m.scene.model.ncam == 5
    assert m.plants["blue_1"].binding.actuator_ids == (3, 4, 5, 0, 1, 2, 9, 10, 11, 6, 7, 8)
    assert m.plants["red_2"].read_proprio().world_pose.x == pytest.approx(
        m.plants["red_2"].body_position()[0]
    )


def test_contact_and_repeatable_reset():
    m = Match(Rules(red=0))

    def run_push():
        m.reset(start=True)
        for _ in range(205):
            m.step({"blue_1": (0.8, 0, 0)})
        assert m.touches["blue_1"] > 0
        assert m.scene.ball_position()[0] > 0.2
        return m.scene.data.qpos.copy()

    np.testing.assert_allclose(run_push(), run_push(), atol=1e-8)


def test_decisions_and_clock():
    m = Match(Rules(7, 4, seconds=1))
    m.play()
    m.scene.place_ball((3.63, 0, 0.11))
    call = m.step()
    assert call.kind == "goal" and m.engine.score == (1, 0)
    m.resume_after(call)
    assert m.scene.ball_position()[0] == 0
    m.scene.place_ball((0, 2.2, 0.11))
    call = m.step()
    assert call.kind == "out" and call.restart == "throw_in"
    m.resume_after(call)
    m.pause()
    m.step()
    assert m.ticks == 2
    m.kickoff()
    for _ in range(49):
        m.step()
    assert m.phase == "finished" and m.ticks == 50 and m.engine.score == (1, 0)
    m.reset()
    assert m.phase == "set" and m.ticks == 0 and m.engine.score == (0, 0)


def test_visibility():
    for mode in ("full", "partial", "camera"):
        m = Match(Rules(mode=mode))
        v = observe(m, "blue_1")
        assert front(m, "blue_1").std() > 20
        if mode == "camera":
            assert "jpeg" in v and "ball" not in v and "robots" not in v
            with pytest.raises(ValueError):
                observe(m, None)
            continue
        assert v["ball"] and "red_1" in v["robots"]
        m.scene.place_ball((-3.0, 0, 0.11))
        assert bool(observe(m, "blue_1")["ball"]) == (mode == "full")
        m.scene.place_ball((3.0, 0, 0.3))
        assert bool(observe(m, "blue_1")["ball"]) == (mode == "full")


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
