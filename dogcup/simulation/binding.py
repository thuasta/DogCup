"""Resolve model indices once, respecting policy order instead of XML order."""

from dataclasses import dataclass

from dogcup.robot.go2 import JOINTS


@dataclass(frozen=True, slots=True)
class RobotModelBinding:
    prefix: str
    actuator_ids: tuple[int, ...]
    qpos_addresses: tuple[int, ...]
    qvel_addresses: tuple[int, ...]
    root_body_id: int
    root_qpos_address: int
    root_qvel_address: int

    @classmethod
    def bind(cls, model, prefix):
        joints = [model.joint(prefix + name).id for name in JOINTS]
        body = model.body(prefix + "base_link").id
        root = model.body_jntadr[body]
        return cls(
            prefix=prefix,
            actuator_ids=tuple(model.actuator(prefix + name).id for name in JOINTS),
            qpos_addresses=tuple(int(model.jnt_qposadr[j]) for j in joints),
            qvel_addresses=tuple(int(model.jnt_dofadr[j]) for j in joints),
            root_body_id=body,
            root_qpos_address=int(model.jnt_qposadr[root]),
            root_qvel_address=int(model.jnt_dofadr[root]),
        )
