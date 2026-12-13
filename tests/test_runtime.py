import asyncio
import math
import time
from contextlib import suppress
from dataclasses import replace

import numpy as np
import pytest

from dogcup.GameController import Match, Rules, observe
from dogcup.runtime.room import Room
from dogcup.runtime.seats import Peer
from dogcup.runtime.server import run
from dogcup.sdk import Pilot
from dogcup.sdk.example import Striker
from dogcup.sdk.protocol import ZERO


def test_examples_share_first_decision_then_stagger_by_jersey(monkeypatch):
    room = Room(Rules(blue=5, red=5, mode="partial"))
    calls = {seat: [] for seat in room.roster()}

    def decide(self, view):
        calls[view["seat"]].append(room.match.ticks)
        return ZERO

    monkeypatch.setattr(Striker, "__call__", decide)
    room.match.play()
    for _ in range(11):
        room.tick()
    for number in range(1, 6):
        blue = calls[f"blue_{number}"]
        assert blue == calls[f"red_{number}"]
        assert blue[0] == 0 and len(blue) == 3 and blue[-1] - blue[-2] == 5
    assert len({ticks[1] for ticks in calls.values()}) == 5


def test_preview_matches_rotated_kickoff_without_changing_the_live_game(monkeypatch):
    room = Room(fill=False)
    room.match.play()
    room.tick()
    before = room.packet(Peer())
    spawns = Rules.spawns

    def angled(rules):
        poses = spawns(rules)
        poses["red_1"] = replace(poses["red_1"], yaw=math.pi / 3)
        return poses

    monkeypatch.setattr(Rules, "spawns", angled)
    rules = {"blue": 2, "red": 1}
    preview = room.handle(Peer(host=True), {"op": "preview", "rules": rules})
    kickoff = observe(Match(Rules(**rules)), None)
    assert room.packet(Peer()) == before
    for seat, robot in preview["robots"].items():
        np.testing.assert_array_equal(robot["q"], kickoff["robots"][seat]["q"])
    assert preview["ball"]["q"] == kickoff["ball"]["q"]


def test_claim_stop_expiry_and_generation(monkeypatch):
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
    with monkeypatch.context() as clock:
        now = time.monotonic()
        clock.setattr(time, "monotonic", lambda: now + 0.26)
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


def test_expiry_and_new_room_require_explicit_claim(monkeypatch):
    room = Room(fill=False)
    player = Peer()
    room.claim(player, "blue_1", "sdk")
    lease = player.lease
    with monkeypatch.context() as clock:
        now = time.monotonic()
        clock.setattr(time, "monotonic", lambda: now + 5.1)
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
    m.scene.data.qpos[m.plants["red_1"].binding.root_qpos_address] = 9.0
    for _ in range(50):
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
                    deadline = time.monotonic() + 4
                    while p.view["self"]["position_m"][0] <= 0.08:
                        assert time.monotonic() < deadline
                        assert p.Move(0.5, 0.0, 0.0) == 0
                        time.sleep(0.02)
                    assert p.StopMove() == 0
                    assert p.observe()["self"]["position_m"][0] > 0.04

            await asyncio.to_thread(drive)
            async with asyncio.timeout(2):
                while r.roster()["red_1"] != "open" or r.match.last_velocity["red_1"] != ZERO:
                    await asyncio.sleep(0.005)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())
