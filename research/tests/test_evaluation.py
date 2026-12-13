import numpy as np
import pytest

from dogcup.sdk import Player
from dogcup.sdk.protocol import ZERO
from dogcup_research.evaluation import PushBallTrial


def test_ball_cannot_start_in_contact_with_a_rear_leg():
    with pytest.raises(ValueError, match="overlaps"):
        PushBallTrial(ball_xy=(-0.45, 0.14))


def test_invalid_velocity_cancels_the_previous_move():
    trial = PushBallTrial()
    for bad in (True, np.nan, "0.2", 10**400):
        trial.player.move(np.float32(0.4))
        with pytest.raises(ValueError):
            trial.player.move(bad)
        trial.advance(trial.period)
        assert trial._match.last_velocity[trial.player.seat] == ZERO
    assert trial.result()["metrics"]["command_errors"] == 4


def test_player_and_judge_are_separate():
    trial = PushBallTrial()
    player = trial.player
    assert isinstance(player, Player)
    assert not hasattr(player, "advance") and not hasattr(player, "result")
    view = player.observe()
    assert {"ball", "robots", "touches", "metrics"}.isdisjoint(view)
    assert view["image_tick"] == 0 and view["image_age_s"] == 0
    assert player.GetImageSample()[1].startswith(b"\xff\xd8")
    assert player.Move(0.35, 0, 0) == 0
    trial.advance(0.3)
    assert trial._match.last_velocity[player.seat] == ZERO
    assert not trial.result()["metrics"]["stop_confirmed"]
    assert player.StopMove() == 0
    assert trial.result()["failure"] == "stop_unconfirmed"
    trial.advance(1)
    assert trial.result()["failure"] == "goal_missed"
    assert trial.elapsed == 1.3


def test_measured_progress_and_stop():
    trial = PushBallTrial(ball_xy=(2.16, 0))
    for _ in range(41):
        trial.player.move(0.8)
        trial.advance(0.1)
    assert trial.result()["metrics"]["touches"] > 0
    trial.player.stop()
    assert trial.result()["failure"] == "stop_unconfirmed"
    for _ in range(100):
        trial.advance(trial.period)
        if trial.result()["metrics"]["stop_confirmed"]:
            break
    result = trial.result()
    assert result["ok"] and result["metrics"]["ball_forward_m"] >= 0.30


def test_no_free_progress_or_ignored_errors():
    trial = PushBallTrial()
    trial.player.stop()
    trial.advance(0.2)
    trial._match.scene.place_ball((0.5, 0, 0.11))
    assert trial.result()["failure"] == "goal_missed"  # Ball moved without contact.
    trial._match.scene.place_ball((0.5, 3.2, 0.11))
    trial.advance(trial.period)
    assert trial.result()["failure"] == "out_of_bounds"
    with pytest.raises(ValueError):
        trial.player.move(9)
    assert trial.result()["failure"] == "command_failed"


def test_trial_bounds_invalid_advance_and_timeout():
    with pytest.raises(ValueError, match="inside the pitch"):
        PushBallTrial(ball_xy=(20.0, 0.0))

    trial = PushBallTrial(seconds=1)
    for bad in (-0.1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            trial.advance(bad)

    trial.advance(1.0)
    with pytest.raises(RuntimeError, match="Trial ended"):
        trial.advance(trial.period)
    with pytest.raises(ValueError, match="Trial ended"):
        trial.player.move(0.2)


def test_trial_goal_does_not_replace_push_or_stop_requirements():
    trial = PushBallTrial()
    trial._match.scene.place_ball((4.65, 0, 0.11))
    trial.advance(trial.period)
    assert trial.player.observe()["score"] == (1, 0)
    assert trial.result()["failure"] == "stop_unconfirmed"
    trial.player.stop()
    trial.advance(0.2)
    assert trial.result()["failure"] == "goal_missed"
