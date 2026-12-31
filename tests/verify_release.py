"""Run Stint's software checks without a simulator, an AI account or saved runs."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
# Explicit lists keep live command scripts and private recording checks out.
BROWSER = (
    'smoke', 'recovery', 'recordings', 'wheels', 'detection', 'lap_comparison', 'evidence', 'review', 'matched',
    'experiments', 'response_formatting', 'live', 'fuel', 'decisions', 'remote', 'spotter',
)
ENDURANCE = ('live', 'remote')


def commands(node, *, browser=False, endurance=False):
    python = [sys.executable, '-B', '-X', 'utf8']
    yield [*python, '-m', 'unittest', 'discover', '-s', 'tests', '-v']
    yield [*python, 'examples/indy-8-hour/summarize.py']
    yield [node, '--test', 'tests/spotter.test.js']
    yield [node, '--test', 'tests/damper.test.js']
    for script in sorted((ROOT / 'web').glob('*.js')):
        yield [node, '--check', script.relative_to(ROOT).as_posix()]
    if browser:
        for name in BROWSER:
            yield [*python, f'tests/browser_{name}.py']
    if endurance:
        for name in ENDURANCE:
            yield [*python, f'tests/validate_{name}_endurance.py']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser', action='store_true',
                        help='Also exercise Edge, Windows OCR and loopback HTTPS using generated data.')
    parser.add_argument('--endurance', action='store_true',
                        help='Also simulate two eight-hour sessions at 20 Hz. Allow several minutes.')
    args = parser.parse_args()
    node = shutil.which('node')
    if not node:
        parser.error('Install Node.js to run the JavaScript checks.')
    if args.browser and sys.platform != 'win32':
        parser.error('--browser requires Windows for the Edge and OCR checks.')
    env = os.environ.copy()
    for name in ('PYTHONOPTIMIZE', 'OPENAI_API_KEY', 'OPENAI_MODEL', 'IRACING_TELEMETRY_DIR'):
        env.pop(name, None)
    steps = list(commands(node, browser=args.browser, endurance=args.endurance))
    start = time.monotonic()
    for index, step in enumerate(steps, 1):
        label = ' '.join([Path(step[0]).name, *step[1:]])
        print(f'\n[{index}/{len(steps)}] {label}', flush=True)
        result = subprocess.run(step, cwd=ROOT, env=env)
        if result.returncode:
            print(f'Check failed with exit code {result.returncode}. Rerun {label}', file=sys.stderr)
            return 1
    print(f'\nPassed {len(steps)} software checks in {time.monotonic()-start:.1f} seconds.')
    print('Private recording checks and live simulator acceptance are separate.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
