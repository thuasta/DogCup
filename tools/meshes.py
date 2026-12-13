"""Build lightweight OBJ visuals plus the Three.js rig from Unitree's original MJCF."""

import json
import sys
from pathlib import Path

import mujoco as mj
import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parents[1] / "dogcup"
ASSETS = ROOT / "robot/assets"


def build(source):
    for path in sorted((source / "assets").glob("*.obj")):
        mesh = trimesh.load(path, force="mesh", skip_materials=True)
        mesh.merge_vertices(merge_norm=True, merge_tex=True)
        count = 3200 if path.name == "base_4.obj" else min(1600, max(250, len(mesh.faces) // 8))
        mesh = mesh.simplify_quadric_decimation(face_count=count)
        mesh.export(ASSETS / "assets" / path.name, include_normals=False, include_texture=False)
    m = mj.MjModel.from_xml_path(str(ASSETS / "scene_go2.xml"))
    # Export compiled mesh-space transforms, including MuJoCo's inertial-frame recentering.
    blobs = bytearray()
    shapes, links = [], []
    for i in range(m.nmesh):
        start, n = m.mesh_vertadr[i], m.mesh_vertnum[i]
        first, count = m.mesh_faceadr[i], m.mesh_facenum[i]
        shapes.append([len(blobs), int(n), int(count)])
        blobs.extend(m.mesh_vert[start : start + n].astype("<f4").tobytes())
        blobs.extend(m.mesh_face[first : first + count].astype("<u4").tobytes())
    for i in range(1, m.nbody):
        pieces = []
        for g in np.flatnonzero(m.geom_bodyid == i):
            if m.geom_type[g] != mj.mjtGeom.mjGEOM_MESH:
                continue
            mat = m.material(int(m.geom_matid[g])).name
            pieces.append([int(m.geom_dataid[g]), mat, m.geom_pos[g].tolist(), m.geom_quat[g].tolist()])
        j = m.body_jntadr[i]
        links.append(
            {
                "parent": int(m.body_parentid[i]) - 1,
                "pos": m.body_pos[i].tolist(),
                "pieces": pieces,
                "axis": m.jnt_axis[j].tolist() if j > 0 else None,
                "joint": int(m.jnt_qposadr[j]) if j > 0 else None,
            }
        )
    (ROOT / "web/go2.bin").write_bytes(blobs)
    (ROOT / "web/go2.json").write_text(json.dumps({"shapes": shapes, "links": links}))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
