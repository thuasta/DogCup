# 球员 SDK 与环境接口

参赛程序负责策略、模型调用、工具适配和执行。DogCup 不查找外部仓库，不接受要执行的程序，也不依赖参赛者的判分函数。

| 使用者 | 公开入口 | 能力 |
| --- | --- | --- |
| 实时球员 | `from dogcup.sdk import Pilot` | 连接一个已存在的房间，独占一个席位 |
| 可移植策略 | `from dogcup.sdk import Player` | 只用 `seat`、`observe()`、`move()`、`stop()`、`get_image()` |
| 环境方 | `from dogcup.engine import Match, Rules, observe` | 建场、步进、复位、按席过滤观测 |
| 评测方 | `from dogcup.evaluation import PushBallTrial` | 设置初态、推进锁步时间、读取独立判分 |

## 接入

默认安装包含仿真依赖。仅运行 [Pilot](../dogcup/sdk/client.py) 时，Python 3.11+ 和 `websockets>=15,<18` 即可。从仓库根目录构建 wheel 后，在单独的客户端环境中执行：

```sh
uv pip install 'websockets>=15,<18'
uv pip install --no-deps outputs/dist/dogcup-0.1.0-py3-none-any.whl
```

这是同一个 wheel，不是单独发布的精简包。`dogcup.players.Striker` 和 `dogcup.sdk.features` 另需 NumPy 和 Pillow。房间启动及 Python 示例见[使用手册](../README.md)。

`Pilot(url, "blue_1")` 使用不带主场密钥的普通地址。构造时入席，`with` 退出或 `close()` 断开。不能抢占人类或其他 SDK。房间每次请求续租 5 秒，断开或超时释放。开新局后必须重新创建 `Pilot`，不自动接管原席。

| 调用 | 行为 |
| --- | --- |
| `observe()` | 返回当前席位的数据包，不推进锁步时间 |
| `move(vx, vy=0, vyaw=0)` | 机身向前 `[-1,2]` m/s、向左 `[-1,1]` m/s、逆时针 `[-1,1]` rad/s |
| `stop()` | 清除速度指令。和 `move` 一样返回数据包，不等待机体静止 |
| `get_image(timeout=2.0, max_age_s=0.5)` | 返回满足帧龄的 JPEG 字节；不保证比上一次更新。`timeout` 是轮询预算，网络单次接收另有 3 秒超时 |

速度指令 250 ms 后失效。实时按墙钟、锁步按仿真时间计算；仅获取观测不会续发速度。无效速度会清零上一条指令并抛 `ValueError`。暂停、重开或复位可能使旧请求失效，先重新观测再决策。失席后 `Pilot` 抛 `RuntimeError`。不要重放上一局的指令。

`Move(vx, vy, vyaw)`、`StopMove()` 成功返回 `0`，`GetImageSample()` 返回 `(0, jpeg_bytes)`。仅复用 Go2 高层方法签名，异常仍会抛出。成功码不证明已停车。没有 DDS、硬件透传、物理急停或避障实现；真机端的权限、失联制动和姿态阈值须另行验证。

## 观测与帧龄

通用字段包括 `phase`、`score`（蓝、红）、`elapsed`、`tick`、`mode`、`rules`、`seat` 和 `self`。`self` 包含以初始朝向为轴的里程计、速度、高度、姿态、关节位置和速度。`full` 与 `partial` 的 `robots` 和 `ball` 使用场地坐标；`camera` 不含这两个键。三种模式的可见性见[观测表](../README.md#三种观测)。

实时 `camera` 异步返回最新已完成帧。首帧可能缺失，重复轮询也可能拿到同一帧。`camera` 给出安装参数和视场角；`dogcup.sdk.focal_length(view["camera"])` 返回像素焦距。

- `jpeg` 是 Base64；`image_tick` 是拍摄时的控制帧。跨局或换席后丢弃已缓存的帧号。
- `image_age_s = (tick - image_tick) × 0.02`，是仿真帧龄。暂停时不增加，不能用它估计网络延迟。
- `image_render_s` 是实时房间从取得渲染名额到发布图像的墙钟秒数，不含排队、传输和客户端推理。

自建客户端使用 `/ws` JSON 一问一答。先发 `{"op":"claim","seat":"blue_1","kind":"sdk"}`，再发 `{"op":"observe"}`。`move` 需携带最新响应的 `revision`、`lease` 和三元素 `v`。`stop`、`leave` 不需速度。错误响应含 `error`，不会附带新观测。完整交互见[客户端](../dogcup/sdk/client.py)和[房间](../dogcup/runtime/room.py)。

## 锁步与判分

`PushBallTrial` 仅有蓝 1，固定前视观测。环境方将 `trial.player` 传给策略，自己调用 `trial.advance(seconds)`，以 20 ms 为单位向上取整。`trial.elapsed` 是仿真秒数。`observe()` 同步生成图像，帧龄为零；普通动作响应不附图。`trial.result()` 读取当前结果，不推进时间。进程内只区分接口，不是运行不可信代码的沙箱。

成功要求同时满足：实际触球，球沿初始朝向净推进至少 0.30 m，无出界和无效速度，显式停车或零速后连续 3 帧站立、平移速率低于 0.05 m/s 且偏航速率绝对值低于 0.1 rad/s。指令过期不计显式停车。

返回 `ok`、`failure` 和 `metrics`。失败原因依次为 `command_failed`、`out_of_bounds`、`stop_unconfirmed`、`goal_missed`。`touches` 是接触由无到有的段数，`ball_forward_m` 测量的是球，不是机体里程。
