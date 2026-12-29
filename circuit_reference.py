"""Build a private, offline driven-path reference from a Stint calibration inventory."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

import numpy as np

from analysis import analyze
from calibration import session_group
from experiment import fingerprint
from recordings import digest
from setup_evidence import source
from telemetry import IBT

VERSION = 'driven-reference-1'
SPACINGS = (1, 2, 5)
WINDOW_M = 10
SEAM_BLEND_M = 50
MAX_SEAM_M = 10


def local_xyz(lat, lon, alt, origin):
    """Local east/north/up in metres. Use WGS84 radii at a shared origin."""
    latitude, longitude, altitude = origin
    phi = np.deg2rad(latitude)
    e2 = 6.69437999014e-3
    factor = 1 - e2 * np.sin(phi)**2
    east = (6378137 / np.sqrt(factor) + altitude) * np.cos(phi)
    north = 6378137 * (1 - e2) / factor**1.5 + altitude
    dl = (np.asarray(lon) - longitude + 180) % 360 - 180
    return np.column_stack((east*np.deg2rad(dl), north*np.deg2rad(np.asarray(lat)-latitude),
                            np.asarray(alt)-altitude))


def crossing_trace(raw, lap, rate):
    """Bracket both crossings with original samples. Never extrapolate across a gap."""
    lo, hi = lap['sample_start'], lap['sample_stop']
    if lo < 1 or hi >= len(raw['SessionTime']) or hi-lo < 3:
        raise ValueError('Missing adjacent crossing samples')
    section = slice(lo-1, hi+1)
    p = raw['LapDistPct'][section].astype(float)
    time = raw['SessionTime'][section].astype(float)
    gps = np.column_stack([raw[k][section] for k in ('Lat', 'Lon', 'Alt')])
    if not all(np.isfinite(x).all() for x in (gps, time, p)):
        raise ValueError('Missing GPS or timing values')
    if np.any(np.abs(gps[:, 0]) > 90) or np.any(np.abs(gps[:, 1]) > 180):
        raise ValueError('Invalid GPS coordinates')
    if 'SessionNum' in raw and np.any(raw['SessionNum'][section] != lap['session']):
        raise ValueError('Session break at crossing')
    dt = np.diff(time)
    if np.any(dt < 0) or np.max(dt) > 3/rate + 1e-6:
        raise ValueError('Clock discontinuity or gap')
    # Geometry is parameterized by distance. Allow an isolated repeated clock
    # inside the lap only with independent tick continuity. Never derive speed
    # from these intervals or interpolate a crossing across a frozen clock.
    equal = dt == 0
    if equal.any():
        if (equal[0] or equal[-1] or np.any(equal[1:] & equal[:-1]) or 'SessionTick' not in raw
                or np.any(np.diff(raw['SessionTick'][section].astype(float))[equal] != 1)):
            raise ValueError('Unresolved repeated timestamp')
    if not (.97 <= p[0] <= 1 and 0 <= p[1] <= .03 and .97 <= p[-2] <= 1 and 0 <= p[-1] <= .03):
        raise ValueError('Timing line not bracketed')
    p[0] -= 1
    p[-1] += 1
    if np.min(np.diff(p)) <= 0 or np.max(np.diff(p)) > .005:
        raise ValueError('Nonmonotonic or incomplete distance')
    grid = np.r_[0., p[(p > 0) & (p < 1)], 1.]
    aligned = np.column_stack([np.interp(grid, p, col) for col in gps.T])
    stamps = np.interp(grid, p, time)
    return grid, aligned, stamps-stamps[0]


def geometry(xyz, radius=1):
    """Closed polyline without a duplicate final node. Left turns are positive."""
    xyz = np.asarray(xyz, dtype=float)
    if radius < 1 or len(xyz) <= 2*radius or not np.isfinite(xyz).all():
        raise ValueError('Insufficient geometry')
    segments = np.linalg.norm(np.roll(xyz, -1, axis=0)-xyz, axis=1)
    back = xyz - np.roll(xyz, radius, axis=0)
    front = np.roll(xyz, -radius, axis=0) - xyz
    chord = front + back
    norm = lambda a: np.linalg.norm(a[:, :2], axis=1)
    width = norm(chord)
    denom = norm(back)*norm(front)*width
    if np.min(segments) <= 1e-6 or np.min(denom) <= 1e-9:
        raise ValueError('Collapsed reference segment')
    curvature = 2 * (back[:, 0]*front[:, 1] - back[:, 1]*front[:, 0]) / denom
    tangent = chord[:, :2]/width[:, None]
    return {'length_m': float(segments.sum()), 'distance_m': np.r_[0., np.cumsum(segments[:-1])],
            'curvature_per_m': curvature, 'grade': chord[:, 2]/width, 'tangent': tangent}


def boundary_margin(stations, offsets, edges, right, left, half_width):
    """Exact lateral clearance for linear offsets and bounds, including interior edge knots.

    The caller must supply a common unwrapped distance domain and lateral footprint.
    Missing bounds cannot qualify a path. This is a geometry check, not a tire rule.
    """
    s, y, x, low, high = (np.asarray(v, float) for v in (stations, offsets, edges, right, left))
    if any(v.ndim != 1 or not np.isfinite(v).all() for v in (s, y, x, low, high)):
        raise ValueError('Missing or invalid boundary coverage')
    if (len(s) != len(y) or len(x) != len(low) or len(x) != len(high) or min(len(s), len(x)) < 2
            or np.any(np.diff(s) <= 0) or np.any(np.diff(x) <= 0) or x[0] > s[0] or x[-1] < s[-1]
            or np.any(low > high) or not np.isfinite(half_width) or half_width < 0):
        raise ValueError('Invalid geometry or incomplete boundary coverage')
    knots = np.union1d(s, x[(x > s[0]) & (x < s[-1])])
    center = np.interp(knots, s, y)
    gaps = np.minimum(center - np.interp(knots, x, low), np.interp(knots, x, high) - center) - half_width
    i = np.argmin(gaps)
    return {'margin_m': float(gaps[i]), 'at_m': float(knots[i]), 'feasible': bool(gaps[i] >= 0)}


def read_sources(records, folder):
    traces, omitted, identity, origin = [], [], None, None
    seen = set()
    for record in sorted(records, key=lambda r: r['recording_sha256']):
        key = record['recording_sha256']
        if not re.fullmatch('[0-9a-f]{64}', key) or key in seen:
            raise ValueError('Invalid or repeated source identifier.')
        seen.add(key)
        path = folder / (key + '.ibt')
        if digest(path) != key:
            raise ValueError('Source checksum mismatch.')
        run = analyze(path, recording_sha=key)
        verified = source(run)
        if any(record[k] != verified[k] for k in ('laps', 'omitted', 'analysis', 'setup', 'car_id',
                                                  'track_id', 'configuration', 'build')):
            raise ValueError('Inventory no longer matches original analysis. Regenerate it.')
        meta = run['metadata']
        this = {k: meta[k] for k in ('car_id', 'track_id', 'configuration', 'build', 'track_length_m')}
        if any(str(this[k] or '').lower() in ('', '0', '-1', 'unknown') for k in ('car_id', 'track_id', 'build')):
            raise ValueError('Unknown car, track or build.')
        if identity is not None and identity != this:
            raise ValueError('Choose a single car, track layout and build.')
        identity = this
        log = IBT(path, False)
        group = session_group(log.session.get('WeekendInfo') or {})
        if group != record['session_group']:
            raise ValueError('Session grouping changed. Regenerate the inventory.')
        keys = ['Lat', 'Lon', 'Alt', 'SessionTime', 'LapDistPct']
        keys.extend(k for k in ('SessionNum','SessionTick') if k in log.headers)
        if any(log.headers.get(k, {}).get('unit') != unit for k, unit in [('Lat','deg'),('Lon','deg'),('Alt','m')]):
            raise ValueError('GPS latitude and longitude in degrees and altitude in meters are required.')
        raw = log.read_samples(keys)
        for lap in verified['laps']:
            ref = {'recording': key, 'session_group': group, 'id': lap['id'], 'lap': lap['number'],
                   'session': lap['session'], 'sample_start': lap['sample_start'], 'sample_stop': lap['sample_stop']}
            try:
                p, gps, elapsed = crossing_trace(raw, lap, log.tick_rate)
                anchor = gps[0].tolist() if origin is None else origin
                xyz = local_xyz(*gps.T, anchor)
                seam = float(np.linalg.norm(xyz[-1]-xyz[0]))
                if seam > MAX_SEAM_M:
                    raise ValueError('Crossing endpoints too far apart')
                if np.max(np.linalg.norm(np.diff(xyz, axis=0), axis=1)) > 10:
                    raise ValueError('GPS step exceeds 10 m')
                if np.max(np.abs(xyz)) > 50000:
                    raise ValueError('Outside local coordinate domain')
                origin = anchor
                traces.append((p, xyz, elapsed, {**ref, 'closure_m': seam,
                               'repeated_times': int(np.count_nonzero(np.diff(elapsed) == 0)),
                               'interpolated_time_s': float(elapsed[-1]), 'sample_time_s': lap['duration']}))
            except ValueError as exc:
                omitted.append({**ref, 'reason': str(exc)})
        if digest(path) != key:
            raise ValueError('Source changed while reading.')
    if not traces:
        raise ValueError('No usable laps with adjacent GPS crossings.')
    return identity, origin, traces, omitted


def grid_reference(traces, nominal_m, spacing):
    """Median by recording group at the same simulator distance fraction."""
    count = round(nominal_m / spacing)
    if not 50 <= count <= 50000:
        raise ValueError('Grid is outside the supported circuit length range.')
    grid = np.linspace(0, 1, count+1)
    paths = np.empty((len(traces), count+1, 3))
    grouped = {}
    for i, (p, xyz, elapsed, meta) in enumerate(traces):
        for k in range(3):
            paths[i, :, k] = np.interp(grid, p, xyz[:, k])
        grouped.setdefault(meta['session_group'] or meta['recording'], []).append(i)
    centers = [np.median(paths[indices], axis=0) for indices in grouped.values()]
    curve = np.median(centers, axis=0)
    # Feather the difference between successive crossings into a common join.
    offset = curve[-1] - curve[0]
    weight = np.clip(1 - np.minimum(grid, 1-grid)*nominal_m/SEAM_BLEND_M, 0, 1)
    blend = weight**2 * (3-2*weight) * np.where(grid < .5, .5, -.5)
    curve += blend[:, None]*offset
    xyz = curve[:-1]
    radius = max(1, round(WINDOW_M*count/nominal_m))
    stats = geometry(xyz, radius)
    tx, ty = stats['tangent'].T
    dx, dy = (paths[:, :-1, :2] - xyz[:, :2]).transpose(2, 0, 1)
    lateral = tx*dy - ty*dx
    longitudinal = tx*dx + ty*dy
    # These quantiles describe the sample, never drivable or legal edges.
    low, high = np.percentile(lateral, [5, 95], axis=0)
    segments = np.diff(np.r_[stats['distance_m'], stats['length_m']])
    overall = {'target_spacing_m': spacing, 'nodes': count, 'length_m': stats['length_m'],
               'before_join_m': float(np.linalg.norm(offset)), 'max_join_adjustment_m': float(np.linalg.norm(offset)/2),
               'last_segment_m': float(segments[-1]), 'median_segment_m': float(np.median(segments)),
               'peak_abs_curvature_per_m': float(np.max(np.abs(stats['curvature_per_m']))),
               'peak_abs_grade': float(np.max(np.abs(stats['grade']))),
               'p95_abs_along_track_residual_m': float(np.percentile(np.abs(longitudinal), 95))}
    profile = {'fraction': grid[:-1], 'distance_m': stats['distance_m'], 'east_m': xyz[:, 0],
               'north_m': xyz[:, 1], 'up_m': xyz[:, 2], 'curvature_per_m': stats['curvature_per_m'],
               'grade': stats['grade'], 'observed_left_p95_m': high, 'observed_left_p05_m': low}
    return overall, profile, lateral


def build_reference(inventory, folder):
    if inventory.get('schema') != 'calibration-2':
        raise ValueError('Use an updated calibration inventory.')
    identity, origin, traces, omitted = read_sources(inventory['records'], folder)
    nominal = identity['track_length_m']
    if not nominal or not np.isfinite(nominal) or not 250 <= nominal <= 50000:
        raise ValueError('Missing or unsupported nominal track length.')
    checks, profile, laps = [], {}, []
    for spacing in SPACINGS:
        check, grid, lateral = grid_reference(traces, nominal, spacing)
        checks.append(check)
        if spacing == 2:
            profile = {name: values.tolist() for name, values in grid.items()}
            for row, (_, _, _, meta) in zip(lateral, traces):
                laps.append({**meta, 'p95_abs_offset_m': float(np.percentile(abs(row), 95)),
                             'offset_m': np.round(row, 4).tolist()})
    return {'version': VERSION, 'scope': 'development only', 'identity': identity,
            'source_revision': fingerprint(sorted((r['recording_sha256'], r['analysis'], r['laps'])
                                                    for r in inventory['records'])),
            'origin_lat_lon_alt': origin, 'profile': profile, 'grid_checks': checks,
            'profile_target_spacing_m': 2, 'tangent_half_window_m': WINDOW_M, 'seam_blend_m': SEAM_BLEND_M,
            'max_accepted_seam_m': MAX_SEAM_M, 'laps': laps, 'omitted': omitted,
            'path': 'median of per-event medians at equal LapDistPct, unknown events grouped by recording',
            'signs': 'positive offset and curvature left, positive grade uphill',
            'legal_edges': None, 'banking': None, 'conservative_lap_time_s': None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    parser.add_argument('--recordings', type=Path, default=Path('data/recordings'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Choose a new output path.')
    result = build_reference(json.loads(args.inventory.read_text(encoding='utf8')), args.recordings)
    payload = json.dumps(result, sort_keys=True, allow_nan=False, separators=(',', ':'))
    with args.output.open('x', encoding='utf8', newline='\n') as f:
        f.write(payload+'\n')
    print(f"{len(result['laps'])} projected laps, {len(result['omitted'])} omitted. "
          "Driven path only. Legal limits unknown.")
    for check in result['grid_checks']:
        print(f"{check['target_spacing_m']} m grid · {check['length_m']:.2f} m path · "
              f"{check['before_join_m']:.3f} m raw join gap")


if __name__ == '__main__':
    main()
