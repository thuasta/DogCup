"""Public gait contract. No simulator or inference runtime is required here."""

from .gait import Gait, Velocity
from .state import GaitState, JointTarget

__all__ = ["Gait", "GaitState", "JointTarget", "Velocity"]
