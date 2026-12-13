"""Static AST guardrails for package dependency boundaries."""

import ast
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOGCUP = ROOT / "dogcup"


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package = ".".join(path.parent.relative_to(ROOT).parts)
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            modules.add(module)
            modules.update(f"{module}.{alias.name}" for alias in node.names)
    return modules


def test_main_package_never_imports_research_or_training_frameworks():
    forbidden = ("dogcup_research", "gymnasium", "torch", "unilab")
    offenders = []
    for path in DOGCUP.rglob("*.py"):
        for mod in _imported_modules(path):
            if mod.split(".")[0] in forbidden:
                offenders.append(f"{path.relative_to(ROOT)}:{mod}")
    assert not offenders


def test_core_layers_do_not_depend_on_runtime_or_network_stack():
    forbidden_roots = {"websockets", "playwright"}
    offenders = []
    for sub in ("GameController", "simulation", "robot"):
        for path in (DOGCUP / sub).rglob("*.py"):
            for mod in _imported_modules(path):
                if mod.split(".")[0] in forbidden_roots or mod.startswith(
                    ("dogcup.runtime", "dogcup.sdk")
                ):
                    offenders.append(f"{path.relative_to(ROOT)}:{mod}")
    assert not offenders


def test_sdk_core_stays_free_of_simulation_and_runtime_imports():
    forbidden_roots = {"mujoco", "onnxruntime", "PIL", "yaml", "playwright"}
    offenders = []
    for path in (DOGCUP / "sdk").glob("*.py"):
        for mod in _imported_modules(path):
            if mod.split(".")[0] in forbidden_roots or mod.startswith(
                ("dogcup.GameController", "dogcup.simulation", "dogcup.runtime")
            ):
                offenders.append(f"{path.relative_to(ROOT)}:{mod}")
    assert not offenders


def test_only_offscreen_module_imports_playwright():
    importers = []
    for path in DOGCUP.rglob("*.py"):
        if any(mod.split(".")[0] == "playwright" for mod in _imported_modules(path)):
            importers.append(path.relative_to(ROOT).as_posix())
    assert importers == ["dogcup/runtime/three.py"]
