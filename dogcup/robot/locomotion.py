"""Go2 ONNX gait: 45 inputs and 12 joint targets per control frame."""

from functools import lru_cache

import numpy as np
import onnxruntime as ort

from .gait import Gait, Velocity
from .go2 import ASSETS, DEFAULT, SCALE
from .state import GaitState, JointTarget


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


class Walk(Gait):
    """Share only the immutable network. Each seat owns its own recurrent input."""

    def __init__(self, path=ASSETS / "policy.onnx"):
        self.session, self.input = network(path)
        self.last = np.zeros(12, dtype=np.float32)

    def reset(self) -> None:
        self.last.fill(0)

    def step(self, state: GaitState, command: Velocity) -> JointTarget:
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
