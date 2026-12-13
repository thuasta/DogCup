# DogCup 验收记录

2026-12-13，本机 macOS，Python 3.12。MuJoCo 3.17.0、ONNX Runtime 1.32.0、websockets 16.1.1、Gymnasium 1.4.0、UniLab 1.6.7、Torch 2.14.1、TensorDict 0.15.7。所有结果均为仿真；没有连接真机，也没有调用付费模型。

## 可复现检查

在项目根目录执行；依赖安装见[使用手册](../README.md)。可选联调测试需要相邻的 AgenticCyberdog 源码。

```sh
.venv/bin/python -m pytest -q
.venv/bin/ruff check dogcup tests tools examples
uv pip check
uv build --wheel
node tests/browser.cjs
```

- 12 个 pytest 用例通过，无跳过。覆盖布局和模型哈希、关节顺序、实际触球与确定性复位、进球与出界、时钟、视野遮挡、移交与超时、WebSocket、相机、Agentic 程序及训练契约。唯一警告来自依赖中的 TorchScript 弃用提示。Ruff 和依赖检查通过。
- 在 `uv run --no-project --isolated --with <wheel>` 的独立环境里，从已安装的 `site-packages` 加载 2 对 3，物理步进到 `play` 第 1 帧，前视 RGB 为 `(180,320,3)`，静态网页、图标、Three.js、骨架、贴图存在。安装包不含示例脚本或上游 AgenticCyberdog。
- 浏览器脚本依赖可解析的 Playwright 包和匹配的 Chromium。它启动独立临时房间，结束后关闭，不接管已有比赛。此机用 Chromium Metal，桌面 1366 × 820、触屏模拟 390 × 844 和 844 × 390。非真实手机测试。首轮 SwiftShader 软件渲染曾阻塞超过 5 秒导致席位超时，未放宽租约。
- [最后一次浏览器数据](browser.json)：键盘前进 1.416 m，触控布局摇杆前进 0.735 m；120 × 80 采样中 3046 个像素的绿通道变化超过 10。核验了复制链接去密钥、入席、按键、暂停冻结、复位、前视 JPEG、离席后返回不占席、自定义 7.5 × 4 m 及 1 对 2、第二位玩家加入、红方单席相机模式。未出现控制台错误。位移是该次测试记录，不是步速基准。

[开赛](setup.png) · [跟随](kickoff.png) · [移动](drive.png) · [全场](top.png) · [前视](camera.png) · [窄屏](mobile-setup.png) · [触控](mobile-play.png) · [横屏](landscape.png)

## AgenticDog

原版 Go2 视觉反馈模板，单台 Go2，球位以机器人初始位置为原点。目标：触球、球前向净位移至少 30 cm、未出界、指令无错且停车确认。评测命令及 `--program` 用法见[使用手册](../README.md)。两组使用相同参数，只改球的初始横向位置。

| 初始球位 (m) | 触球段数 | 球净推进 | 发送 / 报错 | 停车确认 | 结果 |
| --- | ---: | ---: | ---: | --- | --- |
| [正前方 (0.90, 0.00)](center/result.json) | 9 | 20.32 cm | 76 / 0 | 是 | `goal_missed` |
| [左偏 (0.90, 0.12)](left/result.json) | 5 | 31.19 cm | 74 / 0 | 是 | 通过 |

结果 JSON 保留逐次图像路径、视觉估计、指令和里程计。图像路径以项目根目录为基准。触球段数按接触从无到有计，不等于踢球次数。两组结果表明能区分“控制执行结束”和“推球任务完成”，不能估计总体胜率或泛化性能。

## 学习接入

`gymnasium.utils.env_checker.check_env` 通过，连续观测未定有限边界的提示为预期。`probe_env_contract(make_env)` 返回 `obs_dim=38`、`action_dim=3`、`critic_obs_dim=38`、`produces_completion_receipts=False`。测试还覆盖选择性重置、超时自动重置前观测及旧张量不被覆盖。

运行 `.venv/bin/python examples/learn.py`，默认 `seed=42`、部分观测、接近球、2 环境 × 16 步，通过 UniLab `RslRlVecEnvAdapter` 做了一次策略梯度更新。打印 `reward=0.11108 grad=2.49509`，保存至 `.run/actor.pt`。再用 `--url` 加载到另一个 1 对 0 部分观测房间，2 秒共 100 控制帧，收到 15 条速度命令，0:0 终场并正常退出。这是链路检查，不是技能收敛或比赛实力证明。
