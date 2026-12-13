"""Go2 control contract shared by the built-in walk and external SDK clients."""

from typing import Protocol

from .state import GaitState, JointTarget

Velocity = tuple[float, float, float]


class Gait(Protocol):
    """One instance per seat. The controller owns its recurrent state, not the clock."""

    def reset(self) -> None:
        """Discard history before a new control sequence."""
        ...

    def step(self, state: GaitState, command: Velocity) -> JointTarget:
        """Turn body-frame (forward, left, yaw) into twelve joint angles in radians."""
        ...
