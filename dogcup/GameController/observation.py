"""Public seat views. No global snapshot is serialized before visibility filtering."""

import base64
import math

from dogcup.protocol import Body, Observation, Proprio
from dogcup.robot.go2 import CAMERA
from dogcup.simulation.camera import camera_id, front, jpeg, visible

from .match import Match


def proprio(match: Match, seat: str) -> Proprio:
    p = match.plants[seat]
    d = match.scene.data
    i = p.binding.root_body_id
    r = d.xmat[i]
    roll = math.atan2(r[7], r[8])
    pitch = math.atan2(-r[6], math.hypot(r[7], r[8]))
    yaw = math.atan2(r[3], r[0])
    start = match.scene.spawns[seat]
    sign = 1 if seat.startswith("blue") else -1
    x, y, h = p.body_position()
    a = p.binding.root_qvel_address
    v = d.qvel[a : a + 6]
    relative_yaw = math.remainder(yaw - start.yaw, math.tau)
    upright = h >= 0.24 and r[8] > 0.85
    return {
        "position_m": [(x - start.x) * sign, (y - start.y) * sign],
        "height_m": h,
        "velocity_mps": (v[:2] * sign).tolist(),
        "yaw_rate_rad_s": float(v[5]),
        "rpy_rad": [roll, pitch, relative_yaw],
        "posture": "standing" if upright else "unstable",
        "joints": d.qpos[list(p.binding.qpos_addresses)].tolist(),
        "rates": d.qvel[list(p.binding.qvel_addresses)].tolist(),
    }


def observe(match: Match, seat: str | None, *, image=True) -> Observation:
    """Camera policy receives no field-frame pose, other players, target or touch data."""
    mode = match.rules.mode
    if seat not in match.plants and not (mode == "full" and seat is None):
        raise ValueError("必须先入席")
    result: Observation = {**match.status(), "mode": mode, "seat": seat}
    if seat:
        result["self"] = proprio(match, seat)
        result["camera"] = CAMERA.copy()
    if mode == "camera":
        if image:
            result["jpeg"] = base64.b64encode(jpeg(front(match, seat))).decode("ascii")
        return result
    scene = match.scene
    model, data = scene.model, scene.data
    cam = camera_id(match, seat) if mode == "partial" else None
    robots: dict[str, Body] = {}
    for k, plant in match.plants.items():
        b = plant.binding
        if (
            cam is not None
            and k != seat
            and not visible(model, data, cam, plant.body_position(), b.root_body_id)
        ):
            continue
        a, v = b.root_qpos_address, b.root_qvel_address
        robots[k] = {"q": data.qpos[a : a + 19].tolist(), "v": data.qvel[v : v + 18].tolist()}
    ball = data.joint("ball_free")
    result["robots"] = robots
    result["ball"] = None
    if cam is None or visible(model, data, cam, ball.qpos[:3], model.body("ball").id):
        result["ball"] = {"q": ball.qpos.tolist(), "v": ball.qvel.tolist()}
    return result
