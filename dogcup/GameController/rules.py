"""One source of truth for pitch geometry, spawn positions and public match settings."""

import math
from dataclasses import asdict, dataclass
from numbers import Integral, Real

from dogcup.robot.state import WorldPose

from .field import FieldSpec

# A float32 training parameter such as 2.8 m can fall just below a whole row.
LAYOUT_EPS = 1e-6


@dataclass(frozen=True)
class Rules:
    length: float = 9
    width: float = 6
    blue: int = 1
    red: int = 1
    mode: str = "full"
    seconds: int = 180

    def __post_init__(self):
        for name in ("blue", "red"):
            side = getattr(self, name)
            if isinstance(side, bool) or not isinstance(side, Integral) or not 0 <= side <= 11:
                raise ValueError("每队可选 0 到 11 个席位")
            object.__setattr__(self, name, int(side))
        if not self.blue + self.red:
            raise ValueError("至少需要一个席位")
        for name, low in (("length", 3), ("width", 2)):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, Real) or not low <= value <= 150:
                raise ValueError("球场长 3 到 150 米，宽 2 到 150 米")
            object.__setattr__(self, name, float(value))
        if (
            isinstance(self.seconds, bool)
            or not isinstance(self.seconds, Integral)
            or not 1 <= self.seconds <= 86400
        ):
            raise ValueError("时长应为 1 到 86400 秒的整数")
        object.__setattr__(self, "seconds", int(self.seconds))
        if self.mode not in ("full", "partial", "camera"):
            raise ValueError("未知观测模式")
        if max(self.red, self.blue) > self.rows * self.columns:
            raise ValueError("开球站位太挤，请扩大场地或减少席位")

    @property
    def rows(self):
        return 1 + math.floor((self.width - 1) / 0.9 + LAYOUT_EPS)

    @property
    def columns(self):
        return 1 + math.floor((self.length / 2 - 1.25) / 1.1 + LAYOUT_EPS)

    @property
    def field(self):
        return FieldSpec(
            length=self.length,
            width=self.width,
            goal_width=min(3.0, max(1.2, self.width * 0.34)),
            goal_height=0.85,
        )

    def spawns(self) -> dict[str, WorldPose]:
        lineup = {}
        for team, n, sign in (("blue", self.blue, 1), ("red", self.red, -1)):
            # Lay out a central striker, then fill alternating wings and deeper lines.
            across = min(self.rows, max(1, math.ceil(n / self.columns), min(n, 3)))
            rows = math.ceil(n / across)
            front = min(self.length * 0.24, 3.0, self.length / 2 - 0.5 - (rows - 1) * 1.1)
            front = max(0.75, front)
            for i in range(n):
                depth, wing = divmod(i, across)
                count = min(across, n - depth * across)
                gap = min(2.0, (self.width - 1) / max(1, count - 1))
                rank = (wing + 1) // 2 if count % 2 else wing // 2 + 0.5
                y = rank * (1 if wing % 2 else -1) * gap
                x = -front - depth * min(3.0, (self.length / 2 - 0.5 - front) / max(1, rows - 1))
                lineup[f"{team}_{i + 1}"] = WorldPose(sign * x, sign * y, 0 if sign == 1 else math.pi)
        return lineup

    def public(self):
        return dict(
            **asdict(self), goal_width=self.field.goal_width, goal_height=self.field.goal_height
        )
