"""Single-period scoreboard. The referee decides calls; the caller decides resets."""

from dataclasses import dataclass

from .referee import RefereeCall


@dataclass
class MatchState:
    duration: int
    phase: str = "set"
    score: tuple[int, int] = (0, 0)
    clock_s: float = 0
    generation: int = 0

    def reset(self):
        self.score = (0, 0)
        self.clock_s = 0
        self.phase = "set"
        self.generation += 2  # Reset and kickoff each invalidate the preceding generation.

    def play(self):
        if self.phase not in ("set", "paused"):
            raise ValueError("当前状态不能开球")
        self.phase = "play"

    def pause(self):
        if self.phase != "play":
            raise ValueError("比赛未在进行")
        self.phase = "paused"

    def restart(self):
        if self.phase == "finished":
            raise ValueError("终场后请开新局")
        self.generation += 1
        self.phase = "play"

    def advance(self, elapsed: float, call: RefereeCall | None):
        if call:
            if call.kind == "goal":
                blue, red = self.score
                self.score = (blue + (call.team == 0), red + (call.team == 1))
            self.restart()
        self.clock_s = elapsed
        if elapsed >= self.duration:
            self.phase = "finished"
