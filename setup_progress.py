"""Verify a chronological prefix of a controlled experiment without releasing pace results."""
import json
from pathlib import Path

from controlled_setup import _date, _score
from experiment import fingerprint
from experiment_library import PROGRESS_VERSION, _folder, _id, _now, read
from recordings import digest
from setup_preflight import inspect_run

def service(data,sha):
    path = Path(data)/'tire-service'/(_id(sha)+'.json')
    return digest(path) if path.is_file() else None


def history(data,key):
    snapshots = []
    issues = 0
    for path in _folder(data,key).glob('progress-*.json'):
        try:
            saved = json.loads(path.read_text(encoding='utf8'))
            check = saved['check']
            token = fingerprint(check)
            if (path.stem!='progress-'+token or check['plan_id']!=key or check['version']!=PROGRESS_VERSION
                    or not isinstance(saved['saved_at'],str) or not 1<=len(check['runs'])<=4):
                raise ValueError('Invalid progress record.')
            stale = False
            for r in check['runs']:
                sha = _id(r['sha256'])
                if (not (Path(data)/'recordings'/(sha+'.ibt')).is_file()
                        or service(data,sha)!=r['service_sha256']):
                    stale = True
            snapshots.append(dict(saved,id=token,stale=stale))
        except (ValueError,KeyError,OSError,TypeError):
            issues += 1
    return dict(items=sorted(snapshots,key=lambda x:x['saved_at'],reverse=True),issues=issues)


def verify(data,key,ids,load,write,lock):
    plan = read(data,key)['plan']
    if (not isinstance(ids,list) or not 1<=len(ids)<=4 or not all(isinstance(r,str) and r for r in ids)
            or len(set(ids))!=len(ids)):
        raise ValueError('Select one to four different recordings starting with session 1, run 1.')
    records = []
    seen = set(plan['recordings'])
    for rid in ids:
        run = load(rid)
        sha = (run.get('recording') or {}).get('sha256')
        if not sha or sha in seen:
            raise ValueError('Select distinct original files outside the plan history.')
        seen.add(sha)
        before = service(data,sha)
        report,row = inspect_run(data,plan,run)
        if _date(row)<=plan['latest_history_s']:
            raise ValueError('Select newer recordings than the frozen history.')
        if not row['session_group'] or row['session_group'] in plan['sessions']:
            raise ValueError('Recording needs a positive SubSessionID outside the frozen history.')
        records.append((row,dict(report,run_id=rid,recorded_at=row['recorded_at'],service_sha256=before)))
    records.sort(key=lambda x:_date(x[0]))
    order = ''.join(plan['orders'])
    sessions = []
    runs = []
    directory = Path(data)/'tire-service'
    for i,(row,report) in enumerate(records):
        slot = f'Session {i//2+1}, run {i%2+1}'
        if i and _date(row)<=_date(records[i-1][0]):
            raise ValueError('Recording times must be distinct.')
        if report['setup']!=order[i]:
            raise ValueError(f'{slot} requires setup {order[i]}. Check all settings and earlier runs.')
        group = row['session_group']
        if i%2 and group!=records[i-1][0]['session_group']:
            raise ValueError(f'{slot} must share the previous run’s session ID.')
        if i==2 and group==records[0][0]['session_group']:
            raise ValueError('Session 2 needs a new session ID.')
        runs.append(dict(report,session_id=group))
        if i%2:
            event = _score([records[i-1][0],row],plan,plan['orders'][i//2],directory)
            sessions.append(dict(order=event['order'],matched=event['matched'],excluded=event['excluded'],
                                 reason=event['reason'],usable=len(event['provisional']['pairs']),
                                 documented=len(event['documented']['pairs'])))
    count = len(runs)
    check = dict(version=PROGRESS_VERSION,plan_id=key,runs=runs,sessions=sessions,minimum=plan['minimum'],
                 next_setup=order[count] if count<4 else None,
                 enough_pairs=count==4 and all(s['usable']>=plan['minimum'] for s in sessions),
                 enough_documented=count==4 and all(s['documented']>=plan['minimum'] for s in sessions))
    token = fingerprint(check)
    path = _folder(data,key)/('progress-'+token+'.json')
    with lock:
        if any(service(data,r['sha256'])!=r['service_sha256'] for r in runs):
            raise ValueError('Service records changed. Verify the selection again.')
        if path.exists():
            saved = json.loads(path.read_text(encoding='utf8'))
            if (not isinstance(saved,dict) or fingerprint(saved.get('check'))!=token
                    or not isinstance(saved.get('saved_at'),str)):
                raise ValueError('Existing progress record is damaged. Preserve it for review.')
        else:
            saved = dict(saved_at=_now(),check=check)
            write(path,saved)
    return dict(saved,id=token,stale=False)
