"""Ball contacts in MuJoCo order, attributed to Go2 seats."""

import numpy as np

from .scene import Go2Scene


class TouchTracker:
    def __init__(self, scene: Go2Scene) -> None:
        self._data = scene.data
        model = scene.model
        self._ball = model.geom("ball_geom").id
        roots = {plant.binding.root_body_id: seat for seat, plant in scene.plants.items()}
        self._owners = tuple(roots.get(root) for root in model.body_rootid[model.geom_bodyid])
        self.reset()

    def reset(self) -> None:
        self.last: tuple[str, float] | None = None
        self._active: set[str] = set()

    def _contacts(self) -> list[str]:
        pairs = self._data.contact.geom
        rows, sides = np.nonzero(pairs == self._ball)
        others = pairs[rows, 1 - sides]
        return [seat for geom in others if (seat := self._owners[geom]) is not None]

    def touching(self) -> tuple[str, ...]:
        """Read the current state without advancing the referee's history."""
        return tuple(dict.fromkeys(self._contacts()))

    def update(self) -> set[str]:
        """Return seats starting a contact segment, not individual contact points."""
        contacts = self._contacts()
        if contacts:
            # Resolve simultaneous contact exactly as MuJoCo lists it, before deduplication.
            self.last = contacts[-1], float(self._data.time)
        active = set(contacts)
        started = active - self._active
        self._active = active
        return started
