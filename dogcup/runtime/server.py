"""Loopback-only game server, not a hardware bridge."""

import asyncio
import json
import mimetypes
import time
import webbrowser
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

from dogcup.robot.go2 import DT

from .seats import Peer

WEB = Path(__file__).resolve().parents[1] / "web"


def http(connection, request):
    port = connection.local_address[1]
    allowed = (f"127.0.0.1:{port}", f"localhost:{port}")
    if request.headers.get("Host") not in allowed:
        return connection.respond(HTTPStatus.FORBIDDEN, "Local only")
    path = urlsplit(request.path).path
    if path == "/ws":
        if request.headers.get("Origin") not in (None, *(f"http://{addr}" for addr in allowed)):
            return connection.respond(HTTPStatus.FORBIDDEN, "Origin denied")
        return None
    target = (WEB / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
    if not target.is_relative_to(WEB.resolve()) or not target.is_file():
        return connection.respond(HTTPStatus.NOT_FOUND, "Not found")
    content = target.read_bytes()
    headers = Headers(
        {
            "Content-Type": mimetypes.guess_type(target)[0] or "application/octet-stream",
            "Cache-Control": "no-cache",
            "Content-Length": str(len(content)),
            "Connection": "close",
            "X-Content-Type-Options": "nosniff",
        }
    )
    return Response(200, "OK", headers, content)


async def connection(ws, room):
    peer = Peer()
    try:
        async for raw in ws:
            try:
                packet = room.handle(peer, json.loads(raw))
            except (TypeError, ValueError, KeyError, OverflowError) as error:
                peer.stop()
                packet = {"error": str(error)}
            await ws.send(
                json.dumps(packet, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            )
    except ConnectionClosed:
        pass
    finally:
        room.release(peer)


def listener(room, port):
    return serve(
        lambda ws: connection(ws, room),
        "127.0.0.1",
        port,
        process_request=http,
        compression=None,
        max_size=8192,
        max_queue=4,
        close_timeout=1,
    )


async def run(room, port=0, *, launch=False, ready=None):
    async with listener(room, port) as server:
        address = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}/"
        host = f"{address}#host={room.key}"
        print(f"Player / SDK: {address}\nMatch host: {host}", flush=True)
        if ready:
            ready(address)
        if launch:
            webbrowser.open(host)
        deadline = time.monotonic()
        while True:
            room.tick()
            deadline = max(time.monotonic() - 0.04, deadline + DT)
            await asyncio.sleep(max(0.0, deadline - time.monotonic()))
