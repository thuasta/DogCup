# DogCup sources

This tree is a local development distribution. The following provenance is not a grant to redistribute upstream private code or assets.

| Component | Source / changes |
| --- | --- |
| `dogcup/GameController`, `dogcup/simulation`, `dogcup/robot`, `dogcup/sdk/rotation.py` | Adapted from local `../robocup_ws/robocup_mujoco`, `feature/touchline-game`, `f05bbfb7fd2bea6807692e5b338ac824d8d49d4f`. Selected state, geometry, referee, manifest and MuJoCo code specialized for Go2; batched reset/forward and PD integration. Full upstream release rights not evaluated. |
| `dogcup/web/stadium.js`, `dogcup/web/turf.png` | Variable-size stadium adapted from the same local workbench's `workbench/ui/stadium.js`. Procedurally generated turf from `assets/pitch/turf.png`. The lobby, scoreboard, camera framing and radar reference the Touchline UI in `workbench/ui`. No reflection maps or T2-specific materials were imported. |
| `dogcup/web/football.png` | Team football texture from the local RoboCup workbench. No T2 robot or policy assets. |
| Go2 MJCF and meshes | [unitree_rl_mjlab](https://github.com/unitreerobotics/unitree_rl_mjlab/tree/9a8e1313c762e7f21ca9543950c8323a7d24e230), [Apache 2.0](dogcup/robot/assets/LICENSE). Original XML; OBJ visuals decimated and exported as a Three.js rig by `tools/meshes.py`; runtime scene composition adds sensors, field and goalposts. |
| Go2 ONNX, external weights and deployment configuration | [diasAiMaster/unitree-go2-velocity-flat](https://huggingface.co/diasAiMaster/unitree-go2-velocity-flat/tree/9a723b7ab0784cd86abb942836aa1f208ddde891), BSD-3-Clause per [model card](dogcup/robot/assets/README.md). Original hashes in [manifest](dogcup/robot/assets/manifest.yaml). The simulation uses PD gains 20/1 on all 12 joints, including calves. |
| Browser runtime | [Three.js MIT](dogcup/web/vendor/three/LICENSE), [Lucide ISC and MIT](dogcup/web/vendor/lucide/LICENSE) from the local workbench. `utilities.css` is generated from `tools/utilities.css` with the workbench Tailwind CLI. |
| Reference interfaces | [Go2 SDK2 Python](https://github.com/unitreerobotics/unitree_sdk2_python) high-level motion and video method signatures only; [UniLab](https://github.com/Motphys/UniLab) 1.6.7 EnvProtocol, TorchEnvState and RSL-RL adapter; [Gymnasium](https://gymnasium.farama.org/) optional skill environment. |
