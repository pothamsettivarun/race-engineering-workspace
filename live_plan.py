"""Server-owned pit commitments. A simulator selection is never evidence of service."""
from __future__ import annotations

import copy
import math
import uuid

from live_fuel import finite


def progress_of(player):
    lap, pct = finite(player.get('LapCompleted')), finite(player.get('LapDistPct'))
    if lap is not None and lap >= 0 and pct is not None and 0 <= pct <= 1:
        return lap + pct
    return None


def service_amount(request, arrival, capacity):
    """Largest permitted whole-litre request up to the rounded target."""
    return max(0, min(math.ceil(request - 1e-8), math.floor(capacity - max(0, arrival) + 1e-8)))


def preview(scenario):
    return [{k: row[k] for k in ('lap', 'fuel_litres', 'tires', 'driver')} for row in scenario['timeline']]


def commit(scenario, progress, revision):
    if not scenario or not scenario['feasible'] or progress is None:
        raise ValueError('Choose a feasible scenario using fresh data before committing.')
    if any(s['lap'] <= progress for s in scenario['stops']):
        raise ValueError('Remove past stops before committing this scenario.')
    rows = {row['lap']: row for row in scenario['timeline']}
    stops = []
    for planned in scenario['stops']:
        actual = rows.get(planned['lap'])
        if not actual:
            raise ValueError('The selected stop is no longer available.')
        stops.append({**copy.deepcopy(planned), 'target_litres': planned['fuel_litres'],
                      'fuel_litres': actual['fuel_litres'], 'status': 'planned'})
    return {'id': uuid.uuid4().hex, 'revision': revision, 'scenario_id': scenario['id'],
            'name': scenario['name'], 'stops': stops, 'progress': progress}


def first_open(plan):
    if plan:
        return next((s for s in plan['stops'] if s['status'] not in ('completed', 'cancelled')), None)


def remaining_scenario(plan):
    return {'id': plan['scenario_id'], 'name': plan['name'], 'committed': True,
            'stops': [{k: stop[k] for k in ('lap', 'driver', 'fuel_litres', 'tires')}
                      for stop in plan['stops'] if stop['status'] not in ('completed', 'cancelled')]}


def review(plan, decision, actor):
    stop = first_open(plan)
    if (not isinstance(decision, dict) or not stop or decision.get('id') != plan['id']
            or decision.get('lap') != stop['lap'] or stop['status'] not in ('missed', 'review')
            or decision.get('action') not in ('completed', 'cancelled')):
        raise ValueError('The stop changed. Review the current stop before resolving it.')
    stop.update(status=decision['action'], reviewed_by=actor, reason='Resolved by the engineer.')


def observe(plan, session, player, driver, *, gap=False):
    """Follow a single pit visit through a timing-line crossing and the service area."""
    stop = first_open(plan)
    if not stop or stop['status'] in ('missed', 'review'): return False
    progress = progress_of(player)
    previous = plan.get('progress')
    if progress is None:
        plan['coverage_lost'] = True
        return False
    plan['progress'] = progress
    old = stop['status']
    due = stop['lap']
    on_pit = player.get('OnPitRoad')
    active = player.get('PitstopActive') is True or player.get('PlayerCarInPitStall') is True
    in_visit = old in ('entered', 'servicing')
    incomplete = plan.pop('coverage_lost', False)
    lost = (gap or incomplete or previous is None
            or progress < previous - .25 or progress > previous + .5)
    fuel = finite(player.get('FuelLevel'))
    now = session.get('elapsed_seconds')
    if lost and (in_visit or progress >= due or on_pit and progress >= due-1):
        stop.update(status='review', reason='Coverage interrupted near this stop. Verify the service.')
    elif in_visit:
        if fuel is not None:
            low = stop.get('lowest_fuel')
            stop['lowest_fuel'] = min(fuel, low) if low is not None else fuel
            stop['observed_add'] = max(stop.get('observed_add', 0), fuel-stop['lowest_fuel'])
        if active or stop.get('observed_add', 0) > .05:
            stop['status'] = 'servicing'
        if on_pit is False and not active:
            issues = []
            expected = stop['fuel_litres']
            if expected > 0 and abs(stop.get('observed_add', 0) - expected) > .5:
                issues.append('fuel amount')
            if stop['driver'] and stop['driver'] != driver: issues.append('driver')
            if stop['tires']: issues.append('tire service')
            if stop['status'] != 'servicing': issues.append('service or drive-through')
            stop.update(status='review' if issues else 'completed', exit_seconds=now,
                        reason='Verify ' + ', '.join(issues) + '.' if issues else 'Observed service and pit exit.')
    elif (on_pit or active) and due - 1 <= progress < due + .25:
        stop.update(status='servicing' if active else 'entered', entry_seconds=now, lowest_fuel=fuel,
                    observed_add=0.0, reason='Waiting for service and pit exit.')
    elif progress >= due:
        if on_pit is False and player.get('PlayerTrackSurface') == 3 and player.get('IsOnTrack') is True:
            stop.update(status='missed', reason='Planned lap passed without an observed pit entry.')
        else:
            stop.update(status='review', reason='Pit entry could not be verified.')
    elif due-progress <= 1:
        stop['status'] = 'approaching'
    return old != stop['status']


def decision(plan, forecast, revision, progress):
    """A single decision shared by the strip, alerts, draft loader and dispatcher."""
    stop = first_open(plan)
    if not plan: return None
    result = {'id': plan['id'], 'revision': revision, 'name': plan['name'],
              'status': stop['status'] if stop else 'complete', 'reason': '', 'loadable': False,
              'lap': stop['lap'] if stop else None}
    if not stop:
        result['reason'] = 'All committed stops accounted for.' if plan['stops'] else 'No stop planned.'
        if forecast and not forecast['feasible']:
            result.update(status='at risk', reason=' '.join(forecast['errors']))
        return result
    if stop['status'] in ('missed', 'review', 'entered', 'servicing'):
        result['reason'] = stop['reason']
        return result
    if not forecast or progress is None:
        result.update(status='paused', reason='Waiting for fresh strategy inputs.')
        return result
    row = next((r for r in forecast['timeline'] if r['lap'] == stop['lap']), None)
    if not forecast['feasible'] or not row or stop['lap'] <= progress:
        result.update(status='at risk', reason=' '.join(forecast['errors']) or 'Review this stop before proceeding.')
        return result
    result.update(fuel_litres=row['fuel_litres'], target_litres=stop.get('target_litres', stop['fuel_litres']),
                  fuel_before=row['fuel_before'], fuel_after=row['fuel_after'], driver=row['driver'],
                  tires=row['tires'], loss_seconds=row['loss_seconds'], loadable=True)
    return result


def binding(decision):
    if not decision or not decision['loadable']: return None
    return {k: decision[k] for k in ('id', 'revision', 'lap', 'fuel_litres', 'tires')}
