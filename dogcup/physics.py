"""Go2 plug-in for robocup_mujoco. A single MjData owns the ball and every motor."""

import math
from functools import lru_cache
from pathlib import Path

import mujoco as mj
import numpy as np
import onnxruntime as ort
import yaml

from ._core.backends.mujoco.scene import MujocoScene
from ._core.contracts import JointTarget
from ._core.robot.assets.registry import RobotAsset
from ._core.robot.profile import CameraContract, PolicyContract, RobotProfile
from .config import Rules

ASSETS = Path(__file__).parent / "assets"
DEPLOY = yaml.safe_load((ASSETS / "deploy.yaml").read_text())
DT = DEPLOY["step_dt"]
SUBSTEPS = 10
DEFAULT = np.array(DEPLOY["default_joint_pos"], dtype=np.float32)
SCALE = np.array(DEPLOY["actions"]["JointPositionAction"]["scale"], dtype=np.float32)
JOINTS = tuple(
    f"{leg}_{part}_joint" for leg in ("FL", "FR", "RL", "RR") for part in ("hip", "thigh", "calf")
)
CAMERA = {"x_m": 0.33, "z_m": 0.04, "pitch_deg": 24.0, "fovy_deg": 75.0, "width": 320, "height": 180}
PITCH = math.radians(CAMERA["pitch_deg"])
FOCAL = CAMERA["height"] / (2 * math.tan(math.radians(CAMERA["fovy_deg"]) / 2))
MOUNT = (CAMERA["x_m"], 0.0, CAMERA["z_m"])
AXES = [0, -1, 0, math.sin(PITCH), 0, math.cos(PITCH)]
_rotation = np.array([[0, -1, 0], AXES[3:], [-math.cos(PITCH), 0, math.sin(PITCH)]])
_quat = np.empty(4)
mj.mju_mat2Quat(_quat, _rotation.T.copy().ravel())
_optical = np.eye(4)
_optical[:3, :3] = _rotation.T @ np.diag([1, -1, -1])
_optical[:3, 3] = MOUNT
RANGES = DEPLOY["commands"]["base_velocity"]["ranges"]
LIMITS = np.array([RANGES[k] for k in ("lin_vel_x", "lin_vel_y", "ang_vel_z")]).T
ZERO = (0.0, 0.0, 0.0)

PROFILE = RobotProfile(
    key="go2",
    family="go2",
    version="1",
    display_name="Unitree Go2",
    model_relpath=Path("scene_go2.xml"),
    mesh_relpath=Path("assets"),
    manifest_relpath=Path("manifest.yaml"),
    root_body_name="base_link",
    root_joint_name=None,
    head_body_name="base_link",
    camera=CameraContract(
        "base_link",
        "lens",
        MOUNT,
        tuple(_quat),
        ZERO,
        (320, 180),
        (FOCAL, FOCAL, 160, 90),
        tuple(map(tuple, _optical)),
    ),
    actuator_names=JOINTS,
    policy_joint_names=JOINTS,
    default_joint_positions=tuple(DEPLOY["default_joint_pos"]),
    # AgenticCyberdog's Go2 lab setting, including the calf gains.
    kp=(20.0,) * 12,
    kd=(1.0,) * 12,
    reset_base_height=0.32,
    physics_timestep=DT / SUBSTEPS,
    capabilities=frozenset({"walk"}),
    policy_contracts={"walk": PolicyContract("walk", 45, 1, 12)},
    velocity_limits={key: tuple(pair) for key, pair in zip(("vx", "vy", "vyaw"), LIMITS.T)},
)
ASSET = RobotAsset(PROFILE, ASSETS, ASSETS)


def velocity(values):
    if not isinstance(values, (tuple, list, np.ndarray)) or np.shape(values) != (3,):
        raise ValueError("expected [vx, vy, vyaw]")
    if any(isinstance(x, (bool, np.bool_)) for x in values):
        raise ValueError("boolean velocity")
    v = np.asarray(values)
    if (
        v.dtype.kind not in "fiu"
        or not np.isfinite(v).all()
        or (v < LIMITS[0]).any()
        or (v > LIMITS[1]).any()
    ):
        raise ValueError("velocity outside Go2 policy limits")
    return tuple(map(float, v))


@lru_cache(maxsize=4)
def network(path):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = opts.inter_op_num_threads = 1
    session = ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])
    (inp,) = session.get_inputs()
    (out,) = session.get_outputs()
    if inp.shape[-1] != 45 or out.shape[-1] != 12:
        raise ValueError("this gait needs the Go2 45 -> 12 observation/action contract")
    return session, inp.name


class Walk:
    """Share only the immutable network. Each seat owns its own recurrent input."""

    def __init__(self, path=ASSETS / "policy.onnx"):
        self.session, self.input = network(path)
        self.last = np.zeros(12, dtype=np.float32)

    def reset(self):
        self.last.fill(0)

    def target(self, state, command):
        frame = np.concatenate(
            (
                state.base_ang_vel,
                state.projected_gravity,
                command,
                state.dof_pos - DEFAULT,
                state.dof_vel,
                self.last,
            ),
            dtype=np.float32,
        )
        self.last[:] = self.session.run(None, {self.input: frame[None]})[0][0]
        return JointTarget(DEFAULT + SCALE * self.last)


class Go2Scene(MujocoScene):
    def __init__(self, rules: Rules):
        super().__init__(timestep=PROFILE.physics_timestep)
        self.field = rules.field
        for name, pose in rules.spawns().items():
            self.add_robot(ASSET, robot_id=name, team_id=int(name.startswith("red")), pose=pose)
        self.add_ball()
        self.build()
        bindings = [plant.binding for plant in self.plants.values()]
        self.q = np.array([b.qpos_addresses for b in bindings])
        self.dq = np.array([b.qvel_addresses for b in bindings])
        self.motors = np.array([b.actuator_ids for b in bindings])
        self.targets = np.empty_like(self.q, dtype=float)
        self.kp, self.kd = np.array(PROFILE.kp), np.array(PROFILE.kd)
        self.model.opt.integrator = mj.mjtIntegrator.mjINT_IMPLICITFAST
        self.model.opt.impratio = 1.0
        self.model.geom("floor").friction[:] = [0.8, 0.005, 0.0001]
        self.model.geom("ball_geom").rgba[:] = [0.25, 1, 0.12, 1]
        self.model.geom("floor").rgba[:] = [0.15, 0.47, 0.41, 1]
        for name, plant in self.plants.items():
            own = self.model.body_rootid[self.model.geom_bodyid] == plant.binding.root_body_id
            self.model.geom_rgba[own, :3] = (
                [0.1, 0.48, 1.0] if name.startswith("blue") else [1.0, 0.22, 0.13]
            )
        mj.mj_forward(self.model, self.data)

    def integrate(self, after_step):
        # Homogeneous Go2 PD loop. MuJoCo clamps each torque with the XML motor ctrlrange.
        def control():
            self.data.ctrl[self.motors] = (
                self.kp * (self.targets - self.data.qpos[self.q]) - self.kd * self.data.qvel[self.dq]
            )

        self.step(SUBSTEPS, after_step=after_step, apply_controls=control)
        mj.mj_forward(self.model, self.data)

    def _robot_spec(self, entry, *, keep_environment):
        spec = super()._robot_spec(entry, keep_environment=keep_environment)
        spec.delete(spec.keys[0])
        if keep_environment:
            spec.geom("floor").material = ""
        spec.delete(spec.material("groundplane"))
        for texture in list(spec.textures):
            spec.delete(texture)
        for actuator in spec.actuators:
            actuator.name = actuator.target
        names = {
            "frame_pos": "position",
            "imu_quat": "orientation",
            "frame_vel": "linear-velocity",
            "imu_gyro": "angular-velocity",
        }
        for sensor in list(spec.sensors):
            if sensor.name in names:
                if sensor.name in ("frame_pos", "frame_vel"):
                    sensor.objtype = mj.mjtObj.mjOBJ_XBODY
                    sensor.objname = "base_link"
                sensor.name = names[sensor.name]
            else:
                spec.delete(sensor)
        base = spec.body("base_link")
        base.add_site(name="lens", pos=MOUNT, xyaxes=AXES)
        base.add_camera(name="front", pos=MOUNT, xyaxes=AXES, fovy=CAMERA["fovy_deg"])
        if keep_environment:
            h = self.field.goal_height
            y = self.field.goal_half_width + 0.035
            for side in (-1, 1):
                x = self.field.half_length * side
                color = [0.1, 0.45, 1.0, 1.0] if side < 0 else [1.0, 0.18, 0.1, 1.0]
                for ends in (
                    [x, -y, 0, x, -y, h],
                    [x, y, 0, x, y, h],
                    [x, -y, h + 0.035, x, y, h + 0.035],
                ):
                    spec.worldbody.add_geom(
                        type=mj.mjtGeom.mjGEOM_CAPSULE, fromto=ends, size=[0.035, 0, 0], rgba=color
                    )
        return spec
