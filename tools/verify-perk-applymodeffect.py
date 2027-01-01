#!/usr/bin/env python3
"""Real ApplyModEffect kind-11 parser (4a6e70ac), 4a6fed54/4a6fecc0 local & Namespace lookup, 4a494d84 -> 4a40b214 -> 4a401fb8 -> 4a3f681c HUD icon pulse, 4a700c34 case 0xb removal, and all 57 source records across all 20 supported Action kinds."""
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
from unicorn.arm_const import UC_ARM_REG_LR
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_applymodeffect_oracle import OriginalApplyModEffect

spec = importlib.util.spec_from_file_location('ame_mhc', ROOT / 'tools/verify-perk-modhealthchange.py')
mhc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mhc)
v = mhc.v
prov_mod = v.v
m = v.m
c = v.c
e = v.e
s = v.s
U = v.U
Text = v.Text


class Icon(C.Structure):
    _fields_ = [('record', C.c_void_p), ('pulse_count', U), ('active', U), ('fading', U)]


class IconAdd(C.Structure):
    _fields_ = [
        ('record', C.c_void_p),
        ('icon_path', Text),
        ('stack', Text),
        ('show_expiration', U),
        ('expiration_ver', U),
    ]


class IconPanel(C.Structure):
    _fields_ = [
        ('icons', C.c_void_p), ('count', C.c_size_t), ('capacity', C.c_size_t),
        ('adds', C.c_void_p), ('add_count', C.c_size_t), ('add_capacity', C.c_size_t),
        ('path_buffer', C.c_void_p), ('path_used', C.c_size_t), ('path_capacity', C.c_size_t),
    ]


class Effects(C.Structure):
    _fields_ = [('player_panel', C.c_void_p), ('enemy_panel', C.c_void_p)]


class Portable(v.Portable):
    def __init__(self, hard):
        super().__init__(hard)
        self.native.sf2_perk_mod_effect_apply.argtypes = [
            C.c_void_p, C.c_void_p, C.c_size_t, U, U, C.c_void_p, U,
        ]

    def setup_effects(self, player_icons, enemy_icons, player_panel=True, enemy_panel=True):
        """Wire Sf2PerkModEffects into native C and ARM11 runtime (offset 100).

        Each icon entry is ((nat_rec_ptr, arm_rec_ptr), initial_pulse_count).
        """
        self.effect_panels_nat = [None, None]
        self.effect_icons_nat = [[], []]
        self.effect_icons_arm = [[], []]
        self.effect_pulse_map = {}

        panel_ptrs_nat = [0, 0]
        panel_ptrs_arm = [0, 0]

        for side, (icons, enabled) in enumerate(((player_icons, player_panel), (enemy_icons, enemy_panel))):
            if not enabled:
                continue
            arr = self.hold((Icon * max(len(icons), 1))())
            aw = []
            for idx, ((nat_rec, arm_rec), pulse) in enumerate(icons):
                arr[idx] = Icon(nat_rec, pulse & 0xffffffff, 1, 0)
                aw += [arm_rec & 0xffffffff, pulse & 0xffffffff, 1, 0]
            arr_arm = self.words(aw) if aw else self.alloc(bytes(16))
            for idx in range(len(icons)):
                self.effect_icons_nat[side].append(arr)
                self.effect_icons_arm[side].append(arr_arm + 16 * idx)
                self.effect_pulse_map[arr_arm + 16 * idx + 4] = [side, idx]
            panel = self.hold(IconPanel(C.addressof(arr), len(icons), max(len(icons), 1), 0, 0, 0, 0, 0, 0))
            panel_arm = self.words([arr_arm, len(icons), max(len(icons), 1), 0, 0, 0, 0, 0, 0])
            self.effect_panels_nat[side] = (panel, arr, len(icons))
            panel_ptrs_nat[side] = C.addressof(panel)
            panel_ptrs_arm[side] = panel_arm

        self.effects_nat = self.hold(Effects(panel_ptrs_nat[0], panel_ptrs_nat[1]))
        self.effects_arm = self.words(panel_ptrs_arm)
        self.runtime.effects = C.addressof(self.effects_nat)
        self.arm.uc.mem_write(self.runtime_arm + 100, struct.pack('<I', self.effects_arm))

    def effects_snapshot(self, arm=False):
        if arm:
            return [
                [self.arm.read32(p + 4) for p in self.effect_icons_arm[0]],
                [self.arm.read32(p + 4) for p in self.effect_icons_arm[1]],
            ]
        out = [[], []]
        for side in (0, 1):
            info = self.effect_panels_nat[side]
            if info is not None:
                _, arr, count = info
                out[side] = [int(arr[i].pulse_count) for i in range(count)]
        return out

    def trace_effects(self):
        self.effect_writes = []
        if not self.effect_pulse_map:
            return None
        lo = min(self.effect_pulse_map)
        hi = max(self.effect_pulse_map) + 3

        def on_write(uc, access, address, size, value, context):
            key = self.effect_pulse_map.get(address)
            if key is not None:
                self.effect_writes.append(key + [value & 0xffffffff])

        return self.arm.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=lo, end=hi)


def active_records(o, p, state_idx=0):
    """Return [(orig_rec_addr, nat_rec_ptr, arm_rec_addr), ...] for active records in state_idx."""
    st_o = o.states[state_idx]
    begin_o = o.read32(st_o + 16)
    end_o = o.read32(st_o + 20)
    count_o = (end_o - begin_o) // 4
    st_n = p.perk_states[state_idx].active
    st_a = p.ps_arm[state_idx] + 12
    count_a = p.arm.read32(st_a + 4)
    if not (count_o == st_n.count == count_a):
        raise RuntimeError(f'Active record count mismatch: {count_o}/{st_n.count}/{count_a}')
    nat_arr = C.cast(st_n.records, C.POINTER(C.c_void_p))
    arm_base = p.arm.read32(st_a)
    return [
        (o.read32(begin_o + 4 * i), nat_arr[i], p.arm.read32(arm_base + 4 * i))
        for i in range(count_o)
    ]


def wire_effects(o, p, player_specs, enemy_specs, player_holder=True, enemy_holder=True, player_panel=True, enemy_panel=True):
    """Setup identical HUD icon panels on Original, Native C, and ARM11.

    Each spec is (triple_or_None, initial_pulse_count), where triple is (orig_addr, nat_ptr, arm_addr).
    """
    o_p = [(0x103df000 + 0x10 * i if t is None else t[0], pulse) for i, (t, pulse) in enumerate(player_specs)]
    o_e = [(0x103df800 + 0x10 * i if t is None else t[0], pulse) for i, (t, pulse) in enumerate(enemy_specs)]
    c_p = [((0x1110 + 0x10 * i, 0x103df000 + 0x10 * i) if t is None else (t[1], t[2]), pulse) for i, (t, pulse) in enumerate(player_specs)]
    c_e = [((0x2110 + 0x10 * i, 0x103df800 + 0x10 * i) if t is None else (t[1], t[2]), pulse) for i, (t, pulse) in enumerate(enemy_specs)]
    o.setup_effects(o_p, o_e, player_holder=player_holder, enemy_holder=enemy_holder, player_panel=player_panel, enemy_panel=enemy_panel)
    p.setup_effects(c_p, c_e, player_panel=(player_holder and player_panel), enemy_panel=(enemy_holder and enemy_panel))


def parser_nodes():
    types = [
        None, '', 'Pulse', 'pulse', 'PULSE', 'pUlSe', 'Pulse ', ' Pulse',
        'Fade', 'Glow', 'Pulse2', 'Pul', '1', '0', 'Pulse\t',
    ]
    names = [None, '', 'Icon', 'LongIconName_0123456789_abcdef', 'Icon ']
    players = [None, '', 'Me', 'Enemy', 'Both', 'Other']
    for t in types:
        attrs = {}
        if t is not None:
            attrs['Type'] = t
        attrs['Name'] = 'Icon'
        yield ET.Element('ApplyModEffect', attrs)
    for n in names:
        attrs = {'Type': 'Pulse'}
        if n is not None:
            attrs['Name'] = n
        yield ET.Element('ApplyModEffect', attrs)
    for pl in players:
        attrs = {'Name': 'Icon', 'Type': 'Pulse'}
        if pl is not None:
            attrs['Player'] = pl
        yield ET.Element('ApplyModEffect', attrs)
    yield ET.Element('ApplyModEffect')
    yield ET.Element('ApplyModEffect', Name='Icon', Type='Pulse', Namespace='NS', Frames='3', Player='Enemy')
    yield ET.Element('ApplyModEffect', Name='', Type='Pulse', Namespace='', Frames='', Player='Both')
    yield ET.Element('ApplyModEffect', Name='Icon', Type='Pulse', Frames='?Variable[EffectStep]+1')
    yield ET.Element('ApplyModEffect', type='Pulse', name='Icon', Effect='Pulse', Value='Pulse')
    yield ET.Element('ApplyModEffect', Name='Icon', Type='', type='Pulse', Effect='Pulse')


def parser_suite(o, p, counts, digest):
    # Raw XML tests for wrong-case and foreign attributes (valid XML).
    for raw_xml in (
        '<ApplyModEffect type="Pulse" Type="Pulse" Name="FirstCase" />',
        '<ApplyModEffect name="Lower" Name="Upper" Type="Pulse" />',
        '<ApplyModEffect Name="Foreign" Effect="Pulse" Value="Pulse" Scale="1" />',
        '<ApplyModEffect type="Pulse" TYPE="Pulse" Name="WrongCasesOnly" />',
    ):
        blocks = [e.block(raw_xml)]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'ApplyModEffect raw parser {raw_xml}: {want}/{got}')
        if 0x54 not in o.allocations:
            raise RuntimeError('Real ApplyModEffect 0x54 allocation missing')
        counts['parser_cases'] += 1
        digest.update(json.dumps(['parser_raw', raw_xml, want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    # Duplicate exact attribute priority verified directly on real pugixml + C/ARM11 sf2_perk_mod_payload.
    for raw_tag, attr_list, expected_type in (
        ('<ApplyModEffect Type="Pulse" Type="Other" Name="DupPulseFirst" />', [('Type', 'Pulse'), ('Type', 'Other'), ('Name', 'DupPulseFirst')], 1),
        ('<ApplyModEffect Type="Other" Type="Pulse" Name="DupOtherFirst" />', [('Type', 'Other'), ('Type', 'Pulse'), ('Name', 'DupOtherFirst')], 0),
        ('<ApplyModEffect Type="" Type="Pulse" Name="DupEmptyFirst" />', [('Type', ''), ('Type', 'Pulse'), ('Name', 'DupEmptyFirst')], 0),
    ):
        o.rewind()
        o.string(0x10070000 + 0x60, 'OwnerPerk')
        o.put(0x10070000 + 0x20, 77)
        raw_doc = f'<Trigger><Actions>{raw_tag}</Actions></Trigger>'.encode()
        doc = o.parse_document(raw_doc, 0x10022000)
        o.trigger = 0x10071000
        o.call(0x4a6f8d88, o.trigger)
        o.put(o.trigger, 0x10070000)
        o.call(0x4a6f93d4, o.trigger, o.read32(o.child(doc, 'Trigger')))
        act_p = o.read32(o.read32(o.trigger + 40))
        orig_type = o.read32(act_p + 0x50)
        if orig_type != expected_type or 0x54 not in o.allocations:
            raise RuntimeError(f'Dup-attr pugixml mismatch for {raw_tag}: {orig_type} != {expected_type}')
        # Verify native C and ARM11 sf2_perk_mod_payload match pugixml first-attribute priority.
        p.keep = []
        p.cursor = 0x10400000
        req = m.Request()
        words = []
        for key, val in [('tag', 'ApplyModEffect'), ('player', ''), ('name', attr_list[2][1]), ('namespace_name', ''), ('frames', '')]:
            t, w = p.text(val)
            setattr(req, key, t)
            words += w
        inputs = p.hold((m.Parameter * len(attr_list))())
        iw = []
        for idx, (ak, av) in enumerate(attr_list):
            nt, nw = p.text(ak)
            vt, vw = p.text(av)
            inputs[idx] = m.Parameter(nt, vt)
            iw += nw + vw
        ip = p.words(iw)
        req.attributes = C.addressof(inputs)
        req.count = len(inputs)
        req.numeric_scratch = 0
        req.numeric_size = 0
        rp = p.words(words + [ip, len(inputs), 0, 0])
        payload = m.Payload()
        pp = p.alloc(bytes(168))
        st_n = p.native.sf2_perk_mod_payload(C.byref(payload), C.byref(req), 0, 0, 0, 0)
        st_a = p.arm.call(p.arm.symbols['sf2_perk_mod_payload'], pp, rp, 0, 0, 0, 0)
        if st_n or st_a or payload.effect_type != orig_type or p.arm.read32(pp + 140) != orig_type:
            raise RuntimeError(f'Dup-attr C/ARM mismatch for {raw_tag}: {st_n}/{st_a}/{payload.effect_type}/{p.arm.read32(pp + 140)}')
        counts['parser_cases'] += 1
        digest.update(json.dumps(['parser_dup', raw_tag, orig_type]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    for node in parser_nodes():
        xml_str = ET.tostring(node, encoding='unicode')
        blocks = [e.block(xml_str)]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'ApplyModEffect parser {xml_str}: {want}/{got}')
        if 0x54 not in o.allocations:
            raise RuntimeError('Real ApplyModEffect 0x54 allocation missing')
        counts['parser_cases'] += 1
        digest.update(json.dumps(['parser', xml_str, want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1


def run_checked_step(o, p, op, indices, incoming, source, counts, digest, tag, allow_modexpires_notify=True):
    oh = o.trace_applymodeffect()
    ph = p.trace_effects()
    extra_calls = []

    def on_extra(uc, pc, sz, ctx):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if allow_modexpires_notify and pc == 0x4a202560 and lr == 0x4a6fd11c:
            return
        extra_calls.append((hex(pc), hex(lr)))

    ech = [
        o.uc.hook_add(UC_HOOK_CODE, on_extra, begin=pc, end=pc)
        for pc in (0x4a6fc970, 0x4a202560, 0x4a6fd408)
    ]
    try:
        expected = o.execute(op, list(indices), incoming, source)
        actual = p.execute(op, list(indices), incoming, source)
    finally:
        for h in oh + ech:
            o.uc.hook_del(h)
        if ph is not None:
            p.arm.uc.hook_del(ph)
    if extra_calls:
        raise RuntimeError(f'{tag}: unexpected stats/notify/PerkStart calls {extra_calls}')
    osnap = o.effects_snapshot()
    pnat = p.effects_snapshot(False)
    parm = p.effects_snapshot(True)
    if (
        expected != actual
        or osnap != pnat
        or osnap != parm
        or o.effect_writes != p.effect_writes
        or o.query_trace != p.query_trace
        or o.delivery_trace != p.delivery_trace
    ):
        raise RuntimeError(
            f'{tag} mismatch:\n'
            f'  orig_fx={osnap} writes={o.effect_writes}\n'
            f'  nat_fx ={pnat}\n'
            f'  arm_fx ={parm} writes={p.effect_writes}\n'
            f'  state={expected}/{actual}'
        )
    counts['semantics_phases'] += 1
    counts['semantics_body_calls'] += o.effect_body_calls
    counts['semantics_ns_lookups'] += o.effect_ns_lookups
    counts['semantics_apply_calls'] += o.effect_apply_calls
    counts['semantics_writes'] += len(o.effect_writes)
    counts['semantics_deliveries'] += len(o.delivery_trace)
    digest.update(json.dumps([
        tag, actual, osnap, o.effect_writes,
        o.effect_body_calls, o.effect_ns_lookups, o.effect_apply_calls,
        o.delivery_trace, o.query_trace,
    ]).encode())
    return expected, osnap


def semantics_suite(o, p, counts, digest):
    """Targeted ApplyModEffect ARM invariants:
    0. Local empty Namespace loops ALL matching active records across BOTH actors,
       ignores ApplyModEffect's Player="Both", routes by m->target->isPlayer,
       pulses EVERY matching icon widget in that panel, leaves wrong-side icons untouched.
    1. ApplyModEffect Player="Enemy"/"Me" ignored in favor of m->target->isPlayer,
       including non-canonical raw isPlayer bytes (0x101 -> player, 0x100 -> enemy).
    2. Non-empty Namespace pulses ONLY the FIRST match in namespaces[NS], NEVER falls
       back to local active, and missing Namespace inserts an empty key into namespaces.
    3. Fight == NULL: missing Namespace STILL inserts empty key; matching Player="Both"
       record (NULL m->target) is a safe no-op; no-Fight expiration preserves NS ref
       so a later Fight=1 ApplyModEffect(Namespace="NS") still pulses it!
    4. Empty Name="" matches ONLY empty-named active records (NOT a wildcard).
    5. Non-"Pulse" Types ("", "pulse", "PULSE", "Fade", absent) reach 4a3f681c with 0 writes.
    6. NULL HUD panel holder (hud+0x140/0x144==0) and NULL icon panel (holder+0x174==0)
       are safe no-ops; 0xffffffff pulse_count wraps to 0x00000000 -> 0x00000001.
    7. Same-batch ClearMods before ApplyModEffect: all base Frames run first, ClearMods
       marks expired=1, ApplyModEffect STILL matches & pulses before end-of-batch sweep!
    8. Nested ModExpires -> Provoke -> ApplyModEffect (local + Namespace).
    """
    def init_scenario(blocks, seed=0, fight=1, is_players=(1, 0)):
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'Semantics parser mismatch:\n{want}\n{got}')
        actors, f = m.fields(seed)
        f['actors'][0]['is_player'] = is_players[0]
        f['actors'][1]['is_player'] = is_players[1]
        f['starts'] = [['OwnerPerk', 7]]
        f['account'] = [['OwnerPerk', 9]]
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        o.setup_usage(f, 1, 1, 123, fight)
        p.setup_usage(f, 1, 1, 123, fight)
        o.put(0x4a902364, 0x10030000 if fight else 0)
        p.set_fight(fight)
        reg = o.setup_provoke(blocks, registered_actors=[0, 1])
        p.setup_provoke(blocks, registered_actors=reg)

    def cleanup():
        counts['semantics_cases'] += 1
        for tr in o.triggers:
            o.call(0x4a6f8e18, tr)
            counts['destructors'] += 1

    # Scenario 0: Local multi-match across both sides + duplicate icons + wrong-side icon + Player="Both"
    blocks = [prov_mod.named_block(
        'A',
        '<ModFlag Name="Icon" Player="Me"/>'
        '<ModFlag Name="Icon" Player="Enemy"/>'
        '<ModFlag Name="Other" Player="Me"/>'
        '<ApplyModEffect Name="Icon" Type="Pulse" Player="Both"/>',
        '', '', 0, 1, 1, 0,
    )]
    init_scenario(blocks, seed=0, fight=1)
    wire_effects(o, p, [], [])
    run_checked_step(o, p, 'apply', [0, 1, 2], 0, 0, counts, digest, 's0_setup')
    recs = active_records(o, p, 0)
    # Player panel has [recs[0], recs[2], recs[0]] (duplicate recs[0]!);
    # Enemy panel has [recs[0] (wrong side!), recs[1], recs[1] (duplicate!)].
    wire_effects(
        o, p,
        [(recs[0], 3), (recs[2], 7), (recs[0], 10)],
        [(recs[0], 99), (recs[1], 1), (recs[1], 20)],
    )
    _, snap = run_checked_step(o, p, 'apply', [3], 0, 0, counts, digest, 's0_pulse_both')
    if snap != [[4, 7, 11], [99, 2, 21]]:
        raise RuntimeError(f's0 unexpected pulse snapshot: {snap}')
    if o.effect_writes != [[0, 0, 4], [0, 2, 11], [1, 1, 2], [1, 2, 21]]:
        raise RuntimeError(f's0 unexpected write order: {o.effect_writes}')
    cleanup()

    # Scenario 1: ApplyModEffect Player ignored + raw isPlayer low8 (0x101 -> player, 0x100 -> enemy)
    blocks = [prov_mod.named_block(
        'A',
        '<ModFlag Name="M0" Player="Me"/>'
        '<ModFlag Name="M1" Player="Enemy"/>'
        '<ApplyModEffect Name="M0" Type="Pulse" Player="Enemy"/>'
        '<ApplyModEffect Name="M1" Type="Pulse" Player="Me"/>',
        '', '', 0, 1, 1, 0,
    )]
    init_scenario(blocks, seed=1, fight=1, is_players=(0x101, 0x100))
    wire_effects(o, p, [], [])
    run_checked_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, 's1_setup')
    recs = active_records(o, p, 0)
    wire_effects(o, p, [(recs[0], 0), (recs[1], 5)], [(recs[0], 8), (recs[1], 2)])
    _, snap = run_checked_step(o, p, 'apply', [2, 3], 0, 0, counts, digest, 's1_mismatched_player')
    if snap != [[1, 5], [8, 3]]:
        raise RuntimeError(f's1 unexpected pulse snapshot: {snap}')
    cleanup()

    # Scenario 2: Non-empty Namespace -> FIRST match only, NO local fallback, missing NS inserts empty key
    blocks = [prov_mod.named_block(
        'A',
        '<ModFlag Name="Icon" Namespace="NS" Player="Me"/>'
        '<ModFlag Name="Icon" Namespace="NS" Player="Enemy"/>'
        '<ModFlag Name="LocalOnly" Player="Me"/>'
        '<ApplyModEffect Name="Icon" Namespace="NS" Type="Pulse"/>'
        '<ApplyModEffect Name="LocalOnly" Namespace="NS" Type="Pulse"/>'
        '<ApplyModEffect Name="Icon" Namespace="NewNS" Type="Pulse"/>',
        '', '', 0, 1, 1, 0,
    )]
    init_scenario(blocks, seed=2, fight=1)
    wire_effects(o, p, [], [])
    run_checked_step(o, p, 'apply', [0, 1, 2], 0, 0, counts, digest, 's2_setup')
    recs = active_records(o, p, 0)
    wire_effects(o, p, [(recs[0], 0), (recs[2], 0)], [(recs[1], 0)])
    _, snap = run_checked_step(o, p, 'apply', [3], 0, 0, counts, digest, 's2_ns_first_only')
    if snap != [[1, 0], [0]] or o.effect_ns_lookups != 1 or o.effect_apply_calls != 1:
        raise RuntimeError(f's2 first-only failed: snap={snap} ns={o.effect_ns_lookups} apply={o.effect_apply_calls}')
    _, snap = run_checked_step(o, p, 'apply', [4], 0, 0, counts, digest, 's2_ns_no_local_fallback')
    if snap != [[1, 0], [0]] or o.effect_apply_calls != 0:
        raise RuntimeError(f's2 no-local-fallback failed: snap={snap} apply={o.effect_apply_calls}')
    state_out, snap = run_checked_step(o, p, 'apply', [5], 0, 0, counts, digest, 's2_ns_miss_inserts')
    if dict(state_out[0][2]).get('NewNS') != []:
        raise RuntimeError(f's2 missing NS key was not inserted: {state_out[0][2]}')
    cleanup()

    # Scenario 3: Fight==NULL inserts missing NS, tolerates NULL m->target (Player="Both"),
    # and no-Fight expiration leaves NS ref pulseable once Fight returns!
    blocks = [prov_mod.named_block(
        'A',
        '<ModFlag Name="RetainedNS" Namespace="KeepNS" Player="Me" Frames="1"/>'
        '<ModFlag Name="BothFlag" Player="Both"/>'
        '<ApplyModEffect Name="RetainedNS" Namespace="NoFightNS" Type="Pulse"/>'
        '<ApplyModEffect Name="BothFlag" Type="Pulse"/>'
        '<ApplyModEffect Name="RetainedNS" Namespace="KeepNS" Type="Pulse"/>',
        '', '', 0, 1, 1, 0,
    )]
    init_scenario(blocks, seed=3, fight=0)
    wire_effects(o, p, [], [])
    run_checked_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, 's3_setup_nofight')
    recs = active_records(o, p, 0)
    wire_effects(o, p, [(recs[0], 4)], [])
    state_out, snap = run_checked_step(o, p, 'apply', [2, 3, 4], 0, 0, counts, digest, 's3_nofight_apply')
    if dict(state_out[0][2]).get('NoFightNS') != [] or snap != [[4], []]:
        raise RuntimeError(f's3 no-fight behavior failed: ns={state_out[0][2]} snap={snap}')
    # Expire recs[0] while Fight==0 -> removed from local, stays in KeepNS!
    run_checked_step(o, p, 'tick', [], 0, 0, counts, digest, 's3_tick1_nofight')
    run_checked_step(o, p, 'tick', [], 0, 0, counts, digest, 's3_tick2_nofight_expire')
    # Turn Fight=1 back on -> KeepNS still holds recs[0], so Namespace="KeepNS" pulses it!
    o.put(0x4a902364, 0x10030000)
    p.set_fight(1)
    _, snap = run_checked_step(o, p, 'apply', [4], 0, 0, counts, digest, 's3_stale_ns_pulse_after_fight_on')
    if snap != [[5], []]:
        raise RuntimeError(f's3 stale NS ref did not pulse: {snap}')
    cleanup()

    # Scenario 4: Empty Name="" is exact match (NOT wildcard!)
    blocks = [prov_mod.named_block(
        'A',
        '<ModFlag Player="Me"/>'
        '<ModFlag Name="Icon" Player="Me"/>'
        '<ApplyModEffect Name="" Type="Pulse"/>'
        '<ApplyModEffect Type="Pulse"/>',
        '', '', 0, 1, 1, 0,
    )]
    init_scenario(blocks, seed=4, fight=1)
    wire_effects(o, p, [], [])
    run_checked_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, 's4_setup')
    recs = active_records(o, p, 0)
    wire_effects(o, p, [(recs[0], 0), (recs[1], 0)], [])
    _, snap = run_checked_step(o, p, 'apply', [2, 3], 0, 0, counts, digest, 's4_empty_exact')
    if snap != [[2, 0], []]:
        raise RuntimeError(f's4 empty name matched non-empty: {snap}')
    cleanup()

    # Scenario 5: Non-Pulse types reach 4a3f681c with zero pulse writes
    blocks = [prov_mod.named_block(
        'A',
        '<ModFlag Name="Icon" Player="Me"/>'
        '<ApplyModEffect Name="Icon"/>'
        '<ApplyModEffect Name="Icon" Type=""/>'
        '<ApplyModEffect Name="Icon" Type="pulse"/>'
        '<ApplyModEffect Name="Icon" Type="PULSE"/>'
        '<ApplyModEffect Name="Icon" Type="Fade"/>',
        '', '', 0, 1, 1, 0,
    )]
    init_scenario(blocks, seed=5, fight=1)
    wire_effects(o, p, [], [])
    run_checked_step(o, p, 'apply', [0], 0, 0, counts, digest, 's5_setup')
    recs = active_records(o, p, 0)
    wire_effects(o, p, [(recs[0], 11)], [])
    _, snap = run_checked_step(o, p, 'apply', [1, 2, 3, 4, 5], 0, 0, counts, digest, 's5_non_pulse')
    if snap != [[11], []] or o.effect_apply_calls != 5 or len(o.effect_writes) != 0:
        raise RuntimeError(f's5 non-pulse mismatch: snap={snap} apply={o.effect_apply_calls} writes={o.effect_writes}')
    cleanup()

    # Scenario 6: NULL panel holders, NULL icon panels, and uint32 0xffffffff wrap-around
    for sub_i, (ph, eh, pp, ep) in enumerate((
        (False, True, True, True),
        (True, False, True, True),
        (True, True, False, True),
        (True, True, True, False),
        (True, True, True, True),
    )):
        blocks = [prov_mod.named_block(
            'A',
            '<ModFlag Name="Icon" Player="Me"/>'
            '<ModFlag Name="Icon" Player="Enemy"/>'
            '<ApplyModEffect Name="Icon" Type="Pulse"/>'
            '<ApplyModEffect Name="Icon" Type="Pulse"/>',
            '', '', 0, 1, 1, 0,
        )]
        init_scenario(blocks, seed=6 + sub_i, fight=1)
        wire_effects(o, p, [], [])
        run_checked_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, f's6_{sub_i}_setup')
        recs = active_records(o, p, 0)
        wire_effects(
            o, p,
            [(recs[0], 0xffffffff)], [(recs[1], 0xfffffffe)],
            player_holder=ph, enemy_holder=eh, player_panel=pp, enemy_panel=ep,
        )
        _, snap = run_checked_step(o, p, 'apply', [2, 3], 0, 0, counts, digest, f's6_{sub_i}_pulse')
        if sub_i == 4 and snap != [[1], [0]]:
            raise RuntimeError(f's6 uint32 wrap mismatch: {snap}')
        cleanup()

    # Scenario 7: Same-batch ClearMods before ApplyModEffect (with base Frames expression!) + ModExpires response
    blocks = [
        prov_mod.named_block(
            'A',
            '<ModFlag Name="Icon" Namespace="NS" Player="Me"/>'
            '<ClearMods Name="Icon" Namespace="NS"/>'
            '<ApplyModEffect Name="Icon" Type="Pulse" Frames="?Variable[EffectStep]+2"/>',
            '', '', 0, 1, 1, 0,
        ),
        prov_mod.named_block(
            'OnExp',
            '<ApplyModEffect Name="Icon" Type="Pulse"/><ApplyModEffect Name="Icon" Namespace="NS" Type="Pulse"/>',
            '<ModExpires Name="Icon" Namespace="NS"/>',
            '', 0, 1, 1, 1 << 11,
        ),
    ]
    init_scenario(blocks, seed=1, fight=1)
    wire_effects(o, p, [], [])
    run_checked_step(o, p, 'apply', [0], 0, 0, counts, digest, 's7_setup')
    recs = active_records(o, p, 0)
    wire_effects(o, p, [(recs[0], 10)], [])
    _, snap = run_checked_step(o, p, 'apply', [1, 2], 0, 0, counts, digest, 's7_clear_then_apply')
    if snap != [[11], []] or len(o.delivery_trace) != 1:
        raise RuntimeError(f's7 clear-then-apply failed: snap={snap} deliveries={o.delivery_trace}')
    cleanup()

    # Scenario 8: Nested ModExpires -> Provoke -> ApplyModEffect (local + Namespace)
    blocks = [
        prov_mod.named_block(
            'A',
            '<ModFlag Name="Anchor" Player="Me"/>'
            '<ModFlag Name="Icon" Namespace="NS" Player="Enemy"/>'
            '<ModFlag Name="TriggerMod" Player="Me" Frames="1"/>',
            '', '', 0, 1, 1, 0,
        ),
        prov_mod.named_block(
            'OnExp',
            '<Provoke Trigger="PulseSlave"/>',
            '<ModExpires Name="TriggerMod"/>',
            '', 0, 1, 1, 1 << 11,
        ),
        prov_mod.named_block(
            'PulseSlave',
            '<ApplyModEffect Name="Anchor" Type="Pulse"/><ApplyModEffect Name="Icon" Namespace="NS" Type="Pulse"/>',
            '', '', 0, 1, 1, 0,
        ),
    ]
    init_scenario(blocks, seed=2, fight=1)
    wire_effects(o, p, [], [])
    run_checked_step(o, p, 'apply', [0, 1, 2], 0, 0, counts, digest, 's8_setup')
    recs = active_records(o, p, 0)
    wire_effects(o, p, [(recs[0], 2)], [(recs[1], 5)])
    run_checked_step(o, p, 'tick', [], 0, 0, counts, digest, 's8_tick1')
    _, snap = run_checked_step(o, p, 'tick', [], 0, 0, counts, digest, 's8_tick2_nested_provoke')
    if snap != [[3], [6]]:
        raise RuntimeError(f's8 nested Provoke ApplyModEffect failed: {snap}')
    cleanup()


def explicit_removal_suite(o, p, counts, digest):
    """Explicit 0x4a700c34 case 0xb removal of a provided active ApplyModEffect record (retained=0 unchanged):
    reevaluates optional base Frames, never calls 4a6fed54/4a494d84, never writes pulse_count, never fires ModExpires.
    """
    blocks = [
        prov_mod.named_block(
            None,
            '<ApplyModEffect Name="Icon" Type="Pulse" Frames="?Variable[EffectStep]+4"/>'
            '<ApplyModEffect Name="Icon" Type="Pulse"/>',
            owner=0, identity=1,
        ),
        prov_mod.named_block(
            'OnExp',
            '<ModFlag Name="ShouldNotFire" Frames="2"/>',
            events='<ModExpires Name="Icon"/>',
            owner=0, identity=1, mask=1 << 11,
        ),
    ]
    o.build_fight(blocks)
    p.begin_fight(blocks, o.names)
    for idx, (op, fight, action_idx, target) in enumerate(itertools.product(('sweep', 'tick'), (0, 1), (0, 1), (0, 1))):
        v.setup_all_subsystems(o, p, blocks, idx % 2, registered_actors=[0, 1], fight=fight, fight_type=1)
        rec_o = 0x100c9000
        o.uc.mem_write(rec_o, bytes(56))
        o.put(rec_o, 1)
        o.put(rec_o + 4, 0x10040000 + (1 - target) * 0x1000)
        o.put(rec_o + 8, 0x10040000 + target * 0x1000)
        o.put(rec_o + 12, o.actions[action_idx])
        o.put(rec_o + 16, c.bits(5.0))
        o.put(rec_o + 20, 1)
        vec_o = 0x100c9100
        o.put(vec_o, rec_o)
        o.put(o.state + 16, vec_o)
        o.put(o.state + 20, vec_o + 4)
        o.put(o.state + 24, vec_o + 64)
        name_vec_o = 0x100c9180
        o.put(name_vec_o, o.actions[action_idx] + 28)
        o.put(o.state + 28, name_vec_o)
        o.put(o.state + 32, name_vec_o + 4)
        o.put(o.state + 36, name_vec_o + 64)
        o.records[rec_o] = o.next_id
        o.next_id += 1

        rec_nat = p.hold(m.Record(C.addressof(p.data[action_idx]), 1, 1 - target, target, c.bits(5.0), 1))
        rec_arm = p.words([p.data_arm[action_idx], 1, 1 - target, target, c.bits(5.0), 1])
        C.cast(p.state.records, C.POINTER(C.c_void_p))[0] = C.addressof(rec_nat)
        p.state.count = 1
        p.perk_states[0].active.count = 1
        p.arm.uc.mem_write(p.arm.read32(p.state_arm), struct.pack('<I', rec_arm))
        p.arm.uc.mem_write(p.arm.read32(p.state_arm) + 4, struct.pack('<I', 0))
        p.arm.uc.mem_write(p.state_arm + 4, struct.pack('<I', 1))

        triple = (rec_o, C.addressof(rec_nat), rec_arm)
        wire_effects(o, p, [(triple, 12)], [(triple, 34)])

        oh = o.trace_applymodeffect()
        ph = p.trace_effects()
        try:
            exp = o.execute(op)
            act = p.execute(op)
        finally:
            for h in oh:
                o.uc.hook_del(h)
            if ph is not None:
                p.arm.uc.hook_del(ph)
        if (
            exp != act
            or o.effect_body_calls != 0
            or o.effect_apply_calls != 0
            or o.effect_writes != []
            or p.effect_writes != []
            or o.effects_snapshot() != [[12], [34]]
            or p.effects_snapshot(False) != [[12], [34]]
            or p.effects_snapshot(True) != [[12], [34]]
            or o.delivery_trace != []
            or p.delivery_trace != []
            or o.query_trace != p.query_trace
        ):
            raise RuntimeError(f'Explicit removal #{idx} mismatch: body={o.effect_body_calls} writes={o.effect_writes}')
        o_frames = o.read32(rec_o + 20)
        n_frames = int(rec_nat.frames)
        a_frames = p.arm.read32(rec_arm + 20)
        if not (o_frames == n_frames == a_frames):
            raise RuntimeError(f'Explicit removal Frames mismatch: {o_frames}/{n_frames}/{a_frames}')
        counts['explicit_removal_cases'] += 1
        counts['removal_query_boundaries'] += len(o.query_trace)
        digest.update(json.dumps(['explicit', idx, op, fight, action_idx, target, o_frames, act, o.query_trace]).encode())
    for trig in o.triggers:
        o.call(0x4a6f8e18, trig)
        counts['destructors'] += 1


def directed_nodes():
    specs = [
        dict(Name='Icon', Type='Pulse', Namespace='NS', Player='Me', Frames='1'),
        dict(Name='Icon', Type='Pulse', Namespace='NS', Player='Enemy', Frames='?Variable[EffectStep]+1'),
        dict(Name='Icon', Type='Pulse', Player='Both', Frames='2'),
        dict(Name='Icon', Type='Pulse', Namespace='MissNS', Player='Me'),
        dict(Name='Icon', Type='Fade', Player='Me'),
        dict(Name='Icon', Type='pulse', Player='Enemy'),
        dict(Name='Icon', Type='', Player='Me'),
        dict(Name='', Type='Pulse', Player='Me'),
        dict(Name='Icon', Player='Me', Frames=''),
        dict(Name='UnknownMod', Type='Pulse', Player='Me'),
    ]
    return [ET.Element('ApplyModEffect', row) for row in specs]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()

    o = OriginalApplyModEffect()
    p = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        source_action_records=0,
        directed_cases=0,
        cases=0,
        phases=0,
        parser_cases=0,
        semantics_cases=0,
        semantics_phases=0,
        semantics_body_calls=0,
        semantics_ns_lookups=0,
        semantics_apply_calls=0,
        semantics_writes=0,
        semantics_deliveries=0,
        explicit_removal_cases=0,
        removal_query_boundaries=0,
        effect_body_calls=0,
        effect_ns_lookups=0,
        effect_apply_calls=0,
        ordered_writes=0,
        primary_body_calls=0,
        source_body_calls=0,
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
        print(f'ApplyModEffect parser suite OK: {counts["parser_cases"]} cases', flush=True)

    corpus = []
    if not args.smoke:
        o_cache = OriginalApplyModEffect()
        o_cache.prepare(paths[1].read_bytes())
        o_cache.load_cache()
        corpus = [
            n
            for ts in o_cache.loaded_triggers.values()
            for t in ts
            for n in s.element(t).findall('Actions/ApplyModEffect')
        ]
        if len(corpus) != 57:
            raise RuntimeError(f'Unexpected source ApplyModEffect count: {len(corpus)}')
    o = OriginalApplyModEffect(paths[3].read_bytes())

    semantics_suite(o, p, counts, digest)
    print(
        f'ApplyModEffect semantics OK: {counts["semantics_cases"]} cases / '
        f'{counts["semantics_phases"]} phases / {counts["semantics_writes"]} writes',
        flush=True,
    )

    explicit_removal_suite(o, p, counts, digest)
    print(f'ApplyModEffect explicit removal OK: {counts["explicit_removal_cases"]} cases', flush=True)

    directed = directed_nodes()
    counts['source_action_records'] = len(corpus)
    counts['directed_cases'] = len(directed)
    all_nodes = corpus + (directed[:4] if args.smoke else directed)

    # Composed suite: ALL 57 intact source ApplyModEffect records + directed records across all 20 supported kinds!
    for index, node in enumerate(all_nodes):
        is_source = index < len(corpus)
        primary = prov_mod.named_block(
            'Primary',
            # Action 0..2: retained anchors (Me Icon in NS, Enemy Icon in NS, empty-named Me anchor)
            '<ModFlag Name="Icon" Namespace="NS" Player="Me"/>'
            '<ModFlag Name="Icon" Namespace="NS" Player="Enemy"/>'
            '<ModFlag Name="" Player="Me"/>'
            # Action 3: the intact source or directed ApplyModEffect record!
            + ET.tostring(node, encoding='unicode')
            # Actions 4..21: remaining 18 supported Action kinds!
            + '<ModHealthChange Name="Regen" Player="Me" PerFrameValue="6" Frames="1"/>'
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
            + '<SetVariable Name="HPNow" Value="?PlayerParameter[Me].Health"/>'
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
            '<ApplyModEffect Name="Icon" Type="Pulse"/><ModFlag Name="SlaveDone" Frames="2"/>',
            '',
            '<Health Player="Me" Min="1" Max="100"/>',
            owner=0,
            identity=1,
            enabled=1,
            mask=0,
        )
        response = prov_mod.named_block(
            'OnAttrExpire',
            '<ApplyModEffect Name="Icon" Namespace="NS" Type="Pulse"/><ClearMods Name="NestedAnchor"/>',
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
            raise RuntimeError(f'ApplyModEffect composed #{index} payload differs:\n{want}\n{got}')

        # 2 variants per source record (57*2=114), 4 variants per directed record (10*4=40)
        n_variants = 2 if (args.smoke or is_source) else 4
        for j in range(n_variants):
            fight_type = 0 if j == 3 else 1
            v.setup_all_subsystems(o, p, blocks, j, registered_actors=[0, 1], fight=1, fight_type=fight_type)
            wire_effects(o, p, [], [])

            def check(op, indices=(), count_primary=False):
                oh = o.trace_applymodeffect()
                ph_h = p.trace_health()
                ph_e = p.trace_effects()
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
                    raise RuntimeError(f'ApplyModEffect case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh + [orh] + ch:
                        o.uc.hook_del(h)
                    for h in (ph_h, prh, dh):
                        p.arm.uc.hook_del(h)
                    if ph_e is not None:
                        p.arm.uc.hook_del(ph_e)

                osnap_fx = o.effects_snapshot()
                pnat_fx = p.effects_snapshot(False)
                parm_fx = p.effects_snapshot(True)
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
                    or osnap_fx != pnat_fx
                    or osnap_fx != parm_fx
                    or o.effect_writes != p.effect_writes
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
                        f'ApplyModEffect composed {index}/{j}/{op} mismatch!\n'
                        f'  orig_fx={osnap_fx} writes={o.effect_writes}\n'
                        f'  nat_fx ={pnat_fx}\n'
                        f'  arm_fx ={parm_fx} writes={p.effect_writes}\n'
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
                counts['effect_body_calls'] += o.effect_body_calls
                counts['effect_ns_lookups'] += o.effect_ns_lookups
                counts['effect_apply_calls'] += o.effect_apply_calls
                counts['ordered_writes'] += len(o.effect_writes)
                if count_primary:
                    counts['primary_body_calls'] += 1
                    if is_source:
                        counts['source_body_calls'] += 1
                counts['deliveries'] += len(o.delivery_trace)
                counts['nested_phases'] += int(peak[0] > 1)
                counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                counts['no_fight_phases'] += int(not p.runtime.fight_present)
                digest.update(json.dumps([
                    index, j, op, actual, osnap_fx, o.effect_writes, osnap_h, o.health_writes,
                    o_extra, o.tactics_snapshot(), o.visibility_snapshot(), osnap_b,
                    random, usage, o.query_trace, o.program_runs, o.delivery_trace,
                ]).encode())

            # Phase 0: Install the 3 retained anchor modifiers (Icon Me, Icon Enemy, "" Me)
            check('apply', [0, 1, 2])
            recs = active_records(o, p, 0)
            # Wire real HUD icons to the 3 live ModRecord pointers (including duplicate on player panel!)
            wire_effects(
                o, p,
                [(recs[0], 0), (recs[2], 10), (recs[0], 100)],
                [(recs[1], 0), (recs[0], 50)],
            )
            # Phase 1: Execute the intact source/directed ApplyModEffect action by itself
            check('apply', [3], count_primary=True)
            # Phase 2: Execute the full 20-kind composed batch (ApplyModEffect + all other 19 kinds!)
            check('apply', list(range(3, 23)), count_primary=True)
            # Phase 3: Tick (ModHealthChange + expiration + nested ModExpires/Provoke)
            check('tick')
            # Phase 4: Fight=0 ApplyModEffect + ModVariable (tests no-Fight namespace insert & safe skip)
            o.put(0x4a902364, 0)
            p.set_fight(0)
            check('apply', [3, 17], count_primary=True)
            check('tick')

        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 10 == 0 or index + 1 == len(all_nodes):
            print(f'ApplyModEffect composed {index + 1}/{len(all_nodes)}', flush=True)

    if (
        not counts['nested_phases']
        or not counts['effect_body_calls']
        or not counts['ordered_writes']
        or counts['start_calls'] != counts['setmodframes_calls']
    ):
        raise RuntimeError(f'Missing nested/body/writes/PerkStart assertions: {counts}')
    if args.smoke:
        print('PASS ApplyModEffect smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-applymodeffect-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_applymodeffect.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-applymodeffect.py',
        'tools/sf2_applymodeffect_oracle.py',
        'engine/tests/test_perk_applymodeffect.c',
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
            'real Perk factory 6e49d8, 0x54 allocation, 4a8edc18 vtable, destructors 4a6e37b0/4a6e3b78, parser 6e70ac (retained=0, exact Name into +0x1c/+0x44, exact Type=="Pulse" -> +0x50=1 else 0, independent Namespace/Player and optional base Frames +0x18)',
            'real 4a6ff11c case 0xb -> 4a6ff618 -> 4a6fed54: empty Namespace scans ALL exact-Name matches in state->active (empty Name matches only empty Name, sees same-batch ClearMods-marked records before sweep); non-empty Namespace calls 4a6fecc0 -> 4a6fe8f8 (inserting missing Namespace key even when Fight==NULL, no local fallback) and pulses ONLY the FIRST matching record',
            'real 4a494d84 -> 4a40b268 (Fight singleton gate) -> 4a40b214 -> 4a495b88(matched->target isPlayer raw low8 byte, ignoring ApplyModEffect Player/source/owner) -> 4a405fd0/4a405fd8 (hud +0x140 player / +0x144 enemy) -> 4a401fb8 (+0x174 icon panel) -> 4a3f681c (increments +0x160 uint32 wrap on EVERY icon with +0x128 == matched when effect_type == 1)',
            'real 4a700c34 case 0xb explicit removal (reevaluates base Frames with zero 4a6fed54/4a494d84/undo/ModExpires), zero statistics/PerkStart/notifications, all 57 intact source ApplyModEffect records + directed compositions across all 20 supported Action kinds, nested Provoke/ModExpires and Trigger destructors',
        ],
        fixtures=[
            'all 57 intact source ApplyModEffect Actions extracted from perks.xml via real cache/Set loader (52x Me + 5x Enemy) inside composed 20-kind scenarios (not full source Triggers with unsupported ModIcon stripped)',
            'real Fight+0x138->+0x12c->(+0x140/+0x144)->+0x174->+0x134..+0x138 HUD icon panels wired to real active ModRecord pointers and indexed Fight registrations',
            'stable capacity 128 active/name vectors and monotonic record pool',
        ],
        limitations=[
            '1 other Action kind (ModIcon), rating, full runtime destructors, constructors, forced caller and other observers remain',
            'HUD pulse visual animation/rendering of icon +0x160 on PICA200 remains',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-applymodeffect' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS ApplyModEffect', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
