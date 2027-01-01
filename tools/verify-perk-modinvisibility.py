#!/usr/bin/env python3
"""Real ModInvisibility kind-15 parser, 4a6fb1b8/4a700c34/4a40b17c/4a4a8b0c/4a10335c runtime and nested ModExpires."""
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
from unicorn.arm_const import UC_ARM_REG_R1
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_modinvisibility_oracle import OriginalModInvisibility

spec = importlib.util.spec_from_file_location('modinv_bullets', ROOT / 'tools/verify-perk-addbullets.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
amc_mod = v.v
dmod = v.dmod
m = v.m
c = v.c
e = v.e
s = v.s
U = v.U
Text = v.Text


class VisSprite(C.Structure):
    _fields_ = [(k, U) for k in ('visible', 'batch_node', 'dirty', 'recursive_dirty')]


class VisPart(C.Structure):
    _fields_ = [('sprites', C.c_void_p * 3)]


class VisEntry(C.Structure):
    _fields_ = [('actor', U), ('visible', U), ('parts', C.c_void_p), ('part_count', C.c_size_t)]


class Visibility(C.Structure):
    _fields_ = [('entries', C.c_void_p), ('entry_count', C.c_size_t)]


class Portable(v.Portable):
    def __init__(self, hard):
        super().__init__(hard)
        self.native.sf2_perk_invisibility_apply.argtypes = [C.c_void_p, U, U, U]

    def setup_visibility(self, entries):
        self.vis_addresses = {}
        self.vis_nat_entries = self.hold((VisEntry * max(len(entries), 1))())
        self.vis_meta = []
        entry_words = []
        for e_idx, (actor, vis_byte, parts) in enumerate(entries):
            part_arr = self.hold((VisPart * max(len(parts), 1))())
            part_words = []
            part_meta = []
            for p_idx, sprites in enumerate(parts):
                sp_nat = []
                sp_arm = []
                for s_idx, (s_vis, s_batch, s_dirty, s_rec) in enumerate(sprites):
                    sp = self.hold(VisSprite(s_vis & 255, int(bool(s_batch)), s_dirty & 255, s_rec & 255))
                    spa = self.words([s_vis & 255, int(bool(s_batch)), s_dirty & 255, s_rec & 255])
                    self.vis_addresses[spa + 0] = ['sprite', e_idx, p_idx, s_idx, 'visible']
                    self.vis_addresses[spa + 8] = ['sprite', e_idx, p_idx, s_idx, 'dirty']
                    self.vis_addresses[spa + 12] = ['sprite', e_idx, p_idx, s_idx, 'recursive_dirty']
                    sp_nat.append(sp)
                    sp_arm.append(spa)
                part_arr[p_idx] = VisPart((C.c_void_p * 3)(*(C.addressof(x) for x in sp_nat)))
                part_words += sp_arm
                part_meta.append((sp_nat, sp_arm))
            pap = self.words(part_words) if part_words else 0
            self.vis_nat_entries[e_idx] = VisEntry(actor & 0xffffffff, vis_byte & 255, C.addressof(part_arr) if parts else 0, len(parts))
            entry_words += [actor & 0xffffffff, vis_byte & 255, pap, len(parts)]
            self.vis_meta.append((actor & 0xffffffff, part_meta))
        eap = self.words(entry_words) if entry_words else 0
        for e_idx in range(len(entries)):
            self.vis_addresses[eap + 16 * e_idx + 4] = ['entry', e_idx, 'visible']
        self.vis_eap = eap
        self.vis_ctx = self.hold(Visibility(C.addressof(self.vis_nat_entries) if entries else 0, len(entries)))
        self.vis_arm = self.words([eap, len(entries)])
        self.runtime.visibility = C.addressof(self.vis_ctx)
        self.arm.uc.mem_write(self.runtime_arm + 84, struct.pack('<I', self.vis_arm))

    def visibility_snapshot(self, arm=False):
        a = self.arm
        out = []
        for e_idx, (actor, part_meta) in enumerate(self.vis_meta):
            if arm:
                e_vis = a.read32(self.vis_eap + 16 * e_idx + 4) & 255
            else:
                e_vis = self.vis_nat_entries[e_idx].visible & 255
            parts = []
            for sp_nat, sp_arm in part_meta:
                row = []
                for sp, spa in zip(sp_nat, sp_arm):
                    if arm:
                        w = struct.unpack('<4I', a.uc.mem_read(spa, 16))
                        row.append([w[0] & 255, int(w[1] != 0), w[2] & 255, w[3] & 255])
                    else:
                        row.append([sp.visible & 255, int(sp.batch_node != 0), sp.dirty & 255, sp.recursive_dirty & 255])
                parts.append(row)
            out.append([actor, e_vis, parts])
        return out

    def trace_visibility(self):
        self.vis_writes = []
        if not self.vis_addresses:
            return None

        def write(uc, access, address, size, value, context):
            key = self.vis_addresses.get(address)
            if key is not None:
                if size != 4:
                    raise RuntimeError(f'Unexpected C visibility write size={size} key={key}')
                self.vis_writes.append(key + [value & 255])

        return self.arm.uc.hook_add(
            UC_HOOK_MEM_WRITE, write,
            begin=min(self.vis_addresses),
            end=max(self.vis_addresses) + 3,
        )


def make_entries(seed=0):
    """Build representative SkeletonRenderer entries with standalone + batch_node sprites."""
    if seed == 0:
        return [
            (0, 1, [
                [(1, 0, 0, 0), (1, 1, 0, 0), (1, 1, 0, 1)],
                [(1, 1, 1, 0), (1, 0, 0, 0), (1, 1, 0, 0)],
            ]),
            (1, 1, [
                [(1, 1, 0, 0), (1, 0, 0, 0), (1, 1, 0, 1)],
            ]),
        ]
    if seed == 1:
        # Duplicate actor 0 (first-match-only) + empty parts on actor 1 + unmatched sentinel
        return [
            (0xffffffff, 1, [[(1, 0, 0, 0), (1, 1, 0, 0), (1, 0, 0, 0)]]),
            (0, 1, [[(1, 1, 0, 0), (1, 0, 0, 0), (1, 1, 0, 1)]]),
            (0, 1, [[(1, 0, 0, 0), (1, 1, 0, 0), (1, 0, 0, 0)]]),
            (1, 1, []),
        ]
    if seed == 2:
        # Empty renderer list
        return []
    return [
        (1, 1, [[(1, 0, 0, 0), (1, 1, 0, 0), (1, 1, 0, 0)]]),
        (0, 1, [[(1, 1, 0, 1), (1, 0, 0, 0), (1, 1, 0, 0)]]),
    ]


def parser_nodes():
    for name, ns, fr, pl in itertools.product(
        (None, '', 'Invisibility', 'Shadow'),
        (None, '', 'NS'),
        (None, '', '1', '?Variable[EffectStep]+1'),
        (None, 'Me', 'Enemy', 'Both'),
    ):
        node = ET.Element('ModInvisibility')
        for k, v0 in (('Name', name), ('Namespace', ns), ('Frames', fr), ('Player', pl)):
            if v0 is not None:
                node.set(k, v0)
        yield node
    yield ET.Element('ModInvisibility', Name='Invisibility', Value='0', Visible='1', Unknown='abc')


def direct_visibility_cases(o, p, counts, digest):
    """Direct 4a6fb1b8 / 4a40b17c / 4a4a8b0c / 4a10335c across entries, Fight=0/1, target=0/1/NULL, visible=0/1."""
    blocks = [e.block('<ModInvisibility Name="Invisibility"/>')]
    o.build_fight(blocks)
    p.begin_fight(blocks, o.names)
    for layout_id in range(4):
        for fight_present in (0, 1):
            for target in (0, 1, 0xffffffff):
                for visible in (0, 1):
                    actors, f = m.fields(layout_id)
                    o.setup_fight(blocks, actors, f, 'Earlier')
                    p.setup_fight(blocks, actors, f, 'Earlier')
                    o.put(0x4a902364, 0x10030000 if fight_present else 0)
                    p.set_fight(fight_present)
                    entries = make_entries(layout_id)
                    o.setup_visibility(entries)
                    p.setup_visibility(entries)
                    oh = o.trace_visibility()
                    ph = p.trace_visibility()
                    try:
                        if fight_present:
                            t_addr = 0 if target == 0xffffffff else (0x10040000 + 0x1000 * target)
                            o.call(0x4a40b17c, 0x10030000, t_addr, visible)
                        st = p.native.sf2_perk_invisibility_apply(C.byref(p.vis_ctx), fight_present, target, visible)
                        ot = p.arm.call(p.arm.symbols['sf2_perk_invisibility_apply'], p.vis_arm, fight_present, target, visible)
                    finally:
                        for h in oh:
                            o.uc.hook_del(h)
                        if ph is not None:
                            p.arm.uc.hook_del(ph)
                    if st or ot:
                        raise RuntimeError(f'Direct vis failed {layout_id}/{fight_present}/{target}/{visible}: {st}/{ot}')
                    want = o.visibility_snapshot()
                    got = p.visibility_snapshot()
                    got_arm = p.visibility_snapshot(True)
                    if want != got or got != got_arm or o.vis_writes != p.vis_writes:
                        raise RuntimeError(f'Direct vis mismatch {layout_id}/{fight_present}/{target}/{visible}:\n  orig={want}\n  nat ={got}\n  arm ={got_arm}\n  ow={o.vis_writes}\n  pw={p.vis_writes}')
                    counts['direct_body_cases'] += 1
                    counts['direct_writes'] += len(o.vis_writes)
                    counts['direct_setvisible_calls'] += o.vis_setvisible_calls
                    digest.update(json.dumps(['direct', layout_id, fight_present, target, visible, want, o.vis_writes, o.vis_setvisible_calls]).encode())
    o.call(0x4a6f8e18, o.trigger)
    counts['destructors'] += 1


def owner_target_source_and_lifecycle_cases(o, p, counts, digest):
    """Verify owner/target/source independence, Player=Both(NULL target), Fight=0/1 retention/expiration, NO stats/NO PerkStart."""
    blocks = [
        e.block(
            '<ModInvisibility Name="InvMe" Namespace="InvNS" Player="Me" Frames="1"/>'
            '<ModInvisibility Name="InvEnemy" Namespace="InvNS" Player="Enemy" Frames="2"/>'
            '<ModInvisibility Name="InvBoth" Namespace="InvNS" Player="Both" Frames="1"/>'
            '<ClearMods Name="InvMe"/>',
            owner=0, identity=1, mask=0,
        ),
        e.block(
            '<ModInvisibility Name="Reapply" Player="Me" Frames="1"/>'
            '<SetVariable Name="SawInvExpire" Value="1"/>',
            events='<ModExpires Name="InvMe"/>',
            conditions='<ModExists Name="InvMe" Not="1"/><ModExists Name="InvEnemy"/>',
            owner=0, identity=1, mask=(1 << 11),
        ),
    ]
    want = o.build_fight(blocks)
    got = p.begin_fight(blocks, o.names)
    for row in want:
        row.pop('clear_name', None)
        row.pop('clear_namespace', None)
    if want != got:
        raise RuntimeError(f'Lifecycle parser mismatch: {want}/{got}')

    for case in range(32):
        owner = case % 2
        incoming = (case // 2) % 2
        source = (case // 4) % 2
        fight = (case // 8) % 2
        layout_id = (case // 16) % 2
        actors, f = m.fields(case % 8)
        f['actors'][0]['is_player'] = 1
        f['actors'][1]['is_player'] = 1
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
        entries = make_entries(layout_id)
        o.setup_visibility(entries)
        p.setup_visibility(entries)

        for step_idx, (op, indices) in enumerate((
            ('apply', [0, 1, 2]),   # hide Me, hide Enemy, Both (NULL target no-op) — all 3 retained!
            ('apply', [3]),         # ClearMods InvMe -> restores Me visible=1, fires ModExpires -> Reapply hides Me again!
            ('tick', ()),           # elapsed++
            ('tick', ()),           # expires InvBoth + Reapply (restores Me visible=1!)
            ('tick', ()),           # expires InvEnemy (restores Enemy visible=1!)
        )):
            oh = o.trace_visibility()
            ph = p.trace_visibility()
            forbidden = []

            def obs_forbid(uc, pc, sz, ctx):
                forbidden.append(pc)

            fh = [o.uc.hook_add(UC_HOOK_CODE, obs_forbid, begin=pc, end=pc) for pc in (0x4a6fc970, 0x4a6fd408)]
            try:
                expected = o.execute(op, indices, incoming, source)
                actual = p.execute(op, indices, incoming, source)
            finally:
                for h in oh + fh:
                    o.uc.hook_del(h)
                if ph is not None:
                    p.arm.uc.hook_del(ph)
            if forbidden:
                raise RuntimeError(f'ModInvisibility called forbidden stats/PerkStart: {forbidden}')
            if expected != actual or actual[0][4] != [[101], [202]] or o.visibility_snapshot() != p.visibility_snapshot() or p.visibility_snapshot() != p.visibility_snapshot(True) or o.vis_writes != p.vis_writes or o.delivery_trace != p.delivery_trace:
                raise RuntimeError(f'Lifecycle case={case} step={step_idx} mismatch:\n  orig={o.visibility_snapshot()}\n  nat ={p.visibility_snapshot()}\n  ow={o.vis_writes}\n  pw={p.vis_writes}')
            counts['lifecycle_phases'] += 1
            counts['lifecycle_writes'] += len(o.vis_writes)
            counts['lifecycle_setvisible_calls'] += o.vis_setvisible_calls
            digest.update(json.dumps(['life', case, step_idx, actual, o.visibility_snapshot(), o.vis_writes, o.delivery_trace]).encode())
        counts['lifecycle_cases'] += 1
    for trigger in o.triggers:
        o.call(0x4a6f8e18, trigger)
        counts['destructors'] += 1


def directed_nodes():
    rows = [
        dict(Name='Invisibility', Frames='1'),
        dict(Name='Invisibility', Player='Enemy', Frames='2'),
        dict(Name='Invisibility', Player='Both', Frames='1'),
        dict(Name='Invisibility', Namespace='NS', Frames='1'),
        dict(Name='Invisibility', Namespace='NS', Player='Enemy', Frames='?Variable[EffectStep]+1'),
        dict(Name='', Namespace='NS', Frames='1'),
        dict(Name='Shadow', Frames='0'),
        dict(Name='Shadow', Frames='-1'),
        dict(Name='Shadow', Player='Enemy'),
        dict(Frames='2'),
        dict(Name='Invisibility', Namespace='Nested', Frames='1'),
        dict(Name='Invisibility', Player='Both', Namespace='NS', Frames='?Variable[EffectStep]+1'),
    ]
    return [ET.Element('ModInvisibility', row) for row in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()
    o = OriginalModInvisibility()
    p = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        parser_cases=0,
        direct_body_cases=0, direct_writes=0, direct_setvisible_calls=0,
        lifecycle_cases=0, lifecycle_phases=0, lifecycle_writes=0, lifecycle_setvisible_calls=0,
        source_action_records=0, directed_cases=0, cases=0, phases=0,
        ordered_writes=0, setvisible_calls=0, body_calls=0, restore_calls=0,
        primary_body_calls=0, source_body_calls=0,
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

    # 1. Parser suite
    for node in parser_nodes():
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got or 0x44 not in o.allocations:
            raise RuntimeError(f'ModInvisibility parser {ET.tostring(node)}: {want}/{got}')
        counts['parser_cases'] += 1
        digest.update(json.dumps(['parser', ET.tostring(node, encoding='unicode'), want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    # 2. Dedicated suites: direct 4a40b17c/4a4a8b0c/4a10335c + lifecycle/owner/no-Fight/reapply
    direct_visibility_cases(o, p, counts, digest)
    owner_target_source_and_lifecycle_cases(o, p, counts, digest)

    # 3. Fresh oracle instance for real cache/Set loader (extracts the 1 real source <ModInvisibility Name="Invisibility" />)
    o = OriginalModInvisibility()
    corpus = []
    if not args.smoke:
        o.prepare(paths[1].read_bytes())
        o.load_cache()
        corpus = [n for ts in o.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/ModInvisibility')]
        if len(corpus) != 1:
            raise RuntimeError(f'Source ModInvisibility record count changed: {len(corpus)}')
    directed = directed_nodes()
    counts['source_action_records'] = len(corpus)
    counts['directed_cases'] = len(directed)
    print('Source ModInvisibility records:', len(corpus), flush=True)

    # 4. Composed suite across the 1 source record + all directed records (all 15 supported Action kinds!)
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
            + '<SetModFrames Name="Invisibility" Frames="?Variable[EffectStep]+1"/>'
            + '<SetVariable Name="SeenBullet" Value="?PlayerParameter[Me].MagicBullet"/>'
            + '<AddMagicCharge Player="Enemy" Value="0.35" Frames="?Variable[EffectStep]+1"/>'
            + '<AddBullets Player="Enemy" BulletType="MagicBullet" Value="-1" Frames="?Variable[EffectStep]+1"/>'
            + '<ClearMods Name="Invisibility"/>'
        )
        response = e.block(
            '<ModInvisibility Name="RespInv" Player="Enemy" Frames="1"/>'
            + '<ClearMods Name="NestedAnchor"/>',
            '<ModExpires Name="A"/>',
            '<ModExists Name="A" Not="1"/>',
        )
        inner = e.block(
            '<ClearMods Name="RespInv"/>'
            + '<SetCooldown Button="Ranged" Frames="2"/>',
            '<ModExpires Name="NestedAnchor" Namespace="Nested"/>',
            '<ModExists Name="RespInv"/>',
        )
        remote = e.block('<ModFlag Name="Remote" Namespace="NS" Frames="1"/>', owner=1, identity=2, mask=0)
        blocks = [primary, response, inner, remote]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'ModInvisibility composed payload {index}: {want}/{got}')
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
            entries = make_entries(j % 4)
            o.setup_visibility(entries)
            p.setup_visibility(entries)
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
                oh = o.trace_visibility()
                ph = p.trace_visibility()
                orh = o.trace_program_runs()
                prh = p.trace_program_runs()
                calls = []
                peak = [0]

                def observe(uc, pc, size, context):
                    nonlocal primary_calls
                    calls.append(pc)
                    if pc == 0x4a6fb1b8 and o.read32(uc.reg_read(UC_ARM_REG_R1) + 12) == o.actions[0]:
                        primary_calls += 1

                ch = [o.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc) for pc in (0x4a6fb1b8, 0x4a40b17c, 0x4a6fd408, 0x4a6fefe4)]

                def depth(uc, access, address, size, value, context):
                    peak[0] = max(peak[0], value)

                dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
                try:
                    expected = o.execute(op, indices, j % 2, (j // 2) % 2)
                    actual = p.execute(op, indices, j % 2, (j // 2) % 2)
                except Exception as error:
                    raise RuntimeError(f'ModInvisibility case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh + [orh] + ch:
                        o.uc.hook_del(h)
                    for h in (prh, dh) + ((ph,) if ph is not None else ()):
                        p.arm.uc.hook_del(h)
                random = o.read32(o.random_address())
                usage = o.usage_snapshot()
                osnap_b, oraid = o.bullets_snapshot()
                if expected != actual or o.visibility_snapshot() != p.visibility_snapshot() or p.visibility_snapshot() != p.visibility_snapshot(True) or o.vis_writes != p.vis_writes or osnap_b != p.bullets_snapshot() or p.bullets_snapshot() != p.bullets_snapshot(True) or o.program_runs != p.program_runs or o.query_trace != p.query_trace or o.delivery_trace != p.delivery_trace or random != p.random.value or usage != p.usage_snapshot(False) or usage != p.usage_snapshot(True):
                    raise RuntimeError(f'ModInvisibility state {index}/{j}/{op}: vis {o.visibility_snapshot()}/{p.visibility_snapshot()}; writes {o.vis_writes}/{p.vis_writes}; runs {o.program_runs}/{p.program_runs}')
                for fn in ('damage_snapshot', 'scale_snapshot', 'impulse_snapshot', 'cooldown_snapshot', 'interval_snapshot', 'hit_snapshot'):
                    if getattr(o, fn)() != getattr(p, fn)() or getattr(p, fn)() != getattr(p, fn)(True):
                        raise RuntimeError('Composed model differs: ' + fn)
                if calls.count(0x4a6fd408) != calls.count(0x4a6fefe4):
                    raise RuntimeError('PerkStart called outside SetModFrames control')
                counts['setmodframes_calls'] += calls.count(0x4a6fefe4)
                counts['phases'] += 1
                counts['query_boundaries'] += len(o.query_trace)
                counts['program_runs'] += len(o.program_runs)
                counts['body_calls'] += calls.count(0x4a6fb1b8)
                counts['restore_calls'] += max(0, calls.count(0x4a40b17c) - calls.count(0x4a6fb1b8))
                counts['start_calls'] += calls.count(0x4a6fd408)
                counts['ordered_writes'] += len(o.vis_writes)
                counts['setvisible_calls'] += o.vis_setvisible_calls
                counts['deliveries'] += len(o.delivery_trace)
                counts['nested_phases'] += int(peak[0] > 1)
                counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                counts['no_fight_phases'] += int(not p.runtime.fight_present)
                digest.update(json.dumps([index, j, op, state_index, actual, o.visibility_snapshot(), o.vis_writes, osnap_b, random, usage, o.query_trace, o.program_runs, o.delivery_trace]).encode())
                o.state = old

            check('apply', [0])
            check('apply', [20], 1)
            check('apply', [0, 1, 2, 3, 4, 12, 13, 14, 6, 7, 8, 9, 10])
            check('apply', [11])
            check('tick')
            check('apply', [5, 15])
            check('tick')
            o.update_variable('EffectStep', c.bits(2))
            p.variable('EffectStep', c.bits(2))
            check('apply', [0, 0, 1])
            check('apply', [3, 4, 5])
            check('tick')
            o.put(0x4a902364, 0)
            p.set_fight(0)
            check('apply', [0, 1])
            check('apply', [3, 5, 15])
            check('tick')

        expected_primary = 20 if args.smoke else 40
        if primary_calls != expected_primary:
            raise RuntimeError(f'Primary ModInvisibility calls: {primary_calls} != {expected_primary}')
        counts['primary_body_calls'] += primary_calls
        if index < len(corpus):
            counts['source_body_calls'] += primary_calls
        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 5 == 0:
            print(f'ModInvisibility composed {index + 1}/{len(corpus) + len(directed)}', flush=True)

    if not counts['nested_phases'] or not counts['restore_calls'] or not counts['setvisible_calls'] or counts['start_calls'] != counts['setmodframes_calls']:
        raise RuntimeError(f'Missing nested delivery / restore / setVisible / unexpected PerkStart: {counts}')
    if args.smoke:
        print('PASS ModInvisibility smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-modinvisibility-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_modinvisibility.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-modinvisibility.py',
        'tools/sf2_modinvisibility_oracle.py',
        'engine/tests/test_perk_modinvisibility.c',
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
            'real Perk factory 6e49d8, 0x44 allocation, 4a8edb70 vtable, destructors 4a6e2fbc/4a6e34f0, parser 6e7474 (retained=1, optional base Frames +0x18, no extra attributes)',
            'real 6fb1b8 (apply, visible=0) and 700c34 case 0xf (removal/expiration, visible=1) -> 4a40b268 Fight singleton check -> 4a40b17c -> 4a3f0fb4 -> 4a4ab314 -> 4a4a6f14 -> 4a495ad8(target+0x3f8) -> 4a4a8b0c first-match entry scan -> entry+4 write -> real CCSprite vtable 4a8b2af0 +0x90 (4a10335c -> 4a027954 / 4a042b30) in exact +0x138 -> +0x140 -> +0x13c order',
            'real Fight-present and no-Fight retention, ClearMods/SetModFrames/ModExists/timer/nested ModExpires delivery (including expire->reapply cycle) and Trigger destructors 4a6f8e18/4a6e2fbc/4a6e34f0',
        ],
        fixtures=[
            'indexed Fight registrations and current SkeletonRenderer/part/CCSprite (vtable 4a8b2af0, m_bHasChildren=0) fields; no full Fight/SceneView/CCSprite constructors',
            'the 1 real source ModInvisibility Action (<ModInvisibility Name="Invisibility" /> from Lynx invisibility perk) kept whole after real cache/Set loader; synthetic compositions are not full source Triggers',
            'stable capacity 128 active/name vectors and monotonic record pool',
        ],
        limitations=[
            '6 other Action kinds, rating, full runtime destructors, constructors, forced caller and other observers remain',
            'recursive CCSprite child dirty propagation (m_bHasChildren != 0) and later PICA200/Cocos2d render consumption are outside this bounded projection',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-modinvisibility' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS ModInvisibility', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
