"""Musical time in a PPQ MIDI file, independent of playback speed."""

from bisect import bisect_right
from collections.abc import Iterable


class TempoMap:
    """Piecewise constant microseconds per quarter note, in file event order."""

    def __init__(self, ppq: int, changes: Iterable[tuple[int, int]] = ()):
        if ppq <= 0:
            raise ValueError("Expected positive ticks per beat")
        self.ppq = ppq
        self._scale = ppq * 1000
        points = {0: 500_000}
        for tick, tempo in changes:
            if tick < 0 or tempo <= 0:
                raise ValueError("Invalid MIDI tempo")
            points[tick] = tempo  # Last event at this tick wins.

        self._ticks = sorted(points)
        self._tempos = [points[tick] for tick in self._ticks]
        # Sum integer tick × microsecond products. Round only at the API boundary.
        self._elapsed = [0]
        for i, tick in enumerate(self._ticks[1:]):
            self._elapsed.append(self._elapsed[i] + (tick - self._ticks[i]) * self._tempos[i])
        self._ms = [elapsed / self._scale for elapsed in self._elapsed]

    def tick_to_ms(self, tick: float) -> float:
        tick = max(0, tick)
        i = bisect_right(self._ticks, tick) - 1
        return (self._elapsed[i] + (tick - self._ticks[i]) * self._tempos[i]) / self._scale

    def ms_to_tick(self, ms: float) -> float:
        ms = max(0, ms)
        i = bisect_right(self._ms, ms) - 1
        return self._ticks[i] + (ms - self._ms[i]) * self._scale / self._tempos[i]

    def tempo_at_ms(self, ms: float) -> int:
        return self._tempos[bisect_right(self._ms, max(0, ms)) - 1]

    def bpm_at_ms(self, ms: float) -> float:
        return 60_000_000 / self.tempo_at_ms(ms)
