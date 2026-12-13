"""Optional client-side gait loop. The room never receives a controller or a model path."""

import time
from collections.abc import Callable
from contextlib import suppress

import numpy as np

from dogcup.protocol import JOINT_TTL_S, RoomPacket, StaleGaitFrame
from dogcup.robot import Gait, GaitState, JointTarget, Velocity

from .client import Pilot


def gait_state(view: RoomPacket) -> GaitState:
    """Extract only local sensors, even in a full-state room."""
    sensors = view.get("client_gait")
    if not sensors:
        raise ValueError("Start the room with --allow-client-gaits")
    body = view["self"]
    return GaitState(
        sim_time=view["elapsed"],
        dof_pos=np.asarray(body["joints"]),
        dof_vel=np.asarray(body["rates"]),
        base_ang_vel=np.asarray(sensors["base_ang_vel"]),
        projected_gravity=np.asarray(sensors["projected_gravity"]),
    )


def run_gait(pilot: Pilot, gait: Gait, policy: Callable[[RoomPacket], Velocity]) -> RoomPacket:
    """Run one controller per seat until full time, skipping repeated control frames."""
    view = pilot.observe()
    if "client_gait" not in view:
        raise ValueError("Start the room with --allow-client-gaits")
    period = view["client_gait"]["period_s"]
    previous = None
    try:
        while view["phase"] != "finished":
            identity = view["revision"], view["lease"]
            tick = view["tick"]
            if view["phase"] != "play" or previous == (identity, tick):
                time.sleep(period if view["phase"] != "play" else period / 5)
                view = pilot.observe()
                continue
            if (
                previous is None
                or previous[0] != identity
                or (tick - previous[1]) * period >= JOINT_TTL_S
            ):
                gait.reset()
            target = gait.step(gait_state(view), policy(view))
            if not isinstance(target, JointTarget):
                raise TypeError("Gait.step must return a JointTarget")
            try:
                view = pilot.joints(target.q_des, view=view)
            except StaleGaitFrame:
                previous = None
                view = pilot.observe()
                continue
            except ValueError:
                # A restart during inference invalidates the source packet. Never replay it.
                view = pilot.observe()
                if (view["revision"], view["lease"]) == identity:
                    raise
            previous = identity, tick
        return view
    finally:
        if view["phase"] == "play":
            # A failed receive may already have closed the connection.
            with suppress(Exception):
                pilot.stop()
