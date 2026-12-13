# DogCup

Go2 专用的本机 MuJoCo 足球场。默认 9 × 6 m、1 对 1、180 秒，全状态。打开主场后直接点「开球」，你控制蓝 1，红 1 使用示例 SDK 策略。

![比赛设置与 Go2 跟随视角](proof/setup.png)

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

过滤发生在服务端，切换镜头不能获得被过滤的三维状态。三种模式均有比赛时钟、比分、规则和名单。部分观测是可见目标的精确状态，不是带噪检测器。相机是从 MuJoCo 当前几何射线生成的合成画面，球为绿色以兼容 AgenticCyberdog；跟随画面使用足球纹理。里程计以开球位置和朝向为原点，不是真机定位误差模型。`jpeg` 为 Base64，异步首帧可能尚未返回，按 `image_tick` / `image_age_s` 判别新鲜度。

## SDK

`Pilot` 只依赖 `websockets`；不传主场密钥。以一个显式指定了 `--port 8799` 的房间为例：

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

外部示例：`.venv/bin/python examples/striker.py http://127.0.0.1:8799/ red_1`。它和内置示例使用同一份 [Striker](dogcup/pilot.py)，只读球员可见信息。策略负责追球，没有吸球、瞬移射门或保证进球的逻辑。

`vx` 向前，`vy` 向左，单位 m/s；`vyaw` 逆时针，单位 rad/s。仿真范围依次为 `[-1,2]`、`[-1,1]`、`[-1,1]`。指令 250 ms 失效，无请求 5 秒释放席位；断开直接释放。局次、占席令牌防止旧指令跨暂停、复位或换席生效。协议是本项目的 `/ws` JSON 请求/响应，非上游 Pilot 的二进制兼容实现。

**真机边界：** [Pilot](dogcup/sdk.py) 同时提供 `Move(vx,vy,vyaw)`、`StopMove()`、`GetImageSample()`，用于替换依赖 Go2 高层 Sport/Video 调用的仿真端。成功码仅表示接受请求；错误会抛异常。没有硬件透传、开机、DDS、避障或物理急停。本项目不验证实机安全；不要把仿真速度范围、姿态阈值、相机内参或关节目标直接用于真机。实机迁移需要单独核验遥控器优先级、失联制动、停车观测和避障状态。

## AgenticDog 评测

默认读取相邻 `../AgenticCyberdog/code`，也可传 `--repo`。单个蓝 1 在仿真中从静止站立开始。复用上游 `Core.call`、`check_program`、`execute`、`feedback_step` 和 `judge`。默认执行上游 Go2 视觉反馈模板，不调用在线大模型。可用 `--program` 指定已有 `push_ball` 技能 JSON 或步骤数组。`--ball` 是相对起点的前向和左向米数。

```sh
.venv/bin/python examples/agentic_eval.py --ball .9 .12 --out .run/left
.venv/bin/python examples/agentic_eval.py --ball .9 0 --out .run/center
```

候选程序只用工具返回的图像和状态；独立裁判要求实际触球、球沿初始朝向净推进至少 0.30 m、没有出界、动作无错误且确认停车。不是用机器狗走过的里程当作球位移。写入 `result.json`、调用记录和 JPEG；成功退出码 0，未达标为 1。当前正前方样例会未达标，详见[验收记录](proof/README.md)。

上游按 `minepilot` 标签选择行走工具和停车等待窗口，因此保留该兼容标签，实际 `engine=DogCup`、`profile=dogcup-go2`。`pack_sha256` 指向此处的模型清单，并非 MinePilot 包哈希。遥控器、电量和避障开关只是仿真接口占位。评测采用锁步时间，不覆盖网络抖动、真机传感器、真实避障或断连制动。

## 技能训练

[SkillEnv](dogcup/training.py) 是单前锋 Gymnasium 环境。`approach` 接近到 0.55 m、`push` 触球后净推进 0.30 m、`score` 触球后攻入正 x 球门。随机球位支持 `reset(seed=...)`，`options={"ball_xy": (x,y)}` 用球场坐标。`delay` 按策略步计，`noise` 是归一化动作的高斯标准差。倒地或出界终止，不自动扶起。

```python
from dogcup.training import SkillEnv
env = SkillEnv(task="push", mode="camera", control="velocity", delay=1, noise=.01)
obs, info = env.reset(seed=42)
obs, reward, terminated, truncated, info = env.step([.2, 0., 0.])
env.close()
```

- `velocity` 为 3 维归一化速度，默认每 5 个控制周期更新；`joints` 为 12 维 `DEFAULT + SCALE * action`，默认 50 Hz，只能在离线环境使用。顺序 FL、FR、RL、RR，每腿 hip、thigh、calf。命令限制为 `[-1,1]`。
- `encode(view)` 可直接复用到 SDK。前 33 维是本体；全状态和部分观测技能再加一个可见标记及球相对位置和速度，共 38 维。相机技能拼接 64 × 36 RGB 的 CHW 扁平像素，共 6945 维。裁判真值只用于奖励和判定。
- [make_env](dogcup/unilab.py) 实现 UniLab 1.6.7 `EnvProtocol`，使用 CPU Torch 批量输入输出、选择性重置、自动重置及 `final_observation`。内部顺序推进独立 MuJoCo 场景，并非原生 GPU 批仿真。不需要安装 `unilab[mujoco]`，那个后端和本项目的 MuJoCo 固定版本不同。

```sh
.venv/bin/python examples/learn.py --mode partial --task approach --envs 2 --steps 16 --updates 1
.venv/bin/dogcup --port 8799 --mode partial --empty --blue 1 --red 0 --open
```

在另一个终端执行 `.venv/bin/python examples/learn.py --url http://127.0.0.1:8799/ --seat blue_1`，主场选择「不入席」开球。训练示例用 UniLab 的 `RslRlVecEnvAdapter` 采样并做小型策略梯度更新，输出 `.run/actor.pt`。这是验证训练接口的速度策略，不是可替换行走控制器的权重。`--gait` 只接受与 [deploy.yaml](dogcup/assets/deploy.yaml) 顺序、缩放和 45 → 12 契约一致的 ONNX，不能直接使用额外带步态相位的策略。

## 实现与限制

基于 `robocup_mujoco` 的 `feature/touchline-game` 快照 `f05bbfb`，保留 `_core` 中的比赛状态机、裁判、独占控制、场景和触球归属。上游分开的比赛菜单、裁判台和场次配置在此合并为一个本机面板。仅保留人类和 SDK 两种比赛入口，没有 `ros_bridge`、其他机器人资产或 Brain 进程。第三方来源见[资产说明](THIRD_PARTY_NOTICES.md)。

物理、训练和评测都走 [Match.step](dogcup/match.py)。所有机体、球和门框共享同一世界，物理步长 2 ms，步态控制周期 20 ms。`step` 返回裁判判决时保留过线瞬间供离线计分；连续比赛用 `resume_after(call)` 复位。不是完整官方赛制：单段计时，进球重开，界外按判罚摆球后自由继续，未限制定位球专属开球权。仅交互局会在倒地或跑出过久且出生点空闲时复位。大阵容尤其全员摄像头时，物理和取图可能慢于实时，比赛时钟按仿真时间推进。
