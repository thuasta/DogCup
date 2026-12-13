"""Pinhole front camera and visibility checks for the flat DogCup pitch."""

import io
from itertools import product

import mujoco as mj
import numpy as np
from PIL import Image

from dogcup.robot.go2 import CAMERA, FOCAL

W, H = CAMERA["width"], CAMERA["height"]
Y, X = np.indices((H, W), dtype=float)
RAYS = np.stack((X + 0.5 - W / 2, H / 2 - Y - 0.5, np.full_like(X, -FOCAL)), axis=2).reshape(-1, 3)
RAYS /= np.linalg.norm(RAYS, axis=1, keepdims=True)
VISIBLE = np.array([1, 1, 1, 0, 0, 0], dtype=np.uint8)  # visual shells, never collision proxies
CORNERS = np.array(list(product((-1, 1), repeat=3)))


def visible(model, data, camera, target, root):
    origin = data.cam_xpos[camera]
    ray = np.asarray(target) - origin
    x, y, z = ray @ data.cam_xmat[camera].reshape(3, 3)
    if z >= 0 or abs(x) * FOCAL > -z * W / 2 or abs(y) * FOCAL > -z * H / 2 or ray @ ray > 8**2:
        return False
    hit = np.empty(1, np.int32)
    distance = mj.mj_ray(model, data, origin, ray, VISIBLE, True, model.cam_bodyid[camera], hit)
    return distance < 0 or distance >= 1 or model.body_rootid[model.geom_bodyid[hit[0]]] == root


def _object_pixels(model, data, camera):
    """Conservative screen bounds: only pixels outside every box can skip raycasts."""
    selected = (
        VISIBLE[model.geom_group].astype(bool)
        & (model.geom_bodyid != model.cam_bodyid[camera])
        & (model.geom_type != mj.mjtGeom.mjGEOM_PLANE)
    )
    boxes = model.geom_aabb[selected]
    local = boxes[:, None, :3] + CORNERS * boxes[:, None, 3:]
    rotation = data.geom_xmat[selected].reshape(-1, 3, 3)
    offset = data.geom_xpos[selected] - data.cam_xpos[camera]
    corners = local @ rotation.transpose(0, 2, 1) + offset[:, None, :]
    view = corners @ data.cam_xmat[camera].reshape(3, 3)
    view = view[view[:, :, 2].min(axis=1) < 0]
    # A box through the eye plane has no finite projected bounds. Reject it
    # only if a frustum plane separates it entirely from the image.
    crossing = view[:, :, 2].max(axis=1) >= 0
    if crossing.any():
        near = view[crossing]
        half = -near[:, :, 2:] * [W / 2, H / 2]
        offset = near[:, :, :2] * FOCAL
        outside = ((half + offset).max(axis=1) < 0) | ((half - offset).max(axis=1) < 0)
        if not outside.any(axis=1).all():
            return np.arange(len(RAYS))
        view = view[~crossing]
    xy = view[:, :, :2] * [FOCAL, -FOCAL] / -view[:, :, 2:] + [W / 2, H / 2]
    xy = xy.clip(0, [W, H])
    low = np.floor(xy.min(axis=1)).astype(int)
    high = np.ceil(xy.max(axis=1)).astype(int)
    mask = np.zeros((H, W), dtype=bool)
    for (x0, y0), (x1, y1) in zip(low, high):
        mask[y0:y1, x0:x1] = True
    return np.flatnonzero(mask)


def rgb(model, data, camera, field):
    """Resolve the ground plane analytically; MuJoCo handles all potential occluders."""
    origin = data.cam_xpos[camera]
    rays = RAYS @ data.cam_xmat[camera].reshape(3, 3).T
    pixels = np.full((len(rays), 3), [173, 212, 233], np.uint8)
    floor_id = model.geom("floor").id
    floor_mask = (rays[:, 2] < 0) & (origin[2] >= 0)
    candidates = _object_pixels(model, data, camera)
    n = len(candidates)
    if n:
        ids = np.empty(n, np.int32)
        normals = np.empty((n, 3))
        mj.mj_multiRay(
            model,
            data,
            origin,
            rays[candidates].ravel(),
            VISIBLE,
            True,
            model.cam_bodyid[camera],
            ids,
            np.empty(n),
            normals.ravel(),
            n,
            220.0,
        )
        floor_mask[candidates] = ids == floor_id
        hit = (ids >= 0) & (ids != floor_id)
        light = 0.7 + 0.3 * np.clip(normals[hit] @ [-0.4, -0.3, 0.85], 0, 1)
        pixels[candidates[hit]] = model.geom_rgba[ids[hit], :3] * (255 * light[:, None])
    floor = np.flatnonzero(floor_mask)
    pixels[floor] = model.geom_rgba[floor_id, :3] * (255 * (0.7 + 0.3 * 0.85))
    distances = -origin[2] / rays[floor, 2]
    x, y = (origin[:2] + distances[:, None] * rays[floor, :2]).T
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
