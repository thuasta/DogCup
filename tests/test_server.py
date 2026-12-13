"""Server HTTP security, WebSocket protocol errors, host ops, fill bots, and recovery."""

import asyncio
import json
from contextlib import suppress
from http import HTTPStatus
from types import SimpleNamespace

import pytest
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosedError

from dogcup.GameController import Match, Rules
from dogcup.runtime.room import Room
from dogcup.runtime.seats import Peer
from dogcup.runtime.server import http, run


class FakeConnection:
    def __init__(self, port=8799):
        self.local_address = ("127.0.0.1", port)

    def respond(self, status, body):
        return SimpleNamespace(status_code=status, body=body)


def make_request(path, *, host="127.0.0.1:8799", origin=None):
    headers = {}
    if host is not None:
        headers["Host"] = host
    if origin is not None:
        headers["Origin"] = origin
    return SimpleNamespace(path=path, headers=headers)


def test_http_security_guards_and_static_serving():
    conn = FakeConnection(8799)

    # Non-local Host is rejected.
    res = http(conn, make_request("/", host="evil.example:8799"), accepting=True)
    assert res.status_code == HTTPStatus.FORBIDDEN

    # Foreign Origin on /ws is rejected.
    res = http(conn, make_request("/ws", origin="http://evil.example"), accepting=True)
    assert res.status_code == HTTPStatus.FORBIDDEN

    # Warmup blocks /ws with 503.
    res = http(conn, make_request("/ws", origin="http://127.0.0.1:8799"), accepting=False)
    assert res.status_code == HTTPStatus.SERVICE_UNAVAILABLE

    # Local Origin or omitted Origin (Python SDK) passes upgrade handshake.
    assert http(conn, make_request("/ws", origin="http://localhost:8799"), accepting=True) is None
    assert http(conn, make_request("/ws", origin=None), accepting=True) is None

    # Path traversal is blocked with 404.
    for path in ("/../__init__.py", "/../../pyproject.toml", "/does-not-exist.js"):
        res = http(conn, make_request(path), accepting=True)
        assert res.status_code == HTTPStatus.NOT_FOUND

    # Root serves index.html with security headers.
    index = http(conn, make_request("/"), accepting=True)
    assert index.status_code == 200
    assert index.headers["X-Content-Type-Options"] == "nosniff"
    assert index.headers["Cache-Control"] == "no-cache"
    assert b"DOGCUP" in index.body


def test_host_auth_preview_and_new_room_validation():
    room = Room(fill=False)
    guest = Peer()
    assert room.handle(guest, {"op": "hello", "key": "wrong"})["host"] is False
    assert room.handle(guest, {"op": "hello", "key": "非ASCII"})["host"] is False
    with pytest.raises(ValueError):
        room.handle(guest, {"op": "preview", "rules": {"blue": 2, "red": 1}})

    host = Peer()
    assert room.handle(host, {"op": "hello", "key": room.key})["host"] is True
    sample = room.handle(host, {"op": "preview", "rules": {"blue": 2, "red": 1}})
    assert sample["preview"] is True
    assert set(sample["robots"]) == {"blue_1", "blue_2", "red_1"}

    with pytest.raises(ValueError):
        room.handle(host, {"op": "new", "rules": {"blue": 1, "red": 0}, "fill": "yes"})
    with pytest.raises(ValueError):
        room.handle(host, {"op": "new", "rules": {"blue": 1, "red": 0}, "fill": False, "seat": "red_1"})
    assert room.handle(host, {"op": "hello", "key": "wrong"})["host"] is False
    with pytest.raises(ValueError):
        room.handle(host, {"op": "play"})


def test_fill_bot_drives_unclaimed_seat_and_does_not_return_after_leave():
    room = Room(Rules(blue=1, red=1), fill=True)
    assert room.roster() == {"blue_1": "example", "red_1": "example"}
    room.match.play()
    room.tick()
    assert "blue_1" in room.bot_actions and "red_1" in room.bot_actions
    assert all(v[0] > 0 for v in room.match.last_velocity.values())

    human = Peer()
    room.claim(human, "blue_1", "human")
    assert room.roster()["blue_1"] == "human"
    assert "blue_1" not in room.bots

    room.release(human)
    assert room.roster()["blue_1"] == "open"
    assert "blue_1" not in room.bots
    for _ in range(6):
        room.tick()
        assert room.match.last_velocity["blue_1"] == (0, 0, 0)
        assert room.match.last_velocity["red_1"][0] > 0


def test_recover_defers_when_spawn_is_occupied_and_resets_when_clear():
    m = Match(Rules(blue=1, red=1))
    m.play()
    home = m.scene.spawns["blue_1"]
    # Push blue_1 out of bounds so it qualifies for recovery.
    m.scene.data.qpos[m.plants["blue_1"].binding.root_qpos_address] = 9.0
    # Block blue_1's spawn with the ball: recovery must wait.
    m.scene.place_ball((home.x, home.y, m.rules.field.ball_radius))
    for _ in range(50):
        assert m.recover() == []
    # Clear the spawn: recovery succeeds now.
    m.scene.place_ball((0.0, 0.0, m.rules.field.ball_radius))
    assert m.recover() == ["blue_1"]
    assert m.fallen["blue_1"] == 0


def test_ws_malformed_json_returns_error_without_dropping_connection():
    async def scenario():
        room = Room(fill=False)
        ready = asyncio.get_running_loop().create_future()
        task = asyncio.create_task(run(room, ready=ready.set_result))
        try:
            url = await asyncio.wait_for(ready, 3)
            ws_url = url.replace("http:", "ws:") + "ws"
            async with connect(ws_url, proxy=None) as ws:
                await ws.send("not-json")
                err = json.loads(await ws.recv())
                assert "error" in err

                await ws.send(json.dumps([1, 2, 3]))
                err = json.loads(await ws.recv())
                assert "error" in err

                await ws.send(json.dumps({"op": "observe"}))
                ok = json.loads(await ws.recv())
                assert ok["phase"] == "set" and "error" not in ok

                await ws.send('{"op":"observe"}'.ljust(8192))
                assert json.loads(await ws.recv())["phase"] == "set"
                await ws.send('{"op":"observe"}'.ljust(8193))
                with pytest.raises(ConnectionClosedError) as closed:
                    await ws.recv()
                assert closed.value.rcvd.code == 1009
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    asyncio.run(scenario())
