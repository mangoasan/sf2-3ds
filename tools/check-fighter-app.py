#!/usr/bin/env python3
"""Light check of a change confined to the fighter application (fighter/).

Builds the fighter preview and runs the application verifiers: the engine
code linked into the new sf2-fighter-preview.elf must give the same results
(result_sha256) as the reports of the last full matrix in docs/recovery.
Reports go to build/recovery/light/; docs/recovery and the matrix outputs in
build/recovery are not touched. This is no runtime checkpoint: the next full
matrix and audit include the change. The GUI check of the new binary is
separate (tools/check-fighter-preview.py, four profiles, one at a time)."""
import argparse
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from sf2_recovery import ROOT, sha256

ELF = 'build/fighter-preview/sf2-fighter-preview.elf'
JOBS = (
    ('fighter-preview-model', ['tools/verify-model-scene.py', '--hard-float', '--arm-elf', ELF]),
    ('fighter-preview-pose-loop', ['tools/verify-pose-loop.py', '--hard-float', '--arm-elf', ELF]),
    *((f'fighter-preview-fight-{n}', [f'tools/verify-fight-{n}.py', '--application'])
      for n in ('pack', 'enemy', 'hit', 'round', 'labels', 'bars', 'timer', 'marks', 'panel', 'messages', 'names', 'camera', 'results', 'style', 'ai')),
    *((f'fighter-preview-{n}', [f'tools/verify-{n}.py', '--application']) for n in ('fight-sparks', 'scene-effects', 'fight-arrow', 'fight-perks', 'fight-battles', 'fight-tactic-table')),
    ('fighter-preview-sound-mixer', ['tools/verify-sound-mixer.py', '--application']),
)
# Paths outside fighter/ whose change needs the full matrix instead.
ENGINE_PATHS = ('engine/', 'tools/', 'input/', 'config/')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-j', '--jobs', type=int, default=os.cpu_count() or 1)
    args = parser.parse_args()
    if subprocess.run(['pgrep', '-f', 'tools/check-engine.py'], capture_output=True).returncode == 0:
        raise SystemExit('The full matrix is running: it uses the same build directories')
    changed = subprocess.run(['git', 'diff', '--name-only', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    outside = [p for p in changed if p.startswith(ENGINE_PATHS) and p != 'tools/check-fighter-preview.py']
    started = time.monotonic()
    subprocess.run([str(ROOT/'tools/build-fighter-preview')], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    light = ROOT/'build/recovery/light'; light.mkdir(parents=True, exist_ok=True)

    def run(job):
        name, command = job
        report = f'light/{name}-validation.json'
        log = light/f'{name}.log'
        env = dict(os.environ, SF2_CHECK_TEMP_TAG='light-'+name)
        with log.open('w') as out:
            code = subprocess.run([sys.executable, *command, '--report-name', report], cwd=ROOT, env=env,
                                  stdout=out, stderr=subprocess.STDOUT).returncode
        got = json.loads((ROOT/'build/recovery'/report).read_text()) if code == 0 else {}
        expected = json.loads((ROOT/'docs/recovery'/f'{name}-validation.json').read_text())['result_sha256']
        return dict(name=name, returncode=code, status=got.get('status'), result_sha256=got.get('result_sha256'),
                    expected_result_sha256=expected, same=got.get('result_sha256') == expected and got.get('status') == 'pass')
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        results = list(pool.map(run, JOBS))
    passed = all(r['same'] for r in results)
    summary = dict(status='pass' if passed else 'fail',
                   binary_sha256=sha256((ROOT/'build/fighter-preview/sf2-fighter-preview.3dsx').read_bytes()),
                   elf_sha256=sha256((ROOT/ELF).read_bytes()), changed_outside_fighter=outside,
                   minutes=round((time.monotonic()-started)/60, 1), reports=results,
                   limitation='Light check: no full matrix, no audit, no runtime checkpoint')
    (light/'fighter-app-check.json').write_text(json.dumps(summary, indent=2)+'\n')
    for r in results:
        print(('PASS' if r['same'] else 'FAIL'), r['name'], (r['result_sha256'] or '')[:12], flush=True)
    if outside:
        print('Changed outside fighter/: the full matrix is required:', ', '.join(outside))
    print(f"{summary['status'].upper()} fighter application: {len(results)} reports in {summary['minutes']} min; "
          f"binary {summary['binary_sha256']}")
    sys.exit(0 if passed and not outside else 1)


if __name__ == '__main__':
    main()
