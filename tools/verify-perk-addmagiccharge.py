#!/usr/bin/env python3
"""Real AddMagicCharge kind-8 parser, 4a496d3c/4a496e1c runtime, Fight listener and delivery."""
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
from sf2_addmagiccharge_oracle import OriginalAddMagicCharge

spec = importlib.util.spec_from_file_location('addmagic_sethit', ROOT / 'tools/verify-perk-sethit.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
dmod = v.v
m = v.m
c = v.c
e = v.e
s = v.s
U = v.U
Text = v.Text


class MagicActor(C.Structure):
    _fields_ = [(k, U) for k in ('parent', 'charge_bits', 'magic_bullet', 'magic_spends')]


class Indicator(C.Structure):
    _fields_ = [(k, U) for k in ('current_bits', 'rate_bits', 'target_bits')]


class MagicListener(C.Structure):
    _fields_ = [('actor', U), ('indicator', C.c_void_p)]


class Magic(C.Structure):
    _fields_ = [
        ('actors', C.c_void_p),
        ('actor_count', C.c_size_t),
        ('listeners', C.c_void_p),
        ('listener_count', C.c_size_t),
    ]


class Portable(v.Portable):
    def __init__(self, hard):
        super().__init__(hard)
        self.native.sf2_perk_magic_charge_apply.argtypes = [C.c_void_p, C.c_void_p, C.c_size_t, U, U]

    def trace_program_runs(self):
        self.program_runs = []
        programs = {}
        for index, (data, p) in enumerate(zip(self.data, self.data_arm)):
            if data.payload.frames.length:
                programs[p + 176] = [index, 'Frames']
            if data.payload.kind in (7, 8) and data.payload.attribute_count:
                base = self.arm.read32(p + 188)
                programs[base + 8] = [index, 'Value']
            if data.payload.kind == 9 and data.payload.attribute_count:
                base = self.arm.read32(p + 188)
                programs[base + 8] = [index, 'Damage']
            if data.payload.kind == 10:
                programs[p + 196] = [index, 'SetFrames']
            if data.payload.kind in (17, 18):
                base = self.arm.read32(p + 188)
                for i in range(data.payload.attribute_count):
                    programs[base + 20 * i + 8] = [index, ('Value', 'MinValue', 'MaxValue')[i]]

        def observe(uc, pc, size, context):
            role = programs.get(uc.reg_read(UC_ARM_REG_R0))
            if role is not None:
                self.program_runs.append(role)

        return self.arm.uc.hook_add(
            UC_HOOK_CODE, observe,
            begin=self.arm.symbols['sf2_perk_string_run'],
            end=self.arm.symbols['sf2_perk_string_run'],
        )

    def setup_magic(self, actors, indicators, listeners):
        self.magic_addresses = {}
        padded = [tuple(r) + (0,) if len(r) == 3 else tuple(r) for r in actors]
        rows = self.hold((MagicActor * len(padded))(*(MagicActor(*(x & 0xffffffff for x in r)) for r in padded)))
        words = [x & 0xffffffff for r in padded for x in r]
        rp = self.words(words)
        for i in range(len(padded)):
            self.magic_addresses[rp + 16 * i + 4] = ['actor', i, 'charge']
            self.magic_addresses[rp + 16 * i + 8] = ['actor', i, 'magic_bullet']
            self.magic_addresses[rp + 16 * i + 12] = ['actor', i, 'magic_spends']
        views = []
        view_ptrs = []
        for i, row in enumerate(indicators):
            ind = self.hold(Indicator(*(x & 0xffffffff for x in row)))
            vp = self.words([x & 0xffffffff for x in row])
            views.append(ind)
            view_ptrs.append(vp)
            for k, key in enumerate(('current', 'rate', 'target')):
                self.magic_addresses[vp + 4 * k] = ['indicator', i, key]
        ls = self.hold((MagicListener * len(listeners))())
        lw = []
        for i, (actor, view) in enumerate(listeners):
            ls[i] = MagicListener(actor, C.addressof(views[view]))
            lw += [actor, view_ptrs[view]]
        lp = self.words(lw) if lw else 0
        ctx = self.hold(Magic(C.addressof(rows), len(rows), C.addressof(ls) if listeners else 0, len(listeners)))
        mp = self.words([rp, len(rows), lp, len(listeners)])
        self.runtime.magic = C.addressof(ctx)
        self.arm.uc.mem_write(self.runtime_arm + 80, struct.pack('<I', mp))
        self.magic_ctx = ctx
        self.magic_arm = mp
        self.magic_rows = rows
        self.magic_rows_arm = rp
        self.magic_views = views
        self.magic_view_ptrs = view_ptrs

    def magic_snapshot(self, arm=False):
        a = self.arm
        if arm:
            rows = [list(struct.unpack('<3I', a.uc.mem_read(self.magic_rows_arm + 16 * i, 12))) for i in range(len(self.magic_rows))]
            views = [list(struct.unpack('<3I', a.uc.mem_read(p, 12))) for p in self.magic_view_ptrs]
        else:
            rows = [[r.parent, r.charge_bits, r.magic_bullet] for r in self.magic_rows]
            views = [[ind.current_bits, ind.rate_bits, ind.target_bits] for ind in self.magic_views]
        return [rows, views]

    def trace_magic(self):
        self.magic_writes = []

        def write(uc, access, address, size, value, context):
            key = self.magic_addresses.get(address)
            if key is not None:
                if size != 4:
                    raise RuntimeError(f'Unexpected C Magic write size={size} key={key}')
                self.magic_writes.append(key + [value & 0xffffffff])

        return self.arm.uc.hook_add(
            UC_HOOK_MEM_WRITE, write,
            begin=min(self.magic_addresses),
            end=max(self.magic_addresses) + 3,
        )


def parser_nodes():
    for val, fr, pl in itertools.product(
        (None, '', '0', '0.05', '-0.25', '?Variable[EffectStep]+0.1', '?PlayerParameter[Me].MagicCharge+0.2', '(1/3)'),
        (None, '', '1', '?Variable[EffectStep]+1'),
        (None, 'Me', 'Enemy', 'Both'),
    ):
        node = ET.Element('AddMagicCharge', Name='MC', Namespace='NS')
        for k, v0 in (('Value', val), ('Frames', fr), ('Player', pl)):
            if v0 is not None:
                node.set(k, v0)
        yield node
    yield ET.Element('AddMagicCharge', value='0.9', VALUE='0.8', Charge='0.7', Amount='0.6', Damage='0.5')
    yield ET.Element('AddMagicCharge', Value='0.05')


def parser_only_unsafe_nodes():
    for val in (None, '', ' ', 'abc', '1e-50', '(1/)'):
        node = ET.Element('AddMagicCharge', Name='BadMC', Namespace='NS', Frames='1')
        if val is not None:
            node.set('Value', val)
        yield node


def conversion_cases(o, p, counts, digest):
    """Verify single 4a20e7dc eval, single 4a2176ac strtof, conditional RPN fallback, 4a496d3c & 4a496e1c."""
    texts = [
        '0', '-0', '+0', '0.05', '-0.25', '0.5', '0.97', '0.985', '1', '1.5',
        '0+0.25', '0-0.25', '1+2', '0x1.8p-2', 'nan', '-nan', 'nan(1234)',
        'inf', '-inf', '1e39', '-1e39', '1e-45',
        '(0.75)', '(-0.75)', '(1/3)', '(-1/3)', '(-0)', '(0)',
        '?UniformFloatRandom[]', '?PlayerParameter[Me].MagicCharge+0.1',
        '?PlayerParameter[Enemy].MagicBullet+0.2',
    ]
    for idx, text in enumerate(texts):
        node = ET.Element('AddMagicCharge', Value=text, Player='Me' if idx % 2 == 0 else 'Enemy')
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'Conversion parser {text!r}: {want}/{got}')
        actors, f = m.fields(idx % 8)
        f['actors'][0]['is_player'] = 1
        f['actors'][1]['is_player'] = 1
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        init_charge = 0x80000000 if text in ('-0', '(-0)') else c.bits(0.25 if idx % 3 else 0.0)
        magic_actors = [[0xffffffff, init_charge, 0], [0xffffffff, c.bits(0.5), idx % 2]]
        magic_inds = [[c.bits(15.0), c.bits(19.0), c.bits(37.0)], [c.bits(25.0), c.bits(29.0), c.bits(47.0)]]
        magic_listeners = [(0, 0), (1, 1)]
        o.setup_magic(magic_actors, magic_inds, magic_listeners)
        p.setup_magic(magic_actors, magic_inds, magic_listeners)
        oh = o.trace_magic()
        ph = p.trace_magic()
        orh = o.trace_program_runs()
        prh = p.trace_program_runs()
        conv = []

        def obs(uc, pc, sz, ctx):
            conv.append(pc)

        ch = [o.uc.hook_add(UC_HOOK_CODE, obs, begin=pc, end=pc) for pc in (0x4a20e7dc, 0x4a2176ac, 0x4a210508, 0x4a496d3c, 0x4a496e1c)]
        try:
            expected = o.execute('apply', [0], idx % 2, 1 - (idx % 2))
            actual = p.execute('apply', [0], idx % 2, 1 - (idx % 2))
        finally:
            for h in oh + [orh] + ch:
                o.uc.hook_del(h)
            for h in (ph, prh):
                p.arm.uc.hook_del(h)
        if conv.count(0x4a20e7dc) != 1 or conv.count(0x4a2176ac) != 1 or conv.count(0x4a496d3c) != 1 or conv.count(0x4a496e1c) != 1:
            raise RuntimeError(f'AddMagicCharge call counts wrong for {text!r}: {conv}')
        after_strtof = conv[conv.index(0x4a2176ac):]
        rpn_fallbacks = after_strtof.count(0x4a210508)
        if rpn_fallbacks not in (0, 1):
            raise RuntimeError(f'Unexpected RPN fallback count for {text!r}: {after_strtof}')
        if any(w[0] == 'indicator' and w[2] == 'rate' for w in o.magic_writes):
            raise RuntimeError(f'Magic notification unexpectedly wrote rate: {o.magic_writes}')
        if expected != actual or o.magic_snapshot() != p.magic_snapshot() or p.magic_snapshot() != p.magic_snapshot(True) or o.magic_writes != p.magic_writes or o.program_runs != p.program_runs or o.query_trace != p.query_trace:
            raise RuntimeError(f'Conversion {text!r} mismatch: magic {o.magic_snapshot()}/{p.magic_snapshot()}/{p.magic_snapshot(True)} writes {o.magic_writes}/{p.magic_writes}')
        counts['conversion_cases'] += 1
        counts['rpn_fallback_cases'] += int(rpn_fallbacks == 1)
        counts['conversion_writes'] += len(o.magic_writes)
        counts['notifications'] += len(o.magic_notifications)
        digest.update(json.dumps(['conv', text, o.magic_snapshot(), o.magic_writes, o.magic_notifications, rpn_fallbacks, actual]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1


def direct_clamp_and_listener_cases(o, p, counts, digest):
    """Exhaustive 4a496d3c + 4a496e1c + 4a4076ac boundary, signed/unsigned overflow, parent chain, isPlayer, 97..100 clamp."""
    blocks = [e.block('<AddMagicCharge Value="0"/>')]
    o.build_fight(blocks)
    p.begin_fight(blocks, o.names)
    actors_base, f_base = m.fields(0)

    # 1. Exhaustive charge x amount x magic_bullet boundary matrix
    charges = [0x00000000, 0x80000000, c.bits(0.5), 0x3f7851ec, c.bits(0.9700001), c.bits(0.985), 0x3f7fffff, 0x3f800000, c.bits(1.25), c.bits(-0.25), 0x7fc00000, 0x7fc12345, 0xffc00000, 0x7f800000, 0xff800000]
    amounts = [0x00000000, 0x80000000, c.bits(0.05), c.bits(0.5), c.bits(-0.5), c.bits(1.5), c.bits(-2.0), 0x7fc00000, 0x7f800000, 0xff800000]
    bullets = [0, 1, 2, 5, 0x7fffffff, 0x80000000, 0xfffffffe, 0xffffffff]

    def run_direct(tag, magic_actors, is_players, listeners, target, amount_bits):
        actors, f = m.fields(0)
        f['actors'][0]['is_player'] = is_players[0]
        f['actors'][1]['is_player'] = is_players[1]
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        inds = [[c.bits(11.0 + i), c.bits(19.0 + i), c.bits(37.0 + i)] for i in range(3)]
        o.setup_magic(magic_actors, inds, listeners)
        p.setup_magic(magic_actors, inds, listeners)
        oh = o.trace_magic()
        ph = p.trace_magic()
        try:
            t_addr = 0x10040000 + 0x1000 * target
            o.call(0x4a496d3c, t_addr, amount_bits & 0xffffffff)
            o.call(0x4a496e1c, t_addr)
            st = p.native.sf2_perk_magic_charge_apply(C.byref(p.magic_ctx), C.byref(p.actor_rows), 2, target, amount_bits & 0xffffffff)
            ot = p.arm.call(p.arm.symbols['sf2_perk_magic_charge_apply'], p.magic_arm, p.actor_arm_ptr, 2, target, amount_bits & 0xffffffff)
        finally:
            for h in oh:
                o.uc.hook_del(h)
            p.arm.uc.hook_del(ph)
        if st or ot:
            raise RuntimeError(f'Direct {tag} failed: {st}/{ot}')
        want = o.magic_snapshot()
        got = p.magic_snapshot()
        got_arm = p.magic_snapshot(True)
        if want != got or got != got_arm or o.magic_writes != p.magic_writes:
            raise RuntimeError(f'Direct {tag} mismatch:\n  orig={want}\n  nat ={got}\n  arm ={got_arm}\n  ow={o.magic_writes}\n  pw={p.magic_writes}')
        if any(w[0] == 'indicator' and w[2] == 'rate' for w in o.magic_writes):
            raise RuntimeError(f'Direct {tag} wrote indicator rate: {o.magic_writes}')
        counts['direct_body_cases'] += 1
        counts['direct_writes'] += len(o.magic_writes)
        counts['notifications'] += len(o.magic_notifications)
        counts['wrong_magic_diagnostics'] += len(o.magic_diagnostics)
        digest.update(json.dumps(['direct', tag, want, o.magic_writes, o.magic_notifications, o.magic_diagnostics]).encode())

    # All bullet counts x key charges x key amounts (including -0, NaN, Inf, 97..100 visual clamp, overflow diagnostics)
    for b_idx, mb in enumerate(bullets):
        for c_idx, ch in enumerate(charges):
            amt = amounts[(b_idx + c_idx) % len(amounts)]
            run_direct(
                f'mb={mb:#x}/ch={ch:#x}/amt={amt:#x}',
                [[0xffffffff, ch, mb], [0xffffffff, c.bits(0.5), 0]],
                [1, 0],
                [(0, 0), (0, 2)],
                0, amt,
            )
    # Every amount with mb=0 across critical charges (0, -0, 0.5, 0.97, 0.985, 1.0, NaN)
    for ch in (0x00000000, 0x80000000, c.bits(0.5), 0x3f7851ec, c.bits(0.985), 0x3f800000, 0x7fc00000):
        for amt in amounts:
            run_direct(
                f'zero_mb/ch={ch:#x}/amt={amt:#x}',
                [[0xffffffff, ch, 0], [0xffffffff, 0, 0]],
                [165, 255],
                [(0, 0), (1, 1)],
                0, amt,
            )
    # 97..100 visual clamp micro-sweep around 0.9699..1.0001
    for raw_f in (0.969999, 0.97, 0.970001, 0.975, 0.98, 0.99, 0.9999, 0.99999994, 1.0):
        run_direct(
            f'visual_{raw_f}',
            [[0xffffffff, c.bits(raw_f), 0], [0xffffffff, 0, 0]],
            [1, 1],
            [(0, 0), (0, 1)],
            0, 0,
        )
    # is_player raw bytes: 0, 1, 165, 255, 256 (low8==0!)
    for isp in (0, 1, 165, 255, 256):
        for mb, ch in ((0, c.bits(0.6)), (0, c.bits(1.0)), (1, c.bits(0.2)), (2, c.bits(1.0))):
            run_direct(
                f'isp={isp}/mb={mb}/ch={ch:#x}',
                [[0xffffffff, ch, mb], [0xffffffff, c.bits(0.3), 0]],
                [isp, 1 - (isp & 1)],
                [(0, 0), (0, 2), (1, 1)],
                0, c.bits(0.1),
            )
    # Parent model chains: target=1 -> parent=0 and target=0 -> parent=1!
    for child, parent in ((1, 0), (0, 1)):
        for ch_child, ch_parent, mb_parent, isp_parent in (
            (c.bits(0.25), c.bits(0.5), 0, 1),
            (c.bits(0.75), c.bits(0.985), 0, 1),
            (c.bits(0.5), c.bits(1.0), 0, 1),
            (c.bits(0.5), c.bits(1.0), 1, 1),
            (c.bits(0.5), c.bits(0.5), 0, 256),
            (c.bits(0.5), c.bits(0.5), 0, 0),
        ):
            rows = [[0xffffffff, 0, 0], [0xffffffff, 0, 0]]
            rows[child] = [parent, ch_child, 0]
            rows[parent] = [0xffffffff, ch_parent, mb_parent]
            isps = [0, 0]
            isps[child] = 1 - (isp_parent & 1)
            isps[parent] = isp_parent
            run_direct(
                f'parent_{child}->{parent}/cc={ch_child:#x}/cp={ch_parent:#x}/mp={mb_parent}/ip={isp_parent}',
                rows, isps, [(0, 0), (1, 1), (parent, 2)], child, c.bits(0.5),
            )
    o.call(0x4a6f8e18, o.trigger)
    counts['destructors'] += 1


def owner_target_source_cases(o, p, counts, digest):
    """Independent owner/incoming/source x Player=Me/Enemy x isPlayer x Fight=0/1; verify NO stats & NO PerkStart."""
    blocks = [
        e.block('<AddMagicCharge Player="Me" Value="?Variable[Step]+0.1" Frames="?Variable[Step]+1"/>'
                '<AddMagicCharge Player="Enemy" Value="?Variable[Step]+0.2" Frames="?Variable[Step]+2"/>'),
    ]
    want = o.build_fight(blocks)
    got = p.begin_fight(blocks, o.names)
    if want != got:
        raise RuntimeError('Owner/target/source parser mismatch')
    for case in range(64):
        owner = case % 2
        incoming = (case // 2) % 2
        source = (case // 4) % 2
        raw_t = (0, 1, 165, 256)[(case // 8) % 4]
        fight = case // 32
        actors, f = m.fields(case % 8)
        f['actors'][0]['is_player'] = raw_t
        f['actors'][1]['is_player'] = 255 if not (raw_t & 255) else 0
        f['queries']['extras'][0]['variables'] = [('Step', c.bits(0.25))]
        f['queries']['extras'][1]['variables'] = [('Step', c.bits(0.5))]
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
        magic_actors = [[0xffffffff, c.bits(0.4), 0], [0xffffffff, c.bits(0.6), 0]]
        magic_inds = [[c.bits(10.0), c.bits(20.0), c.bits(30.0)], [c.bits(15.0), c.bits(25.0), c.bits(35.0)]]
        o.setup_magic(magic_actors, magic_inds, [(0, 0), (1, 1)])
        p.setup_magic(magic_actors, magic_inds, [(0, 0), (1, 1)])
        oh = o.trace_magic()
        ph = p.trace_magic()
        orh = o.trace_program_runs()
        prh = p.trace_program_runs()
        forbidden = []

        def obs_forbid(uc, pc, sz, ctx):
            forbidden.append(pc)

        fh = [o.uc.hook_add(UC_HOOK_CODE, obs_forbid, begin=pc, end=pc) for pc in (0x4a6fc970, 0x4a6fd408)]
        try:
            expected = o.execute('apply', [0, 1], incoming, source)
            actual = p.execute('apply', [0, 1], incoming, source)
        finally:
            for h in oh + [orh] + fh:
                o.uc.hook_del(h)
            for h in (ph, prh):
                p.arm.uc.hook_del(h)
        if forbidden:
            raise RuntimeError(f'AddMagicCharge called forbidden stats/PerkStart: {forbidden}')
        if expected != actual or actual[0][4] != [[101], [202]] or o.magic_snapshot() != p.magic_snapshot() or p.magic_snapshot() != p.magic_snapshot(True) or o.magic_writes != p.magic_writes or o.program_runs != p.program_runs or o.query_trace != p.query_trace:
            raise RuntimeError(f'Owner/target/source case={case} mismatch')
        counts['owner_cases'] += 1
        counts['owner_writes'] += len(o.magic_writes)
        counts['notifications'] += len(o.magic_notifications)
        digest.update(json.dumps(['owner', case, actual, o.magic_snapshot(), o.magic_writes, o.magic_notifications, o.program_runs]).encode())
    o.call(0x4a6f8e18, o.trigger)
    counts['destructors'] += 1


def live_conditions_cases(o, p, counts, digest):
    """Live Charge & Bullets(MagicBullet) Conditions and ?PlayerParameter[Me/Enemy].MagicCharge/MagicBullet during nested ModExpires."""
    blocks = [
        e.block(
            '<ModFlag Name="Anchor" Namespace="MagicNS" Frames="1"/>'
            '<AddMagicCharge Value="0.6"/>'
            '<ClearMods Name="Anchor"/>'
            '<AddMagicCharge Value="0.6"/>'
            '<ClearMods Name="Anchor"/>',
            owner=0, identity=1, mask=0,
        ),
        e.block(
            '<SetVariable Name="ChargePass" Value="?PlayerParameter[Me].MagicCharge"/>'
            '<SetVariable Name="BulletPass" Value="?PlayerParameter[Me].MagicBullet"/>',
            events='<ModExpires Name="Anchor"/>',
            conditions='<MagicCharge Player="Me" Min="0.5" Max="0.99"/><Bullets Player="Me" Type="MagicBullet" Min="0" Max="0"/>',
            owner=0, identity=1, mask=(1 << 11),
        ),
        e.block(
            '<SetVariable Name="FullPass" Value="?PlayerParameter[Me].MagicBullet"/>'
            '<SetVariable Name="ResetCharge" Value="?PlayerParameter[Me].MagicCharge"/>',
            events='<ModExpires Name="Anchor"/>',
            conditions='<MagicCharge Player="Me" Min="0" Max="0.1"/><Bullets Player="Me" Type="MagicBullet" Min="1" Max="1"/>',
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
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        init_charge = c.bits(0.1 * (case % 4))  # 0.0, 0.1, 0.2, 0.3
        magic_actors = [[0xffffffff, init_charge, 0], [0xffffffff, c.bits(0.5), 0]]
        magic_inds = [[c.bits(10.0), c.bits(20.0), c.bits(30.0)], [c.bits(15.0), c.bits(25.0), c.bits(35.0)]]
        o.setup_magic(magic_actors, magic_inds, [(0, 0), (1, 1)])
        p.setup_magic(magic_actors, magic_inds, [(0, 0), (1, 1)])
        # Phase 1: Anchor + AddMagicCharge(0.6) -> charge in [0.6..0.9], bullet=0 -> ClearMods Anchor -> Trigger 1 passes, Trigger 2 fails!
        # Phase 2: Anchor + AddMagicCharge(0.6) -> charge >= 1.0 -> bullet=1, charge=0 -> ClearMods Anchor -> Trigger 1 fails, Trigger 2 passes!
        for step, indices in enumerate(([0, 1, 2], [0, 3, 4])):
            oh = o.trace_magic()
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
            if expected != actual or o.magic_snapshot() != p.magic_snapshot() or p.magic_snapshot() != p.magic_snapshot(True) or o.magic_writes != p.magic_writes or o.query_trace != p.query_trace or o.delivery_trace != p.delivery_trace:
                raise RuntimeError(f'Live conditions case={case} step={step}: {expected}/{actual}')
            counts['live_condition_phases'] += 1
            counts['live_charge_condition_calls'] += cond_calls.count(0x4a6ea52c)
            counts['live_bullet_condition_calls'] += cond_calls.count(0x4a6ea680)
            counts['notifications'] += len(o.magic_notifications)
            digest.update(json.dumps(['live_cond', case, step, actual, o.magic_snapshot(), o.magic_writes, o.delivery_trace]).encode())
        counts['live_condition_cases'] += 1
    for trigger in o.triggers:
        o.call(0x4a6f8e18, trigger)
        counts['destructors'] += 1


def explicit_removal_cases(o, p, counts, digest):
    """Explicit 700c34 sweep of a forced indexed AddMagicCharge record: reevaluates Frames, NO magic undo, NO notification, NO ModExpires."""
    for frames in (None, '', '2', '?Variable[EffectStep]+?UniformFloatRandom[]+1'):
        node = ET.Element('AddMagicCharge', Name='ForcedMC', Namespace='NS', Value='0.5')
        if frames is not None:
            node.set('Frames', frames)
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError('Explicit removal parser mismatch')
        for j in range(4):
            actors, f = m.fields(j)
            fight = j % 2
            o.setup_fight(blocks, actors, f, 'Earlier')
            p.setup_fight(blocks, actors, f, 'Earlier')
            o.put(0x4a902364, 0x10030000 if fight else 0)
            p.set_fight(fight)
            magic_actors = [[0xffffffff, c.bits(0.75), 0], [0xffffffff, c.bits(0.25), 1]]
            magic_inds = [[c.bits(10.0), c.bits(20.0), c.bits(30.0)], [c.bits(15.0), c.bits(25.0), c.bits(35.0)]]
            o.setup_magic(magic_actors, magic_inds, [(0, 0), (1, 1)])
            p.setup_magic(magic_actors, magic_inds, [(0, 0), (1, 1)])
            rec_o = o.call(0x4a78f3e8, 56)
            o.uc.mem_write(rec_o, bytes(56))
            o.uc.mem_write(rec_o, b'\x01')
            o.put(rec_o + 4, 0x10040000 + (j // 2) * 0x1000)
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
            rec_n = p.hold(m.Record(C.addressof(p.data[0]), 1, j // 2, 0, 0x3f800000, 99))
            rec_a = p.words([p.data_arm[0], 1, j // 2, 0, 0x3f800000, 99])
            C.cast(p.state.records, C.POINTER(C.c_void_p))[0] = C.addressof(rec_n)
            p.state.count = 1
            p.arm.uc.mem_write(p.arm.read32(p.state_arm), struct.pack('<I', rec_a))
            p.arm.uc.mem_write(p.arm.read32(p.state_arm + 4) if False else p.state_arm + 4, struct.pack('<I', 1))
            oh = o.trace_magic()
            ph = p.trace_magic()
            try:
                expected = o.execute('sweep')
                actual = p.execute('sweep')
            finally:
                for h in oh:
                    o.uc.hook_del(h)
                p.arm.uc.hook_del(ph)
            if expected != actual or o.magic_writes or p.magic_writes or o.magic_notifications or o.delivery_trace:
                raise RuntimeError(f'Explicit removal {frames}/{j}: unexpected mutation/notification/delivery')
            if o.read32(rec_o + 20) != rec_n.frames or rec_n.frames != p.arm.read32(rec_a + 20):
                raise RuntimeError('Explicit removal Frames reevaluation differs')
            counts['explicit_removal_cases'] += 1
            digest.update(json.dumps(['removal', frames, j, actual, rec_n.frames, o.query_trace]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1


def directed_nodes():
    rows = [
        dict(Value='0.05'),
        dict(Value='0.5', Player='Enemy'),
        dict(Value='0.985'),
        dict(Value='1.0'),
        dict(Value='-0.25'),
        dict(Value='-0'),
        dict(Value='0'),
        dict(Value='0+0.25'),
        dict(Value='(1/3)'),
        dict(Value='nan'),
        dict(Value='-nan'),
        dict(Value='inf'),
        dict(Value='-inf'),
        dict(Value='?PlayerParameter[Me].MagicCharge+0.15'),
        dict(Value='?PlayerParameter[Enemy].MagicCharge+0.2', Player='Enemy'),
        dict(Value='?Variable[EffectStep]*0.1+?UniformFloatRandom[]'),
        dict(Value='0.2', Frames='?Variable[EffectStep]+1', Name='MCName', Namespace='NS'),
        dict(Value='0.2', Frames='2', Name='MCName', Namespace='NS', Player='Enemy'),
    ]
    return [ET.Element('AddMagicCharge', row) for row in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()
    o = OriginalAddMagicCharge()
    p = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        parser_cases=0, parser_only_unsafe_cases=0,
        conversion_cases=0, rpn_fallback_cases=0, conversion_writes=0,
        direct_body_cases=0, direct_writes=0, wrong_magic_diagnostics=0,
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
        if want != got or 0xf4 not in o.allocations:
            raise RuntimeError(f'AddMagicCharge parser {ET.tostring(node)}: {want}/{got}')
        counts['parser_cases'] += 1
        digest.update(json.dumps(['parser', ET.tostring(node, encoding='unicode'), want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1
    for node in parser_only_unsafe_nodes():
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got or 0xf4 not in o.allocations:
            raise RuntimeError(f'AddMagicCharge parser-only unsafe {ET.tostring(node)}: {want}/{got}')
        counts['parser_only_unsafe_cases'] += 1
        digest.update(json.dumps(['parser-only-unsafe', ET.tostring(node, encoding='unicode'), want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    # 2. Dedicated suites: conversion, exhaustive direct clamps/listeners/parents, owner/target/source, live Conditions, explicit removal.
    conversion_cases(o, p, counts, digest)
    direct_clamp_and_listener_cases(o, p, counts, digest)
    owner_target_source_cases(o, p, counts, digest)
    live_conditions_cases(o, p, counts, digest)
    explicit_removal_cases(o, p, counts, digest)

    # 3. Fresh oracle instance for real cache/Set loader.
    o = OriginalAddMagicCharge()
    corpus = []
    if not args.smoke:
        o.prepare(paths[1].read_bytes())
        o.load_cache()
        corpus = [n for ts in o.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/AddMagicCharge')]
        if len(corpus) != 1:
            raise RuntimeError(f'Source AddMagicCharge record count changed: {len(corpus)}')
    directed = directed_nodes()
    counts['source_action_records'] = len(corpus)
    counts['directed_cases'] = len(directed)
    print('Source AddMagicCharge records:', len(corpus), flush=True)

    # 4. Composed suite across the 1 source record + all directed records (sharing real 4a4076ac Fight listener with SetCooldown!).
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
            + '<SetVariable Name="SeenCharge" Value="?PlayerParameter[Me].MagicCharge"/>'
            + '<AddMagicCharge Player="Enemy" Value="0.35" Frames="?Variable[EffectStep]+1"/>'
        )
        response = e.block(
            '<AddMagicCharge Value="0.4"/>'
            + '<SetVariable Name="SeenBullet" Value="?PlayerParameter[Me].MagicBullet"/>'
            + '<ClearMods Name="NestedAnchor"/>',
            '<ModExpires Name="A"/>',
            '<MagicCharge Player="Me" Min="-1" Max="2"/>',
        )
        inner = e.block(
            '<AddMagicCharge Value="0.25" Player="Enemy"/>'
            + '<SetCooldown Button="Ranged" Frames="2"/>',
            '<ModExpires Name="NestedAnchor" Namespace="Nested"/>',
            '<Bullets Player="Enemy" Type="MagicBullet" Min="0" Max="2"/>',
        )
        remote = e.block('<ModFlag Name="Remote" Namespace="NS" Frames="1"/>', owner=1, identity=2, mask=0)
        blocks = [primary, response, inner, remote]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'AddMagicCharge composed payload {index}: {want}/{got}')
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
            magic_actors = [[0xffffffff, c.bits(0.15 * (j % 4)), 0], [0xffffffff, c.bits(0.4 + 0.1 * (j % 3)), j // 6]]
            magic_inds = [[c.bits(12.0 + k), c.bits(22.0 + k), c.bits(32.0 + k)] for k in range(len(views))]
            # Reuse the EXACT SAME real 4a4076ac Fight listeners registered by setup_cooldown!
            o.setup_magic(magic_actors, magic_inds, listeners, reuse_cooldown=True)
            p.setup_magic(magic_actors, magic_inds, listeners)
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
                oh = o.trace_magic()
                ph = p.trace_magic()
                orh = o.trace_program_runs()
                prh = p.trace_program_runs()
                calls = []
                peak = [0]

                def observe(uc, pc, size, context):
                    nonlocal primary_calls
                    calls.append(pc)
                    if pc == 0x4a6fbb0c and o.read32(uc.reg_read(UC_ARM_REG_R1) + 12) == o.actions[0]:
                        primary_calls += 1

                ch = [o.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc) for pc in (0x4a6fbb0c, 0x4a6fd408, 0x4a6fefe4)]

                def depth(uc, access, address, size, value, context):
                    peak[0] = max(peak[0], value)

                dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
                before = [o.damage_snapshot(), o.scale_snapshot(), o.impulse_snapshot(), o.cooldown_snapshot(), o.interval_snapshot(), o.hit_snapshot()]
                try:
                    expected = o.execute(op, indices, j % 2, (j // 2) % 2)
                    actual = p.execute(op, indices, j % 2, (j // 2) % 2)
                except Exception as error:
                    raise RuntimeError(f'AddMagicCharge case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh + [orh] + ch:
                        o.uc.hook_del(h)
                    for h in (ph, prh, dh):
                        p.arm.uc.hook_del(h)
                random = o.read32(o.random_address())
                usage = o.usage_snapshot()
                if expected != actual or o.magic_snapshot() != p.magic_snapshot() or p.magic_snapshot() != p.magic_snapshot(True) or o.magic_writes != p.magic_writes or o.program_runs != p.program_runs or o.query_trace != p.query_trace or o.delivery_trace != p.delivery_trace or random != p.random.value or usage != p.usage_snapshot(False) or usage != p.usage_snapshot(True):
                    raise RuntimeError(f'AddMagicCharge state {index}/{j}/{op}: magic {o.magic_snapshot()}/{p.magic_snapshot()}; writes {o.magic_writes}/{p.magic_writes}; runs {o.program_runs}/{p.program_runs}; queries {o.query_trace}/{p.query_trace}')
                after = [o.damage_snapshot(), o.scale_snapshot(), o.impulse_snapshot(), o.cooldown_snapshot(), o.interval_snapshot(), o.hit_snapshot()]
                for fn in ('damage_snapshot', 'scale_snapshot', 'impulse_snapshot', 'cooldown_snapshot', 'interval_snapshot', 'hit_snapshot'):
                    if getattr(o, fn)() != getattr(p, fn)() or getattr(p, fn)() != getattr(p, fn)(True):
                        raise RuntimeError('Composed model differs: ' + fn)
                if indices == [0] and (before != after or o.delivery_trace or 0x4a6fd408 in calls or o.read32(o.state + 16) != o.read32(o.state + 20)):
                    raise RuntimeError('Standalone AddMagicCharge retained/changed unrelated fields')
                if calls.count(0x4a6fd408) != calls.count(0x4a6fefe4):
                    raise RuntimeError('PerkStart called outside SetModFrames control')
                counts['setmodframes_calls'] += calls.count(0x4a6fefe4)
                counts['phases'] += 1
                counts['query_boundaries'] += len(o.query_trace)
                counts['program_runs'] += len(o.program_runs)
                counts['body_calls'] += calls.count(0x4a6fbb0c)
                counts['start_calls'] += calls.count(0x4a6fd408)
                counts['ordered_writes'] += len(o.magic_writes)
                counts['notifications'] += len(o.magic_notifications)
                counts['deliveries'] += len(o.delivery_trace)
                counts['nested_phases'] += int(peak[0] > 1)
                counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                counts['no_fight_phases'] += int(not p.runtime.fight_present)
                digest.update(json.dumps([index, j, op, state_index, actual, o.magic_snapshot(), o.magic_writes, o.magic_notifications, random, usage, o.query_trace, o.program_runs, o.delivery_trace, after]).encode())
                o.state = old

            check('apply', [0])
            check('apply', [19], 1)
            check('apply', [0, 1, 2, 3, 4, 12, 13, 6, 7, 8, 9, 10])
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
            raise RuntimeError(f'Primary AddMagicCharge calls: {primary_calls} != {expected_primary}')
        counts['primary_body_calls'] += primary_calls
        if index < len(corpus):
            counts['source_body_calls'] += primary_calls
        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 5 == 0:
            print(f'AddMagicCharge composed {index + 1}/{len(corpus) + len(directed)}', flush=True)

    if not counts['nested_phases'] or not counts['wrong_magic_diagnostics'] or not counts['rpn_fallback_cases'] or counts['start_calls'] != counts['setmodframes_calls']:
        raise RuntimeError(f'Missing nested delivery / diagnostic / RPN fallback / unexpected PerkStart: {counts}')
    if args.smoke:
        print('PASS AddMagicCharge smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-addmagiccharge-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_addmagiccharge.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-addmagiccharge.py',
        'tools/sf2_addmagiccharge_oracle.py',
        'engine/tests/test_perk_addmagiccharge.c',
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
            'real Perk factory 6e49d8, 0xf4 allocation, 4a8edd20 vtable, parser 6e8e44, unconditional embedded Value interpreter +0x44 and optional base Frames +0x18',
            'real 6fbb0c body: single 4a20e7dc eval, 4a2176ac strtof with conditional RPN fallback, 4a496d3c target charge add/clamp and 4a496e1c parent-root normalize/clamp/diagnostic',
            'real notification 12 {16, frac_or_1, -1, -1} gated by root ModelInfo+0x8d (isPlayer & 255), real Fight listener 4a4076ac->4a419bb4->4a418080->4a1643c8 with 97..100 visual clamp, live Charge/Bullets Conditions, live MagicCharge/MagicBullet queries, nested ModExpires and Trigger destructors 4a6f8e18/4a6e43ac',
        ],
        fixtures=[
            'indexed Fight registrations and current actor/model/indicator/Hit/Magic fields; no full constructors',
            'Magic indicator +0x134 shares the exact real 4a4076ac event-12 Fight listener object with SetCooldown in composed runs',
            'stable capacity 128 active/name vectors and monotonic record pool; the 1 real source AddMagicCharge Action (Value="0.05" from PERK_BOSS_HERMIT_MAGIC) kept whole after real cache/Set substitution; synthetic compositions are not full source Triggers',
        ],
        limitations=[
            '8 other Action kinds, rating, full runtime destructors, constructors, forced caller and other observers remain',
            'unsafe non-numeric zero-fallback RPN Value texts (including absent/empty) are parser-only and refused in C with SF2_ANIM_FORMAT; later MagicCharged event/spell activation is not activated',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-addmagiccharge' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS AddMagicCharge', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
