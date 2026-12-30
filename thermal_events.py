"""Sustained tread-surface changes within a continuous off-pit observation."""
import math

import numpy as np

CHANGE_C = 10.
HOLD_S = 5.
LONG_HOLD_S = 15.


def _bounds(values, left, right):
    """Min/max over inclusive variable-width windows using overlapping power-of-two spans."""
    floors, ceilings = np.empty(len(left)), np.empty(len(left))
    sizes = right-left+1
    low = high = values
    width = 1
    while width <= sizes.max():
        use = (sizes >= width) & (sizes < 2*width)
        if use.any():
            a, b = left[use], right[use]-width+1
            floors[use] = np.minimum(low[a], low[b])
            ceilings[use] = np.maximum(high[a], high[b])
        low = np.minimum(low[:-width], low[width:])
        high = np.maximum(high[:-width], high[width:])
        width *= 2
    return floors, ceilings


class Sustained:
    """Streaming high/low detector. One instance per uninterrupted wheel history."""

    def __init__(self, rate, change_c=CHANGE_C, hold_s=HOLD_S, *, on_confirmation=None, on_transition=None):
        self.on_transition = on_transition
        self.on_confirmation = on_confirmation
        if not all(0 < n < math.inf for n in (rate, change_c, hold_s)):
            raise ValueError('Expected positive rate, change and duration.')
        self.change = change_c
        self.hold = hold_s
        self.max_gap = 1.5/rate
        self.drops = self.rises = 0
        self.latest = None
        self.covered = False
        self._restart()

    def _restart(self):
        self.run_start = self.high = self.low = None
        self.previous = None

    def extend(self, times, indices, surface):
        if indices.shape != surface.shape:
            raise ValueError('Surface and sample counts differ.')
        if not indices.size:
            return
        dt = np.diff(times[indices])
        cuts = np.flatnonzero((np.diff(indices) != 1) | (dt <= 0) | (dt > self.max_gap))+1
        start = 0
        for end in [*cuts, len(indices)]:
            first = int(indices[start])
            if self.previous is not None:
                last, _ = self.previous
                if first != last+1 or not 0 < times[first]-times[last] <= self.max_gap:
                    self._restart()
            self._segment(times, first, surface[start:end])
            start = end

    def _segment(self, times, first, values):
        # Keep the trailing window across lap boundaries. No earlier observations
        # are needed once the extrema for completed windows have been processed.
        stop = first+len(values)
        if self.previous is not None:
            values = np.concatenate((self.previous[1], values))
        if self.run_start is None:
            self.run_start = times[first]
        offset = stop-len(values)
        clock = times[offset:stop]
        left = np.searchsorted(clock, times[first:stop]-self.hold, side='right')-1
        # Match elapsed-time comparisons even when subtraction rounds at a tick.
        left += (times[first:stop]-clock[np.minimum(left+1, len(clock)-1)] >= self.hold)
        left -= (left >= 0) & (times[first:stop]-clock[left] < self.hold)
        self.previous = stop-1, values[max(0, left[-1]):].copy()
        usable = left >= 0
        if not usable.any():
            return
        if clock[-1]-self.run_start >= 2*self.hold:
            self.covered = True
        left = left[usable]
        right = np.arange(first-offset, len(values))[usable]
        floor, ceiling = _bounds(values, left, right)
        starts, ends = left+offset, right+offset

        def level(data, j):
            return float(data[j]), int(starts[j]), int(ends[j])

        # Skip from one transition to the next. Each threshold uses only the
        # running extreme so a future window cannot trigger an earlier event.
        cursor = 0
        while cursor < len(left):
            if self.low is None:
                peaks = np.maximum.accumulate(floor[cursor:])
                if self.high is not None:
                    np.maximum(peaks, self.high[0], out=peaks)
                hits = np.flatnonzero(peaks-ceiling[cursor:] >= self.change)
                end = cursor+int(hits[0]) if hits.size else len(left)-1
                top = cursor+int(np.argmax(floor[cursor:end+1]))
                if self.high is None or floor[top] > self.high[0]:
                    self.high = level(floor, top)
                if not hits.size:
                    break
                self.drops += 1
                self.covered = True
                self.low = level(ceiling, end)
                if self.on_confirmation:
                    self.on_confirmation('drops', self.low[2])
                if self.on_transition:
                    self.on_transition('drops', self.high, self.low)
                self.latest = dict(high_c=self.high[0], high_samples=list(self.high[1:]),
                                   low_c=self.low[0], low_samples=list(self.low[1:]),
                                   confirmed_at=self.low[2], rise_c=None, rise_samples=None)
            else:
                lows = np.minimum.accumulate(ceiling[cursor:])
                np.minimum(lows, self.low[0], out=lows)
                hits = np.flatnonzero(floor[cursor:]-lows >= self.change)
                end = cursor+int(hits[0]) if hits.size else len(left)-1
                bottom = cursor+int(np.argmin(ceiling[cursor:end+1]))
                if ceiling[bottom] < self.low[0]:
                    self.low = level(ceiling, bottom)
                    self.latest.update(low_c=self.low[0], low_samples=list(self.low[1:]))
                if not hits.size:
                    break
                self.rises += 1
                self.high = level(floor, end)
                self.latest.update(rise_c=self.high[0], rise_samples=list(self.high[1:]))
                if self.on_confirmation:
                    self.on_confirmation('rises', self.high[2])
                if self.on_transition:
                    self.on_transition('rises', self.low, self.high)
                self.low = None
            cursor = end+1

    def snapshot(self):
        if not self.covered:
            return None
        return dict(change_c=self.change, hold_s=self.hold, drops=self.drops, rises=self.rises,
                    latest=None if self.latest is None else self.latest.copy())
