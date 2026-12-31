"""Read-only local comparison of v0.7 and current import size and warm plot requests."""
import argparse
from contextlib import ExitStack
import hashlib
import io
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time
import zipfile


ROOT = Path(__file__).resolve().parents[1]
BASE = '47c684c'


def measure(path):
    from analysis import analyze
    from plot_stats import calculate

    run = analyze(path, recording_sha=path.stem)
    size = len(json.dumps(run, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode())
    run.update(id='local', recording=dict(sha256=path.stem))
    run.setdefault('notes', {})
    ids = [lap['id'] for lap in run['laps'] if lap['eligible']][:2]
    if len(ids) != 2:
        raise ValueError('Need two eligible laps.')
    request = dict(lap_ids=ids, channels=['Speed', 'Throttle', 'Brake'], trace_pixels=1000)
    print(size, flush=True)
    for _ in sys.stdin:
        start = time.perf_counter()
        rows = calculate(path.parent.parent, run, request)['rows']
        payload = json.dumps(rows, sort_keys=True, allow_nan=False).encode()
        elapsed = 1000*(time.perf_counter()-start)
        if len(rows) != 6 or not all(r['available'] for r in rows):
            raise ValueError('Missing comparison channels.')
        print(json.dumps([elapsed, hashlib.sha256(payload).hexdigest()]), flush=True)


def compare(data):
    paths = sorted((data/'recordings').glob('*.ibt'), key=lambda p:(p.stat().st_size, p.name))
    if len(paths) < 3:
        raise ValueError('Need at least three recordings.')
    with tempfile.TemporaryDirectory() as temp:
        archive = subprocess.check_output(['git', 'archive', '--format=zip', BASE, '*.py', 'profiles'], cwd=ROOT)
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            bundle.extractall(temp)
        for path in (paths[0], paths[len(paths)//2], paths[-1]):
            with ExitStack() as stack:
                workers, sizes = [], []
                for directory in (temp, ROOT):
                    worker = stack.enter_context(subprocess.Popen(
                        [sys.executable, '-B', '-X', 'utf8', __file__, str(path), '--measure'],
                        cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
                    sizes.append(int(worker.stdout.readline()))
                    workers.append(worker)
                times = [[], []]
                for i in range(24):
                    digests = set()
                    for idx in (i % 2, 1 - i % 2):
                        worker = workers[idx]
                        print('measure', file=worker.stdin, flush=True)
                        ms, digest = json.loads(worker.stdout.readline())
                        digests.add(digest)
                        if i >= 4:
                            times[idx].append(ms)
                    if len(digests) != 1:
                        raise ValueError('Plot output changed.')
                print(json.dumps(dict(mib=round(path.stat().st_size/2**20, 1), bytes=sizes,
                                      ms=list(map(median, times)),
                                      paired_delta_ms=median(b-a for a,b in zip(*times)))), flush=True)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('data', type=Path)
    cli.add_argument('--measure', action='store_true', help=argparse.SUPPRESS)
    args = cli.parse_args()
    if args.measure:
        sys.path.insert(0, str(Path.cwd()))
        measure(args.data.resolve())
    else:
        compare(args.data.resolve())
