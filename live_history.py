"""Read race checkpoints and page an append-only, possibly interrupted journal."""
from __future__ import annotations

from collections import deque
import json
import os
import re

from live_plan import remaining_scenario
from live_strategy import number, validate_plan


SESSION_ID = re.compile(r'[a-f0-9]{32}')
PAGE_SIZE = 500
STOP_STATES = {'planned', 'approaching', 'entered', 'servicing', 'review', 'missed',
               'completed', 'cancelled'}


def _object(path):
    if path.is_symlink():
        raise ValueError('Linked checkpoint.')
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError('Invalid checkpoint.')
    return value


def _check_record(record, path):
    if not SESSION_ID.fullmatch(path.stem) or record.get('id') != path.stem:
        raise ValueError('Checkpoint filename does not match its session.')
    if not isinstance(record.get('session'), dict) or not isinstance(record.get('saved_at'), str):
        raise ValueError('Incomplete session.')
    for field in ('gaps', 'laps', 'alerts', 'stints', 'pits'):
        items = record.get(field, [])
        if not isinstance(items, list) or any(not isinstance(row, dict) for row in items):
            raise ValueError('Invalid history rows.')
    json.dumps(record, ensure_ascii=False, allow_nan=False).encode('utf-8')


def _resume_plan(record):
    """Only restore decisions we can still interpret. Never reconstruct a lost stop."""
    session = record['session']
    times = record.get('driver_times', {})
    if (type(record.get('plan_revisions')) is not int or not isinstance(times, dict)
            or any(number(t) is None or t < 0 for t in times.values())
            or number(session.get('uncovered_seconds', 0)) is None
            or number(session.get('driver_stint_start_seconds', 0)) is None
            or number(record.get('fuel_stint_start', 0)) is None
            or (session.get('finish_crossing') is not None and number(session['finish_crossing']) is None)):
        raise ValueError('Incomplete race timing.')
    plan = validate_plan(record.get('plan', {}))
    commitment = record.get('commitment')
    if commitment is None:
        # Older moving scenarios have no trustworthy original stop laps.
        plan['active_scenario'] = None
        return plan
    if (not isinstance(commitment, dict) or not isinstance(commitment.get('id'), str)
            or not SESSION_ID.fullmatch(commitment['id']) or not isinstance(commitment.get('name'), str)
            or not plan['active_scenario'] or commitment.get('scenario_id') != plan['active_scenario']
            or number(commitment.get('progress')) is None or not isinstance(commitment.get('stops'), list)
            or any(not isinstance(s, dict) or s.get('status') not in STOP_STATES for s in commitment['stops'])):
        raise ValueError('Incomplete pit plan.')
    for stop in commitment['stops']:
        if (stop['status'] in ('missed', 'review', 'entered', 'servicing')
                and not isinstance(stop.get('reason'), str)):
            raise ValueError('Missing stop review information.')
    # Reuse the editor's quantity and driver checks for outstanding stops only.
    remaining = remaining_scenario(commitment)
    validate_plan({'drivers':plan['drivers'], 'scenarios':[{**remaining, 'id':'remaining'}]})
    return plan


def resume(root, identity, session_time):
    """Return the newest matching active record and whether recovery was blocked."""
    candidates = []
    for path in root.glob('*.json'):
        try:
            if SESSION_ID.fullmatch(path.stem):
                candidates.append((path.stat().st_mtime_ns, path))
        except OSError:
            continue
    for _, path in sorted(candidates, reverse=True):
        try:
            old = _object(path)
        except (ValueError, OSError, RecursionError):
            continue
        if old.get('identity') != identity:
            continue
        if old.get('status') != 'active':
            break
        try:
            _check_record(old, path)
            last = number(old.get('last_session_time'))
            if last is None:
                raise ValueError('Missing race clock.')
            if last > session_time:
                break
            old['plan'] = _resume_plan(old)
            old.setdefault('gaps', [])
            return old, False
        except (ValueError, TypeError, KeyError, ArithmeticError, RecursionError):
            # Never fall through to stale decisions from a different attempt.
            return None, True
    return None, False


def append_event(path, entry):
    """Separate the first event after a crash without editing the previous bytes."""
    payload = (json.dumps(entry, ensure_ascii=False, allow_nan=False) + '\n').encode('utf-8')
    with path.open('ab+') as stream:
        if stream.seek(0, os.SEEK_END):
            stream.seek(-1, os.SEEK_END)
            if stream.read(1) != b'\n':
                payload = b'\n' + payload
        stream.write(payload)


def _journal_page(path, kind, before):
    # A partial UTF-8 sequence at EOF must not hide earlier complete events.
    entries = deque(maxlen=PAGE_SIZE+1)
    unreadable = 0
    if path.exists():
        with path.open('rb') as stream:
            for index, line in enumerate(stream):
                if before is not None and index >= before:
                    break
                try:
                    item = json.loads(line.decode('utf-8'))
                    if not isinstance(item, dict) or not isinstance(item.get('kind'), str):
                        raise ValueError('Invalid journal entry.')
                    if item['kind']=='planned_stop' and not isinstance(item.get('stop'), dict):
                        raise ValueError('Missing stop.')
                    if item['kind']=='pit_command_requested' and not isinstance(item.get('requested'), dict):
                        raise ValueError('Missing selections.')
                    # Python accepts infinities and lone surrogate escapes on input.
                    # Isolate them here before the strict JSON response is assembled.
                    json.dumps(item, ensure_ascii=False, allow_nan=False).encode('utf-8')
                    if kind is None or item['kind'] == kind:
                        entries.append({**item, 'index':index})
                except (ValueError, RecursionError):
                    unreadable += 1
    cursor = None
    if len(entries) > PAGE_SIZE:
        entries.popleft()
        cursor = entries[0]['index']
    return {'journal':list(entries), 'before':cursor, 'journal_unreadable':unreadable}


def history(root, active_id, session_id=None, kind=None, before=None):
    def load(path):
        try:
            record = _object(path)
            _check_record(record, path)
        except (ValueError, OSError, RecursionError) as exc:
            raise ValueError('Cannot read this race checkpoint. Check your backup.') from exc
        if record.get('status') == 'active' and active_id != path.stem:
            record['status'] = 'interrupted'
        return record

    if session_id:
        if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
            raise ValueError('Invalid live session identifier.')
        path = root/(session_id+'.json')
        if not path.exists():
            raise ValueError('Saved live session not found.')
        record = load(path)
        record.update(_journal_page(path.with_suffix('.jsonl'), kind, before))
        return record
    result = []
    for path in root.glob('*.json'):
        if not SESSION_ID.fullmatch(path.stem):
            continue
        try:
            record = load(path)
            result.append({k:record.get(k) for k in ('id', 'started_at', 'saved_at', 'status', 'session', 'gaps')})
        except ValueError:
            result.append({'id':path.stem, 'status':'unreadable'})
    return sorted(result, key=lambda r:r.get('saved_at') or '', reverse=True)
