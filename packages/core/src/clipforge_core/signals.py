"""Free local signals computed from the proxy and audio track."""

from __future__ import annotations

from bisect import bisect_left, bisect_right

from pydantic import BaseModel, Field


class Signals(BaseModel):
    scene_cuts: list[float] = Field(default_factory=list)
    silences: list[tuple[float, float]] = Field(default_factory=list)
    energy_hop: float = 0.5
    # RMS level in dBFS per hop; empty when audio analysis was skipped.
    energy_db: list[float] = Field(default_factory=list)

    def loud_threshold(self, percentile: float = 0.93) -> float | None:
        if not self.energy_db:
            return None
        ordered = sorted(self.energy_db)
        return ordered[min(len(ordered) - 1, int(len(ordered) * percentile))]

    def mean_energy(self, start: float, end: float) -> float | None:
        if not self.energy_db or end <= start:
            return None
        lo = max(0, int(start / self.energy_hop))
        hi = min(len(self.energy_db), int(end / self.energy_hop) + 1)
        window = self.energy_db[lo:hi]
        return sum(window) / len(window) if window else None

    def cuts_between(self, start: float, end: float) -> list[float]:
        lo = bisect_right(self.scene_cuts, start)
        hi = bisect_left(self.scene_cuts, end)
        return self.scene_cuts[lo:hi]
