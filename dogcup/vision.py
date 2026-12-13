"""Public seat views. No global snapshot is serialized before visibility filtering."""

import base64
import io
import math

import mujoco as mj
import numpy as np
from PIL import Image

from .physics import CAMERA, FOCAL

W, H = CAMERA["width"], CAMERA["height"]
Y, X = np.indices((H, W), dtype=float)
RAYS = np.stack((X + 0.5 - W / 2, H / 2 - Y - 0.5, np.full_like(X, -FOCAL)), axis=2).reshape(-1, 3)
RAYS /= np.linalg.norm(RAYS, axis=1, keepdims=True)
VISIBLE = np.array([1, 1, 1, 0, 0, 0], dtype=np.uint8)  # visual shells, never collision proxies


def visible(model, data, camera, target, root):
    origin = data.cam_xpos[camera]
    ray = np.asarray(target) - origin
    x, y, z = ray @ data.cam_xmat[camera].reshape(3, 3)
    if z >= 0 or abs(x) * FOCAL > -z * W / 2 or abs(y) * FOCAL > -z * H / 2 or ray @ ray > 8**2:
        return False
    hit = np.empty(1, np.int32)
    distance = mj.mj_ray(model, data, origin, ray, VISIBLE, True, model.cam_bodyid[camera], hit)
    return distance < 0 or distance >= 1 or model.body_rootid[model.geom_bodyid[hit[0]]] == root


def rgb(model, data, camera, field):
    """Pinhole image from MuJoCo rays, also on macOS without an OpenGL main thread."""
    origin = data.cam_xpos[camera]
    rays = RAYS @ data.cam_xmat[camera].reshape(3, 3).T
    ids = np.empty(len(rays), np.int32)
    distances = np.empty(len(rays))
    normals = np.empty_like(rays)
    mj.mj_multiRay(
        model,
        data,
        origin,
        rays.ravel(),
        VISIBLE,
        True,
        model.cam_bodyid[camera],
        ids,
        distances,
        normals.ravel(),
        len(rays),
        220.0,
    )
    pixels = np.full((len(ids), 3), [173, 212, 233], np.uint8)
    hit = ids >= 0
    light = 0.7 + 0.3 * np.clip(normals[hit] @ [-0.4, -0.3, 0.85], 0, 1)
    pixels[hit] = model.geom_rgba[ids[hit], :3] * (255 * light[:, None])
    floor = np.flatnonzero(ids == model.geom("floor").id)
    x, y = (origin[:2] + distances[floor, None] * rays[floor, :2]).T
    inside = (abs(x) <= field.half_length + 0.02) & (abs(y) <= field.half_width + 0.02)
    pixels[floor[~inside]] = [62, 87, 97]
    pixels[floor[inside & (np.floor(x) % 2 == 0)]] = [42, 126, 101]
    radius = min(field.width / 6, field.length / 6, 1.5)
    paint = (
        (abs(x) < 0.02)
        | (abs(abs(x) - field.half_length) < 0.02)
        | (abs(abs(y) - field.half_width) < 0.02)
        | (abs(np.hypot(x, y) - radius) < 0.02)
    )
    pixels[floor[paint & inside]] = [230, 245, 244]
    return pixels.reshape(H, W, 3)


def jpeg(pixels):
    buf = io.BytesIO()
    Image.fromarray(pixels).save(buf, "JPEG", quality=90)
    return buf.getvalue()


def camera_id(match, seat):
    return match.scene.model.camera(match.plants[seat].binding.prefix + "front").id


def front(match, seat):
    return rgb(match.scene.model, match.scene.data, camera_id(match, seat), match.rules.field)


def proprio(match, seat):
    p = match.plants[seat]
    d = match.scene.data
    i = p.binding.root_body_id
    r = d.xmat[i]
    roll = math.atan2(r[7], r[8])
    pitch = math.atan2(-r[6], math.hypot(r[7], r[8]))
    yaw = math.atan2(r[3], r[0])
    start = match.rules.spawns()[seat]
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


def observe(match, seat, *, image=True):
    """Camera policy receives no field-frame pose, other players, target or touch data."""
    mode = match.rules.mode
    if seat not in match.plants and not (mode == "full" and seat is None):
        raise ValueError("必须先入席")
    result = dict(**match.status(), mode=mode, seat=seat)
    if seat:
        result["self"] = proprio(match, seat)
    if mode == "camera":
        result["camera"] = CAMERA.copy()
        if image:
            result["jpeg"] = base64.b64encode(jpeg(front(match, seat))).decode("ascii")
        return result
    scene = match.scene
    model, data = scene.model, scene.data
    cam = camera_id(match, seat) if mode == "partial" else None
    robots = {}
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
    result.update(robots=robots, ball=None)
    if cam is None or visible(model, data, cam, ball.qpos[:3], model.body("ball").id):
        result["ball"] = {"q": ball.qpos.tolist(), "v": ball.qvel.tolist()}
    return result
