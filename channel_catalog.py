"""Read verified IBT headers and inspect one scalar in the Telemetry distance window."""
import math

import numpy as np

from lap_quality import distance_view
from plot_stats import aggregate, _trace
from recordings import open_recording


TYPES = ('text','boolean','int32','bitfield','float32','float64')
WHEELS = ('LF','RF','LR','RR','HF','HR')
CONVERSIONS = {
    ('Speed','m/s'):(3.6,'km/h'),
    **{(k,'%'):(100.,'%') for k in ('Throttle','Brake','LapDistPct')},
    **{(k,'rad'):(180/math.pi,'°') for k in ('SteeringWheelAngle','Pitch','Roll','Yaw')},
    ('YawRate','rad/s'):(180/math.pi,'°/s'),
    **{(w+k,'m'):(1000.,'mm') for w in WHEELS for k in ('shockDefl','rideHeight')},
    **{(w+'shockVel','m/s'):(1000.,'mm/s') for w in WHEELS},
}


def group(name):
    if name.startswith(WHEELS) and name[2:] in ('shockDefl','shockVel','rideHeight'):
        return 'Suspension'
    if name.startswith(('Throttle','Brake','Clutch','Steering','Gear')):
        return 'Driver inputs'
    if name.startswith(('Speed','Yaw','Pitch','Roll','LatAccel','LongAccel','VertAccel','Velocity')):
        return 'Motion'
    if name.startswith(('Lap','Session','Race','Split','EnterExit')):
        return 'Timing and session'
    if name.startswith(('Air','Wind','Weather','Track','Precipitation','RelativeHumidity','Solar')):
        return 'Conditions'
    if name.startswith(('CarIdx','PlayerCar','PaceCar')):
        return 'Field'
    if name.startswith(WHEELS) or name.startswith('Tire'):
        return 'Wheels and tires'
    if name.startswith(('Fuel','RPM','Oil','Water','Engine','Voltage','Power')):
        return 'Powertrain'
    return 'Other'


def describe(log,name):
    h = log.headers[name]
    kind,unit = h['type'],h['unit']
    status = 'array' if h['count']!=1 else 'text' if kind==0 else 'scalar'
    factor,display = CONVERSIONS.get((name,unit),(1.,unit)) if status=='scalar' and kind in (4,5) else (1.,unit)
    return dict(name=name,group=group(name),recorded=unit,display=display,factor=factor,
                type=TYPES[kind],count=h['count'],rate=log.tick_rate,status=status)


def inspect_lap(log,lap,channel,bounds,pixels):
    row = dict(lap_id=lap['id'],number=lap['number'],available=False)
    if channel['status']!='scalar':
        return dict(row,status=channel['status'])
    start,stop = lap.get('sample_start'),lap.get('sample_stop')
    if type(start)!=int or type(stop)!=int or not 0<=start<stop<=log.count:
        return dict(row,status='missing_bounds')
    # The alignment columns are required across the lap. Read the chosen signal
    # only in matching contiguous spans, even if distance goes backwards.
    axis_data = log.read_samples(['LapDistPct','SessionTime'],start,stop)
    axis = distance_view(axis_data['LapDistPct'])
    time = axis_data['SessionTime'].astype(float)
    positions = np.flatnonzero((axis*100>=bounds[0])&(axis*100<=bounds[1]))
    if not positions.size:
        return dict(row,status='empty')
    key = channel['name']
    if key in axis_data:
        raw = axis_data[key][positions]
    else:
        spans = np.split(positions,np.flatnonzero(np.diff(positions)!=1)+1)
        if len(spans)>1000:
            raise ValueError('Too many distance reversals. Choose a different lap or range.')
        raw = np.concatenate([log.read_samples([key],start+int(s[0]),start+int(s[-1])+1)[key] for s in spans])
    values = raw.astype(float)*channel['factor']
    stats = aggregate(values,categorical=channel['type'] in ('boolean','bitfield'))
    row.update(stats)
    if not stats['valid_sample_count']:
        return dict(row,status='invalid')
    dt = np.diff(time[positions])
    breaks = ((dt<=0)|(dt>1.5/log.tick_rate))&(np.diff(positions)==1)
    row['timing_breaks'] = int(breaks.sum())
    trace = _trace(log,start,axis,time,positions,values,bounds,pixels,timing_breaks=breaks)
    return dict(row,available=True,status='available',trace=trace)


def selection(run,args):
    ids = args.get('lap_ids')
    laps = {lap['id']:lap for lap in run['laps']}
    if (not isinstance(ids,list) or not 1<=len(ids)<=2
            or any(type(i)!=int or i not in laps for i in ids)):
        raise ValueError('Choose a selected lap and optional reference from this recording.')
    bounds = args.get('distance_range',[0,100])
    if (not isinstance(bounds,list) or len(bounds)!=2
            or any(type(x) not in (int,float) or not math.isfinite(x) for x in bounds)
            or not 0<=bounds[0]<bounds[1]<=100):
        raise ValueError('Choose increasing lap distance within 0–100%.')
    return laps,ids,bounds


def query(data,run,args):
    laps,ids,bounds = selection(run,args)
    pixels = args.get('pixels',640)
    if type(pixels)!=int or not 40<=pixels<=4096:
        raise ValueError('Choose a trace width of 40–4096 pixels.')
    name = args.get('channel')
    if name is not None and (not isinstance(name,str) or not 1<=len(name)<=32):
        raise ValueError('Choose one recorded channel name.')
    result = dict(run_id=run['id'],lap_ids=ids,distance_range=bounds)
    if not run.get('recording'):
        return dict(result,status='summary',channels=[])
    try:
        log = open_recording(data,run)
    except (OSError,ValueError):
        return dict(result,status='unverified',channels=[])
    result['recording_sha256'] = run['recording']['sha256']
    if name is None:
        channels = [describe(log,k) for k in log.headers]
        return dict(result,status='ready',channels=sorted(channels,key=lambda c:(c['group'],c['name'].lower())))
    if name not in log.headers:
        return dict(result,status='missing',rows=[dict(lap_id=i,available=False,status='missing') for i in ids])
    channel = describe(log,name)
    return dict(result,status='ready',channel=channel,
                rows=[inspect_lap(log,laps[i],channel,bounds,pixels) for i in ids])
