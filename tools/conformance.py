"""Check a private build, comparing leaf functions and tracing startup to WinMain."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def require(condition, why):
    if not condition:
        raise ValueError(why)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def run(command, work):
    r = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=25)
    if r.returncode:
        raise ValueError(f'{Path(command[0]).name} exited {r.returncode}: {r.stderr[-1400:]}')
    return json.loads(r.stdout), r.stderr.strip()


def trace(path):
    lines = path.read_text(encoding='ascii').splitlines()
    require(lines and all(re.fullmatch(r'\d+ [0-9A-Fa-f]{8}', line) for line in lines),
            'Incomplete or malformed PCRecomp trace')
    return [int(line.split()[1], 16) for line in lines]


def check_boot(profile, lift, info, diagnostics, calls):
    # A successful exit alone can conceal unresolved indirect calls.
    match = re.fullmatch(r'\[bind\] 0x00400000: (\d+) native, (\d+) guest, (\d+) shimmed, 0 unresolved',
                         diagnostics)
    require(match is not None, 'Unexpected startup diagnostics: ' + diagnostics[:1200])
    require(sum(map(int, match.groups())) == lift['imports'], 'Import total changed')
    require(info['game'] == profile['id'] and info['dispatch'] == lift['dispatch'],
            'Wrong host or dispatch count')
    require(info['entry'] == calls[0] == profile['entry'] and
            info['winmain'] == calls[-1] == profile['winmain'] and
            calls.count(profile['winmain']) == 1 and info['calls'] == len(calls),
            'Trace does not run from the PE entry to the first WinMain entry')
    require(set(profile['startup_seeds']).issubset(calls), 'Missing startup callback')
    return dict(info, unique=len(set(calls)), bindings=list(map(int, match.groups())),
                trace_sha256=hashlib.sha256(b''.join(x.to_bytes(4, 'little') for x in calls)).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('work', type=Path)
    args = parser.parse_args()
    work = args.work.resolve(strict=True)
    require(not work.is_relative_to(ROOT) and
            not any((p / '.git').exists() for p in (work, *work.parents)), 'Use an external build')
    profile = load(ROOT / 'profile.json')
    lift = load(work / 'lift.json')
    require(lift == load(ROOT / 'baseline.json'), 'Static metrics differ from baseline.json')
    exe = work / 'input' / profile['exe']
    host = work / 'build' / 'baseline.exe'
    require(hashlib.sha256(exe.read_bytes()).hexdigest() == profile['sha256'] == lift['sha256'],
            'Wrong retail revision')
    # Every run gets fresh logs so a failure cannot inherit evidence from a previous pass.
    logs = Path(tempfile.mkdtemp(prefix='check-', dir=work))
    tests, err = run([sys.executable, ROOT / 'tools' / 'compare.py', exe, ROOT / 'profile.json',
                      host, '--trace', logs / 'probe.trace'], work)
    require(not err and tests == {'ok': True, 'tests': 48}, 'Differential check failed: ' + err)
    require(trace(logs / 'probe.trace') == [va for va in profile['probes'] for _ in range(16)],
            'Unexpected probe dispatch order')
    boot = []
    for n in range(2):
        filename = logs / f'startup-{n}.trace'
        data, diagnostics = run([host, '--startup', '--trace', filename], work)
        boot.append(check_boot(profile, lift, data, diagnostics, trace(filename)))
    summary = dict(probes=tests, startup=boot,
                   same_path=boot[0]['trace_sha256'] == boot[1]['trace_sha256'],
                   host_sha256=hashlib.sha256(host.read_bytes()).hexdigest())
    (logs / 'result.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=2))
    print(f'PASS: 48 differential cases and two clean startup runs. Logs: {logs}')
    if not summary['same_path']:
        print('Note: both traces reached WinMain via different call sequences.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.SubprocessError) as e:
        sys.exit('FAIL: ' + str(e))
