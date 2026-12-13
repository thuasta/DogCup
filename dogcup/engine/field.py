from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """Shared dimensions for the referee, goalposts and front camera."""

    length: float
    width: float
    goal_width: float
    goal_height: float
    ball_radius: float = 0.11
    goal_area_length: float | None = None
    goal_area_width: float | None = None

    def __post_init__(self) -> None:
        if self.length <= 0.0 or self.width <= 0.0:
            raise ValueError("FieldSpec length and width must be positive")
        if not 0.0 < self.goal_width <= self.width:
            raise ValueError("FieldSpec goal_width must fit inside the field width")

    @property
    def half_length(self) -> float:
        return self.length * 0.5

    @property
    def half_width(self) -> float:
        return self.width * 0.5

    @property
    def goal_half_width(self) -> float:
        return self.goal_width * 0.5
