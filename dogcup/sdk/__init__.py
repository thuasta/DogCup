"""Player API. Importing Pilot needs only websockets and the standard library."""

from .client import Pilot, Player
from .protocol import VELOCITY_RANGES, focal_length

__all__ = ["VELOCITY_RANGES", "Pilot", "Player", "focal_length"]
