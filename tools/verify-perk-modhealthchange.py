#!/usr/bin/env python3
"""Real ModHealthChange kind-12 parser (4a6e7420), retained apply, 4a7010d8 tick -> 4a40ab44 -> 4a6d541c/4a6d54b8, stale-tail/Frames<=0/ClearMods/SetModFrames/ModExpires lifecycle."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_modhealthchange_oracle import OriginalModHealthChange

spec = importlib.util.spec_from_file_location('mhc_lifesteal', ROOT / 'tools/verify-perk-lifesteal.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
prov_mod = v.v
scale_mod = v.scale_mod
m = v.m
c = v.c
e = v.e
s = v.s
U = v.U
Text = v.Text


def parser_nodes():
    for node in scale_mod.parser_nodes():
        text = node.get('Scale')
        yield ET.Element('ModHealthChange', **({} if text is None else {'PerFrameValue': text}))
    yield ET.Element('ModHealthChange', perframevalue='6', Value='7', DamagePart='8', Scale='9', Health='10')
    yield ET.Element('ModHealthChange', PerFrameValue='', perframevalue='6', Value='7')
    yield ET.Element('ModHealthChange', PerFrameValue='-2.5', Name='Bleed', Namespace='NS', Frames='3', Player='Enemy')
    yield ET.Element('ModHealthChange', PerFrameValue='0.5', Name='', Namespace='', Frames='', Player='Both')
    yield ET.Element('ModHealthChange', PerFrameValue='0x1.8p2', Frames='?Variable[EffectStep]+1', Player='Me')
    yield ET.Element('ModHealthChange', PerFrameValue='nan(123456789abcde)', Player='Me')
    yield ET.Element('ModHealthChange', PerFrameValue='-nan', Player='Enemy')
    yield ET.Element('ModHealthChange', PerFrameValue='inf', Player='Me')


def parser_suite(o, p, counts, digest):
    for raw_xml in (
        '<ModHealthChange perframevalue="9.0" PerFrameValue="-1.25" Value="5.0" Name="CaseCheck"/>',
        '<ModHealthChange Value="5.0" DamagePart="0.5" Scale="2.0" Name="ForeignOnly"/>',
    ):
        blocks = [e.block(raw_xml)]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'ModHealthChange raw parser {raw_xml}: {want}/{got}')
        if 0x48 not in o.allocations:
            raise RuntimeError('Real ModHealthChange 0x48 allocation missing')
        counts['parser_cases'] += 1
        counts['parser_float_getters'] += o.health_change_parser_getters
        digest.update(json.dumps(['parser_raw', raw_xml, want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    for node in parser_nodes():
        xml_str = ET.tostring(node, encoding='unicode')
        blocks = [e.block(xml_str)]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'ModHealthChange parser {xml_str}: {want}/{got}')
        if 0x48 not in o.allocations:
            raise RuntimeError('Real ModHealthChange 0x48 allocation missing')
        counts['parser_cases'] += 1
        counts['parser_float_getters'] += o.health_change_parser_getters
        digest.update(json.dumps(['parser', xml_str, want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1


def lifecycle_cases(o, p, counts, digest):
    """Targeted ModHealthChange ARM invariants:
    - Apply registers retained record WITHOUT changing HP (tolerates Player=Both during apply)
    - Tick calls 4a40ab44 BEFORE checking Frames > 0 or expiration:
      * Frames absent/empty/0/-1 (permanent HoT/DoT) still ticks every frame!
      * Final expiring tick applies HP BEFORE 4a700c34 -> ModExpires sees updated HP!
      * Manually expired=1 record still ticks HP on tick before expiring, whereas ClearMods+sweep does NOT tick HP!
      * Stale tail in 4a7010d8 double-ticks a trailing ModHealthChange when an earlier record expires in the same tick!
    - Fight=0 skips 4a40ab44 (keeps Namespace ref), fight_type=0 (Dojo) skips HP/is_dead write while still expiring
    - IEEE-754 boundaries: clamp 0..max_hp, -0 preserved + is_dead=1, max_hp<0, NaN stays alive (preserves is_dead), ±Inf, subnormal
    - SetModFrames extends ModHealthChange and resets elapsed=+0
    - ModExpires -> reapply ModHealthChange cycle
    """
    scenarios = [
        # 0: Multi-tick HoT + final tick BEFORE ModExpires (<Health Min="69" Max="71"> passes!) + ?PlayerParameter[Me].Health
        (
            'hot_expire_sees_final_tick',
            [
                prov_mod.named_block('A', '<ModHealthChange Name="Regen" Namespace="NS" Player="Me" PerFrameValue="10" Frames="1"/>', '', '', 0, 1, 1, 0),
                prov_mod.named_block('B', '<SetVariable Name="ExpHP" Value="?PlayerParameter[Me].Health"/><ModFlag Name="Saw70" Frames="2"/>', '<ModExpires Name="Regen" Namespace="NS"/>', '<Health Player="Me" Min="69" Max="71"/>', 0, 1, 1, 1 << 11),
            ],
            1, 1,
            [[c.bits(50.0), c.bits(100.0), 165, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]],
            [('apply', [0]), ('tick', ()), ('tick', ()), ('tick', ())],
        ),
        # 1: Same scenario with fight_type=0 (Dojo): NO HP change, NO is_dead write, ModExpires still fires (Health cond fails!)
        (
            'dojo_fight_type_zero_noop_still_expires',
            [
                prov_mod.named_block('A', '<ModHealthChange Name="Regen" Namespace="NS" Player="Me" PerFrameValue="-99" Frames="1"/>', '', '', 0, 1, 1, 0),
                prov_mod.named_block('B', '<ModFlag Name="ExpiredInDojo" Frames="2"/>', '<ModExpires Name="Regen" Namespace="NS"/>', '<Health Player="Me" Min="49" Max="51"/>', 0, 1, 1, 1 << 11),
            ],
            1, 0,
            [[c.bits(50.0), c.bits(100.0), 165, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]],
            [('apply', [0]), ('tick', ()), ('tick', ())],
        ),
        # 2: Fight=0: retained apply & tick skip 4a40ab44 completely, Namespace reference stays after local removal
        (
            'no_fight_tick_noop',
            [
                prov_mod.named_block('A', '<ModHealthChange Name="NoFightDot" Namespace="NS" Player="Enemy" PerFrameValue="-50" Frames="1"/>', '', '', 0, 1, 1, 0),
            ],
            0, 1,
            [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(20.0), c.bits(100.0), 0, c.bits(2.0), 1]],
            [('apply', [0]), ('tick', ()), ('tick', ())],
        ),
        # 3: Permanent Frames absent / empty / 0 / -1: ticks EVERY frame without expiring, clamps at +0 and sets is_dead=1
        (
            'permanent_frames_le_zero_ticks_forever',
            [
                prov_mod.named_block('A',
                    '<ModHealthChange Name="NoF" Player="Enemy" PerFrameValue="-15"/>'
                    '<ModHealthChange Name="EmptyF" Player="Enemy" PerFrameValue="-5" Frames=""/>'
                    '<ModHealthChange Name="ZeroF" Player="Me" PerFrameValue="10" Frames="0"/>'
                    '<ModHealthChange Name="NegF" Player="Me" PerFrameValue="5" Frames="-1"/>',
                    '', '', 0, 1, 1, 0),
            ],
            1, 1,
            [[c.bits(80.0), c.bits(100.0), 42, c.bits(2.0), 0], [c.bits(35.0), c.bits(100.0), 0, c.bits(2.0), 1]],
            [('apply', [0, 1, 2, 3]), ('tick', ()), ('tick', ()), ('tick', ())],
        ),
        # 4: ClearMods + sweep removes ModHealthChange WITHOUT ticking HP and WITHOUT undoing earlier ticks
        (
            'clearmods_removes_without_tick_or_undo',
            [
                prov_mod.named_block('A',
                    '<ModHealthChange Name="Poison" Namespace="NS" Player="Enemy" PerFrameValue="-10" Frames="5"/>'
                    '<ClearMods Name="Poison" Namespace="NS"/>',
                    '', '', 0, 1, 1, 0),
                prov_mod.named_block('B', '<ModFlag Name="ClearedPoison"/>', '<ModExpires Name="Poison"/>', '', 0, 1, 1, 1 << 11),
            ],
            1, 1,
            [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(40.0), c.bits(100.0), 0, c.bits(2.0), 1]],
            [('apply', [0]), ('tick', ()), ('apply', [1]), ('tick', ())],
        ),
        # 5: Stale tail! [Short (Frames=1), Mid (Frames=5), TailDot (Frames=5)]:
        # On tick 2, Short expires at i=0 shifting [Mid, TailDot | stale TailDot]:
        # Mid is skipped, i=1 ticks TailDot (-7 -> 36), i=2 ticks stale TailDot AGAIN (-7 -> 29)!
        (
            'stale_tail_double_tick',
            [
                prov_mod.named_block('A',
                    '<ModFlag Name="Short" Frames="1"/>'
                    '<ModFlag Name="Mid" Frames="5"/>'
                    '<ModHealthChange Name="TailDot" Player="Enemy" PerFrameValue="-7" Frames="5"/>',
                    '', '', 0, 1, 1, 0),
            ],
            1, 1,
            [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 1]],
            [('apply', [0, 1, 2]), ('tick', ()), ('tick', ()), ('tick', ())],
        ),
        # 6: SetModFrames resets Frames and elapsed=+0 on active ModHealthChange (local + Namespace)
        (
            'setmodframes_extends_modhealthchange',
            [
                prov_mod.named_block('A',
                    '<ModHealthChange Name="Regen" Namespace="NS" Player="Me" PerFrameValue="8" Frames="1"/>'
                    '<SetModFrames Name="Regen" Namespace="NS" Frames="2"/>',
                    '', '', 0, 1, 1, 0),
            ],
            1, 1,
            [[c.bits(20.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]],
            [('apply', [0]), ('tick', ()), ('apply', [1]), ('tick', ()), ('tick', ()), ('tick', ())],
        ),
        # 7: ModExpires -> reapply ModHealthChange cycle (nested depth >= 2)
        (
            'expire_reapply_cycle',
            [
                prov_mod.named_block('A', '<ModHealthChange Name="Pulse" Namespace="NS" Player="Me" PerFrameValue="12" Frames="1"/>', '', '', 0, 1, 1, 0),
                prov_mod.named_block('B', '<ModHealthChange Name="Pulse" Namespace="NS" Player="Me" PerFrameValue="5" Frames="1"/>', '<ModExpires Name="Pulse" Namespace="NS"/>', '<Health Player="Me" Min="1" Max="90"/>', 0, 1, 1, 1 << 11),
            ],
            1, 1,
            [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]],
            [('apply', [0]), ('tick', ()), ('tick', ()), ('tick', ()), ('tick', ())],
        ),
        # 8: IEEE-754 edge cases: -0 + -0 -> preserves -0 AND sets is_dead=1; NaN -> stays alive & preserves is_dead=165
        (
            'ieee_neg_zero_and_nan_death',
            [
                prov_mod.named_block('A',
                    '<ModHealthChange Name="NegZero" Player="Me" PerFrameValue="-0" Frames="2"/>'
                    '<ModHealthChange Name="NanVal" Player="Enemy" PerFrameValue="nan" Frames="2"/>',
                    '', '', 0, 1, 1, 0),
            ],
            1, 1,
            [[0x80000000, c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(50.0), c.bits(100.0), 165, c.bits(2.0), 1]],
            [('apply', [0, 1]), ('tick', ())],
        ),
        # 9: IEEE-754 edge cases: -0 vs negative max_hp -> clamps to max_hp + is_dead=1; +inf vs NaN max_hp -> keeps +inf
        (
            'ieee_neg_max_and_inf_nan_max',
            [
                prov_mod.named_block('A',
                    '<ModHealthChange Name="NegMax" Player="Me" PerFrameValue="-0" Frames="2"/>'
                    '<ModHealthChange Name="InfNanMax" Player="Enemy" PerFrameValue="inf" Frames="2"/>',
                    '', '', 0, 1, 1, 0),
            ],
            1, 1,
            [[0x80000000, c.bits(-5.0), 0, c.bits(2.0), 0], [c.bits(10.0), 0x7fc00000, 77, c.bits(2.0), 1]],
            [('apply', [0, 1]), ('tick', ())],
        ),
        # 10: IEEE-754 -inf clamps to +0 and sets is_dead=1; subnormal 1e-45 makes 0 -> subnormal alive!
        (
            'ieee_neg_inf_and_subnormal',
            [
                prov_mod.named_block('A',
                    '<ModHealthChange Name="NegInf" Player="Me" PerFrameValue="-inf" Frames="2"/>'
                    '<ModHealthChange Name="Subnorm" Player="Enemy" PerFrameValue="1e-45" Frames="2"/>',
                    '', '', 0, 1, 1, 0),
            ],
            1, 1,
            [[c.bits(10.0), c.bits(100.0), 0, c.bits(2.0), 0], [0x00000000, c.bits(100.0), 255, c.bits(2.0), 1]],
            [('apply', [0, 1]), ('tick', ())],
        ),
        # 11: Apply with Player="Both" succeeds (no deref on apply), then Fight=0 tick succeeds safely too!
        (
            'player_both_apply_and_nofight_tick',
            [
                prov_mod.named_block('A', '<ModHealthChange Name="BothRec" Player="Both" PerFrameValue="10" Frames="1"/>', '', '', 0, 1, 1, 0),
            ],
            0, 1,
            [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 1]],
            [('apply', [0]), ('tick', ()), ('tick', ())],
        ),
    ]

    for idx, (desc, blocks, fight, fight_type, hrows, steps) in enumerate(scenarios):
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'Lifecycle {desc} parser mismatch:\n{want}\n{got}')
        actors, f = m.fields(idx % 8)
        f['starts'] = [['OwnerPerk', 7]]
        f['account'] = [['OwnerPerk', 9]]
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        o.setup_usage(f, 1, 1, 123, fight)
        p.setup_usage(f, 1, 1, 123, fight)
        o.put(0x4a902364, 0x10030000 if fight else 0)
        p.set_fight(fight)
        o.setup_health(hrows, fight_type)
        p.setup_health(hrows, fight_type)

        for step_i, (op, indices) in enumerate(steps):
            oh = o.trace_modhealthchange()
            ph = p.trace_health()
            extra_calls = []
            def on_extra(uc, pc, sz, ctx):
                lr = uc.reg_read(UC_ARM_REG_LR)
                # 0x4a700814 -> 0x4a6fd11c notifies the empty Fight observer list on ModExpires;
                # ModHealthChange itself never calls 0x4a6fc970 or 0x4a202560.
                if pc == 0x4a202560 and lr == 0x4a6fd11c:
                    return
                extra_calls.append((hex(pc), hex(lr)))
            ech = [
                o.uc.hook_add(UC_HOOK_CODE, on_extra, begin=pc, end=pc)
                for pc in (0x4a6fc970, 0x4a202560)
            ]
            try:
                expected = o.execute(op, list(indices), 0, 0)
                actual = p.execute(op, list(indices), 0, 0)
            finally:
                for h in oh + ech:
                    o.uc.hook_del(h)
                p.arm.uc.hook_del(ph)
            if extra_calls:
                raise RuntimeError(f'ModHealthChange lifecycle {desc} unexpectedly called {extra_calls}')
            osnap = o.health_snapshot()
            pnat = p.health_snapshot(False)
            parm = p.health_snapshot(True)
            if (
                expected != actual
                or v.norm_health_snap(osnap) != v.norm_health_snap(pnat)
                or osnap != parm
                or v.norm_writes(o.health_writes) != v.norm_writes(p.health_writes)
                or o.query_trace != p.query_trace
                or o.delivery_trace != p.delivery_trace
            ):
                raise RuntimeError(
                    f'Lifecycle {desc} step {step_i} ({op}) mismatch:\n'
                    f'  orig_hp={osnap} writes={o.health_writes}\n'
                    f'  nat_hp ={pnat}\n'
                    f'  arm_hp ={parm} writes={p.health_writes}\n'
                    f'  state={expected}/{actual}'
                )
            if desc == 'hot_expire_sees_final_tick' and step_i == 2:
                if 'Saw70' not in actual[0][1]:
                    raise RuntimeError('ModExpires did not see post-tick HP=70')
            if desc == 'stale_tail_double_tick' and step_i == 2:
                # Tick 2 must double-tick TailDot (-7 twice -> 43 - 14 = 29)!
                if len(o.health_writes) != 2 or osnap[1][0] != c.bits(29.0):
                    raise RuntimeError(f'Stale tail did not double-tick: writes={o.health_writes}, hp={osnap[1][0]:#x}')
            counts['lifecycle_phases'] += 1
            counts['lifecycle_tick_hits'] += o.mhc_tick_hits
            counts['lifecycle_writes'] += len(o.health_writes)
            counts['lifecycle_deliveries'] += len(o.delivery_trace)
            digest.update(json.dumps(['life', desc, step_i, op, actual, osnap, o.health_writes, o.delivery_trace, o.query_trace]).encode())
        counts['lifecycle_cases'] += 1
        for tr in o.triggers:
            o.call(0x4a6f8e18, tr)
            counts['destructors'] += 1

    # Explicit expired=1 before tick: tick STILL executes 4a40ab44 BEFORE 4a700c34!
    blocks = [prov_mod.named_block('A', '<ModHealthChange Name="PreExp" Player="Me" PerFrameValue="-12" Frames="5"/>', '', '', 0, 1, 1, 0)]
    o.build_fight(blocks)
    p.begin_fight(blocks, o.names)
    actors, f = m.fields(0)
    o.setup_fight(blocks, actors, f, 'Earlier')
    p.setup_fight(blocks, actors, f, 'Earlier')
    hrows = [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]
    o.setup_health(hrows, 1)
    p.setup_health(hrows, 1)
    o.execute('apply', [0], 0, 0)
    p.execute('apply', [0], 0, 0)
    # Mark expired=1 manually, then tick -> must subtract 12 -> 38 BEFORE expiring!
    rec_o = o.read32(o.read32(o.state + 16))
    rec_n = C.cast(C.cast(p.state.records, C.POINTER(C.c_void_p))[0], C.POINTER(m.Record)).contents
    rec_a = p.arm.read32(p.arm.read32(p.state_arm))
    o.uc.mem_write(rec_o, b'\x01')
    rec_n.expired = 1
    p.arm.uc.mem_write(rec_a + 4, struct.pack('<I', 1))
    oh = o.trace_modhealthchange()
    ph = p.trace_health()
    try:
        expected = o.execute('tick', [], 0, 0)
        actual = p.execute('tick', [], 0, 0)
    finally:
        for h in oh:
            o.uc.hook_del(h)
        p.arm.uc.hook_del(ph)
    osnap = o.health_snapshot()
    if expected != actual or osnap != p.health_snapshot(False) or osnap != p.health_snapshot(True) or osnap[0][0] != c.bits(38.0) or o.health_writes != p.health_writes:
        raise RuntimeError(f'Pre-expired tick mismatch: {osnap} / {o.health_writes}')
    counts['lifecycle_cases'] += 1
    counts['lifecycle_phases'] += 1
    counts['lifecycle_tick_hits'] += o.mhc_tick_hits
    counts['lifecycle_writes'] += len(o.health_writes)
    counts['lifecycle_deliveries'] += len(o.delivery_trace)
    digest.update(json.dumps(['life_pre_exp', actual, osnap, o.health_writes, o.delivery_trace]).encode())
    for tr in o.triggers:
        o.call(0x4a6f8e18, tr)
        counts['destructors'] += 1


def directed_nodes():
    specs = [
        dict(PerFrameValue='8.5', Player='Me', Name='MHC1', Namespace='NS', Frames='1'),
        dict(PerFrameValue='-12.5', Player='Enemy', Name='MHC2', Frames='?Variable[EffectStep]+1'),
        dict(PerFrameValue='-40', Player='Me', Name='MHC3', Frames='1'),
        dict(PerFrameValue='25', Player='Enemy', Name='MHC4', Frames=''),
        dict(PerFrameValue='0', Player='Me', Name='MHC5', Frames='1'),
        dict(PerFrameValue='-0', Player='Enemy', Name='MHC6', Frames='1'),
        dict(Player='Me', Name='MissingPFV', Frames='1'),
        dict(PerFrameValue='', Player='Enemy', Name='EmptyPFV', Frames='2'),
        dict(PerFrameValue='0x1.8p2', Player='Me', Name='HexPFV', Namespace='NS', Frames='1'),
        dict(PerFrameValue='1+2', Player='Me', Name='PfxPFV', Frames='1'),
        dict(PerFrameValue='?Variable[EffectStep]', Player='Enemy', Name='NotExprPFV', Frames='1'),
        dict(PerFrameValue='nan', Player='Me', Name='NanPFV', Frames='1'),
        dict(PerFrameValue='-nan', Player='Enemy', Name='NegNanPFV', Frames='1'),
        dict(PerFrameValue='nan(123456789abcde)', Player='Me', Name='PayloadNan', Frames='1'),
        dict(PerFrameValue='inf', Player='Me', Name='PosInf', Frames='1'),
        dict(PerFrameValue='-inf', Player='Enemy', Name='NegInf', Frames='1'),
        dict(PerFrameValue='1e-45', Player='Me', Name='Subnorm', Frames='1'),
        dict(perframevalue='9.0', Value='8.0', Player='Me', Name='WrongCase', Frames='1'),
        dict(PerFrameValue='3.25', Player='Me', Name='PermHot', Frames='0'),
        dict(PerFrameValue='-6.5', Player='Enemy', Name='PermDot', Frames='-1'),
    ]
    return [ET.Element('ModHealthChange', row) for row in specs]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()

    o = OriginalModHealthChange()
    p = v.Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        source_action_records=0,
        directed_cases=0,
        cases=0,
        phases=0,
        parser_cases=0,
        parser_float_getters=0,
        lifecycle_cases=0,
        lifecycle_phases=0,
        lifecycle_tick_hits=0,
        lifecycle_writes=0,
        lifecycle_deliveries=0,
        mhc_tick_hits=0,
        addhealth_calls=0,
        ordered_writes=0,
        start_calls=0,
        setmodframes_calls=0,
        query_boundaries=0,
        program_runs=0,
        deliveries=0,
        nested_phases=0,
        peak_delivery_depth=0,
        no_fight_phases=0,
        destructors=0,
    )
    paths = [
        INPUT / 'ShadowFight2.elf',
        INPUT / 'unpacked/files/assets/perks.xml',
        INPUT / 'unpacked/files/assets/internalSettings.xml',
        INPUT / 'unpacked/files/assets/tacticSettings.xml',
    ]
    hashes = {x: sha256(x.read_bytes()) for x in paths}

    if not args.smoke:
        parser_suite(o, p, counts, digest)
        print(f'ModHealthChange parser suite OK: {counts["parser_cases"]} cases / {counts["parser_float_getters"]} getters', flush=True)

    corpus = []
    if not args.smoke:
        o_cache = OriginalModHealthChange()
        o_cache.prepare(paths[1].read_bytes())
        o_cache.load_cache()
        corpus = [
            n
            for ts in o_cache.loaded_triggers.values()
            for t in ts
            for n in s.element(t).findall('Actions/ModHealthChange')
        ]
        if len(corpus) != 0:
            raise RuntimeError(f'Unexpected source ModHealthChange count: {len(corpus)}')
    o = OriginalModHealthChange(paths[3].read_bytes())

    lifecycle_cases(o, p, counts, digest)
    print(f'ModHealthChange lifecycle OK: {counts["lifecycle_cases"]} cases / {counts["lifecycle_phases"]} phases / {counts["lifecycle_writes"]} writes', flush=True)

    directed = directed_nodes()
    counts['source_action_records'] = len(corpus)
    counts['directed_cases'] = len(directed)
    all_nodes = corpus + (directed[:4] if args.smoke else directed)

    for index, node in enumerate(all_nodes):
        # Avoid Apple host libc snprintf of negative qNaN (0xffc00000) while still executing
        # full 19-kind composed queue + live <Health> Condition + bit-exact ARM11 comparison.
        hp_expr = '?Variable[EffectStep]' if node.get('PerFrameValue') == 'nan' else '?PlayerParameter[Me].Health'
        primary = prov_mod.named_block(
            'Primary',
            ET.tostring(node, encoding='unicode')
            + '<SetHit Damage="?Variable[EffectStep]+20" Critical="1"/>'
            + '<Lifesteal Player="Me" DamagePart="0.2" Frames="1"/>'
            + '<Provoke Trigger="Slave"/>'
            + '<SetTactic Name="Lynx_Ranged"/>'
            + '<ModInvisibility Name="Invis" Frames="1"/>'
            + '<AddBullets BulletType="MagicBullet" Value="1"/>'
            + '<AddMagicCharge Value="0.25"/>'
            + '<DisableInterval IntervalType="Attack"/>'
            + '<ChangeAdditionalDamageValue Name="AddDmg" Value="0.5" Frames="1"/>'
            + '<ChangeHitEffectScale Scale="1.25"/>'
            + '<ChangeImpulse MultiplierX="1.5" MultiplierY="1.0" MultiplierZ="0.5"/>'
            + '<SetCooldown Button="Punch" Frames="2" Player="Enemy"/>'
            + '<ModVariable Name="EffectStep" Value="3" Frames="1"/>'
            + f'<SetVariable Name="HPNow" Value="{hp_expr}"/>'
            + '<ModAttributes Name="AttrA" DamageFactor="2" Frames="1" Namespace="NS"/>'
            + '<ModFlag Name="NestedAnchor" Namespace="Nested"/>'
            + '<ClearMods Name="AttrA"/>'
            + '<SetModFrames Name="Invis" Frames="2"/>',
            '',
            '',
            owner=0,
            identity=1,
            enabled=1,
            mask=0,
        )
        slave = prov_mod.named_block(
            'Slave',
            '<ModHealthChange Name="SlaveHoT" Player="Me" PerFrameValue="4" Frames="1"/><ModFlag Name="SlaveDone" Frames="2"/>',
            '',
            '<Health Player="Me" Min="1" Max="100"/>',
            owner=0,
            identity=1,
            enabled=1,
            mask=0,
        )
        response = prov_mod.named_block(
            'OnAttrExpire',
            f'<ModHealthChange Name="ExpDot" Player="Enemy" PerFrameValue="-3" Frames="1"/><SetVariable Name="SeenExpHP" Value="{hp_expr}"/><ClearMods Name="NestedAnchor"/>',
            '<ModExpires Name="AttrA"/>',
            '<GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>',
            owner=0,
            identity=1,
            enabled=1,
            mask=(1 << 11),
        )
        inner = prov_mod.named_block(
            'OnNestedExpire',
            '<Provoke Trigger="Slave"/><Lifesteal Player="Me" DamagePart="0.1"/>',
            '<ModExpires Name="NestedAnchor" Namespace="Nested"/>',
            '',
            owner=0,
            identity=1,
            enabled=1,
            mask=(1 << 11),
        )
        blocks = [primary, slave, response, inner]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'ModHealthChange composed #{index} payload differs:\n{want}\n{got}')

        for j in range(2 if args.smoke else 4):
            fight_type = 0 if j == 3 else 1
            v.setup_all_subsystems(o, p, blocks, j, registered_actors=[0, 1], fight=1, fight_type=fight_type)

            def check(op, indices=()):
                oh = o.trace_modhealthchange()
                ph = p.trace_health()
                orh = o.trace_program_runs()
                prh = p.trace_program_runs()
                calls = []
                peak = [0]

                def observe(uc, pc, size, context):
                    calls.append(pc)

                ch = [
                    o.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc)
                    for pc in (0x4a6fd408, 0x4a6fefe4)
                ]

                def depth(uc, access, address, size, value, context):
                    peak[0] = max(peak[0], value)

                dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
                try:
                    expected = o.execute(op, indices, j % 2, (j // 2) % 2)
                    actual = p.execute(op, indices, j % 2, (j // 2) % 2)
                except Exception as error:
                    raise RuntimeError(f'ModHealthChange case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh + [orh] + ch:
                        o.uc.hook_del(h)
                    for h in (ph, prh, dh):
                        p.arm.uc.hook_del(h)

                osnap_h = o.health_snapshot()
                pnat_h = p.health_snapshot(False)
                parm_h = p.health_snapshot(True)
                o_extra = o.extra_states_snapshot()
                p_extra_n = p.extra_states_snapshot(False)
                p_extra_a = p.extra_states_snapshot(True)
                random = o.read32(o.random_address())
                usage = o.usage_snapshot()
                osnap_b, _ = o.bullets_snapshot()
                if (
                    expected != actual
                    or v.norm_health_snap(osnap_h) != v.norm_health_snap(pnat_h)
                    or osnap_h != parm_h
                    or v.norm_writes(o.health_writes) != v.norm_writes(p.health_writes)
                    or o_extra != p_extra_n
                    or p_extra_n != p_extra_a
                    or o.tactics_snapshot() != p.tactics_snapshot()
                    or p.tactics_snapshot() != p.tactics_snapshot(True)
                    or o.visibility_snapshot() != p.visibility_snapshot()
                    or p.visibility_snapshot() != p.visibility_snapshot(True)
                    or osnap_b != p.bullets_snapshot()
                    or p.bullets_snapshot() != p.bullets_snapshot(True)
                    or o.program_runs != p.program_runs
                    or o.query_trace != p.query_trace
                    or o.delivery_trace != p.delivery_trace
                    or random != p.random.value
                    or usage != p.usage_snapshot(False)
                    or usage != p.usage_snapshot(True)
                ):
                    raise RuntimeError(
                        f'ModHealthChange composed {index}/{j}/{op} mismatch!\n'
                        f'  orig_hp={osnap_h} nat_hp={pnat_h} arm_hp={parm_h}\n'
                        f'  writes={o.health_writes}/{p.health_writes}\n'
                        f'  runs={o.program_runs}/{p.program_runs}'
                    )
                for fn in ('damage_snapshot', 'scale_snapshot', 'impulse_snapshot', 'cooldown_snapshot', 'interval_snapshot', 'hit_snapshot'):
                    if getattr(o, fn)() != getattr(p, fn)() or getattr(p, fn)() != getattr(p, fn)(True):
                        raise RuntimeError('Composed model differs: ' + fn)
                if calls.count(0x4a6fd408) != calls.count(0x4a6fefe4):
                    raise RuntimeError('PerkStart called outside SetModFrames control')
                counts['setmodframes_calls'] += calls.count(0x4a6fefe4)
                counts['start_calls'] += calls.count(0x4a6fd408)
                counts['phases'] += 1
                counts['query_boundaries'] += len(o.query_trace)
                counts['program_runs'] += len(o.program_runs)
                counts['mhc_tick_hits'] += o.mhc_tick_hits
                counts['addhealth_calls'] += len(o.addhealth_calls)
                counts['ordered_writes'] += len(o.health_writes)
                counts['deliveries'] += len(o.delivery_trace)
                counts['nested_phases'] += int(peak[0] > 1)
                counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                counts['no_fight_phases'] += int(not p.runtime.fight_present)
                digest.update(json.dumps([
                    index, j, op, actual, osnap_h, o.health_writes, o_extra,
                    o.tactics_snapshot(), o.visibility_snapshot(), osnap_b,
                    random, usage, o.query_trace, o.program_runs, o.delivery_trace,
                ]).encode())

            check('apply', [0])
            check('tick')
            check('apply', list(range(19)))
            check('tick')
            check('tick')
            o.put(0x4a902364, 0)
            p.set_fight(0)
            check('apply', [0, 14])
            check('tick')

        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 5 == 0:
            print(f'ModHealthChange composed {index + 1}/{len(all_nodes)}', flush=True)

    if (
        not counts['nested_phases']
        or not counts['mhc_tick_hits']
        or not counts['ordered_writes']
        or counts['start_calls'] != counts['setmodframes_calls']
    ):
        raise RuntimeError(f'Missing nested/tick/writes/PerkStart assertions: {counts}')
    if args.smoke:
        print('PASS ModHealthChange smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-modhealthchange-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_modhealthchange.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-modhealthchange.py',
        'tools/sf2_modhealthchange_oracle.py',
        'engine/tests/test_perk_modhealthchange.c',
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
            'real Perk factory 6e49d8, 0x48 allocation, 4a8edb58 vtable, destructors 4a6e3030/4a6e356c, parser 6e7420 (retained=1, exact PerFrameValue via pugixml as_float 4a2382dc(0.0f) into +0x44, independent Name/Namespace/Player and optional base Frames +0x18)',
            'real 4a6ff11c case 0xc: no HP change on apply, normal retained registration in local active/name and Namespace (tolerating Player=Both on apply), zero statistics/PerkStart/notifications',
            'real 4a7010d8 timer tick (4a701160..4a70118c): when Fight != NULL calls 4a40ab44(Fight, target, PerFrameValue) BEFORE checking Frames > 0 or expiration (so Frames<=0 ticks permanently, expiring/pre-expired records tick HP before ModExpires, and captured-end stale tail double-ticks trailing ModHealthChange)',
            'real 4a40ab44 -> 4a2a1734 (fight_type==0 no-op) -> 4a497298/4a6d541c ObfuscatedFloat add/clamp -> 4a6d54b8 ordered <=0.0f death write (NaN alive), ClearMods/sweep removal without tick/undo, SetModFrames reset, live Health Conditions and PlayerParameter.Health queries, nested Provoke/ModExpires across all 19 supported Action kinds and Trigger destructors',
        ],
        fixtures=[
            'zero source ModHealthChange Actions confirmed in perks.xml via real cache/Set loader; all runtime scenarios are directed compositions (not full source Triggers)',
            'real ObfuscatedFloat 4a27ca8c/4a27cd54 with explicit key/guard, Fight+0x22c+0x140 fight_type, per-actor health/max_health/is_dead bindings and indexed Fight registrations',
            'stable capacity 128 active/name vectors and monotonic record pool',
        ],
        limitations=[
            '2 other Action kinds (ModIcon, ApplyModEffect), rating, full runtime destructors, constructors, forced caller and other observers remain',
            'arithmetic NaN payload/sign across host/ARM11 is not guaranteed; exact XML parser NaN payloads are checked bit-for-bit',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-modhealthchange' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS ModHealthChange', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
