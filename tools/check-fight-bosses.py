#!/usr/bin/env python3
"""The abilities of the Hermit (PERK_HERMITSTORM) and the Butcher (PERK_EARTHQUAKE), with the players they make, of the Wasp (PERK_WASPFLY) and the Widow (PERK_TELEPORTATION) in whole fights on the portable
engine under ASan and UBSan: engine/tests/test_fight_bosses.c on packs that the genuine loader gives. Only the data come from the original:
the fights are not compared with it."""
import importlib.util
import os
import subprocess
import sys

import sf2_battles as B
import sf2_data_files as D
import sf2_fight_battles_assets as BA
import sf2_fight_pack as PK
import sf2_fight_triggers as FT
import sf2_weapons as W
from sf2_model_assets import compile_model_scene
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('children', ROOT / 'tools/verify-fight-children.py')
CV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CV)
# the Warrior, his Perk, its Move (with _ at the end: several), the name of its hit, its key: Up or Super
BOSSES = {'hermit': (('ZONE_2', 'BOSS_HERMIT', '6', 2), 'PERK_HERMITSTORM', 'HermitStormPlayer', 'HermitStorm', 1),
          'butcher': (('ZONE_3', 'BOSS_BUTCHER', '6', 2), 'PERK_EARTHQUAKE', 'ButcherEarthquakePlayer', 'Earthquake', 18),
          'wasp': (('ZONE_4', 'BOSS_WASP', '6', 2), 'PERK_WASPFLY', 'WaspFly_', 'WaspFly', 18),
          'widow': (('ZONE_5', 'BOSS_HUNTRESS', '6', 2), 'PERK_TELEPORTATION', 'WidowTeleportationStart', '@WidowTeleportationEnd', 18)}


def files_of(source, settings, name, folder):
    where, perk, move, hit, key = BOSSES[name]
    mine, theirs = W.worn(W.PLAYER_ITEMS), B.items(where)
    weapons, rows = W.battle_loadouts(mine, theirs, (), (*PK.OPPONENT_PERKS, perk.encode()))
    made = [(W.catalogue()[item], bones, *clothes) for bones, item, *clothes in W.made_by([perk])]
    pack = PK.Pack(source, rows[0], 8, more=(*rows[1:], *(W.child_loadout(*m) for m in made)), unarmed=W.BARE)
    start = list(dict(CV.FH.starting_attributes()).items())
    data = [pack.data, compile_model_scene(W.models(mine)), compile_model_scene(W.models(theirs)), PK.directions(source, pack),
            CV.FH.compile_hits(source, pack, settings, [(1, start, []), (0, start, [])], [w[1] for w in weapons])]
    folder.mkdir(parents=True, exist_ok=True)
    paths = [folder / f'{n}.bin' for n in range(len(data))]
    for path, part in zip(paths, data):
        path.write_bytes(part)
    D.write_tree(folder / 'perks.sf2', FT.definitions([perk]))
    child = ['-', '-']
    if made:
        (folder / 'child.bin').write_bytes(compile_model_scene(W.child_models(*made[0])))
        child = [made[0][0].get('Name'), folder / 'child.bin']
    return pack, [*paths, folder / 'perks.sf2', perk, move, hit, *child, key]


def main():
    source = None
    cases = {}
    with BA.fighting(('ZONE_1', 'Tournament', '1')):
        source = PK.load_world(CV.OriginalFightChildren)
        settings = source.o.load_hit_settings()
        source.delays = source.o.load_settings()
        for name in sys.argv[1:] or BOSSES:
            cases[name] = files_of(source, settings, name, ROOT / f'build/recovery/fight-bosses/{name}')
            print(name, 'pack', len(cases[name][0].data), 'bytes,', len(cases[name][0].chosen[0]), 'Moves', sha256(cases[name][0].data), flush=True)
    binary = temp_path(f'test-fight-bosses-{os.getpid()}')
    subprocess.run([os.environ.get('CC', 'clang'), '-std=c11', '-O1', '-g', '-Wall', '-Wextra', '-Werror', '-ffp-contract=off', '-fno-fast-math', '-fsanitize=address,undefined',
                    '-fno-sanitize-recover=all', '-I', str(ROOT / 'engine/include'), *map(str, sorted((ROOT / 'engine/src').glob('*.c'))),
                    str(ROOT / 'engine/tests/test_fight_bosses.c'), '-lm', '-o', str(binary)], check=True)
    runs = {name: subprocess.Popen([str(binary), *map(str, words)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for name, (_, words) in cases.items()}
    bad = []
    for name, run in runs.items():
        out, err = run.communicate()
        print(name, 'PASS' if not run.returncode else f'FAIL {run.returncode}', out.strip(), err.strip()[-1500:])
        bad += [name] * bool(run.returncode)
    binary.unlink()
    raise SystemExit(f'failed: {bad}' if bad else 0)


if __name__ == '__main__':
    main()
