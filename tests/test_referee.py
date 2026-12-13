"""Referee, field spec, and set-play decision tests."""

import pytest

from dogcup.GameController import Match, Rules
from dogcup.GameController.field import FieldSpec
from dogcup.GameController.referee import AutoReferee

FIELD = FieldSpec(length=10.0, width=6.0, goal_width=2.0, goal_height=1.0)


def team_of(seat: str) -> int:
    return int(seat.startswith("red"))


def make_referee(*, resolver=None) -> AutoReferee:
    return AutoReferee(FIELD, team_for_positive_x=0, team_of=resolver)


def test_field_spec_validation_and_halves():
    assert FIELD.half_length == 5.0
    assert FIELD.half_width == 3.0
    assert FIELD.goal_half_width == 1.0
    for kwargs in (
        {"length": 0.0, "width": 6.0, "goal_width": 2.0, "goal_height": 1.0},
        {"length": 10.0, "width": -1.0, "goal_width": 2.0, "goal_height": 1.0},
        {"length": 10.0, "width": 6.0, "goal_width": 0.0, "goal_height": 1.0},
        {"length": 10.0, "width": 6.0, "goal_width": 7.0, "goal_height": 1.0},
    ):
        with pytest.raises(ValueError):
            FieldSpec(**kwargs)


def test_goals_for_both_sides_and_kickoff_restart():
    blue_goal = make_referee().update((5.2, 0.0, 0.3), 1.0)
    assert blue_goal is not None
    assert blue_goal.kind == "goal"
    assert blue_goal.team == 0
    assert blue_goal.restart == "kickoff"
    assert blue_goal.restart_team == 1
    assert blue_goal.restart_position == (0.0, 0.0, FIELD.ball_radius)
    payload = blue_goal.to_payload()
    assert payload["kind"] == "goal" and payload["restart"] == "kickoff"

    red_goal = make_referee().update((-5.2, 0.4, 0.3), 2.0)
    assert red_goal is not None
    assert red_goal.kind == "goal"
    assert red_goal.team == 1
    assert red_goal.restart_team == 0


def test_crossbar_height_and_goal_mouth_margins():
    # The match uses zero crossing margin and the whole ball must cross the line.
    precise = AutoReferee(FIELD, margin_m=0)
    x = FIELD.half_length + FIELD.ball_radius
    y = FIELD.goal_half_width - FIELD.ball_radius
    z = FIELD.goal_height - FIELD.ball_radius
    assert precise.update((x, y, z), 0.0) is None
    assert precise.update((x + 1e-6, y, z), 0.02).kind == "goal"
    precise.reset()
    assert precise.update((x + 1e-6, -y - 1e-6, z), 0.04).kind == "out"
    precise.reset()
    assert precise.update((x + 1e-6, y, z + 1e-6), 0.06).kind == "out"

    ref = make_referee()
    # Inside the clearance band (half_length + ball_radius + margin = 5.13): no call yet.
    assert ref.update((5.10, 0.0, 0.11), 1.0) is None
    # Above the crossbar (z + ball_radius = 1.06 > 1.0): wide out, not a goal.
    over = ref.update((5.20, 0.0, 0.95), 2.0)
    assert over is not None and over.kind == "out" and over.detail == "goal_line_wide"

    # Clipping the post (abs(y) + goal_mouth_margin = 0.92 + 0.11 > 1.0): out, not a goal.
    post = make_referee().update((5.20, 0.92, 0.2), 1.0)
    assert post is not None and post.kind == "out" and post.detail == "goal_line_wide"


def test_goal_line_wide_awards_corner_or_goal_kick():
    # Defender (red, team 1) puts the ball out over +x goal line -> corner for blue (team 0).
    corner = make_referee(resolver=team_of).update((5.2, 2.2, 0.11), 1.0, last_touch=("red_1", 0.9))
    assert corner is not None
    assert corner.kind == "out"
    assert corner.restart == "corner"
    assert corner.restart_team == 0
    assert corner.restart_position == (FIELD.half_length, FIELD.half_width, FIELD.ball_radius)

    # Attacker (blue, team 0) puts it out over +x goal line -> goal kick for red (team 1).
    goal_kick = make_referee(resolver=team_of).update(
        (5.2, -2.2, 0.11), 1.0, last_touch=("blue_1", 0.9)
    )
    assert goal_kick is not None
    assert goal_kick.kind == "out"
    assert goal_kick.restart == "goal_kick"
    assert goal_kick.restart_team == 1
    assert goal_kick.restart_position[0] == pytest.approx(FIELD.half_length - FIELD.length * 0.12)
    assert goal_kick.restart_position[1] < 0

    # No recorded touch defaults to a goal kick for the defending side.
    no_touch = make_referee(resolver=team_of).update((-5.2, 2.0, 0.11), 1.0)
    assert no_touch is not None
    assert no_touch.restart == "goal_kick"
    assert no_touch.restart_team == 0


def test_touchline_throw_in_and_clamped_position():
    call = make_referee(resolver=team_of).update((6.5, -3.2, 0.11), 1.0, last_touch=("blue_1", 0.8))
    assert call is not None
    assert call.kind == "out"
    assert call.detail == "touch_line"
    assert call.restart == "throw_in"
    assert call.restart_team == 1
    assert call.restart_position == (FIELD.half_length, -FIELD.half_width, FIELD.ball_radius)

    unattributed = make_referee(resolver=team_of).update((1.0, 3.2, 0.11), 2.0)
    assert unattributed is not None and unattributed.restart_team is None


def test_latch_clears_inside_and_non_play_phase_suppresses_calls():
    ref = make_referee()
    assert ref.update((5.2, 0.0, 0.11), 0.5, phase="paused") is None
    first = ref.update((5.2, 0.0, 0.11), 1.0, phase="play")
    assert first is not None and first.kind == "goal"
    # Latched while remaining outside.
    assert ref.update((5.3, 0.0, 0.11), 1.1, phase="play") is None
    # Returning inside clears the latch.
    assert ref.update((4.0, 0.0, 0.11), 1.2, phase="play") is None
    second = ref.update((-5.2, 0.0, 0.11), 1.3, phase="play")
    assert second is not None and second.kind == "goal" and second.team == 1
    assert ref.last_call is second


def test_match_scores_red_goal_and_resumes_after_out():
    m = Match(Rules(7, 4, seconds=10))
    m.play()
    m.scene.place_ball((-3.65, 0.0, 0.11))
    call = m.step()
    assert call is not None and call.kind == "goal" and call.team == 1
    assert m.state.score == (0, 1)
    m.resume_after(call)
    assert m.scene.ball_position()[0] == pytest.approx(0.0)
