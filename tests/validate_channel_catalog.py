"""Optional read-only cross-check against retained IBTs. Print aggregate counts only."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from analysis import analyze
from channel_catalog import query
from lap_quality import distance_view
from recordings import open_recording


def validate(data):
    sizes,checks = [],Counter()
    for path in (data/'recordings').glob('*.ibt'):
        source = dict(id='local',recording=dict(sha256=path.stem))
        log = open_recording(data,source)
        run = dict(analyze(path,recording_sha=path.stem),**source)
        laps = [l for l in run['laps'] if l['eligible']][:2] or run['laps'][:1]
        if not laps:
            checks['no_laps'] += 1
            continue
        args = dict(lap_ids=[l['id'] for l in laps],distance_range=[15.,25.],pixels=320)
        channels = {c['name']:c for c in query(data,run,args)['channels']}
        if set(channels)!=set(log.headers):
            raise ValueError('Catalog differs from the recording header.')
        sizes.append(len(channels))
        for wheel in ('LF','RF','LR','RR'):
            for key,unit in [('shockDefl','m'),('shockVel','m/s'),('rideHeight','m')]:
                name = wheel+key
                if name not in channels:
                    checks['missing'] += 1
                    continue
                c = channels[name]
                if c['status']!='scalar' or c['recorded']!=unit or c['type'] not in ('float32','float64'):
                    checks['unsupported_layout'] += 1
                    continue
                if c['factor']!=1000 or c['display']!='m'+unit:
                    raise ValueError('Unexpected suspension display convention.')
                result = query(data,run,dict(args,channel=name))
                json.dumps(result,allow_nan=False)
                for lap,row in zip(laps,result['rows'],strict=True):
                    start = lap['sample_start']
                    arrays = log.read_samples(['LapDistPct',name],start,lap['sample_stop'])
                    axis = distance_view(arrays['LapDistPct'])*100
                    span = (axis>=15)&(axis<=25)
                    ids = np.flatnonzero(span & np.isfinite(arrays[name]))
                    expected = 'available' if ids.size else 'invalid' if span.any() else 'empty'
                    if row['status']!=expected:
                        raise ValueError('Unexpected sample availability.')
                    checks[expected] += 1
                    if not ids.size:
                        continue
                    values = arrays[name][ids].astype(float)*1000
                    if len(ids)!=row['valid_sample_count']:
                        raise ValueError('Finite reading count mismatch.')
                    for stat,op in [('max',np.argmax),('min',np.argmin)]:
                        pos = op(values)
                        sample = start+ids[pos]
                        trace = row['trace']
                        if (row[stat]!=values[pos] or trace[stat]['sample']!=sample
                                or sample not in trace['sample'] or trace['y'][trace['sample'].index(sample)]!=values[pos]):
                            raise ValueError('Extreme or original index mismatch.')
                        checks[stat] += 1
    if not sizes or not checks['available']:
        raise ValueError('No retained laps with comparable suspension readings.')
    return dict(files=len(sizes),header_range=[min(sizes),max(sizes)],checks=checks)


if __name__=='__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('data',type=Path,help='Workspace data directory containing recordings/')
    print(json.dumps(validate(cli.parse_args().data),indent=2))
