"""One compiled model for every Go2, the ball, the pitch and the goals."""

import math

import mujoco as mj
import numpy as np

from dogcup.robot.go2 import ASSETS, AXES, CAMERA, DT, KD, KP, MOUNT, SUBSTEPS

from .plant import MujocoPlant


def kickoff_pose(spawn, ready_pose):
    """Rotate the balanced stance into a formation, for both preview and play."""
    q = ready_pose.copy()
    q[:2] = spawn.x, spawn.y
    half = spawn.yaw * 0.5
    mj.mju_mulQuat(q[3:7], [math.cos(half), 0, 0, math.sin(half)], ready_pose[3:7])
    return q


class Go2Scene:
    def __init__(self, rules):
        self.field = rules.field
        self.spawns = rules.spawns()
        prefixes = {key: f"r{i + 1}_" if i else "" for i, key in enumerate(self.spawns)}
        spec = self._robot_spec(keep_environment=True)
        for name, pose in self.spawns.items():
            if prefixes[name]:
                child = self._robot_spec(keep_environment=False)
                frame = spec.worldbody.add_frame(pos=[pose.x, pose.y, 0.0])
                spec.attach(child, prefix=prefixes[name], frame=frame)
        radius = self.field.ball_radius
        ball = spec.worldbody.add_body(name="ball", pos=[0.0, 0.0, radius])
        ball.add_freejoint(name="ball_free")
        ball.add_geom(
            name="ball_geom",
            type=mj.mjtGeom.mjGEOM_SPHERE,
            size=[radius, 0, 0],
            mass=0.41,
            friction=[0.8, 0.005, 0.0001],
        )
        spec.dedup_assets()
        self.model = spec.compile()
        self.model.opt.timestep = DT / SUBSTEPS
        self.data = mj.MjData(self.model)
        self.plants = {k: MujocoPlant(self.model, self.data, p) for k, p in prefixes.items()}
        self.ball_id = self.model.body("ball").id
        self.ball_dof = self.model.body_dofadr[self.ball_id]
        bindings = [plant.binding for plant in self.plants.values()]
        self.q = np.array([b.qpos_addresses for b in bindings])
        self.dq = np.array([b.qvel_addresses for b in bindings])
        self.motors = np.array([b.actuator_ids for b in bindings])
        self.targets = np.empty_like(self.q, dtype=float)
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
        self.reset()

    def reset(self, *, ready_pose=None):
        mj.mj_resetData(self.model, self.data)
        for seat, plant in self.plants.items():
            if ready_pose is None:
                plant.reset(self.spawns[seat], forward=False)
            else:
                a = plant.binding.root_qpos_address
                self.data.qpos[a : a + 19] = kickoff_pose(self.spawns[seat], ready_pose)
        self.place_ball((0, 0, self.field.ball_radius))

    def place_ball(self, position, *, velocity=None):
        ball = self.data.joint("ball_free")
        ball.qpos[:] = (*position, 1, 0, 0, 0)
        ball.qvel[:] = 0
        if velocity is not None:
            ball.qvel[:3] = velocity
        self.data.xfrc_applied[self.ball_id, :3] = 0
        mj.mj_forward(self.model, self.data)

    def ball_position(self):
        return tuple(map(float, self.data.xpos[self.ball_id]))

    def ball_velocity(self):
        return tuple(map(float, self.data.qvel[self.ball_dof : self.ball_dof + 3]))

    def integrate(self, after_step=None):
        # The XML motor ctrlrange clamps the batched PD torques.
        for _ in range(SUBSTEPS):
            self.data.ctrl[self.motors] = (
                KP * (self.targets - self.data.qpos[self.q]) - KD * self.data.qvel[self.dq]
            )
            vx, vy = self.data.qvel[self.ball_dof : self.ball_dof + 2]
            speed = math.hypot(vx, vy)
            force = self.data.xfrc_applied[self.ball_id, :3]
            if speed > 1e-4:
                # Retain the original turf calibration (reference mass, not MJCF mass).
                scale = -0.45 * (0.001 * 9.81 + 0.5 / (speed + 0.05) ** 0.43) / speed
                force[:] = (scale * vx, scale * vy, 0)
            else:
                force[:] = 0
            mj.mj_step(self.model, self.data)
            if after_step is not None:
                after_step()
        mj.mj_forward(self.model, self.data)

    def _robot_spec(self, *, keep_environment):
        spec = mj.MjSpec.from_file(str(ASSETS / "scene_go2.xml"))
        world = spec.worldbody
        for body in list(world.bodies):
            if body.name != "base_link":
                spec.delete(body)
        if not keep_environment:
            spec.njmax = spec.nconmax = -1
            for decoration in (*world.geoms, *world.lights, *world.cameras, *world.sites):
                spec.delete(decoration)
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
