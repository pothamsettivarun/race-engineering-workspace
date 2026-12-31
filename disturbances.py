"""Exploratory, lap-local suspension events from original telemetry."""
import numpy as np

from wheel_inspection import query


WHEELS = ('LF','RF','LR','RR')
TRIGGER, RELEASE = 200.,100.  # absolute shaft speed, mm/s
QUIET, LIMIT = .12,1.       # s below release, max recovery search after peak
VERT, NEAR = 25.,.05        # absolute recorded m/s² and seconds from peak
RADIUS = .25                # percentage points of lap distance


def segments(valid,cut):
    """Half-open continuous runs with the sample after a break in the new run."""
    start = valid & np.r_[True,~valid[:-1]|cut[1:]]
    end = valid & np.r_[~valid[1:]|cut[1:],True]
    return zip(np.flatnonzero(start),np.flatnonzero(end)+1,strict=True)


def detect(row):
    time = np.asarray(row['elapsed'])
    dist = np.asarray(row['distance'])
    sample = row['sample']
    cut = np.zeros(len(time),bool)
    cut[row['breaks']] = True
    missing = np.full(len(time),np.nan)
    ch = {key:np.asarray(c['values'],float) for key,c in row['channels'].items() if 'values' in c}
    vert = ch.get('VertAccel',missing)
    events,coverage = [],{}
    for w in WHEELS:
        vel = ch.get(w+'shockVel',missing)
        height = ch.get(w+'rideHeight',missing)
        defl = ch.get(w+'shockDefl',missing)
        speed = np.abs(vel)
        coverage[w] = []
        for left,right in segments(np.isfinite(speed),cut):
            coverage[w].append([float(dist[left]),float(dist[right-1])])
            # Rearm only after a continuous quiet interval. All hot samples
            # in the same excursion contribute to one candidate per wheel.
            active = np.flatnonzero(speed[left:right]>=RELEASE)+left
            if not len(active):
                continue
            boundaries = np.flatnonzero(time[active[1:]]-time[active[:-1]+1]>=QUIET)+1
            for group in np.split(active,boundaries):
                hot = group[speed[group]>=TRIGGER]
                if not len(hot):
                    continue
                peak = hot[np.argmax(speed[hot])]
                first,last = hot[0],group[-1]
                quiet = last+1
                verified = quiet<right and time[right-1]>=time[quiet]+QUIET and time[quiet]+QUIET<=time[peak]+LIMIT
                nearby = np.arange(max(left,np.searchsorted(time[left:right],time[peak]-NEAR)+left),
                                   min(right,np.searchsorted(time[left:right],time[peak]+NEAR,'right')+left))
                accel = nearby[np.isfinite(vert[nearby])&(abs(vert[nearby])>=VERT)]
                second = int(accel[np.argmax(abs(vert[accel]))]) if len(accel) else None
                def tick(dt):
                    i = left+int(np.searchsorted(time[left:right],time[peak]+dt))
                    i = min(range(max(left,i-1),min(right,i+1)),key=lambda n:abs(time[n]-time[peak]-dt))
                    return int(i) if abs(time[i]-time[peak]-dt)<=.75/row['rate'] else None
                before,after = tick(-.25),tick(.25)
                changes = {}
                for k in ('Brake','Throttle','SteeringWheelAngle'):
                    v = ch.get(k,missing)
                    if after is not None and np.isfinite(v[peak:after+1]).all():
                        changes[k] = float(v[after]-v[peak])
                events.append(dict(wheel=w,channel=w+'shockVel',distance=float(dist[peak]),sample=sample[peak],
                    value=float(vel[peak]),start=sample[first],end=sample[last],hits=len(hot),
                    trigger_pct=dist[hot].tolist(),
                    recovery=sample[quiet] if verified else None,
                    recovery_s=float(time[quiet]-time[peak]) if verified else None,
                    before=sample[before] if before is not None else None,after=sample[after] if after is not None else None,
                    changes=changes,accel_sample=sample[second] if second is not None else None,
                    accel=float(vert[second]) if second is not None else None,
                    kind='isolated' if len(hot)==1 else 'supported' if second is not None else 'candidate'))
        # An isolated height excursion is separate evidence even without velocity.
        for left,right in segments(np.isfinite(height),cut):
            if right-left<3:
                continue
            a,b,c = height[left:right-2],height[left+1:right-1],height[left+2:right]
            for i in np.flatnonzero((abs(b-a)>=100)&(abs(b-c)>=100)&(abs(c-a)<=20))+left+1:
                motion = np.ptp(defl[i-1:i+2])
                events.append(dict(wheel=w,channel=w+'rideHeight',kind='height',sample=sample[i],
                    distance=float(dist[i]),value=float(height[i]),
                    deflection_span=float(motion) if np.isfinite(motion) else None))
    events.sort(key=lambda e:(e['distance'],e['wheel'],-abs(e['value'])))
    return dict(events=events,coverage=coverage)


def review(data,run):
    excluded = set((run.get('notes') or {}).get('excluded_laps',[]))
    laps = []
    for lap in run['laps']:
        row = query(data,run,dict(lap_ids=[lap['id']],include_motion=True))
        item = dict(id=lap['id'],number=lap['number'],eligible=bool(lap['eligible'] and lap['id'] not in excluded),
                    status=row['status'])
        if row['status']=='ready':
            item.update(detect(row))
        laps.append(item)
    return dict(laps=laps,radius=RADIUS,recording_sha256=(run.get('recording') or {}).get('sha256'),
                trigger=TRIGGER,release=RELEASE,quiet=QUIET,limit=LIMIT,vertical=VERT,near=NEAR)
