# DogCup 验收记录

2026-12-13，macOS，Python 3.12，MuJoCo 3.17.0。仅仿真，未连接真机。安装见[使用手册](../README.md)，无需相邻仓库。

```sh
uv pip install -e '.[dev,camera]' -e './research[unilab]'
.venv/bin/playwright install chromium
.venv/bin/python -m pytest -q tests research/tests
.venv/bin/ruff check dogcup tests research tools
uv pip check
uv build --wheel --out-dir outputs/dist
uv build research --wheel --out-dir "$PWD/outputs/dist"
node tests/browser.cjs
CAMERA_RENDERER=three CAMERA_SCALE=2 node tests/browser.cjs
.venv/bin/python tools/camera_bench.py --clients 2 --out outputs/camera/ray-pair.json
.venv/bin/python tools/camera_bench.py --clients 2 --camera-renderer three --camera-scale 2 --out outputs/camera/three-640-pair.json
```

## 前视相机

[基准](../tools/camera_bench.py) 启动独立的 1 对 1 空场，摄像头模式，球员静止。每席 50 Hz 轮询，预热 0.5 秒后采样 5 秒。按 `image_tick` 去重计算墙钟新帧率，按各次响应的 `image_age_s` 计算仿真帧龄，实时因子为仿真时间除以墙钟时间。

| 后端与分辨率 | 席位 | 新帧 Hz | 帧龄 P95 (ms) | 渲染 P50 (ms) |
| --- | --- | ---: | ---: | ---: |
| ray 320 × 180 | 单席 | 50.01 | 20 | 4.91 |
| three 320 × 180 | 单席 | 50.00 | 20 | 4.66 |
| ray 320 × 180 | 蓝、红 | 39.76、39.96 | 40、40 | 5.41、5.01 |
| three 320 × 180 | 蓝、红 | 49.39、48.92 | 20、20 | 4.84、4.66 |
| three 640 × 360 | 蓝、红 | 49.19、48.34 | 20、40 | 6.84、9.39 |
| three 960 × 540 | 蓝、红 | 43.29、34.86 | 60、60 | 13.26、16.40 |

本轮实时因子 0.999 到 1.002。640 × 360 在本机双席短测下兼顾画质和新帧率，因此用作网页启动时的首选。两条路径的图像内容不同，不能当成相同工作负载的引擎排名。这些数字不是网页 FPS、感知到动作的端到端延迟或 22 路相机的实时保证。

### 历史射线优化

| 阶段 | 席位 | 新帧 Hz | 帧龄 P50 / P95 (ms) | 实时因子 |
| --- | --- | ---: | ---: | ---: |
| 原版 `47361bf` | 单席 | 9.24 | 120 / 200 | 1.000 |
| 仅解除五帧限制 | 单席 | 10.17 | 120 / 260 | 0.921 |
| 加入几何裁剪 | 单席 | 43.25 | 20 / 60 | 0.997 |
| 含近距离保护的复测 | 单席 | 49.64 | 20 / 20 | 1.001 |
| 原版 | 双席蓝、红 | 8.03、8.74 | 120 / 260、120 / 200 | 0.987、0.988 |
| 加入几何裁剪 | 双席蓝、红 | 35.93、38.54 | 20 / 80、20 / 60 | 0.968、0.968 |
| 含近距离保护的复测 | 双席蓝、红 | 46.76、47.51 | 20 / 40、20 / 40 | 1.003、0.998 |

仅改调度时渲染中位数仍为 70.8 ms。改为解析求地面交点，只对可能覆盖物体的像素做 MuJoCo 射线检测，单席两轮渲染中位数为 9.73 和 8.56 ms。视野内包围盒穿过镜头平面时退回全图检测。每席合并重复请求，最多同时渲染三席，重开或换席后丢弃旧帧。

两轮优化结果来自不同时间的短测，差异不能归因于近距离保护。不是浏览器帧率、感知到动作的端到端延迟或大阵容保证。原始数据在本地 `outputs/camera/`。

## 独立评测

只重放两条历史速度指令与时间间隔，不执行原参赛程序。球位相对蓝 1 起点，单位米。[判分条件](sdk.md#锁步与判分) 相同，两条结论与历史记录一致。

| 初始球位 | 触球段数 | 球净推进 | 停车确认 | 仿真时间 | 结果 |
| --- | ---: | ---: | --- | ---: | --- |
| (0.90, 0.00) | 9 | 20.32 cm | 是 | 4.02 s | `goal_missed` |
| (0.90, 0.12) | 5 | 31.19 cm | 是 | 3.88 s | 通过 |

这验证了判分迁移，不代表策略胜率。原始实验和图像在本地 `outputs/previous/`，历史相对路径以此为根，不参与安装或日常测试。

## 回归与安装

- 28 项 pytest 通过，只有依赖中的 TorchScript 弃用提示。Ruff、JS 格式检查和 `uv pip check` 通过。覆盖速度与关节控制、过期帧、重开和失联，纯相机席位的数据过滤、左右和丢球识别、预热期间拒绝入席、自动回退与显式指定后端失败。205 步单席推球触球 6 段，最终 `qpos` SHA-256 与迁移前一致。
- 从仓库外安装 `dogcup` 0.2.0 wheel，校验资产哈希、网页资源及 2 对 3 步进。未安装研究包、Torch、Gymnasium 或 Playwright 时可用射线相机。另装 `dogcup-research` 0.1.0 后锁步取图和读分通过。只装 `websockets` 的环境也可从主 wheel 导入 `Pilot`。
- 两个独立 SDK 进程，蓝方 `SmoothWalk`，红方默认步态。5 秒纯相机 640 × 360 对局，双方沿进攻方向位移约 2.00 和 2.02 m，触球 7 和 17 段，0:0 正常终场。仅验证接入，不是胜率测试。
- `node tests/browser.cjs` 另需 Node 可加载的 Playwright 和匹配的 Chromium。桌面 1366 × 820、模拟触屏 390 × 844 和 844 × 390 通过，无控制台错误。Three.js 路径键盘前进 1.491 m，摇杆前进 0.691 m，9600 个画面采样点中 5562 个明显变化。另验收按住摇杆停步、编辑后计时、取消恢复草稿、22 × 14 m 全状态 11 对 11 预览、观赛和终场重开。[大厅](images/setup.png) · [跟随](images/kickoff.png) · [第一视角](images/first.png) · [纯相机](images/camera.png) · [触控](images/mobile-play.png)
- UniLab 1.6.7 的 `EnvProtocol` 探测、选择性重置、超时前观测通过。`research/examples/learn.py` 默认配置做一次更新，`obs_dim=38`、`reward=0.11108`、`grad=2.49509`。仅验证训练链路，未验证收敛。
