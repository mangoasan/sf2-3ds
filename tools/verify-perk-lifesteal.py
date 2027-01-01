#!/usr/bin/env python3
"""Real Lifesteal kind-14 parser (4a6e6710), 4a6fb13c -> 4a40ab44 -> 4a6d541c/4a6d54b8 runtime, live Health queries/Conditions, SetHit/Provoke/Hit delivery and explicit 700c34 removal."""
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
from unicorn.arm_const import UC_ARM_REG_R1
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_lifesteal_oracle import OriginalLifesteal

spec = importlib.util.spec_from_file_location('lifesteal_provoke', ROOT / 'tools/verify-perk-provoke.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
tactic_mod = v.v
modinv_mod = v.modinv_mod
bullets_mod = v.bullets_mod
amc_mod = v.amc_mod
sethit_mod = amc_mod.v
dmod = v.dmod
adddmg_mod = dmod.v
scale_mod = adddmg_mod.v
m = v.m
c = v.c
e = v.e
s = v.s
U = v.U
Text = v.Text


class HealthActor(C.Structure):
    _fields_ = [
        ('health_bits', U),
        ('max_health_bits', U),
        ('is_dead', U),
        ('damage_converter_bits', U),
        ('hit_player', U),
    ]


class Health(C.Structure):
    _fields_ = [
        ('actors', C.c_void_p),
        ('actor_count', C.c_size_t),
        ('fight_type', U),
    ]


def is_nan_u32(x):
    return (x & 0x7fffffff) > 0x7f800000


def norm_f32(x):
    # Arithmetic NaN payload/sign across host/ARM11 is normalized only for
    # non-finite NaNs when comparing cross-architecture arithmetic outputs;
    # exact parser NaN payloads are compared bit-for-bit separately.
    return ('NaN',) if is_nan_u32(x) else x


def norm_health_snap(snap):
    return [[norm_f32(r[0]), r[1], r[2], r[3], r[4]] for r in snap]


def norm_writes(writes):
    return [[w[0], w[1], norm_f32(w[2]) if w[0] == 'health' else w[2]] for w in writes]


class Portable(v.Portable):
    def setup_health(self, health_rows, fight_type=1):
        arr = self.hold((HealthActor * len(health_rows))(*[HealthActor(*r) for r in health_rows]))
        aw = [word for r in health_rows for word in r]
        arr_arm = self.words(aw)
        self.health_actors = arr
        self.health_actors_arm = arr_arm
        self.health_ctx = self.hold(Health(C.addressof(arr), len(health_rows), fight_type & 0xffffffff))
        self.health_arm = self.words([arr_arm, len(health_rows), fight_type & 0xffffffff])
        self.runtime.health = C.addressof(self.health_ctx)
        self.arm.uc.mem_write(self.runtime_arm + 96, struct.pack('<I', self.health_arm))

    def set_fight_type(self, fight_type):
        self.health_ctx.fight_type = fight_type & 0xffffffff
        self.arm.uc.mem_write(self.health_arm + 8, struct.pack('<I', fight_type & 0xffffffff))

    def health_snapshot(self, arm=False, count=2):
        out = []
        a = self.arm
        for i in range(count):
            if arm:
                p = self.health_actors_arm + 20 * i
                out.append([a.read32(p + 4 * k) for k in range(5)])
            else:
                r = self.health_actors[i]
                out.append([r.health_bits, r.max_health_bits, r.is_dead, r.damage_converter_bits, r.hit_player])
        return out

    def trace_health(self, count=2):
        self.health_writes = []
        base = self.health_actors_arm

        def on_write(uc, access, address, size, value, context):
            off = address - base
            actor = off // 20
            field = off % 20
            if size != 4 or actor >= count:
                raise RuntimeError(f'Unexpected C health write: off={off} size={size}')
            if field == 0:
                self.health_writes.append(['health', actor, value & 0xffffffff])
            elif field == 8:
                self.health_writes.append(['is_dead', actor, value & 0xffffffff])
            else:
                raise RuntimeError(f'Unexpected C health field write: actor={actor} field={field}')

        return self.arm.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=base, end=base + 20 * count - 1)


def parser_nodes():
    for node in scale_mod.parser_nodes():
        text = node.get('Scale')
        yield ET.Element('Lifesteal', **({} if text is None else {'DamagePart': text}))
    # Case sensitivity, foreign attributes, duplicate exact DamagePart (first wins), independent Name/Namespace/Frames/Player
    yield ET.Element('Lifesteal', damagepart='6', Value='7', Scale='8', Percent='9', Multiplier='10')
    yield ET.Element('Lifesteal', DamagePart='', damagepart='6', Value='7')
    yield ET.Element('Lifesteal', DamagePart='0.25', Name='LS', Namespace='NS', Frames='3', Player='Enemy')
    yield ET.Element('Lifesteal', DamagePart='-0.5', Name='', Namespace='', Frames='', Player='Both')
    yield ET.Element('Lifesteal', DamagePart='0x1.8p-2', Frames='?Variable[EffectStep]+1', Player='Me')
    yield ET.Element('Lifesteal', DamagePart='nan(123456789abcde)', Player='Me')
    yield ET.Element('Lifesteal', DamagePart='-nan', Player='Enemy')
    yield ET.Element('Lifesteal', DamagePart='inf', Player='Me')


def parser_suite(o, p, counts, digest):
    for raw_xml in (
        '<Lifesteal damagepart="0.9" DamagePart="0.125" Value="0.5" Name="CaseCheck"/>',
        '<Lifesteal Value="0.5" Scale="0.7" Multiplier="0.8" Name="ForeignOnly"/>',
    ):
        blocks = [e.block(raw_xml)]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'Lifesteal raw parser {raw_xml}: {want}/{got}')
        if 0x48 not in o.allocations:
            raise RuntimeError('Real Lifesteal 0x48 allocation missing')
        counts['parser_cases'] += 1
        counts['parser_float_getters'] += o.lifesteal_parser_getters
        digest.update(json.dumps(['parser_raw', raw_xml, want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    for node in parser_nodes():
        xml_str = ET.tostring(node, encoding='unicode')
        blocks = [e.block(xml_str)]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'Lifesteal parser {xml_str}: {want}/{got}')
        if 0x48 not in o.allocations:
            raise RuntimeError('Real Lifesteal 0x48 allocation missing')
        counts['parser_cases'] += 1
        counts['parser_float_getters'] += o.lifesteal_parser_getters
        digest.update(json.dumps(['parser', xml_str, want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1


def direct_body_cases(o, p, counts, digest):
    """Test real 0x4a6fb13c -> 0x4a40ab44 -> 0x4a6d541c / 0x4a6d54b8 across IEEE-754 & fight_type boundaries."""
    cases = [
        # (desc, damage_part_str, player, incoming, source, fight, fight_type, hit_damages, health_rows)
        ('basic_heal', '0.5', 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('asymmetric_conv_ratio', '0.25', 'Me', 0, 0, 1, 1, [40.0, 12.0],
         [[c.bits(30.0), c.bits(100.0), 165, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(6.0), 1]]),
        ('non_assoc_f32_order', '0.3', 'Me', 0, 0, 1, 1, [7.7, 1.0],
         [[c.bits(11.1), c.bits(100.0), 0, c.bits(3.0), 0], [c.bits(50.0), c.bits(100.0), 0, c.bits(7.0), 1]]),
        ('enemy_target_source_split', '0.4', 'Enemy', 0, 1, 1, 1, [10.0, 50.0],
         [[c.bits(40.0), c.bits(100.0), 0, c.bits(1.5), 1], [c.bits(20.0), c.bits(100.0), 255, c.bits(3.0), 0]]),
        ('fight_null_noop', '0.5', 'Me', 0, 0, 0, 1, [40.0, 10.0],
         [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('fight_null_both_noop', '0.5', 'Both', 0, 0, 0, 1, [40.0, 10.0],
         [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('fight_type_zero_dojo_noop', '0.5', 'Me', 0, 0, 1, 0, [40.0, 10.0],
         [[c.bits(50.0), c.bits(100.0), 165, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('fight_type_zero_would_kill_noop', '-2.0', 'Me', 0, 0, 1, 0, [40.0, 10.0],
         [[c.bits(10.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('fight_type_raid_0x15', '0.5', 'Me', 0, 0, 1, 0x15, [40.0, 10.0],
         [[c.bits(50.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('clamp_to_max_hp', '3.0', 'Me', 0, 0, 1, 1, [50.0, 10.0],
         [[c.bits(75.0), c.bits(100.0), 1, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('negative_damage_part_drain_alive', '-0.25', 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[c.bits(50.0), c.bits(100.0), 42, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('negative_damage_part_drain_to_zero', '-0.5', 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[c.bits(20.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('negative_damage_part_clamp_below_zero', '-2.0', 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[c.bits(20.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('negative_hit_damage_double_neg_heals', '-0.5', 'Me', 0, 0, 1, 1, [-40.0, 10.0],
         [[c.bits(20.0), c.bits(100.0), 165, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('neg_zero_preserved_and_sets_dead', '-0', 'Me', 0, 0, 1, 1, [10.0, 10.0],
         [[0x80000000, c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('neg_zero_vs_neg_max_hp_clamps_to_max', '-0', 'Me', 0, 0, 1, 1, [10.0, 10.0],
         [[0x80000000, c.bits(-5.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('missing_damage_part_zero_delta_on_zero_hp', None, 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[0x00000000, c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('nan_damage_part_preserves_nan_no_dead', 'nan', 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[c.bits(50.0), c.bits(100.0), 165, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('neg_nan_damage_part_no_dead', '-nan', 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[0x00000000, c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('zero_over_zero_conv_nan_no_dead', '0.5', 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[c.bits(10.0), c.bits(100.0), 0, 0x00000000, 0], [c.bits(80.0), c.bits(100.0), 0, 0x00000000, 1]]),
        ('div_by_zero_pos_inf_clamps_max', '0.5', 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[c.bits(10.0), c.bits(100.0), 0, 0x00000000, 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('div_by_neg_zero_neg_inf_clamps_zero_dead', '0.5', 'Me', 0, 0, 1, 1, [40.0, 10.0],
         [[c.bits(10.0), c.bits(100.0), 0, 0x80000000, 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('pos_inf_with_nan_max_hp_keeps_inf', 'inf', 'Me', 0, 0, 1, 1, [10.0, 10.0],
         [[c.bits(10.0), 0x7fc00000, 77, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('neg_inf_clamps_zero_dead', '-inf', 'Me', 0, 0, 1, 1, [10.0, 10.0],
         [[c.bits(10.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
        ('subnormal_heal', '1e-45', 'Me', 0, 0, 1, 1, [1.0, 1.0],
         [[0x00000000, c.bits(100.0), 0, c.bits(1.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(1.0), 1]]),
        ('already_above_max_heals_clamps_down', '0.1', 'Me', 0, 0, 1, 1, [10.0, 10.0],
         [[c.bits(150.0), c.bits(100.0), 0, c.bits(2.0), 0], [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1]]),
    ]

    for idx, (desc, dp, player, incoming, source, fight, fight_type, hit_dmgs, hrows) in enumerate(cases):
        node = ET.Element('Lifesteal', Player=player)
        if dp is not None:
            node.set('DamagePart', dp)
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'Direct body parser {desc}: {want}/{got}')
        actors, f = m.fields(idx % 8)
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        o.put(0x4a902364, 0x10030000 if fight else 0)
        p.set_fight(fight)
        hit_rows = [[c.bits(hit_dmgs[a]), c.bits(hit_dmgs[a]), 0, 0, 0, 0] for a in range(2)]
        o.setup_hits(hit_rows, source, f['queries']['context']['hit'])
        p.setup_hits(hit_rows, source, f['queries']['context']['hit'])
        o.setup_health(hrows, fight_type)
        p.setup_health(hrows, fight_type)

        oh = o.trace_lifesteal()
        ph = p.trace_health()
        extra_calls = []
        ech = [
            o.uc.hook_add(UC_HOOK_CODE, lambda uc, pc, sz, ctx: extra_calls.append(pc), begin=pc, end=pc)
            for pc in (0x4a6fd408, 0x4a6fc970, 0x4a202560)
        ]
        try:
            expected = o.execute('apply', [0], incoming, source)
            actual = p.execute('apply', [0], incoming, source)
        finally:
            for h in oh + ech:
                o.uc.hook_del(h)
            p.arm.uc.hook_del(ph)

        if extra_calls:
            raise RuntimeError(f'Lifesteal direct {desc} unexpectedly called {[hex(x) for x in extra_calls]}')
        osnap = o.health_snapshot()
        pnat = p.health_snapshot(False)
        parm = p.health_snapshot(True)
        if (
            expected != actual
            or norm_health_snap(osnap) != norm_health_snap(pnat)
            or osnap != parm
            or norm_writes(o.health_writes) != norm_writes(p.health_writes)
        ):
            raise RuntimeError(
                f'Direct Lifesteal {desc} mismatch:\n'
                f'  orig={osnap} writes={o.health_writes}\n'
                f'  nat ={pnat}\n'
                f'  arm ={parm} writes={p.health_writes}'
            )
        counts['direct_body_cases'] += 1
        counts['direct_writes'] += len(o.health_writes)
        counts['direct_addhealth_calls'] += len(o.addhealth_calls)
        digest.update(json.dumps(['direct', desc, actual, osnap, o.health_writes, o.addhealth_calls]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1


def live_interaction_cases(o, p, counts, digest):
    """Test SetHit->Lifesteal, real 4a40ed54 Hit delivery, live <Health> Conditions, ?PlayerParameter[].Health and Provoke->Lifesteal."""
    # Scenario A: SetHit BEFORE Lifesteal vs SetHit AFTER Lifesteal, followed by Provoke with <Health> Condition & SetVariable(?PlayerParameter[Me].Health)
    for order_idx, (act_xml, expect_cond_pass) in enumerate((
        (
            '<SetHit Damage="50"/>'
            '<Lifesteal DamagePart="0.5"/>'
            '<SetVariable Name="SeenHP" Value="?PlayerParameter[Me].Health"/>'
            '<Provoke Trigger="CheckHealed"/>',
            True,
        ),
        (
            '<Lifesteal DamagePart="0.5"/>'
            '<SetHit Damage="50"/>'
            '<SetVariable Name="SeenHP" Value="?PlayerParameter[Me].Health"/>'
            '<Provoke Trigger="CheckHealed"/>',
            False,
        ),
    )):
        for fight_type in (1, 0):
            blocks = [
                v.named_block('Main', act_xml, '<PostHit/>', '', owner=0, identity=1, enabled=1, mask=(1 << 7)),
                v.named_block(
                    'CheckHealed',
                    '<ModFlag Name="HealedPassed" Frames="2"/><Lifesteal Player="Enemy" DamagePart="-0.2"/>',
                    '',
                    '<Health Player="Me" Min="50" Max="60"/>',
                    owner=0,
                    identity=1,
                    enabled=1,
                    mask=0,
                ),
            ]
            want = o.build_fight(blocks)
            got = p.begin_fight(blocks, o.names)
            if want != got:
                raise RuntimeError(f'Live interaction A parser mismatch: {want}/{got}')
            actors, f = m.fields(order_idx)
            o.setup_fight(blocks, actors, f, 'Earlier')
            p.setup_fight(blocks, actors, f, 'Earlier')
            hit_rows = [[c.bits(10.0), c.bits(10.0), 0, 0, 0, 0], [c.bits(20.0), c.bits(20.0), 0, 0, 0, 0]]
            o.setup_hits(hit_rows, 0, f['queries']['context']['hit'])
            p.setup_hits(hit_rows, 0, f['queries']['context']['hit'])
            hrows = [
                [c.bits(30.0), c.bits(100.0), 0, c.bits(2.0), 0],
                [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1],
            ]
            o.setup_health(hrows, fight_type)
            p.setup_health(hrows, fight_type)
            reg = o.setup_provoke(blocks, registered_actors=[0, 1])
            p.setup_provoke(blocks, registered_actors=reg)

            # Deliver via REAL 0x4a40ed54 PostHit (code=7)!
            oh = o.trace_lifesteal()
            ph = p.trace_health()
            try:
                expected = o.deliver_hit(0, 7)
                actual = p.deliver_hit(0, 7)
            finally:
                for h in oh:
                    o.uc.hook_del(h)
                p.arm.uc.hook_del(ph)

            osnap = o.health_snapshot()
            pnat = p.health_snapshot(False)
            parm = p.health_snapshot(True)
            if (
                expected != actual
                or osnap != pnat
                or osnap != parm
                or o.health_writes != p.health_writes
                or o.hit_snapshot() != p.hit_snapshot()
                or p.hit_snapshot() != p.hit_snapshot(True)
                or o.query_trace != p.query_trace
                or o.delivery_trace != p.delivery_trace
            ):
                raise RuntimeError(
                    f'Live interaction A {order_idx}/{fight_type} mismatch:\n'
                    f'  orig_hp={osnap} nat_hp={pnat} arm_hp={parm}\n'
                    f'  writes={o.health_writes}/{p.health_writes}\n'
                    f'  state={expected}/{actual}'
                )
            passed = 'HealedPassed' in actual[0][1]
            if passed != (expect_cond_pass and fight_type != 0):
                raise RuntimeError(f'Live Health condition pass mismatch: got={passed}')
            counts['interaction_cases'] += 1
            counts['interaction_writes'] += len(o.health_writes)
            counts['interaction_deliveries'] += len(o.delivery_trace)
            digest.update(json.dumps(['interA', order_idx, fight_type, actual, osnap, o.health_writes, o.hit_snapshot(), o.query_trace]).encode())
            for tr in o.triggers:
                o.call(0x4a6f8e18, tr)
                counts['destructors'] += 1

    # Scenario B: Provoke sets source=incoming=provoke.target -> Lifesteal inside provoked trigger uses provoke.target's Hit (+0x1a4 / +0x1c8), NOT outer source!
    for provoke_player in ('Me', 'Enemy'):
        blocks = [
            v.named_block('Outer', f'<Provoke Player="{provoke_player}" Trigger="Steal"/>', '', '', owner=0, identity=1, enabled=1, mask=0),
            v.named_block(
                'Steal',
                '<Lifesteal Player="Me" DamagePart="0.5"/><SetVariable Name="AfterProvokeHP" Value="?PlayerParameter[Me].Health"/>',
                '',
                '<Health Player="Me" Min="10" Max="95"/>',
                owner=0,
                identity=1,
                enabled=1,
                mask=0,
            ),
        ]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'Live interaction B parser mismatch: {want}/{got}')
        actors, f = m.fields(3)
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        # Distinct Hit damage on actor 0 (40.0) vs actor 1 (12.0), distinct converters (2.0 vs 6.0), distinct hit_player (0 vs 1)
        hit_rows = [[c.bits(40.0), c.bits(40.0), 0, 0, 0, 0], [c.bits(12.0), c.bits(12.0), 0, 0, 0, 0]]
        o.setup_hits(hit_rows, 0, f['queries']['context']['hit'])
        p.setup_hits(hit_rows, 0, f['queries']['context']['hit'])
        hrows = [
            [c.bits(30.0), c.bits(100.0), 0, c.bits(2.0), 0],
            [c.bits(40.0), c.bits(100.0), 0, c.bits(6.0), 1],
        ]
        o.setup_health(hrows, 1)
        p.setup_health(hrows, 1)
        reg = o.setup_provoke(blocks, registered_actors=[0, 1])
        p.setup_provoke(blocks, registered_actors=reg)

        oh = o.trace_lifesteal()
        ph = p.trace_health()
        try:
            # Outer source = 1, incoming = 0: when provoke_player=="Me" target=0 so provoked Lifesteal uses source=0 (dmg=40)!
            # When provoke_player=="Enemy" target=1 so provoked Lifesteal uses source=1 (dmg=12) and dynamically creates PerkState!
            expected = o.execute('apply', [0], 0, 1)
            actual = p.execute('apply', [0], 0, 1)
        finally:
            for h in oh:
                o.uc.hook_del(h)
            p.arm.uc.hook_del(ph)

        osnap = o.health_snapshot()
        pnat = p.health_snapshot(False)
        parm = p.health_snapshot(True)
        o_extra = o.extra_states_snapshot()
        p_extra_n = p.extra_states_snapshot(False)
        p_extra_a = p.extra_states_snapshot(True)
        if (
            expected != actual
            or osnap != pnat
            or osnap != parm
            or o.health_writes != p.health_writes
            or o_extra != p_extra_n
            or p_extra_n != p_extra_a
            or o.query_trace != p.query_trace
        ):
            raise RuntimeError(f'Live interaction B {provoke_player} mismatch: {osnap}/{pnat}/{parm}')
        counts['interaction_cases'] += 1
        counts['interaction_writes'] += len(o.health_writes)
        digest.update(json.dumps(['interB', provoke_player, actual, osnap, o.health_writes, o_extra, o.query_trace]).encode())
        for tr in o.triggers:
            o.call(0x4a6f8e18, tr)
            counts['destructors'] += 1

    # Scenario C: ModExpires handler uses live <Health> Condition & ?PlayerParameter[Me].Health after Lifesteal in same batch
    blocks = [
        v.named_block('A', '<ModFlag Name="Anchor" Frames="1"/><Lifesteal DamagePart="0.5"/><ClearMods Name="Anchor"/>', '', '', owner=0, identity=1, enabled=1, mask=0),
        v.named_block(
            'OnExpire',
            '<SetVariable Name="ExpireHP" Value="?PlayerParameter[Me].Health"/><Lifesteal DamagePart="0.25"/>',
            '<ModExpires Name="Anchor"/>',
            '<Health Player="Me" Min="45" Max="55"/>',
            owner=0,
            identity=1,
            enabled=1,
            mask=(1 << 11),
        ),
    ]
    want = o.build_fight(blocks)
    got = p.begin_fight(blocks, o.names)
    for row in want:
        row.pop('clear_name', None)
        row.pop('clear_namespace', None)
    if want != got:
        raise RuntimeError(f'Live interaction C parser mismatch: {want}/{got}')
    actors, f = m.fields(5)
    o.setup_fight(blocks, actors, f, 'Earlier')
    p.setup_fight(blocks, actors, f, 'Earlier')
    hit_rows = [[c.bits(40.0), c.bits(40.0), 0, 0, 0, 0], [c.bits(20.0), c.bits(20.0), 0, 0, 0, 0]]
    o.setup_hits(hit_rows, 0, f['queries']['context']['hit'])
    p.setup_hits(hit_rows, 0, f['queries']['context']['hit'])
    hrows = [
        [c.bits(30.0), c.bits(100.0), 0, c.bits(2.0), 0],
        [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1],
    ]
    o.setup_health(hrows, 1)
    p.setup_health(hrows, 1)

    oh = o.trace_lifesteal()
    ph = p.trace_health()
    try:
        expected = o.execute('apply', [0, 1, 2], 0, 0)
        actual = p.execute('apply', [0, 1, 2], 0, 0)
    finally:
        for h in oh:
            o.uc.hook_del(h)
        p.arm.uc.hook_del(ph)

    osnap = o.health_snapshot()
    pnat = p.health_snapshot(False)
    parm = p.health_snapshot(True)
    if expected != actual or osnap != pnat or osnap != parm or o.health_writes != p.health_writes or len(o.health_writes) != 2:
        raise RuntimeError(f'Live interaction C mismatch: {osnap}/{pnat}/{parm}, writes={o.health_writes}/{p.health_writes}')
    counts['interaction_cases'] += 1
    counts['interaction_writes'] += len(o.health_writes)
    counts['interaction_deliveries'] += len(o.delivery_trace)
    digest.update(json.dumps(['interC', actual, osnap, o.health_writes, o.delivery_trace, o.query_trace]).encode())
    for tr in o.triggers:
        o.call(0x4a6f8e18, tr)
        counts['destructors'] += 1


def explicit_removal_cases(o, p, counts, digest):
    """Test explicit 0x4a700c34 case 0xe removal (sweep & tick, Fight=0/1, fight_type=0/1): reevaluates Frames, no HP/is_dead undo, no ModExpires."""
    blocks = [
        v.named_block(
            'A',
            '<Lifesteal Name="NoFrames" DamagePart="0.5"/>'
            '<Lifesteal Name="EmptyFrames" Frames="" DamagePart="0.5"/>'
            '<Lifesteal Name="StaticFrames" Frames="3" DamagePart="0.5"/>'
            '<Lifesteal Name="ExprFrames" Frames="?Variable[EffectStep]+2" DamagePart="0.5"/>',
            '',
            '',
            owner=0,
            identity=1,
            enabled=1,
            mask=0,
        ),
        v.named_block('B', '<ModFlag Name="ShouldNotRun"/>', '<ModExpires Name="ExprFrames"/>', '', owner=0, identity=1, enabled=1, mask=(1 << 11)),
    ]
    want = o.build_fight(blocks)
    got = p.begin_fight(blocks, o.names)
    for row in want:
        row.pop('clear_name', None)
        row.pop('clear_namespace', None)
    if want != got:
        raise RuntimeError(f'Explicit removal parser mismatch: {want}/{got}')

    for case in range(16):
        action_idx = case % 4
        op = 'tick' if (case // 4) % 2 else 'sweep'
        fight = (case // 8) % 2
        fight_type = 1 if (case // 2) % 2 else 0
        actors, f = m.fields(case % 8)
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        o.put(0x4a902364, 0x10030000 if fight else 0)
        p.set_fight(fight)
        hit_rows = [[c.bits(40.0), c.bits(40.0), 0, 0, 0, 0], [c.bits(20.0), c.bits(20.0), 0, 0, 0, 0]]
        o.setup_hits(hit_rows, 0, f['queries']['context']['hit'])
        p.setup_hits(hit_rows, 0, f['queries']['context']['hit'])
        hrows = [
            [c.bits(55.0), c.bits(100.0), 42, c.bits(2.0), 0],
            [c.bits(80.0), c.bits(100.0), 0, c.bits(2.0), 1],
        ]
        o.setup_health(hrows, fight_type)
        p.setup_health(hrows, fight_type)

        # Manually insert an expired Lifesteal record (without changing retained=0)
        rec_orig = 0x100c9000
        o.uc.mem_write(rec_orig, bytes(56))
        o.uc.mem_write(rec_orig, struct.pack('<6I', 1, 0x10040000, 0x10040000, o.actions[action_idx], c.bits(5.0), 1))
        vec_o = 0x100c9100
        o.put(vec_o, rec_orig)
        o.put(o.state + 16, vec_o)
        o.put(o.state + 20, vec_o + 4)
        o.put(o.state + 24, vec_o + 64)
        name_vec_o = 0x100c9180
        o.put(name_vec_o, o.actions[action_idx] + 28)
        o.put(o.state + 28, name_vec_o)
        o.put(o.state + 32, name_vec_o + 4)
        o.put(o.state + 36, name_vec_o + 64)
        o.records[rec_orig] = o.next_id
        o.next_id += 1

        rec_nat = p.hold(m.Record(C.addressof(p.data[action_idx]), 1, 0, 0, c.bits(5.0), 1))
        C.cast(p.state.records, C.POINTER(C.c_void_p))[0] = C.addressof(rec_nat)
        p.state.count = 1
        p.perk_states[0].active.count = 1
        rec_arm = p.words([p.data_arm[action_idx], 1, 0, 0, c.bits(5.0), 1])
        p.arm.uc.mem_write(p.arm.read32(p.state_arm), struct.pack('<I', rec_arm))
        p.arm.uc.mem_write(p.state_arm + 4, struct.pack('<I', 1))

        oh = o.trace_lifesteal()
        ph = p.trace_health()
        orh = o.trace_program_runs()
        prh = p.trace_program_runs()
        try:
            expected = o.execute(op, [])
            actual = p.execute(op, [])
        finally:
            for h in oh + [orh]:
                o.uc.hook_del(h)
            for h in (ph, prh):
                p.arm.uc.hook_del(h)

        if (
            expected != actual
            or o.health_writes
            or p.health_writes
            or o.lifesteal_calls
            or o.addhealth_calls
            or o.delivery_trace
            or o.health_snapshot() != p.health_snapshot()
            or p.health_snapshot() != p.health_snapshot(True)
            or o.read32(rec_orig + 16) != rec_nat.elapsed_bits
            or rec_nat.elapsed_bits != p.arm.read32(rec_arm + 16)
            or o.read32(rec_orig + 20) != rec_nat.frames
            or rec_nat.frames != p.arm.read32(rec_arm + 20)
            or o.program_runs != p.program_runs
            or o.query_trace != p.query_trace
        ):
            raise RuntimeError(f'Explicit removal case {case} mismatch')
        counts['explicit_removal_cases'] += 1
        counts['removal_query_boundaries'] += len(o.query_trace)
        digest.update(json.dumps(['removal', case, op, fight, fight_type, actual, rec_nat.frames, rec_nat.elapsed_bits, o.query_trace]).encode())
    for tr in o.triggers:
        o.call(0x4a6f8e18, tr)
        counts['destructors'] += 1


def directed_nodes():
    specs = [
        dict(DamagePart='0.5', Player='Me', Name='LS1', Namespace='NS', Frames='2'),
        dict(DamagePart='0.25', Player='Enemy', Frames='?Variable[EffectStep]+1'),
        dict(DamagePart='-0.4', Player='Me', Frames=''),
        dict(DamagePart='-1.5', Player='Enemy'),
        dict(DamagePart='0', Player='Me', Frames='1'),
        dict(DamagePart='-0', Player='Enemy'),
        dict(Player='Me', Name='MissingDP'),
        dict(DamagePart='', Player='Enemy', Frames='2'),
        dict(DamagePart='0x1.8p-2', Player='Me', Frames='?Variable[EffectStep]+1'),
        dict(DamagePart='1+2', Player='Me'),
        dict(DamagePart='?Variable[EffectStep]', Player='Enemy', Frames='1'),
        dict(DamagePart='nan', Player='Me'),
        dict(DamagePart='-nan', Player='Enemy'),
        dict(DamagePart='nan(123456789abcde)', Player='Me', Frames='2'),
        dict(DamagePart='inf', Player='Me'),
        dict(DamagePart='-inf', Player='Enemy'),
        dict(DamagePart='1e-45', Player='Me'),
        dict(damagepart='0.9', Value='0.8', Player='Me', Frames='1'),
        dict(DamagePart='0.33333334', Player='Me', Namespace='NS'),
        dict(DamagePart='2.5', Player='Enemy', Frames='?Variable[EffectStep]+?UniformFloatRandom[]+1'),
    ]
    return [ET.Element('Lifesteal', row) for row in specs]


def setup_all_subsystems(o, p, blocks, j, registered_actors, fight=1, fight_type=1):
    actors, f = v.setup_all_subsystems(o, p, blocks, j, registered_actors=registered_actors, fight=fight)
    hrows = [
        [c.bits(45.0), c.bits(100.0), 0, c.bits(2.0), 0],
        [c.bits(60.0), c.bits(100.0), 0, c.bits(3.0), 1],
    ]
    o.setup_health(hrows, fight_type)
    p.setup_health(hrows, fight_type)
    return actors, f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()

    o = OriginalLifesteal()
    p = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        source_action_records=0,
        directed_cases=0,
        cases=0,
        phases=0,
        parser_cases=0,
        parser_float_getters=0,
        direct_body_cases=0,
        direct_writes=0,
        direct_addhealth_calls=0,
        interaction_cases=0,
        interaction_writes=0,
        interaction_deliveries=0,
        explicit_removal_cases=0,
        removal_query_boundaries=0,
        lifesteal_calls=0,
        addhealth_calls=0,
        ordered_writes=0,
        primary_body_calls=0,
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
        print(f'Lifesteal parser suite OK: {counts["parser_cases"]} cases / {counts["parser_float_getters"]} getters', flush=True)

    # Independent original instance for source perks.xml cache check
    corpus = []
    if not args.smoke:
        o_cache = OriginalLifesteal()
        o_cache.prepare(paths[1].read_bytes())
        o_cache.load_cache()
        corpus = [
            n
            for ts in o_cache.loaded_triggers.values()
            for t in ts
            for n in s.element(t).findall('Actions/Lifesteal')
        ]
        if len(corpus) != 0:
            raise RuntimeError(f'Unexpected source Lifesteal count: {len(corpus)}')
    o = OriginalLifesteal(paths[3].read_bytes())

    direct_body_cases(o, p, counts, digest)
    print(f'Lifesteal direct body OK: {counts["direct_body_cases"]} cases / {counts["direct_writes"]} writes', flush=True)

    live_interaction_cases(o, p, counts, digest)
    print(f'Lifesteal live interactions OK: {counts["interaction_cases"]} cases / {counts["interaction_writes"]} writes', flush=True)

    explicit_removal_cases(o, p, counts, digest)
    print(f'Lifesteal explicit removal OK: {counts["explicit_removal_cases"]} cases', flush=True)

    directed = directed_nodes()
    counts['source_action_records'] = len(corpus)
    counts['directed_cases'] = len(directed)
    all_nodes = corpus + (directed[:4] if args.smoke else directed)

    for index, node in enumerate(all_nodes):
        # Apple host libc snprintf strips the minus sign on negative qNaN (0xffc00000)
        # whereas Original ARM & ARM11 newlib both emit "-nan". For DamagePart="nan",
        # still run the full 18-kind queue & live <Health> Condition (verifying bit-exact
        # ARM11 0xffc00000), while avoiding host snprintf of negative qNaN; positive qNaN
        # cases ("-nan" and "nan(123456789abcde)") exercise ?PlayerParameter[Me].Health too.
        hp_expr = '?Variable[EffectStep]' if node.get('DamagePart') == 'nan' else '?PlayerParameter[Me].Health'
        # Composed scenario covering ALL 18 supported Action kinds + nested Provoke/ModExpires + live Health queries/Conditions
        primary = v.named_block(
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
        slave = v.named_block(
            'Slave',
            '<Lifesteal Player="Me" DamagePart="0.1"/><ModFlag Name="SlaveDone" Frames="2"/>',
            '',
            '<Health Player="Me" Min="1" Max="100"/>',
            owner=0,
            identity=1,
            enabled=1,
            mask=0,
        )
        response = v.named_block(
            'OnAttrExpire',
            f'<Lifesteal Player="Enemy" DamagePart="-0.15"/><SetVariable Name="SeenExpHP" Value="{hp_expr}"/><ClearMods Name="NestedAnchor"/>',
            '<ModExpires Name="AttrA"/>',
            '<GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>',
            owner=0,
            identity=1,
            enabled=1,
            mask=(1 << 11),
        )
        inner = v.named_block(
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
            raise RuntimeError(f'Lifesteal composed #{index} payload differs:\n{want}\n{got}')

        primary_calls = 0
        for j in range(2 if args.smoke else 4):
            fight_type = 0 if j == 3 else 1
            setup_all_subsystems(o, p, blocks, j, registered_actors=[0, 1], fight=1, fight_type=fight_type)

            def check(op, indices=()):
                nonlocal primary_calls
                oh = o.trace_lifesteal()
                ph = p.trace_health()
                orh = o.trace_program_runs()
                prh = p.trace_program_runs()
                calls = []
                peak = [0]

                def observe(uc, pc, size, context):
                    nonlocal primary_calls
                    calls.append(pc)
                    if pc == 0x4a6fb13c and o.read32(uc.reg_read(UC_ARM_REG_R1) + 12) == o.actions[0]:
                        primary_calls += 1

                ch = [
                    o.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc)
                    for pc in (0x4a6fb13c, 0x4a6fd408, 0x4a6fefe4)
                ]

                def depth(uc, access, address, size, value, context):
                    peak[0] = max(peak[0], value)

                dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
                try:
                    expected = o.execute(op, indices, j % 2, (j // 2) % 2)
                    actual = p.execute(op, indices, j % 2, (j // 2) % 2)
                except Exception as error:
                    raise RuntimeError(f'Lifesteal case={index} j={j} op={op} node={ET.tostring(node)}') from error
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
                    or norm_health_snap(osnap_h) != norm_health_snap(pnat_h)
                    or osnap_h != parm_h
                    or norm_writes(o.health_writes) != norm_writes(p.health_writes)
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
                        f'Lifesteal composed {index}/{j}/{op} mismatch!\n'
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
                counts['lifesteal_calls'] += o.lifesteal_calls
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
            check('apply', list(range(19)))
            check('tick')
            o.update_variable('EffectStep', c.bits(2))
            p.variable('EffectStep', c.bits(2))
            check('apply', [0, 1, 2, 18])
            check('tick')
            o.put(0x4a902364, 0)
            p.set_fight(0)
            check('apply', [0, 1, 14])
            check('tick')

        expected_primary = 8 if args.smoke else 16
        if primary_calls != expected_primary:
            raise RuntimeError(f'Primary Lifesteal calls: {primary_calls} != {expected_primary}')
        counts['primary_body_calls'] += primary_calls
        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 5 == 0:
            print(f'Lifesteal composed {index + 1}/{len(all_nodes)}', flush=True)

    if (
        not counts['nested_phases']
        or not counts['lifesteal_calls']
        or not counts['ordered_writes']
        or counts['start_calls'] != counts['setmodframes_calls']
    ):
        raise RuntimeError(f'Missing nested/lifesteal/writes/PerkStart assertions: {counts}')
    if args.smoke:
        print('PASS Lifesteal smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-lifesteal-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_lifesteal.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-lifesteal.py',
        'tools/sf2_lifesteal_oracle.py',
        'engine/tests/test_perk_lifesteal.c',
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
            'real Perk factory 6e49d8, 0x48 allocation, 4a8edbb8 vtable, destructors 4a6e2ed4/4a6e3208, parser 6e6710 (retained=0, exact DamagePart via pugixml as_float 4a2382dc(0.0f) into +0x44, independent Name/Namespace/Player and optional base Frames +0x18)',
            'real 4a6fb13c: Fight-singleton-gated (4a40b268), 4a6d540c ObfuscatedFloat health read, exact VFP binary32 arithmetic (DamagePart * source+0x1a4) * (target->enemy+0x6ac / source->hit_player+0x6ac) via 4a495b08/4a49788c, tail-calling 4a40ab44',
            'real 4a40ab44 -> 4a2a1734 (Fight+0x22c+0x140 fight_type==0 no-op) -> 4a497298/4a6d541c ObfuscatedFloat add/clamp (ordered <0 -> +0, else ordered >max_hp -> max_hp, preserving -0 and NaN) -> 4a6d54b8 ordered <=0.0f death check (NaN stays alive) writing ModelInfo+0x106=1 only when dead (strbne)',
            'real live SetHit->Lifesteal, 4a40ed54 PostHit delivery, live Health Conditions and PlayerParameter.Health queries, Provoke->Lifesteal (source=incoming=target), explicit 700c34 case 0xe removal (reevaluates base Frames without health undo/ModExpires), nested ModExpires/Provoke across all 18 supported Action kinds and Trigger destructors',
        ],
        fixtures=[
            'zero source Lifesteal Actions confirmed in perks.xml via real cache/Set loader; all runtime scenarios are directed compositions (not full source Triggers)',
            'real ObfuscatedFloat 4a27ca8c/4a27cd54 with explicit key/guard, Fight+0x22c+0x140 fight_type, per-actor health/max_health/is_dead/damage_converter/Hit+0x58 bindings and indexed Fight registrations',
            'stable capacity 128 active/name vectors and monotonic record pool',
        ],
        limitations=[
            '3 other Action kinds (ModIcon, ApplyModEffect, ModHealthChange), rating, full runtime destructors, constructors, forced caller and other observers remain',
            'arithmetic NaN payload/sign across host/ARM11 is not guaranteed; exact XML parser NaN payloads are checked bit-for-bit',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-lifesteal' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS Lifesteal', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
