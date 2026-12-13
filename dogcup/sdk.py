"""Synchronous Python pilot. No renderer, MuJoCo, ROS or vendor runtime imported here."""

import base64
import json
import threading
import time
from urllib.parse import urlsplit

from websockets.sync.client import connect


class Pilot:
    def __init__(self, url, seat):
        addr = urlsplit(url)
        scheme = "wss" if addr.scheme in ("wss", "https") else "ws"
        self.ws = connect(f"{scheme}://{addr.netloc}/ws", proxy=None, open_timeout=3, close_timeout=1)
        self.lock = threading.Lock()
        self.seat = seat
        try:
            self._call("claim", seat=seat, kind="sdk")
        except Exception:
            self.ws.close()
            raise

    def _call(self, op, **params):
        with self.lock:
            if op == "move":
                params.update(revision=self.view["revision"], lease=self.view["lease"])
            self.ws.send(json.dumps(dict(op=op, **params), allow_nan=False))
            try:
                view = json.loads(self.ws.recv(timeout=3))
            except TimeoutError:
                self.ws.close()
                raise
            if "error" in view:
                raise ValueError(view["error"])
            if view["seat"] != self.seat:
                raise RuntimeError("Seat released. Join the new match explicitly.")
            self.view = view
            return view

    def observe(self):
        return self._call("observe")

    def move(self, vx, vy=0.0, vyaw=0.0):
        return self._call("move", v=[vx, vy, vyaw])

    def stop(self):
        return self._call("stop")

    def get_image(self, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            packet = self._call("observe", image=True)
            if packet.get("jpeg") and packet["image_age_s"] < 0.5:
                return base64.b64decode(packet["jpeg"])
            time.sleep(0.01)
        raise TimeoutError("No fresh front frame")

    # Drop-in high-level ports for code written against the Go2 Sport and Video clients.
    # A zero return value means accepted by the simulator, not physically settled.
    def Move(self, vx, vy, vyaw):
        self.move(vx, vy, vyaw)
        return 0

    def StopMove(self):
        self.stop()
        return 0

    def GetImageSample(self):
        return 0, self.get_image()

    def close(self):
        self.ws.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
