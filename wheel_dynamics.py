"""Longitudinal two-axle experiment. All forces are divided by total vehicle mass."""
from dataclasses import dataclass
import math

import numpy as np

G = 9.80665


@dataclass(frozen=True)
class Parameters:
    # Illustrative assumptions only. Inertia is sum(I / R^2) on one axle divided by vehicle mass.
    front_static: float = .5
    height_over_wheelbase: float = .12
    front_brake: float = .56
    downforce_at_60_g: float = 0.
    aero_front: float = .45
    axle_inertia_ratio: float = .018
    peak_mu: float = 1.55
    peak_slip: float = .08
    sliding_fraction: float = .8
    reduction_per_s: float = 30.
    recovery_per_s: float = 6.

    def __post_init__(self):
        if (not all(math.isfinite(x) for x in vars(self).values())
                or not 0 < self.front_static < 1 or not 0 <= self.front_brake <= 1
                or not 0 < self.aero_front < 1 or self.downforce_at_60_g < 0
                or self.axle_inertia_ratio <= 0 or not 0 < self.peak_slip < .5
                or not 0 < self.sliding_fraction <= 1 or self.peak_mu <= 0
                or self.height_over_wheelbase < 0 or self.reduction_per_s <= 0 or self.recovery_per_s <= 0
                or self.height_over_wheelbase*self.peak_mu >= min(self.front_static, 1-self.front_static)):
            raise ValueError('Unsupported wheel parameters or possible axle lift.')


def friction(slip, params):
    """Signed longitudinal force coefficient, linear to peak then declining to sliding."""
    x = min(abs(slip), 1.)
    if x <= params.peak_slip:
        fraction = x / params.peak_slip
    else:
        fraction = 1 - (1-params.sliding_fraction)*(x-params.peak_slip)/(1-params.peak_slip)
    return math.copysign(params.peak_mu*fraction, slip)


def axle_forces(front_slip, rear_slip, params, speed):
    """Solve load transfer and tire forces together. Resistance acts through the CG."""
    front, rear = friction(front_slip, params), friction(rear_slip, params)
    f, h = params.front_static, params.height_over_wheelbase
    downforce = G*params.downforce_at_60_g*(speed/60.)**2
    static_front = G*f + downforce*params.aero_front
    static_rear = G*(1-f) + downforce*(1-params.aero_front)
    acceleration = (front*static_front + rear*static_rear)/(1+h*(front-rear))
    front_load = static_front - h*acceleration
    rear_load = static_rear + h*acceleration
    if min(front_load, rear_load) <= 0:
        raise ValueError('Axle lift outside model scope.')
    return front*front_load, rear*rear_load, front_load


def _modulate(slip, fraction, step, params):
    if slip < -1.1*params.peak_slip:
        rate = params.reduction_per_s*min(1., (-slip/params.peak_slip-1.1)/.2)
        return max(0., fraction-step*rate)
    if slip > -.8*params.peak_slip:
        rate = params.recovery_per_s*min(1., (.8+slip/params.peak_slip)/.2)
        return min(1., fraction+step*rate)
    return fraction


def simulate(time, pedal, initial_speed, gain, *, params=Parameters(), controller=True,
             drag_per_m=0., roll_m_s2=0., max_step_s=.0005):
    """Advance using held pedal samples. No logged wheel, pressure, ABS or future speed inputs."""
    t, u = np.asarray(time, float), np.asarray(pedal, float)
    if (t.ndim != 1 or len(t) < 2 or u.shape != (len(t)-1,) or not np.isfinite(t).all()
            or not np.isfinite(u).all() or np.any((u < 0) | (u > 1))
            or np.any(np.diff(t) <= 0) or np.any(np.diff(t) > .5)
            or not all(math.isfinite(x) for x in (initial_speed, gain, drag_per_m, roll_m_s2, max_step_s))
            or not 1e-5 <= max_step_s <= .001 or gain <= 0 or drag_per_m < 0 or roll_m_s2 < 0):
        raise ValueError('Invalid wheel replay inputs.')
    if initial_speed < 10:
        raise ValueError('Wheel model requires speeds of at least 10 m/s.')
    v = front = rear = float(initial_speed)
    f_scale = r_scale = 1.
    dist = loss = lock_front = lock_rear = reduction = 0.
    q = params.axle_inertia_ratio
    initial_energy = .5*(1+2*q)*v*v
    states = [(v, front, rear, dist, f_scale, r_scale)]
    # Bound the explicit step by the fastest small-slip dynamics at the minimum supported speed.
    max_load = G*(1+params.downforce_at_60_g*(initial_speed/60.)**2)
    stable_step = .5*10*params.peak_slip/(params.peak_mu*max_load*(1/q+1))
    if stable_step < 1e-5:
        raise ValueError('Wheel stiffness requires an unsupported integration step.')
    for elapsed, command in zip(np.diff(t), u, strict=True):
        steps = max(1, math.ceil(elapsed/min(stable_step, max_step_s)-1e-10))
        dt, demand = float(elapsed)/steps, float(command)*gain
        for _ in range(steps):
            sf, sr = front/v-1, rear/v-1
            ff, fr, _ = axle_forces(sf, sr, params, v)
            if controller and demand > 0:
                f_scale = _modulate(sf, f_scale, dt, params)
                r_scale = _modulate(sr, r_scale, dt, params)
            else:
                f_scale = r_scale = 1.
            # Brake torque cannot force a stationary wheel to spin backwards.
            bf = min(demand*params.front_brake*f_scale, max(0., front*q/dt-ff))
            br = min(demand*(1-params.front_brake)*r_scale, max(0., rear*q/dt-fr))
            resistance = roll_m_s2 + drag_per_m*v*v
            next_v = v + dt*(ff+fr-resistance)
            if next_v < 10:
                raise ValueError('Wheel model left its speed range.')
            next_front = max(0., front-dt*(bf+ff)/q)
            next_rear = max(0., rear-dt*(br+fr)/q)
            loss += dt*(bf*front+br*rear + ff*(front-v)+fr*(rear-v) + resistance*v)
            dist += dt*(v+next_v)/2
            if next_front < 1e-8:
                lock_front += dt
            if next_rear < 1e-8:
                lock_rear += dt
            if min(f_scale, r_scale) < 1-1e-9:
                reduction += dt
            v, front, rear = next_v, next_front, next_rear
        states.append((v, front, rear, dist, f_scale, r_scale))
    energy = .5*(v*v+q*(front*front+rear*rear))
    return {'states': np.asarray(states), 'front_lock_s': lock_front, 'rear_lock_s': lock_rear,
            'reduction_s': reduction, 'work_j_kg': loss, 'energy_residual_j_kg': initial_energy-energy-loss}
