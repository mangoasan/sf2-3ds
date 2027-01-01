#!/usr/bin/env python3
"""The perk tree of the port (engine/src/perk_tree.c) over CharacterProgress.xml for 40 players who choose by chance: the rows open in order, an
upgrade only for a perk that is known, the steps, the texts with their numbers. Against the XML by another parser; ASan, UBSan. The rules
were read in the code of the original (docs/SHOP_LAYOUT.md, 6.2), the original is not run here."""
import hashlib
import subprocess
import tempfile
from pathlib import Path

import sf2_data_files as D
import sf2_game_files
from sf2_recovery import ROOT


def main():
    root = D.load_xml(sf2_game_files.TABLES / 'CharacterProgress.xml')
    rows = [(int(l.get('Value')), [(o.get('Name'), o.tag) for o in l]) for l in root.find('PerkTree')]
    texts = {(p.get('Name'), int(u.get('Value'))): u.get('Description') for p in root.find('Perks') for u in p.findall('UpgradeLevel')}
    digest, steps = hashlib.sha256(), 0
    with tempfile.TemporaryDirectory(prefix='sf2-perks-') as d:
        d = Path(d)
        sf2_game_files.prepare(d, ratings=False)             # the tree reads none of them
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I',
                        ROOT / 'engine/include', ROOT / 'engine/tests/test_perk_tree.c', *(ROOT / f'engine/src/{s}.c' for s in ('perk_tree', 'account', 'data_tree')),
                        '-o', d / 't'], check=True)
        for seed in range(40):
            run = subprocess.run([d / 't', d / 'romfs/game/progress.sf2', d / 'romfs/game/user.sf2', str(seed)], capture_output=True, text=True)
            if run.returncode:
                raise SystemExit(f'player {seed}: exit {run.returncode} {run.stdout[-300:]} {run.stderr[-1500:]}')
            have, at = {}, 0
            for line in run.stdout.splitlines():
                left, offered = line.split(' |')
                level, waiting, row, name, step, text = left.split(' ', 5)
                value, options = rows[at]
                open_now = [n for n, tag in options if tag == 'Perk' or n in have]
                have[name] = have.get(name, 0) + (name in open_now)
                want = (value, open_now, have[name], texts.get((name, have[name])) or '-', sum(1 for v, _ in rows[at:] if v <= int(level)))
                if (int(row), offered.split(), int(step), text, int(waiting)) != want or name not in open_now:
                    raise SystemExit(f'player {seed}: {line}, {want} expected')
                at += 1
                steps += 1
            if at != sum(1 for v, _ in rows if v <= 52):
                raise SystemExit(f'player {seed}: {at} rows of {len(rows)}')
            digest.update(run.stdout.encode())
    print(f'40 players, {steps} choices, {len(rows)} rows; result {digest.hexdigest()}')


if __name__ == '__main__':
    main()
