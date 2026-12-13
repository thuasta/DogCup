# DogCup

Go2 专用的本机 MuJoCo 足球场。默认 9 × 6 m、1 对 1、180 秒，全状态。打开主场后直接点「开球」，你控制蓝 1，红 1 使用示例 SDK 策略。

![比赛设置与 Go2 跟随视角](docs/images/setup.png)

## 开赛

本机已有环境，双击 [play.command](play.command) 或执行 `.venv/bin/dogcup --open`。每次启动是一个独立房间，随机分配端口；`Ctrl+C` 关闭前台进程。需要重建环境时，在项目根目录：

```sh
uv venv --python 3.12
uv pip install -e '.[dev,train,unilab]'
.venv/bin/dogcup --open
```

只比赛可装 `uv pip install -e .`，不需要 Torch、ROS、DDS、上游仓库、Node 或在线模型下载。用支持 WebGL 2 的浏览器。主场链接含 `#host=...`，不要转发；面板右上角显示器按钮复制不含密钥的普通本机链接。服务只监听 `127.0.0.1`，可用另一个浏览器标签页或本机 SDK 加入，不开放局域网。

- 长 3 到 150 m、宽 2 到 150 m，支持小数；两队分别 0 到 11 席，至少一席。自动检查开球站位间距。支持单机练习、非对称比赛，时长 1 到 86400 秒。
- 改设置时预览初始阵型，不动当前对局。点「开新局」才替换，旧席位全部释放，外部程序须重新入席。暂停、继续和「重新开球」保留比分与已用时间。终场再开一局会清零。
- `W/S` 前后，`A/D` 横移，`Q/E` 或左右键转向，左 `Shift` 加速，空格撤销移动指令。触屏用摇杆和转向按钮。鼠标拖动环视、滚轮缩放、双击复位；右下角切换跟随、全场、前视图。失焦会清空输入。停发速度不等于机械瞬间静止。
- 可直接接管示例，不能抢占真人或外部 SDK。被接管后离席的 Go2 原地待命，不自动交还示例。想让所有无人席空置，关闭「示例 SDK 自动补位」。

```sh
.venv/bin/dogcup --open --port 8799 --length 12.5 --width 8 --blue 2 --red 3 --mode partial
.venv/bin/dogcup --play --empty --blue 1 --red 0 --mode camera --seconds 60
```

## 三种观测

| 全局设置 | 每席收到的数据 | 未入席 |
| --- | --- | --- |
| `full` 全状态 | 全部 Go2 浮基、关节和速度，以及足球位姿和速度 | 可观赛 |
| `partial` 部分观测 | 自身状态和通过前视锥、8 m 距离及 MuJoCo 遮挡检测的目标中心。看不见的球为 `null`，其他不可见席位从 `robots` 省略 | 只见赛况与名单 |
| `camera` 摄像头 | 320 × 180 前视 JPEG、相机参数和自身里程计、姿态、关节，不发 `robots` 或 `ball` | 只见赛况与名单 |

过滤发生在服务端，切换镜头不能恢复被过滤的三维状态。实时房间的三种模式都有时钟、比分、规则和名单。部分观测返回可见目标的精确状态，不模拟检测噪声。[前视相机](docs/images/camera.png) 使用 MuJoCo 几何生成合成画面，球为绿色；跟随画面使用足球纹理。里程计以开球位置和朝向为原点，不模拟真机定位漂移。

## SDK

只接入球员时用 `dogcup.sdk`。实时房间使用 `Pilot`，本地锁步评测使用同一套 `Player` 方法。参赛方负责加载和执行自己的程序；DogCup 提供席位、环境控制和独立判分，不导入参赛方的代码。详见[球员接口、帧龄和迁移说明](docs/sdk.md)。

以已开球的 `--port 8799` 房间为例，使用不含主场密钥的地址：

```python
import time
from dogcup.sdk import Pilot

with Pilot("http://127.0.0.1:8799/", "red_1") as pilot:
    for _ in range(20):
        view = pilot.observe()
        if view["phase"] != "play":
            break
        pilot.move(0.35, 0.0, 0.0)
        time.sleep(0.05)
    pilot.stop()
    jpeg = pilot.get_image()
```

外部示例：`.venv/bin/python examples/striker.py http://127.0.0.1:8799/ red_1`。它和内置示例使用同一份 [Striker](dogcup/players/striker.py)，只读球员可见信息。

## 独立评测

环境方创建 [PushBallTrial](dogcup/evaluation/push_ball.py)，只将 `player` 交给策略。下例展示一次指令、停车与读分，不是通关策略：

```python
from dogcup.evaluation import PushBallTrial

trial = PushBallTrial(ball_xy=(0.90, 0.12))
player = trial.player
view = player.observe()
player.move(0.35)
trial.advance(0.1)
player.stop()
trial.advance(0.4)
print(trial.result())
```

`ball_xy` 是相对起点的前向、左向距离（米）。判分依据真实接触、球沿初始朝向的净推进、出界、指令错误和停车状态，不使用参赛方报告的结果。[验收记录](docs/verification.md) 包含轨迹重放和相机基准。

## 技能训练

[SkillEnv](dogcup/learning/env.py) 是单前锋 Gymnasium 环境。`approach` 接近到 0.55 m、`push` 触球后净推进 0.30 m、`score` 触球后攻入正 x 球门。随机球位支持 `reset(seed=...)`，`options={"ball_xy": (x,y)}` 用球场坐标。`delay` 按策略步计，`noise` 是归一化动作的高斯标准差。倒地或出界终止，不自动扶起。

```python
from dogcup.learning import SkillEnv
env = SkillEnv(task="push", mode="camera", control="velocity", delay=1, noise=.01)
obs, info = env.reset(seed=42)
obs, reward, terminated, truncated, info = env.step([.2, 0., 0.])
env.close()
```

- `velocity` 为 3 维归一化速度，默认每 5 个控制周期更新；`joints` 为 12 维 `DEFAULT + SCALE * action`，默认 50 Hz，只能在离线环境使用。顺序 FL、FR、RL、RR，每腿 hip、thigh、calf。命令限制为 `[-1,1]`。
- [dogcup.sdk.features](dogcup/sdk/features.py) 的 `encode(view)` 可直接复用到 SDK。前 33 维是本体；全状态和部分观测技能再加一个可见标记及球相对位置和速度，共 38 维。相机技能拼接 64 × 36 RGB 的 CHW 扁平像素，共 6945 维。裁判真值只用于奖励和判定。
- [dogcup.integrations.unilab.make_env](dogcup/integrations/unilab.py) 实现 UniLab 1.6.7 `EnvProtocol`，使用 CPU Torch 批量输入输出、选择性重置、自动重置及 `final_observation`。内部顺序推进独立 MuJoCo 场景，并非原生 GPU 批仿真。不需要安装 `unilab[mujoco]`。

```sh
.venv/bin/python examples/learn.py --mode partial --task approach --envs 2 --steps 16 --updates 1
.venv/bin/dogcup --port 8799 --mode partial --empty --blue 1 --red 0 --open
```

在另一个终端执行 `.venv/bin/python examples/learn.py --url http://127.0.0.1:8799/ --seat blue_1`，主场选择「不入席」开球。训练示例用 UniLab 的 `RslRlVecEnvAdapter` 采样并做小型策略梯度更新，输出 `outputs/learning/actor.pt`。这是验证训练接口的速度策略，不是可替换行走控制器的权重。`--gait` 只接受与 [deploy.yaml](dogcup/robot/assets/deploy.yaml) 顺序、缩放和 45 → 12 契约一致的 ONNX。

## 目录与边界

| 目录 | 职责 |
| --- | --- |
| `dogcup/sdk`、`dogcup/players` | 球员接口、特征编码与只用公开观测的示例策略 |
| `dogcup/engine` | 规则、时钟、观测过滤、裁判和同步步进 |
| `dogcup/simulation`、`dogcup/robot` | MuJoCo 场景、触球和相机；Go2 模型、步态及资产 |
| `dogcup/runtime`、`dogcup/web` | 实时房间、席位、取帧、传输与本机面板 |
| `dogcup/evaluation`、`dogcup/learning`、`dogcup/integrations` | 独立评测、技能环境与可选训练框架适配 |
| `examples`、`tools`、`tests`、`docs` | 接入示例、离线工具、测试与文档。生成物统一放在本地 `outputs/` |

比赛、训练和评测共用 [Match.step](dogcup/engine/match.py)。物理步长 2 ms，步态控制周期 20 ms。`step` 返回判决时保留过线瞬间供离线计分；连续比赛用 `resume_after(call)` 复位。单段计时，进球重开，界外按判罚摆球后自由继续，不限制定位球专属开球权。仅交互局会在倒地或跑出过久且出生点空闲时复位。大阵容尤其全员摄像头时可能慢于实时，时钟按仿真时间推进。

基于 `robocup_mujoco` 的 `feature/touchline-game` 快照 `f05bbfb`。只有人类和 SDK 两种比赛入口，无 ROS 桥接或硬件透传。来源及使用限制见[资产说明](THIRD_PARTY_NOTICES.md)。
