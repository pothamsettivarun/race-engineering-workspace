"""Append-only local wheel inspector layouts. Never store telemetry samples here."""
from datetime import datetime, timezone
import json
import math
import re
from uuid import uuid4

from wheel_inspection import UNITS,ATTITUDE,MOTION,PLATFORM


CHANNELS = set(UNITS)|set(ATTITUDE)|set(MOTION)|set(PLATFORM)


def check(ok):
    if not ok:
        raise ValueError('Invalid or unsupported wheel view.')


def num(v):
    return type(v) in (int,float) and abs(v)<1e100 and math.isfinite(v)


def pair(v):
    return isinstance(v,list) and len(v)==2 and all(num(n) for n in v) and v[0]<v[1]


def validate(v):
    check(isinstance(v,dict) and set(v)=={'version','mode','pins','angles','driver','formula','width','bin',
          'bounds','span','timed','owner','sources','event','order','scales','lock','filter','detector'})
    check(v['version']==2 and v['mode'] in ('wheels','platform','dampers','impacts'))
    check(v['filter']=='native' and v['detector']=='m5-1')
    check(all(type(v[k])==bool for k in ('angles','driver','timed','lock')))
    check(isinstance(v['formula'],str) and v['formula'] in PLATFORM)
    for key,allowed in [('pins',{'velocity','height','inputs'}),('order',CHANNELS)]:
        seq = v[key]
        check(isinstance(seq,list) and seq and all(isinstance(s,str) and s in allowed for s in seq)
              and len(seq)==len(set(seq)))
    check(pair(v['bounds']) and 0<=v['bounds'][0]<v['bounds'][1]<=100)
    check(type(v['width'])==int and 1<=v['width']<=1000 and type(v['bin'])==int and 0<=v['bin']<=21)
    check(type(v['span'])==int and v['span'] in (1,2,5))
    check(isinstance(v['scales'],dict) and set(v['scales'])<=set(v['order']) and all(pair(s) for s in v['scales'].values()))
    check(isinstance(v['sources'],list) and 1<=len(v['sources'])<=2)
    check(type(v['owner'])==int and 0<=v['owner']<len(v['sources']))
    for s in v['sources']:
        check(isinstance(s,dict) and set(s)=={'sha','lap','cursor','zero','distance','origin','gap'} and type(s['gap'])==bool)
        check(isinstance(s['sha'],str) and re.fullmatch('[0-9a-f]{64}',s['sha']))
        check(all(type(s[k])==int and s[k]>=0 for k in ('lap','cursor','zero')))
        check(all(num(s[k]) and 0<=s[k]<=100 for k in ('distance','origin')))
    e = v['event']
    if e is not None:
        check(v['mode']=='impacts' and isinstance(e,dict) and set(e)=={'wheel','channel','sample','distance'})
        check(e['wheel'] in ('LF','RF','LR','RR') and e['channel'] in (e['wheel']+'shockVel',e['wheel']+'rideHeight'))
        check(type(e['sample'])==int and e['sample']>=0 and num(e['distance']) and 0<=e['distance']<=100)
    return v


def title(name):
    if not isinstance(name,str) or not 1<=len(name.strip())<=64 or not name.isprintable():
        raise ValueError('Use a view name with 1 to 64 printable characters.')
    return name.strip()


def library(data):
    views,unreadable = [],0
    for path in (data/'wheel_views').glob('*.json'):
        try:
            row = json.loads(path.read_text(encoding='utf8'))
            check(isinstance(row,dict) and set(row)=={'id','name','revision','created','settings'})
            check(row['id']==path.stem and re.fullmatch('[0-9a-f]{32}',path.stem))
            check(type(row['revision'])==int and row['revision']>0 and isinstance(row['created'],str))
            datetime.fromisoformat(row['created'])
            title(row['name'])
            validate(row['settings'])
            views.append(row)
        except (OSError,ValueError,TypeError,RecursionError):
            unreadable += 1
    return dict(views=sorted(views,key=lambda r:r['created'],reverse=True),unreadable=unreadable)


def save(data,body,write):
    """The server holds its workspace lock across revision allocation and write."""
    name = title(body.get('name'))
    settings = validate(body.get('settings'))
    rows = library(data)
    if rows['unreadable']:
        raise ValueError('A saved view is unreadable. Restore a verified backup before adding revisions.')
    rev = max((r['revision'] for r in rows['views'] if r['name'].casefold()==name.casefold()),default=0)+1
    row = dict(id=uuid4().hex,name=name,revision=rev,created=datetime.now(timezone.utc).isoformat(),settings=settings)
    write(data/'wheel_views'/(row['id']+'.json'),row)
    return row
