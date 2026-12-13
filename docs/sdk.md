# 球员 SDK 与环境接口

参赛程序负责策略、模型调用、工具适配和执行。DogCup 不查找外部仓库，不接受要执行的程序，也不依赖参赛者的判分函数。

| 使用者 | 公开入口 | 能力 |
| --- | --- | --- |
| 实时球员 | `from dogcup.sdk import Pilot` | 连接一个已存在的房间，独占一个席位 |
| 可移植策略 | `from dogcup.sdk import Player` | 只用 `seat`、`observe()`、`move()`、`stop()`、`get_image()` |
| 客户端步态 | `from dogcup.sdk.gait import run_gait` | 以单席本体状态运行选手自己的控制器 |
| 环境方 | `from dogcup.GameController import Match, Rules, observe` | 建场、步进、复位、按席过滤观测，时钟在 `match.state` |
| 评测方 | `from dogcup_research.evaluation import PushBallTrial` | [另装研究包](../research/README.md)后设置初态、推进锁步时间、读取独立判分 |

## 接入

默认安装包含仿真依赖。仅运行 [Pilot](../dogcup/sdk/client.py) 时，Python 3.11+ 和 `websockets>=15,<18` 即可。从仓库根目录构建 wheel 后，在单独的客户端环境中执行：

```sh
uv pip install 'websockets>=15,<18'
uv pip install --no-deps outputs/dist/dogcup-0.2.1-py3-none-any.whl
```

这是同一个 wheel，不是单独发布的精简包。`dogcup.robot` 步态协议另需 NumPy，`dogcup.sdk.example.Striker` 还需 Pillow。运行默认 `Walk` 和 `SmoothWalk` 示例建议正常安装主包。房间启动及 Python 示例见[使用手册](../README.md)。

`Pilot(url, "blue_1")` 使用不带主场密钥的普通地址。构造时入席，`with` 退出或 `close()` 断开。不能抢占人类或其他 SDK。房间每次请求续租 5 秒，断开或超时释放。开新局后必须重新创建 `Pilot`，不自动接管原席。

| 调用 | 行为 |
| --- | --- |
| `observe()` | 返回当前席位的数据包，不推进锁步时间 |
| `move(vx, vy=0, vyaw=0)` | 机身向前 `[-1,2]` m/s、向左 `[-1,1]` m/s、逆时针 `[-1,1]` rad/s |
| `stop()` | 撤销速度或关节指令。和 `move` 一样返回数据包，不等待机体静止 |
| `Pilot.joints(q_des, view=view)` | 可选。提交与推理源帧绑定的 12 个绝对关节角，单位 rad |
| `get_image(timeout=2.0, max_age_s=0.5)` | 返回满足帧龄的 JPEG 字节；不保证比上一次更新。`timeout` 是轮询预算，网络单次接收另有 3 秒超时 |

速度指令 250 ms 后失效。实时按墙钟、锁步按仿真时间计算；仅获取观测不会续发速度。无效速度会清零上一条指令并抛 `ValueError`。暂停、重开或复位可能使旧请求失效，先重新观测再决策。失席后 `Pilot` 抛 `RuntimeError`。不要重放上一局的指令。

`Move(vx, vy, vyaw)`、`StopMove()` 成功返回 `0`，`GetImageSample()` 返回 `(0, jpeg_bytes)`。仅复用 Go2 高层方法签名，异常仍会抛出。成功码不证明已停车。没有 DDS、硬件透传、物理急停或避障实现；真机端的权限、失联制动和姿态阈值须另行验证。

## 观测与帧龄

字段定义见 [dogcup.protocol](../dogcup/protocol.py)：`Observation` 是按席裁剪的观测，`PlayerPacket` 增加控制帧和规则，`RoomPacket` 再增加局次、租约和实时房间信息。`TypedDict` 供静态检查，不改变 JSON 表示。实时房间的状态响应含 `protocol_version: 1`；网页和 `Pilot` 也接受未提供版本的旧房间，遇到显式不兼容的版本会断开。预览和错误响应不属于状态包。

通用字段包括 `phase`、`score`（蓝、红）、`elapsed`、`tick`、`mode`、`rules`、`seat` 和 `self`。`self` 包含以初始朝向为轴的里程计、速度、高度、姿态、关节位置和速度。`full` 与 `partial` 的 `robots` 和 `ball` 使用场地坐标；`camera` 不含这两个键。三种模式的可见性见[观测表](../README.md#三种观测)。

实时房间的 `camera` 字段给出 `renderer`、`width`、`height`、`fovy_deg` 和机身安装参数 `x_m`、`z_m`、`pitch_deg`。`dogcup.sdk.focal_length(view["camera"])` 返回像素焦距。不要硬编码图像分辨率。

`full` 和 `partial` 的网页第一视角是浏览器从已过滤状态绘制的本地镜头，不是 SDK 相机样本；例如 `partial` 下被过滤掉的球不会出现在本地镜头。调用 `get_image()` 才请求主场前视图。`camera` 模式强制只用主场前视图，异步返回最新已完成帧，首帧可能缺失，重复轮询也可能拿到同一帧。

主场的 `three` 后端以私有页面渲染同一份 Three.js 场景，不向参赛页面开放场景快照，关闭运动插值和看台景深。`ray` 后端用 MuJoCo 射线生成简化图像。二者共享安装参数，但纹理、遮挡细节和分辨率可能不同。锁步环境固定使用 `ray`。

- `jpeg` 是 Base64；`image_tick` 是拍摄时的控制帧。跨局或换席后丢弃已缓存的帧号。
- `image_age_s = (tick - image_tick) × 0.02`，是仿真帧龄。暂停时不增加，不能用它估计网络延迟。
- `image_render_s` 是实时房间从取得渲染名额到发布图像的墙钟秒数，不含排队、传输和客户端推理。

自建客户端使用 `/ws` JSON 一问一答。先发 `{"op":"claim","seat":"blue_1","kind":"sdk"}`，再发 `{"op":"observe"}`。`move` 需携带最新响应的 `revision`、`lease` 和三元素 `v`。`stop`、`leave` 不需速度。错误响应含 `error`，不会附带新观测。完整交互见[客户端](../dogcup/sdk/client.py)和[房间](../dogcup/runtime/room.py)。

## 选手步态

主场须指定 `--allow-client-gaits`，默认关闭。参赛方在自己的进程中实现 [Gait](../dogcup/robot/gait.py)，每席一份实例。房间不接收 Python 代码、模型路径或权重。以下用 [SmoothWalk](../dogcup/sdk/example/gait.py) 演示；用自己的实现替换它即可：

```python
from dogcup.sdk import Pilot
from dogcup.sdk.example.gait import SmoothWalk
from dogcup.sdk.gait import run_gait

with Pilot("http://127.0.0.1:8799/", "red_1") as pilot:
    final = run_gait(pilot, SmoothWalk(), lambda view: (0.35, 0.0, 0.0))
    print(final["score"])
```

- `step(state: GaitState, command: Velocity) -> JointTarget`。`state` 只有 `sim_time`、`dof_pos`、`dof_vel`、`base_ang_vel`、`projected_gravity`，不含全局位置、绝对航向或球。`command` 为机身前向、左向和偏航速度。策略回调拿到本席允许的完整观测。
- `JointTarget(q_des)` 按 FL、FR、RL、RR 排列，每腿 hip、thigh、calf。主场只接受 12 个有限数，按 Go2 具名关节限位裁剪，响应 `joints_clipped` 表示是否发生裁剪。速度和关节控制互斥，撤销或失效后切回默认步态零速。
- 50 Hz 控制，`run_gait` 跳过重复帧，在首次运行、局次或租约变化、长间隔及过期后调用 `reset()`。关节目标从源观测起最多有效 5 个控制帧，同时受接收后 100 ms 墙钟上限约束。自建循环用 `pilot.joints(target.q_des, view=source)`，不要用更新后的观测给旧推理结果重新打时间戳。
- 原始 `joints` 请求携带 `seat`、`lease`、`revision`、`tick`、`q_des`。旧帧不能覆盖较新指令，`stop()` 后须等新一帧。遇 `stale_gait_frame`，SDK 抛 `StaleGaitFrame`，应重新观测、复位历史，再计算。换局失席须显式重新加入。

主场自己的 `--gait` 只替换默认 ONNX，沿用 [deploy.yaml](../dogcup/robot/assets/deploy.yaml) 的 45 → 12 输入输出、缩放和顺序，不是参赛者扩展接口。

## 锁步与判分

`PushBallTrial` 仅有蓝 1，固定前视观测。环境方将 `trial.player` 传给策略，自己调用 `trial.advance(seconds)`，以 20 ms 为单位向上取整。`trial.elapsed` 是仿真秒数。`observe()` 同步生成图像，帧龄为零；普通动作响应不附图。`trial.result()` 读取当前结果，不推进时间。进程内只区分接口，不是运行不可信代码的沙箱。

成功要求同时满足：实际触球，球沿初始朝向净推进至少 0.30 m，无出界和无效速度，显式停车或零速后连续 3 帧站立、平移速率低于 0.05 m/s 且偏航速率绝对值低于 0.1 rad/s。指令过期不计显式停车。

返回 `ok`、`failure` 和 `metrics`。失败原因依次为 `command_failed`、`out_of_bounds`、`stop_unconfirmed`、`goal_missed`。`touches` 是接触由无到有的段数，`ball_forward_m` 测量的是球，不是机体里程。
