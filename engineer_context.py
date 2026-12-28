"""Build a finite, auditable first request. Native evidence stays in the tools."""
from __future__ import annotations

import json

from analysis import compare, findings

PROMPT_LIMIT = 180_000


def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def size(value):
    return len(pack(value).encode())


def take(items, budget):
    result = []
    for item in items:
        cost = size(item)+1
        if cost > budget: break
        budget -= cost
        result.append(item)
    return result


def excerpt(text, limit):
    """Keep text valid even for long multi-byte and escaped strings."""
    if not isinstance(text,str) or size(text)<=limit: return text
    lo, hi = 0, min(len(text),limit)
    while hi-lo>1:
        mid = (lo+hi)//2
        if size(text[:mid]) <= limit-32: lo=mid
        else: hi=mid
    return text[:lo]+'… [excerpt]'


def brief(run, catalog, laps, corners):
    """Bound each category independently so one long field cannot hide the other run."""
    metadata = run['metadata']
    details = {key:excerpt(metadata.get(key),384) for key in (
        'car','car_id','track','track_id','configuration','track_length_m','build','recorded_at',
        'session_type','fixed_setup','setup_name','tick_rate','duration')}
    selection = {key:excerpt(run['notes'].get(key,''),1200) for key in (
        'setup_label','objective','vision','feedback','setup_notes','changes','manual_conditions')}
    trimmed = [key for key,value in selection.items() if value!=run['notes'].get(key,'')]
    result = {'metadata':details, 'notes':selection, 'note_excerpts':trimmed,
              'manual_exclusions':len(run['notes'].get('excluded_laps',[])),
              'analysis':{k:(run.get('analysis') or {}).get(k) for k in ('version','rules','importer','corner_revision')},
              'conditions':{k:{a:v.get(a) for a in ('start','end','min','max','unit')} for k,v in run['conditions'].items()},
              'catalog':{}}
    for name, entries, budget in [('laps',laps,8400),('channels',catalog['channels'],7500),
                                  ('setup',catalog['setup'],9300),('corners',corners,4800)]:
        visible=take(entries,budget)
        total=len(catalog.get(name,entries))
        result[name]=visible
        result['catalog'][name]={'included':len(visible),'total':total}
    return result


def build_prompt(run, baseline, investigation, question, sources, project):
    initial = investigation.initial()
    omitted = []
    for item in initial['runs']:
        for key, counts in item['catalog'].items():
            if counts['included'] < counts['total']:
                omitted.append(f"{item['run_id'][:8]} {key}: {counts['included']} of {counts['total']} in initial context.")
        if item['note_excerpts']:
            omitted.append(f"{item['run_id'][:8]} shortened notes: "+', '.join(item['note_excerpts']))
    evidence = {'full_resolution_access':initial,
                'context_limits':omitted,
                'interpretation':'Summaries describe the complete eligible cohort. Tools are limited to the chosen scope. '
                                 'For omitted details, page list_evidence by section and run_id.'}
    if baseline:
        result = compare(run,baseline)
        comparison = {k:result[k] for k in ('current_id','baseline_id','median_delta','best_delta','verdict',
                                             'warnings','compatible','independent')}
        changes = result['setup_changes']
        comparison['setup_changes'] = take(changes,9000)
        comparison['setup_change_count'] = len(changes)
        if len(changes)>len(comparison['setup_changes']): omitted.append('Setup changes abbreviated. Page both setup catalogs.')
        evidence['comparison']=comparison
    if project:
        evidence['development_project']={k:excerpt(project.get(k),1024) for k in ('title','objective','vision')
                                         if isinstance(project.get(k),str)}
    scoped = investigation.manifest
    # Previous answers may describe an old baseline, another region or stale exclusions.
    history = [e for e in run.get('ai_history',[]) if
               (e.get('evidence_manifest') or {}).get('revisions')==scoped['revisions'] and
               (e.get('evidence_manifest') or {}).get('scope')==scoped['scope'] and
               not e['evidence_manifest'].get('outdated') and
               all(((e['evidence_manifest'].get('profiles') or {}).get(rid) or {}).get('revision') ==
                   (profile or {}).get('revision') for rid,profile in scoped['profiles'].items())]
    latest = [{k:excerpt(entry.get(k,''),2800) for k in ('question','answer')} for entry in reversed(history[-3:])]
    provided = take(sources,16500)
    evidence['private_sources']=provided
    if len(provided)<len(sources): omitted.append('Some matched source excerpts did not fit. Use read_knowledge.')
    evidence['recent_conversation']=list(reversed(take(latest,8500)))
    if len(evidence['recent_conversation'])<len(run.get('ai_history',[])):
        omitted.append('Only recent exchanges with matching evidence and scope can be included.')
    local = findings(run)
    evidence['findings']=take(local,7500)
    if len(evidence['findings'])<len(local):omitted.append('Local findings abbreviated.')
    prompt='Measured run context:\n'+pack(evidence)+'\nDriver question:\n'+question
    length=len(prompt.encode())
    if length>PROMPT_LIMIT:
        raise ValueError('Run metadata exceeds the context budget. Review unusually long source fields before retrying.')
    scoped['prompt']={'bytes':length,'byte_limit':PROMPT_LIMIT,'limits':omitted,
                      'source_count':len(provided),'previous_answers':len(evidence['recent_conversation']),
                      'runs':[{k:item[k] for k in ('run_id','representative_lap_ids','catalog')} for item in initial['runs']]}
    return prompt, provided
