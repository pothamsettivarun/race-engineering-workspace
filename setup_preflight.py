"""Read-only session preparation from frozen plans and previous IBTs. Never score pace."""
from collections import Counter
from pathlib import Path

from analysis import analyze
from calibration import session_group
from experiment import fingerprint
from experiment_library import read
from recordings import digest, open_recording
from repeatability import scope
from setup_evidence import _missing, source
from stint_evidence import CONTROLS, TRAFFIC, native_context, screen
from tire_history import WHEELS
from tire_service import attach


def role(plan,values):
    for code,key in [('A','baseline'),('B','variant')]:
        if fingerprint(values)==fingerprint(plan[key]):
            return code
    return None


def sheet(plan):
    """Give each planned run its own unfilled recording and service slots."""
    key = plan['setting']
    rows = []
    for i,order in enumerate(plan['orders'],1):
        for j,code in enumerate(order,1):
            settings = plan['baseline' if code=='A' else 'variant']
            rows.append(dict(session=i,run=j,setup=code,value=settings.get(key) if key else None,
                             recording=None,service_log=None))
    return dict(setting=key,schedule=rows,minimum_pairs=plan['minimum'],target_per_run=plan['minimum']+1,
                scope=plan['scope'],matching=plan['protocol']['matching'],controls=plan['protocol']['controls'],
                latest_history_s=plan['latest_history_s'])


def rehearsal(data,plan,run):
    sha = (run.get('recording') or {}).get('sha256')
    if sha not in plan['recordings']:
        raise ValueError('Choose an original from the frozen plan history. New test data stays separate.')
    return inspect_run(data,plan,run)[0]


def inspect_run(data,plan,run):
    """Shared native-sample audit. The caller controls history vs fresh eligibility."""
    sha = run['recording']['sha256']
    log = open_recording(data,run)
    row = source(analyze(log.path,recording_sha=sha))
    if list(scope(row))!=plan['scope']:
        raise ValueError('Car, layout, build or analysis rules differ. Review the plan.')
    group = session_group(log.session.get('WeekendInfo') or {})
    code = role(plan,row['setup']['candidates'])
    ctx = native_context(log,row['laps'])
    attach(ctx,sha,Path(data)/'tire-service')
    if digest(log.path)!=sha:
        raise ValueError('Original recording changed during the check.')
    meters = [w+'odometer' for w in WHEELS]+list(TRAFFIC)
    missing = []
    for k in [*meters,'PlayerTireCompound',*CONTROLS,'TrackTemp','TrackWetness','FuelLevel']:
        h = log.headers.get(k)
        if not h or h['count']!=1 or (k in meters and h['unit']!='m'):
            missing.append(k)
    exclusions = Counter()
    usable = documented = 0
    for lap in row['laps']:
        item = ctx['laps'][str(lap['id'])]
        # Same-lap screening checks availability and continuity only. No artificial pairs.
        reasons = set(screen(item,item).values())
        condition = _missing(lap)
        if condition:
            reasons.add(condition)
        if reasons:
            exclusions.update(sorted(reasons))
            continue
        usable += 1
        if all(item.get('documented_tires',{}).get(w,{}).get('state') in ('new','reused') for w in WHEELS):
            documented += 1
    issues = []
    if not group:
        issues.append('No positive SubSessionID. Verify that new sessions have distinct IDs.')
    if not code:
        issues.append('Setup differs from the frozen targets. Check all garage settings.')
    if missing:
        issues.append('Missing or incompatible channels: '+', '.join(missing)+'.')
    if usable<plan['minimum']:
        issues.append('Too few usable laps in this recording. Check exclusions and allow extra laps.')
    elif usable==plan['minimum']:
        issues.append('At the minimum. Allow one extra matched pair for the removal check.')
    if documented<plan['minimum']:
        issues.append('Insufficient tire records. Document all four wheels and any service.')
    report = dict(filename=run['filename'],sha256=sha,setup=code,session_known=bool(group),eligible=len(row['laps']),
                usable=usable,documented=documented,issues=issues,missing_channels=missing,excluded=dict(exclusions))
    return report,dict(row,session_group=group,context=ctx)


def prepare(data,key,folders,briefs,lookup,load,rid=None):
    saved = read(data,key)
    plan = saved['plan']
    result = dict(version='setup-preflight-1',plan_id=key,plan_name=saved['name'],sheet=sheet(plan),
                  telemetry_folders=len(folders),rehearsal=None,
                  scope='Historical evidence only. Verify live logging, settings and session IDs at the simulator.')
    if rid is not None:
        result['rehearsal'] = rehearsal(data,plan,load(rid))
        return result
    available = []
    history = set(plan['recordings'])
    for brief in briefs:
        try:
            info = lookup(brief['id'])
            sha = info['recording_sha256']
            if sha in history:
                history.remove(sha)
                available.append(dict(id=brief['id'],filename=info['filename'],
                                      setup=role(plan,info['setup']['candidates'])))
        except (KeyError,TypeError,ValueError,OSError):
            continue
    return dict(result,options=sorted(available,key=lambda r:(r['setup'] or 'Z',r['filename'])),
                unavailable=len(history))
