#!/usr/bin/env python3
"""The TREE files against the XML tables they come from: the C reader prints the whole tree, under ASan and UBSan."""
import subprocess
import tempfile
from pathlib import Path

import sf2_data_files as D
from sf2_recovery import INPUT, ROOT

ASSETS = INPUT / 'unpacked/files/assets'
FILES = ['quests.xml', 'quest_extensions/zone_1/story.xml', 'stages.xml', 'list.xml', 'CharacterProgress.xml', 'usersDefault.xml', 'perks.xml']


def show(e, out):
    out.append('(' + e.tag + ''.join(f'|{k}={v}' for k, v in e.attrib.items()) + '|:' + (e.text or '').strip())
    for c in e:
        if isinstance(c.tag, str):
            show(c, out)
    out.append(')\n')


def main():
    with tempfile.TemporaryDirectory(prefix='sf2-data-') as d:
        d = Path(d)
        subprocess.run(['clang', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-g', '-O1', '-fsanitize=address,undefined', '-fno-sanitize-recover=all',
                        '-I', ROOT / 'engine/include', ROOT / 'engine/tests/test_data_tree.c', ROOT / 'engine/src/data_tree.c', '-o', d / 't'], check=True)
        for name in FILES:
            root = D.load_xml(ASSETS / name)
            data = D.write_tree(d / 'x.sf2', root)
            got = subprocess.run([d / 't', d / 'x.sf2'], capture_output=True)
            if got.returncode:
                raise SystemExit(f'{name}: exit {got.returncode}\n{got.stderr.decode()[-2000:]}')
            want = []
            show(root, want)
            if got.stdout.decode() != ''.join(want):
                raise SystemExit(f'{name}: the trees differ')
            print(f'{name}: {len(data)} bytes, {sum(1 for _ in root.iter())} elements, the same tree')


if __name__ == '__main__':
    main()
