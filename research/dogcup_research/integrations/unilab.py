"""UniLab tensor contract over a small CPU batch of independent MuJoCo matches."""

from types import SimpleNamespace

import numpy as np
import torch
from unilab.base.torch_env import TorchEnvState

from dogcup_research.learning import SkillEnv


class VectorSkills:
    produces_completion_receipts = False
    play_capabilities = SimpleNamespace(supports_physics_state_playback=False)
    device = torch.device("cpu")

    def __init__(self, num_envs, *, seed=0, **options):
        if num_envs < 1:
            raise ValueError("Expected at least one environment")
        self.num_envs = num_envs
        self.seed = seed
        self.envs = [SkillEnv(**options) for _ in range(num_envs)]
        first = self.envs[0]
        self.cfg = SimpleNamespace(max_episode_seconds=first.match.rules.seconds, ctrl_dt=first.ctrl_dt)
        self.observation_space, self.action_space = first.observation_space, first.action_space
        self.obs_groups_spec = {"obs": self.observation_space.shape[0]}
        self.state = None
        self.rows = np.empty((num_envs, self.obs_groups_spec["obs"]), np.float32)

    def _obs(self):
        return {"obs": torch.from_numpy(self.rows.copy())}

    def init_state(self):
        self.reset()
        return self.state

    def reset(self, env_ids=None):
        if env_ids is None:
            ids = range(self.num_envs)
        else:
            if self.state is None:
                raise RuntimeError("Call init_state before a selective reset")
            if (
                env_ids.device != self.device
                or env_ids.ndim != 1
                or env_ids.dtype not in (torch.int32, torch.int64)
                or (env_ids < 0).any()
                or (env_ids >= self.num_envs).any()
            ):
                raise ValueError("Expected one-dimensional CPU row indices")
            ids = env_ids.tolist()
        for i in ids:
            self.rows[i] = self.envs[i].reset(seed=self.seed + i if self.state is None else None)[0]
        zero = torch.zeros(self.num_envs)
        self.state = TorchEnvState(self._obs(), zero, zero.bool(), zero.bool(), {})
        return self.state.obs, self.state.info

    def step(self, actions):
        if self.state is None:
            raise RuntimeError("Call init_state first")
        if (
            actions.device != self.device
            or actions.dtype != torch.float32
            or not actions.is_contiguous()
            or actions.shape != (self.num_envs, *self.action_space.shape)
            or not actions.isfinite().all()
        ):
            raise ValueError("Expected a finite contiguous CPU float32 action batch")
        batch = actions.detach().clamp(-1, 1).numpy()
        transitions = [env.step(a) for env, a in zip(self.envs, batch)]
        obs, reward, terminated, truncated, info = zip(*transitions)
        self.rows[:] = np.stack(obs)
        done = np.flatnonzero(np.logical_or(terminated, truncated))
        final = self._obs() if len(done) else None
        for i in done:
            self.rows[i] = self.envs[i].reset()[0]
        self.state = TorchEnvState(
            self._obs(),
            torch.tensor(reward, dtype=torch.float32),
            torch.tensor(terminated),
            torch.tensor(truncated),
            {"success": torch.tensor([x["success"] for x in info])},
            final,
        )
        return self.state

    def set_nan_guard(self, guard):
        if guard is not None:
            raise NotImplementedError("This CPU adapter does not implement UniLab backend dumps")

    def close(self):
        for env in self.envs:
            env.close()


def make_env(num_envs, overrides=None):
    return VectorSkills(num_envs, **(overrides or {}))
