"""Compare fixed time windows and local non-event passes before the reviewed lap."""
from bisect import bisect_left
from collections import Counter, defaultdict
from statistics import median

from thermal_inputs import UNITS, locate, spearman


WINDOWS = (1, 2, 3)
LOOKBACK = 5


def _summary(rows):
    """One median per onset lap. Use identical valid observations at every width."""
    if not rows:
        return None
    laps = defaultdict(list)
    for row in rows:
        laps[row['lap']].append(row)
    result = dict(pairs=len(rows), laps=len(laps), reference_laps=len({r['prior_lap'] for r in rows}),
                  last_samples=[rows[-1]['sample'], rows[-1]['prior']], channels={})
    result['change_c'] = [median(median(r['change'][i] for r in group) for group in laps.values())
                          for i in range(len(WINDOWS))]
    for name in UNITS:
        groups = [[r for r in group if name in r['inputs']] for group in laps.values()]
        groups = [g for g in groups if g]
        if not groups:
            continue
        deltas, rhos = [], []
        for i in range(len(WINDOWS)):
            x = [round(median(r['inputs'][name][i] for r in g), 6) for g in groups]
            y = [round(median(r['change'][i] for r in g), 6) for g in groups]
            deltas.append(median(x))
            rhos.append(spearman(x, y))
        result['channels'][name] = dict(laps=len(groups), delta=deltas, rho=rhos)
    return result


class Windows:
    """One hold and wheel history. Control exclusion uses both cooling and reheating."""

    def __init__(self, index, keys, origin, hold):
        self.index, self.keys, self.origin, self.hold = index, keys, origin, hold
        self.occupied = set()
        self.ends, self.starts = [], []
        self.groups = defaultdict(lambda: dict(events=0, previous=[], control=[], skipped=Counter()))
        self.used = set()
        self.matched = set()
        self.cached = {}

    def _measure(self, sample, end):
        return [self.index.window(self.origin, sample, end, self.keys, w) for w in WINDOWS]

    def _pair(self, measurements, prior, onset):
        if prior is None:
            return None
        t = self.index.data['SessionTime']
        if t[onset]-t[prior] < 2*WINDOWS[-1]:
            return None
        ref = self._measure(prior, onset)
        if not all(ref):
            return None
        common = set.intersection(*(set(p['inputs']) for p in measurements+ref))
        if not common:
            return None
        return dict(lap=measurements[0]['lap'], prior_lap=ref[0]['lap'], sample=onset, prior=prior,
                    change=[round(a['change_c']-b['change_c'], 6) for a, b in zip(measurements, ref)],
                    inputs={k: [round(a['inputs'][k]-b['inputs'][k], 6) for a, b in zip(measurements, ref)]
                            for k in common})

    def observe(self, phase, onset, confirmed):
        idx = self.index
        if not idx.corners or not idx.ranges:
            return
        # Detector transitions are chronological. Register even unpaired changes.
        self.starts.append(onset)
        self.ends.append(confirmed)
        d = idx.data
        f = d['LapDistPct']
        corner = locate(idx.corners, 100*float(f[onset]))
        lap = float(d['Lap'][onset])
        if corner is None or not lap.is_integer() or lap < 1:
            return
        self.occupied.add((corner, lap))
        key = (phase, corner)
        self.cached.pop(key, None)
        group = self.groups[key]
        group['events'] += 1
        event = self._measure(onset, confirmed)
        if not all(event):
            group['skipped']['short_event'] += 1
            return
        for back in range(1, LOOKBACK+1):
            prior = idx.previous(self.origin, onset, back)
            if prior is None or locate(idx.corners, 100*float(f[prior])) != corner:
                continue
            if back == 1:
                row = self._pair(event, prior, onset)
                if row:
                    group['previous'].append(row)
            if (key, lap) in self.matched:
                break
            if (corner, lap-back) in self.occupied or (key, lap-back) in self.used:
                continue
            # Require an extra hold on either side of the widest reference window.
            span = idx.bounds(self.origin, prior, onset, WINDOWS[-1]+self.hold)
            if not span:
                continue
            left, right, _, _ = span
            j = bisect_left(self.ends, left)
            if j < len(self.starts) and self.starts[j] <= right:
                continue
            row = self._pair(event, prior, onset)
            if row:
                group['control'].append(row)
                self.used.add((key, lap-back))
                self.matched.add((key, lap))
                return
        group['skipped']['repeat_lap' if (key, lap) in self.matched else 'no_control'] += 1

    def summary(self):
        if not self.groups:
            return None
        result = dict(seconds=list(WINDOWS), lookback=LOOKBACK, drops={}, rises={})
        for key, group in self.groups.items():
            phase, corner = key
            if key not in self.cached:
                self.cached[key] = dict(events=group['events'], skipped=dict(group['skipped']),
                                        previous=_summary(group['previous']), control=_summary(group['control']))
            result[phase][corner] = self.cached[key]
        return result
