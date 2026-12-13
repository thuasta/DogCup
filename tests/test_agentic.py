import sys
from pathlib import Path

import pytest

from dogcup.agentic import DogCupBackend, evaluate


def test_backend_stop_and_camera():
    b = DogCupBackend()
    assert "ball" not in str(b.snapshot())
    assert b.get_image()[1].startswith(b"\xff\xd8")
    assert b.sport_move(0.35, 0, 0) == 0
    b.sleep(0.3)
    assert b.match.last_velocity["blue_1"] == (0.0, 0.0, 0.0)
    b.close()
    assert b.sport_move(0.35, 0, 0) != 0


def test_agentic_program(tmp_path, monkeypatch):
    code = Path(__file__).resolve().parents[2] / "AgenticCyberdog" / "code"
    if not (code / "embodied_agent" / "robot.py").is_file():
        pytest.skip("Optional AgenticCyberdog source not present")
    monkeypatch.syspath_prepend(str(code))
    result = evaluate(tmp_path, ball_xy=(0.9, 0.12))
    assert result["ok"] and result["metrics"]["touches"] > 0
    assert result["metrics"]["ball_forward_m"] >= 0.3 and result["metrics"]["stop_confirmed"]
    assert result["trace"][0]["samples"][0]["ball"]
    assert not any(k.startswith("unitree_sdk2py") for k in sys.modules)
