# DogCup Research

`dogcup-research` 是独立 Python 包，依赖 `dogcup>=0.2.0`。从仓库根目录选择一条安装命令：只用锁步评测选第一条，Gymnasium 技能环境选 `train`，包含 UniLab 和 Torch 的完整示例选 `unilab`。

```sh
uv pip install -e . -e ./research
uv pip install -e . -e './research[train]'
uv pip install -e . -e './research[unilab]'
```

## 独立评测

环境方创建 [PushBallTrial](dogcup_research/evaluation/push_ball.py)，只把 `player` 交给策略。以下仅演示操作和读分，不是通关策略：

```python
from dogcup_research.evaluation import PushBallTrial

trial = PushBallTrial(ball_xy=(0.90, 0.12))
player = trial.player
view = player.observe()
player.move(0.35)
trial.advance(0.1)
player.stop()
trial.advance(0.4)
print(trial.result())
```

`ball_xy` 为相对起点的前向、左向距离（米）。[判分](../docs/sdk.md#锁步与判分)依据触球、球净推进、出界、指令错误和停车状态，不调用参赛者的判分函数。

## 技能训练

[SkillEnv](dogcup_research/learning/env.py) 是单前锋 Gymnasium 环境。`approach` 接近到 0.55 m、`push` 触球后净推进 0.30 m、`score` 触球后攻入正 x 球门。`reset(seed=...)` 可复现随机球位，`options={"ball_xy": (x,y)}` 用球场坐标。`delay` 按策略步计，`noise` 为归一化动作的高斯标准差。倒地或出界终止。

```python
from dogcup_research.learning import SkillEnv

env = SkillEnv(task="push", mode="camera", control="velocity", delay=1, noise=0.01)
obs, info = env.reset(seed=42)
obs, reward, terminated, truncated, info = env.step([0.2, 0.0, 0.0])
env.close()
```

- `velocity` 是 3 维归一化速度，默认每 5 个控制周期更新；`joints` 为 12 维 `DEFAULT + SCALE * action`，默认 50 Hz。顺序 FL、FR、RL、RR，每腿 hip、thigh、calf，动作限制 `[-1,1]`。实时 [SDK 步态](../docs/sdk.md#选手步态) 接收绝对关节角，不是归一化动作。
- [encode(view)](dogcup_research/features.py) 也可在外部 SDK 进程复用。前 33 维为本体信息，`full` 和 `partial` 加球可见标记、相对位置和速度，共 38 维。相机技能拼接 64 × 36 RGB 的 CHW 扁平像素，共 6945 维。裁判真值只用于奖励和判定。
- 锁步评测和训练均使用同步 `ray` 相机。部署相机策略时需注意 `three` 的黑白球、纹理和光照不同；需要相同视觉输入时用 `--camera-renderer ray`。
- [make_env](dogcup_research/integrations/unilab.py) 实现 UniLab 1.6.7 `EnvProtocol`，支持 CPU Torch 批量输入输出、选择性重置、自动重置和 `final_observation`。内部顺序推进独立 MuJoCo 场景，不是 GPU 批仿真。

```sh
.venv/bin/python research/examples/learn.py --mode partial --task approach --envs 2 --steps 16 --updates 1
.venv/bin/dogcup --port 8799 --mode partial --empty --blue 1 --red 0 --open
```

在另一个终端执行 `.venv/bin/python research/examples/learn.py --url http://127.0.0.1:8799/ --seat blue_1`，主场选择「不入席」开球。示例用 `RslRlVecEnvAdapter` 采样并做一次策略梯度更新，输出 `outputs/learning/actor.pt`。这是速度策略，不是 `--gait` 的 ONNX 步态权重。
