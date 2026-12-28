"""Local session indexes and reversible removal. Compressed runs are authoritative."""
from __future__ import annotations

import gzip
import json
import math
import os
import re
import zlib

from analysis import summary
from recordings import digest


def valid_id(value):
    return isinstance(value, str) and re.fullmatch(r'[a-f0-9]{32}', value) is not None


def read_run(path, *, for_index=False):
    """Reject an unreadable or misplaced file before it can modify a different session."""
    try:
        with gzip.open(path, 'rt', encoding='utf-8') as stream:
            run = json.load(stream)
        if 'id' in run and (not valid_id(run['id']) or path.name != run['id'] + '.json.gz'):
            raise ValueError('Saved session ID does not match its filename.')
        run['summary'] = summary(run)
        # Map-only callers may have just circuit metadata and laps. A session
        # being restored or shown in the library needs its full identity.
        if for_index:
            _validate_session(run)
        return run
    except (gzip.BadGzipFile, EOFError, zlib.error, json.JSONDecodeError, UnicodeError,
            KeyError, TypeError, AttributeError, IndexError, ArithmeticError) as exc:
        raise ValueError(f'Cannot read saved session {path.name[:8]}. Check your backup.') from exc


def _validate_session(run):
    """Check the saved fields used by the library before listing or moving a run."""
    brief = index_entry(run)
    history = run.get('ai_history', [])
    recording = run.get('recording')
    if not valid_index(brief, run['id']) or not isinstance(run['laps'], list):
        raise ValueError('Incomplete session metadata.')
    if not isinstance(history, list) or any(not isinstance(entry, dict) for entry in history):
        raise ValueError('Invalid saved answer history.')
    # Earlier summary-only imports have no attached recording.
    if recording is not None:
        sha = recording.get('sha256') if isinstance(recording, dict) else None
        if not isinstance(sha, str) or not re.fullmatch(r'[a-f0-9]{64}', sha):
            raise ValueError('Invalid recording identifier.')
    json.dumps(brief, allow_nan=False)


def index_entry(run):
    brief = {key: run[key] for key in ('id', 'filename', 'imported_at', 'summary')}
    brief['metadata'] = {key: run['metadata'].get(key) for key in
                         ('car', 'track', 'configuration', 'recorded_at', 'setup_name')}
    brief['notes'] = {key: run['notes'].get(key) for key in ('setup_label', 'objective', 'verdict')}
    brief['analysis_version'] = run.get('analysis', {}).get('version')
    brief['previous_id'] = run.get('analysis', {}).get('previous', {}).get('source_id')
    return brief


def valid_index(brief, run_id):
    if not isinstance(brief, dict) or brief.get('id') != run_id:
        return False
    if not all(isinstance(brief.get(k), str) for k in ('filename', 'imported_at')):
        return False
    if not all(isinstance(brief.get(k), dict) for k in ('metadata', 'notes', 'summary')):
        return False
    if not all(isinstance(brief['metadata'].get(k), str) for k in ('car', 'track')):
        return False
    best = brief['summary'].get('best')
    count = brief['summary'].get('usable_laps')
    return (type(count) is int and count >= 0 and
            (best is None or type(best) in (int, float) and math.isfinite(best)))


def catalog(data):
    """A missing, stale or corrupt index cannot hide a sound run. Reads never repair files."""
    runs, issues = [], []
    for path in (data / 'runs').glob('*.json.gz'):
        rid = path.name[:-8]
        if not valid_id(rid):
            continue
        index = data / 'index' / (rid + '.json')
        try:
            if path.is_symlink() or not path.is_file():
                raise ValueError('Saved session file is unavailable.')
            try:
                if index.is_symlink() or index.stat().st_mtime_ns < path.stat().st_mtime_ns:
                    raise ValueError('Stale index')
                brief = json.loads(index.read_text(encoding='utf-8'))
                if not valid_index(brief, rid):
                    raise ValueError('Invalid index')
                json.dumps(brief, allow_nan=False)
            except (OSError, ValueError, OverflowError):
                brief = index_entry(read_run(path, for_index=True))
                issues.append({'id':rid, 'message':'Listed using the saved run. The index is missing or outdated.'})
            runs.append(brief)
        except (OSError, ValueError):
            issues.append({'id':rid, 'message':'Cannot read this saved run. Check your backup.'})
    return {'runs':sorted(runs, key=lambda r: r['imported_at'], reverse=True), 'issues':issues}


def archive_path(data, rid):
    if not valid_id(rid):
        raise ValueError('Invalid run identifier.')
    directory = data / 'removed-runs' / rid
    path = directory / (rid + '.json.gz')
    if (directory.is_symlink() or path.is_symlink() or
            path.resolve() != data.resolve() / 'removed-runs' / rid / path.name):
        raise ValueError('Invalid archived session location.')
    return path


def removed_sessions(data):
    """Read the archive on demand. The token binds Restore to the exact reviewed bytes."""
    entries = []
    for directory in (data / 'removed-runs').glob('*'):
        rid = directory.name
        if not valid_id(rid):
            continue
        try:
            path = archive_path(data, rid)
            if not path.is_file():
                continue
            token = digest(path)
            run = read_run(path, for_index=True)
            brief = index_entry(run)
            brief['token'] = token
            brief['answer_count'] = len(run.get('ai_history') or [])
            brief['recording_sha256'] = (run.get('recording') or {}).get('sha256')
            if any(p.exists() for p in (data/'runs'/path.name, data/'index'/(rid+'.json'))):
                brief['error'] = 'This ID already has an active session or index. Existing files are protected.'
            entries.append(brief)
        except (OSError, ValueError):
            entries.append({'id':rid, 'error':'Cannot read the archived run. Check your backup.'})
    return sorted(entries, key=lambda item: item.get('imported_at', ''), reverse=True)


def restore_session(data, rid, token, write):
    """Called under the server's save lock. Moving the gzip keeps its original ID and bytes."""
    archived = archive_path(data, rid)
    if not archived.is_file():
        raise ValueError('This session is no longer in Removed sessions. Refresh the list.')
    if not isinstance(token, str) or token != digest(archived):
        raise ValueError('The removed session changed. Refresh the list before restoring it.')
    run = read_run(archived, for_index=True)
    target = data / 'runs' / archived.name
    index = data / 'index' / (rid + '.json')
    for path in (target, index):
        if path.is_symlink() or path.exists() or path.resolve() != data.resolve() / path.parent.name / path.name:
            raise ValueError('A session or index with this ID already exists. No files were replaced.')
        path.parent.mkdir(parents=True, exist_ok=True)
    # Publish the original analysis before its optional index. A crash in between
    # leaves a recoverable run that catalog() can show without an index.
    os.replace(archived, target)
    try:
        write(index, index_entry(run))
    except Exception:
        os.replace(target, archived)
        raise
    return {'restored':True, 'id':rid}
