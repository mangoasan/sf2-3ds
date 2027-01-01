#!/usr/bin/env python3
"""Real SetTactic kind-16 parser, real tacticSettings.xml loader (4a440fe4/4a42e3ac/4a43760c), 4a6fb4d0/4a49721c/4a443294/4a42dcf4 runtime and nested ModExpires."""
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
from sf2_settactic_oracle import OriginalSetTactic

spec = importlib.util.spec_from_file_location('settactic_modinv', ROOT / 'tools/verify-perk-modinvisibility.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
bullets_mod = v.v
amc_mod = v.amc_mod
dmod = v.dmod
m = v.m
c = v.c
e = v.e
s = v.s
U = v.U
Text = v.Text


class TacticEntry(C.Structure):
    _fields_ = [('name', Text), ('handle', U)]


class Tactics(C.Structure):
    _fields_ = [
        ('entries', C.c_void_p),
        ('entry_count', C.c_size_t),
        ('fallback_handle', U),
        ('actor_tactics', C.c_void_p),
        ('actor_count', C.c_size_t),
    ]


class Portable(v.Portable):
    def __init__(self, hard):
        super().__init__(hard)
        self.native.sf2_perk_tactic_apply.argtypes = [C.c_void_p, U, Text]

    def setup_tactics(self, entries, initial_handles=(901, 902), fallback_handle=0):
        self.tactic_addresses = {}
        self.tactic_nat_entries = self.hold((TacticEntry * max(len(entries), 1))())
        entry_words = []
        for idx, (name, handle) in enumerate(entries):
            t, w = self.text(name)
            self.tactic_nat_entries[idx] = TacticEntry(t, handle & 0xffffffff)
            entry_words += w + [handle & 0xffffffff]
        ep = self.words(entry_words) if entries else 0
        self.tactic_nat_actors = self.hold((U * len(initial_handles))(*(h & 0xffffffff for h in initial_handles)))
        self.tactic_arm_actors = self.words([h & 0xffffffff for h in initial_handles])
        for actor in range(len(initial_handles)):
            self.tactic_addresses[self.tactic_arm_actors + 4 * actor] = actor
        self.tactic_ctx = self.hold(Tactics(
            C.addressof(self.tactic_nat_entries) if entries else 0,
            len(entries),
            fallback_handle & 0xffffffff,
            C.addressof(self.tactic_nat_actors),
            len(initial_handles),
        ))
        self.tactic_arm = self.words([
            ep,
            len(entries),
            fallback_handle & 0xffffffff,
            self.tactic_arm_actors,
            len(initial_handles),
        ])
        self.runtime.tactics = C.addressof(self.tactic_ctx)
        self.arm.uc.mem_write(self.runtime_arm + 88, struct.pack('<I', self.tactic_arm))

    def tactics_snapshot(self, arm=False):
        n = len(self.tactic_nat_actors)
        if arm:
            return [self.arm.read32(self.tactic_arm_actors + 4 * i) for i in range(n)]
        return [int(self.tactic_nat_actors[i]) for i in range(n)]

    def trace_tactics(self):
        self.tactic_writes = []
        if not self.tactic_addresses:
            return None

        def write(uc, access, address, size, value, context):
            actor = self.tactic_addresses.get(address)
            if actor is not None:
                if size != 4:
                    raise RuntimeError(f'Unexpected C tactic write size={size} actor={actor}')
                self.tactic_writes.append([actor, value & 0xffffffff])

        return self.arm.uc.hook_add(
            UC_HOOK_MEM_WRITE, write,
            begin=min(self.tactic_addresses),
            end=max(self.tactic_addresses) + 3,
        )


def parser_nodes():
    for name, ns, fr, pl in itertools.product(
        (None, '', 'Shogun_Aggressive', 'Lynx_Invisible', 'Unknown'),
        (None, '', 'NS'),
        (None, '', '1', '?Variable[EffectStep]+1'),
        (None, 'Me', 'Enemy', 'Both'),
    ):
        node = ET.Element('SetTactic')
        for k, v0 in (('Name', name), ('Namespace', ns), ('Frames', fr), ('Player', pl)):
            if v0 is not None:
                node.set(k, v0)
        yield node
    yield ET.Element('SetTactic', Name='Shogun', Tactic='Lynx_Ranged', TacticName='Standard', name='Careful', Value='1')
    yield ET.Element('SetTactic', Tactic='Shogun', Value='Standard')


def direct_tactic_cases(o, p, counts, digest):
    """Direct 4a49721c -> 4a443294 -> 4a42dcf4 -> 4a435898 across real tacticSettings.xml and custom tables."""
    blocks = [e.block('<SetTactic Name="Shogun"/>')]
    o.build_fight(blocks)
    p.begin_fight(blocks, o.names)
    actors, f = m.fields(0)
    o.setup_fight(blocks, actors, f, 'Earlier')
    p.setup_fight(blocks, actors, f, 'Earlier')

    # Table configurations:
    # 0: real 13 tactics from tacticSettings.xml, fallback=0
    # 1: real 13 tactics from tacticSettings.xml, fallback=777 (non-zero _DAT_4a902b24)
    # 2: custom table with empty name "" + duplicate "Dup"
    # 3: empty table, fallback=0
    # 4: empty table, fallback=555
    configs = [
        ('real', None, 0),
        ('real', None, 777),
        ('custom', [('Alpha', 11), ('', 22), ('Dup', 33), ('Dup', 44), ('Beta', 55)], 0),
        ('custom', [], 0),
        ('custom', [], 555),
    ]
    queries = [
        'Standard', 'NoTables', 'UseTables', 'Sensei',
        'Lynx_Ranged', 'Shogun', 'Shogun_Aggressive', 'Titan_Aggressive',
        'Careful', 'Aggressive', 'Beginner', 'Lynx_Invisible',
        'shogun', 'Shogun ', ' Shogun', 'Unknown', '', 'Dup', 'Alpha', 'Beta',
    ]
    for cfg_id, (mode, custom_entries, fallback) in enumerate(configs):
        for target in (0, 1):
            entries = o.setup_tactics(mode=mode, initial_handles=(901, 902), custom_entries=custom_entries, fallback_handle=fallback)
            p.setup_tactics(entries, initial_handles=(901, 902), fallback_handle=fallback)
            for q in queries:
                oh = o.trace_tactics()
                ph = p.trace_tactics()
                try:
                    # Build real std::string on guest stack/scratch and call real 4a49721c(target, &str)
                    o.string(0x1005a000, q)
                    o.call(0x4a49721c, 0x10040000 + 0x1000 * target, 0x1005a000)
                    nt, nw = p.text(q)
                    st = p.native.sf2_perk_tactic_apply(C.byref(p.tactic_ctx), target, nt)
                    ot = p.arm.call(p.arm.symbols['sf2_perk_tactic_apply'], p.tactic_arm, target, *nw)
                finally:
                    for h in oh:
                        o.uc.hook_del(h)
                    if ph is not None:
                        p.arm.uc.hook_del(ph)
                if st or ot:
                    raise RuntimeError(f'Direct tactic failed cfg={cfg_id} target={target} q={q!r}: {st}/{ot}')
                want = o.tactics_snapshot()
                got = p.tactics_snapshot()
                got_arm = p.tactics_snapshot(True)
                if want != got or got != got_arm or o.tactic_writes != p.tactic_writes:
                    raise RuntimeError(f'Direct tactic mismatch cfg={cfg_id} target={target} q={q!r}:\n  orig={want}\n  nat ={got}\n  arm ={got_arm}\n  ow={o.tactic_writes}\n  pw={p.tactic_writes}')
                counts['direct_body_cases'] += 1
                counts['direct_writes'] += len(o.tactic_writes)
                counts['direct_lookups'] += o.tactic_lookup_calls
                digest.update(json.dumps(['direct', cfg_id, target, q, want, o.tactic_writes, o.tactic_lookup_calls]).encode())
    o.call(0x4a6f8e18, o.trigger)
    counts['destructors'] += 1


def owner_target_source_and_fight_cases(o, p, counts, digest):
    """Verify owner/target/source independence, Fight=0/1 independence, nonretained, NO stats/NO PerkStart."""
    blocks = [
        e.block(
            '<SetTactic Name="Shogun_Aggressive" Player="Me" Frames="?Variable[EffectStep]+1"/>'
            '<SetTactic Name="Lynx_Invisible" Player="Enemy" Frames="2"/>'
            '<SetTactic Name="UnknownTactic" Player="Me" Frames="3"/>'
            '<SetTactic Name="Titan_Aggressive" Player="Enemy"/>'
            '<SetTactic Name="Shogun" Player="Me"/>'
            '<SetTactic Name="Lynx_Ranged" Player="Enemy"/>',
            owner=0, identity=1, mask=0,
        ),
    ]
    want = o.build_fight(blocks)
    got = p.begin_fight(blocks, o.names)
    if want != got:
        raise RuntimeError(f'Owner suite parser mismatch: {want}/{got}')

    for case in range(32):
        owner = case % 2
        incoming = (case // 2) % 2
        source = (case // 4) % 2
        fight = (case // 8) % 2
        fallback = 0 if (case // 16) % 2 == 0 else 777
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
        entries = o.setup_tactics(mode='real', initial_handles=(901, 902), fallback_handle=fallback)
        p.setup_tactics(entries, initial_handles=(901, 902), fallback_handle=fallback)

        for step_idx, indices in enumerate(([0, 1], [2, 3], [4, 5])):
            oh = o.trace_tactics()
            ph = p.trace_tactics()
            orh = o.trace_program_runs()
            prh = p.trace_program_runs()
            forbidden = []

            def obs_forbid(uc, pc, sz, ctx):
                forbidden.append(pc)

            fh = [o.uc.hook_add(UC_HOOK_CODE, obs_forbid, begin=pc, end=pc) for pc in (0x4a6fc970, 0x4a6fd408, 0x4a202560)]
            try:
                expected = o.execute('apply', indices, incoming, source)
                actual = p.execute('apply', indices, incoming, source)
            finally:
                for h in oh + [orh] + fh:
                    o.uc.hook_del(h)
                for h in (prh,) + ((ph,) if ph is not None else ()):
                    p.arm.uc.hook_del(h)
            if forbidden:
                raise RuntimeError(f'SetTactic called forbidden stats/PerkStart/notify: {forbidden}')
            if expected != actual or actual[0][0] != [] or actual[0][4] != [[101], [202]] or o.tactics_snapshot() != p.tactics_snapshot() or p.tactics_snapshot() != p.tactics_snapshot(True) or o.tactic_writes != p.tactic_writes or o.program_runs != p.program_runs:
                raise RuntimeError(f'Owner case={case} step={step_idx} mismatch:\n  orig={o.tactics_snapshot()}\n  nat ={p.tactics_snapshot()}\n  ow={o.tactic_writes}\n  pw={p.tactic_writes}')
            counts['owner_phases'] += 1
            counts['owner_writes'] += len(o.tactic_writes)
            digest.update(json.dumps(['owner', case, step_idx, actual, o.tactics_snapshot(), o.tactic_writes, o.program_runs]).encode())
        counts['owner_cases'] += 1
    for trigger in o.triggers:
        o.call(0x4a6f8e18, trigger)
        counts['destructors'] += 1


def explicit_removal_cases(o, p, counts, digest):
    """Verify explicit 700c34 case 0x10 removal: reevaluates Frames, NO tactic undo, NO ModExpires."""
    blocks = [
        e.block(
            '<SetTactic Name="Shogun_Aggressive" Namespace="NS" Frames="?Variable[EffectStep]+1"/>'
            '<SetTactic Name="Lynx_Invisible" Player="Enemy" Namespace="NS"/>'
            '<ModFlag Name="KeepMe" Namespace="NS" Frames="1"/>',
            owner=0, identity=1, mask=0,
        ),
        e.block(
            '<SetVariable Name="ShouldNotFire" Value="1"/>',
            events='<ModExpires Name="Shogun_Aggressive"/>',
            owner=0, identity=1, mask=(1 << 11),
        ),
    ]
    o.build_fight(blocks)
    p.begin_fight(blocks, o.names)
    for idx in range(16):
        fight = idx % 2
        action_idx = (idx // 2) % 2
        target = (idx // 4) % 2
        use_tick = (idx // 8) % 2
        actors, f = m.fields(idx % 8)
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        o.put(0x4a902364, 0x10030000 if fight else 0)
        p.set_fight(fight)
        entries = o.setup_tactics(mode='real', initial_handles=(6, 12), fallback_handle=0)
        p.setup_tactics(entries, initial_handles=(6, 12), fallback_handle=0)

        # Inject an explicit active SetTactic record without modifying parsed retained byte (0).
        rec_o = o.call(0x4a78f3e8, 56)
        o.uc.mem_write(rec_o, bytes(56))
        o.uc.mem_write(rec_o, b'\x01')
        o.put(rec_o + 4, 0x10040000 + (1 - target) * 0x1000)
        o.put(rec_o + 8, 0x10040000 + target * 0x1000)
        o.put(rec_o + 12, o.actions[action_idx])
        o.put(rec_o + 16, c.bits(5.0))
        o.put(rec_o + 20, 1)
        vec = o.call(0x4a78f3e8, 16)
        o.put(vec, rec_o)
        for off, val in ((16, vec), (20, vec + 4), (24, vec + 16)):
            o.put(o.state + off, val)
        nv = o.call(0x4a78f3e8, 16)
        o.put(nv, o.actions[action_idx] + 0x1c)
        for off, val in ((28, nv), (32, nv + 4), (36, nv + 16)):
            o.put(o.state + off, val)

        rec_nat = p.hold(m.Record(C.addressof(p.data[action_idx]), 1, 1 - target, target, c.bits(5.0), 1))
        rec_arm = p.words([p.data_arm[action_idx], 1, 1 - target, target, c.bits(5.0), 1])
        C.cast(p.state.records, C.POINTER(C.c_void_p))[0] = C.addressof(rec_nat)
        p.state.count = 1
        p.arm.uc.mem_write(p.arm.read32(p.state_arm), struct.pack('<I', rec_arm))
        p.arm.uc.mem_write(p.state_arm + 4, struct.pack('<I', 1))

        oh = o.trace_tactics()
        ph = p.trace_tactics()
        orh = o.trace_program_runs()
        prh = p.trace_program_runs()
        op = 'tick' if use_tick else 'sweep'
        try:
            expected = o.execute(op)
            actual = p.execute(op)
        finally:
            for h in oh + [orh]:
                o.uc.hook_del(h)
            for h in (prh,) + ((ph,) if ph is not None else ()):
                p.arm.uc.hook_del(h)
        rec_frames_o = o.read32(rec_o + 20)
        rec_elapsed_o = o.read32(rec_o + 16)
        rec_frames_c = int(rec_nat.frames)
        rec_elapsed_c = int(rec_nat.elapsed_bits)
        rec_frames_a = p.arm.read32(rec_arm + 20)
        rec_elapsed_a = p.arm.read32(rec_arm + 16)
        if expected != actual or o.tactics_snapshot() != [6, 12] or p.tactics_snapshot() != [6, 12] or p.tactics_snapshot(True) != [6, 12] or o.tactic_writes != [] or p.tactic_writes != [] or o.program_runs != p.program_runs or (rec_frames_o, rec_elapsed_o) != (rec_frames_c, rec_elapsed_c) or (rec_frames_c, rec_elapsed_c) != (rec_frames_a, rec_elapsed_a) or o.delivery_trace != []:
            raise RuntimeError(f'Explicit removal {idx} mismatch: frames={(rec_frames_o, rec_frames_c, rec_frames_a)} elapsed={(rec_elapsed_o, rec_elapsed_c, rec_elapsed_a)} tactics={o.tactics_snapshot()}/{p.tactics_snapshot()}')
        counts['explicit_removal_cases'] += 1
        digest.update(json.dumps(['explicit', idx, rec_frames_o, rec_elapsed_o, o.tactics_snapshot(), o.program_runs]).encode())
    for trigger in o.triggers:
        o.call(0x4a6f8e18, trigger)
        counts['destructors'] += 1


def directed_nodes():
    rows = [
        dict(Name='Shogun_Aggressive', Frames='1'),
        dict(Name='Shogun', Player='Enemy', Frames='2'),
        dict(Name='Lynx_Invisible', Namespace='NS', Frames='?Variable[EffectStep]+1'),
        dict(Name='Lynx_Ranged', Player='Enemy', Namespace='NS', Frames='?Variable[EffectStep]+1'),
        dict(Name='Titan_Aggressive'),
        dict(Name='Titan_Aggressive', Player='Enemy', Frames='1'),
        dict(Name='Standard', Frames='0'),
        dict(Name='Careful', Player='Enemy', Frames='-1'),
        dict(Name='Beginner'),
        dict(Name='Sensei', Player='Enemy'),
        dict(Name='shogun', Frames='1'),
        dict(Name='UnknownTactic', Player='Enemy', Frames='?Variable[EffectStep]+1'),
        dict(Name='', Frames='1'),
        dict(Frames='2'),
    ]
    return [ET.Element('SetTactic', row) for row in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()
    paths = [
        INPUT / 'ShadowFight2.elf',
        INPUT / 'unpacked/files/assets/perks.xml',
        INPUT / 'unpacked/files/assets/internalSettings.xml',
        INPUT / 'unpacked/files/assets/animations/moves.xml',
        INPUT / 'unpacked/files/assets/tacticSettings.xml',
    ]
    hashes = {x: sha256(x.read_bytes()) for x in paths}
    tactic_xml = paths[4].read_bytes()

    o = OriginalSetTactic(tactic_xml)
    p = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        loaded_source_tactics=len(o.real_tactic_names),
        parser_cases=0,
        direct_body_cases=0, direct_writes=0, direct_lookups=0,
        owner_cases=0, owner_phases=0, owner_writes=0,
        explicit_removal_cases=0,
        source_action_records=0, directed_cases=0, cases=0, phases=0,
        ordered_writes=0, tactic_lookups=0, body_calls=0,
        primary_body_calls=0, source_body_calls=0,
        start_calls=0, setmodframes_calls=0, query_boundaries=0, program_runs=0,
        deliveries=0, nested_phases=0, peak_delivery_depth=0, no_fight_phases=0, destructors=0,
    )

    # 1. Parser suite
    for node in parser_nodes():
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got or 0x50 not in o.allocations:
            raise RuntimeError(f'SetTactic parser {ET.tostring(node)}: {want}/{got}')
        counts['parser_cases'] += 1
        digest.update(json.dumps(['parser', ET.tostring(node, encoding='unicode'), want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    # 2. Dedicated suites: direct 4a49721c/4a443294/4a42dcf4, owner/Fight=0/1/stats, explicit 700c34 removal
    direct_tactic_cases(o, p, counts, digest)
    owner_target_source_and_fight_cases(o, p, counts, digest)
    explicit_removal_cases(o, p, counts, digest)

    # 3. Fresh oracle instance for real cache/Set loader (extracts all 5 real source <SetTactic> records)
    o = OriginalSetTactic(tactic_xml)
    corpus = []
    if not args.smoke:
        o.prepare(paths[1].read_bytes())
        o.load_cache()
        corpus = [n for ts in o.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/SetTactic')]
        if len(corpus) != 5:
            raise RuntimeError(f'Source SetTactic record count changed: {len(corpus)}')
    directed = directed_nodes()
    counts['source_action_records'] = len(corpus)
    counts['directed_cases'] = len(directed)
    print('Source SetTactic records:', len(corpus), [n.get('Name') for n in corpus], flush=True)

    # 4. Composed suite across all 5 source records + all directed records (all 16 supported Action kinds!)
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
            + '<ModInvisibility Name="Invisibility" Frames="2"/>'
            + '<ClearMods Name="Invisibility"/>'
        )
        response = e.block(
            '<SetTactic Name="Shogun" Player="Enemy"/>'
            + '<ClearMods Name="NestedAnchor"/>',
            '<ModExpires Name="A"/>',
            '<ModExists Name="A" Not="1"/>',
        )
        inner = e.block(
            '<SetTactic Name="Lynx_Ranged"/>'
            + '<SetCooldown Button="Ranged" Frames="2"/>',
            '<ModExpires Name="NestedAnchor" Namespace="Nested"/>',
            '<ModExists Name="NestedAnchor" Not="1"/>',
        )
        remote = e.block('<ModFlag Name="Remote" Namespace="NS" Frames="1"/>', owner=1, identity=2, mask=0)
        blocks = [primary, response, inner, remote]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'SetTactic composed payload {index}: {want}/{got}')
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
            vis_entries = v.make_entries(j % 4)
            o.setup_visibility(vis_entries)
            p.setup_visibility(vis_entries)
            tactic_entries = o.setup_tactics(mode='real', initial_handles=(901, 902), fallback_handle=0 if (j % 2 == 0) else 777)
            p.setup_tactics(tactic_entries, initial_handles=(901, 902), fallback_handle=0 if (j % 2 == 0) else 777)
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
                oh = o.trace_tactics()
                ph = p.trace_tactics()
                orh = o.trace_program_runs()
                prh = p.trace_program_runs()
                calls = []
                peak = [0]

                def observe(uc, pc, size, context):
                    nonlocal primary_calls
                    calls.append(pc)
                    if pc == 0x4a6fb4d0 and o.read32(uc.reg_read(UC_ARM_REG_R1) + 12) == o.actions[0]:
                        primary_calls += 1

                ch = [o.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc) for pc in (0x4a6fb4d0, 0x4a6fd408, 0x4a6fefe4)]

                def depth(uc, access, address, size, value, context):
                    peak[0] = max(peak[0], value)

                dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
                try:
                    expected = o.execute(op, indices, j % 2, (j // 2) % 2)
                    actual = p.execute(op, indices, j % 2, (j // 2) % 2)
                except Exception as error:
                    raise RuntimeError(f'SetTactic case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh + [orh] + ch:
                        o.uc.hook_del(h)
                    for h in (prh, dh) + ((ph,) if ph is not None else ()):
                        p.arm.uc.hook_del(h)
                random = o.read32(o.random_address())
                usage = o.usage_snapshot()
                osnap_b, _ = o.bullets_snapshot()
                if expected != actual or o.tactics_snapshot() != p.tactics_snapshot() or p.tactics_snapshot() != p.tactics_snapshot(True) or o.tactic_writes != p.tactic_writes or o.visibility_snapshot() != p.visibility_snapshot() or p.visibility_snapshot() != p.visibility_snapshot(True) or osnap_b != p.bullets_snapshot() or p.bullets_snapshot() != p.bullets_snapshot(True) or o.program_runs != p.program_runs or o.query_trace != p.query_trace or o.delivery_trace != p.delivery_trace or random != p.random.value or usage != p.usage_snapshot(False) or usage != p.usage_snapshot(True):
                    raise RuntimeError(f'SetTactic state {index}/{j}/{op}: tac {o.tactics_snapshot()}/{p.tactics_snapshot()}; writes {o.tactic_writes}/{p.tactic_writes}; runs {o.program_runs}/{p.program_runs}')
                for fn in ('damage_snapshot', 'scale_snapshot', 'impulse_snapshot', 'cooldown_snapshot', 'interval_snapshot', 'hit_snapshot'):
                    if getattr(o, fn)() != getattr(p, fn)() or getattr(p, fn)() != getattr(p, fn)(True):
                        raise RuntimeError('Composed model differs: ' + fn)
                if calls.count(0x4a6fd408) != calls.count(0x4a6fefe4):
                    raise RuntimeError('PerkStart called outside SetModFrames control')
                counts['setmodframes_calls'] += calls.count(0x4a6fefe4)
                counts['phases'] += 1
                counts['query_boundaries'] += len(o.query_trace)
                counts['program_runs'] += len(o.program_runs)
                counts['body_calls'] += calls.count(0x4a6fb4d0)
                counts['tactic_lookups'] += o.tactic_lookup_calls
                counts['start_calls'] += calls.count(0x4a6fd408)
                counts['ordered_writes'] += len(o.tactic_writes)
                counts['deliveries'] += len(o.delivery_trace)
                counts['nested_phases'] += int(peak[0] > 1)
                counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                counts['no_fight_phases'] += int(not p.runtime.fight_present)
                digest.update(json.dumps([index, j, op, state_index, actual, o.tactics_snapshot(), o.tactic_writes, o.visibility_snapshot(), osnap_b, random, usage, o.query_trace, o.program_runs, o.delivery_trace]).encode())
                o.state = old

            check('apply', [0])
            check('apply', [21], 1)
            check('apply', [0, 1, 2, 3, 4, 12, 13, 14, 15, 6, 7, 8, 9, 10])
            check('apply', [11])
            check('tick')
            check('apply', [5, 16])
            check('tick')
            o.update_variable('EffectStep', c.bits(2))
            p.variable('EffectStep', c.bits(2))
            check('apply', [0, 0, 1])
            check('apply', [3, 4, 5])
            check('tick')
            o.put(0x4a902364, 0)
            p.set_fight(0)
            check('apply', [0, 1])
            check('apply', [3, 5, 16])
            check('tick')

        expected_primary = 20 if args.smoke else 40
        if primary_calls != expected_primary:
            raise RuntimeError(f'Primary SetTactic calls: {primary_calls} != {expected_primary}')
        counts['primary_body_calls'] += primary_calls
        if index < len(corpus):
            counts['source_body_calls'] += primary_calls
        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 5 == 0:
            print(f'SetTactic composed {index + 1}/{len(corpus) + len(directed)}', flush=True)

    if not counts['nested_phases'] or not counts['tactic_lookups'] or not counts['ordered_writes'] or counts['start_calls'] != counts['setmodframes_calls']:
        raise RuntimeError(f'Missing nested delivery / lookups / writes / unexpected PerkStart: {counts}')
    if args.smoke:
        print('PASS SetTactic smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-settactic-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_settactic.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-settactic.py',
        'tools/sf2_settactic_oracle.py',
        'engine/tests/test_perk_settactic.c',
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
            'real Perk factory 6e49d8, 0x50 allocation, 4a8edb88 vtable, destructors 4a6e3680/4a6e3ad8, parser 6e6238 (retained=0, exact Name into both +0x1c and +0x44, optional base Frames +0x18)',
            'real tacticSettings.xml template expansion 4a440fe4 and tactics loader 4a42e3ac -> 13 real Tactic constructors 4a43760c (0x648 bytes each) populating 4a902b18..4a902b20',
            'real 6fb4d0 -> 4a49721c -> 4a443294 -> 4a42dcf4 (linear exact-name scan via 4a435898 = tactic+8, first-match-wins, miss returns 4a902b24) -> conditional strne write to Computer+0x6c (ModelObject+0x634) only when tactic != NULL, independent of Fight singleton',
            'real explicit 700c34 case 0x10 removal (reevaluates optional base Frames without tactic undo or ModExpires), real nested ModExpires delivery across all 16 supported Action kinds, and Trigger destructors 4a6f8e18/4a6e3680/4a6e3ad8',
        ],
        fixtures=[
            'indexed Fight registrations and ModelObject+0x634 -> Computer+0x6c tactic handle slots; real 13 loaded Tactic objects from tacticSettings.xml plus directed custom tables (empty, empty-name, duplicate, nonzero fallback)',
            'all 5 real source SetTactic Actions from perks.xml (Shogun_Aggressive, Shogun, Lynx_Invisible, 2x Lynx_Ranged) kept whole after real cache/Set loader; synthetic compositions are not full source Triggers',
            'stable capacity 128 active/name vectors and monotonic record pool',
        ],
        limitations=[
            '5 other Action kinds (ModIcon, ApplyModEffect, ModHealthChange, Provoke, Lifesteal), rating, full runtime destructors, constructors, forced caller and other observers remain',
            'AI decision-making consumption of Computer+0x6c (4a442298/4a4432cc/4a445720) and Computer constructor 4a441894 are outside this bounded projection',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-settactic' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS SetTactic', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
