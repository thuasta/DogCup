# DogCup

Go2 专用的本机 MuJoCo 足球场。默认 9 × 6 m、1 对 1、180 秒，全状态。打开主场后直接点「开球」，你控制蓝 1，红 1 使用示例 SDK 策略。

![DogCup 选席大厅](docs/images/setup.png)

[阵型预览](docs/images/settings.png) · [跟随视角](docs/images/kickoff.png) · [第一视角](docs/images/first.png) · [纯摄像头](docs/images/camera.png) · [触屏](docs/images/mobile-play.png)

## 开赛

本机已有环境，双击 [play.command](play.command) 或执行 `.venv/bin/dogcup --open`。每次启动是一个独立房间，随机分配端口；`Ctrl+C` 关闭前台进程。需要重建环境时，在项目根目录：

```sh
uv venv --python 3.12
uv pip install -e '.[camera]'
.venv/bin/playwright install chromium
.venv/bin/dogcup --open
```

只装 `uv pip install -e .` 也能比赛，使用轻量射线相机，无需 Playwright、Torch、ROS、DDS、上游仓库、Node 或在线模型下载。网页需要 WebGL 2。主场链接含 `#host=...`，不要转发；大厅「玩家链接」复制不含密钥的普通本机地址。服务只监听 `127.0.0.1`，可用另一个浏览器标签页或本机 SDK 加入，不开放局域网。

- 长 3 到 150 m、宽 2 到 150 m，支持小数；两队分别 0 到 11 席，至少一席。自动检查开球站位间距。支持单机练习、非对称比赛，时长 1 到 86400 秒。
- 大厅展示一对固定 Go2，比赛设置预览实际阵型。改规则后点「开新局」才替换对局，旧席位全部释放，外部程序须重新入席。只调画质、雷达或性能数据不会重开。进入设置会停下自己的控制，比赛仍计时，主场可先暂停。
- `W/S` 前后，`A/D` 横移，`Q/E` 或左右键转向，左 `Shift` 加速，空格撤销移动指令。触屏用摇杆和转向按钮。失焦会清空输入。停发速度不等于机械瞬间静止。
- 右上切换跟随、第一视角、全场、俯视；跟随时拖动环视，滚轮缩放、双击复位。追球只在球可见时生效。暂停、继续和重新开球保留比分与已用时间。终场点重新开球可清零再赛。
- 可直接接管示例，不能抢占真人或外部 SDK。被接管后离席的 Go2 原地待命，不自动交还示例。想让所有无人席空置，关闭「示例 SDK 自动补位」。
- 网页握手或单次请求超过 3 秒未完成时，清空输入并断开重连。重连后返回大厅，需重新选席，不会重放指令。遇到协议版本不兼容则停止重试。

```sh
.venv/bin/dogcup --open --port 8799 --length 12.5 --width 8 --blue 2 --red 3 --mode partial
.venv/bin/dogcup --play --empty --blue 1 --red 0 --mode camera --seconds 60
```

## 三种观测

| 全局设置 | 每席收到的数据 | 未入席 |
| --- | --- | --- |
| `full` 全状态 | 全部 Go2 浮基、关节和速度，以及足球位姿和速度 | 可观赛 |
| `partial` 部分观测 | 自身状态和通过前视锥、8 m 距离及 MuJoCo 遮挡检测的目标中心。看不见的球为 `null`，其他不可见席位从 `robots` 省略 | 只见赛况与名单 |
| `camera` 摄像头 | 主场生成的前视 JPEG、相机参数和自身里程计、姿态、关节，不发 `robots` 或 `ball` | 只见赛况与名单 |

过滤发生在服务端。`full` 和 `partial` 的四个镜头都由浏览器 Three.js 绘制，雷达和镜头只用允许的状态；第一视角无需网络传图。`partial` 返回可见目标的精确状态，不模拟检测噪声。三种模式都有时钟、比分、规则和名单。里程计相对开球位置和朝向，不模拟真机定位漂移。

`camera` 不开放自由镜头、雷达或追球，人与 SDK 拿到同一类像素。主场统一选择前视相机，影响纯摄像头模式和所有席位的 `get_image()`：

| 启动方式 | 前视画面 |
| --- | --- |
| 双击 `play.command` 或 `--open` | 优先尝试 Three.js 640 × 360，预热失败时在终端提示原因并改用射线 |
| `--camera-renderer three --camera-scale 2` | 主场私有 Chromium 离屏绘制相同球场、Go2 和黑白球。倍率 1 到 4，基准 320 × 180，显式选择 `three` 省略倍率时为 1 |
| `--camera-renderer ray` 或无 `--open` 的默认命令 | MuJoCo 射线，320 × 180，绿色球，无需 Chromium |

预热时只提供静态资源，`/ws` 暂时返回 503。等终端打印地址后入席。显式选择 `three` 时启动失败会报错，不自动换后端。网页「渲染画质」只影响本地三维视图，不改变参赛相机。分辨率、新帧率和帧龄的实测对比见[验收记录](docs/verification.md)。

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

外部示例与内置补位使用同一份 [Striker](dogcup/sdk/example/striker.py)。先启动主场，在另一个终端接入红 1，再在主场选蓝 1 开球：

```sh
.venv/bin/dogcup --open --port 8799 --allow-client-gaits --camera-renderer three --camera-scale 2
.venv/bin/python -m dogcup.sdk.example http://127.0.0.1:8799/ red_1 --client-gait
```

去掉 `--client-gait` 即发送速度指令。自定义 [Gait](dogcup/robot/gait.py) 在选手自己的 Python 进程运行，主场显式开放后才接收该席的 12 个关节目标。主场 `--gait` 是另一件事：替换默认的兼容 ONNX 行走策略。

## 评测与训练

[research](research/README.md) 是单独安装的 `dogcup-research` 包，提供推球锁步评测、Gymnasium 技能环境和 UniLab 适配。它依赖 DogCup，比赛包不导入或安装它。主场裁判只负责比赛判罚。

## 目录与边界

| 目录 | 职责 |
| --- | --- |
| `dogcup/sdk`、`dogcup/sdk/example` | 球员接口、客户端步态循环、示例前锋和步态 |
| `dogcup/protocol.py`、`dogcup/rotation.py` | 协议版本、消息类型和控制常量只依赖标准库；旋转运算另用 NumPy |
| `dogcup/GameController` | 规则、时钟、观测过滤、裁判和同步步进 |
| `dogcup/simulation`、`dogcup/robot` | MuJoCo 场景、触球和相机；Go2 模型、步态及资产 |
| `dogcup/runtime`、`dogcup/web` | 实时房间、席位、取帧、传输与本机面板 |
| `research/dogcup_research` | 独立评测、训练特征、技能环境与可选框架适配 |
| `tools`、`tests`、`docs` | 离线工具、测试与文档。生成物统一放在本地 `outputs/` |

比赛、训练和评测共用 [Match.step](dogcup/GameController/match.py)。物理步长 2 ms，步态控制周期 20 ms。`step` 返回判决时保留过线瞬间供离线计分；连续比赛用 `resume_after(call)` 复位。单段计时，进球重开，界外按判罚摆球后自由继续，不限制定位球专属开球权。仅交互局会在倒地或跑出过久且出生点空闲时复位。大阵容尤其全员摄像头时可能慢于实时，时钟按仿真时间推进。

`partial` 模式的内置补位在首帧一起决策，随后按球衣号错开可见性计算，红蓝同号同步，每席保持 10 Hz。外部 SDK 的观测频率不受该调度影响。[11 对 11 耗时对照](docs/verification.md#房间步进)

基于 `robocup_mujoco` 的 `feature/touchline-game` 快照 `f05bbfb`。只有人类和 SDK 两种比赛入口，无 ROS 桥接或硬件透传。来源及使用限制见[资产说明](THIRD_PARTY_NOTICES.md)。
