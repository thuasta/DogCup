import subprocess
import sys

from dogcup.engine import Match, Rules, observe
from dogcup.players import Striker
from dogcup.sdk import focal_length


def test_player_imports_are_isolated():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
from dogcup.sdk import Pilot, Player
assert not {"numpy", "PIL"} & sys.modules.keys()
from dogcup.players import Striker
from dogcup.sdk.features import encode, decode_velocity
assert not {"mujoco", "onnxruntime", "torch", "gymnasium", "unilab", "yaml"} & sys.modules.keys()
assert not {"dogcup.engine", "dogcup.simulation", "dogcup.runtime"} & sys.modules.keys()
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
