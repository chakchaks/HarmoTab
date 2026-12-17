"""Musical time in a PPQ MIDI file, independent of playback speed."""

from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class RepeatRange:
    """A half-open interval in song milliseconds."""

    start_ms: float
    end_ms: float

    def __post_init__(self):
        if not 0 <= self.start_ms < self.end_ms:
            raise ValueError("Invalid repeat interval")

    def contains(self, ms: float) -> bool:
        return self.start_ms <= ms < self.end_ms

    def wrap(self, ms: float) -> float:
        return self.start_ms + (ms - self.start_ms) % (self.end_ms - self.start_ms)


@dataclass(frozen=True)
class PlaybackPosition:
    """One clock sample. Project the visual time without changing playback."""

    ms: float
    speed: float
    origin_ms: float = 0.0
    repeat: RepeatRange | None = None
    # Song time of each recent rate change and the rate just before it.
    changes: tuple[tuple[float, float], ...] = ()

    def display_ms(self, latency_ms: float, duration_ms: float) -> float:
        point, rate = self.ms, self.speed
        # Latency is measured in real milliseconds. A recent tempo-slider
        # change only affects the part of the delay after the change.
        for boundary, previous_rate in reversed(self.changes):
            elapsed = (point - boundary) / rate
            if latency_ms <= elapsed:
                break
            latency_ms -= elapsed
            point, rate = boundary, previous_rate
        target = max(self.origin_ms, point - latency_ms * rate)
        if self.repeat:
            target = self.repeat.wrap(target)
        return max(0.0, min(duration_ms, target))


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


@dataclass(slots=True)
class MeasureEvent:
    bar_number: int
    ms: float
    numerator: int
    denominator: int
    is_signature_change: bool = False
    tick: float = 0
    beat_ms: tuple[float, ...] = ()
    end_ms: float = 0.0

    def __post_init__(self):
        # Manually created measures without a MIDI map use the default tempo.
        if not self.beat_ms:
            step_ms = 500 * 4 / self.denominator
            self.beat_ms = tuple(self.ms + i * step_ms for i in range(self.numerator))
            self.end_ms = self.ms + self.numerator * step_ms


def build_measures(tempo: TempoMap, signatures: dict[int, tuple[int, int]],
                   last_tick: int, duration_ms: float) -> list[MeasureEvent]:
    """A new meter starts a bar immediately. Its denominator defines one pulse."""
    changes = []
    for tick, meter in sorted(signatures.items()):
        if not changes or changes[-1][1] != meter:
            changes.append((tick, meter))

    # Keep the existing drawing margin, including space for a short final note.
    limit = max(last_tick + tempo.ppq * 8, tempo.ppq * 16, tempo.ms_to_tick(duration_ms))
    bars = []
    pulse_count = 0
    for i, (start, (num, den)) in enumerate(changes):
        stop = changes[i + 1][0] if i + 1 < len(changes) else None
        # MIDI denominators are powers of two. Keep fractional ticks for odd PPQ.
        step = tempo.ppq * 4 / den
        # Reject pathological expansions before allocating millions of pulses.
        segment_end = stop if stop is not None else limit
        if pulse_count + (segment_end - start) / step > 1_000_000:
            raise ValueError("MIDI beat grid too large")
        tick = start
        while tick <= limit and (stop is None or tick < stop):
            end = tick + num * step
            if stop is not None:
                end = min(end, stop)
            if end <= tick:
                raise ValueError("MIDI measure below tick precision")
            beats = tuple(tempo.tick_to_ms(tick + b * step)
                          for b in range(num) if tick + b * step < end)
            pulse_count += len(beats)
            bars.append(MeasureEvent(len(bars) + 1, beats[0], num, den, tick == start,
                                     tick, beats, tempo.tick_to_ms(end)))
            if beats[0] > duration_ms + 4000.0 and len(bars) > 4:
                return bars
            tick = end
    return bars
