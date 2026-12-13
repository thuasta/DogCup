import subprocess
import sys
from contextlib import closing
from unittest.mock import Mock

import pytest

from dogcup.GameController import Match, Rules, observe
from dogcup.sdk import Pilot, focal_length
from dogcup.sdk.example import Striker


def test_player_imports_are_isolated():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from dogcup.sdk import Pilot, Player
assert not {"numpy", "PIL"} & sys.modules.keys()
from dogcup.sdk.example import Striker
from dogcup.sdk.gait import gait_state, run_gait
from dogcup.robot import Gait, GaitState, JointTarget
assert "dogcup_research" not in sys.modules
assert not {"mujoco", "onnxruntime", "torch", "gymnasium", "unilab", "yaml"} & sys.modules.keys()
assert not {"dogcup.GameController", "dogcup.simulation", "dogcup.runtime"} & sys.modules.keys()
""",
        ],
        check=True,
    )


def test_striker_uses_packet_intrinsics():
    match = Match(Rules(red=0, mode="camera"))
    match.play()
    match.scene.place_ball((-1.1, 0.2, 0.11))
    packet = observe(match, "blue_1")
    first = Striker()(packet)
    assert first[2] > 0
    packet["camera"]["fovy_deg"] = 30
    assert focal_length(packet["camera"]) > 300
    assert 0 < Striker()(packet)[2] < first[2]


def test_pilot_accepts_unversioned_rooms_and_closes_on_unknown_version(monkeypatch):
    ws = Mock()
    monkeypatch.setattr("dogcup.sdk.client.connect", lambda *args, **kwargs: closing(ws))
    ws.recv.return_value = '{"seat":"blue_1"}'
    with Pilot("http://localhost", "blue_1") as pilot:
        assert pilot.observe()["protocol_version"] == 1
    pilot.close()
    ws.close.assert_called_once()
    for version in ("2", "true", "null"):
        ws.reset_mock()
        ws.recv.return_value = '{"seat":"blue_1","protocol_version":' + version + "}"
        with pytest.raises(RuntimeError, match="protocol version"):
            Pilot("http://localhost", "blue_1")
        ws.close.assert_called_once()
