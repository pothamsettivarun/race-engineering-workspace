"""Compare a saved crossover with earlier same-setup drift, at two evidence levels."""
from statistics import median

from controlled_setup import _date
from experiment import fingerprint


def compatible(repeat, contrast):
    return (not repeat['setting'] and bool(contrast['setting'])
            and fingerprint(repeat['baseline'])==fingerprint(contrast['baseline'])
            and all(repeat[k]==contrast[k] for k in ('scope','protocol','minimum')))


def _span(values, minimum):
    """Range including the full median. Respect the frozen minimum in every deletion."""
    if len(values)<=minimum:
        return None
    ordered = sorted(values)
    # Removing either extreme bounds all possible one-pair-deleted medians.
    return [round(median(ordered[:-1]),5),round(median(ordered[1:]),5)]


def sensitivity(events,key,minimum):
    rows = []
    for e in events:
        pairs = e[key]['pairs']
        values = [p['delta_s'] for p in pairs]
        center = median(values) if len(values)>=minimum else None
        if center!=e[key]['median_s']:
            raise ValueError('Saved session median differs from its matched pairs.')
        # Pair differences are stored to 0.1 ms. Half a tick is exact for even-sample medians.
        rows.append(dict(order=e['order'],pairs=len(values),median_s=None if center is None else round(center,5),
                         deletion_range_s=_span(values,minimum)))
    result = dict(sessions=rows)
    if any(r['median_s'] is None for r in rows):
        return dict(result,status='insufficient')
    a,b,x,y = [r['median_s'] for r in rows]
    drift = max(abs(a),abs(b))
    result.update(max_drift_s=drift,contrast_s=median([x,y]),direction_reversed=x*y<0,
                  smaller_margin_s=round(min(abs(x),abs(y))-drift,5))
    if x*y<=0:
        return dict(result,status='mixed_direction' if x*y<0 else 'zero_contrast')
    if min(abs(x),abs(y))<=drift:
        return dict(result,status='within_drift')
    if any(r['deletion_range_s'] is None for r in rows):
        return dict(result,status='at_minimum')
    # Deliberately stress all four sessions, allowing one deletion in each.
    bound = max(abs(v) for r in rows[:2] for v in r['deletion_range_s'])
    effect = min((1 if x>0 else -1)*v for r in rows[2:] for v in r['deletion_range_s'])
    return dict(result,status='separated' if effect>bound else 'pair_sensitive',
                deletion_margin_s=round(effect-bound,5))


def compare(repeat, control, contrast, test):
    """Require disjoint, chronological sessions and pinned evidence snapshots."""
    if not compatible(repeat['plan'],contrast['plan']):
        raise ValueError('Use the same baseline, car, layout, build, analysis and pair minimum.')
    groups,files,events,dates = set(),set(),[],[]
    for frozen,row in ((repeat,control),(contrast,test)):
        data = row['evidence']
        result = data['result']
        if (row['id']!=fingerprint(data) or result['plan_id']!=frozen['plan_id']
                or [e['order'] for e in result['events']]!=frozen['plan']['orders']):
            raise ValueError('Saved evidence differs from the selected experiment.')
        for e in result['events']:
            if (not e['session'] or e['session'] in groups or len(set(e['files']))!=2
                    or files.intersection(e['files'])):
                raise ValueError('Use four distinct sessions and eight distinct recordings.')
            groups.add(e['session'])
            files.update(e['files'])
            events.append(e)
            dates.extend(_date(data['files'][k]) for k in e['files'])
    if any(a>=b for a,b in zip(dates,dates[1:])):
        raise ValueError('Run both A/A sessions before the crossover with distinct recording times.')
    minimum = contrast['plan']['minimum']
    return dict(version='setup-validation-1',repeat_plan=repeat['plan_id'],repeat_result=control['id'],
                contrast_plan=contrast['plan_id'],contrast_result=test['id'],minimum=minimum,
                scope='Observed drift and deletion sensitivity only. No statistical confidence or causal claim.',
                session_ids=[e['session'] for e in events],recording_times_s=dates,
                provisional=sensitivity(events,'provisional',minimum),
                documented=sensitivity(events,'documented',minimum))
