"""Content-addressed original recordings. No lossy trace cache is read here."""
import hashlib
from functools import lru_cache
import os
import shutil
import stat
import uuid
from pathlib import Path
from telemetry import IBT, TelemetryError, disk_header


def file_version(path, info):
    signature = (str(path), info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    return hashlib.sha256(repr(signature).encode()).hexdigest()


def local_candidates(roots):
    for root in roots:
        for path in root.glob('*.ibt'):
            try:
                info = path.lstat()
                if stat.S_ISREG(info.st_mode):
                    yield path, info
            except OSError:
                continue


def inspect_candidate(path, info, now):
    # Windows OFFLINE, RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS. Do not hydrate during discovery.
    version = file_version(path, info)
    if getattr(info, 'st_file_attributes', 0) & (0x1000 | 0x40000 | 0x400000):
        return version, 'online'
    if now - info.st_mtime < 5:
        return version, 'recent'
    try:
        # A writer can update the declared sample count in place without changing
        # any stat fields. Always read the header and bind it to the selection.
        with path.open('rb', buffering=0) as stream:
            header = stream.read(144)
        disk_header(header, info.st_size)
        if file_version(path, path.lstat()) != version:
            return version, 'recent'
    except TelemetryError:
        return version, 'incomplete'
    except OSError:
        return version, 'unavailable'
    return version + '.' + hashlib.sha256(header).hexdigest(), 'ready'


def matches_selection(path, token):
    version = file_version(path, Path(path).lstat())
    if '.' in token:
        with Path(path).open('rb') as stream:
            version += '.' + hashlib.sha256(stream.read(144)).hexdigest()
    return version == token


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def retain(data, path, *, expected_version=None):
    root = Path(data) / 'recordings'
    root.mkdir(parents=True, exist_ok=True)
    temporary = root / (uuid.uuid4().hex + '.tmp')
    try:
        if expected_version and not matches_selection(path, expected_version):
            raise ValueError('Recording changed. Refresh the file list and select it again.')
        shutil.copyfile(path, temporary)
        if expected_version and not matches_selection(path, expected_version):
            raise ValueError('Recording changed during import. Wait for logging to stop and refresh.')
        log = IBT(temporary, False)
        sha = digest(temporary)
        target = root / (sha + '.ibt')
        if target.exists():
            if digest(target) != sha:
                raise ValueError('Retained recording failed its checksum; restore the original.')
        else:
            os.replace(temporary, target)
        return {'sha256': sha, 'bytes': target.stat().st_size, 'sample_count': log.count,
                'tick_rate': log.tick_rate, 'format': 'original IBT', 'precision': 'native recorded values'}
    finally:
        temporary.unlink(missing_ok=True)


@lru_cache(maxsize=12)
def _verified_header(path, sha, signature):
    """Cache only immutable layout and metadata, never open files or sample buffers."""
    if digest(path) != sha:
        raise ValueError('Original recording was changed. Evidence access is disabled.')
    log = IBT(path, False)
    if _signature(path) != signature:
        raise ValueError('Original recording changed while opening it. Try again.')
    return log


def _signature(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino


def open_recording(data, run):
    recording = run.get('recording')
    if not recording:
        raise ValueError('This run is summary-only. Attach its original recording first.')
    sha = recording['sha256']
    if len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha):
        raise ValueError('Invalid recording identifier.')
    path = Path(data) / 'recordings' / (sha + '.ibt')
    return _verified_header(path.resolve(), sha, _signature(path))


def validate_attachment(old, candidate):
    for key in ['car', 'car_id', 'track_id', 'configuration', 'recorded_at', 'tick_rate', 'setup', 'setup_name', 'build', 'available_channels']:
        if old['metadata'].get(key) != candidate['metadata'].get(key):
            raise ValueError(f'Recording does not match this run ({key}). Import it as a new run.')
    if len(old['laps']) != len(candidate['laps']):
        raise ValueError('Recording lap boundaries do not match. Import as a new run.')
    for a, b in zip(old['laps'], candidate['laps']):
        for key in ['number', 'session', 'duration', 'complete', 'eligible', 'traces']:
            if a.get(key) != b.get(key):
                raise ValueError(f'Recording evidence does not match ({key}). Import as a new run.')
