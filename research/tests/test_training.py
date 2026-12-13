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
