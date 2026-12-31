"""T2. Identify conductance scales from controlled, unpowered cooling experiments."""
import argparse
import json
from pathlib import Path

import numpy as np

from tire_heat import EDGES, NODES, _array

NAMES = ('internal', 'air', 'road')


def response(network, run, scales, *, reservoir=None):
    """Exact linear cooling at fixed boundaries. Temperatures and capacities use SI."""
    n = len(NODES)
    c = _array(network['capacities_j_k'], n)
    initial = _array(run['initial_k'], n)
    factors = _array(scales, 3)
    edges = _array(network['conductance_w_k'], len(EDGES))*factors[0]
    air = _array(run['air_w_k'], n)*factors[1]
    road = np.r_[_array(run['road_w_k'], 3), np.zeros(n-3)]*factors[2]
    ambient = _array([run['air_k'],run['road_k']], 2)
    t = np.asarray(run['time_s'],float)
    if (min(c.min(),initial.min(),factors.min(),ambient.min())<=0 or min(air.min(),road.min(),edges.min())<0
            or air[7]!=0 or t.ndim!=1 or not len(t) or not np.isfinite(t).all()
            or t[0]<0 or np.any(np.diff(t)<=0)):
        raise ValueError('Check thermal inputs, positive capacities and increasing times.')
    links = EDGES
    if reservoir is not None:
        # Extra passive mass connected only to the rim and ambient air.
        capacity,temp,link,convection = _array(reservoir,4)
        if min(capacity,temp,link)<=0 or convection<0:
            raise ValueError('Invalid rim reservoir.')
        c = np.r_[c,capacity]
        initial = np.r_[initial,temp]
        air = np.r_[air,convection]
        road = np.r_[road,0.]
        links = (*EDGES,(NODES.index('rim'),n))
        edges = np.r_[edges,link]
    matrix = np.diag(air+road)
    for (i,j),g in zip(links,edges,strict=True):
        matrix[i,i]+=g
        matrix[j,j]+=g
        matrix[i,j]-=g
        matrix[j,i]-=g
    root = np.sqrt(c)
    rates, modes = np.linalg.eigh(matrix/np.outer(root,root))
    if rates[0]<=1e-12*rates[-1]:
        raise ValueError('Every cooling node needs a path to a boundary.')
    equilibrium = np.linalg.solve(matrix,air*ambient[0]+road*ambient[1])
    amplitude = modes.T@(root*(initial-equilibrium))
    solution = equilibrium+((np.exp(-np.outer(t,rates))*amplitude)@modes.T)/root
    return solution, 1/rates


def _observed(run):
    x=np.asarray(run['skin_k'],float)
    if x.shape!=(len(run['time_s']),3) or not np.isfinite(x).all() or x.min()<=0:
        raise ValueError('Supply three finite surface temperatures in kelvin at every sample.')
    return x


def fit(network, runs):
    """Positive scales about measured reference conductances. Equal weight per trace."""
    if not runs:
        raise ValueError('Supply calibration runs.')
    def residual(z):
        return np.concatenate([((response(network,r,np.exp(z))[0][:,:3]-_observed(r))
                                /np.sqrt(len(r['time_s'])*3*len(runs))).ravel() for r in runs])
    z = np.zeros(3)
    # Near a stationary point the loss change can fall below the resolution of
    # the thermal eigensolve. Require contraction as well as bounded loss there.
    polishing = None
    for iteration in range(41):
        e=residual(z)
        j=np.column_stack([(residual(z+d)-residual(z-d))/.0002 for d in .0001*np.eye(3)])
        singular=np.linalg.svd(j,compute_uv=False)
        if len(singular)<3 or singular[-1]<=max(1e-8,singular[0]*1e-6):
            return dict(status='unresolved',reason='Insufficient independent cooling excitation.')
        step=np.linalg.lstsq(j,-e,rcond=None)[0]
        size = np.max(abs(step))
        if polishing is not None and size>=polishing:
            break
        if size<1e-7:
            if np.max(abs(z))>=np.log(10)-1e-8:
                break
            return dict(status='fitted',scales=dict(zip(NAMES,np.exp(z).tolist())),iterations=iteration,
                        sensitivity_singular_k=singular.tolist(),condition=float(singular[0]/singular[-1]),
                        training_rmse_k=float(np.linalg.norm(e)))
        if size<1e-5 and np.max(abs(z+step))<np.log(10)-1e-8:
            trial = residual(z+step)
            if np.linalg.norm(trial)<=np.linalg.norm(e)+1e-11:
                polishing = size
                z = z+step
                continue
        polishing = None
        for i in range(18):
            candidate=np.clip(z+step*2.**(-i),-np.log(10),np.log(10))
            if np.linalg.norm(residual(candidate))<np.linalg.norm(e):
                z=candidate
                break
        else:
            break
    return dict(status='unresolved',reason='Bounded or stalled cooling fit.')


def check_captures(data):
    train, test = data['training'],data['evaluation']
    runs=train+test
    if not train or not test or any(r.get('unpowered') is not True for r in runs):
        raise ValueError('Need distinct unpowered training and evaluation experiments.')
    labels=[r['group'] for r in runs]
    if (any(not isinstance(g,str) or not g.strip() for g in labels)
            or set(labels[:len(train)]) & set(labels[len(train):])):
        raise ValueError('Supply independent group IDs for calibration and evaluation.')
    traces=[(np.asarray(r['time_s'],dtype=float).tobytes(),_observed(r).tobytes()) for r in runs]
    if len(set(traces))!=len(traces):
        raise ValueError('Duplicate cooling trace.')
    return train,test


def study(data):
    train,test=check_captures(data)
    network=data['network']
    result=fit(network,train)
    if result['status']!='fitted':
        return result
    result['evaluation']=[]
    for run in test:
        temps,tau=response(network,run,[result['scales'][k] for k in NAMES])
        observed=_observed(run)
        baseline=response(network,run,np.ones(3))[0][:,:3]
        err=temps[:,:3]-observed
        result['evaluation'].append(dict(group=run['group'],time_constants_s=tau.tolist(),
             rmse_k=np.sqrt(np.mean(err**2,axis=0)).tolist(),bias_k=err.mean(axis=0).tolist(),
             reference_rmse_k=np.sqrt(np.mean((baseline-observed)**2,axis=0)).tolist(),
             predicted_k=temps.tolist()))
    return result


def demo():
    network=dict(capacities_j_k=[150]*3+[800]*3+[4800,65,6500],
                 conductance_w_k=[13]*3+[3,3]+[9]*3+[12,9,16])
    rng=np.random.default_rng(2402)
    def capture(group,h,road,offset):
        run=dict(group=group,unpowered=True,time_s=np.geomspace(.5,1800.,65).tolist(),
                 initial_k=(np.array([367,364,358,350,352,347,335,329,322])+offset).tolist(),
                 air_k=296+offset/2,road_k=307.,air_w_k=[h]*3+[0]*3+[2,0,4],
                 road_w_k=[road]*3)
        temps=response(network,run,[1.2,.85,1.4])[0]
        return dict(run,skin_k=(temps[:,:3]+rng.normal(0,.15,(len(temps),3))).tolist())
    return dict(network=network,training=[capture('free',3,0,0),capture('contact',5,2,4)],
                evaluation=[capture('holdout',8,1,-6)])


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    mode=cli.add_mutually_exclusive_group(required=True)
    mode.add_argument('--demo',action='store_true')
    mode.add_argument('--input',type=Path)
    cli.add_argument('--output',type=Path,required=True)
    args=cli.parse_args()
    data=demo() if args.demo else json.loads(args.input.read_text(encoding='utf8'))
    result=study(data)
    report=dict(version='thermal-t2-1',synthetic=args.demo,nodes=NODES,edges=EDGES,inputs=data,result=result)
    encoded=json.dumps(report,allow_nan=False,indent=2)
    with args.output.open('x',encoding='utf8',newline='\n') as f:
        f.write(encoded+'\n')
    print(result['status'],result.get('scales',result.get('reason')))


if __name__=='__main__':
    main()
