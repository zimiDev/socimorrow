"""Integer-tick simulation clock."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class SimulationClock:
    tick: int = 0
    tick_hours: float = 1.0
    start_hour: float = 0.0

    def simulated_hours(self, tick: int | None = None) -> float:
        return (self.tick if tick is None else tick) * self.tick_hours

    def hour_of_day(self, tick: int | None = None) -> float:
        return (self.start_hour + self.simulated_hours(tick)) % 24.0

    def diurnal(self, amplitude: float, peak_hour: float, tick: int | None = None) -> float:
        """Activity multiplier with daily mean 1."""
        angle = 2.0 * math.pi * (self.hour_of_day(tick) - peak_hour) / 24.0
        return 1.0 + amplitude * math.cos(angle)

    def advance(self) -> int:
        self.tick += 1
        return self.tick
