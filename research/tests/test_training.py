import numpy as np
import pytest

pytest.importorskip("gymnasium")
from dogcup_research.learning import SkillEnv


def test_actor_filter_delay_and_seed():
    partial = SkillEnv(mode="partial", delay=1)
    start = partial.reset(seed=19)[0]
    np.testing.assert_array_equal(start, partial.reset(seed=19)[0])
    assert start.shape == (38,) and start[33] == 1.0
    partial.match.scene.place_ball((-3.0, 0.0, 0.11))
    obs = partial.step([1, 0, 0])[0]
    assert not obs[33:].any() and partial.match.last_velocity["blue_1"] == (0.0, 0.0, 0.0)
    partial.step([0, 0, 0])
    assert partial.match.last_velocity["blue_1"] == (2.0, 0.0, 0.0)
    cam = SkillEnv(mode="camera", control="joints")
    assert cam.reset(seed=19)[0].shape == (33 + 64 * 36 * 3,)
    assert cam.action_space.shape == (12,)
    assert cam.step(np.zeros(12))[0][33:].std() > 0.01


def test_push_requires_contact_and_world_progress():
    env = SkillEnv()
    env.reset(options={"ball_xy": (0.0, 0.0)})
    env.match.scene.place_ball((0.4, 0.0, 0.11))
    assert not env.step([0, 0, 0])[4]["success"]
    env.reset(options={"ball_xy": (0.0, 0.0)})
    for _ in range(60):
        _, _, terminated, truncated, info = env.step([0.4, 0, 0])
        if terminated or truncated:
            break
    assert env.match.touches["blue_1"] and info["success"]


@pytest.mark.parametrize("touch", [False, True])
def test_score_requires_contact_and_goal(touch):
    env = SkillEnv(task="score", mode="full")
    env.reset(options={"ball_xy": (0, 0)})
    if touch:
        for _ in range(41):
            assert not env.step([0.4, 0, 0])[2]
        assert env.match.touches["blue_1"] > 0
    env.match.scene.place_ball((4.65, 0, 0.11))
    _, _, terminated, truncated, info = env.step([0, 0, 0])
    assert env.match.state.score == (1, 0)
    assert terminated and not truncated and info["success"] is touch


def test_seeded_noise_and_fall_termination():
    env = SkillEnv(noise=0.1, repeat=1)

    def sample():
        env.reset(seed=42)
        env.step([0, 0, 0])
        return env.match.last_velocity["blue_1"]

    assert sample() == sample() != (0, 0, 0)
    env.match.scene.data.qpos[3:7] = (0, 1, 0, 0)
    _, reward, terminated, truncated, info = env.step([0, 0, 0])
    assert terminated and not truncated and not info["success"] and reward < 0


def test_tensor_contract_selective_reset_and_timeout():
    pytest.importorskip("unilab")
    import torch
    from unilab.base.contracts import EnvProtocol
    from unilab.base.contracts.probe import probe_env_contract

    from dogcup_research.integrations.unilab import make_env

    probe = probe_env_contract(make_env)
    assert (probe.obs_dim, probe.action_dim, probe.produces_completion_receipts) == (38, 3, False)
    env = make_env(2, {"seconds": 1, "repeat": 25})
    assert isinstance(env, EnvProtocol) and env.state is None
    first = env.init_state().obs["obs"]
    saved = first.clone()
    zero = torch.zeros(2, 3)
    mid = env.step(zero).obs["obs"]
    reset, _ = env.reset(torch.tensor([0]))
    assert torch.equal(reset["obs"][1], mid[1])
    assert not torch.equal(reset["obs"][0], mid[0])
    result = env.step(zero)
    assert result.truncated.tolist() == [False, True]
    assert not result.terminated.any()
    assert not torch.equal(result.obs["obs"][1], result.final_observation["obs"][1])
    assert torch.equal(first, saved)
    env.close()


def test_skill_env_lifecycle_validation_and_tasks():
    import gymnasium as gym

    from dogcup_research.features import encode

    env = SkillEnv(task="approach", mode="full")
    with pytest.raises(gym.error.ResetNeeded):
        env.step([0.0, 0.0, 0.0])

    with pytest.raises(ValueError, match="inside the field"):
        env.reset(options={"ball_xy": (99.0, 0.0)})
    with pytest.raises(ValueError, match="clear of the Go2"):
        start = env.match.plants["blue_1"].body_position()
        env.reset(options={"ball_xy": (start[0] + 0.1, start[1])})

    env.reset(options={"ball_xy": (0.0, 0.0)})
    # Place ball within approach threshold (0.55 m) and confirm success terminates episode.
    bx, by, _ = env.match.plants["blue_1"].body_position()
    env.match.scene.place_ball((bx + 0.45, by, 0.11))
    _, reward, terminated, truncated, info = env.step([0.0, 0.0, 0.0])
    assert terminated and not truncated and info["success"] and reward > 0
    with pytest.raises(gym.error.ResetNeeded):
        env.step([0.0, 0.0, 0.0])

    # Verify red-seat coordinate rotation in features.encode.
    base_self = {
        "position_m": [0.0, 0.0],
        "height_m": 0.3,
        "velocity_mps": [0.0, 0.0],
        "yaw_rate_rad_s": 0.0,
        "rpy_rad": [0.0, 0.0, 0.0],
        "joints": [0.0] * 12,
        "rates": [0.0] * 12,
    }
    red_view = {
        "mode": "full",
        "seat": "red_1",
        "self": base_self,
        "robots": {"red_1": {"q": [2.0, 0.0, 0.3, 0, 0, 0, 1], "v": [0.0] * 6}},
        "ball": {"q": [1.0, 0.5, 0.11, 1, 0, 0, 0], "v": [-1.0, 0.0, 0.0, 0, 0, 0]},
    }
    encoded = encode(red_view)
    # Red faces -x: ball at (1.0, 0.5) relative to (2.0, 0.0) is +1.0 forward and -0.5 left.
    assert encoded[33] == 1.0
    np.testing.assert_allclose(encoded[34:36], [1.0, -0.5], atol=1e-5)
    np.testing.assert_allclose(encoded[36:38], [1.0, 0.0], atol=1e-5)
