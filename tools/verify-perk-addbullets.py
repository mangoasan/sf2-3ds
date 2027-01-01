#!/usr/bin/env python3
"""Real AddBullets kind-7 parser, 4a6fbbd8/4a496dd0/4a496e1c runtime, Fight listener and delivery."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import itertools
import json
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_addbullets_oracle import OriginalAddBullets

spec = importlib.util.spec_from_file_location('addbullets_magic', ROOT / 'tools/verify-perk-addmagiccharge.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
sethit_mod = v.v
dmod = v.dmod
m = v.m
c = v.c
e = v.e
s = v.s
U = v.U
Text = v.Text


class Portable(v.Portable):
    def __init__(self, hard):
        super().__init__(hard)
        self.native.sf2_perk_add_bullets_apply.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t, U, Text, U]

    def setup_bullets(self, actors, indicators, listeners):
        self.setup_magic(actors, indicators, listeners)

    def bullets_snapshot(self, arm=False):
        a = self.arm
        if arm:
            rows = [list(struct.unpack('<4I', a.uc.mem_read(self.magic_rows_arm + 16 * i, 16))) for i in range(len(self.magic_rows))]
            views = [list(struct.unpack('<3I', a.uc.mem_read(p, 12))) for p in self.magic_view_ptrs]
        else:
            rows = [[r.parent, r.charge_bits, r.magic_bullet, r.magic_spends] for r in self.magic_rows]
            views = [[ind.current_bits, ind.rate_bits, ind.target_bits] for ind in self.magic_views]
        return [rows, views]


def parser_nodes():
    for bt, val, fr, pl in itertools.product(
        (None, '', 'MagicBullet', 'RaidChargeBullet', 'magicbullet', 'MagicBullet ', 'Unknown'),
        (None, '', '0', '1', '-1', '?Variable[EffectStep]+1', '(1+2)'),
        (None, '', '2'),
        (None, 'Me', 'Enemy'),
    ):
        node = ET.Element('AddBullets', Name='AB', Namespace='NS')
        for k, v0 in (('BulletType', bt), ('Value', val), ('Frames', fr), ('Player', pl)):
            if v0 is not None:
                node.set(k, v0)
        yield node
    yield ET.Element('AddBullets', Type='MagicBullet', bulletType='MagicBullet', BULLETTYPE='MagicBullet', value='9', VALUE='8', Count='7', Amount='6')
    yield ET.Element('AddBullets', BulletType='MagicBullet', Value='1', Player='Both')


def parser_only_unsafe_nodes():
    for bt in ('MagicBullet', 'RaidChargeBullet'):
        for val in (None, '', ' ', 'abc', '0x10', '(1/)', '-2147483648'):
            node = ET.Element('AddBullets', Name='BadAB', Namespace='NS', Frames='1', BulletType=bt)
            if val is not None:
                node.set('Value', val)
            yield node


def conversion_cases(o, p, counts, digest):
    """Verify single 4a20e7dc eval, single 4a21765c atoi, conditional RPN fallback, and BulletType filter."""
    texts = [
        '0', '1', '-1', '+2', '3', '-5',
        '1.9', '-1.9', '0.75', '-0.75', '1e+06',
        '0+2', '0-2', '(-3)', '(1+2)', '0+50000', '0-50000',
        '0+3/2', '0-3/2', '2147483647', '999999999999', '-999999', '(-0)', '(0)',
        '?PlayerParameter[Me].MagicBullet+1',
        '?PlayerParameter[Enemy].MagicBullet-2',
        '?Variable[EffectStep]-1',
        '?UniformFloatRandom[]',
    ]
    for idx, text in enumerate(texts):
        for bt in ('MagicBullet', 'RaidChargeBullet'):
            node = ET.Element('AddBullets', BulletType=bt, Value=text, Player='Me' if idx % 2 == 0 else 'Enemy')
            blocks = [e.block(ET.tostring(node, encoding='unicode'))]
            want = o.build_fight(blocks)
            got = p.begin_fight(blocks, o.names)
            if want != got:
                raise RuntimeError(f'Conversion parser {bt}/{text!r}: {want}/{got}')
            actors, f = m.fields(idx % 8)
            f['actors'][0]['is_player'] = 1
            f['actors'][1]['is_player'] = 1
            o.setup_fight(blocks, actors, f, 'Earlier')
            p.setup_fight(blocks, actors, f, 'Earlier')
            init_actors = [[0xffffffff, c.bits(0.5), idx % 2, 3], [0xffffffff, c.bits(0.25), 1 - (idx % 2), 7]]
            inds = [[c.bits(15.0), c.bits(19.0), c.bits(37.0)], [c.bits(25.0), c.bits(29.0), c.bits(47.0)]]
            listeners = [(0, 0), (1, 1)]
            o.setup_bullets(init_actors, inds, listeners)
            p.setup_bullets(init_actors, inds, listeners)
            oh = o.trace_bullets()
            ph = p.trace_magic()
            orh = o.trace_program_runs()
            prh = p.trace_program_runs()
            conv = []

            def obs(uc, pc, sz, ctx):
                conv.append(pc)

            ch = [o.uc.hook_add(UC_HOOK_CODE, obs, begin=pc, end=pc) for pc in (0x4a20e7dc, 0x4a21765c, 0x4a210508, 0x4a496dd0, 0x4a496e1c)]
            try:
                expected = o.execute('apply', [0], idx % 2, 1 - (idx % 2))
                actual = p.execute('apply', [0], idx % 2, 1 - (idx % 2))
            finally:
                for h in oh + [orh] + ch:
                    o.uc.hook_del(h)
                for h in (ph, prh):
                    p.arm.uc.hook_del(h)
            expect_magic = int(bt == 'MagicBullet')
            if conv.count(0x4a20e7dc) != 1 or conv.count(0x4a21765c) != 1 or conv.count(0x4a496dd0) != expect_magic or conv.count(0x4a496e1c) != expect_magic:
                raise RuntimeError(f'AddBullets call counts wrong for {bt}/{text!r}: {conv}')
            after_atoi = conv[conv.index(0x4a21765c):]
            rpn_fallbacks = after_atoi.count(0x4a210508)
            if rpn_fallbacks not in (0, 1):
                raise RuntimeError(f'Unexpected RPN fallback count for {bt}/{text!r}: {after_atoi}')
            if any(w[0] == 'indicator' and w[2] == 'rate' for w in o.magic_writes):
                raise RuntimeError(f'AddBullets unexpectedly wrote rate: {o.magic_writes}')
            if o.event18_notifications:
                raise RuntimeError(f'AddBullets unexpectedly sent raid/event18: {o.event18_notifications}')
            osnap, oraid = o.bullets_snapshot()
            if oraid != o.raid_canaries:
                raise RuntimeError(f'AddBullets mutated raid fields: {oraid} != {o.raid_canaries}')
            if expected != actual or osnap != p.bullets_snapshot() or p.bullets_snapshot() != p.bullets_snapshot(True) or o.magic_writes != p.magic_writes or o.program_runs != p.program_runs or o.query_trace != p.query_trace:
                raise RuntimeError(f'Conversion {bt}/{text!r} mismatch:\n  orig={osnap}\n  nat ={p.bullets_snapshot()}\n  arm ={p.bullets_snapshot(True)}\n  ow={o.magic_writes}\n  pw={p.magic_writes}')
            counts['conversion_cases'] += 1
            counts['rpn_fallback_cases'] += int(rpn_fallbacks == 1)
            counts['conversion_writes'] += len(o.magic_writes)
            counts['notifications'] += len(o.magic_notifications)
            counts['wrong_magic_diagnostics'] += len(o.magic_diagnostics)
            digest.update(json.dumps(['conv', bt, text, osnap, o.magic_writes, o.magic_notifications, o.magic_diagnostics, rpn_fallbacks, actual]).encode())
            o.call(0x4a6f8e18, o.trigger)
            counts['destructors'] += 1


def direct_body_cases(o, p, counts, digest):
    """Exhaustive 4a496dd0 + 4a496e1c + 4a4076ac boundary matrix: spends wrap, diagnostics at both sites, signed clamp, parents, isPlayer, non-MagicBullet."""
    blocks = [e.block('<AddBullets BulletType="MagicBullet" Value="0"/>')]
    o.build_fight(blocks)
    p.begin_fight(blocks, o.names)

    bullets = [0, 1, 2, 5, 0x7fffffff, 0x80000000, 0xfffffffe, 0xffffffff]
    deltas = [0, 1, 0xffffffff, 2, 0xfffffffe, 0x7fffffff, 0x80000000]
    charges = [0x00000000, 0x80000000, c.bits(0.5), 0x3f7851ec, c.bits(0.985), 0x3f800000, c.bits(1.25), 0x7fc00000, 0xff800000]
    spends_vals = [0, 5, 0xffffffff]

    def run_direct(tag, init_actors, is_players, listeners, target, bullet_type, delta):
        actors, f = m.fields(0)
        f['actors'][0]['is_player'] = is_players[0]
        f['actors'][1]['is_player'] = is_players[1]
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        inds = [[c.bits(11.0 + i), c.bits(19.0 + i), c.bits(37.0 + i)] for i in range(3)]
        o.setup_bullets(init_actors, inds, listeners)
        p.setup_bullets(init_actors, inds, listeners)
        oh = o.trace_bullets()
        ph = p.trace_magic()
        bt_text, bt_w = p.text(bullet_type)
        try:
            if bullet_type == 'MagicBullet':
                t_addr = 0x10040000 + 0x1000 * target
                o.call(0x4a496dd0, t_addr, delta & 0xffffffff)
                o.call(0x4a496e1c, t_addr)
            st = p.native.sf2_perk_add_bullets_apply(C.byref(p.magic_ctx), C.byref(p.actor_rows), 2, target, bt_text, delta & 0xffffffff)
            ot = p.arm.call(p.arm.symbols['sf2_perk_add_bullets_apply'], p.magic_arm, p.actor_arm_ptr, 2, target, bt_w[0], bt_w[1], delta & 0xffffffff)
        finally:
            for h in oh:
                o.uc.hook_del(h)
            p.arm.uc.hook_del(ph)
        if st or ot:
            raise RuntimeError(f'Direct {tag} failed: {st}/{ot}')
        want, oraid = o.bullets_snapshot()
        got = p.bullets_snapshot()
        got_arm = p.bullets_snapshot(True)
        if oraid != o.raid_canaries or o.event18_notifications:
            raise RuntimeError(f'Direct {tag} mutated raid or sent event 18: {oraid} / {o.event18_notifications}')
        if want != got or got != got_arm or o.magic_writes != p.magic_writes:
            raise RuntimeError(f'Direct {tag} mismatch:\n  orig={want}\n  nat ={got}\n  arm ={got_arm}\n  ow={o.magic_writes}\n  pw={p.magic_writes}')
        if any(w[0] == 'indicator' and w[2] == 'rate' for w in o.magic_writes):
            raise RuntimeError(f'Direct {tag} wrote indicator rate: {o.magic_writes}')
        counts['direct_body_cases'] += 1
        counts['direct_writes'] += len(o.magic_writes)
        counts['notifications'] += len(o.magic_notifications)
        counts['wrong_magic_diagnostics'] += len(o.magic_diagnostics)
        counts['diag_4a496dd0'] += sum(1 for d in o.magic_diagnostics if d[1] == 0x4a496e08)
        counts['diag_4a496e1c'] += sum(1 for d in o.magic_diagnostics if d[1] == 0x4a496e7c)
        digest.update(json.dumps(['direct', tag, want, o.magic_writes, o.magic_notifications, o.magic_diagnostics]).encode())

    # 1. Full magic_bullet x delta x charge x spends boundary matrix
    for b_idx, mb in enumerate(bullets):
        for d_idx, delta in enumerate(deltas):
            ch = charges[(b_idx + d_idx) % len(charges)]
            sp = spends_vals[(b_idx * 3 + d_idx) % len(spends_vals)]
            run_direct(
                f'mb={mb:#x}/d={delta:#x}/ch={ch:#x}/sp={sp:#x}',
                [[0xffffffff, ch, mb, sp], [0xffffffff, c.bits(0.5), 0, 1]],
                [1, 0],
                [(0, 0), (0, 2)],
                0, 'MagicBullet', delta,
            )
    # 2. All charges with delta=-1 and delta=+1 on mb=0/1/0xffffffff (hits both diagnostic sites + 97..100 visual clamp + -0/NaN)
    for ch in charges:
        for mb, delta in ((0, 1), (1, 0xffffffff), (0, 0xffffffff), (1, 1), (0xffffffff, 1)):
            run_direct(
                f'ch={ch:#x}/mb={mb:#x}/d={delta:#x}',
                [[0xffffffff, ch, mb, 0xffffffff], [0xffffffff, 0, 0, 0]],
                [165, 255],
                [(0, 0), (1, 1)],
                0, 'MagicBullet', delta,
            )
    # 3. isPlayer raw bytes: 0, 1, 165, 255, 256 (low8==0 skips notify!)
    for isp in (0, 1, 165, 255, 256):
        for mb, delta in ((0, 1), (1, 0xffffffff), (1, 2)):
            run_direct(
                f'isp={isp}/mb={mb}/d={delta:#x}',
                [[0xffffffff, c.bits(0.985), mb, 2], [0xffffffff, c.bits(0.3), 0, 4]],
                [isp, 1 - (isp & 1)],
                [(0, 0), (0, 2), (1, 1)],
                0, 'MagicBullet', delta,
            )
    # 4. Parent chains: target=1 -> parent=0 and target=0 -> parent=1!
    for child, parent in ((1, 0), (0, 1)):
        for mb_c, delta, ch_p, mb_p, isp_p in (
            (0, 1, c.bits(0.5), 0, 1),
            (1, 0xffffffff, c.bits(0.985), 0, 1),
            (2, 3, c.bits(1.0), 0, 1),
            (0, 0xfffffffe, c.bits(1.0), 1, 1),
            (0, 1, c.bits(0.5), 0, 256),
            (1, 0xffffffff, c.bits(0.5), 0, 0),
        ):
            rows = [[0xffffffff, 0, 0, 0], [0xffffffff, 0, 0, 0]]
            rows[child] = [parent, c.bits(0.25), mb_c, 0xffffffff]
            rows[parent] = [0xffffffff, ch_p, mb_p, 7]
            isps = [0, 0]
            isps[child] = 1 - (isp_p & 1)
            isps[parent] = isp_p
            run_direct(
                f'parent_{child}->{parent}/mc={mb_c}/d={delta:#x}/cp={ch_p:#x}/mp={mb_p}/ip={isp_p}',
                rows, isps, [(0, 0), (1, 1), (parent, 2)], child, 'MagicBullet', delta,
            )
    # 5. Non-MagicBullet direct no-op checks (RaidChargeBullet, empty, case mismatch, trailing space, unknown)
    for bt in ('RaidChargeBullet', '', 'magicbullet', 'MagicBullet ', 'Unknown'):
        run_direct(
            f'noop_{bt!r}',
            [[0xffffffff, c.bits(0.985), 0, 5], [0xffffffff, c.bits(0.5), 1, 9]],
            [1, 1],
            [(0, 0), (1, 1)],
            0, bt, 0xffffffff,
        )
    o.call(0x4a6f8e18, o.trigger)
    counts['destructors'] += 1


def owner_target_source_cases(o, p, counts, digest):
    """Independent owner/incoming/source x Player=Me/Enemy/Both(Raid) x isPlayer x Fight=0/1; verify NO stats & NO PerkStart."""
    blocks = [
        e.block(
            '<AddBullets Player="Me" BulletType="MagicBullet" Value="?Variable[Step]+1" Frames="?Variable[Step]+1"/>'
            '<AddBullets Player="Enemy" BulletType="MagicBullet" Value="?Variable[Step]-2" Frames="?Variable[Step]+2"/>'
            '<AddBullets Player="Both" BulletType="RaidChargeBullet" Value="?UniformFloatRandom[]+1" Frames="1"/>'
        ),
    ]
    want = o.build_fight(blocks)
    got = p.begin_fight(blocks, o.names)
    if want != got:
        raise RuntimeError(f'Owner/target/source parser mismatch: {want}/{got}')
    for case in range(64):
        owner = case % 2
        incoming = (case // 2) % 2
        source = (case // 4) % 2
        raw_t = (0, 1, 165, 256)[(case // 8) % 4]
        fight = case // 32
        actors, f = m.fields(case % 8)
        f['actors'][0]['is_player'] = raw_t
        f['actors'][1]['is_player'] = 255 if not (raw_t & 255) else 0
        f['queries']['extras'][0]['variables'] = [('Step', c.bits(1.0))]
        f['queries']['extras'][1]['variables'] = [('Step', c.bits(0.0))]
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        o.put(0x4a902364, 0x10030000 if fight else 0)
        p.set_fight(fight)
        for parent in dict.fromkeys(o.parents):
            o.put(parent + 0xe8, 0x10040000 + owner * 0x1000)
        parents = C.cast(p.fight.parents, C.POINTER(U))
        pa = p.arm.read32(p.fight_arm + 64)
        for i in range(p.fight.parent_count):
            parents[2 * i + 1] = owner
            p.arm.uc.mem_write(pa + 8 * i + 4, struct.pack('<I', owner))
        o.setup_statistics([[101], [202]])
        p.setup_statistics([[101], [202]])
        init_actors = [[0xffffffff, c.bits(0.4), 0, 2], [0xffffffff, c.bits(0.6), 1, 4]]
        inds = [[c.bits(10.0), c.bits(20.0), c.bits(30.0)], [c.bits(15.0), c.bits(25.0), c.bits(35.0)]]
        o.setup_bullets(init_actors, inds, [(0, 0), (1, 1)])
        p.setup_bullets(init_actors, inds, [(0, 0), (1, 1)])
        oh = o.trace_bullets()
        ph = p.trace_magic()
        orh = o.trace_program_runs()
        prh = p.trace_program_runs()
        forbidden = []

        def obs_forbid(uc, pc, sz, ctx):
            forbidden.append(pc)

        fh = [o.uc.hook_add(UC_HOOK_CODE, obs_forbid, begin=pc, end=pc) for pc in (0x4a6fc970, 0x4a6fd408)]
        try:
            expected = o.execute('apply', [0, 1, 2], incoming, source)
            actual = p.execute('apply', [0, 1, 2], incoming, source)
        finally:
            for h in oh + [orh] + fh:
                o.uc.hook_del(h)
            for h in (ph, prh):
                p.arm.uc.hook_del(h)
        if forbidden:
            raise RuntimeError(f'AddBullets called forbidden stats/PerkStart: {forbidden}')
        osnap, oraid = o.bullets_snapshot()
        if oraid != o.raid_canaries or o.event18_notifications:
            raise RuntimeError(f'Owner case={case} mutated raid or sent event 18')
        if expected != actual or actual[0][4] != [[101], [202]] or osnap != p.bullets_snapshot() or p.bullets_snapshot() != p.bullets_snapshot(True) or o.magic_writes != p.magic_writes or o.program_runs != p.program_runs or o.query_trace != p.query_trace or o.read32(o.random_address()) != p.random.value:
            raise RuntimeError(f'Owner/target/source case={case} mismatch')
        counts['owner_cases'] += 1
        counts['owner_writes'] += len(o.magic_writes)
        counts['notifications'] += len(o.magic_notifications)
        counts['wrong_magic_diagnostics'] += len(o.magic_diagnostics)
        digest.update(json.dumps(['owner', case, actual, osnap, o.magic_writes, o.magic_notifications, o.magic_diagnostics, o.program_runs, p.random.value]).encode())
    o.call(0x4a6f8e18, o.trigger)
    counts['destructors'] += 1


def live_conditions_cases(o, p, counts, digest):
    """Live Bullets(MagicBullet & RaidChargeBullet) & MagicCharge Conditions + PlayerParameter during nested ModExpires."""
    blocks = [
        e.block(
            '<ModFlag Name="Anchor" Namespace="BulletNS" Frames="1"/>'
            '<AddBullets BulletType="MagicBullet" Value="1"/>'
            '<AddBullets BulletType="RaidChargeBullet" Value="5"/>'
            '<ClearMods Name="Anchor"/>'
            '<AddBullets BulletType="MagicBullet" Value="-1"/>'
            '<ClearMods Name="Anchor"/>',
            owner=0, identity=1, mask=0,
        ),
        e.block(
            '<SetVariable Name="GotMagic" Value="?PlayerParameter[Me].MagicBullet"/>'
            '<SetVariable Name="GotCharge" Value="?PlayerParameter[Me].MagicCharge"/>',
            events='<ModExpires Name="Anchor"/>',
            conditions='<Bullets Player="Me" Type="MagicBullet" Min="1" Max="1"/><Bullets Player="Me" Type="RaidChargeBullet" Min="7" Max="7"/>',
            owner=0, identity=1, mask=(1 << 11),
        ),
        e.block(
            '<SetVariable Name="SpentMagic" Value="?PlayerParameter[Me].MagicBullet"/>'
            '<SetVariable Name="SpentCharge" Value="?PlayerParameter[Me].MagicCharge"/>',
            events='<ModExpires Name="Anchor"/>',
            conditions='<Bullets Player="Me" Type="MagicBullet" Min="0" Max="0"/><MagicCharge Player="Me" Min="0.1" Max="0.9"/>',
            owner=0, identity=1, mask=(1 << 11),
        ),
    ]
    want = o.build_fight(blocks)
    got = p.begin_fight(blocks, o.names)
    for row in want:
        row.pop('clear_name', None)
        row.pop('clear_namespace', None)
    if want != got:
        raise RuntimeError(f'Live conditions parser mismatch: {want}/{got}')
    for case in range(8):
        actors, f = m.fields(case)
        f['actors'][0]['is_player'] = 1 if case % 2 == 0 else 0
        f['actors'][1]['is_player'] = 1
        f['actors'][0]['raid_bullet'] = 7
        f['actors'][1]['raid_bullet'] = 8
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        init_charge = c.bits(0.2 + 0.15 * (case % 4))
        init_actors = [[0xffffffff, init_charge, 0, 0], [0xffffffff, c.bits(0.5), 0, 0]]
        inds = [[c.bits(10.0), c.bits(20.0), c.bits(30.0)], [c.bits(15.0), c.bits(25.0), c.bits(35.0)]]
        o.setup_bullets(init_actors, inds, [(0, 0), (1, 1)], raid_canaries=[(7, 13), (8, 14)])
        p.setup_bullets(init_actors, inds, [(0, 0), (1, 1)])
        # Phase 1: Anchor + MagicBullet(+1) + RaidChargeBullet(+5, no-op!) -> ClearMods Anchor -> Trigger 1 passes (MagicBullet==1 & Raid==7), Trigger 2 fails!
        # Phase 2: Anchor + MagicBullet(-1) -> ClearMods Anchor -> Trigger 1 fails, Trigger 2 passes (MagicBullet==0 & Charge in [0.1,0.9])!
        for step, indices in enumerate(([0, 1, 2, 3], [0, 4, 5])):
            oh = o.trace_bullets()
            ph = p.trace_magic()
            cond_calls = []

            def obs_cond(uc, pc, sz, ctx):
                cond_calls.append(pc)

            ch = [o.uc.hook_add(UC_HOOK_CODE, obs_cond, begin=pc, end=pc) for pc in (0x4a6ea52c, 0x4a6ea680)]
            try:
                expected = o.execute('apply', indices, 0, 1)
                actual = p.execute('apply', indices, 0, 1)
            finally:
                for h in oh + ch:
                    o.uc.hook_del(h)
                p.arm.uc.hook_del(ph)
            osnap, oraid = o.bullets_snapshot()
            if oraid != o.raid_canaries or expected != actual or osnap != p.bullets_snapshot() or p.bullets_snapshot() != p.bullets_snapshot(True) or o.magic_writes != p.magic_writes or o.query_trace != p.query_trace or o.delivery_trace != p.delivery_trace:
                raise RuntimeError(f'Live conditions case={case} step={step}: {expected}/{actual}')
            counts['live_condition_phases'] += 1
            counts['live_charge_condition_calls'] += cond_calls.count(0x4a6ea52c)
            counts['live_bullet_condition_calls'] += cond_calls.count(0x4a6ea680)
            counts['notifications'] += len(o.magic_notifications)
            digest.update(json.dumps(['live_cond', case, step, actual, osnap, o.magic_writes, o.delivery_trace]).encode())
        counts['live_condition_cases'] += 1
    for trigger in o.triggers:
        o.call(0x4a6f8e18, trigger)
        counts['destructors'] += 1


def explicit_removal_cases(o, p, counts, digest):
    """Explicit 700c34 sweep of a forced indexed AddBullets record: reevaluates Frames, NO bullet/spends/charge undo, NO notification, NO ModExpires."""
    for bt in ('MagicBullet', 'RaidChargeBullet'):
        for frames in (None, '', '2', '?Variable[EffectStep]+?UniformFloatRandom[]+1'):
            node = ET.Element('AddBullets', Name='ForcedAB', Namespace='NS', BulletType=bt, Value='1')
            if frames is not None:
                node.set('Frames', frames)
            blocks = [e.block(ET.tostring(node, encoding='unicode'))]
            want = o.build_fight(blocks)
            got = p.begin_fight(blocks, o.names)
            if want != got:
                raise RuntimeError('Explicit removal parser mismatch')
            for j in range(2):
                actors, f = m.fields(j)
                fight = j % 2
                o.setup_fight(blocks, actors, f, 'Earlier')
                p.setup_fight(blocks, actors, f, 'Earlier')
                o.put(0x4a902364, 0x10030000 if fight else 0)
                p.set_fight(fight)
                init_actors = [[0xffffffff, c.bits(0.75), 1, 3], [0xffffffff, c.bits(0.25), 0, 4]]
                inds = [[c.bits(10.0), c.bits(20.0), c.bits(30.0)], [c.bits(15.0), c.bits(25.0), c.bits(35.0)]]
                o.setup_bullets(init_actors, inds, [(0, 0), (1, 1)])
                p.setup_bullets(init_actors, inds, [(0, 0), (1, 1)])
                rec_o = o.call(0x4a78f3e8, 56)
                o.uc.mem_write(rec_o, bytes(56))
                o.uc.mem_write(rec_o, b'\x01')
                o.put(rec_o + 4, 0x10040000 + (j % 2) * 0x1000)
                o.put(rec_o + 8, 0x10040000)
                o.put(rec_o + 12, o.actions[0])
                o.put(rec_o + 16, 0x3f800000)
                o.put(rec_o + 20, 99)
                vec = o.call(0x4a78f3e8, 16)
                o.put(vec, rec_o)
                for off, val in ((16, vec), (20, vec + 4), (24, vec + 16)):
                    o.put(o.state + off, val)
                nv = o.call(0x4a78f3e8, 16)
                o.put(nv, o.actions[0] + 0x1c)
                for off, val in ((28, nv), (32, nv + 4), (36, nv + 16)):
                    o.put(o.state + off, val)
                rec_n = p.hold(m.Record(C.addressof(p.data[0]), 1, j % 2, 0, 0x3f800000, 99))
                rec_a = p.words([p.data_arm[0], 1, j % 2, 0, 0x3f800000, 99])
                C.cast(p.state.records, C.POINTER(C.c_void_p))[0] = C.addressof(rec_n)
                p.state.count = 1
                p.arm.uc.mem_write(p.arm.read32(p.state_arm), struct.pack('<I', rec_a))
                p.arm.uc.mem_write(p.state_arm + 4, struct.pack('<I', 1))
                oh = o.trace_bullets()
                ph = p.trace_magic()
                try:
                    expected = o.execute('sweep')
                    actual = p.execute('sweep')
                finally:
                    for h in oh:
                        o.uc.hook_del(h)
                    p.arm.uc.hook_del(ph)
                if expected != actual or o.magic_writes or p.magic_writes or o.magic_notifications or o.event18_notifications or o.delivery_trace:
                    raise RuntimeError(f'Explicit removal {bt}/{frames}/{j}: unexpected mutation/notification/delivery')
                if o.read32(rec_o + 20) != rec_n.frames or rec_n.frames != p.arm.read32(rec_a + 20):
                    raise RuntimeError('Explicit removal Frames reevaluation differs')
                counts['explicit_removal_cases'] += 1
                digest.update(json.dumps(['removal', bt, frames, j, actual, rec_n.frames, o.query_trace]).encode())
            o.call(0x4a6f8e18, o.trigger)
            counts['destructors'] += 1


def directed_nodes():
    rows = [
        dict(BulletType='MagicBullet', Value='1'),
        dict(BulletType='MagicBullet', Value='-1'),
        dict(BulletType='MagicBullet', Value='0'),
        dict(BulletType='MagicBullet', Value='2'),
        dict(BulletType='MagicBullet', Value='-2'),
        dict(BulletType='MagicBullet', Value='1', Player='Enemy'),
        dict(BulletType='MagicBullet', Value='-1', Player='Enemy'),
        dict(BulletType='MagicBullet', Value='0+1'),
        dict(BulletType='MagicBullet', Value='(0-1)'),
        dict(BulletType='MagicBullet', Value='1.9'),
        dict(BulletType='MagicBullet', Value='?PlayerParameter[Me].MagicBullet+1'),
        dict(BulletType='MagicBullet', Value='?Variable[EffectStep]-2', Frames='?Variable[EffectStep]+1', Name='ABName', Namespace='NS'),
        dict(BulletType='MagicBullet', Value='?UniformFloatRandom[]+1', Frames='2', Player='Enemy'),
        dict(BulletType='RaidChargeBullet', Value='1'),
        dict(BulletType='RaidChargeBullet', Value='-1', Player='Both'),
        dict(BulletType='RaidChargeBullet', Value='?UniformFloatRandom[]+2', Frames='?Variable[EffectStep]+1'),
        dict(BulletType='', Value='1', Player='Both'),
        dict(BulletType='magicbullet', Value='1'),
        dict(BulletType='Unknown', Value='-1'),
    ]
    return [ET.Element('AddBullets', row) for row in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()
    o = OriginalAddBullets()
    p = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        parser_cases=0, parser_only_unsafe_cases=0,
        conversion_cases=0, rpn_fallback_cases=0, conversion_writes=0,
        direct_body_cases=0, direct_writes=0, wrong_magic_diagnostics=0, diag_4a496dd0=0, diag_4a496e1c=0,
        owner_cases=0, owner_writes=0,
        live_condition_cases=0, live_condition_phases=0, live_charge_condition_calls=0, live_bullet_condition_calls=0,
        explicit_removal_cases=0,
        source_action_records=0, directed_cases=0, cases=0, phases=0,
        ordered_writes=0, notifications=0, body_calls=0, primary_body_calls=0, source_body_calls=0,
        start_calls=0, setmodframes_calls=0, query_boundaries=0, program_runs=0,
        deliveries=0, nested_phases=0, peak_delivery_depth=0, no_fight_phases=0, destructors=0,
    )
    paths = [
        INPUT / 'ShadowFight2.elf',
        INPUT / 'unpacked/files/assets/perks.xml',
        INPUT / 'unpacked/files/assets/internalSettings.xml',
        INPUT / 'unpacked/files/assets/animations/moves.xml',
    ]
    hashes = {x: sha256(x.read_bytes()) for x in paths}

    # 1. Parser suite + parser-only unsafe Value RPN cases.
    for node in parser_nodes():
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got or 0x100 not in o.allocations:
            raise RuntimeError(f'AddBullets parser {ET.tostring(node)}: {want}/{got}')
        counts['parser_cases'] += 1
        digest.update(json.dumps(['parser', ET.tostring(node, encoding='unicode'), want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1
    for node in parser_only_unsafe_nodes():
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got or 0x100 not in o.allocations:
            raise RuntimeError(f'AddBullets parser-only unsafe {ET.tostring(node)}: {want}/{got}')
        counts['parser_only_unsafe_cases'] += 1
        digest.update(json.dumps(['parser-only-unsafe', ET.tostring(node, encoding='unicode'), want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    # 2. Dedicated suites: conversion, exhaustive direct body, owner/target/source, live Conditions, explicit removal.
    conversion_cases(o, p, counts, digest)
    direct_body_cases(o, p, counts, digest)
    owner_target_source_cases(o, p, counts, digest)
    live_conditions_cases(o, p, counts, digest)
    explicit_removal_cases(o, p, counts, digest)

    # 3. Fresh oracle instance for real cache/Set loader (confirms 0 source Perk AddBullets records).
    o = OriginalAddBullets()
    corpus = []
    if not args.smoke:
        o.prepare(paths[1].read_bytes())
        o.load_cache()
        corpus = [n for ts in o.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/AddBullets')]
        if len(corpus) != 0:
            raise RuntimeError(f'Source AddBullets record count changed: {len(corpus)}')
    directed = directed_nodes()
    counts['source_action_records'] = len(corpus)
    counts['directed_cases'] = len(directed)
    print('Source AddBullets records:', len(corpus), flush=True)

    # 4. Composed suite across all 14 supported Action kinds (sharing real 4a4076ac Fight listener with SetCooldown & AddMagicCharge).
    for index, node in enumerate(corpus + directed):
        primary = e.block(
            ET.tostring(node, encoding='unicode')
            + '<SetCooldown Button="Punch" Frames="?Variable[EffectStep]+1" Player="Enemy"/>'
            + '<ModVariable Name="EffectStep" Value="3" Frames="1"/>'
            + '<ModAttributes Name="A" DamageFactor="?Variable[EffectStep]+1" Frames="1" Namespace="NS"/>'
            + '<ModFlag Name="NestedAnchor" Namespace="Nested"/>'
            + '<ClearMods Name="A"/>'
            + '<SetHit Critical="1" Block="0" Damage="?Root[?Hit[].Damage+2]" Frames="?Variable[EffectStep]+1"/>'
            + '<DisableInterval Player="Enemy" IntervalName="Alpha"/>'
            + '<ChangeImpulse Player="Enemy" MultiplierX="2" MultiplierY="nan" MultiplierZ="-0"/>'
            + '<ChangeHitEffectScale Player="Enemy" Scale="-2.5"/>'
            + '<ChangeAdditionalDamageValue Name="Damage" Player="Enemy" Value="-0" Frames="1"/>'
            + '<SetModFrames Name="Damage" Frames="?Variable[EffectStep]+1"/>'
            + '<SetVariable Name="SeenBullet" Value="?PlayerParameter[Me].MagicBullet"/>'
            + '<AddMagicCharge Player="Enemy" Value="0.35" Frames="?Variable[EffectStep]+1"/>'
            + '<AddBullets Player="Enemy" BulletType="MagicBullet" Value="-1" Frames="?Variable[EffectStep]+1"/>'
        )
        response = e.block(
            '<AddBullets BulletType="MagicBullet" Value="1"/>'
            + '<SetVariable Name="SeenAfterResp" Value="?PlayerParameter[Me].MagicBullet"/>'
            + '<ClearMods Name="NestedAnchor"/>',
            '<ModExpires Name="A"/>',
            '<Bullets Player="Me" Type="MagicBullet" Min="-5" Max="5"/>',
        )
        inner = e.block(
            '<AddBullets BulletType="MagicBullet" Value="-1" Player="Enemy"/>'
            + '<AddBullets BulletType="RaidChargeBullet" Value="3" Player="Both"/>'
            + '<SetCooldown Button="Ranged" Frames="2"/>',
            '<ModExpires Name="NestedAnchor" Namespace="Nested"/>',
            '<MagicCharge Player="Enemy" Min="-1" Max="2"/>',
        )
        remote = e.block('<ModFlag Name="Remote" Namespace="NS" Frames="1"/>', owner=1, identity=2, mask=0)
        blocks = [primary, response, inner, remote]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'AddBullets composed payload {index}: {want}/{got}')
        primary_calls = 0
        for j in range(4 if args.smoke else 8):
            actors, f = m.fields(j)
            for actor, extra in enumerate(f['queries']['extras']):
                extra['attributes'] = [(key, 13 + actor) for key in o.names]
            f['starts'] = [['OwnerPerk', 7]]
            f['account'] = [['OwnerPerk', 9]]
            hit_actor = (j // 2) % 2
            f['queries']['context']['hit']['present'] = 1
            f['queries']['context']['hit']['player'] = hit_actor
            f['queries']['context']['hit']['enemy'] = 1 - hit_actor
            f['queries']['context']['hit']['block_attribute'] = 13 + hit_actor
            f['queries']['context']['hit']['critical_attribute'] = 13 + (1 - hit_actor)
            o.setup_fight(blocks, actors, f, 'Earlier')
            p.setup_fight(blocks, actors, f, 'Earlier')
            fight = 1
            o.setup_usage(f, 1, 1, 123, fight)
            p.setup_usage(f, 1, 1, 123, fight)
            p.set_fight(fight)
            rows, views, listeners = dmod.v.v.v.v.state_fields(j)
            o.setup_cooldown(rows, views, listeners)
            p.setup_cooldown(rows, views, listeners, [name for name, val in o.button_map() if val == 0])
            init_actors = [
                [0xffffffff, c.bits(0.15 * (j % 4)), j % 2, 2 + j],
                [0xffffffff, c.bits(0.4 + 0.1 * (j % 3)), (j // 4) % 2, 5 + j],
            ]
            magic_inds = [[c.bits(12.0 + k), c.bits(22.0 + k), c.bits(32.0 + k)] for k in range(len(views))]
            o.setup_bullets(init_actors, magic_inds, listeners, reuse_cooldown=True)
            p.setup_bullets(init_actors, magic_inds, listeners)
            o.setup_damage([0x7fc12345, 0x80000000])
            p.setup_damage([0x7fc12345, 0x80000000])
            o.setup_scale([0x80000000, 0x7fc12345])
            p.setup_scale([0x80000000, 0x7fc12345])
            impulse = [[c.bits(j + 0.125), 0x7fc12345, 0x80000000], [0xff800000, c.bits(-j - 0.75), 0xffffffff]]
            o.setup_impulse(impulse)
            p.setup_impulse(impulse)
            items = [('Alpha', 'Attack'), ('Beta', 'Block'), ('Alpha', 'Attack')]
            p.setup_intervals(o.setup_intervals([dmod.interval_block(items), dmod.interval_block(list(reversed(items)))]))
            init_hits = [
                [c.bits(2.5 + j), c.bits(3.0 + j), j % 2, (j // 2) % 2, 0xa5, 0x5a],
                [c.bits(5.25 + j), c.bits(6.0 + j), 1 - (j % 2), 1 - ((j // 2) % 2), 0x00, 0xff],
            ]
            o.setup_hits(init_hits, hit_actor, f['queries']['context']['hit'])
            p.setup_hits(init_hits, hit_actor, f['queries']['context']['hit'])

            def check(op, indices=(), state_index=0):
                nonlocal primary_calls
                old = o.state
                o.state = o.states[state_index]
                p.state = p.perk_states[state_index].active
                p.state_arm = p.ps_arm[state_index] + 12
                oh = o.trace_bullets()
                ph = p.trace_magic()
                orh = o.trace_program_runs()
                prh = p.trace_program_runs()
                calls = []
                peak = [0]

                def observe(uc, pc, size, context):
                    nonlocal primary_calls
                    calls.append(pc)
                    if pc == 0x4a6fbbd8 and o.read32(uc.reg_read(UC_ARM_REG_R1) + 12) == o.actions[0]:
                        primary_calls += 1

                ch = [o.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc) for pc in (0x4a6fbbd8, 0x4a6fd408, 0x4a6fefe4)]

                def depth(uc, access, address, size, value, context):
                    peak[0] = max(peak[0], value)

                dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
                before = [o.damage_snapshot(), o.scale_snapshot(), o.impulse_snapshot(), o.cooldown_snapshot(), o.interval_snapshot(), o.hit_snapshot()]
                try:
                    expected = o.execute(op, indices, j % 2, (j // 2) % 2)
                    actual = p.execute(op, indices, j % 2, (j // 2) % 2)
                except Exception as error:
                    raise RuntimeError(f'AddBullets case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh + [orh] + ch:
                        o.uc.hook_del(h)
                    for h in (ph, prh, dh):
                        p.arm.uc.hook_del(h)
                random = o.read32(o.random_address())
                usage = o.usage_snapshot()
                osnap, oraid = o.bullets_snapshot()
                if oraid != o.raid_canaries or o.event18_notifications:
                    raise RuntimeError(f'Composed {index}/{j}/{op} mutated raid or sent event 18: {oraid} / {o.event18_notifications}')
                if expected != actual or osnap != p.bullets_snapshot() or p.bullets_snapshot() != p.bullets_snapshot(True) or o.magic_writes != p.magic_writes or o.program_runs != p.program_runs or o.query_trace != p.query_trace or o.delivery_trace != p.delivery_trace or random != p.random.value or usage != p.usage_snapshot(False) or usage != p.usage_snapshot(True):
                    raise RuntimeError(f'AddBullets state {index}/{j}/{op}: bullets {osnap}/{p.bullets_snapshot()}; writes {o.magic_writes}/{p.magic_writes}; runs {o.program_runs}/{p.program_runs}; queries {o.query_trace}/{p.query_trace}')
                after = [o.damage_snapshot(), o.scale_snapshot(), o.impulse_snapshot(), o.cooldown_snapshot(), o.interval_snapshot(), o.hit_snapshot()]
                for fn in ('damage_snapshot', 'scale_snapshot', 'impulse_snapshot', 'cooldown_snapshot', 'interval_snapshot', 'hit_snapshot'):
                    if getattr(o, fn)() != getattr(p, fn)() or getattr(p, fn)() != getattr(p, fn)(True):
                        raise RuntimeError('Composed model differs: ' + fn)
                if indices == [0] and (before != after or o.delivery_trace or 0x4a6fd408 in calls or o.read32(o.state + 16) != o.read32(o.state + 20)):
                    raise RuntimeError('Standalone AddBullets retained/changed unrelated fields')
                if calls.count(0x4a6fd408) != calls.count(0x4a6fefe4):
                    raise RuntimeError('PerkStart called outside SetModFrames control')
                counts['setmodframes_calls'] += calls.count(0x4a6fefe4)
                counts['phases'] += 1
                counts['query_boundaries'] += len(o.query_trace)
                counts['program_runs'] += len(o.program_runs)
                counts['body_calls'] += calls.count(0x4a6fbbd8)
                counts['start_calls'] += calls.count(0x4a6fd408)
                counts['ordered_writes'] += len(o.magic_writes)
                counts['notifications'] += len(o.magic_notifications)
                counts['wrong_magic_diagnostics'] += len(o.magic_diagnostics)
                counts['deliveries'] += len(o.delivery_trace)
                counts['nested_phases'] += int(peak[0] > 1)
                counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                counts['no_fight_phases'] += int(not p.runtime.fight_present)
                digest.update(json.dumps([index, j, op, state_index, actual, osnap, o.magic_writes, o.magic_notifications, o.magic_diagnostics, random, usage, o.query_trace, o.program_runs, o.delivery_trace, after]).encode())
                o.state = old

            check('apply', [0])
            check('apply', [21], 1)
            check('apply', [0, 1, 2, 3, 4, 12, 13, 14, 6, 7, 8, 9, 10])
            check('apply', [11])
            check('tick')
            check('apply', [5])
            check('tick')
            o.update_variable('EffectStep', c.bits(2))
            p.variable('EffectStep', c.bits(2))
            check('apply', [0, 0, 1])
            check('apply', [3, 4, 5])
            check('tick')
            o.put(0x4a902364, 0)
            p.set_fight(0)
            check('apply', [0, 1])
            check('apply', [3, 5])
            check('tick')

        expected_primary = 20 if args.smoke else 40
        if primary_calls != expected_primary:
            raise RuntimeError(f'Primary AddBullets calls: {primary_calls} != {expected_primary}')
        counts['primary_body_calls'] += primary_calls
        if index < len(corpus):
            counts['source_body_calls'] += primary_calls
        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 5 == 0:
            print(f'AddBullets composed {index + 1}/{len(corpus) + len(directed)}', flush=True)

    if not counts['nested_phases'] or not counts['diag_4a496dd0'] or not counts['diag_4a496e1c'] or not counts['rpn_fallback_cases'] or counts['start_calls'] != counts['setmodframes_calls']:
        raise RuntimeError(f'Missing nested delivery / diagnostics / RPN fallback / unexpected PerkStart: {counts}')
    if args.smoke:
        print('PASS AddBullets smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-addbullets-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_addbullets.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-addbullets.py',
        'tools/sf2_addbullets_oracle.py',
        'engine/tests/test_perk_addbullets.c',
        'engine/Makefile',
        'tools/check-engine.py',
        'tools/audit-engine-checkpoint.py',
    }
    files.update(str(Path(x).relative_to(ROOT)) for x in p.modules)
    files.update(str(x.relative_to(ROOT)) for x in (ROOT / 'engine/include/sf2').glob('*.h'))
    files.update(
        Path(mod.__file__).relative_to(ROOT).as_posix()
        for mod in list(sys.modules.values())
        if getattr(mod, '__file__', None) and Path(mod.__file__).parent == ROOT / 'tools'
    )
    for path, h in hashes.items():
        if sha256(path.read_bytes()) != h:
            raise RuntimeError('Original resource changed')
    report = dict(
        status='passed',
        **counts,
        result_sha256=digest.hexdigest(),
        arm_float_abi='hardfp' if args.hard_float else 'softfp',
        armv6k_elf_sha256=sha256(p.arm_path.read_bytes()),
        native_sanitizers='ASan + UBSan passed',
        source_hashes={x.relative_to(ROOT).as_posix(): h for x, h in hashes.items()},
        implementation_sha256={x: sha256((ROOT / x).read_bytes()) for x in sorted(files)},
        original_execution=[
            'real Perk factory 6e49d8, 0x100 allocation, 4a8edd38 vtable, destructors 4a6e44b4/4a6e47e0, parser 6e8ab8, exact BulletType (+0xf4), unconditional embedded Value interpreter (+0x44) and optional base Frames (+0x18)',
            'real 6fbbd8 body: single 4a20e7dc eval and 4a21765c atoi with conditional RPN fallback BEFORE BulletType check; exact BulletType=="MagicBullet" runs 4a496dd0 (target+0x684 magic_spends on negative delta, target+0x6f0 wrap add, Wrong magic count diagnostic at 4a496e08) and 4a496e1c (parent-root normalize, signed >1 clamp, diagnostic at 4a496e7c); all other BulletType values (including RaidChargeBullet/empty/unknown) are no-ops tolerating NULL target with zero raid mutations and zero event-18 notifications',
            'real notification 12 {16, frac_or_1, -1, -1} gated by root ModelInfo+0x8d (isPlayer & 255), real Fight listener 4a4076ac->4a419bb4->4a418080->4a1643c8 with 97..100 visual clamp, live Bullets(MagicBullet/RaidChargeBullet) & MagicCharge Conditions, live MagicBullet/MagicCharge queries, nested ModExpires and Trigger destructors 4a6f8e18/4a6e44b4/4a6e47e0',
        ],
        fixtures=[
            'indexed Fight registrations and current actor/model/indicator/Hit/Magic fields; no full constructors',
            'Magic indicator +0x134 shares the exact real 4a4076ac event-12 Fight listener object with SetCooldown and AddMagicCharge in composed runs; raid fields (+0x6f4/+0x688) initialized with canaries to prove Perk AddBullets never modifies them',
            'stable capacity 128 active/name vectors and monotonic record pool; real cache/Set loader confirms 0 source AddBullets Perk Actions (directed compositions only, not Moves/Actions 0x4a4582ac)',
        ],
        limitations=[
            '7 other Action kinds, rating, full runtime destructors, constructors, forced caller and other observers remain',
            'unsafe non-numeric zero-fallback RPN Value texts (including absent/empty/0x10) are parser-only and refused in C with SF2_ANIM_FORMAT (even for non-MagicBullet BulletType, matching 4a6fbbd8 eval-before-filter order); later MagicCharged event/spell activation remains',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-addbullets' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS AddBullets', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
