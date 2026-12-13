import asyncio
import threading
import time
from contextlib import suppress

import numpy as np
import pytest

from dogcup.GameController import Rules
from dogcup.robot import JointTarget
from dogcup.robot.go2 import DEFAULT
from dogcup.runtime.room import Room
from dogcup.runtime.seats import Peer
from dogcup.runtime.server import run
from dogcup.sdk import Pilot
from dogcup.sdk.gait import gait_state, run_gait
from dogcup.sdk.protocol import ZERO, StaleGaitFrame


def request(room, peer):
    return {
        "op": "joints",
        "q_des": DEFAULT.tolist(),
        "tick": room.match.ticks,
        "revision": room.revision,
        "lease": peer.lease,
    }


def test_joints_are_opt_in_and_seat_scoped():
    room, peer = Room(fill=False), Peer()
    room.match.play()
    room.claim(peer, "red_1", "sdk")
    assert "client_gait" not in room.packet(peer)
    with pytest.raises(ValueError):
        room.handle(peer, request(room, peer))
    room = Room(Rules(mode="partial"), fill=False, allow_client_gaits=True)
    room.match.play()
    room.claim(peer := Peer(), "red_1", "human")
    with pytest.raises(ValueError):
        room.handle(peer, request(room, peer))
    room.claim(peer, "red_1", "sdk")
    req = request(room, peer)
    state = gait_state(room.packet(peer))
    assert not hasattr(state, "world_pose") and not hasattr(state, "base_yaw")
    np.testing.assert_array_equal(state.dof_pos, room.match.plants["red_1"].read_proprio().dof_pos)
    for bad in (
        {"seat": "blue_1"},
        {"tick": 1},
        {"lease": "old"},
        {"revision": 0},
        {"q_des": [0] * 11},
        {"q_des": [True] * 12},
        {"q_des": [float("nan")] * 12},
    ):
        room.handle(peer, req)
        with pytest.raises(ValueError):
            room.handle(peer, {**req, **bad})
        assert peer.command == ZERO
    room.handle(peer, req)
    room.claim(peer, "blue_1", "sdk")
    with pytest.raises(ValueError):
        room.handle(peer, req)


def test_targets_are_bounded_and_cancelled(monkeypatch):
    room = Room(fill=False, allow_client_gaits=True)
    peer, host = Peer(), Peer(host=True)
    room.match.play()
    room.claim(peer, "blue_1", "sdk")
    req = request(room, peer)
    reply = room.handle(peer, dict(req, q_des=[12.0] * 12))
    assert reply["joints_clipped"]
    np.testing.assert_array_equal(peer.command.q_des, room.joint_limits[1])
    assert not room.handle(peer, req)["joints_clipped"]
    room.tick()
    np.testing.assert_array_equal(room.match.scene.targets[0], DEFAULT)
    with monkeypatch.context() as clock:
        now = time.monotonic()
        clock.setattr(time, "monotonic", lambda: now + 0.11)
        room.tick()
    assert peer.command == ZERO
    assert not np.array_equal(room.match.scene.targets[0], DEFAULT)
    for _ in range(3):
        room.tick()
    with pytest.raises(ValueError):
        room.handle(peer, req)
    fresh = request(room, peer)
    room.handle(peer, fresh)
    room.handle(peer, {"op": "stop"})
    assert peer.command == ZERO
    with pytest.raises(StaleGaitFrame):
        room.handle(peer, fresh)
    room.tick()
    fresh = request(room, peer)
    room.handle(peer, fresh)
    room.handle(host, {"op": "pause"})
    assert peer.command == ZERO
    room.handle(host, {"op": "play"})
    with pytest.raises(ValueError):
        room.handle(peer, fresh)
    room.handle(peer, request(room, peer))
    room.release(peer)
    assert peer.command == ZERO


def test_joint_expiry_counts_from_observation_and_old_frames_cannot_replace_new():
    room = Room(fill=False, allow_client_gaits=True)
    peer = Peer()
    room.match.play()
    room.claim(peer, "blue_1", "sdk")
    old = request(room, peer)
    for _ in range(4):
        room.tick()
    room.handle(peer, old)
    room.tick()
    assert room.match._joint_control == {"blue_1"}
    room.tick()
    assert not room.match._joint_control
    old = request(room, peer)
    room.tick()
    room.handle(peer, request(room, peer))
    latest = peer.command
    with pytest.raises(StaleGaitFrame):
        room.handle(peer, old)
    assert peer.command is latest
    room.handle(peer, {"op": "stop"})
    room.tick()
    with pytest.raises(StaleGaitFrame):
        room.handle(peer, old)
    assert peer.command == ZERO


def test_gait_shutdown_preserves_inference_error():
    class BrokenConnection:
        def observe(self):
            return {
                "phase": "play",
                "tick": 1,
                "revision": 1,
                "lease": "a",
                "client_gait": {"period_s": 0.02},
            }

        def stop(self):
            raise ConnectionError

    class BrokenGait:
        def reset(self):
            raise TimeoutError("initialization timed out")

    with pytest.raises(TimeoutError, match="initialization timed out"):
        run_gait(BrokenConnection(), BrokenGait(), lambda _: ZERO)


def test_client_gait_wire_and_restart():
    release = threading.Event()

    class Hold:
        def __init__(self):
            self.runs = []

        def reset(self):
            self.runs.append([])

        def step(self, state, command):
            self.runs[-1].append(state.sim_time)
            if len(self.runs) == 1:
                assert release.wait(timeout=3)
            return JointTarget(DEFAULT)

    async def scenario():
        room = Room(Rules(mode="camera", seconds=1), fill=False, allow_client_gaits=True)
        host = Peer(host=True)
        ready = asyncio.get_running_loop().create_future()
        task = asyncio.create_task(run(room, ready=ready.set_result))
        gait = Hold()
        try:
            url = await asyncio.wait_for(ready, 3)

            def drive():
                with Pilot(url, "blue_1") as client:

                    def command(view):
                        assert "ball" not in view and "robots" not in view
                        return ZERO

                    return run_gait(client, gait, command)

            runner = asyncio.create_task(asyncio.to_thread(drive))
            room.handle(host, {"op": "play"})
            async with asyncio.timeout(3):
                while not gait.runs or not gait.runs[0]:
                    if runner.done():
                        runner.result()
                    await asyncio.sleep(0.005)
                while room.match.state.clock_s - gait.runs[0][0] < 0.12:
                    await asyncio.sleep(0.005)
                release.set()
                while not room.match._joint_control:
                    if runner.done():
                        runner.result()
                    await asyncio.sleep(0.005)
                room.handle(host, {"op": "kickoff"})
            result = await asyncio.wait_for(runner, 5)
            assert result["phase"] == "finished" and len(gait.runs) >= 3
            assert all(times == sorted(set(times)) for times in gait.runs)
        finally:
            release.set()
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())
