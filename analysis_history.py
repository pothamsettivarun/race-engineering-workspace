"""Read-only analysis previews and explicit, independent recording revisions."""
from __future__ import annotations

import copy
import hashlib
import json

from analysis import ANALYSIS_VERSION, IMPORTER_VERSION, analyze, eligible, summary
from corner_map import load_profile
from lap_quality import RULES
from recordings import open_recording


def analysis_status(run):
    prior = run.get('analysis') or {}
    return {'current_version': ANALYSIS_VERSION, 'current_rules': RULES,
            'current': (prior.get('version'), prior.get('importer'), prior.get('rules')) ==
                       (ANALYSIS_VERSION, IMPORTER_VERSION, RULES),
            'can_reanalyze': bool((run.get('recording') or {}).get('sha256'))}


def set_revision(data, run):
    """Record the profile at analysis time. A later profile edit must not overwrite it."""
    profile = load_profile(data, run)
    run['analysis']['corner_revision'] = (profile or {}).get('revision')
    record_exclusions(run)


def record_exclusions(run):
    if 'analysis' in run:
        excluded = set(run['notes'].get('excluded_laps', []))
        run['analysis']['excluded_lap_keys'] = [lap['key'] for lap in run['laps']
                                                 if lap['id'] in excluded and lap.get('key')]


def span_key(run, lap):
    start, stop = lap.get('sample_start'), lap.get('sample_stop')
    if type(start) is not int or type(stop) is not int or not 0 <= start < stop: return None
    return f"{run['recording']['sha256']}:{start}:{stop}"


def revision_token(run, profile):
    """Bind the preview to the original evidence, notes, profile and review history."""
    material = [run['id'], run.get('recording'), run.get('analysis'), run.get('notes'),
                [(l['id'], l.get('sample_start'), l.get('sample_stop'), l['eligible'], l['duration'],
                  l.get('metrics', {}).get('fuel_used_l'))
                 for l in run['laps']], run.get('ai_history'), run.get('experiments'),
                ANALYSIS_VERSION, IMPORTER_VERSION, RULES, profile]
    return hashlib.sha256(json.dumps(material, sort_keys=True, separators=(',',':')).encode()).hexdigest()


def prepare_revision(data, old):
    log = open_recording(data, old)
    new = analyze(log.path, recording_sha=old['recording']['sha256'])
    new['recording'] = copy.deepcopy(old['recording'])
    new['filename'] = old['filename']
    new['ai_history'] = []
    new['notes'] = copy.deepcopy(old['notes'])
    new['notes'].pop('verdict_context', None)
    new['notes'].update(verdict='untested', verdict_notes='', excluded_laps=[])
    if 'project_title' in old: new['project_title'] = old['project_title']
    by_key = {lap['key']: lap for lap in new['laps']}
    old_by_id = {lap['id']: lap for lap in old['laps']}
    unmatched = []
    for lap_id in old['notes'].get('excluded_laps', []):
        prior = old_by_id.get(lap_id, {})
        found = by_key.get(span_key(old, prior))
        if found is None:
            unmatched.append({'id': lap_id, 'number': prior.get('number')})
        else:
            new['notes']['excluded_laps'].append(found['id'])
    set_revision(data, new)
    new['summary'] = summary(new)
    before = {span_key(old,l): l for l in eligible(old) if span_key(old,l)}
    after = {l['key']: l for l in eligible(new)}
    # Only compare measurements from identical raw sample spans. A change in
    # lap eligibility or an unmatched segment is reported separately.
    saved_burn = {span_key(old,l):l.get('metrics', {}).get('fuel_used_l') for l in old['laps']}
    fuel_changes = []
    for lap in new['laps']:
        prior = saved_burn.get(lap['key'])
        burn = lap['metrics'].get('fuel_used_l')
        if lap['complete'] and prior is not None and burn is not None and prior != burn:
            fuel_changes.append(abs(burn-prior))
    original_count = len(eligible(old))
    token = revision_token(old, new['analysis']['corner_revision'])
    preview = {'source_id': old['id'], 'token': token, 'version': ANALYSIS_VERSION,
               'before': summary(old), 'after': new['summary'],
               'importer': IMPORTER_VERSION,
               'fuel_changes': {'count':len(fuel_changes), 'largest_l':round(max(fuel_changes,default=0),5)},
               'newly_eligible': [l['number'] for k,l in after.items() if k not in before],
               'no_longer_eligible': [l['number'] for k,l in before.items() if k not in after],
               'unknown_original_spans': original_count-len(before),
               'matched_exclusions': len(new['notes']['excluded_laps']),
               'unmatched_exclusions': unmatched, 'original_verdict': old['notes'].get('verdict'),
               'original_answers': len(old.get('ai_history', [])),
               'corrected': [l['number'] for l in new['laps'] if l['corrected_boundary']]}
    new['analysis']['previous'] = preview
    return new, preview
