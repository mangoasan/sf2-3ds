#!/usr/bin/env python3
"""Real ModIcon kind-1 parser (4a6e74a4), 4a6fd790 (PerkStart 4a6fd408 + icon_path/stack/show/ver + 4a494d50 -> 4a40b1b4 -> 4a401fa8/4a401fc8), explicit Cocos2d add boundary (4a3f7a20), real 4a3f6888 removal, and all 112 source records across all 21 supported Action kinds."""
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
from sf2_attack_assets import guest_string
from sf2_modicon_oracle import OriginalModIcon

spec = importlib.util.spec_from_file_location('mi_ame', ROOT / 'tools/verify-perk-applymodeffect.py')
ame = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ame)
v = ame.v
prov_mod = ame.prov_mod
m = ame.m
c = ame.c
e = ame.e
s = ame.s
U = ame.U
Text = ame.Text


class Portable(ame.Portable):
    def __init__(self, hard):
        super().__init__(hard)
        self.native.sf2_perk_xml_bool.argtypes = [Text, C.c_void_p]
        self.native.sf2_perk_mod_icon_apply.argtypes = [
            C.c_void_p, C.c_void_p, C.c_size_t, U, C.c_void_p, U,
        ]

    def set_perk_icon_paths(self, icon_dir, default_icon):
        td, dw = self.text(icon_dir)
        ti, iw = self.text(default_icon)
        for d, p in zip(self.data, self.data_arm):
            d.perk_icon_dir = td
            d.perk_default_icon = ti
            self.arm.uc.mem_write(p + 216, struct.pack('<4I', *dw, *iw))

    def setup_icon_panels(self, player_icons, enemy_icons, player_panel=True, enemy_panel=True):
        """Wire Sf2PerkModEffects with full Sf2PerkIcon + Sf2PerkIconAdd handoff buffers.

        Each icon entry is ((nat_rec_ptr, arm_rec_ptr), pulse_count, active, fading).
        """
        self.effect_panels_nat = [None, None]
        self.effect_icons_nat = [[], []]
        self.effect_icons_arm = [[], []]
        self.effect_pulse_map = {}
        self.icon_flag_map = {}
        self.icon_panel_arm = [0, 0]
        self.icon_adds_nat = [None, None]
        self.icon_adds_arm = [0, 0]

        panel_ptrs_nat = [0, 0]
        panel_ptrs_arm = [0, 0]
        add_cap = 32
        path_cap = 4096

        for side, (icons, enabled) in enumerate(((player_icons, player_panel), (enemy_icons, enemy_panel))):
            if not enabled:
                continue
            arr = self.hold((ame.Icon * max(len(icons), 1))())
            aw = []
            for idx, ((nat_rec, arm_rec), pulse, active, fading) in enumerate(icons):
                arr[idx] = ame.Icon(nat_rec, pulse & 0xffffffff, active & 255, fading & 255)
                aw += [arm_rec & 0xffffffff, pulse & 0xffffffff, active & 255, fading & 255]
            arr_arm = self.words(aw) if aw else self.alloc(bytes(16))
            for idx in range(len(icons)):
                base = arr_arm + 16 * idx
                self.effect_icons_nat[side].append(arr)
                self.effect_icons_arm[side].append(base)
                self.effect_pulse_map[base + 4] = [side, idx]
                self.icon_flag_map[base + 8] = [side, idx, 'active']
                self.icon_flag_map[base + 12] = [side, idx, 'fading']
            adds_nat = self.hold((ame.IconAdd * add_cap)())
            adds_arm = self.alloc(bytes(28 * add_cap))
            pbuf_nat = self.hold(C.create_string_buffer(path_cap))
            pbuf_arm = self.alloc(bytes(path_cap))
            panel = self.hold(ame.IconPanel(
                C.addressof(arr), len(icons), max(len(icons), 1),
                C.addressof(adds_nat), 0, add_cap,
                C.addressof(pbuf_nat), 0, path_cap,
            ))
            panel_arm = self.words([
                arr_arm, len(icons), max(len(icons), 1),
                adds_arm, 0, add_cap,
                pbuf_arm, 0, path_cap,
            ])
            self.effect_panels_nat[side] = (panel, arr, len(icons))
            self.icon_panel_arm[side] = panel_arm
            self.icon_adds_nat[side] = (panel, adds_nat)
            self.icon_adds_arm[side] = adds_arm
            panel_ptrs_nat[side] = C.addressof(panel)
            panel_ptrs_arm[side] = panel_arm

        self.effects_nat = self.hold(ame.Effects(panel_ptrs_nat[0], panel_ptrs_nat[1]))
        self.effects_arm = self.words(panel_ptrs_arm)
        self.runtime.effects = C.addressof(self.effects_nat)
        self.arm.uc.mem_write(self.runtime_arm + 100, struct.pack('<I', self.effects_arm))

    def icon_state_snapshot(self, arm=False):
        out = [[], []]
        if arm:
            for side in (0, 1):
                for p in self.effect_icons_arm[side]:
                    out[side].append([
                        self.arm.read32(p + 4),
                        self.arm.read32(p + 8),
                        self.arm.read32(p + 12),
                    ])
            return out
        for side in (0, 1):
            info = self.effect_panels_nat[side]
            if info is not None:
                _, arr, count = info
                out[side] = [[int(arr[i].pulse_count), int(arr[i].active), int(arr[i].fading)] for i in range(count)]
        return out

    def icon_adds_snapshot(self, arm=False):
        """Return [[side, rec_id, icon_path, stack, show_expiration, expiration_ver], ...] per side."""
        out = [[], []]
        if arm:
            def at(ptr):
                ln = self.arm.read32(ptr + 4)
                return bytes(self.arm.uc.mem_read(self.arm.read32(ptr), ln)).decode() if ln else ''
            for side in (0, 1):
                pa = self.icon_panel_arm[side]
                if not pa:
                    continue
                cnt = self.arm.read32(pa + 16)
                base = self.icon_adds_arm[side]
                for i in range(cnt):
                    ep = base + 28 * i
                    rec_ptr = self.arm.read32(ep)
                    out[side].append([
                        side,
                        rec_ptr,
                        at(ep + 4),
                        at(ep + 12),
                        self.arm.read32(ep + 20),
                        self.arm.read32(ep + 24),
                    ])
            return out

        def nt(t):
            return C.string_at(t.data, t.length).decode() if t.length else ''

        for side in (0, 1):
            info = self.icon_adds_nat[side]
            if info is None:
                continue
            panel, adds = info
            for i in range(panel.add_count):
                a = adds[i]
                out[side].append([
                    side,
                    int(a.record or 0),
                    nt(a.icon_path),
                    nt(a.stack),
                    int(a.show_expiration),
                    int(a.expiration_ver),
                ])
        return out

    def trace_icon_writes(self):
        self.effect_writes = []
        self.modicon_remove_writes = []
        addrs = list(self.effect_pulse_map) + list(self.icon_flag_map)
        if not addrs:
            return None
        lo = min(addrs)
        hi = max(addrs) + 3

        def on_write(uc, access, address, size, value, context):
            pk = self.effect_pulse_map.get(address)
            if pk is not None:
                self.effect_writes.append(pk + [value & 0xffffffff])
                return
            fk = self.icon_flag_map.get(address)
            if fk is not None:
                self.modicon_remove_writes.append(fk + [value & 255])

        return self.arm.uc.hook_add(UC_HOOK_MEM_WRITE, on_write, begin=lo, end=hi)


def norm_adds(adds_by_side):
    """Compare add handoffs ignoring raw pointer address (pointer identity checked separately)."""
    return [[[row[0], row[2], row[3], row[4], row[5]] for row in side_rows] for side_rows in adds_by_side]


def wire_icon_panels(o, p, player_specs, enemy_specs, player_holder=True, enemy_holder=True, player_panel=True, enemy_panel=True):
    """Setup identical HUD icon panels on Original, Native C, and ARM11.

    Each spec is (triple_or_None, pulse, active, fading).
    """
    o_p = [(0x103df000 + 0x10 * i if t is None else t[0], pu, ac, fa) for i, (t, pu, ac, fa) in enumerate(player_specs)]
    o_e = [(0x103df800 + 0x10 * i if t is None else t[0], pu, ac, fa) for i, (t, pu, ac, fa) in enumerate(enemy_specs)]
    c_p = [((0x1110 + 0x10 * i, 0x103df000 + 0x10 * i) if t is None else (t[1], t[2]), pu, ac, fa) for i, (t, pu, ac, fa) in enumerate(player_specs)]
    c_e = [((0x2110 + 0x10 * i, 0x103df800 + 0x10 * i) if t is None else (t[1], t[2]), pu, ac, fa) for i, (t, pu, ac, fa) in enumerate(enemy_specs)]
    o.setup_icon_panels(o_p, o_e, player_holder=player_holder, enemy_holder=enemy_holder, player_panel=player_panel, enemy_panel=enemy_panel)
    p.setup_icon_panels(c_p, c_e, player_panel=(player_holder and player_panel), enemy_panel=(enemy_holder and enemy_panel))


def parser_nodes():
    bool_vals = [
        None, '', '0', '1', '2', '1abc', 't', 'true', 'T', 'TRUE', 'y', 'yes', 'Y', 'YES',
        'f', 'false', 'F', 'n', 'no', 'N', ' 1', ' t', '+1', '-1', 'x',
    ]
    int_vals = [
        None, '', '0', '1', '-1', '42', '0x10', '-0x10', '+0x10', '010',
        '2147483647', '-2147483648', '999999999999', '-999999999999', '1.9', 'abc', '  -7xyz',
    ]
    images = [None, '', 'EnchantmentFrenzy_Blue', 'IconAvenger_Blue', 'Long_Image_Name_0123456789']
    stacks = [None, '', 'StackA', 'Long_Stack_Name_0123456789']
    for b in bool_vals:
        attrs = {'Name': 'Icon'}
        if b is not None:
            attrs['ShowExpiration'] = b
        yield ET.Element('ModIcon', attrs)
    for iv in int_vals:
        attrs = {'Name': 'Icon'}
        if iv is not None:
            attrs['ExpirationVer'] = iv
        yield ET.Element('ModIcon', attrs)
    for im in images:
        attrs = {'Name': 'Icon'}
        if im is not None:
            attrs['Image'] = im
        yield ET.Element('ModIcon', attrs)
    for st in stacks:
        attrs = {'Name': 'Icon'}
        if st is not None:
            attrs['Stack'] = st
        yield ET.Element('ModIcon', attrs)
    yield ET.Element('ModIcon')
    yield ET.Element('ModIcon', Name='Icon', Namespace='NS', Player='Enemy', Frames='5', Image='TestImg', Stack='S1', ShowExpiration='1', ExpirationVer='2')
    yield ET.Element('ModIcon', Name='', Namespace='', Player='Both', Frames='', Image='', Stack='', ShowExpiration='', ExpirationVer='')
    yield ET.Element('ModIcon', Name='Icon', Frames='?Variable[EffectStep]+1', Image='TestImg', ShowExpiration='yes', ExpirationVer='-3')


def parser_suite(o, p, counts, digest):
    for raw_xml in (
        '<ModIcon image="low" Image="High" stack="s0" Stack="S1" showexpiration="1" ShowExpiration="0" expirationver="9" ExpirationVer="3" />',
        '<ModIcon image="low" stack="s0" showexpiration="1" expirationver="9" Other="x" />',
    ):
        blocks = [e.block(raw_xml)]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'ModIcon raw parser {raw_xml}: {want}/{got}')
        if 0x64 not in o.allocations:
            raise RuntimeError('Real ModIcon 0x64 allocation missing')
        counts['parser_cases'] += 1
        counts['parser_bool_getters'] += o.modicon_bool_getters
        counts['parser_int_getters'] += o.modicon_int_getters
        digest.update(json.dumps(['parser_raw', raw_xml, want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    # Duplicate exact attribute priority verified directly on pugixml + C/ARM11 sf2_perk_mod_payload.
    for raw_tag, attr_list, expected in (
        ('<ModIcon Image="First" Image="Second" Stack="A" Stack="B" ShowExpiration="1" ShowExpiration="0" ExpirationVer="7" ExpirationVer="2" />',
         [('Image', 'First'), ('Image', 'Second'), ('Stack', 'A'), ('Stack', 'B'), ('ShowExpiration', '1'), ('ShowExpiration', '0'), ('ExpirationVer', '7'), ('ExpirationVer', '2')],
         ('First', 'A', 1, 7)),
        ('<ModIcon Image="" Image="Second" ShowExpiration="0" ShowExpiration="1" ExpirationVer="-5" ExpirationVer="9" />',
         [('Image', ''), ('Image', 'Second'), ('ShowExpiration', '0'), ('ShowExpiration', '1'), ('ExpirationVer', '-5'), ('ExpirationVer', '9')],
         ('', '', 0, 0xfffffffb)),
    ):
        o.rewind()
        o.string(0x10070000 + 0x60, 'OwnerPerk')
        o.put(0x10070000 + 0x20, 77)
        doc = o.parse_document(f'<Trigger><Actions>{raw_tag}</Actions></Trigger>'.encode(), 0x10022000)
        o.trigger = 0x10071000
        o.call(0x4a6f8d88, o.trigger)
        o.put(o.trigger, 0x10070000)
        o.call(0x4a6f93d4, o.trigger, o.read32(o.child(doc, 'Trigger')))
        ap = o.read32(o.read32(o.trigger + 40))
        orig = (guest_string(o, ap + 0x44), guest_string(o, ap + 0x50), o.uc.mem_read(ap + 0x5c, 1)[0], o.read32(ap + 0x60))
        if orig != expected or 0x64 not in o.allocations:
            raise RuntimeError(f'Dup-attr pugixml mismatch for {raw_tag}: {orig} != {expected}')
        p.keep = []
        p.cursor = 0x10400000
        req = m.Request()
        words = []
        for key, val in [('tag', 'ModIcon'), ('player', ''), ('name', ''), ('namespace_name', ''), ('frames', '')]:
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
        def nt(t): return C.string_at(t.data, t.length).decode() if t.length else ''
        def at(ptr):
            ln = p.arm.read32(ptr + 4)
            return bytes(p.arm.uc.mem_read(p.arm.read32(ptr), ln)).decode() if ln else ''
        c_nat = (nt(payload.icon_image), nt(payload.icon_stack), payload.icon_show_expiration, payload.icon_expiration_ver)
        c_arm = (at(pp + 144), at(pp + 152), p.arm.read32(pp + 160), p.arm.read32(pp + 164))
        if st_n or st_a or c_nat != orig or c_arm != orig:
            raise RuntimeError(f'Dup-attr C/ARM mismatch for {raw_tag}: {orig}/{c_nat}/{c_arm}')
        counts['parser_cases'] += 1
        counts['parser_bool_getters'] += 1
        counts['parser_int_getters'] += 1
        digest.update(json.dumps(['parser_dup', raw_tag, list(orig)]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    for node in parser_nodes():
        xml_str = ET.tostring(node, encoding='unicode')
        blocks = [e.block(xml_str)]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'ModIcon parser {xml_str}: {want}/{got}')
        if 0x64 not in o.allocations:
            raise RuntimeError('Real ModIcon 0x64 allocation missing')
        counts['parser_cases'] += 1
        counts['parser_bool_getters'] += o.modicon_bool_getters
        counts['parser_int_getters'] += o.modicon_int_getters
        digest.update(json.dumps(['parser', xml_str, want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1


def run_step(o, p, op, indices, incoming, source, counts, digest, tag, o_adds_accum, expect_perkstart=True):
    oh = o.trace_modicon()
    ph = p.trace_icon_writes()
    ps_calls = []

    def on_ps(uc, pc, sz, ctx):
        ps_calls.append(pc)

    psh = [
        o.uc.hook_add(UC_HOOK_CODE, on_ps, begin=pc, end=pc)
        for pc in (0x4a6fd408, 0x4a6fefe4, 0x4a6fc970)
    ]
    try:
        expected = o.execute(op, list(indices), incoming, source)
        actual = p.execute(op, list(indices), incoming, source)
    finally:
        for h in oh + psh:
            o.uc.hook_del(h)
        if ph is not None:
            p.arm.uc.hook_del(ph)
    if ps_calls.count(0x4a6fc970):
        raise RuntimeError(f'{tag}: ModIcon unexpectedly called statistics 0x4a6fc970')
    if expect_perkstart and ps_calls.count(0x4a6fd408) != o.modicon_apply_calls + ps_calls.count(0x4a6fefe4):
        raise RuntimeError(f'{tag}: PerkStart call count mismatch: {ps_calls.count(0x4a6fd408)} vs apply={o.modicon_apply_calls} smf={ps_calls.count(0x4a6fefe4)}')
    for row in o.modicon_adds:
        o_adds_accum[row[0]].append(row)
    osnap = o.icon_state_snapshot()
    pnat = p.icon_state_snapshot(False)
    parm = p.icon_state_snapshot(True)
    an_o = norm_adds(o_adds_accum)
    an_n = norm_adds(p.icon_adds_snapshot(False))
    an_a = norm_adds(p.icon_adds_snapshot(True))
    usage = o.usage_snapshot()
    if (
        expected != actual
        or osnap != pnat
        or osnap != parm
        or an_o != an_n
        or an_o != an_a
        or o.effect_writes != p.effect_writes
        or o.modicon_remove_writes != p.modicon_remove_writes
        or usage != p.usage_snapshot(False)
        or usage != p.usage_snapshot(True)
        or o.query_trace != p.query_trace
        or o.delivery_trace != p.delivery_trace
    ):
        raise RuntimeError(
            f'{tag} mismatch:\n'
            f'  orig_state={osnap} rm_w={o.modicon_remove_writes} fx_w={o.effect_writes}\n'
            f'  nat_state ={pnat}\n'
            f'  arm_state ={parm} rm_w={p.modicon_remove_writes} fx_w={p.effect_writes}\n'
            f'  adds_o={an_o}\n  adds_n={an_n}\n  adds_a={an_a}\n'
            f'  usage={usage}/{p.usage_snapshot(False)}/{p.usage_snapshot(True)}\n'
            f'  state={expected}/{actual}'
        )
    counts['semantics_phases'] += 1
    counts['semantics_apply_calls'] += o.modicon_apply_calls
    counts['semantics_remove_calls'] += o.modicon_remove_calls
    counts['semantics_add_handoffs'] += len(o.modicon_adds)
    counts['semantics_remove_writes'] += len(o.modicon_remove_writes)
    counts['semantics_deliveries'] += len(o.delivery_trace)
    digest.update(json.dumps([
        tag, actual, osnap, an_o, o.effect_writes, o.modicon_remove_writes,
        usage, o.delivery_trace, o.query_trace,
    ]).encode())
    return expected, osnap


def semantics_suite(o, p, counts, digest):
    """Targeted ModIcon ARM invariants:
    0. Default icon path (+0x48 when Image empty) vs explicit Image (+0x3c + Image + ".png"),
       exact Stack/ShowExpiration/ExpirationVer, and PerkStart decrement + consumable use on apply.
    1. Empty parent icon_dir ("") and empty default_icon ("") (e.g. PERK_BEGINNER).
    2. Real 4a3f6888 removal on expiration & ClearMods: writes active=0, fading=1 ONLY on the
       FIRST matching icon (duplicate #2 untouched!), does NOT call 4a6fd408, delivers ModExpires.
    3. Raw isPlayer low8 routing (0x101 -> player, 0x100 -> enemy) and independent owner/target/source.
    4. Zero-interception NULL HUD holders & NULL icon panels (holder+0x170 vs holder+0x174!).
    5. Zero-interception Fight==0: skips PerkStart (no-Fight diagnostic), tolerates Player="Both",
       retains in local+Namespace, expires locally preserving Namespace ref without 4a3f6888/ModExpires.
    6. Live ModIcon -> ApplyModEffect (pulse +0x160) -> SetModFrames (extends + PerkStart) ->
       ClearMods (4a3f6888 active=0,fading=1) -> ModExpires reapply cycle!
    7. Provoke -> ModIcon (dynamic PerkState on Player="Enemy") and timer stale tail.
    """
    def init_sc(blocks, seed=0, fight=1, is_players=(1, 0), icon_dir='image/skills/', default_icon='image/skills/IconAvenger.png', result_present=1, flag=1):
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'ModIcon semantics parser mismatch:\n{want}\n{got}')
        actors, f = m.fields(seed)
        f['actors'][0]['is_player'] = is_players[0]
        f['actors'][1]['is_player'] = is_players[1]
        f['starts'] = [['OwnerPerk', 10]]
        f['account'] = [['OwnerPerk', 12]]
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        o.setup_usage(f, flag, result_present, 321, fight)
        p.setup_usage(f, flag, result_present, 321, fight)
        o.put(0x4a902364, 0x10030000 if fight else 0)
        p.set_fight(fight)
        reg = o.setup_provoke(blocks, registered_actors=[0, 1])
        p.setup_provoke(blocks, registered_actors=reg)
        o.set_perk_icon_paths(icon_dir, default_icon)
        p.set_perk_icon_paths(icon_dir, default_icon)
        return [[], []]

    def cleanup():
        counts['semantics_cases'] += 1
        for tr in o.triggers:
            o.call(0x4a6f8e18, tr)
            counts['destructors'] += 1

    # Scenario 0: Default icon vs explicit Image + Stack/ShowExpiration/ExpirationVer + PerkStart
    blocks = [prov_mod.named_block(
        'A',
        '<ModIcon Name="DefIcon" Namespace="NS" Player="Me" Frames="2" Stack="Stk1" ShowExpiration="true" ExpirationVer="2"/>'
        '<ModIcon Name="ImgIcon" Player="Enemy" Frames="3" Image="EnchantmentStun_Red" ShowExpiration="0" ExpirationVer="-1"/>',
        '', '', 0, 1, 1, 0,
    )]
    acc = init_sc(blocks, seed=0, fight=1)
    wire_icon_panels(o, p, [], [])
    run_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, 's0_paths_and_perkstart', acc)
    if norm_adds(acc) != [
        [[0, 'image/skills/IconAvenger.png', 'Stk1', 1, 2]],
        [[1, 'image/skills/EnchantmentStun_Red.png', '', 0, 0xffffffff]],
    ]:
        raise RuntimeError(f's0 add handoffs mismatch: {norm_adds(acc)}')
    if o.usage_snapshot() != [[['OwnerPerk', 8]], [[77, 321], [77, 321]]]:
        raise RuntimeError(f's0 PerkStart usage mismatch: {o.usage_snapshot()}')
    cleanup()

    # Scenario 1: Empty icon_dir and empty default_icon
    blocks = [prov_mod.named_block(
        'A',
        '<ModIcon Name="EmptyDef" Player="Me"/>'
        '<ModIcon Name="NoDirImg" Player="Me" Image="RawName"/>',
        '', '', 0, 1, 1, 0,
    )]
    acc = init_sc(blocks, seed=1, fight=1, icon_dir='', default_icon='')
    wire_icon_panels(o, p, [], [])
    run_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, 's1_empty_dir_and_default', acc)
    if norm_adds(acc) != [[[0, '', '', 0, 0], [0, 'RawName.png', '', 0, 0]], []]:
        raise RuntimeError(f's1 empty dir mismatch: {norm_adds(acc)}')
    cleanup()

    # Scenario 2: Real 4a3f6888 removal (first-match only, no PerkStart on undo, fires ModExpires)
    blocks = [
        prov_mod.named_block(
            'A',
            '<ModIcon Name="IconA" Namespace="NS" Player="Me" Frames="1" Image="IconAvenger_Blue"/>'
            '<ModIcon Name="IconB" Player="Enemy" Frames="5" Image="EnchantmentBleeding_Red"/>'
            '<ClearMods Name="IconB"/>',
            '', '', 0, 1, 1, 0,
        ),
        prov_mod.named_block(
            'OnExp',
            '<ModFlag Name="SawIconExp" Frames="2"/>',
            '<ModExpires Name="IconA" Namespace="NS"/>',
            '', 0, 1, 1, 1 << 11,
        ),
    ]
    acc = init_sc(blocks, seed=2, fight=1)
    wire_icon_panels(o, p, [], [])
    run_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, 's2_apply', acc)
    recs = ame.active_records(o, p, 0)
    # Wire duplicate recs[0] on player panel (active=165, fading=77) + wrong-side recs[0] on enemy panel + recs[1] on enemy panel
    acc = [[], []]
    wire_icon_panels(
        o, p,
        [(recs[0], 3, 165, 77), (recs[0], 4, 1, 0)],
        [(recs[0], 9, 1, 0), (recs[1], 5, 1, 0), (recs[1], 6, 1, 0)],
    )
    run_step(o, p, 'tick', [], 0, 0, counts, digest, 's2_tick1', acc)
    _, snap = run_step(o, p, 'tick', [], 0, 0, counts, digest, 's2_tick2_expire_4a3f6888', acc)
    if snap != [[[3, 0, 1], [4, 1, 0]], [[9, 1, 0], [5, 1, 0], [6, 1, 0]]]:
        raise RuntimeError(f's2 first-match removal mismatch: {snap}')
    if o.modicon_remove_writes != [[0, 0, 'active', 0], [0, 0, 'fading', 1]]:
        raise RuntimeError(f's2 remove write order mismatch: {o.modicon_remove_writes}')
    _, snap = run_step(o, p, 'apply', [2], 0, 0, counts, digest, 's2_clearmods_enemy_4a3f6888', acc)
    if snap != [[[3, 0, 1], [4, 1, 0]], [[9, 1, 0], [5, 0, 1], [6, 1, 0]]]:
        raise RuntimeError(f's2 enemy clearmods removal mismatch: {snap}')
    cleanup()

    # Scenario 3: Non-canonical isPlayer raw low8 bytes (0x101 vs 0x100) + owner independence
    blocks = [prov_mod.named_block(
        'A',
        '<ModIcon Name="I0" Player="Me" Image="A"/>'
        '<ModIcon Name="I1" Player="Enemy" Image="B"/>',
        '', '', 1, 1, 1, 0,  # owner=1 (is_player=0x100 -> low8=0 -> NO PerkStart!)
    )]
    acc = init_sc(blocks, seed=3, fight=1, is_players=(0x101, 0x100))
    wire_icon_panels(o, p, [], [])
    # incoming=0 -> I0 target=0 (low8=1 -> player_panel), I1 target=1 (low8=0 -> enemy_panel), owner=1 (low8=0 -> no PerkStart!)
    run_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, 's3_raw_is_player', acc)
    if o.usage_snapshot() != [[['OwnerPerk', 10]], []]:
        raise RuntimeError(f's3 owner low8=0 should not decrement PerkStart: {o.usage_snapshot()}')
    if norm_adds(acc) != [[[0, 'image/skills/A.png', '', 0, 0]], [[1, 'image/skills/B.png', '', 0, 0]]]:
        raise RuntimeError(f's3 panel routing mismatch: {norm_adds(acc)}')
    cleanup()

    # Scenario 4: Zero-interception NULL HUD holders and NULL icon panels (holder+0x170 vs +0x174)
    for sub_i, (ph, eh, pp, ep) in enumerate((
        (False, True, True, True),   # player_holder=NULL -> player_result ALSO absent!
        (True, False, True, True),
        (True, True, False, True),   # player_holder!=NULL, player_panel=NULL -> player_result STILL records use!
        (True, True, True, False),
    )):
        blocks = [prov_mod.named_block(
            'A',
            '<ModIcon Name="P" Player="Me" Frames="1" Image="P"/>'
            '<ModIcon Name="E" Player="Enemy" Frames="1" Image="E"/>',
            '', '', 0, 1, 1, 0,
        )]
        acc = init_sc(blocks, seed=4 + sub_i, fight=1, result_present=(1 if ph else 0))
        wire_icon_panels(o, p, [], [], player_holder=ph, enemy_holder=eh, player_panel=pp, enemy_panel=ep)
        run_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, f's4_{sub_i}_apply', acc)
        run_step(o, p, 'tick', [], 0, 0, counts, digest, f's4_{sub_i}_tick1', acc)
        run_step(o, p, 'tick', [], 0, 0, counts, digest, f's4_{sub_i}_tick2_expire', acc)
        cleanup()

    # Scenario 5: Zero-interception Fight==0 (no PerkStart, tolerates Player="Both", retains in NS)
    blocks = [prov_mod.named_block(
        'A',
        '<ModIcon Name="NoFightBoth" Namespace="NS" Player="Both" Frames="1" Image="X"/>'
        '<ModIcon Name="NoFightMe" Namespace="NS" Player="Me" Frames="1" Image="Y"/>',
        '', '', 0, 1, 1, 0,
    )]
    acc = init_sc(blocks, seed=5, fight=0)
    wire_icon_panels(o, p, [], [])
    run_step(o, p, 'apply', [0, 1], 0, 0, counts, digest, 's5_nofight_apply', acc)
    run_step(o, p, 'tick', [], 0, 0, counts, digest, 's5_nofight_tick1', acc)
    state_out, _ = run_step(o, p, 'tick', [], 0, 0, counts, digest, 's5_nofight_tick2_expire', acc)
    if o.usage_snapshot() != [[['OwnerPerk', 10]], []] or len(dict(state_out[0][2]).get('NS', [])) != 2:
        raise RuntimeError(f's5 no-Fight failed: usage={o.usage_snapshot()} ns={state_out[0][2]}')
    cleanup()

    # Scenario 6: Full live ModIcon -> ApplyModEffect -> SetModFrames -> ClearMods -> ModExpires reapply cycle!
    blocks = [
        prov_mod.named_block(
            'A',
            '<ModIcon Name="LiveIcon" Namespace="NS" Player="Me" Frames="1" Image="IconAvenger_Blue" ShowExpiration="1"/>'
            '<ApplyModEffect Name="LiveIcon" Type="Pulse"/>'
            '<SetModFrames Name="LiveIcon" Frames="2"/>'
            '<ClearMods Name="LiveIcon"/>',
            '', '', 0, 1, 1, 0,
        ),
        prov_mod.named_block(
            'OnExp',
            '<ModIcon Name="Reapplied" Player="Me" Frames="2" Image="IconMirror_Blue"/>',
            '<ModExpires Name="LiveIcon" Namespace="NS"/>',
            '', 0, 1, 1, 1 << 11,
        ),
    ]
    acc = init_sc(blocks, seed=6, fight=1)
    wire_icon_panels(o, p, [], [])
    run_step(o, p, 'apply', [0], 0, 0, counts, digest, 's6_apply_modicon', acc)
    recs = ame.active_records(o, p, 0)
    acc = [[], []]
    wire_icon_panels(o, p, [(recs[0], 0, 1, 0)], [])
    _, snap = run_step(o, p, 'apply', [1, 2], 0, 0, counts, digest, 's6_pulse_and_setframes', acc)
    if snap != [[[1, 1, 0]], []]:
        raise RuntimeError(f's6 pulse failed: {snap}')
    _, snap = run_step(o, p, 'apply', [3], 0, 0, counts, digest, 's6_clear_and_reapply', acc)
    if snap != [[[1, 0, 1]], []] or len(acc[0]) != 1 or acc[0][0][2] != 'image/skills/IconMirror_Blue.png':
        raise RuntimeError(f's6 clear+reapply failed: snap={snap} adds={norm_adds(acc)}')
    cleanup()

    # Scenario 7: Provoke -> ModIcon (dynamic PerkState on Player="Enemy") + timer stale tail
    blocks = [
        prov_mod.named_block(
            'A',
            '<Provoke Trigger="IconSlave" Player="Enemy"/>'
            '<ModFlag Name="Short" Frames="1"/>'
            '<ModFlag Name="Mid" Frames="5"/>'
            '<ModIcon Name="TailIcon" Player="Me" Frames="1" Image="IconCobra_Blue"/>',
            '', '', 0, 1, 1, 0,
        ),
        prov_mod.named_block(
            'IconSlave',
            '<ModIcon Name="ProvokedIcon" Player="Me" Frames="2" Image="IconRock_Blue"/>',
            '', '', 0, 1, 1, 0,
        ),
    ]
    acc = init_sc(blocks, seed=7, fight=1)
    wire_icon_panels(o, p, [], [])
    run_step(o, p, 'apply', [0, 1, 2, 3], 0, 0, counts, digest, 's7_provoke_and_tail_setup', acc)
    recs = ame.active_records(o, p, 0)
    acc = [[], []]
    wire_icon_panels(o, p, [(recs[2], 0, 1, 0)], [])
    run_step(o, p, 'tick', [], 0, 0, counts, digest, 's7_tick1', acc)
    _, snap = run_step(o, p, 'tick', [], 0, 0, counts, digest, 's7_tick2_stale_tail', acc)
    if snap != [[[0, 0, 1]], []]:
        raise RuntimeError(f's7 stale tail removal mismatch: {snap}')
    cleanup()


def directed_nodes():
    specs = [
        dict(Name='Icon', Player='Me', Frames='1', Image='IconAvenger_Blue', Stack='S1', ShowExpiration='1', ExpirationVer='1'),
        dict(Name='Icon', Player='Enemy', Frames='?Variable[EffectStep]+1', Image='EnchantmentStun_Red', ShowExpiration='true', ExpirationVer='2'),
        dict(Name='Icon', Namespace='NS', Player='Me', Frames='1', ShowExpiration='yes'),
        dict(Name='Icon', Namespace='NS', Player='Enemy', Frames='2', Image='EnchantmentFrenzy_Blue', Stack='Frenzy', ExpirationVer='-3'),
        dict(Name='Icon', Player='Me', Frames='', Image='', Stack='', ShowExpiration='0', ExpirationVer='0'),
        dict(Name='', Player='Me', Frames='1', Image='IconMirror_Blue'),
        dict(Name='Icon', Player='Me', Frames='0', Image='IconCobra_Blue', ShowExpiration='T', ExpirationVer='0x10'),
        dict(Name='Icon', Player='Enemy', Frames='-1', Image='IconRock_Blue', ShowExpiration='Y', ExpirationVer='-0x10'),
        dict(Name='Icon', Player='Me', Frames='1', ShowExpiration='false', ExpirationVer='abc'),
        dict(Name='Icon', Namespace='NS', Player='Me', Frames='1', Image='IconPainRage_Blue', Stack='Pain'),
    ]
    return [ET.Element('ModIcon', row) for row in specs]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()

    o = OriginalModIcon()
    p = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        source_action_records=0,
        directed_cases=0,
        cases=0,
        phases=0,
        parser_cases=0,
        parser_bool_getters=0,
        parser_int_getters=0,
        semantics_cases=0,
        semantics_phases=0,
        semantics_apply_calls=0,
        semantics_remove_calls=0,
        semantics_add_handoffs=0,
        semantics_remove_writes=0,
        semantics_deliveries=0,
        modicon_apply_calls=0,
        modicon_remove_calls=0,
        add_handoffs=0,
        remove_writes=0,
        pulse_writes=0,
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
        print(
            f'ModIcon parser suite OK: {counts["parser_cases"]} cases / '
            f'{counts["parser_bool_getters"]} as_bool / {counts["parser_int_getters"]} as_int',
            flush=True,
        )

    corpus = []
    if not args.smoke:
        o_cache = OriginalModIcon()
        o_cache.prepare(paths[1].read_bytes())
        o_cache.load_cache()
        for perk_ptr, ts in o_cache.loaded_triggers.items():
            icon_dir = guest_string(o_cache, perk_ptr + 0x3c)
            default_icon = guest_string(o_cache, perk_ptr + 0x48)
            for t in ts:
                for n in s.element(t).findall('Actions/ModIcon'):
                    corpus.append((n, icon_dir, default_icon))
        if len(corpus) != 112:
            raise RuntimeError(f'Unexpected source ModIcon count: {len(corpus)}')
    o = OriginalModIcon(paths[3].read_bytes())

    semantics_suite(o, p, counts, digest)
    print(
        f'ModIcon semantics OK: {counts["semantics_cases"]} cases / '
        f'{counts["semantics_phases"]} phases / {counts["semantics_add_handoffs"]} add handoffs / '
        f'{counts["semantics_remove_writes"]} remove writes',
        flush=True,
    )

    directed = [(n, 'image/skills/', 'image/skills/IconAvenger.png') for n in directed_nodes()]
    counts['source_action_records'] = len(corpus)
    counts['directed_cases'] = len(directed)
    all_items = corpus + (directed[:4] if args.smoke else directed)

    # Composed suite: ALL 112 intact real source ModIcon records + 10 directed records across ALL 21 Action kinds!
    for index, (node, icon_dir, default_icon) in enumerate(all_items):
        is_source = index < len(corpus)
        icon_name = node.get('Name', '')
        primary = prov_mod.named_block(
            'Primary',
            # Action 0: the intact source or directed ModIcon record!
            ET.tostring(node, encoding='unicode')
            # Actions 1..20: ALL other 20 Perk Action kinds (complete 21/21 matrix!)
            + f'<ApplyModEffect Name="{icon_name}" Type="Pulse"/>'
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
            + '<SetModFrames Name="Invis" Frames="2"/>'
            + f'<ClearMods Name="{icon_name}"/>',
            '',
            '',
            owner=0,
            identity=1,
            enabled=1,
            mask=0,
        )
        slave = prov_mod.named_block(
            'Slave',
            '<ModIcon Name="SlaveIcon" Player="Me" Frames="1" Image="IconCobra_Blue"/><ModFlag Name="SlaveDone" Frames="2"/>',
            '',
            '<Health Player="Me" Min="1" Max="100"/>',
            owner=0,
            identity=1,
            enabled=1,
            mask=0,
        )
        response = prov_mod.named_block(
            'OnAttrExpire',
            f'<ApplyModEffect Name="{icon_name}" Type="Pulse"/><ClearMods Name="NestedAnchor"/>',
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
            raise RuntimeError(f'ModIcon composed #{index} payload differs:\n{want}\n{got}')

        # 2 variants for every source/directed record (122 * 2 = 244 variants)
        n_variants = 2
        for j in range(n_variants):
            fight_type = 1
            v.setup_all_subsystems(o, p, blocks, j, registered_actors=[0, 1], fight=1, fight_type=fight_type)
            o.set_perk_icon_paths(icon_dir, default_icon)
            p.set_perk_icon_paths(icon_dir, default_icon)
            wire_icon_panels(o, p, [], [])
            o_adds_accum = [[], []]

            def check(op, indices=(), count_primary=False):
                oh = o.trace_modicon()
                ph_h = p.trace_health()
                ph_i = p.trace_icon_writes()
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
                    raise RuntimeError(f'ModIcon case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh + [orh] + ch:
                        o.uc.hook_del(h)
                    for h in (ph_h, prh, dh):
                        p.arm.uc.hook_del(h)
                    if ph_i is not None:
                        p.arm.uc.hook_del(ph_i)

                for row in o.modicon_adds:
                    o_adds_accum[row[0]].append(row)
                osnap_ic = o.icon_state_snapshot()
                pnat_ic = p.icon_state_snapshot(False)
                parm_ic = p.icon_state_snapshot(True)
                an_o = norm_adds(o_adds_accum)
                an_n = norm_adds(p.icon_adds_snapshot(False))
                an_a = norm_adds(p.icon_adds_snapshot(True))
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
                    or osnap_ic != pnat_ic
                    or osnap_ic != parm_ic
                    or an_o != an_n
                    or an_o != an_a
                    or o.effect_writes != p.effect_writes
                    or o.modicon_remove_writes != p.modicon_remove_writes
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
                        f'ModIcon composed {index}/{j}/{op} mismatch!\n'
                        f'  ic={osnap_ic}/{pnat_ic}/{parm_ic}\n'
                        f'  adds={an_o}/{an_n}/{an_a}\n'
                        f'  rm_w={o.modicon_remove_writes}/{p.modicon_remove_writes}\n'
                        f'  usage={usage}/{p.usage_snapshot(False)}/{p.usage_snapshot(True)}'
                    )
                for fn in ('damage_snapshot', 'scale_snapshot', 'impulse_snapshot', 'cooldown_snapshot', 'interval_snapshot', 'hit_snapshot'):
                    if getattr(o, fn)() != getattr(p, fn)() or getattr(p, fn)() != getattr(p, fn)(True):
                        raise RuntimeError('Composed model differs: ' + fn)
                if calls.count(0x4a6fd408) != o.modicon_apply_calls + calls.count(0x4a6fefe4):
                    raise RuntimeError(
                        f'PerkStart call count mismatch: {calls.count(0x4a6fd408)} vs '
                        f'modicon_apply={o.modicon_apply_calls} smf={calls.count(0x4a6fefe4)}'
                    )
                counts['setmodframes_calls'] += calls.count(0x4a6fefe4)
                counts['start_calls'] += calls.count(0x4a6fd408)
                counts['phases'] += 1
                counts['query_boundaries'] += len(o.query_trace)
                counts['program_runs'] += len(o.program_runs)
                counts['modicon_apply_calls'] += o.modicon_apply_calls
                counts['modicon_remove_calls'] += o.modicon_remove_calls
                counts['add_handoffs'] += len(o.modicon_adds)
                counts['remove_writes'] += len(o.modicon_remove_writes)
                counts['pulse_writes'] += len(o.effect_writes)
                if count_primary:
                    counts['primary_body_calls'] += 1
                    if is_source:
                        counts['source_body_calls'] += 1
                counts['deliveries'] += len(o.delivery_trace)
                counts['nested_phases'] += int(peak[0] > 1)
                counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                counts['no_fight_phases'] += int(not p.runtime.fight_present)
                digest.update(json.dumps([
                    index, j, op, actual, osnap_ic, an_o, o.effect_writes, o.modicon_remove_writes,
                    osnap_h, o.health_writes, o_extra, o.tactics_snapshot(), o.visibility_snapshot(),
                    osnap_b, random, usage, o.query_trace, o.program_runs, o.delivery_trace,
                ]).encode())

            # Phase 0: Apply the intact source/directed ModIcon record
            check('apply', [0], count_primary=True)
            recs = ame.active_records(o, p, 0)
            # Wire live HUD icon widgets to recs[0] on BOTH panels (player + enemy) so ApplyModEffect pulses AND 4a3f6888 removes!
            o_adds_accum = [[], []]
            wire_icon_panels(o, p, [(recs[0], 0, 1, 0)], [(recs[0], 0, 1, 0)])
            # Phase 1: Full 21-kind composed batch (ApplyModEffect pulses ModIcon + all 19 other kinds!)
            check('apply', list(range(1, 21)))
            # Phase 2: ClearMods removes the ModIcon via real 4a3f6888 (active=0, fading=1, no PerkStart!)
            check('apply', [21])
            # Phase 3: Tick (expires remaining retained mods & runs nested ModExpires/Provoke)
            check('tick')
            # Phase 4: Fight=0 ModIcon apply & tick (zero-interception no-Fight path)
            o.put(0x4a902364, 0)
            p.set_fight(0)
            check('apply', [0, 15], count_primary=True)
            check('tick')

        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 15 == 0 or index + 1 == len(all_items):
            print(f'ModIcon composed {index + 1}/{len(all_items)}', flush=True)

    if (
        not counts['nested_phases']
        or not counts['modicon_apply_calls']
        or not counts['modicon_remove_calls']
        or not counts['add_handoffs']
        or not counts['remove_writes']
        or not counts['pulse_writes']
        or counts['start_calls'] != counts['modicon_apply_calls'] + counts['setmodframes_calls']
    ):
        raise RuntimeError(f'Missing assertions: {counts}')
    if args.smoke:
        print('PASS ModIcon smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-modicon-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_modicon.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-modicon.py',
        'tools/sf2_modicon_oracle.py',
        'engine/tests/test_perk_modicon.c',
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
            'real Perk factory 6e49d8, 0x64 allocation, 4a8edcd8 vtable, destructors 4a6e3cb8/4a6e3eb8, parser 6e74a4 (retained=1, exact Image +0x44, Stack +0x50, ShowExpiration +0x5c via pugixml as_bool 4a23831c(0), ExpirationVer +0x60 via pugixml as_int 4a238160(0), independent Player/Name/Namespace and optional base Frames +0x18)',
            'real 4a6ff11c case 1 -> 4a6ff690 -> 4a6fd790(undo=0): calls real 4a6fd408 (PerkStart decrement + consumable player_result usage) BEFORE HUD dispatch, resolves icon_path into rec+0x18 (parent+0x48 default_icon when Image empty, else parent+0x3c + Image + ".png"), copies Stack (+0x24), ShowExpiration (+0x30), ExpirationVer (+0x34), calls real 4a494d50 -> 4a40b268 -> 4a40b1b4 -> 4a495b88(target isPlayer raw low8) -> 4a405fd0/4a405fd8 -> 4a401fa8 -> 4a3f8048 up to the explicit Cocos2d widget constructor boundary 4a3f7a20',
            'real 4a700c34 case 1 -> 4a700ef8 -> 4a6fd790(undo=1): reevaluates optional base Frames, skips 4a6fd408 (PerkStart), runs 100% unchanged ARM through 4a494d50 -> 4a40b1b4 -> 4a401fc8 -> 4a3f6888 scanning for FIRST icon with +0x128 == rec and writing active (+0x140) = 0 and fading (+0x141) = 1, then removes from local/Namespace and delivers ModExpires',
            'all 112 intact source ModIcon records from perks.xml with their real parent Perk +0x3c/+0x48 icon strings + directed compositions across all 21 supported Perk Action kinds, live ModIcon -> ApplyModEffect -> SetModFrames -> ClearMods -> ModExpires cycle, nested Provoke/ModExpires and Trigger destructors',
        ],
        fixtures=[
            'all 112 intact source ModIcon Actions extracted from perks.xml via real cache/Set loader with each parent Perk real +0x3c/+0x48 strings inside composed 21-kind scenarios (not full source Triggers)',
            'explicit Cocos2d graphics boundary at 4a3f7a20 (PerkIcon PNG texture load + PerkIconStack CCLabelTTF font rendering): non-graphical add-icon handoff (side, rec, icon_path, stack, show_expiration, expiration_ver) verified identically across Original, Native C and ARM11; zero interception on Fight==0, NULL HUD holders/panels, and all 4a3f6888 removals',
            'stable capacity 128 active/name vectors and monotonic record pool',
        ],
        limitations=[
            'all 21 Perk Action kinds are now supported in the bounded runtime; Cocos2d PerkIcon/PerkIconStack PNG/font widget construction (4a3f7a20/4a3f5e90/4a3f650c/4a3f77e8), rating, full runtime destructors, manager/Fight constructors, forced caller, other observers and ModelObject/pose-loop remain',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-modicon' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS ModIcon', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
