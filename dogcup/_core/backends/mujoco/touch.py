"""Ball-touch attribution for the MuJoCo scene.

The referee needs to know *who touched the ball last* to decide throw-in
direction, corners and goal kicks.  MuJoCo already solves the contacts; this
module maps a contact pair onto a robot and remembers the newest one.
"""

from __future__ import annotations

from .scene import MujocoScene


class TouchTracker:
    """Scans ``data.contact`` after each physics step."""

    def __init__(self, scene: MujocoScene, *, ball_name: str = "ball") -> None:
        self._scene = scene
        self._ball_name = ball_name
        self._ball_geom: int | None = None
        self._root_to_robot: dict[int, str] = {}
        self._last: tuple[str, float] | None = None
        self.touch_count = 0
        self._rebuild()

    def _rebuild(self) -> None:
        model = self._scene.model
        try:
            self._ball_geom = int(model.geom(f"{self._ball_name}_geom").id)
        except KeyError:
            self._ball_geom = None
        self._root_to_robot = {
            int(plant.binding.root_body_id): robot_id
            for robot_id, plant in self._scene.plants.items()
        }

    @property
    def last(self) -> tuple[str, float] | None:
        return self._last

    def reset(self) -> None:
        self._last = None
        self.touch_count = 0

    def touching(self) -> tuple[str, ...]:
        """Robots whose body currently touches the ball (this physics state)."""

        return _touching_robots(self._scene, self._ball_geom, self._root_to_robot)

    def update(self) -> tuple[str, float] | None:
        """Return the newest touch in the current contacts and remember it."""

        if self._ball_geom is None:
            self._rebuild()
            if self._ball_geom is None:
                return None
        model, data = self._scene.model, self._scene.data
        newest: tuple[str, float] | None = None
        for index in range(int(data.ncon)):
            contact = data.contact[index]
            geom_a = int(contact.geom[0])
            geom_b = int(contact.geom[1])
            if self._ball_geom not in (geom_a, geom_b):
                continue
            other = geom_b if geom_a == self._ball_geom else geom_a
            body = int(model.geom_bodyid[other])
            root = int(model.body_rootid[body])
            robot = self._root_to_robot.get(root)
            if robot is None:
                continue
            newest = (robot, float(data.time))
            self.touch_count += 1
        if newest is not None:
            self._last = newest
        return newest


def _touching_robots(
    scene: MujocoScene, ball_geom: int | None, root_to_robot: dict[int, str]
) -> tuple[str, ...]:
    if ball_geom is None:
        return ()
    model, data = scene.model, scene.data
    found: list[str] = []
    for index in range(int(data.ncon)):
        contact = data.contact[index]
        geom_a = int(contact.geom[0])
        geom_b = int(contact.geom[1])
        if ball_geom not in (geom_a, geom_b):
            continue
        other = geom_b if geom_a == ball_geom else geom_a
        body = int(model.geom_bodyid[other])
        robot = root_to_robot.get(int(model.body_rootid[body]))
        if robot is not None:
            found.append(robot)
    return tuple(dict.fromkeys(found))
