"""Private, append-only records of frozen setup experiments and their scored evidence."""
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re

from analysis import analyze
from calibration import session_group
from controlled_setup import checked_plan, score
from experiment import fingerprint
from recordings import digest, open_recording
from setup_evidence import source
from setup_validation import compare, compatible
from stint_evidence import native_context


PROGRESS_VERSION = 'setup-progress-1'


def _id(value):
    if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{64}',value):
        raise ValueError('Invalid experiment identifier.')
    return value


def validate(frozen):
    p=checked_plan(frozen)
    try:
        key=p['setting']
        a,b=p['baseline'],p['variant']
        valid=(isinstance(key,str) and isinstance(a,dict) and isinstance(b,dict) and a
               and a.keys()==b.keys() and [k for k in a if a[k]!=b[k]]==([key] if key else [])
               and all(isinstance(x,(str,int,float)) and str(x).strip() for x in [*a.values(),*b.values()])
               and (p['orders'] in (['AB','BA'],['BA','AB']) if key else p['orders']==['AA','AA'])
               and type(p['minimum']) is int and 1<=p['minimum']<=50
               and len(p['scope'])==5 and p['scope'][4]==fingerprint(p['analysis'])
               and math.isfinite(p['latest_history_s']) and isinstance(p['sessions'],list)
               and isinstance(p['recordings'],list) and len(p['recordings'])>=2)
        for token in p['recordings']+p['sessions']:
            _id(token)
    except (TypeError,KeyError,IndexError,OverflowError) as exc:
        raise ValueError('Incomplete experiment plan.') from exc
    if not valid:
        raise ValueError('Check schedule, pair minimum, scope and single setup change.')
    return dict(plan=p,plan_id=frozen['plan_id'])


def _folder(data, key):
    return Path(data)/'setup-experiments'/_id(key)


def read(data, key):
    folder=_folder(data,key)
    item=json.loads((folder/'plan.json').read_text(encoding='utf8'))
    if (validate(item)['plan_id']!=key or not isinstance(item.get('name'),str)
            or not isinstance(item.get('saved_at'),str)):
        raise ValueError('Invalid saved experiment.')
    return item


def _now():
    return datetime.now(timezone.utc).isoformat()


def save(data, frozen, name, write):
    item=validate(frozen)
    if not isinstance(name,str) or not 1<=len(name.strip())<=90:
        raise ValueError('Give the experiment a name of 1 to 90 characters.')
    key=item['plan_id']
    path=_folder(data,key)/'plan.json'
    if path.exists():
        return read(data,key)
    item.update(name=name.strip(),saved_at=_now())
    write(path,item)
    return item


def _results(data,key):
    rows=[]
    issues=0
    for path in _folder(data,key).glob('result-*.json'):
        try:
            row=json.loads(path.read_text(encoding='utf8'))
            if (path.stem!='result-'+fingerprint(row['evidence']) or row['evidence']['result']['plan_id']!=key
                    or not isinstance(row['saved_at'],str)):
                raise ValueError('Result fingerprint changed.')
            rows.append(dict(row,id=path.stem[7:]))
        except (ValueError,KeyError,TypeError,OSError):
            issues+=1
    return sorted(rows,key=lambda r:r['saved_at'],reverse=True),issues


def catalog(data):
    items=[]
    issues=0
    for path in (Path(data)/'setup-experiments').glob('*/plan.json'):
        try:
            item=read(data,path.parent.name)
            results,bad=_results(data,item['plan_id'])
            issues+=bad
            items.append(dict(name=item['name'],plan_id=item['plan_id'],saved_at=item['saved_at'],
                              setting=item['plan']['setting'],results=len(results)))
        except (ValueError,KeyError,TypeError,OSError):
            issues+=1
    return dict(items=sorted(items,key=lambda r:r['saved_at'],reverse=True),issues=issues)


def candidates(plan,briefs,load):
    """Use full metadata for newer files. Older library indexes lack build and car IDs."""
    candidates=[]
    seen=set(plan['recordings'])
    for brief in briefs:
        try:
            if brief.get('metadata',{}).get('recorded_at') and datetime.fromisoformat(
                    brief['metadata']['recorded_at']).timestamp() <= plan['latest_history_s']:
                continue
            run=load(brief['id'])
            meta=run['metadata']
            if (datetime.fromisoformat(meta['recorded_at']).timestamp() <= plan['latest_history_s']
                    or [meta.get(k) for k in ('car_id','track_id','configuration','build')]!=plan['scope'][:4]
                    or not run.get('recording') or run['recording']['sha256'] in seen):
                continue
            seen.add(run['recording']['sha256'])
            candidates.append(dict(id=run['id'],filename=run['filename'],recorded_at=meta['recorded_at'],
                                   sha256=run['recording']['sha256']))
        except (ValueError,OSError,KeyError,TypeError):
            continue
    return sorted(candidates,key=lambda r:r['recorded_at'])


def detail(data,key):
    item=read(data,key)
    results,issues=_results(data,key)
    return dict(frozen=item,download=json.dumps(item,ensure_ascii=False,indent=2),results=results,issues=issues)


def repeat_options(data,plan):
    """Only list A/A snapshots matching the crossover protocol and baseline."""
    if not plan['setting']:
        return []
    options = []
    for summary in catalog(data)['items']:
        if summary['setting'] or not summary['results']:
            continue
        key = summary['plan_id']
        saved = read(data,key)
        if compatible(saved['plan'],plan):
            for r in _results(data,key)[0]:
                options.append(dict(plan_id=key,name=saved['name'],result_id=r['id'],saved_at=r['saved_at']))
    return options


def validate_results(data,body):
    def selected(prefix):
        key = _id(body.get(prefix+'_plan'))
        token = _id(body.get(prefix+'_result'))
        item = read(data,key)
        for r in _results(data,key)[0]:
            if r['id']==token:
                return item,r
        raise ValueError('Selected evidence missing or damaged. Refresh the library.')
    return compare(*selected('repeat'),*selected('contrast'))


def _verified_inputs(data,key,token):
    """Bind an explicitly resumed check to its recording contents and service revisions."""
    path=_folder(data,key)/('progress-'+_id(token)+'.json')
    try:
        saved=json.loads(path.read_text(encoding='utf8'))
        check=saved['check']
        if (check['plan_id']==key and check['version']==PROGRESS_VERSION and fingerprint(check)==token
                and isinstance(saved['saved_at'],str) and len(check['runs'])==4):
            return {_id(r['sha256']):r['service_sha256'] for r in check['runs']}
    except (OSError,KeyError,TypeError,ValueError):
        pass
    raise ValueError('Saved verification is incomplete or unavailable. Verify the four recordings again.')


def evaluate(data,key,run_ids,load,write,lock,*,progress_id=None):
    """Rebuild from verified originals, independent of mutable worksheet exclusions."""
    item=read(data,key)
    if (not isinstance(run_ids,list) or len(run_ids)!=4 or not all(isinstance(v,str) for v in run_ids)
            or len(set(run_ids))!=4):
        raise ValueError('Choose four different recordings.')
    expected=_verified_inputs(data,key,progress_id) if progress_id is not None else None
    rows,files,logs=[],{},{}
    directory=Path(data)/'tire-service'
    def service(sha):
        path=directory/(sha+'.json')
        return digest(path) if path.exists() else None
    for rid in run_ids:
        run=load(rid)
        log=open_recording(data,run)
        sha=run['recording']['sha256']
        if sha in files or sha in item['plan']['recordings']:
            raise ValueError('Choose four fresh, distinct recordings outside the plan history.')
        fresh=source(analyze(log.path,recording_sha=sha))
        fresh['session_group']=session_group(log.session.get('WeekendInfo') or {})
        fresh['context']=native_context(log,fresh['laps'])
        if digest(log.path)!=sha:
            raise ValueError('Original recording changed during scoring.')
        lap_labels={str(l['id']):f"S{l['session']} L{l['number']}" for l in fresh['laps']}
        files[sha]=dict(filename=run['filename'],recorded_at=fresh['recorded_at'],laps=lap_labels)
        logs[sha]=service(sha)
        rows.append(fresh)
    if expected is not None and expected!=logs:
        raise ValueError('Recordings or tire records changed since verification. Verify and save progress again.')
    result=score(item,rows,directory if directory.is_dir() else None)
    if any(service(sha)!=sig for sha,sig in logs.items()):
        raise ValueError('Service evidence changed. Score again.')
    evidence=dict(result=result,files=files,service_sha256=logs)
    token=fingerprint(evidence)
    path=_folder(data,key)/('result-'+token+'.json')
    with lock:
        if path.exists():
            existing=json.loads(path.read_text(encoding='utf8'))
            if (not isinstance(existing,dict) or not isinstance(existing.get('saved_at'),str)
                    or fingerprint(existing.get('evidence'))!=token):
                raise ValueError('Existing result damaged. Preserve and inspect the local file before retrying.')
        else:
            write(path,dict(saved_at=_now(),evidence=evidence))
    return dict(result_id=token)
