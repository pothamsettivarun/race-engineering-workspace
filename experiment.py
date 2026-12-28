"""Identity, lap selection and provenance for setup experiments."""
from __future__ import annotations

import hashlib
import json
import statistics
from datetime import datetime, timezone


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()
    return hashlib.sha256(data).hexdigest()


def notes_revision(run):
    return fingerprint(run['notes'])


def incompatibilities(current, baseline):
    a, b = current['metadata'], baseline['metadata']
    reasons = []
    if current.get('id') and current.get('id') == baseline.get('id'):
        reasons.append('Choose two different runs.')
    for field, label in [('track_id','Circuit'), ('car_id','Car')]:
        ids = [str(m.get(field) or '').strip() for m in (a,b)]
        if not all(ids) or any(v in ('0', '-1', 'None') for v in ids):
            reasons.append(f'{label} identity is missing. Verify both imports.')
        elif ids[0] != ids[1]:
            reasons.append(f'{label} IDs differ.')
    if (a.get('configuration') or '').strip().casefold() != (b.get('configuration') or '').strip().casefold():
        reasons.append('Track layouts differ.')
    return reasons


def recording_id(run):
    return (run.get('recording') or {}).get('sha256') or (run.get('analysis') or {}).get('recording_sha256')


def comparison_revision(run):
    """Only inputs that can change the experiment, never the verdict itself."""
    m, notes, analysis = run['metadata'], run['notes'], run.get('analysis') or {}
    return fingerprint({
        'id':run['id'], 'recording':recording_id(run),
        'analysis':{k:analysis.get(k) for k in ('version','importer','rules','corner_revision')},
        'metadata':{k:m.get(k) for k in ('car_id','track_id','configuration','car','track','build','setup_flat','setup_name')},
        'brief':{k:notes.get(k) for k in ('objective','vision','setup_label','feedback','manual_conditions','setup_notes','changes')},
        'excluded': sorted(set(notes.get('excluded_laps', []))),
        'laps':[(l['id'], l['number'], l.get('session'), l.get('sample_start'), l.get('sample_stop'),
                 l['eligible'], l['duration'], l.get('reasons'), l.get('metrics')) for l in run['laps']],
        'conditions':{k:{key:v.get(key) for key in ('start','end','min','max','unit')} for k,v in run.get('conditions',{}).items()}
    })


def cohort(run, included, stats):
    meta, notes = run['metadata'], run['notes']
    analysis = run.get('analysis') or {}
    exclusions = set(notes.get('excluded_laps',[]))
    def median(key):
        vals = [l['metrics'][key] for l in included if l.get('metrics',{}).get(key) is not None]
        return statistics.median(vals) if vals else None
    return {'run_id':run['id'], 'filename':run.get('filename'),
            'setup_label':notes.get('setup_label') or meta.get('setup_name'),
            'recorded_at':meta.get('recorded_at'), 'recording_sha256':recording_id(run),
            'analysis_version':analysis.get('version'), 'rules':analysis.get('rules'),
            'track_id':meta.get('track_id'), 'configuration':meta.get('configuration'),
            'car_id':meta.get('car_id'), 'build':meta.get('build'), 'objective':notes.get('objective'),
            'summary':stats, 'revision':comparison_revision(run),
            'manual_conditions':notes.get('manual_conditions') or '',
            'omitted_laps':[{'id':l['id'],'number':l['number'],'session':l.get('session'),
                             'manual':l['id'] in exclusions,'reasons':l.get('reasons',[])}
                            for l in run['laps'] if not l['eligible'] or l['id'] in exclusions],
            'median_start_fuel':median('fuel_start_l'), 'median_track_temp':median('TrackTemp'),
            'included':[{k:l.get(k) for k in ('id','number','session','sample_start','sample_stop','duration','corrected_boundary')}
                        for l in included],
            'manual_exclusions':[l['id'] for l in run['laps'] if l['id'] in exclusions],
            'flagged':[l['id'] for l in run['laps'] if not l['eligible']]}


def comparison_context(current, baseline, selected, reference, summary, prior):
    context = {'current':cohort(current, selected, summary), 'baseline':cohort(baseline, reference, prior)}
    context['token'] = fingerprint([context[side]['revision'] for side in ('current', 'baseline')])
    return context


def bind_verdict(result, token, verdict):
    if token != result['evidence']['token']:
        raise ValueError('The comparison changed. Refresh both runs and review the lap selection again.')
    if not result['compatible']:
        raise ValueError('Choose a compatible baseline before saving an experiment verdict.')
    if verdict in ('keep','revert') and not result['independent']:
        raise ValueError('Keep and revert need two independent recordings with eligible laps.')
    return {**result['evidence'], 'captured_at':datetime.now(timezone.utc).isoformat(),
            **{key:result[key] for key in ('median_delta','best_delta','warnings','verdict','independent','setup_changes')}}


def verdict_state(run, read_run):
    saved = run['notes'].get('verdict_context')
    if not saved:
        return 'legacy' if run['notes'].get('verdict','untested') != 'untested' or run['notes'].get('verdict_notes') else 'none'
    if saved['current']['revision'] != comparison_revision(run): return 'current_changed'
    try:
        other = read_run(saved['baseline']['run_id'])
    except (ValueError, OSError):
        return 'baseline_missing'
    return 'current' if saved['baseline']['revision'] == comparison_revision(other) else 'baseline_changed'
