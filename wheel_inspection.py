"""Synchronized native wheel and driver channels for one lap and distance window."""
import numpy as np

from channel_catalog import describe, selection
from lap_quality import distance_view
from recordings import open_recording


UNITS = {**{wheel+name:unit for wheel in ('LF','RF','LR','RR')
            for name,unit in [('shockVel','mm/s'),('rideHeight','mm')]},
         'Brake':'%', 'Throttle':'%', 'SteeringWheelAngle':'°'}
MAX_SAMPLES = 50000
ATTITUDE = {'Pitch':'°','Roll':'°'}
MOTION = {'VertAccel':'m/s^2',**{w+'shockDefl':'mm' for w in ('LF','RF','LR','RR')}}
# Signed integer coefficients in LF, RF, LR, RR order. Zero means no dependency.
PLATFORM = {
    'FrontMean':('Front mean','(LF + RF) / 2',(1,1,0,0),2),
    'RearMean':('Rear mean','(LR + RR) / 2',(0,0,1,1),2),
    'PlatformMean':('Platform mean','(LF + RF + LR + RR) / 4',(1,1,1,1),4),
    'RearMinusFront':('Rear − front','(LR + RR − LF − RF) / 2',(-1,-1,1,1),2),
    'FrontSplit':('Front R − L','RF − LF',(-1,1,0,0),1),
    'RearSplit':('Rear R − L','RR − LR',(0,0,-1,1),1),
    'Diagonal':('Diagonal','(LF + RR − RF − LR) / 2',(1,-1,-1,1),2),
}


def platform_channels(channels,count):
    """Compute pointwise in mm. Never fill an absent corner or lose negative heights."""
    result = {}
    for key,(label,formula,coeff,divisor) in PLATFORM.items():
        inputs = {w+'rideHeight':n for w,n in zip(('LF','RF','LR','RR'),coeff) if n}
        unavailable = {name:channels[name]['status'] for name in inputs if channels[name]['status']!='available'}
        c = dict(label=label,formula=formula,inputs=list(inputs),display='mm',unavailable=unavailable,
                 status='unavailable',invalid=count)
        result[key] = c
        if unavailable:
            continue
        y = np.zeros(count)
        for name,n in inputs.items():
            x = np.asarray(channels[name]['values'],float)
            if x.shape!=y.shape:
                raise ValueError('Platform inputs must share the original sample axis.')
            y += n*x
        y /= divisor
        valid = np.isfinite(y)
        c['invalid'] = int((~valid).sum())
        if valid.any():
            c.update(status='available',values=np.where(valid,y,None).tolist())
        else:
            c['status'] = 'invalid'
    return result


def query(data,run,args):
    laps,ids,bounds = selection(run,args)
    if len(ids)!=1:
        raise ValueError('Choose one lap per synchronized read.')
    include_platform = args.get('include_platform',False)
    edges = args.get('include_edges',False)
    motion = args.get('include_motion',False)
    if any(type(option)!=bool for option in (include_platform,edges,motion)):
        raise ValueError('Expected boolean inspector options.')
    lap = laps[ids[0]]
    result = dict(run_id=run['id'],lap_id=ids[0],number=lap['number'],distance_range=bounds)
    if not run.get('recording'):
        return dict(result,status='summary')
    try:
        log = open_recording(data,run)
    except (ValueError,OSError):
        return dict(result,status='unverified')
    result.update(rate=log.tick_rate,recording_sha256=run['recording']['sha256'])
    start,stop = lap.get('sample_start'),lap.get('sample_stop')
    if type(start)!=int or type(stop)!=int or not 0<=start<stop<=log.count:
        return dict(result,status='missing_bounds')
    axis = log.read_samples(['LapDistPct','SessionTime'],start,stop)
    dist = distance_view(axis['LapDistPct'])*100
    pos = np.flatnonzero((dist>=bounds[0])&(dist<=bounds[1]))
    if not len(pos):
        return dict(result,status='empty')
    if edges:
        # One real neighbor on either side lets the histogram clip fractional
        # intervals. Do not cross lap bounds or invent missing positions.
        if not np.isfinite(axis['SessionTime'][pos]).all():
            return dict(result,status='invalid_clock')
        adjacent = np.unique(np.clip(np.concatenate((pos-1,pos,pos+1)),0,len(dist)-1))
        pos = adjacent[(dist[adjacent]>=0)&(dist[adjacent]<=100)&np.isfinite(axis['SessionTime'][adjacent])]
    if len(pos)>MAX_SAMPLES:
        return dict(result,status='too_large')
    spans = np.split(pos,np.flatnonzero(np.diff(pos)!=1)+1)
    if len(spans)>1000:
        raise ValueError('Too many disjoint spans. Select a shorter interval.')
    channels = {}
    units = UNITS | ATTITUDE if include_platform else UNITS
    if motion:
        units = units | MOTION
    for key,unit in units.items():
        if key not in log.headers:
            channels[key] = dict(status='missing')
            continue
        meta = describe(log,key)
        if meta['status']=='scalar' and (meta['display']!=unit or meta['type'] not in ('float32','float64')):
            meta['status'] = 'units'
        channels[key] = meta
    names = [k for k,c in channels.items() if c['status']=='scalar']
    if 'SessionNum' in log.headers and describe(log,'SessionNum')['status']=='scalar':
        names.append('SessionNum')
    chunks = [log.read_samples(names,start+int(s[0]),start+int(s[-1])+1) for s in spans]
    def values(name):
        return np.concatenate([part[name] for part in chunks]).astype(float)
    for key,c in channels.items():
        if c['status']!='scalar':
            continue
        y = values(key)*c['factor']
        valid = np.isfinite(y)
        c['invalid'] = int((~valid).sum())
        if not valid.any():
            c['status'] = 'invalid'
            continue
        c.update(status='available',values=np.where(valid,y,None).tolist())
    if include_platform:
        channels.update(platform_channels(channels,len(pos)))
    time = axis['SessionTime'].astype(float)
    if not np.isfinite(time[pos]).all() or not np.isfinite(time[0]):
        return dict(result,status='invalid_clock')
    elapsed = time[pos]-time[0]
    dt = np.diff(elapsed)
    breaks = (dt<=0)|(dt>1.5/log.tick_rate)|(np.diff(pos)!=1)|(np.diff(dist[pos])<0)
    if 'SessionNum' in names:
        breaks |= np.diff(values('SessionNum'))!=0
    return dict(result,status='ready',sample=(pos+start).tolist(),elapsed=elapsed.tolist(),
                distance=dist[pos].tolist(),breaks=(np.flatnonzero(breaks)+1).tolist(),channels=channels)
