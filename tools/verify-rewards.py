#!/usr/bin/env python3
"""The rewards of the port (engine/src/reward.c) for every fight of the WHOLE stages.xml, all zones, against the same XML read by another
parser; ASan, UBSan. The rule (a Reward, its NormalModeReward and the Level rows that fit) is read in the code of the original
(docs/QUESTS.md, 8); the original is not run here."""
import hashlib
import subprocess
import tempfile
from pathlib import Path

import sf2_data_files as D
import sf2_game_files
from sf2_recovery import ROOT

LEVELS = (1, 2, 3, 4, 5, 6, 12, 52)


def expected(reward, level):
    out, base = [0, 0, 0], -1.0
    parts = [reward] + reward.findall('NormalModeReward')[:1]
    rows = [(p, [l for l in p.findall('Level') if int(l.get('Min') or 0) <= level <= int(l.get('Max') or 1 << 30)]) for p in parts]
    for p, fitting in rows:
        for e in (p, *fitting):
            for k, name in enumerate(('Money', 'Exp', 'Bonus')):
                out[k] += int(e.get(name) or 0)
            base = float(e.get('PrizeBase')) if e.get('PrizeBase') else base
    return '%d %d %d %g' % (*out, base)


def main():
    root = D.load_xml(sf2_game_files.TABLES / 'stages.xml')
    want = [expected(r, level) for z in root.find('Zones') for b in z.findall('Battle') for f in b.findall('Fight') for r in f.findall('Rewards/Reward')
            for level in LEVELS]
    with tempfile.TemporaryDirectory(prefix='sf2-reward-') as d:
        d = Path(d)
        D.write_tree(d / 'stages.sf2', root)
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I',
                        ROOT / 'engine/include', ROOT / 'engine/tests/test_reward.c', ROOT / 'engine/src/reward.c', ROOT / 'engine/src/data_tree.c', '-o', d / 't'], check=True)
        run = subprocess.run([d / 't', d / 'stages.sf2'], capture_output=True, text=True)
    if run.returncode:
        raise SystemExit(f'exit {run.returncode} {run.stderr[-1500:]}')
    got = run.stdout.splitlines()
    for n, (a, b) in enumerate(zip(got, want)):
        if a != b:
            raise SystemExit(f'row {n}: {a}, {b} expected')
    if len(got) != len(want):
        raise SystemExit(f'{len(got)} rows, {len(want)} expected')
    print(f'{len(got)} rewards, the largest {max(int(r.split()[0]) for r in got)} coins; result {hashlib.sha256(run.stdout.encode()).hexdigest()}')


if __name__ == '__main__':
    main()
