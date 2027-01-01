#!/usr/bin/env python3
"""The rules of the contests (engine/src/battle_rules.c) on the real stages.xml: engine/tests/test_battle_rules.c plays them frame by frame under
ASan and UBSan. The port against the numbers of the file; the original code is not run here (docs/ACT2_PLAN.md)."""
import re
import subprocess
import tempfile
from pathlib import Path

import sf2_game_files
from sf2_recovery import ROOT


def main():
    with tempfile.TemporaryDirectory(prefix='sf2-rules-') as folder:
        d = Path(folder)
        targets = [a.get('Name') for a in sf2_game_files.D.load_xml(sf2_game_files.TABLES / 'internalSettings.xml').iter('AlignTargetAttributes').__next__()]
        listed = re.search(r'kPowered\[\] = \{(.*?)\}', (ROOT / 'engine/src/battle_rules.c').read_text(), re.S).group(1)
        if re.findall(r'"(\w+)"', listed) != targets:
            raise SystemExit(f'the attributes of WarriorPower: {targets}')
        sf2_game_files.D.write_tree(d / 'stages.sf2', sf2_game_files.D.load_xml(sf2_game_files.TABLES / 'stages.xml'))
        subprocess.run(['clang', '-std=c11', '-O1', '-g', '-Wall', '-Wextra', '-Werror', '-ffp-contract=off', '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                        '-I', ROOT / 'engine/include', ROOT / 'engine/tests/test_battle_rules.c', *(ROOT / f'engine/src/{n}.c' for n in ('quest', 'account', 'data_tree', 'fight_player', 'shop')),
                        '-lm', '-o', d / 'test'], check=True)
        run = subprocess.run([d / 'test', d / 'stages.sf2'], capture_output=True, text=True)
        print(run.stdout.strip())
        if run.returncode:
            raise SystemExit(f'exit {run.returncode}\n{run.stderr[-2000:]}')


if __name__ == '__main__':
    main()
