#!/usr/bin/env python3
"""The one SFMV of the act (sf2_weapons.prepare_act): the engine opens it and gives every loadout the Moves of the original.

For each loadout, armed and bare, the Locks of every Move and Trigger of the pack are evaluated by sf2_move_locks_eval on native C
and ARM11 with the context of the file, and compared with the selection of the original 0x4a49ac08 / 0x4a44acec. The loadout n +
unarmed must be the same fighter with Fists.
"""
import argparse
import ctypes as C
import importlib.util
import json
import os
import struct
import subprocess

import sf2_weapons as W
from sf2_recovery import ROOT, sha256, temp_path

spec = importlib.util.spec_from_file_location('fight_weapons', ROOT / 'tools/verify-fight-weapons.py')
V = importlib.util.module_from_spec(spec)
spec.loader.exec_module(V)
PK, K, T, require = V.PK, V.K, V.T, V.require


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--engine')
    ap.add_argument('--report-name', default='act-pack-validation.json')
    args = ap.parse_args()
    root = ROOT / (args.engine or 'engine')
    lib = temp_path(f'libsf2-act-pack-{os.getpid()}.so')
    subprocess.run([os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror', '-Wconversion', '-ffp-contract=off', '-fno-fast-math',
                    '-I', str(root / 'include'), '-shared', '-fPIC', *map(str, sorted((root / 'src').glob('*.c'))), '-lm', '-o', str(lib)], check=True)
    out = root / 'out' if args.engine else ROOT / 'build/recovery/armv6k'
    maker, rows = W.Maker(), W.act_loadouts()
    armed, checks, files = len(rows) // 2, 0, {}
    for name, machine in (('native', lambda: T.NativeMachine(C.CDLL(str(lib)), 8 << 20)), ('softfp', lambda: T.ArmMachine(out / 'sf2-animation-armv6k.elf')),
                          ('hardfp', lambda: T.ArmMachine(out / 'sf2-engine-hardfp.elf'))):
        m = machine()
        V.patient(m) if name != 'native' else None
        pack, turns, manifest = W.prepare_act(maker.world, m.ptr, rows)
        files[name], ty = sha256(pack.data), pack.writer.ty
        vault = K.Vault(m)
        at, slot, value = vault.alloc(len(pack.data)), vault.alloc(16), vault.alloc(16)
        m.write(at, pack.data)
        require(m.call('sf2_fight_pack_open', 'ppp', slot, at, len(pack.data)) == 0, f'{name}: the pack does not open')
        read = lambda kind, address: ty[kind].from_buffer_copy(m.read(address, C.sizeof(ty[kind])))
        top = read('Pack', int.from_bytes(m.read(slot, m.ptr), 'little'))
        require((top.loadout_count, top.reserved, top.move_count) == (len(rows), armed, len(pack.chosen[0])), f'{name}: the root of the pack')
        pointers = lambda address, count: [int.from_bytes(m.read(address + k * m.ptr, m.ptr), 'little') for k in range(count)]
        # {record, locks, lock_count} at the beginning of both registry records (sf2/move_registration.h)
        records = [[struct.unpack(f'<2{"Q" if m.ptr == 8 else "I"}I', m.read(p, 2 * m.ptr + 4))[1:] for p in pointers(a, n)]
                   for a, n in ((top.registry, top.move_count), (top.triggers, top.trigger_count))]
        size = C.sizeof(ty['LockCtx'])
        for n, (label, row) in enumerate(rows):
            for which, (locks, chosen) in enumerate(zip(records, PK.select(maker.world, row))):
                got = []
                for number, (address, count) in zip(pack.chosen[which], locks):
                    require(m.call('sf2_move_locks_eval', 'pupp' + 'p', address, count, top.loadout + n * size, value, 0) == 0, f'{name}/{label}: Locks')
                    got += [number] if struct.unpack('<I', m.read(value, 4))[0] else []
                    checks += 1
                require(got == list(chosen), f'{name}/{label}: other {("Moves", "Triggers")[which]}')
            if n >= armed:
                paired = rows[n - armed][1]
                if label.startswith(('bare/child/', 'bare/opponent/PunchingBag')):
                    require(row == paired, f'{label}: bare twin differs from {rows[n - armed][0]}')
                else:
                    weapon = next(i for i in row[0] if i[0] == b'Weapon')
                    require(weapon[1] == b'Fists' and row[2] == paired[2], f'{label}: not the bare fighter of {n - armed}')
        print(name, len(rows), 'loadouts', top.move_count, 'Moves', len(pack.data), 'bytes', flush=True)
        if m.ptr == 4:
            final, final_turns, final_manifest = pack, turns, manifest
    lib.unlink()
    require(files['softfp'] == files['hardfp'], 'the file depends on the ABI')
    report = dict(status='pass', loadouts=len(rows), moves=len(final.chosen[0]), bytes=len(final.data), sha256=files['hardfp'], turns_sha256=sha256(final_turns),
                  locks_evaluated=checks, limitations=['The selection only; fights on packs of these loadouts are in verify-fight-weapons.py'])
    (ROOT / 'build/recovery' / args.report_name).write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
