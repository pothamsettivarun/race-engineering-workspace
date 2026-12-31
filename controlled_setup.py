"""Freeze a two-session crossover, then score new recording inventories against it."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
import json
import math
from pathlib import Path
from statistics import median

from experiment import fingerprint
from repeatability import scope
from setup_evidence import RULES, match_sources
from stint_evidence import LIMITS, screen
from tire_history import WHEELS
from tire_service import attach, setup_relation

PROTOCOL = dict(version=1, matching=RULES, controls=LIMITS, sessions=2, recordings_per_session=2,
                endpoint='median paired B minus A seconds, equal weight per session')


def _signature(row):
    values = row['setup']['candidates']
    return fingerprint(values)


def _date(row):
    try:
        t = datetime.fromisoformat(row['recorded_at'].replace('Z','+00:00'))
        if t.tzinfo is not None:
            return t.timestamp()
    except (AttributeError, ValueError, TypeError):
        pass
    raise ValueError('Need unambiguous recording times with time zones.')


def build(records, current, baseline, setting='', minimum=3, first='AB'):
    """Only the requested setting may change. An empty setting is a same-setup repeat."""
    if (scope(current) != scope(baseline) or not all(current['analysis'].values())
            or any(str(current[k] or '').strip().lower() in ('','unknown','0','-1')
                   for k in ('car_id','track_id','build'))):
        raise ValueError('Use the same known car, track, layout, build and analysis rules.')
    if type(minimum) is not int or not 1 <= minimum <= 50 or first not in ('AB','BA'):
        raise ValueError('Choose 1 to 50 matched laps per session and an AB or BA first order.')
    a, b = baseline['setup'], current['setup']
    relation = setup_relation(a,b)
    if setup_relation(a,a)['status'] != 'same' or (setting and setting not in relation['changed']):
        raise ValueError('Choose a recorded change with complete, comparable settings.')
    base = a['candidates'].copy()
    variant = base.copy()
    if setting:
        variant[setting] = b['candidates'][setting]
    ids = [fingerprint(base),fingerprint(variant)]
    history = {r['recording_sha256']:r for r in records if scope(r)==scope(current) and r['recording_sha256']}
    if any(r['recording_sha256'] not in history for r in (current,baseline)):
        raise ValueError('Attach both original recordings.')
    seen = defaultdict(Counter)
    for r in history.values():
        if r.get('session_group') and r['laps']:
            seen[r['session_group']][_signature(r)] += 1
    represented = sum(c[ids[0]] >= 2 if not setting else bool(c[ids[0]] and c[ids[1]]) for c in seen.values())
    cutoff = max(_date(r) for r in history.values())
    plan = dict(protocol=PROTOCOL, scope=list(scope(current)), analysis=current['analysis'], latest_history_s=cutoff,
                minimum=minimum, setting=setting, orders=[first,first[::-1]] if setting else ['AA','AA'],
                baseline=base, variant=variant, recordings=sorted(history), sessions=sorted(seen.keys() |
                    {r['session_group'] for r in history.values() if r.get('session_group')}),
                library=dict(known_with_laps=len(seen), represented=represented,
                             unidentified=sum(not r.get('session_group') for r in history.values())))
    return dict(plan=plan, plan_id=fingerprint(plan))


def _score(rows, plan, order, service_dir):
    rows = sorted(rows, key=_date)
    if _date(rows[0]) == _date(rows[1]):
        raise ValueError('Recording order is ambiguous.')
    expected = {'A':fingerprint(plan['baseline']), 'B':fingerprint(plan['variant'])}
    if any(_signature(r) != expected[k] for r,k in zip(rows,order)):
        raise ValueError('Run order or setup values differ from the frozen schedule.')
    a,b = rows[::-1] if order=='BA' else rows
    result = match_sources(b,a)
    excluded = Counter()
    provisional, documented = [], []
    contexts = []
    for r in (a,b):
        ctx = r['context']
        ctx = dict(ctx,laps={k:dict(l) for k,l in ctx['laps'].items()})
        if service_dir is not None:
            attach(ctx,r['recording_sha256'],service_dir)
        contexts.append(ctx)
    for p in result['pairs']:
        laps = [c['laps'][str(p[k])] for c,k in zip(contexts,('baseline','current'))]
        reasons = screen(*laps)
        if reasons:
            excluded.update(reasons.values())
            continue
        provisional.append(p)
        states = [[l.get('documented_tires',{}).get(w,{}).get('state') for w in WHEELS] for l in laps]
        if service_dir is None or any(s not in ('new','reused') for side in states for s in side):
            excluded['Undocumented tire use'] += 1
        elif states[0] != states[1]:
            excluded['Tire use differs'] += 1
        else:
            documented.append(p)

    def outcome(pairs):
        return dict(pairs=pairs, median_s=median(p['delta_s'] for p in pairs) if len(pairs)>=plan['minimum'] else None)

    return dict(order=order, session=a['session_group'], files=[r['recording_sha256'] for r in rows],
                matched=len(result['pairs']), reason=result['reason'], excluded=dict(excluded),
                unmatched=result['unmatched'],
                provisional=outcome(provisional), documented=outcome(documented))


def checked_plan(frozen):
    """Preserve the old plan ID when browser JSON drops trailing .0 on known fields."""
    try:
        p = frozen['plan']
        if p['protocol'] != PROTOCOL:
            raise ValueError('Plan protocol changed.')
        if fingerprint(p) != frozen['plan_id']:
            # Browser JSON normalizes whole-valued limits even with a fractional cutoff.
            cutoff = p['latest_history_s']
            p = dict(p, protocol=PROTOCOL, latest_history_s=float(cutoff) if type(cutoff) is int else cutoff)
        if fingerprint(p) != frozen['plan_id']:
            raise ValueError('Plan contents changed.')
        key = p['setting']
        a,b = p['baseline'],p['variant']
        orders = (['AB','BA'],['BA','AB']) if key else (['AA','AA'],)
        valid = (isinstance(key,str) and isinstance(a,dict) and isinstance(b,dict) and a
                 and a.keys()==b.keys() and [k for k in a if a[k]!=b[k]]==([key] if key else [])
                 and all(isinstance(x,(str,int,float)) and str(x).strip() for x in [*a.values(),*b.values()])
                 and p['orders'] in orders and type(p['minimum']) is int and 1<=p['minimum']<=50
                 and isinstance(p['scope'],list) and len(p['scope'])==5 and p['scope'][4]==fingerprint(p['analysis'])
                 and type(p['latest_history_s']) in (int,float) and math.isfinite(p['latest_history_s'])
                 and isinstance(p['sessions'],list) and isinstance(p['recordings'],list) and len(p['recordings'])>=2
                 and all(isinstance(k,str) and k.strip() for k in p['sessions']+p['recordings'])
                 and all(len(set(p[field]))==len(p[field]) for field in ('recordings','sessions')))
        if not valid:
            raise ValueError('Check schedule, pair minimum, scope and single setup change.')
        return p
    except (KeyError, TypeError, OverflowError) as exc:
        raise ValueError('Invalid controlled setup plan.') from exc


def score(frozen, records, service_dir=None):
    plan = checked_plan(frozen)
    if service_dir is not None and not Path(service_dir).is_dir():
        raise ValueError('Supply an existing service sheet directory.')
    sessions, files = defaultdict(list), set(plan['recordings'])
    for r in records:
        sha, group = r['recording_sha256'], r['session_group']
        if not sha or sha in files or not group or group in plan['sessions']:
            raise ValueError('Unknown or reused recording or session.')
        if _date(r) <= plan['latest_history_s']:
            raise ValueError('Use recordings newer than the frozen library history.')
        if list(scope(r)) != plan['scope']:
            raise ValueError('Car, layout, build or analysis changed.')
        files.add(sha)
        sessions[group].append(r)
    if len(sessions) != 2 or any(len(v) != 2 for v in sessions.values()):
        raise ValueError('Supply exactly two fresh sessions with two recordings each.')
    groups = sorted(sessions.values(),key=lambda g:min(map(_date,g)))
    if max(map(_date,groups[0])) >= min(map(_date,groups[1])):
        raise ValueError('Sessions overlap in recording order.')
    events = [_score(rows,plan,order,service_dir) for rows,order in zip(groups,plan['orders'])]

    def combine(key):
        values = [e[key]['median_s'] for e in events]
        if None in values:
            return dict(status='insufficient')
        x,y = values
        return dict(status='scored', median_s=median(values), spread_s=abs(x-y),
                    sign_reversal=x*y < 0, second_run_effect_s=(x-y)/2 if plan['orders'][0]=='AB'
                    else (y-x)/2 if plan['orders'][0]=='BA' else median(values))

    return dict(plan_id=frozen['plan_id'], setting=plan['setting'], minimum=plan['minimum'], mode='contrast' if plan['setting'] else 'repeat',
                events=events, provisional=combine('provisional'), documented=combine('documented'))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('plan',type=Path)
    cli.add_argument('inventory',type=Path)
    cli.add_argument('--service-dir',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args = cli.parse_args()
    frozen, data = [json.loads(p.read_text(encoding='utf8')) for p in (args.plan,args.inventory)]
    result = score(frozen,data['records'],args.service_dir)
    encoded = json.dumps(result,indent=2,allow_nan=False)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
    print(result['mode'], 'provisional', result['provisional']['status'], 'documented',result['documented']['status'])


if __name__ == '__main__':
    main()
