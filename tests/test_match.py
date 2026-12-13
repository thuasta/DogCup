import json
import math

import numpy as np
import pytest

from dogcup.GameController import Match, Rules, observe
from dogcup.robot.go2 import ASSETS, LIMITS
from dogcup.robot.manifest import load_release_manifest
from dogcup.robot.state import WorldPose
from dogcup.sdk import VELOCITY_RANGES
from dogcup.simulation.camera import front


def test_layout_and_model():
    load_release_manifest(ASSETS / "manifest.yaml").validate(
        ASSETS, require_ready=True, verify_hashes=True
    )
    np.testing.assert_array_equal(LIMITS.T, VELOCITY_RANGES)
    for n in range(1, 12):
        poses = list(Rules(blue=n, red=0).spawns().values())
        for i, p in enumerate(poses):
            assert all(np.hypot(p.x - q.x, p.y - q.y) >= 0.899 for q in poses[i + 1 :])
    assert len(Rules(3, 2.8, 3, 0).spawns()) == 3
    for kwargs in (
        {"blue": 0, "red": 0},
        {"mode": "bad"},
        {"width": float("nan")},
        {"length": 3, "width": 2, "blue": 5},
    ):
        with pytest.raises(ValueError):
            Rules(**kwargs)
    m = Match(Rules(12, 8, 3, 2))
    assert m.scene.model.nu == 60
    assert m.scene.model.nq == 102
    assert m.scene.model.ncam == 5
    assert m.plants["blue_1"].binding.actuator_ids == (3, 4, 5, 0, 1, 2, 9, 10, 11, 6, 7, 8)
    assert m.plants["red_2"].read_proprio().world_pose.x == pytest.approx(
        m.plants["red_2"].body_position()[0]
    )


def test_contact_and_repeatable_reset():
    m = Match(Rules(red=0))

    def run_push():
        m.reset(start=True)
        for _ in range(205):
            m.step({"blue_1": (0.8, 0, 0)})
        assert m.touches["blue_1"] > 0
        assert m.scene.ball_position()[0] > 0.2
        return m.scene.data.qpos.copy()

    np.testing.assert_allclose(run_push(), run_push(), atol=1e-8)


def test_rule_scalars_round_trip_through_json():
    assert Rules(3, np.float32(2.8), 3, 0).rows == 3
    rules = Rules(np.float64(9.5), np.float32(6), np.int64(2), np.int32(1), seconds=np.uint32(60))
    assert json.loads(json.dumps(rules.public())) == Rules(9.5, 6, 2, 1, seconds=60).public()
    for bad in ({"blue": True}, {"red": np.bool_(True)}, {"seconds": 1.2}, {"length": np.inf}):
        with pytest.raises(ValueError):
            Rules(**bad)


def test_overlapping_touches_count_segments_and_preserve_last_toucher():
    m = Match()
    m.play()
    scene = m.scene

    def contact(blue, red):
        m.plants["blue_1"].reset(WorldPose(blue, 0, 0))
        m.plants["red_1"].reset(WorldPose(red, 0, math.pi))
        scene.place_ball((0, 0, m.rules.field.ball_radius))
        m.step()

    contact(-0.33, 1)
    contact(-0.33, 0.33)
    contact(-1, 0.33)
    contact(-1, 1)
    assert m.touches == {"blue_1": 1, "red_1": 1}
    assert m.tracker.last[0] == "red_1"
    contact(-0.33, 1)
    assert m.touches == {"blue_1": 2, "red_1": 1}
    scene.place_ball((-4.7, 2, 0.11))
    call = m.step()
    assert m.events[-1]["last_touch"][0] == "blue_1"
    assert (call.restart, call.restart_team) == ("corner", 1)


def test_decisions_and_clock():
    m = Match(Rules(7, 4, seconds=1))
    m.play()
    m.scene.place_ball((3.63, 0, 0.11))
    call = m.step()
    assert call.kind == "goal" and m.state.score == (1, 0)
    m.resume_after(call)
    assert m.scene.ball_position()[0] == 0
    m.scene.place_ball((0, 2.2, 0.11))
    call = m.step()
    assert call.kind == "out" and call.restart == "throw_in"
    m.resume_after(call)
    m.pause()
    m.step()
    assert m.ticks == 2
    m.kickoff()
    for _ in range(49):
        m.step()
    assert m.phase == "finished" and m.ticks == 50 and m.state.score == (1, 0)
    m.reset()
    assert m.phase == "set" and m.ticks == 0 and m.state.score == (0, 0)


def test_visibility():
    for mode in ("full", "partial", "camera"):
        m = Match(Rules(mode=mode))
        v = observe(m, "blue_1")
        assert front(m, "blue_1").std() > 20
        if mode == "camera":
            assert "jpeg" in v and "ball" not in v and "robots" not in v
            with pytest.raises(ValueError):
                observe(m, None)
            continue
        assert v["ball"] and "red_1" in v["robots"]
        m.scene.place_ball((-3.0, 0, 0.11))
        assert bool(observe(m, "blue_1")["ball"]) == (mode == "full")
        m.scene.place_ball((3.0, 0, 0.3))
        assert bool(observe(m, "blue_1")["ball"]) == (mode == "full")
