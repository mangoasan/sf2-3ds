#!/usr/bin/env python3
"""Models of fighters joined at run time (engine/src/model_join.c) against tools/sf2_model_assets.compile_model_scene, which verify-model-assets.py
compares with the original loader: every weapon, armour and helm of list.xml once, and sets of three by chance. Byte for byte, except for the
SHA-256 of the XML files in the header. Then damaged parts: refused or joined, never a wrong access (ASan, UBSan)."""
import concurrent.futures
import hashlib
import json
import random
import struct
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import sf2_battles as B
import sf2_data_files as D
import sf2_model_parts as MP
from sf2_fight_weapons_oracle import game_file
from sf2_model_assets import compile_model_scene
from sf2_recovery import ROOT

CHILDREN = (('skeleton_missile', 'ranged_titans_harpoon'),)       # its rope hangs on the parent: SF2_SCENE_OUTSIDE
SLOTS = ('Weapon', 'Armor', 'Helm')


def main():
    names = {s: [] for s in SLOTS}
    body = {}
    for item in ET.parse(B.ITEMS).getroot().iter('Item'):
        model, slot = item.get('Model'), item.get('Type')
        if item.get('Name') in ('Body', 'Head'):
            body[slot] = model
        if slot in names and model and model not in names[slot] and game_file(f'assets/models/{model}.xml'):
            names[slot].append(model)
    chance = random.Random(19381)
    sets = [(None, None, None)]
    for n, slot in enumerate(SLOTS):
        for model in names[slot]:
            row = [None, body.get('Armor'), body.get('Helm')]
            row[n] = model
            sets.append(tuple(row))
    sets += [tuple(chance.choice(names[s]) for s in SLOTS) for _ in range(120)]
    with tempfile.TemporaryDirectory(prefix='sf2-join-') as d:
        d = Path(d)
        subprocess.run(['clang', '-std=c11', '-g', '-O1', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined', '-fno-sanitize-recover=all', '-I', ROOT / 'engine/include',
                        ROOT / 'engine/tests/test_model_join.c', *(ROOT / f'engine/src/{s}.c' for s in ('model_join', 'model_scene', 'scene', 'data_tree')), '-lm', '-o', d / 't'], check=True)
        skeleton = next(i.get('Model') for i in ET.parse(B.ITEMS).getroot().iter('Item') if i.get('Name') == 'Skeleton')
        sizes, later = {}, {}
        for model in sorted({skeleton, *(m for row in names.values() for m in row)}):
            try:
                sizes[model] = len(MP.write_part(d / f'{model}.sf2', game_file(f'assets/models/{model}.xml')))
            except (ValueError, KeyError, ET.ParseError) as e:  # nor does compile_model_scene read it yet
                try:
                    compile_model_scene([game_file(f'assets/models/{m}.xml') for m in (skeleton, model)])
                except (ValueError, KeyError, ET.ParseError):
                    later[model] = f'{type(e).__name__}: {str(e).split(chr(47))[-1]}'
                else:
                    raise
        sets = [row for row in sets if not set(row) & set(later)]
        names = {s: [m for m in row if m not in later] for s, row in names.items()}

        def run(number, parts):
            out = d / f'out{number}'
            r = subprocess.run([d / 't', out, *parts], capture_output=True, text=True)
            return r, out.read_bytes() if r.returncode == 0 else b''

        def check(job):
            number, row = job
            models = [skeleton, *(m for m in row if m)]
            paths = [game_file(f'assets/models/{m}.xml') for m in models]
            try:
                want = compile_model_scene(paths)
            except (ValueError, KeyError) as e:
                want = None
            r, got = run(number, [d / f'{m}.sf2' for m in models])
            if want is None:
                if r.returncode != 3:
                    raise SystemExit(f'{models}: the tool refuses it, the engine ends with {r.returncode} {r.stderr[-800:]}')
                return None
            if r.returncode or got[:72] + got[104:] != want[:72] + want[104:]:
                raise SystemExit(f'{models}: exit {r.returncode}, {len(got)} bytes, {len(want)} expected {r.stderr[-1500:]}')
            return got

        def hurt(number):
            c = random.Random(number)
            row = [skeleton, c.choice(names['Weapon'])]
            data = bytearray((d / f'{row[1]}.sf2').read_bytes())
            words = (len(data) - 32) // 4
            for _ in range(c.randint(1, 3)):
                at = 32 + 4 * (c.randrange(8) if c.random() < 0.2 else c.randrange(words))
                data[at:at + 4] = struct.pack('<I', c.choice((0, 1, 0xffffffff, 0x7fffffff, c.getrandbits(32), c.randrange(2000))))
            path = d / f'hurt{number}'
            path.write_bytes(D.pack('PART', MP.VERSION, bytes(data[32:])))
            r, _ = run(f'h{number}', [d / f'{skeleton}.sf2', path])
            if r.returncode not in (0, 2, 3, 4) or r.stderr:
                raise SystemExit(f'damaged part {number} of {row[1]}: exit {r.returncode} {r.stderr[-1500:]}')
            return r.returncode

        digest = hashlib.sha256()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            joined = list(pool.map(check, enumerate(sets)))
            for number, row in enumerate(CHILDREN):         # their own digest: the sets above keep theirs
                for model in row:
                    MP.write_part(d / f'{model}.sf2', game_file(f'assets/models/{model}.xml'))
                paths = [game_file(f'assets/models/{m}.xml') for m in row]
                want, (r, got) = compile_model_scene(paths), run(f'c{number}', [d / f'{m}.sf2' for m in row])
                if r.returncode or got[:72] + got[104:] != want[:72] + want[104:]:
                    raise SystemExit(f'{row}: exit {r.returncode}, {len(got)} bytes, {len(want)} expected {r.stderr[-1500:]}')
            codes = list(pool.map(hurt, range(400)))
        for got in joined:
            digest.update(got or b'refused')
    sizes_out = [len(g) for g in joined if g]
    report = dict(status='pass', sets=len(sets), refused=sum(g is None for g in joined), not_supported=later, parts=len(sizes), part_bytes=sum(sizes.values()), largest_part=max(sizes.values()),
                  largest_model=max(sizes_out), damaged={str(c): codes.count(c) for c in sorted(set(codes))}, result_sha256=digest.hexdigest())
    (ROOT / 'build/recovery/model-join.json').write_text(json.dumps(report, indent=1) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
