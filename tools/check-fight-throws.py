#!/usr/bin/env python3
"""Whole fights in which the player throws Needles (three at once, two of them turned) and the opponent a Chakram, on the portable engine
under ASan and UBSan: engine/tests/test_fight_children.c on a pack that the genuine loader gives. Only the data come from the original;
the flight of the Needles is not compared with it."""
import os
import subprocess

import importlib.util
import sf2_fight_battles_assets as BA
import sf2_fight_pack as PK
import sf2_weapons as W
from sf2_model_assets import compile_model_scene
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('children', ROOT / 'tools/verify-fight-children.py')
CV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CV)
WHERE, MINE, THEIRS = ('ZONE_1', 'Tournament', '1'), 'RANGED_NEEDLE', 'RANGED_CHAKRAM'


def files_of(source, settings, mine_name, theirs_name, folder):
    """The seven files of the test: pack, two models, turns, hits, two missiles."""
    mine = W.worn([*W.PLAYER_ITEMS, mine_name])
    theirs = dict(CV.B.items(WHERE), Ranged=W.catalogue()[theirs_name])
    weapons, rows, items = CV.pair_rows(mine, theirs)
    pack = PK.Pack(source, rows[0], 8, more=(*rows[1:], *map(W.child_loadout, items)), unarmed=W.BARE)
    fighters, _ = CV.team_of(WHERE, CV.FH.starting_attributes())
    team = [(p, [(k, v) for k, v in a if k != b'RangedDamage'] + [(b'RangedDamage', int(item.get('RangedDamage')))], r) for (p, a, r), item in zip(fighters, items)]
    data = (pack.data, compile_model_scene(W.models(mine)), compile_model_scene(W.models(theirs)), PK.directions(source, pack),
            CV.FH.compile_hits(source, pack, settings, team, [w[1] for w in weapons]), *(compile_model_scene(W.child_models(i)) for i in items))
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for n, part in enumerate(data):
        out.append(folder / f'{n}.bin')
        out[-1].write_bytes(part)
    return pack, out


def main():
    with BA.fighting(WHERE):
        source = PK.load_world(CV.OriginalFightChildren)
        settings = source.o.load_hit_settings()
        source.delays = source.o.load_settings()
        pack, files = files_of(source, settings, MINE, THEIRS, ROOT / 'build/recovery/fight-throws')
    names = {source.moves[k]['name'].decode() if 'name' in source.moves[k] else source.full_move(k)['name'].decode(): k for k in pack.chosen[0]}
    for need in ('RangedNeedlesPlayer', 'NeedlesFlyUp', 'NeedlesFlyMiddle', 'NeedlesFlyDown', 'RangedHeavyPlayer', 'ChakramFly'):
        if need not in names:
            raise SystemExit(f'the pack lacks {need}')
    binary = temp_path(f'test-fight-throws-{os.getpid()}')
    subprocess.run([os.environ.get('CC', 'clang'), '-std=c11', '-O1', '-g', '-Wall', '-Wextra', '-Werror', '-ffp-contract=off', '-fno-fast-math', '-fsanitize=address,undefined',
                    '-fno-sanitize-recover=all', '-I', str(ROOT / 'engine/include'), *map(str, sorted((ROOT / 'engine/src').glob('*.c'))),
                    str(ROOT / 'engine/tests/test_fight_children.c'), '-lm', '-o', str(binary)], check=True)
    print(subprocess.run([str(binary), *map(str, files)], check=True, capture_output=True, text=True).stdout.strip())
    print('pack', len(pack.data), 'bytes,', len(names), 'Moves', sha256(pack.data))
    binary.unlink()


if __name__ == '__main__':
    main()
