#!/usr/bin/env python3
"""Real Provoke kind-13 parser (4a6e64a4), 4a7013e4 -> 4a6fb29c -> 4a6f8fd4 -> 4a700298 runtime, dynamic PerkState creation and nested Provoke/ModExpires."""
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
from sf2_provoke_oracle import OriginalProvoke

spec = importlib.util.spec_from_file_location('provoke_settactic', ROOT / 'tools/verify-perk-settactic.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
modinv_mod = v.v
bullets_mod = v.bullets_mod
amc_mod = v.amc_mod
dmod = v.dmod
m = v.m
c = v.c
e = v.e
s = v.s
U = v.U
Text = v.Text


class ProvokeTrigger(C.Structure):
    _fields_ = [
        ('perk_identity', U),
        ('name', Text),
        ('conditions', C.c_void_p),
        ('condition_count', C.c_size_t),
        ('actions', C.c_void_p),
        ('action_count', C.c_size_t),
    ]


class Provoke(C.Structure):
    _fields_ = [
        ('triggers', C.c_void_p),
        ('trigger_count', C.c_size_t),
        ('actor_entries', C.c_void_p),
        ('actor_entry_count', C.c_size_t),
        ('extra_states', C.c_void_p),
        ('extra_count', C.c_size_t),
        ('extra_capacity', C.c_size_t),
        ('matched', C.c_void_p),
        ('matched_used', C.c_size_t),
        ('matched_capacity', C.c_size_t),
    ]


def named_block(name='', actions='', events='', conditions='', owner=0, identity=1, enabled=1, mask=0):
    attr = f' Name="{name}"' if name is not None else ''
    return (
        ET.fromstring(f'<Trigger{attr}><Events>{events}</Events><Conditions>{conditions}</Conditions><Actions>{actions}</Actions></Trigger>'),
        owner,
        identity,
        enabled,
        mask,
    )


class Portable(v.Portable):
    def setup_provoke(self, blocks, registered_actors, perk_trigger_indices=None, extra_capacity=4):
        indices = list(range(len(blocks))) if perk_trigger_indices is None else list(perk_trigger_indices)
        pts = self.hold((ProvokeTrigger * max(len(indices), 1))())
        pt_words = []
        for slot, idx in enumerate(indices):
            xml, owner, identity, enabled, mask = blocks[idx]
            events, ep, conds, cp, start, end = self.parsed[idx]
            tname = xml.get('Name', '')
            nt, nw = self.text(tname)
            acts = self.hold((C.c_void_p * max(end - start, 1))())
            for k, d in enumerate(self.data[start:end]):
                acts[k] = C.addressof(d)
            ap = self.words(self.data_arm[start:end]) if end > start else 0
            pts[slot] = ProvokeTrigger(
                identity,
                nt,
                C.addressof(conds) if len(conds) else 0,
                len(conds),
                C.addressof(acts) if end > start else 0,
                end - start,
            )
            pt_words += [identity] + nw + [cp if len(conds) else 0, len(conds), ap, end - start]
        pt_arm = self.words(pt_words) if indices else 0

        reg_list = list(registered_actors)
        reg_nat = self.hold((U * max(len(reg_list), 1))(*reg_list)) if reg_list else self.hold((U * 1)(0))
        reg_arm = self.words(reg_list) if reg_list else 0

        self.extra_ps = []
        self.extra_ps_arm = []
        for _ in range(extra_capacity):
            ar = self.hold((C.c_void_p * 128)())
            arp = self.alloc(bytes(512))
            active = m.State(C.addressof(ar), 0, 128)
            pr = self.hold((C.c_void_p * 128)())
            prp = self.alloc(bytes(512))
            pending = m.State(C.addressof(pr), 0, 128)
            pool = self.hold((m.Record * 128)())
            pp = self.alloc(bytes(24 * 128))
            old = self.hold((Text * 128)())
            op = self.alloc(bytes(8 * 128))
            ps = self.hold(e.PerkState(0, 0, 1, active, pending, C.addressof(pool), 0, 128, C.addressof(old), 0, 128))
            psa = self.words([0, 0, 1, arp, 0, 128, prp, 0, 128, pp, 0, 128, op, 0, 128])
            self.extra_ps.append(ps)
            self.extra_ps_arm.append(psa)

        ex_ptrs = self.hold((C.c_void_p * max(extra_capacity, 1))(*(C.addressof(ps) for ps in self.extra_ps)))
        ex_ptrs_arm = self.words(self.extra_ps_arm) if extra_capacity else 0

        matched_cap = 64
        matched_nat = self.hold((C.c_void_p * matched_cap)())
        matched_arm = self.alloc(bytes(4 * matched_cap))

        self.provoke_ctx = self.hold(Provoke(
            C.addressof(pts) if indices else 0,
            len(indices),
            C.addressof(reg_nat) if reg_list else 0,
            len(reg_list),
            C.addressof(ex_ptrs) if extra_capacity else 0,
            0,
            extra_capacity,
            C.addressof(matched_nat),
            0,
            matched_cap,
        ))
        self.provoke_arm = self.words([
            pt_arm,
            len(indices),
            reg_arm,
            len(reg_list),
            ex_ptrs_arm,
            0,
            extra_capacity,
            matched_arm,
            0,
            matched_cap,
        ])
        self.runtime.provoke = C.addressof(self.provoke_ctx)
        self.arm.uc.mem_write(self.runtime_arm + 92, struct.pack('<I', self.provoke_arm))

    def extra_states_snapshot(self, arm=False):
        a = self.arm
        primary = self.state
        primary_arm = self.state_arm
        count = a.read32(self.provoke_arm + 20) if arm else self.provoke_ctx.extra_count
        out = []
        for idx in range(count):
            ps = self.extra_ps[idx]
            psa = self.extra_ps_arm[idx]
            owner = a.read32(psa) if arm else ps.owner
            identity = a.read32(psa + 4) if arm else ps.perk_identity
            enabled = a.read32(psa + 8) if arm else ps.enabled
            self.state = ps.active
            self.state_arm = psa + 12
            snap = self.snapshot(arm)
            old = []
            for j in range(a.read32(psa + 52) if arm else ps.old_count):
                if arm:
                    p = a.read32(psa + 48) + 8 * j
                    val = bytes(a.uc.mem_read(a.read32(p), a.read32(p + 4))).decode() if a.read32(p + 4) else ''
                else:
                    t = C.cast(ps.old_names, C.POINTER(Text))[j]
                    val = C.string_at(t.data, t.length).decode() if t.length else ''
                old.append(val)
            pending = a.read32(psa + 28) if arm else ps.pending.count
            out.append([owner, identity, enabled, snap[0], snap[1], old, pending])
        self.state = primary
        self.state_arm = primary_arm
        return sorted(out, key=lambda row: (row[0], row[1]))


def parser_nodes():
    for trig, name, ns, fr, pl in itertools.product(
        (None, '', 'Slave', 'SetFlagFakeAnimation', 'slave', 'Slave '),
        (None, '', 'Outer'),
        (None, '', 'NS'),
        (None, '', '1', '?Variable[EffectStep]+1'),
        (None, 'Me', 'Enemy', 'Both'),
    ):
        node = ET.Element('Provoke')
        for k, val in (('Trigger', trig), ('Name', name), ('Namespace', ns), ('Frames', fr), ('Player', pl)):
            if val is not None:
                node.set(k, val)
        yield node
    yield ET.Element('Provoke', Trigger='Slave', trigger='wrong', TRIGGER='BAD', Target='Other', Value='1')
    yield ET.Element('Provoke', trigger='Slave', Target='Slave', Name='OnlyBaseName')


def setup_all_subsystems(o, p, blocks, j, registered_actors=None, perk_trigger_indices=None, fight=1):
    actors, f = m.fields(j)
    f['owner'] = blocks[0][1]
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
    reg = o.setup_provoke(blocks, registered_actors=registered_actors, perk_trigger_indices=perk_trigger_indices)
    p.setup_provoke(blocks, reg, perk_trigger_indices=perk_trigger_indices)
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
    vis_entries = modinv_mod.make_entries(j % 4)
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
    return actors, f


def directed_semantics_cases(o, p, counts, digest):
    """Targeted Provoke ARM invariants:
    - Phase 1 single pre-scan local_names snapshot across multiple matching triggers
    - Exact name match, case sensitivity, empty Trigger="" matching unnamed Trigger (ignoring Events)
    - Different perk_identity isolation
    - Outer batch ordering (prior ModFlag visible in Provoke; later Frames pre-evaluated before Provoke)
    - Disabled association (enabled=0) ignored by Provoke
    - Parent Perk+0xe8 owner preserved (NOT overwritten by target)
    - Provoked action source == provoke.target (NOT outer source!)
    - Player="Enemy" dynamic PerkState creation (including empty action_count==0 skipping sweep) vs unregistered actor
    - Player="Both" (NULL target) running Phase 1 Conditions and skipping Phase 2
    - Nested Provoke -> Provoke -> Provoke (depth 3) and Provoke -> ClearMods -> ModExpires -> Provoke (depth 4)
    - Real PERK_SHROUD_FALL sequence (SetHit + Provoke SetFlagFakeAnimation -> ModFlag SHROUD_FALL_END)
    """
    scenarios = [
        # 0: Two Slave triggers both pass Phase 1 on same pre-scan snapshot (first ClearMods does NOT block second!)
        dict(
            label='phase1_snapshot_both_pass',
            blocks=[
                named_block(None, '<ModFlag Name="Seed" Frames="3"/><Provoke Trigger="Slave"/>', owner=0, identity=1),
                named_block('Slave', '<ClearMods Name="Seed"/><ModAttributes Name="FromA" DamageFactor="5" Frames="2"/>', conditions='<ModExists Name="Seed"/>', owner=0, identity=1),
                named_block('Slave', '<ModAttributes Name="FromB" CriticalDamage="7" Frames="2"/>', conditions='<ModExists Name="Seed"/><ModExists Name="Missing" Namespace="Phase1NS" Not="1"/>', owner=0, identity=1),
                named_block('slave', '<ModAttributes Name="WrongCase" DamageFactor="99"/>', owner=0, identity=1),
                named_block('Slave', '<ModAttributes Name="OtherPerk" DamageFactor="88"/>', owner=0, identity=2),
            ],
            reg=[0, 1],
            ops=[('apply', [0, 1], 0, 1), ('apply', [1], 0, 0), ('tick', [], 0, 0)],
        ),
        # 1: Mutually exclusive Slave pair (PERK_ITEM_SPECIAL_PRECISION pattern)
        dict(
            label='precision_exclusive_pair',
            blocks=[
                named_block(None, '<Provoke Trigger="Slave"/>', owner=0, identity=1),
                named_block('Slave', '<SetModFrames Name="Icon" Frames="9"/>', conditions='<ModExists Name="Icon"/>', owner=0, identity=1),
                named_block('Slave', '<ModFlag Name="Icon" Frames="2"/>', conditions='<ModExists Name="Icon" Not="1"/>', owner=0, identity=1),
            ],
            reg=[0, 1],
            ops=[('apply', [0], 0, 0), ('apply', [0], 0, 0), ('tick', [], 0, 0)],
        ),
        # 2: Empty Trigger="" matches unnamed Trigger (ignoring Events!)
        dict(
            label='empty_trigger_matches_unnamed',
            blocks=[
                named_block('Driver', '<Provoke Trigger=""/><Provoke/>', owner=0, identity=1),
                named_block(None, '<ModAttributes Name="UnnamedHit" DamageFactor="3" Frames="2"/>', events='<RoundStageStart Name="NeverMatches"/>', conditions='<ModExists Name="UnnamedHit" Not="1"/>', owner=0, identity=1),
            ],
            reg=[0, 1],
            ops=[('apply', [0], 0, 0), ('apply', [1], 0, 0)],
        ),
        # 3: Outer batch ordering: prior ModFlag visible to Provoke, later action Frames evaluated BEFORE Provoke!
        dict(
            label='outer_batch_ordering',
            blocks=[
                named_block(None, '<ModFlag Name="Blocker" Frames="2"/><Provoke Trigger="Slave"/><ModAttributes Name="After" CriticalDamage="2" Frames="?PlayerAttribute[Me].DamageFactor"/>', owner=0, identity=1),
                named_block('Slave', '<ModAttributes Name="Boost" DamageFactor="11" Frames="2"/>', conditions='<ModExists Name="Blocker"/>', owner=0, identity=1),
            ],
            reg=[0, 1],
            ops=[('apply', [0, 1, 2], 0, 0)],
        ),
        # 4: Disabled state (enabled=0), parent owner != target, outer source != target -> source == provoke.target!
        dict(
            label='disabled_owner_source_independence',
            blocks=[
                named_block(None, '<Provoke Trigger="Slave" Frames="?PlayerAttribute[Me].DamageFactor"/>', owner=0, identity=1, enabled=0),
                named_block('Slave', '<SetHit Critical="1" Block="0"/><ModAttributes Name="HitBoost" DamageFactor="5" Frames="2"/><ChangeAdditionalDamageValue Name="Add" Value="0.5" Frames="2"/>', conditions='<GreaterEqual Value1="?PlayerAttribute[Me].DamageFactor" Value2="10"/>', owner=0, identity=1, enabled=0),
            ],
            reg=[0, 1],
            parent_owner=(1, 1),
            ops=[('apply', [0], 0, 1)],
        ),
        # 5: Player="Enemy" dynamic PerkState creation in 4a700298 (empty action_count==0 first, then Slave, then ClearMods -> ModExpires!)
        dict(
            label='enemy_dynamic_perkstate',
            blocks=[
                named_block(None, '<Provoke Player="Enemy" Trigger="EmptyAct"/><Provoke Player="Enemy" Trigger="Slave"/><Provoke Player="Enemy" Trigger="ClearSlave"/>', owner=0, identity=1),
                named_block('EmptyAct', '', owner=0, identity=1),
                named_block('Slave', '<ModFlag Name="DynFlag" Namespace="DynNS" Frames="2"/><SetHit Critical="1"/>', owner=0, identity=1),
                named_block('ClearSlave', '<ClearMods Name="DynFlag"/>', owner=0, identity=1),
                named_block('OnExp', '<ModAttributes Name="SawDynExpire" DamageFactor="9" Frames="2"/>', events='<ModExpires Name="DynFlag" Namespace="DynNS"/>', owner=0, identity=1, mask=1 << 11),
            ],
            reg=[0, 1],
            ops=[('apply', [0], 0, 0), ('apply', [1], 0, 0), ('apply', [2], 0, 0)],
        ),
        # 6: Player="Enemy" when Enemy is NOT in Fight+0x1dc (Phase 1 runs Random+ModExists, Phase 2 skips 4a700298!)
        dict(
            label='enemy_unregistered_actor',
            blocks=[
                named_block(None, '<Provoke Player="Enemy" Trigger="Slave"/>', owner=0, identity=1),
                named_block('Slave', '<ModFlag Name="ShouldNotRun" Frames="2"/>', conditions='<Random Chance="1"/><ModExists Name="X" Namespace="UnregNS" Not="1"/>', owner=0, identity=1),
            ],
            reg=[0],
            ops=[('apply', [0], 0, 0)],
        ),
        # 7: Player="Both" (NULL target): Phase 1 runs Random/ModExists/PerkStart, Phase 2 skips 4a700298
        dict(
            label='player_both_null_target',
            blocks=[
                named_block(None, '<Provoke Player="Both" Trigger="Slave"/>', owner=0, identity=1),
                named_block('Slave', '<ModFlag Name="ShouldNotRun" Frames="2"/>', conditions='<PerkStart/><Random Chance="1"/><ModExists Name="X" Namespace="BothNS" Not="1"/>', owner=0, identity=1),
            ],
            reg=[0, 1],
            ops=[('apply', [0], 0, 1)],
        ),
        # 8: Deep nesting: Provoke -> Provoke -> ClearMods -> ModExpires -> Provoke -> Provoke (depth >= 4!)
        dict(
            label='deep_nested_provoke_and_modexpires',
            blocks=[
                named_block(None, '<ModFlag Name="Latch" Namespace="DeepNS" Frames="3"/><Provoke Trigger="Step1"/>', owner=0, identity=1),
                named_block('Step1', '<Provoke Trigger="Step2"/>', owner=0, identity=1),
                named_block('Step2', '<ClearMods Name="Latch"/><ModAttributes Name="S2" DamageFactor="3" Frames="2"/>', owner=0, identity=1),
                named_block('OnLatchExp', '<Provoke Trigger="Step3"/>', events='<ModExpires Name="Latch" Namespace="DeepNS"/>', owner=0, identity=1, mask=1 << 11),
                named_block('Step3', '<Provoke Trigger="Step4"/>', owner=0, identity=1),
                named_block('Step4', '<SetTactic Name="Shogun_Aggressive"/><ModInvisibility Name="DeepInvis" Frames="2"/>', owner=0, identity=1),
            ],
            reg=[0, 1],
            ops=[('apply', [0, 1], 0, 0), ('tick', [], 0, 0)],
        ),
        # 9: Real PERK_SHROUD_FALL sequence (SetHit + Provoke SetFlagFakeAnimation -> ModFlag SHROUD_FALL_END)
        dict(
            label='shroud_fall_real_sequence',
            blocks=[
                named_block(None, '<SetHit Damage="?Root[0.1]" Critical="1" Block="0" /><Provoke Trigger="SetFlagFakeAnimation" />', owner=0, identity=1),
                named_block('SetFlagFakeAnimation', '<ModFlag Name="SHROUD_FALL_END" />', conditions='<ModExists Name="SHROUD_FALL_END" Not="1" />', owner=0, identity=1),
                named_block('EndFake', '<SetModFrames Name="SHROUD_FALL_END" Frames="1" />', owner=0, identity=1),
            ],
            reg=[0, 1],
            ops=[('apply', [0, 1], 0, 1), ('apply', [1], 0, 1), ('apply', [3], 0, 0), ('tick', [], 0, 0), ('tick', [], 0, 0)],
        ),
    ]

    for sc_idx, sc in enumerate(scenarios):
        blocks = sc['blocks']
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'Directed semantics {sc["label"]} payload mismatch:\n{want}\n{got}')
        for j in range(2):
            for fight in (1, 0):
                setup_all_subsystems(o, p, blocks, j, registered_actors=sc['reg'], fight=fight)
                if 'parent_owner' in sc:
                    ident, new_owner = sc['parent_owner']
                    o.put(0x10070000 + 0x2000 * (ident - 1) + 0xe8, 0x10040000 + new_owner * 0x1000)
                    pa = p.arm.read32(p.fight_arm + 64)
                    parents_c = C.cast(p.fight.parents, C.POINTER(U))
                    for k in range(p.fight.parent_count):
                        if parents_c[2 * k] == ident:
                            parents_c[2 * k + 1] = new_owner
                            p.arm.uc.mem_write(pa + 8 * k + 4, struct.pack('<I', new_owner))
                for op, idxs, inc, src in sc['ops']:
                    oh = o.trace_provoke()
                    peak = [0]

                    def depth(uc, access, address, size, value, context):
                        peak[0] = max(peak[0], value)

                    dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
                    try:
                        exp = o.execute(op, idxs, inc, src)
                        act = p.execute(op, idxs, inc, src)
                    except Exception as error:
                        raise RuntimeError(f'Directed {sc["label"]} j={j} fight={fight} op={op} idxs={idxs}') from error
                    finally:
                        for h in oh:
                            o.uc.hook_del(h)
                        p.arm.uc.hook_del(dh)
                    o_extra = o.extra_states_snapshot()
                    p_extra_n = p.extra_states_snapshot(False)
                    p_extra_a = p.extra_states_snapshot(True)
                    o_rng = o.read32(o.random_address())
                    o_usage = o.usage_snapshot()
                    if (
                        exp != act
                        or o_extra != p_extra_n
                        or p_extra_n != p_extra_a
                        or o.tactics_snapshot() != p.tactics_snapshot()
                        or p.tactics_snapshot() != p.tactics_snapshot(True)
                        or o.visibility_snapshot() != p.visibility_snapshot()
                        or p.visibility_snapshot() != p.visibility_snapshot(True)
                        or o.hit_snapshot() != p.hit_snapshot()
                        or p.hit_snapshot() != p.hit_snapshot(True)
                        or o.damage_snapshot() != p.damage_snapshot()
                        or p.damage_snapshot() != p.damage_snapshot(True)
                        or o.query_trace != p.query_trace
                        or o.delivery_trace != p.delivery_trace
                        or o_rng != p.random.value
                        or o_usage != p.usage_snapshot(False)
                        or o_usage != p.usage_snapshot(True)
                    ):
                        raise RuntimeError(
                            f'Directed {sc["label"]} j={j} fight={fight} op={op} mismatch!\n'
                            f'exp={exp}\nact={act}\n'
                            f'extra={o_extra} / {p_extra_n} / {p_extra_a}\n'
                            f'hits={o.hit_snapshot()} / {p.hit_snapshot()}\n'
                            f'rng={o_rng}/{p.random.value}'
                        )
                    counts['semantics_phases'] += 1
                    counts['semantics_provoke_calls'] += o.provoke_calls
                    counts['semantics_provoke_execs'] += len(o.provoke_execs)
                    counts['semantics_cond_calls'] += o.provoke_cond_calls
                    counts['semantics_dynamic_states'] += len(o_extra)
                    counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                    digest.update(json.dumps([
                        'sem', sc_idx, j, fight, op, act, o_extra, o.hit_snapshot(),
                        o.damage_snapshot(), o.tactics_snapshot(), o.visibility_snapshot(),
                        o_rng, o_usage, o.query_trace, o.delivery_trace,
                    ]).encode())
        for trig in o.triggers:
            o.call(0x4a6f8e18, trig)
            counts['destructors'] += 1
        counts['semantics_cases'] += 1


def explicit_removal_cases(o, p, counts, digest):
    """Explicit 700c34 (case 0xd): reevaluates optional base Frames, NO Provoke, NO undo, NO ModExpires."""
    blocks = [
        named_block(None, '<Provoke Name="Pr0" Trigger="Slave" Frames="?Variable[EffectStep]+3"/><Provoke Name="Pr1" Trigger="Slave"/>', owner=0, identity=1),
        named_block('Slave', '<ModFlag Name="ShouldNotFire" Frames="2"/>', owner=0, identity=1),
        named_block('OnExp', '<ModAttributes Name="ShouldNotExpire" DamageFactor="9"/>', events='<ModExpires Name="Pr0"/>', owner=0, identity=1, mask=1 << 11),
    ]
    o.build_fight(blocks)
    p.begin_fight(blocks, o.names)
    for idx, (op, fight, action_idx, target) in enumerate(itertools.product(('sweep', 'tick'), (0, 1), (0, 1), (0, 1))):
        setup_all_subsystems(o, p, blocks, idx % 2, registered_actors=[0, 1], fight=fight)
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
        p.arm.uc.mem_write(p.state_arm + 4, struct.pack('<I', 1))

        oh = o.trace_provoke()
        try:
            exp = o.execute(op)
            act = p.execute(op)
        finally:
            for h in oh:
                o.uc.hook_del(h)
        if exp != act or o.provoke_calls != 0 or len(o.provoke_execs) != 0 or o.delivery_trace != [] or p.delivery_trace != []:
            raise RuntimeError(f'Explicit removal #{idx} mismatch: calls={o.provoke_calls} execs={o.provoke_execs}')
        o_frames = o.read32(rec_o + 20)
        n_frames = int(rec_nat.frames)
        a_frames = p.arm.read32(rec_arm + 20)
        if not (o_frames == n_frames == a_frames):
            raise RuntimeError(f'Explicit removal Frames mismatch: {o_frames}/{n_frames}/{a_frames}')
        counts['explicit_removal_cases'] += 1
        digest.update(json.dumps(['explicit', idx, op, fight, action_idx, target, o_frames, act]).encode())
    for trig in o.triggers:
        o.call(0x4a6f8e18, trig)
        counts['destructors'] += 1


def load_source_provokes(original, perks_bytes):
    original.prepare(perks_bytes)
    original.load_cache()

    def element(record):
        tag, attrs, kids = record
        n = ET.Element(tag, dict(attrs))
        for child in kids:
            if child[0] != '#text':
                n.append(element(child))
        return n

    found = []
    for perk_name, triggers in original.loaded_triggers.items():
        for trigger in triggers:
            xml = element(trigger)
            for node in xml.findall('Actions/*'):
                if node.tag == 'Provoke':
                    found.append((perk_name, node))
    return found


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()

    tactic_xml = (INPUT / 'unpacked/files/assets/tacticSettings.xml').read_bytes()
    o = OriginalProvoke(tactic_xml)
    p = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        parser_cases=0,
        semantics_cases=0,
        semantics_phases=0,
        semantics_provoke_calls=0,
        semantics_provoke_execs=0,
        semantics_cond_calls=0,
        semantics_dynamic_states=0,
        explicit_removal_cases=0,
        source_action_records=0,
        directed_cases=0,
        cases=0,
        phases=0,
        provoke_calls=0,
        provoke_execs=0,
        provoke_cond_calls=0,
        dynamic_states=0,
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

    # 1. Parser suite
    for node in parser_nodes():
        trig = ET.Element('Trigger')
        ET.SubElement(trig, 'Actions').append(node)
        want = o.build_actions(trig)
        got = p.begin([node], o.names)
        if want != got:
            raise RuntimeError(f'Provoke parser differs for {ET.tostring(node)}:\n{want}\n{got}')
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1
        counts['parser_cases'] += 1
        digest.update(json.dumps(['parse', got]).encode())

    # 2. Directed Provoke semantics suite
    directed_semantics_cases(o, p, counts, digest)

    # 3. Explicit 700c34 removal suite
    explicit_removal_cases(o, p, counts, digest)

    # 4. Composed suite: ALL 20 real source Provoke records + directed Provoke records across all 17 supported kinds!
    corpus = []
    if not args.smoke:
        source_entries = load_source_provokes(o, paths[1].read_bytes())
        corpus = [node for _, node in source_entries]
        counts['source_action_records'] = len(corpus)
        if len(corpus) != 20:
            raise RuntimeError(f'Expected 20 source Provoke records in perks.xml, got {len(corpus)}')
        print(f'Source Provoke records: {len(corpus)}', flush=True)

    directed = [
        ET.Element('Provoke', Trigger='Slave'),
        ET.Element('Provoke', Trigger='SetFlagFakeAnimation'),
        ET.Element('Provoke', Trigger='Slave', Player='Enemy'),
        ET.Element('Provoke', Trigger='Slave', Player='Both'),
        ET.Element('Provoke', Trigger='Slave', Frames='?Variable[EffectStep]+2'),
        ET.Element('Provoke', Trigger='Chain', Name='PrName', Namespace='NS', Frames='1'),
        ET.Element('Provoke', Trigger=''),
        ET.Element('Provoke'),
        ET.Element('Provoke', Trigger='NoSuchTrigger'),
        ET.Element('Provoke', Trigger='slave'),
    ]
    counts['directed_cases'] = len(directed)

    for index, node in enumerate(corpus + directed):
        head = ET.tostring(node, encoding='unicode')
        # Composed fight with all 17 supported Action kinds + named Triggers for Slave, SetFlagFakeAnimation, Chain, StepB, Unnamed, and ModExpires!
        blocks = [
            # Trigger 0 (named "PrimaryDriver" so Trigger="" / missing Trigger provokes Trigger 7 instead of infinitely self-provoking!)
            named_block(
                'PrimaryDriver',
                head
                + '<ModVariable Name="V" Value="?Variable[EffectStep]+0.5" Namespace="NS" Frames="1"/>'
                + '<SetVariable Name="V" Value="?Variable[EffectStep]+1" MinValue="0.5" MaxValue="3.5"/>'
                + '<SetCooldown Button="Punch" Frames="2"/>'
                + '<ChangeImpulse MultiplierX="1.25" MultiplierY="-0.5" MultiplierZ="2"/>'
                + '<ChangeHitEffectScale Scale="1.5"/>'
                + '<ChangeAdditionalDamageValue Name="Add" Value="0.5" Namespace="NS" Frames="1"/>'
                + '<DisableInterval IntervalType="Attack"/>'
                + '<SetHit Critical="1" Block="0" Damage="?Hit[].Damage+1"/>'
                + '<AddMagicCharge Value="0.35"/>'
                + '<AddBullets BulletType="MagicBullet" Value="1"/>'
                + '<ModInvisibility Name="Inv" Namespace="NS" Frames="1"/>'
                + '<SetTactic Name="Lynx_Invisible"/>'
                + '<ModAttributes Name="Attr" DamageFactor="5" Namespace="NS" Frames="1"/>'
                + '<ModFlag Name="Flag" Namespace="NS" Frames="1"/>'
                + '<SetModFrames Name="Attr" Frames="1"/>'
                + '<ClearMods Name="Flag"/>',
                owner=0,
                identity=1,
            ),
            # Trigger 1: Name="Slave" (first Slave branch)
            named_block(
                'Slave',
                '<ModFlag Name="SlaveMark" Namespace="NS" Frames="2"/><SetTactic Name="Shogun_Aggressive"/><AddMagicCharge Value="0.25"/>',
                conditions='<ModExists Name="SlaveMark" Not="1"/>',
                owner=0,
                identity=1,
            ),
            # Trigger 2: Name="Slave" (second Slave branch: refreshes Frames via SetModFrames + updates Hit)
            named_block(
                'Slave',
                '<SetModFrames Name="SlaveMark" Frames="4"/><SetHit Shock="1"/>',
                conditions='<ModExists Name="SlaveMark"/>',
                owner=0,
                identity=1,
            ),
            # Trigger 3: Name="SetFlagFakeAnimation" (real PERK_SHROUD_FALL target name!)
            named_block(
                'SetFlagFakeAnimation',
                '<ModFlag Name="SHROUD_FALL_END" Frames="2"/><SetHit Damage="?Root[0.1]" Critical="1" Block="0"/>',
                conditions='<ModExists Name="SHROUD_FALL_END" Not="1"/>',
                owner=0,
                identity=1,
            ),
            # Trigger 4: Name="Chain" -> nested Provoke to StepB!
            named_block(
                'Chain',
                '<ModFlag Name="SelfOnce" Frames="2"/><Provoke Trigger="StepB"/>',
                owner=0,
                identity=1,
            ),
            # Trigger 5: Name="StepB"
            named_block(
                'StepB',
                '<ModInvisibility Name="ChainInvis" Frames="1"/><ChangeAdditionalDamageValue Name="ChainAdd" Value="0.75" Frames="1"/>',
                owner=0,
                identity=1,
            ),
            # Trigger 6: ModExpires handler -> provokes Slave inside ModExpires!
            named_block(
                'OnExp',
                '<ModFlag Name="SelfOnce" Frames="2"/><Provoke Trigger="Slave"/><SetTactic Name="Shogun"/>',
                events='<ModExpires Name="Flag" Namespace="NS"/>',
                owner=0,
                identity=1,
                mask=1 << 11,
            ),
            # Trigger 7: Unnamed Trigger (Name="") -> matched by Trigger="" or missing Trigger!
            named_block(
                None,
                '<ModAttributes Name="UnnamedProvoked" CriticalDamage="4" Frames="2"/>',
                conditions='<ModExists Name="UnnamedProvoked" Not="1"/>',
                owner=0,
                identity=1,
            ),
        ]

        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'Provoke composed #{index} payload differs:\n{want}\n{got}')

        primary_calls = 0
        for j in range(2 if args.smoke else 4):
            setup_all_subsystems(o, p, blocks, j, registered_actors=[0, 1], fight=1)

            def check(op, indices=()):
                nonlocal primary_calls
                oh = o.trace_provoke()
                orh = o.trace_program_runs()
                prh = p.trace_program_runs()
                calls = []
                peak = [0]

                def observe(uc, pc, size, context):
                    nonlocal primary_calls
                    calls.append(pc)
                    if pc == 0x4a7013e4 and o.read32(uc.reg_read(UC_ARM_REG_R1) + 12) == o.actions[0]:
                        primary_calls += 1

                ch = [o.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc) for pc in (0x4a7013e4, 0x4a6fd408, 0x4a6fefe4)]

                def depth(uc, access, address, size, value, context):
                    peak[0] = max(peak[0], value)

                dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
                try:
                    expected = o.execute(op, indices, j % 2, (j // 2) % 2)
                    actual = p.execute(op, indices, j % 2, (j // 2) % 2)
                except Exception as error:
                    raise RuntimeError(f'Provoke case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh + [orh] + ch:
                        o.uc.hook_del(h)
                    for h in (prh, dh):
                        p.arm.uc.hook_del(h)

                o_extra = o.extra_states_snapshot()
                p_extra_n = p.extra_states_snapshot(False)
                p_extra_a = p.extra_states_snapshot(True)
                random = o.read32(o.random_address())
                usage = o.usage_snapshot()
                osnap_b, _ = o.bullets_snapshot()
                if (
                    expected != actual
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
                        f'Provoke composed state {index}/{j}/{op} mismatch!\n'
                        f'extra={o_extra}/{p_extra_n}/{p_extra_a}\n'
                        f'tac={o.tactics_snapshot()}/{p.tactics_snapshot()}\n'
                        f'runs={o.program_runs}/{p.program_runs}'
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
                counts['provoke_calls'] += o.provoke_calls
                counts['provoke_execs'] += len(o.provoke_execs)
                counts['provoke_cond_calls'] += o.provoke_cond_calls
                counts['dynamic_states'] += len(o_extra)
                counts['deliveries'] += len(o.delivery_trace)
                counts['nested_phases'] += int(peak[0] > 1)
                counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                counts['no_fight_phases'] += int(not p.runtime.fight_present)
                digest.update(json.dumps([
                    index, j, op, actual, o_extra, o.tactics_snapshot(),
                    o.visibility_snapshot(), osnap_b, random, usage,
                    o.query_trace, o.program_runs, o.delivery_trace,
                ]).encode())

            check('apply', [0])
            check('apply', [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16])
            check('tick')
            o.update_variable('EffectStep', c.bits(2))
            p.variable('EffectStep', c.bits(2))
            check('apply', [0, 14, 16])
            check('tick')
            o.put(0x4a902364, 0)
            p.set_fight(0)
            check('apply', [0, 1, 12])
            check('tick')

        expected_primary = 8 if args.smoke else 16
        if primary_calls != expected_primary:
            raise RuntimeError(f'Primary Provoke calls: {primary_calls} != {expected_primary}')
        counts['primary_body_calls'] += primary_calls
        if index < len(corpus):
            counts['source_body_calls'] += primary_calls
        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 5 == 0:
            print(f'Provoke composed {index + 1}/{len(corpus) + len(directed)}', flush=True)

    if (
        not counts['nested_phases']
        or not counts['provoke_execs']
        or not counts['semantics_dynamic_states']
        or counts['start_calls'] != counts['setmodframes_calls']
    ):
        raise RuntimeError(f'Missing nested/provoke/dynamic/PerkStart assertions: {counts}')
    if args.smoke:
        print('PASS Provoke smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-provoke-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_provoke.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-provoke.py',
        'tools/sf2_provoke_oracle.py',
        'engine/tests/test_perk_provoke.c',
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
            'real Perk factory 6e49d8, 0x50 allocation, 4a8edba0 vtable, destructors 4a6e35e8/4a6e3c18, parser 6e64a4 (retained=0, exact Trigger into +0x44, independent Name/Namespace/Player and optional base Frames +0x18)',
            'real 4a7013e4: Fight-singleton-gated (4a40b268), 4a6fb29c lookup of (target, parent_perk) ignoring association enabled byte, single pre-scan local_names copy (4a6fbd40), exact std::string Trigger name match over Perk+0xcc..+0xd0 ignoring Events, preserving parent Perk+0xe8 owner',
            'real 4a6f8fd4 Conditions evaluation for all name-matching triggers BEFORE any provoked Actions execute, followed by synchronous 4a700298 execution for registered Fight+0x1dc actors with source=incoming=provoke.target, dynamic PerkState allocation when absent (even for 0 actions), all Frames before bodies and synchronous 4a6ff11c sweep',
            'real explicit 700c34 case 0xd removal (reevaluates optional base Frames without Provoke/undo/ModExpires), deep nested Provoke/ModExpires across all 17 supported Action kinds, and Trigger destructors 4a6f8e18/4a6e35e8/4a6e3c18',
        ],
        fixtures=[
            'indexed Fight registrations, Perk+0xcc trigger vectors and caller-owned spare PerkState pool for 4a700298 dynamic state creation; both registered and unregistered actor entries tested',
            'all 20 real source Provoke Actions from perks.xml (19x Slave + 1x SetFlagFakeAnimation from PERK_SHROUD_FALL) kept whole after real cache/Set loader; synthetic compositions are not full source Triggers',
            'stable capacity 128 active/name vectors and monotonic record pool',
        ],
        limitations=[
            '4 other Action kinds (ModIcon, ApplyModEffect, ModHealthChange, Lifesteal), rating, full runtime destructors, constructors, forced caller and other observers remain',
            'recursion depth across Provoke and ModExpires is bounded to 32 in C (returning SF2_ANIM_RANGE on overflow while preserving scratch/depth)',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-provoke' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS Provoke', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
