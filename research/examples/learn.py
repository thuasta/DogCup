"""Small CPU policy-gradient example. The checkpoint is a velocity policy, not a gait."""

import argparse
import time
from pathlib import Path

import torch
from torch import nn

from dogcup.sdk import Pilot
from dogcup_research.features import decode_velocity, encode


def actor(dim):
    return nn.Sequential(nn.Linear(dim, 64), nn.Tanh(), nn.Linear(64, 3))


def train(args):
    from unilab.base.contracts import EnvProtocol
    from unilab.base.contracts.probe import probe_env_contract
    from unilab.rl.adapters.rsl_rl.vec_env import RslRlVecEnvAdapter

    from dogcup_research.integrations.unilab import make_env

    options = {"task": args.task, "mode": args.mode, "seed": args.seed, "seconds": 6}
    probe = probe_env_contract(make_env, options)
    source = make_env(args.envs, options)
    assert isinstance(source, EnvProtocol)
    env = RslRlVecEnvAdapter(source)
    print(probe)
    try:
        policy = actor(probe.obs_dim)
        optimizer = torch.optim.Adam(policy.parameters(), lr=0.003)
        obs = env.get_observations()["actor"]
        for update in range(args.updates):
            logps, rewards, dones = [], [], []
            for _ in range(args.steps):
                dist = torch.distributions.Normal(policy(obs), 0.45)
                raw = dist.sample()
                logps.append(dist.log_prob(raw).sum(-1))
                data, reward, done, _ = env.step(raw.tanh())
                obs = data["actor"]
                rewards.append(reward)
                dones.append(done)
            returns = torch.zeros_like(torch.stack(rewards))
            future = 0.0
            for i in reversed(range(len(dones))):
                future = rewards[i] + 0.97 * future * (~dones[i])
                returns[i] = future
            advantage = (returns - returns.mean()) / (returns.std(unbiased=False) + 1e-6)
            loss = -(torch.stack(logps) * advantage).mean()
            optimizer.zero_grad()
            loss.backward()
            norm = nn.utils.clip_grad_norm_(policy.parameters(), 1.0, error_if_nonfinite=True)
            optimizer.step()
            print(
                f"update={update + 1} reward={torch.stack(rewards).sum(0).mean():.5f} grad={norm:.5f}"
            )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        torch.save(
            {
                "weights": policy.state_dict(),
                "mode": args.mode,
                "dim": probe.obs_dim,
                "task": args.task,
            },
            args.output,
        )
        print(args.output)
    finally:
        env.close()


@torch.no_grad()
def play(args):
    checkpoint = torch.load(args.output, map_location="cpu", weights_only=True)
    policy = actor(checkpoint["dim"])
    policy.load_state_dict(checkpoint["weights"])
    with Pilot(args.url, args.seat) as pilot:
        sent = 0
        while True:
            view = pilot.observe()
            if view["mode"] != checkpoint["mode"]:
                raise ValueError(f"Start a {checkpoint['mode']} match first")
            if view["phase"] == "finished":
                print(f"score={view['score']} commands={sent}")
                break
            if view["phase"] == "play" and (
                view["mode"] != "camera" or view.get("image_age_s", 1) < 0.4
            ):
                action = policy(torch.from_numpy(encode(view))).tanh()
                try:
                    pilot.move(*decode_velocity(action.numpy()).tolist())
                    sent += 1
                except ValueError:
                    new = pilot.observe()
                    if (view["revision"], view["lease"]) == (new["revision"], new["lease"]):
                        raise
            time.sleep(0.1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("partial", "full", "camera"), default="partial")
    parser.add_argument("--task", choices=("push", "approach", "score"), default="approach")
    parser.add_argument("--envs", type=int, default=2)
    parser.add_argument("--steps", type=int, default=16)
    parser.add_argument("--updates", type=int, default=1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, default=Path("outputs/learning/actor.pt"))
    parser.add_argument("--url", help="Play the saved policy instead of training")
    parser.add_argument("--seat", default="blue_1")
    args = parser.parse_args()
    torch.manual_seed(args.seed)
    torch.set_num_threads(1)
    if args.url:
        play(args)
    else:
        train(args)
