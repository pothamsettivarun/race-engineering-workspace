"""Driver inputs around confirmed tire events, relative to the previous pass."""
from collections import Counter, defaultdict

import numpy as np


UNITS = {'Throttle': '%', 'Brake': '%', 'SteeringWheelAngle': 'rad', 'Speed': 'm/s'}
WINDOW_S = 2.
MAX_DISTANCE = .005
MIN_PAIRS = 5


def _ranks(values):
    _, inverse, counts = np.unique(values, return_inverse=True, return_counts=True)
    return (counts.cumsum()-(counts-1)/2)[inverse]


def spearman(x, y):
    """Average ranks for ties. Constant channels carry no association information."""
    if len(x) < MIN_PAIRS or not np.ptp(x) or not np.ptp(y):
        return None
    return float(np.corrcoef(_ranks(x), _ranks(y))[0, 1])


class PassIndex:
    """Lap spans are indexed once. Matching is clipped to the current wheel history."""

    def __init__(self, data, rate, segments=()):
        self.corners = [s for s in segments if s['kind'] == 'corner']
        self.data = data
        self.max_dt = 1.5/rate
        self.ranges = {}
        self.channels = [name for name in UNITS if name in data]
        if 'Lap' not in data or 'LapDistPct' not in data or not self.channels:
            return
        laps = data['Lap']
        edges = np.r_[0, np.flatnonzero(np.diff(laps) != 0)+1, len(laps)]
        for lo, hi in zip(edges, edges[1:]):
            self.ranges.setdefault(laps[lo], []).append((int(lo), int(hi)))

    def previous(self, origin, onset, back=1):
        d = self.data
        if not self.ranges:
            return None
        lap, fraction = d['Lap'][onset], d['LapDistPct']
        target = float(fraction[onset])
        if not 0 <= target <= 1 or not float(lap).is_integer() or lap <= back:
            return None
        candidates = []
        for lo, hi in self.ranges.get(int(lap)-back, ()):
            lo, hi = max(lo, origin), min(hi, onset)
            if hi <= lo:
                continue
            f = fraction[lo:hi]
            delta = np.where((f >= 0) & (f <= 1), abs(f.astype(float)-target), np.inf)
            j = int(delta.argmin())
            if delta[j] <= MAX_DISTANCE:
                candidates.append(lo+j)
        return candidates[0] if len(candidates) == 1 else None

    def bounds(self, origin, sample, end, seconds):
        d = self.data
        t = d['SessionTime']
        clock = t[origin:end+1]
        start, stop = t[sample]-seconds, t[sample]+seconds
        left = origin+int(clock.searchsorted(start, side='right'))-1
        right = origin+int(clock.searchsorted(stop))
        if left < origin or right > end:
            return None
        span = slice(left, right+1)
        ticks = np.diff(t[span])
        if (np.any(d['OnPitRoad'][span] != 0) or not np.all((ticks > 0) & (ticks <= self.max_dt))):
            return None
        return left, right, start, stop

    def window(self, origin, sample, end, keys, seconds=WINDOW_S):
        span = self.bounds(origin, sample, end, seconds)
        if span is None:
            return None
        left, right, start, stop = span
        d = self.data
        t = d['SessionTime']
        # Commands are held forward. The onset sample itself has no weight.
        weights = np.diff(t[left:sample+1]).astype(float)
        weights[0] = t[left+1]-start
        inputs = {}
        for name in self.channels:
            v = d[name][left:sample].astype(float)
            if not np.isfinite(v).all():
                continue
            if name in ('Throttle', 'Brake'):
                # Float32 pedal channels can ring slightly past zero or full scale.
                if np.any((v < -1e-6) | (v > 1+1e-6)):
                    continue
                v = np.where(v <= 1e-6, 0., np.where(v >= 1-1e-6, 1., v))*100
            elif name == 'SteeringWheelAngle':
                v = np.abs(np.rad2deg(v))
            else:
                if np.any(v < 0):
                    continue
                v *= 3.6
            inputs[name] = float(v @ weights / seconds)
        frac = (stop-t[right-1])/(t[right]-t[right-1])
        changes = []
        for key in keys:
            a = d[key]
            changes.append((1-frac)*float(a[right-1])+frac*float(a[right])-float(a[sample]))
        return dict(sample=sample, lap=int(d['Lap'][sample]), pct=100*float(d['LapDistPct'][sample]),
                    inputs=inputs, change_c=float(np.mean(changes)))


def locate(corners, pct):
    for c in corners:
        if any(lo <= pct < hi or pct == hi == 100 for lo, hi in c['ranges']):
            return c['id']
    return None


def corner_groups(rows, corners):
    """Use one observation per onset lap and channel within a confirmed corner."""
    groups = defaultdict(lambda: defaultdict(list))
    outside = mismatch = 0
    for row in rows:
        key = locate(corners, row['event']['pct'])
        if key is None:
            outside += 1
        elif key != locate(corners, row['previous']['pct']):
            mismatch += 1
        else:
            groups[key][row['event']['lap']].append(row)

    def median(values):
        return round(float(np.median(values)), 6)

    results = {}
    for corner in corners:
        key = corner['id']
        if key not in groups:
            continue
        laps = list(groups[key].values())
        channels = {}
        for name in UNITS:
            x, y = [], []
            for lap in laps:
                valid = [r for r in lap if name in r['delta']]
                if valid:
                    x.append(median([r['delta'][name] for r in valid]))
                    y.append(median([r['change_delta_c'] for r in valid]))
            if x:
                channels[name] = dict(n=len(x), median_delta=median(x), rho=spearman(x, y))
        results[key] = dict(paired=sum(map(len, laps)), laps=len(laps), channels=channels,
                            median_change_delta_c=median([median([r['change_delta_c'] for r in lap])
                                                          for lap in laps]))
    return dict(groups=results, outside=outside, different_corner=mismatch)


class Associations:
    """One phase of one hold on one wheel. Only confirmed events enter the summary."""

    def __init__(self, index, keys, origin):
        self.index, self.keys, self.origin = index, keys, origin
        self.skipped = Counter()
        self.rows = []

    def observe(self, onset, confirmed):
        idx = self.index
        if not idx.channels:
            self.skipped['no_valid_inputs'] += 1
            return
        prior = idx.previous(self.origin, onset)
        if prior is None:
            self.skipped['no_previous_position'] += 1
            return
        previous = idx.window(self.origin, prior, onset, self.keys)
        event = idx.window(self.origin, onset, confirmed, self.keys)
        if (not previous or not event
                or idx.data['SessionTime'][onset]-idx.data['SessionTime'][prior] < 2*WINDOW_S):
            self.skipped['incomplete_window'] += 1
            return
        # Do not rank machine-precision differences in otherwise tied averages.
        diff = {key: round(val-previous['inputs'][key], 6) for key, val in event['inputs'].items()
                if key in previous['inputs']}
        if not diff:
            self.skipped['no_valid_inputs'] += 1
            return
        self.rows.append(dict(event=event, previous=previous, delta=diff,
                              change_delta_c=round(event['change_c']-previous['change_c'], 6)))

    def summary(self):
        channels = {}
        for key in self.index.channels:
            pairs = [(r['delta'][key], r['change_delta_c']) for r in self.rows if key in r['delta']]
            if pairs:
                x, y = zip(*pairs)
                channels[key] = dict(n=len(pairs), median_delta=float(np.median(x)), rho=spearman(x, y))
        extra = {}
        if self.index.corners and self.rows:
            extra['corners'] = corner_groups(self.rows, self.index.corners)
        return dict(**extra, paired=len(self.rows), skipped=dict(self.skipped), channels=channels,
                    median_change_delta_c=float(np.median([r['change_delta_c'] for r in self.rows])) if self.rows else None,
                    last_pair=self.rows[-1] if self.rows else None)
