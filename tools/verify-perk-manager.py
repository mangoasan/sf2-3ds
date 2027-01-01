#!/usr/bin/env python3
"""Verify PerkManager lifecycle, 13-bucket trigger indexing over all 149 perks.xml definitions, forced caller (param_5 != NULL), real Fight ModExpires observers (0x4a6fd0a8 -> 0x4a202560 -> 0x4a407634 -> 0x4a4863b8 -> 0x4a485d74), update/end_frame/disable_perks/reset_all, and active/retired modifier descriptions."""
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
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_event_oracle import event_node
from sf2_perk_manager_oracle import OriginalPerkManager

spec = importlib.util.spec_from_file_location('pm_mi', ROOT / 'tools/verify-perk-modicon.py')
mi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mi)
ame = mi.ame
v = mi.v
m = mi.m
c = mi.c
e = mi.e
s = c.shared
U = mi.U
Text = mi.Text


class Variables(C.Structure):
    _fields_ = [('values', C.c_void_p), ('count', C.c_size_t), ('capacity', C.c_size_t)]


class DefTrigger(C.Structure):
    _fields_ = [
        ('perk_identity', U), ('name', Text),
        ('events', C.c_void_p), ('event_count', C.c_size_t),
        ('conditions', C.c_void_p), ('condition_count', C.c_size_t),
        ('actions', C.c_void_p), ('action_count', C.c_size_t),
    ]


class PerkDef(C.Structure):
    _fields_ = [
        ('perk_identity', U), ('name', Text),
        ('triggers', C.c_void_p), ('trigger_count', C.c_size_t),
    ]


class Assoc(C.Structure):
    _fields_ = [('perk_identity', U), ('enabled', U)]


class TriggerBucket(C.Structure):
    _fields_ = [('triggers', C.c_void_p), ('count', C.c_size_t), ('capacity', C.c_size_t)]


class ActorEntry(C.Structure):
    _fields_ = [
        ('actor', U),
        ('assocs', C.c_void_p), ('assoc_count', C.c_size_t), ('assoc_capacity', C.c_size_t),
        ('states', C.c_void_p), ('state_count', C.c_size_t), ('state_capacity', C.c_size_t),
        ('buckets', TriggerBucket * 13),
    ]


class FightQueueItem(C.Structure):
    _fields_ = [
        ('pool_in_use', U), ('actor', U), ('actor_id', U),
        ('data_present', U), ('data_text', Text), ('flag', U), ('event_code', U),
    ]


class FightEventQueue(C.Structure):
    _fields_ = [
        ('pool', C.c_void_p), ('pool_count', C.c_size_t), ('pool_capacity', C.c_size_t),
        ('queue', C.c_void_p), ('queue_count', C.c_size_t), ('queue_capacity', C.c_size_t),
        ('actor_ids', C.c_void_p), ('last_expired_present', C.c_void_p),
        ('last_expired_names', C.c_void_p), ('actor_count', C.c_size_t),
    ]


class Observer(C.Structure):
    _fields_ = [('kind', U), ('identity', U), ('target_queue', C.c_void_p)]


class ModDescription(C.Structure):
    _fields_ = [('perk_name', Text), ('action_name', Text), ('third_text', Text)]


class Manager(C.Structure):
    _fields_ = [
        ('actors', C.c_void_p), ('actor_count', C.c_size_t), ('actor_capacity', C.c_size_t),
        ('entry_pool', C.c_void_p), ('entry_used', C.c_size_t), ('entry_capacity', C.c_size_t),
        ('state_pool', C.c_void_p), ('state_used', C.c_size_t), ('state_capacity', C.c_size_t),
        ('observers', C.c_void_p), ('observer_count', C.c_size_t), ('observer_capacity', C.c_size_t),
        ('fight', C.c_void_p),
    ]


class ManagerPortable(mi.Portable):
    def __init__(self, hard):
        # Include perk_manager.c before super().__init__ compiles the native .so
        self._extra_manager_src = str(ROOT / 'engine/src/perk_manager.c')
        super().__init__(hard)
        # Re-check if perk_manager.c was compiled into native .so; if not, compile a shared lib with it
        if not hasattr(self.native, 'sf2_perk_manager_init'):
            so = temp_path('libperk-manager-native.so')
            cmd = ['clang', '-shared', '-fPIC', '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
                   '-I' + str(ROOT / 'engine/include')] + self.modules + [self._extra_manager_src, '-lm', '-o', str(so)]
            subprocess.run(cmd, check=True)
            self.native = C.CDLL(str(so))
            for name, args in {
                'sf2_perk_string_compile': [C.c_void_p, Text, C.c_void_p],
                'sf2_perk_mod_payload': [C.c_void_p, C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p, C.c_size_t],
                'sf2_test_modifier_resolve': [C.c_void_p, U, C.c_void_p, C.c_void_p, C.c_size_t, C.c_void_p],
                'sf2_perk_mod_batch': [C.c_void_p, C.c_void_p, C.c_void_p, C.c_size_t, U, U, C.c_void_p],
                'sf2_perk_mod_tick': [C.c_void_p, C.c_void_p],
                'sf2_perk_mod_attributes': [C.c_void_p, C.c_void_p, U],
                'sf2_perk_xml_bool': [Text, C.c_void_p],
                'sf2_perk_mod_icon_apply': [C.c_void_p, C.c_void_p, C.c_size_t, U, C.c_void_p, U],
            }.items():
                getattr(self.native, name).argtypes = args
        for fn, args in (
            ('sf2_perk_manager_init', [C.c_void_p, C.c_void_p]),
            ('sf2_perk_manager_observer_attach', [C.c_void_p, C.c_void_p]),
            ('sf2_perk_manager_observer_detach', [C.c_void_p, C.c_void_p]),
            ('sf2_perk_manager_add_actor', [C.c_void_p, U, C.c_void_p, C.c_size_t]),
            ('sf2_perk_manager_remove_actor', [C.c_void_p, U]),
            ('sf2_perk_manager_clear_actors', [C.c_void_p]),
            ('sf2_perk_manager_reset_actors', [C.c_void_p, C.c_void_p, C.c_void_p, C.c_void_p, C.c_size_t]),
            ('sf2_perk_manager_enable_all', [C.c_void_p]),
            ('sf2_perk_manager_deliver', [C.c_void_p, C.c_void_p, U, U, U, C.c_void_p]),
            ('sf2_perk_manager_update', [C.c_void_p, C.c_void_p]),
            ('sf2_perk_manager_end_frame', [C.c_void_p, C.c_void_p]),
            ('sf2_perk_manager_disable_perks', [C.c_void_p, C.c_void_p, U, C.c_void_p, C.c_size_t]),
            ('sf2_perk_manager_reset', [C.c_void_p, C.c_void_p]),
            ('sf2_perk_manager_active_descriptions', [C.c_void_p, U, C.c_void_p, C.c_size_t, C.c_void_p]),
            ('sf2_perk_manager_retired_descriptions', [C.c_void_p, U, C.c_void_p, C.c_size_t, C.c_void_p]),
        ):
            f = getattr(self.native, fn)
            f.argtypes = args
            f.restype = U

    def _call_both(self, name, nat_args, arm_args):
        rn = getattr(self.native, name)(*nat_args)
        ra = self.arm.call(self.arm.symbols[name], *arm_args)
        if rn != 0 or ra != 0:
            raise RuntimeError(f'{name} failed: native={rn} arm={ra}')

    def build_perks(self, perk_specs, definitions, compile_actions=True):
        """Build DefTrigger/PerkDef tables in Native C and ARM11 matching OriginalPerkManager."""
        def_names = [n.attrib['Name'] for n in definitions] if isinstance(definitions, ET.Element) else definitions
        elements = [n for sp in perk_specs for xml, _ in sp['triggers'] for n in xml.findall('Actions/*')] if compile_actions else []
        rows = super().begin(elements, def_names)
        self.perk_defs_nat = {}
        self.perk_defs_arm = {}
        self.order = []
        self.trig_meta_nat = {}
        self.trig_meta_arm = {}
        self.trig_ptrs_nat = {}
        self.trig_ptrs_arm = {}
        self.action_index_nat = {C.addressof(d): i for i, d in enumerate(self.data)}
        self.action_index_arm = {p: i for i, p in enumerate(self.data_arm)}
        act_idx = 0
        for sp in perk_specs:
            pid = sp['identity']
            pname_t, pname_w = self.text(sp['name'])
            icon_dir_t, icon_dir_w = self.text(sp.get('icon_dir', 'image/skills/'))
            def_icon_t, def_icon_w = self.text(sp.get('default_icon', 'image/skills/default.png'))
            perk_id_num = sp.get('perk_id', 70 + pid)
            tcount = len(sp['triggers'])
            t_arr = self.hold((DefTrigger * max(tcount, 1))())
            t_arm = self.alloc(bytes(36 * max(tcount, 1)))
            for local_ti, (xml, tname) in enumerate(sp['triggers']):
                ev_elems = xml.findall('Events/*')
                ev_arr = self.hold((s.Node * max(len(ev_elems), 1))())
                ev_arm = self.alloc(bytes(44 * max(len(ev_elems), 1)))
                for j, en in enumerate(ev_elems):
                    d = event_node(en)
                    ev = ev_arr[j]
                    for k in ('kind', 'invert', 'player', 'value', 'parameter', 'selected'):
                        setattr(ev, k, d[k])
                    ev.name, tw = self.text(d['name'])
                    fp = 0
                    if 'filter' in d:
                        flt = self.hold(s.Filter())
                        fw = []
                        for k in ('namespace_name', 'animation'):
                            ft, ftw = self.text(d['filter'][k])
                            setattr(flt, k, ft)
                            fw += ftw
                        for k in ('block', 'critical', 'shock', 'damage_min_bits', 'damage_max_bits', 'parent_perk'):
                            val = pid if k == 'parent_perk' else d['filter'][k]
                            setattr(flt, k, val)
                            fw.append(val)
                        fp = self.words(fw)
                        ev.filter = C.addressof(flt)
                    self.arm.uc.mem_write(
                        ev_arm + 44 * j,
                        struct.pack('<11I', ev.kind, ev.invert, ev.player, ev.value, ev.parameter, ev.selected, *tw, 0, 0, fp),
                    )
                if compile_actions:
                    cond_elems = xml.findall('Conditions/*')
                    conds_desc = [c.node(cn) for cn in cond_elems]
                    if conds_desc:
                        c.Portable.begin(self, conds_desc, append=True)
                        cond_arr, cond_arm, cond_cnt = self.nodes, self.np, len(conds_desc)
                    else:
                        cond_arr, cond_arm, cond_cnt = None, 0, 0
                    acnt = len(xml.findall('Actions/*'))
                    if acnt:
                        a_arr = self.hold((C.c_void_p * acnt)(*(C.addressof(d) for d in self.data[act_idx:act_idx + acnt])))
                        a_arm = self.words(self.data_arm[act_idx:act_idx + acnt])
                        for d, dp in zip(self.data[act_idx:act_idx + acnt], self.data_arm[act_idx:act_idx + acnt]):
                            d.perk_id = perk_id_num
                            d.perk_identity = pid
                            d.perk_name = pname_t
                            d.perk_icon_dir = icon_dir_t
                            d.perk_default_icon = def_icon_t
                            self.arm.uc.mem_write(dp + 172, struct.pack('<I', perk_id_num))
                            self.arm.uc.mem_write(dp + 192, struct.pack('<I', pid))
                            self.arm.uc.mem_write(dp + 208, struct.pack('<6I', *pname_w, *icon_dir_w, *def_icon_w))
                    else:
                        a_arr, a_arm = None, 0
                    act_idx += acnt
                else:
                    cond_arr, cond_arm, cond_cnt = None, 0, 0
                    a_arr, a_arm, acnt = None, 0, 0
                tn_t, tn_w = self.text(tname)
                t_arr[local_ti] = DefTrigger(
                    pid, tn_t,
                    C.addressof(ev_arr) if ev_elems else 0, len(ev_elems),
                    C.addressof(cond_arr) if cond_cnt else 0, cond_cnt,
                    C.addressof(a_arr) if acnt else 0, acnt,
                )
                self.arm.uc.mem_write(
                    t_arm + 36 * local_ti,
                    struct.pack(
                        '<9I', pid, *tn_w,
                        ev_arm if ev_elems else 0, len(ev_elems),
                        cond_arm if cond_cnt else 0, cond_cnt,
                        a_arm if acnt else 0, acnt,
                    ),
                )
                np_addr = C.addressof(t_arr) + C.sizeof(DefTrigger) * local_ti
                ap_addr = t_arm + 36 * local_ti
                self.trig_meta_nat[np_addr] = (pid, local_ti)
                self.trig_meta_arm[ap_addr] = (pid, local_ti)
                self.trig_ptrs_nat[(pid, local_ti)] = np_addr
                self.trig_ptrs_arm[(pid, local_ti)] = ap_addr
            pdef = self.hold(PerkDef(pid, pname_t, C.addressof(t_arr) if tcount else 0, tcount))
            pdef_arm = self.words([pid, *pname_w, t_arm if tcount else 0, tcount])
            self.perk_defs_nat[pid] = pdef
            self.perk_defs_arm[pid] = pdef_arm
        self.null_perk_nat = self.hold(PerkDef(0, Text(None, 0), 0, 0))
        self.null_perk_arm = self.words([0, 0, 0, 0, 0])
        self.step_cursor = self.cursor
        self.compile_keep = len(self.keep)
        return rows

    def setup_manager(self, perk_specs, actors, fields, actor_ids=None, fight_present=1,
                      entry_cap=16, state_cap=32, bucket_cap=128):
        """Setup runtime, Fight, 2 FightEventQueues, and call sf2_perk_manager_init."""
        super().setup(actors, fields, fight=fight_present)
        self.actor_count_cur = len(actors)
        expr = C.cast(self.runtime.expressions, C.POINTER(c.Runtime)).contents
        ca = self.hold((c.Actor * len(actors))())
        cw = []
        for i, row in enumerate(fields['actors']):
            for k in c.KEYS:
                setattr(ca[i], k, row[k])
            cw += [row[k] for k in c.KEYS] + [0] * 5
        cap = self.words(cw)
        expr.actors = C.addressof(ca)
        self.arm.uc.mem_write(self.expr_arm, struct.pack('<I', cap))
        # Wire PerkStart cache (expr+20) and Account table (expr+68)
        st_rows = fields.get('starts', [])
        sr_n = self.hold((c.Start * 16)())
        sw = []
        for i, (sname, scnt) in enumerate(st_rows):
            st_t, st_w = self.text(sname)
            sr_n[i] = c.Start(st_t, scnt & 0xffffffff)
            sw += st_w + [scnt & 0xffffffff]
        sr_a = self.words(sw + [0] * (3 * (16 - len(st_rows))))
        starts_n = self.hold(c.Map(C.addressof(sr_n), len(st_rows), 16))
        starts_a = self.words([sr_a, len(st_rows), 16])
        expr.starts = C.addressof(starts_n)
        self.arm.uc.mem_write(self.expr_arm + 20, struct.pack('<I', starts_a))
        if 'account' in fields:
            ac_rows = fields['account']
            ar_n = self.hold((c.Start * max(len(ac_rows), 1))())
            aw = []
            for i, (aname, acnt) in enumerate(ac_rows):
                at_t, at_w = self.text(aname)
                ar_n[i] = c.Start(at_t, acnt & 0xffffffff)
                aw += at_w + [acnt & 0xffffffff]
            ar_a = self.words(aw) if aw else self.alloc(bytes(12))
            acc_n = self.hold(c.Account(C.addressof(ar_n), len(ac_rows)))
            acc_a = self.words([ar_a, len(ac_rows)])
            expr.account = C.addressof(acc_n)
            self.arm.uc.mem_write(self.expr_arm + 68, struct.pack('<I', acc_a))

        pa = self.hold((s.Actor * len(actors))(*(s.Actor(*r) for r in actors)))
        pap = self.words([val for r in actors for val in r])
        ev_cap = 32
        entries = self.hold((s.Entry * ev_cap)())
        enp = self.alloc(bytes(28 * ev_cap))
        ens = self.hold(s.Namespace(C.cast(entries, C.POINTER(s.Entry)), 0, ev_cap))
        ensp = self.words([enp, 0, ev_cap])
        self.ens_nat = ens
        self.ens_arm = ensp

        ret_cap = 128
        ret_nat = self.hold((C.c_void_p * ret_cap)())
        ret_arm = self.alloc(bytes(4 * ret_cap))
        local = self.hold((Text * 128)())
        localp = self.alloc(bytes(8 * 128))
        names = self.hold((Text * 512)())
        namesp = self.alloc(bytes(8 * 512))
        views_arr = self.hold((c.Namespace * 16)())
        vp = self.alloc(bytes(16 * 16))
        parent_ids = sorted({sp['identity'] for sp in perk_specs})
        parents_nat = self.hold((U * max(2 * len(parent_ids), 2))(*[val for pid in parent_ids for val in (pid, 0)]))
        parents_arm = self.words([val for pid in parent_ids for val in (pid, 0)] or [0, 0])
        self.parent_ids = parent_ids

        self.fight = self.hold(e.Fight(
            C.addressof(ens), C.addressof(pa), len(actors),
            0, 0, 0, 0,
            m.State(C.addressof(ret_nat), 0, ret_cap),
            C.addressof(local), C.addressof(names), 128, 512,
            C.addressof(views_arr), 16,
            C.addressof(parents_nat), len(parent_ids),
            0, 0, 0, 0,
        ))
        self.fight_arm = self.words([
            ensp, pap, len(actors),
            0, 0, 0, 0,
            ret_arm, 0, ret_cap,
            localp, namesp, 128, 512,
            vp, 16,
            parents_arm, len(parent_ids),
            0, 0, 0, 0,
        ])
        self.runtime.fight = C.addressof(self.fight)
        self.arm.uc.mem_write(self.runtime_arm + 40, struct.pack('<I', self.fight_arm))

        # Bind live variable maps (matches verify-perk-modvariable.py)
        var_maps = self.hold((Variables * len(actors))())
        self.variable_arrays = []
        self.variable_arrays_arm = []
        vwords = []
        for i, extra in enumerate(fields['queries']['extras']):
            rows = self.hold((m.bind.c.Named * 64)())
            rw = []
            for j, (vname, vval) in enumerate(extra['variables']):
                vt, vw = self.text(vname)
                rows[j] = m.bind.c.Named(m.bind.h.Text(vt.data, vt.length), vval)
                rw += vw + [vval]
            rp = self.words(rw + [0] * (3 * (64 - len(extra['variables']))))
            var_maps[i] = Variables(C.addressof(rows), len(extra['variables']), 64)
            vwords += [rp, len(extra['variables']), 64]
            self.variable_arrays.append(rows)
            self.variable_arrays_arm.append(rp)
        self.variables = var_maps
        self.variables_arm = self.words(vwords)
        self.runtime.variables = C.addressof(var_maps)
        self.arm.uc.mem_write(self.runtime_arm + 48, struct.pack('<I', self.variables_arm))

        # Entry pool
        self.entry_pool_nat = self.hold((ActorEntry * entry_cap)())
        self.entry_pool_arm = self.alloc(bytes(184 * entry_cap))
        assoc_cap = max(len(perk_specs) + 8, 16)
        st_ptr_cap = max(len(perk_specs) + 8, 16)
        for ei in range(entry_cap):
            ea_nat = self.hold((Assoc * assoc_cap)())
            ea_arm = self.alloc(bytes(8 * assoc_cap))
            es_nat = self.hold((C.c_void_p * st_ptr_cap)())
            es_arm = self.alloc(bytes(4 * st_ptr_cap))
            ent = self.entry_pool_nat[ei]
            ent.actor = 0
            ent.assocs = C.addressof(ea_nat)
            ent.assoc_count = 0
            ent.assoc_capacity = assoc_cap
            ent.states = C.addressof(es_nat)
            ent.state_count = 0
            ent.state_capacity = st_ptr_cap
            ew = [0, ea_arm, 0, assoc_cap, es_arm, 0, st_ptr_cap]
            for b in range(13):
                tb_nat = self.hold((C.c_void_p * bucket_cap)())
                tb_arm = self.alloc(bytes(4 * bucket_cap))
                ent.buckets[b] = TriggerBucket(C.addressof(tb_nat), 0, bucket_cap)
                ew += [tb_arm, 0, bucket_cap]
            self.arm.uc.mem_write(self.entry_pool_arm + 184 * ei, struct.pack(f'<{len(ew)}I', *ew))

        # State pool
        self.ps_pool_nat = []
        self.ps_pool_arm = []
        for _ in range(state_cap):
            ar_n = self.hold((C.c_void_p * 64)())
            ar_a = self.alloc(bytes(4 * 64))
            pr_n = self.hold((C.c_void_p * 64)())
            pr_a = self.alloc(bytes(4 * 64))
            pl_n = self.hold((m.Record * 64)())
            pl_a = self.alloc(bytes(24 * 64))
            on_n = self.hold((Text * 64)())
            on_a = self.alloc(bytes(8 * 64))
            ps_n = self.hold(e.PerkState(
                0, 0, 1,
                m.State(C.addressof(ar_n), 0, 64),
                m.State(C.addressof(pr_n), 0, 64),
                C.addressof(pl_n), 0, 64,
                C.addressof(on_n), 0, 64,
            ))
            ps_a = self.words([0, 0, 1, ar_a, 0, 64, pr_a, 0, 64, pl_a, 0, 64, on_a, 0, 64])
            self.ps_pool_nat.append(ps_n)
            self.ps_pool_arm.append(ps_a)
        sp_nat = self.hold((C.c_void_p * state_cap)(*(C.addressof(p) for p in self.ps_pool_nat)))
        sp_arm = self.words(self.ps_pool_arm)

        act_arr_nat = self.hold((C.c_void_p * entry_cap)())
        act_arr_arm = self.alloc(bytes(4 * entry_cap))
        obs_arr_nat = self.hold((Observer * 8)())
        obs_arr_arm = self.alloc(bytes(12 * 8))

        self.mgr_nat = self.hold(Manager(
            C.addressof(act_arr_nat), 0, entry_cap,
            C.addressof(self.entry_pool_nat), 0, entry_cap,
            C.addressof(sp_nat), 0, state_cap,
            C.addressof(obs_arr_nat), 0, 8,
            C.addressof(self.fight),
        ))
        self.mgr_arm = self.words([
            act_arr_arm, 0, entry_cap,
            self.entry_pool_arm, 0, entry_cap,
            sp_arm, 0, state_cap,
            obs_arr_arm, 0, 8,
            self.fight_arm,
        ])

        # Two FightEventQueues sharing per-actor ModelObject+0x150/+0x154 bindings
        aids = actor_ids if actor_ids is not None else [1000 + i for i in range(len(actors))]
        ids_n = self.hold((U * len(actors))(*aids))
        ids_a = self.words(aids)
        lp_n = self.hold((U * len(actors))())
        lp_a = self.alloc(bytes(4 * len(actors)))
        ln_n = self.hold((Text * len(actors))())
        ln_a = self.alloc(bytes(8 * len(actors)))
        self.fq_nat = []
        self.fq_arm = []
        self.fq_backing = []
        for _ in range(2):
            qpool_n = self.hold((FightQueueItem * 32)())
            qpool_a = self.alloc(bytes(32 * 32))
            qq_n = self.hold((C.c_void_p * 64)())
            qq_a = self.alloc(bytes(4 * 64))
            fq_n = self.hold(FightEventQueue(
                C.addressof(qpool_n), 0, 32,
                C.addressof(qq_n), 0, 64,
                C.addressof(ids_n), C.addressof(lp_n), C.addressof(ln_n), len(actors),
            ))
            fq_a = self.words([qpool_a, 0, 32, qq_a, 0, 64, ids_a, lp_a, ln_a, len(actors)])
            self.fq_nat.append(fq_n)
            self.fq_arm.append(fq_a)
            self.fq_backing.append((qpool_n, qpool_a, qq_n, qq_a, lp_n, lp_a, ln_n, ln_a))

        self.rec_ids_nat = {}
        self.rec_ids_arm = {}
        self.next_rec_nat = 0
        self.next_rec_arm = 0
        self._call_both('sf2_perk_manager_init', [C.addressof(self.mgr_nat), C.addressof(self.fight)], [self.mgr_arm, self.fight_arm])

    def add_actor(self, actor, perk_identities):
        n = len(perk_identities)
        pn = self.hold((C.c_void_p * max(n, 1))(*(C.addressof(self.perk_defs_nat[p] if p else self.null_perk_nat) for p in perk_identities))) if n else None
        pa = self.words([self.perk_defs_arm[p] if p else self.null_perk_arm for p in perk_identities]) if n else 0
        self._call_both('sf2_perk_manager_add_actor', [C.addressof(self.mgr_nat), actor, C.addressof(pn) if pn else 0, n], [self.mgr_arm, actor, pa, n])

    def remove_actor(self, actor):
        self._call_both('sf2_perk_manager_remove_actor', [C.addressof(self.mgr_nat), actor], [self.mgr_arm, actor])

    def clear_actors(self):
        self._call_both('sf2_perk_manager_clear_actors', [C.addressof(self.mgr_nat)], [self.mgr_arm])

    def reset_actors(self, actor_perk_pairs):
        n = len(actor_perk_pairs)
        acts_n = self.hold((U * max(n, 1))(*(a for a, _ in actor_perk_pairs))) if n else None
        acts_a = self.words([a for a, _ in actor_perk_pairs]) if n else 0
        lists_n = []
        lists_a = []
        cnts = []
        for _, pids in actor_perk_pairs:
            cnts.append(len(pids))
            if pids:
                ln = self.hold((C.c_void_p * len(pids))(*(C.addressof(self.perk_defs_nat[p] if p else self.null_perk_nat) for p in pids)))
                la = self.words([self.perk_defs_arm[p] if p else self.null_perk_arm for p in pids])
                lists_n.append(C.addressof(ln))
                lists_a.append(la)
            else:
                lists_n.append(0)
                lists_a.append(0)
        pl_n = self.hold((C.c_void_p * max(n, 1))(*lists_n)) if n else None
        pl_a = self.words(lists_a) if n else 0
        pc_n = self.hold((C.c_size_t * max(n, 1))(*cnts)) if n else None
        pc_a = self.words(cnts) if n else 0
        self._call_both(
            'sf2_perk_manager_reset_actors',
            [C.addressof(self.mgr_nat), C.addressof(acts_n) if acts_n else 0, C.addressof(pl_n) if pl_n else 0, C.addressof(pc_n) if pc_n else 0, n],
            [self.mgr_arm, acts_a, pl_a, pc_a, n],
        )

    def enable_all(self):
        self._call_both('sf2_perk_manager_enable_all', [C.addressof(self.mgr_nat)], [self.mgr_arm])

    def observer_attach(self, queue_idx=0):
        on = self.hold(Observer(1, queue_idx + 1, C.addressof(self.fq_nat[queue_idx])))
        oa = self.words([1, queue_idx + 1, self.fq_arm[queue_idx]])
        self._call_both('sf2_perk_manager_observer_attach', [C.addressof(self.mgr_nat), C.addressof(on)], [self.mgr_arm, oa])

    def observer_detach(self, queue_idx=0):
        on = self.hold(Observer(1, queue_idx + 1, C.addressof(self.fq_nat[queue_idx])))
        oa = self.words([1, queue_idx + 1, self.fq_arm[queue_idx]])
        self._call_both('sf2_perk_manager_observer_detach', [C.addressof(self.mgr_nat), C.addressof(on)], [self.mgr_arm, oa])

    def release_fight_queue_slot(self, queue_idx, pool_index):
        qpool_n, qpool_a, *_ = self.fq_backing[queue_idx]
        qpool_n[pool_index].pool_in_use = 0
        self.arm.uc.mem_write(qpool_a + 32 * pool_index, struct.pack('<I', 0))

    def _set_ev_ns_entry(self, key, kind, word=0, text_val='', anim_obj=None):
        kt, kw = self.text(key)
        vt, vw = self.text(text_val)
        an_n, an_a = anim_obj if anim_obj is not None else (None, 0)
        # Update or insert in Native
        ents_n = C.cast(self.ens_nat.entries, C.POINTER(s.Entry))
        idx_n = None
        for i in range(self.ens_nat.count):
            k_cur = C.string_at(ents_n[i].key.data, ents_n[i].key.length).decode() if ents_n[i].key.length else ''
            if k_cur == key:
                idx_n = i
                break
        if idx_n is None:
            idx_n = self.ens_nat.count
            self.ens_nat.count += 1
        ents_n[idx_n] = s.Entry(kt, kind, word & 0xffffffff, vt, C.pointer(an_n) if an_n is not None else None)
        # Update or insert in ARM
        base_a = self.arm.read32(self.ens_arm)
        cnt_a = self.arm.read32(self.ens_arm + 4)
        idx_a = None
        for i in range(cnt_a):
            ep = base_a + 28 * i
            kl = self.arm.read32(ep + 4)
            k_cur = bytes(self.arm.uc.mem_read(self.arm.read32(ep), kl)).decode() if kl else ''
            if k_cur == key:
                idx_a = i
                break
        if idx_a is None:
            idx_a = cnt_a
            self.arm.uc.mem_write(self.ens_arm + 4, struct.pack('<I', cnt_a + 1))
        self.arm.uc.mem_write(base_a + 28 * idx_a, struct.pack('<7I', *kw, kind, word & 0xffffffff, *vw, an_a))

    def set_event_namespace_text(self, key, value):
        if value is None:
            self._set_ev_ns_entry(key, 0)
        else:
            self._set_ev_ns_entry(key, 2, text_val=value)

    def set_event_namespace_word(self, key, value):
        self._set_ev_ns_entry(key, 1, word=value)

    def set_event_namespace_perk(self, key, perk_identity):
        self._set_ev_ns_entry(key, 6 if perk_identity else 0, word=perk_identity)

    def set_event_namespace_byte(self, key, value):
        self._set_ev_ns_entry(key, 3, word=value & 255)

    def set_event_namespace_float(self, key, bits):
        self._set_ev_ns_entry(key, 4, word=bits & 0xffffffff)

    def set_event_namespace_animation(self, key, name, templates=()):
        nt, nw = self.text(name)
        t_n = self.hold((Text * max(len(templates), 1))())
        tw_all = []
        for i, tp in enumerate(templates):
            tt, ttw = self.text(tp)
            t_n[i] = tt
            tw_all += ttw
        t_a = self.words(tw_all) if tw_all else 0
        an_n = self.hold(s.Animation(nt, C.cast(t_n, C.POINTER(Text)) if templates else None, len(templates)))
        an_a = self.words([*nw, t_a, len(templates)])
        self._set_ev_ns_entry(key, 5, anim_obj=(an_n, an_a))

    def deliver(self, emitter, code, use_namespace=1, forced_key=None):
        ft_n = self.trig_ptrs_nat[forced_key] if forced_key is not None else 0
        ft_a = self.trig_ptrs_arm[forced_key] if forced_key is not None else 0
        self._call_both(
            'sf2_perk_manager_deliver',
            [C.addressof(self.mgr_nat), C.addressof(self.runtime), emitter, code, use_namespace, ft_n],
            [self.mgr_arm, self.runtime_arm, emitter, code, use_namespace, ft_a],
        )

    def update(self):
        self._call_both('sf2_perk_manager_update', [C.addressof(self.mgr_nat), C.addressof(self.runtime)], [self.mgr_arm, self.runtime_arm])

    def end_frame(self):
        self._call_both('sf2_perk_manager_end_frame', [C.addressof(self.mgr_nat), C.addressof(self.runtime)], [self.mgr_arm, self.runtime_arm])

    def disable_perks(self, actor, perk_identities):
        n = len(perk_identities)
        pn = self.hold((U * max(n, 1))(*perk_identities)) if n else None
        pa = self.words(list(perk_identities)) if n else 0
        self._call_both(
            'sf2_perk_manager_disable_perks',
            [C.addressof(self.mgr_nat), C.addressof(self.runtime), actor, C.addressof(pn) if pn else 0, n],
            [self.mgr_arm, self.runtime_arm, actor, pa, n],
        )

    def reset_all(self):
        self._call_both('sf2_perk_manager_reset', [C.addressof(self.mgr_nat), C.addressof(self.runtime)], [self.mgr_arm, self.runtime_arm])

    def query_descriptions(self, fn_name, actor):
        cap = 32
        out_n = self.hold((ModDescription * cap)())
        cnt_n = C.c_size_t(0)
        out_a = self.alloc(bytes(24 * cap))
        cnt_a = self.alloc(bytes(4))
        self._call_both(
            fn_name,
            [C.addressof(self.mgr_nat), actor, C.addressof(out_n), cap, C.byref(cnt_n)],
            [self.mgr_arm, actor, out_a, cap, cnt_a],
        )
        rn = []
        for i in range(cnt_n.value):
            d = out_n[i]
            rn.append([
                C.string_at(d.perk_name.data, d.perk_name.length).decode() if d.perk_name.length else '',
                C.string_at(d.action_name.data, d.action_name.length).decode() if d.action_name.length else '',
                C.string_at(d.third_text.data, d.third_text.length).decode() if d.third_text.length else '',
            ])
        ra = []
        ac = self.arm.read32(cnt_a)
        for i in range(ac):
            ep = out_a + 24 * i
            row = []
            for off in (0, 8, 16):
                ln = self.arm.read32(ep + off + 4)
                row.append(bytes(self.arm.uc.mem_read(self.arm.read32(ep + off), ln)).decode() if ln else '')
            ra.append(row)
        return rn, ra

    def index_snapshot(self, arm=False):
        out = []
        if arm:
            arr = self.arm.read32(self.mgr_arm)
            cnt = self.arm.read32(self.mgr_arm + 4)
            for i in range(cnt):
                ep = self.arm.read32(arr + 4 * i)
                actor = self.arm.read32(ep)
                ab, ac = self.arm.read32(ep + 4), self.arm.read32(ep + 8)
                assocs = [[self.arm.read32(ab + 8 * k), self.arm.read32(ab + 8 * k + 4)] for k in range(ac)]
                buckets = []
                for b in range(13):
                    bp = ep + 28 + 12 * b
                    tb, tc = self.arm.read32(bp), self.arm.read32(bp + 4)
                    buckets.append([list(self.trig_meta_arm[self.arm.read32(tb + 4 * j)]) for j in range(tc)])
                out.append([actor, assocs, buckets])
            return out
        arr = C.cast(self.mgr_nat.actors, C.POINTER(C.c_void_p))
        for i in range(self.mgr_nat.actor_count):
            ent = C.cast(arr[i], C.POINTER(ActorEntry)).contents
            assocs_ptr = C.cast(ent.assocs, C.POINTER(Assoc))
            assocs = [[int(assocs_ptr[k].perk_identity), int(assocs_ptr[k].enabled)] for k in range(ent.assoc_count)]
            buckets = []
            for b in range(13):
                bk = ent.buckets[b]
                tp = C.cast(bk.triggers, C.POINTER(C.c_void_p))
                buckets.append([list(self.trig_meta_nat[int(tp[j])]) for j in range(bk.count)])
            out.append([int(ent.actor), assocs, buckets])
        return out

    def _rec_id(self, ptr, arm):
        table = self.rec_ids_arm if arm else self.rec_ids_nat
        if ptr not in table:
            if arm:
                table[ptr] = self.next_rec_arm
                self.next_rec_arm += 1
            else:
                table[ptr] = self.next_rec_nat
                self.next_rec_nat += 1
        return table[ptr]

    def queue_snapshot(self, queue_idx, actor_count, arm=False):
        if arm:
            qa = self.fq_arm[queue_idx]
            pb, pc = self.arm.read32(qa), self.arm.read32(qa + 4)
            qb, qc = self.arm.read32(qa + 12), self.arm.read32(qa + 16)
            lpb, lnb = self.arm.read32(qa + 28), self.arm.read32(qa + 32)
            pool_items = []
            ptr_to_idx = {}
            for i in range(pc):
                ip = pb + 32 * i
                ptr_to_idx[ip] = i
                dl = self.arm.read32(ip + 20)
                dt = bytes(self.arm.uc.mem_read(self.arm.read32(ip + 16), dl)).decode() if dl else ''
                pool_items.append([
                    self.arm.read32(ip), self.arm.read32(ip + 4), self.arm.read32(ip + 8),
                    self.arm.read32(ip + 12), dt, self.arm.read32(ip + 24), self.arm.read32(ip + 28),
                ])
            q_idx = [ptr_to_idx[self.arm.read32(qb + 4 * i)] for i in range(qc)]
            last_exp = []
            for i in range(actor_count):
                pres = self.arm.read32(lpb + 4 * i)
                dl = self.arm.read32(lnb + 8 * i + 4)
                dt = bytes(self.arm.uc.mem_read(self.arm.read32(lnb + 8 * i), dl)).decode() if dl else ''
                last_exp.append([pres, dt])
            return [pool_items, q_idx, last_exp]
        fq = self.fq_nat[queue_idx]
        qpool = C.cast(fq.pool, C.POINTER(FightQueueItem))
        qq = C.cast(fq.queue, C.POINTER(C.c_void_p))
        lp = C.cast(fq.last_expired_present, C.POINTER(U))
        ln = C.cast(fq.last_expired_names, C.POINTER(Text))
        pool_items = []
        ptr_to_idx = {}
        for i in range(fq.pool_count):
            it = qpool[i]
            ptr_to_idx[C.addressof(it)] = i
            dt = C.string_at(it.data_text.data, it.data_text.length).decode() if it.data_text.length else ''
            pool_items.append([
                int(it.pool_in_use), int(it.actor), int(it.actor_id),
                int(it.data_present), dt, int(it.flag), int(it.event_code),
            ])
        q_idx = [ptr_to_idx[int(qq[i])] for i in range(fq.queue_count)]
        last_exp = []
        for i in range(actor_count):
            dt = C.string_at(ln[i].data, ln[i].length).decode() if ln[i].length else ''
            last_exp.append([int(lp[i]), dt])
        return [pool_items, q_idx, last_exp]

    def manager_snapshot(self, actor_count, arm=False):
        if arm:
            def at(ptr):
                ln = self.arm.read32(ptr + 4)
                return bytes(self.arm.uc.mem_read(self.arm.read32(ptr), ln)).decode() if ln else ''

            actors_out = []
            arr = self.arm.read32(self.mgr_arm)
            acnt = self.arm.read32(self.mgr_arm + 4)
            for i in range(acnt):
                ep = self.arm.read32(arr + 4 * i)
                actor = self.arm.read32(ep)
                ab, ac = self.arm.read32(ep + 4), self.arm.read32(ep + 8)
                assocs = [[self.arm.read32(ab + 8 * k), self.arm.read32(ab + 8 * k + 4)] for k in range(ac)]
                sb, sc = self.arm.read32(ep + 16), self.arm.read32(ep + 20)
                states = []
                for si in range(sc):
                    ps = self.arm.read32(sb + 4 * si)
                    pid = self.arm.read32(ps + 4)
                    rb, rc = self.arm.read32(ps + 12), self.arm.read32(ps + 16)
                    act_recs = []
                    for ri in range(rc):
                        rec = self.arm.read32(rb + 4 * ri)
                        act_recs.append([
                            self._rec_id(rec, True),
                            self.action_index_arm[self.arm.read32(rec)],
                            self.arm.read32(rec + 4),
                            self.arm.read32(rec + 8),
                            self.arm.read32(rec + 12),
                            self.arm.read32(rec + 16),
                            self.arm.read32(rec + 20),
                        ])
                    ob, oc = self.arm.read32(ps + 48), self.arm.read32(ps + 52)
                    old_names = [at(ob + 8 * k) for k in range(oc)]
                    pend_cnt = self.arm.read32(ps + 28)
                    states.append([pid, act_recs, old_names, pend_cnt])
                actors_out.append([actor, assocs, states])
            # Actor attributes + damage_perks
            actors_base = self.arm.read32(self.runtime_arm + 4)
            actor_attrs = []
            for i in range(actor_count):
                ap = actors_base + 32 * i
                ab, ac = self.arm.read32(ap + 8), self.arm.read32(ap + 12)
                vals = [[at(ab + 12 * k), self.arm.read32(ab + 12 * k + 8)] for k in range(ac)]
                db, dc = self.arm.read32(ap + 20), self.arm.read32(ap + 24)
                dmg = [self.arm.read32(db + 4 * k) for k in range(dc)]
                actor_attrs.append([sorted(vals), dmg])
            # Modifier namespaces
            ns_ptr = self.arm.read32(self.runtime_arm + 12)
            ns_base = self.arm.read32(ns_ptr)
            ns_cnt = self.arm.read32(ns_ptr + 4)
            namespaces = []
            for i in range(ns_cnt):
                np = ns_base + 20 * i
                rb, rc = self.arm.read32(np + 8), self.arm.read32(np + 12)
                namespaces.append([at(np), [self._rec_id(self.arm.read32(rb + 4 * k), True) for k in range(rc)]])
            namespaces.sort()
            # Event namespace
            ev_base = self.arm.read32(self.ens_arm)
            ev_cnt = self.arm.read32(self.ens_arm + 4)
            ev_rows = []
            for i in range(ev_cnt):
                ep = ev_base + 28 * i
                k = at(ep)
                kd = self.arm.read32(ep + 8)
                wd = self.arm.read32(ep + 12)
                if kd == 0:
                    val = ['none']
                elif kd == 1:
                    val = ['word', wd]
                elif kd == 2:
                    val = ['text', at(ep + 16)]
                elif kd == 3:
                    val = ['byte', wd & 255]
                elif kd == 4:
                    val = ['float', wd]
                elif kd == 5:
                    val = ['anim', at(self.arm.read32(ep + 24))]
                elif kd == 6:
                    val = ['perk', wd]
                else:
                    raise RuntimeError(f'Unknown ns kind {kd}')
                ev_rows.append([k, val])
            ev_rows.sort()
            # Retired
            rb, rc = self.arm.read32(self.fight_arm + 28), self.arm.read32(self.fight_arm + 32)
            retired = []
            for i in range(rc):
                rec = self.arm.read32(rb + 4 * i)
                retired.append([
                    self._rec_id(rec, True),
                    self.action_index_arm[self.arm.read32(rec)],
                    self.arm.read32(rec + 4),
                    self.arm.read32(rec + 8),
                    self.arm.read32(rec + 12),
                    self.arm.read32(rec + 16),
                    self.arm.read32(rec + 20),
                ])
            # Parents
            pb, pc = self.arm.read32(self.fight_arm + 64), self.arm.read32(self.fight_arm + 68)
            parents = [[self.arm.read32(pb + 8 * i), self.arm.read32(pb + 8 * i + 4)] for i in range(pc)]
            # Starts
            st_ptr = self.arm.read32(self.expr_arm + 20)
            starts = []
            if st_ptr:
                sb, sc = self.arm.read32(st_ptr), self.arm.read32(st_ptr + 4)
                for i in range(sc):
                    starts.append([at(sb + 12 * i), self.arm.read32(sb + 12 * i + 8)])
            starts.sort()
            return [
                actors_out, actor_attrs, namespaces, ev_rows, retired, parents, starts,
                self.queue_snapshot(0, actor_count, True),
                self.queue_snapshot(1, actor_count, True),
                self.variable_snapshot(True),
                self.health_snapshot(arm=True, count=actor_count),
            ]

        def nt(t):
            return C.string_at(t.data, t.length).decode() if t.length else ''

        actors_out = []
        arr = C.cast(self.mgr_nat.actors, C.POINTER(C.c_void_p))
        for i in range(self.mgr_nat.actor_count):
            ent = C.cast(arr[i], C.POINTER(ActorEntry)).contents
            assocs_ptr = C.cast(ent.assocs, C.POINTER(Assoc))
            assocs = [[int(assocs_ptr[k].perk_identity), int(assocs_ptr[k].enabled)] for k in range(ent.assoc_count)]
            st_ptrs = C.cast(ent.states, C.POINTER(C.c_void_p))
            states = []
            for si in range(ent.state_count):
                ps = C.cast(st_ptrs[si], C.POINTER(e.PerkState)).contents
                r_ptrs = C.cast(ps.active.records, C.POINTER(C.c_void_p))
                act_recs = []
                for ri in range(ps.active.count):
                    rec = C.cast(r_ptrs[ri], C.POINTER(m.Record)).contents
                    act_recs.append([
                        self._rec_id(int(r_ptrs[ri]), False),
                        self.action_index_nat[int(rec.data)],
                        int(rec.expired), int(rec.source), int(rec.target),
                        int(rec.elapsed_bits), int(rec.frames),
                    ])
                on_ptr = C.cast(ps.old_names, C.POINTER(Text))
                old_names = [nt(on_ptr[k]) for k in range(ps.old_count)]
                states.append([int(ps.perk_identity), act_recs, old_names, int(ps.pending.count)])
            actors_out.append([int(ent.actor), assocs, states])
        actor_attrs = []
        macts = C.cast(self.runtime.actors, C.POINTER(m.Actor))
        for i in range(actor_count):
            a = macts[i]
            ap = C.cast(a.attributes, C.POINTER(m.bind.c.Named))
            vals = [[nt(ap[k].name), int(ap[k].bits)] for k in range(a.count)]
            dp = C.cast(a.damage_perks, C.POINTER(U))
            dmg = [int(dp[k]) for k in range(a.damage_count)]
            actor_attrs.append([sorted(vals), dmg])
        ns_obj = C.cast(self.runtime.namespaces, C.POINTER(m.Namespaces)).contents
        ns_ents = C.cast(ns_obj.entries, C.POINTER(m.Namespace))
        namespaces = []
        for i in range(ns_obj.count):
            ne = ns_ents[i]
            rp = C.cast(ne.values.records, C.POINTER(C.c_void_p))
            namespaces.append([nt(ne.name), [self._rec_id(int(rp[k]), False) for k in range(ne.values.count)]])
        namespaces.sort()
        ev_ents = C.cast(self.ens_nat.entries, C.POINTER(s.Entry))
        ev_rows = []
        for i in range(self.ens_nat.count):
            ee = ev_ents[i]
            k = nt(ee.key)
            if ee.kind == 0:
                val = ['none']
            elif ee.kind == 1:
                val = ['word', int(ee.word)]
            elif ee.kind == 2:
                val = ['text', nt(ee.text)]
            elif ee.kind == 3:
                val = ['byte', int(ee.word) & 255]
            elif ee.kind == 4:
                val = ['float', int(ee.word)]
            elif ee.kind == 5:
                val = ['anim', nt(C.cast(ee.animation, C.POINTER(s.Animation)).contents.name)]
            elif ee.kind == 6:
                val = ['perk', int(ee.word)]
            else:
                raise RuntimeError(f'Unknown ns kind {ee.kind}')
            ev_rows.append([k, val])
        ev_rows.sort()
        ret_ptrs = C.cast(self.fight.retired.records, C.POINTER(C.c_void_p))
        retired = []
        for i in range(self.fight.retired.count):
            rec = C.cast(ret_ptrs[i], C.POINTER(m.Record)).contents
            retired.append([
                self._rec_id(int(ret_ptrs[i]), False),
                self.action_index_nat[int(rec.data)],
                int(rec.expired), int(rec.source), int(rec.target),
                int(rec.elapsed_bits), int(rec.frames),
            ])
        par_ptr = C.cast(self.fight.parents, C.POINTER(U))
        parents = [[int(par_ptr[2 * i]), int(par_ptr[2 * i + 1])] for i in range(self.fight.parent_count)]
        expr = C.cast(self.runtime.expressions, C.POINTER(c.Runtime)).contents
        starts = []
        if expr.starts:
            sc = C.cast(expr.starts, C.POINTER(c.Map)).contents
            se = C.cast(sc.entries, C.POINTER(c.Start))
            for i in range(sc.count):
                starts.append([nt(se[i].name), int(se[i].count)])
        starts.sort()
        return [
            actors_out, actor_attrs, namespaces, ev_rows, retired, parents, starts,
            self.queue_snapshot(0, actor_count, False),
            self.queue_snapshot(1, actor_count, False),
            self.variable_snapshot(False),
            self.health_snapshot(arm=False, count=actor_count),
        ]


def base_fields(stages=(1, 2), areas=(0, 1), starts=None, account=None):
    _, f = m.fields(0)
    f['owner'] = 0
    f['starts'] = starts if starts is not None else [['PerkAlpha', 2]]
    f['account'] = account if account is not None else [['PerkAlpha', 5]]
    f['actors'][0]['is_player'] = 1
    f['actors'][1]['is_player'] = 0
    f['actors'][0]['health_bits'] = 0x42c80000
    f['actors'][1]['health_bits'] = 0x42c80000
    f['queries']['extras'][0]['attributes'] = [('WeaponDamage', 50), ('Defense', 20)]
    f['queries']['extras'][1]['attributes'] = [('WeaponDamage', 40), ('Defense', 15)]
    f['queries']['extras'][0]['variables'] = [('Counter', 0x3f800000)]
    f['queries']['extras'][1]['variables'] = [('Counter', 0x40000000)]
    return f

DEFAULT_HEALTH = [
    (0x42c80000, 0x42c80000, 0, 0x3f800000, 1),
    (0x42c80000, 0x42c80000, 0, 0x3f800000, 0),
]


def make_trigger(name, events_xml='', conditions_xml='', actions_xml=''):
    s_xml = f'<Trigger Name="{name}"><Events>{events_xml}</Events><Conditions>{conditions_xml}</Conditions><Actions>{actions_xml}</Actions></Trigger>'
    return ET.fromstring(s_xml), name


def assert_same(label, orig, nat, arm):
    if orig != nat or orig != arm:
        raise AssertionError(f'{label} mismatch:\n  orig={orig}\n  nat ={nat}\n  arm ={arm}')


def run_source_indexing_suite(o, p, digest):
    """Verify real 0x4a6fc1fc/0x4a6fc05c/0x4a6da8b4/0x4a6fb330 over ALL 149 perks.xml definitions (626 Triggers)."""
    prepared = ET.parse(ROOT / 'build/recovery/perks-prepared.xml').getroot()
    perks = [n for n in prepared if n.tag == 'Perk']
    if len(perks) != 149:
        raise RuntimeError(f'Expected 149 prepared perks, found {len(perks)}')
    total_triggers = 0
    total_events = 0
    total_indexed = 0
    batches = 0
    # Batch 15 perks at a time (all 149 perks, 626 triggers) into genuine Perk/Trigger objects
    batch_size = 15
    for start in range(0, len(perks), batch_size):
        chunk = perks[start:start + batch_size]
        specs = []
        for idx, pn in enumerate(chunk, 1):
            trigs = []
            for tn in pn.findall('Trigger'):
                # Keep ONLY <Events> for indexing suite (actions/conditions not needed for 4a6da8b4)
                ev_only = ET.Element('Trigger')
                if 'Name' in tn.attrib:
                    ev_only.attrib['Name'] = tn.attrib['Name']
                ev_el = tn.find('Events')
                ev_copy = ET.SubElement(ev_only, 'Events')
                if ev_el is not None:
                    for ch in ev_el:
                        ev_copy.append(ET.fromstring(ET.tostring(ch)))
                        total_events += 1
                ET.SubElement(ev_only, 'Conditions')
                ET.SubElement(ev_only, 'Actions')
                trigs.append((ev_only, tn.attrib.get('Name', '')))
                total_triggers += 1
            specs.append({
                'identity': idx,
                'name': pn.attrib.get('Name', f'P{idx}'),
                'perk_id': int(pn.attrib.get('ID', idx)),
                'triggers': trigs,
            })
        o.build_perks(specs)
        p.build_perks(specs, o.definitions, compile_actions=False)
        actors = [(1, 1, 0), (0, 2, 1)]
        fields = base_fields()
        o.setup_manager(actors, fields)
        p.setup_manager(specs, actors, fields, bucket_cap=256)
        ids = [sp['identity'] for sp in specs]
        # Register actor 0 with all perks + NULL slot + duplicate first perk; actor 1 with reversed subset
        list0 = ids[:len(ids) // 2] + [0] + ids[len(ids) // 2:] + ([ids[0]] if ids else [])
        list1 = list(reversed(ids))
        o.add_actor(0, list0)
        p.add_actor(0, list0)
        o.add_actor(1, list1)
        p.add_actor(1, list1)
        sn_o = o.index_snapshot()
        sn_n = p.index_snapshot(False)
        sn_a = p.index_snapshot(True)
        assert_same(f'source_indexing_batch_{start}', sn_o, sn_n, sn_a)
        total_indexed += sum(len(bk) for entry in sn_o for bk in entry[2])
        digest.update(json.dumps(sn_o, separators=(',', ':')).encode())
        # Exercise re-add actor 0 (4a6fc1fc -> 4a6faf58 replacement), remove_actor, reset_actors, clear_actors, destroy
        o.add_actor(0, ids[:2])
        p.add_actor(0, ids[:2])
        assert_same(f'source_readd_{start}', o.index_snapshot(), p.index_snapshot(False), p.index_snapshot(True))
        o.remove_actor(1)
        p.remove_actor(1)
        assert_same(f'source_remove_{start}', o.index_snapshot(), p.index_snapshot(False), p.index_snapshot(True))
        o.reset_actors([(1, ids[:3]), (0, [0, ids[-1]])])
        p.reset_actors([(1, ids[:3]), (0, [0, ids[-1]])])
        sn_r = o.index_snapshot()
        assert_same(f'source_reset_{start}', sn_r, p.index_snapshot(False), p.index_snapshot(True))
        digest.update(json.dumps(sn_r, separators=(',', ':')).encode())
        o.clear_actors()
        p.clear_actors()
        assert_same(f'source_clear_{start}', o.index_snapshot(), p.index_snapshot(False), p.index_snapshot(True))
        o.destroy_manager()
        batches += 1
    return {
        'source_perks_indexed': len(perks),
        'source_triggers_indexed': total_triggers,
        'source_events_scanned': total_events,
        'source_bucket_entries': total_indexed,
        'source_index_batches': batches,
    }


def run_all_events_observers_forced_suite(o, p, digest):
    """Verify all 13 event codes, out-of-range codes, use_namespace 0/1, real Fight observers, and forced caller."""
    # Build 2 perks covering all 13 event codes + zero-event trigger + failing-event forced trigger
    trigs_p1 = [
        # 0: code 1 RoundStageStart (Player=Enemy, Name=Fight -> checks emitter.stage==2!)
        make_trigger('T_Stage', '<RoundStageStart Player="Enemy" Name="Fight" />', '', '<ModFlag Name="S1" Frames="3" />'),
        # 1: code 2 EveryFrame (Step=2, requires namespace)
        make_trigger('T_Frame', '<EveryFrame Player="Me" Step="2" />', '', '<ModFlag Name="S2" Frames="3" />'),
        # 2: code 3 Style
        make_trigger('T_Style', '<Style Player="Me" />', '', '<ModFlag Name="S3" Frames="3" />'),
        # 3: code 4 Combo (duplicate events of same code -> indexed ONCE!)
        make_trigger('T_Combo', '<Combo Player="Me" /><Combo Player="Me" />', '', '<ModFlag Name="S4" Frames="3" />'),
        # 4: code 5 HitPreCrit
        make_trigger('T_Hit5', '<HitPreCrit Player="Me" />', '', '<ModFlag Name="S5" Frames="3" />'),
        # 5: code 6 HitPostCrit
        make_trigger('T_Hit6', '<HitPostCrit Player="Me" />', '', '<ModFlag Name="S6" Frames="3" />'),
        # 6: code 7 PostHit
        make_trigger('T_Hit7', '<PostHit Player="Me" />', '', '<ModFlag Name="S7" Frames="3" />'),
        # 7: code 8 MagicCharged
        make_trigger('T_Magic', '<MagicCharged Player="Me" />', '', '<ModFlag Name="S8" Frames="3" />'),
        # 8: code 9 AnimationStart
        make_trigger('T_Anim9', '<AnimationStart Player="Me" Name="Slash" />', '', '<ModFlag Name="S9" Frames="3" />'),
        # 9: code 10 AnimationEnd
        make_trigger('T_Anim10', '<AnimationEnd Player="Me" Name="Slash" />', '', '<ModFlag Name="S10" Frames="3" />'),
        # 10: code 11 ModExpires (Namespace="Grp" -> fires when Grp mod expires)
        make_trigger('T_Exp', '<ModExpires Name="DropMe" Namespace="Grp" />', '', '<ModFlag Name="AfterExp" Frames="2" />'),
        # 11: code 12 AreaEnter
        make_trigger('T_Area12', '<AreaEnter Player="Me" />', '', '<ModFlag Name="S12" Frames="3" />'),
        # 12: code 13 AreaExit
        make_trigger('T_Area13', '<AreaExit Player="Me" />', '', '<ModFlag Name="S13" Frames="3" />'),
        # 13: Forced trigger with FAILING Event (Player=Enemy Combo) + passing Condition -> forced caller skips Events!
        make_trigger('T_Forced', '<Combo Player="Enemy" />', '<RoundStage Player="Me" Name="StartStance" />',
                     '<ModFlag Name="DropMe" Namespace="Grp" Frames="2" /><ClearMods Name="DropMe" Namespace="Grp" />'),
        # 14: Forced 0-action trigger -> still dynamically allocates PerkState!
        make_trigger('T_ZeroAct', '', '', ''),
    ]
    trigs_p2 = [
        # 0: ModExpires listener on Perk 2 (for actor 1)
        make_trigger('T2_Exp', '<ModExpires Name="DropMe" Namespace="Grp" />', '',
                     '<ModAttributes Player="Me" WeaponDamage="7" Frames="2" />'),
        # 1: Forced trigger on Perk 2 with failing Condition
        make_trigger('T2_FailCond', '', '<RoundStage Player="Me" Name="EndStance" />',
                     '<ModFlag Name="Never" Frames="2" />'),
    ]
    specs = [
        {'identity': 1, 'name': 'PerkAlpha', 'perk_id': 71, 'triggers': trigs_p1},
        {'identity': 2, 'name': 'PerkBeta', 'perk_id': 72, 'triggers': trigs_p2},
    ]
    o.build_perks(specs)
    p.build_perks(specs, o.definitions, compile_actions=True)
    # actor 0: stage=1 (StartStance), actor 1: stage=2 (Fight)
    actors = [(1, 1, 0), (0, 2, 1)]
    fields = base_fields(stages=(1, 2))
    o.setup_manager(actors, fields, actor_ids=[501, 602])
    p.setup_manager(specs, actors, fields, actor_ids=[501, 602])
    o.setup_health(DEFAULT_HEALTH, fight_type=1)
    p.setup_health(DEFAULT_HEALTH, fight_type=1)
    # Register actors
    o.add_actor(0, [1])
    p.add_actor(0, [1])
    o.add_actor(1, [2])
    p.add_actor(1, [2])
    assert_same('ev13_index', o.index_snapshot(), p.index_snapshot(False), p.index_snapshot(True))

    # Attach 2 observers + duplicate attach (dedup!)
    o.observer_attach(0); p.observer_attach(0)
    o.observer_attach(0); p.observer_attach(0)  # duplicate -> deduplicated
    o.observer_attach(1); p.observer_attach(1)

    steps = 0
    def check(tag):
        nonlocal steps
        steps += 1
        so = o.manager_snapshot(2)
        sn = p.manager_snapshot(2, False)
        sa = p.manager_snapshot(2, True)
        assert_same(tag, so, sn, sa)
        digest.update(json.dumps(so, separators=(',', ':')).encode())

    # Out-of-range codes 0 and 14 -> still insert "Namespace" NONE into event_namespace!
    o.deliver(0, 0, 0); p.deliver(0, 0, 0); check('code_0')
    o.deliver(0, 14, 1); p.deliver(0, 14, 1); check('code_14')

    # Code 1 RoundStageStart: emitter=1 (stage=2=Fight), actor 0 has Player=Enemy Name=Fight -> PASSES (proves emitter->stage!)
    o.deliver(1, 1, 0); p.deliver(1, 1, 0); check('code_1_emitter_stage_match')
    # Code 1 with emitter=0 (stage=1=StartStance) -> FAILS
    o.deliver(0, 1, 0); p.deliver(0, 1, 0); check('code_1_emitter_stage_miss')

    # Code 2 EveryFrame: StepFrame=4; use_namespace=0 -> FAILS (has_namespace=0); use_namespace=1 -> PASSES!
    o.set_event_namespace_word('StepFrame', 4); p.set_event_namespace_word('StepFrame', 4)
    o.deliver(0, 2, 0); p.deliver(0, 2, 0); check('code_2_no_ns')
    o.deliver(0, 2, 1); p.deliver(0, 2, 1); check('code_2_with_ns')

    # Codes 3, 4, 8, 12, 13
    for cd in (3, 4, 8, 12, 13):
        o.deliver(0, cd, 0); p.deliver(0, cd, 0); check(f'code_{cd}')

    # Codes 5, 6, 7 HitPreCrit/HitPostCrit/PostHit
    o.set_event_namespace_animation('Animation', 'Slash', ('Melee',))
    p.set_event_namespace_animation('Animation', 'Slash', ('Melee',))
    o.set_event_namespace_text('Defense', 'Body'); p.set_event_namespace_text('Defense', 'Body')
    o.set_event_namespace_byte('Critical', 0); p.set_event_namespace_byte('Critical', 0)
    o.set_event_namespace_byte('Shock', 0); p.set_event_namespace_byte('Shock', 0)
    o.set_event_namespace_byte('Block', 0); p.set_event_namespace_byte('Block', 0)
    o.set_event_namespace_float('Damage', 0x41200000); p.set_event_namespace_float('Damage', 0x41200000)
    for cd in (5, 6, 7):
        o.deliver(0, cd, 1); p.deliver(0, cd, 1); check(f'code_{cd}')

    # Codes 9, 10 AnimationStart / AnimationEnd
    for cd in (9, 10):
        o.deliver(0, cd, 1); p.deliver(0, cd, 1); check(f'code_{cd}')

    # Forced caller with code=0 (does NOT fire observers!), skips failing <Combo Player="Enemy">,
    # executes DropMe + ClearMods synchronously -> triggers nested ModExpires (code=11) -> fires BOTH Fight observers!
    o.deliver(0, 0, 0, forced_trigger=o.perk_triggers[1][13])
    p.deliver(0, 0, 0, forced_key=(1, 13))
    check('forced_sync_nested_modexpires_2observers')

    # Pool slot reuse check: release slot 0 on Fight queue 0, detach observer 1, send forced code=11
    o.release_fight_queue_slot(0, 0); p.release_fight_queue_slot(0, 0)
    o.observer_detach(1); p.observer_detach(1)
    # Forced call with code=11 fires observer 0 directly at entry (reusing pool slot 0!)
    # AND runs T2_FailCond (fails condition, still updates Perk 2 owner to actor 1!)
    o.deliver(1, 11, 1, forced_trigger=o.perk_triggers[2][1])
    p.deliver(1, 11, 1, forced_key=(2, 1))
    check('forced_code11_observer_pool_reuse_and_fail_cond')

    # Forced call with wrong emitter (actor 1 for Perk 1 trigger -> skipped, owner unchanged)
    o.deliver(1, 0, 0, forced_trigger=o.perk_triggers[1][14])
    p.deliver(1, 0, 0, forced_key=(1, 14))
    check('forced_wrong_emitter_skip')

    # Forced 0-action trigger on fresh actor/perk -> dynamically creates PerkState!
    o.remove_actor(0); p.remove_actor(0)
    o.add_actor(0, [1]); p.add_actor(0, [1])
    o.deliver(0, 0, 0, forced_trigger=o.perk_triggers[1][14])
    p.deliver(0, 0, 0, forced_key=(1, 14))
    check('forced_zero_action_allocates_state')

    o.destroy_manager()
    return {'observer_and_forced_steps': steps}


def run_lifecycle_suite(o, p, digest):
    """Verify update (4a7011a0), end_frame (4a6fd048/4a6fcf84), disable_perks (4a4076a4->4a701208), enable_all (4a6fb3e4), reset_all (4a701338/4a6fbef8), and active/retired descriptions (4a6fda74/4a6fc408)."""
    trigs_p1 = [
        # 0: Combo -> installs retained ModAttributes(Frames=2), ModFlag(Namespace="Buffs", Frames=1), ModHealthChange(PerFrameValue="-5", Frames=2)
        make_trigger(
            'T_Install', '<Combo Player="Me" />', '',
            '<ModAttributes Player="Me" Name="DmgUp" Namespace="Buffs" WeaponDamage="10" Frames="2" />'
            '<ModFlag Player="Me" Name="ShortFlag" Namespace="Buffs" Frames="1" />'
            '<ModHealthChange Player="Enemy" Name="Bleed" PerFrameValue="-5" Frames="2" />'
        ),
        # 1: ModExpires on ShortFlag -> adds Variable + sets Flag when enabled==1!
        # Critically tests that disable_perks removes active mods (firing ModExpires while enabled==1) BEFORE setting enabled=0!
        make_trigger(
            'T_OnDisableExp', '<ModExpires Name="DmgUp" Namespace="Buffs" />', '',
            '<SetVariable Player="Me" Name="Counter" Value="99" />'
        ),
        # 2: Style with PerkStart Condition -> tests reset_all clearing 0x4a90d6e8 cache and reloading from Account (5 vs cached 2)!
        make_trigger(
            'T_StartCheck', '<Style Player="Me" />', '<PerkStart Min="4" />',
            '<ModFlag Player="Me" Name="ReloadedFromAccount" Frames="3" />'
        ),
    ]
    trigs_p2 = [
        make_trigger(
            'T2_Cross', '<ModExpires Name="ShortFlag" Namespace="Buffs" />', '',
            '<ModAttributes Player="Me" Name="EnemyReact" Defense="4" Frames="2" />'
        ),
    ]
    specs = [
        {'identity': 1, 'name': 'PerkAlpha', 'perk_id': 71, 'triggers': trigs_p1},
        {'identity': 2, 'name': 'PerkBeta', 'perk_id': 72, 'triggers': trigs_p2},
    ]
    o.build_perks(specs)
    p.build_perks(specs, o.definitions, compile_actions=True)
    actors = [(1, 2, 0), (0, 2, 0)]
    # Start cache has PerkAlpha=2 (< Min=4 -> fails); Account has PerkAlpha=5 (>= Min=4 -> passes after reset_all!)
    fields = base_fields(starts=[['PerkAlpha', 2]], account=[['PerkAlpha', 5]])
    o.setup_manager(actors, fields, actor_ids=[701, 802])
    p.setup_manager(specs, actors, fields, actor_ids=[701, 802])
    o.setup_health(DEFAULT_HEALTH, fight_type=1)
    p.setup_health(DEFAULT_HEALTH, fight_type=1)

    # End-frame with 0 states does NOT touch ModExpires!
    o.set_event_namespace_text('ModExpires', 'UntouchedZeroStates')
    p.set_event_namespace_text('ModExpires', 'UntouchedZeroStates')
    o.add_actor(0, [1, 1])  # duplicate Perk 1 to test FIRST-assoc disable semantics!
    p.add_actor(0, [1, 1])
    o.add_actor(1, [2])
    p.add_actor(1, [2])
    o.observer_attach(0); p.observer_attach(0)

    steps = 0
    desc_checks = 0
    def check(tag):
        nonlocal steps, desc_checks
        steps += 1
        so = o.manager_snapshot(2)
        sn = p.manager_snapshot(2, False)
        sa = p.manager_snapshot(2, True)
        assert_same(tag, so, sn, sa)
        digest.update(json.dumps(so, separators=(',', ':')).encode())
        for actor in (0, 1):
            ao = o.active_descriptions(actor)
            an, aa = p.query_descriptions('sf2_perk_manager_active_descriptions', actor)
            assert_same(f'{tag}_active_desc_{actor}', ao, an, aa)
            ro = o.retired_descriptions(actor)
            rn, ra = p.query_descriptions('sf2_perk_manager_retired_descriptions', actor)
            assert_same(f'{tag}_retired_desc_{actor}', ro, rn, ra)
            desc_checks += 2
            digest.update(json.dumps([ao, ro], separators=(',', ':')).encode())

    # end_frame with 0 PerkStates -> ModExpires stays 'UntouchedZeroStates'
    o.end_frame(); p.end_frame(); check('end_frame_zero_states')

    # Style before reset_all: PerkStart reads cached 2 (< 4) -> fails
    o.deliver(0, 3, 0); p.deliver(0, 3, 0); check('style_cached_start_fails')

    # Combo installs 3 retained modifiers (note: duplicate Perk 1 fires T_Install TWICE!)
    o.deliver(0, 4, 0); p.deliver(0, 4, 0); check('combo_install_duplicate_perk')

    # Frame update 1: ModHealthChange ticks enemy HP, elapsed 0->1 (no expiration yet)
    o.update(); p.update(); check('update_frame_1')

    # Frame update 2: ShortFlag expires (elapsed 1 >= 1) -> fires ModExpires -> Perk 2 installs EnemyReact + Fight observer fires!
    o.update(); p.update(); check('update_frame_2_shortflag_expires')

    # end_frame with states -> clears old_names and sets ModExpires = NONE
    o.end_frame(); p.end_frame(); check('end_frame_with_states')

    # disable_perks with empty perk list on unknown actor (99) -> safe no-op
    o.disable_perks(99, []); p.disable_perks(99, []); check('disable_empty_unknown')

    # disable_perks([1]) on actor 0: removes DmgUp & Bleed (firing T_OnDisableExp -> Counter=99 while enabled STILL 1!),
    # then sets FIRST assoc enabled=0 (second duplicate assoc stays 1, yet first-match lookup disables both!)
    o.disable_perks(0, [1]); p.disable_perks(0, [1]); check('disable_perk1_fires_modexpires_before_disable')

    # Combo now does nothing because first assoc enabled == 0
    o.deliver(0, 4, 0); p.deliver(0, 4, 0); check('combo_blocked_when_disabled')

    # enable_all re-enables assoc 0
    o.enable_all(); p.enable_all(); check('enable_all')

    # reset_all (4a701338): clears PerkStart cache (4a6fbef8) + removes remaining active modifiers (EnemyReact on actor 1!)
    o.reset_all(); p.reset_all(); check('reset_all_clears_cache_and_mods')

    # Style AFTER reset_all: PerkStart reloads 5 from Account (>= 4) -> installs ReloadedFromAccount!
    o.deliver(0, 3, 0); p.deliver(0, 3, 0); check('style_reloaded_start_passes')

    # update clears retired vector first (4a6fb054)
    o.update(); p.update(); check('update_clears_retired')

    o.destroy_manager()
    return {'lifecycle_steps': steps, 'description_queries': desc_checks}


def run_asan():
    exe = temp_path('test-perk-manager-asan')
    srcs = [
        'engine/src/perk_manager.c', 'engine/src/perk_modifier.c', 'engine/src/pow2.c', 'engine/src/fight_cooldown.c', 'engine/src/perk_trigger.c',
        'engine/src/perk_handlers.c', 'engine/src/perk_context.c', 'engine/src/perk_queries.c',
        'engine/src/perk_interpreter.c', 'engine/src/perk_numeric.c', 'engine/src/perk_expression.c',
        'engine/src/perk.c', 'engine/tests/test_perk_manager.c',
    ]
    cmd = ['clang', '-std=c11', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
           '-fno-omit-frame-pointer', '-I' + str(ROOT / 'engine/include')] + [str(ROOT / f) for f in srcs] + ['-lm', '-o', str(exe)]
    subprocess.run(cmd, check=True)
    subprocess.run([str(exe)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()

    sources = [
        INPUT / 'ShadowFight2.elf',
        INPUT / 'unpacked/files/assets/perks.xml',
        INPUT / 'unpacked/files/assets/internalSettings.xml',
        ROOT / 'build/recovery/perks-prepared.xml',
    ]
    hashes = {path: sha256(path.read_bytes()) for path in sources}

    run_asan()
    o = OriginalPerkManager()
    p = ManagerPortable(args.hard_float)
    digest = hashlib.sha256()

    counts = {}
    s1 = run_source_indexing_suite(o, p, digest)
    for k, val in o.boundary_counts.items():
        counts[k] = counts.get(k, 0) + val

    s2 = run_all_events_observers_forced_suite(o, p, digest)
    for k, val in o.boundary_counts.items():
        counts[k] = counts.get(k, 0) + val

    s3 = run_lifecycle_suite(o, p, digest)
    for k, val in o.boundary_counts.items():
        counts[k] = counts.get(k, 0) + val

    # Assert every genuine ARM function in the PerkManager boundary actually executed!
    required_addrs = (
        0x4a701660, 0x4a6fd5fc, 0x4a6fc1fc, 0x4a6fc05c, 0x4a6da8b4, 0x4a6fb330,
        0x4a6faf58, 0x4a6fb000, 0x4a6fc3c4, 0x4a6fb3e4, 0x4a2025c4, 0x4a202508,
        0x4a202560, 0x4a6fd0a8, 0x4a407634, 0x4a4863b8, 0x4a485d74, 0x4a700814,
        0x4a6ff9f0, 0x4a700298, 0x4a700238, 0x4a7001b4, 0x4a7011a0, 0x4a6fd048,
        0x4a6fcf84, 0x4a4076a4, 0x4a701208, 0x4a701338, 0x4a6fbef8, 0x4a6fda74,
        0x4a6fc408, 0x4a700c34,
    )
    missing = [hex(a) for a in required_addrs if counts.get(hex(a), 0) == 0]
    if missing:
        raise RuntimeError(f'Required original ARM functions never executed: {missing}')

    for path, h in hashes.items():
        if sha256(path.read_bytes()) != h:
            raise RuntimeError(f'Original resource changed: {path}')

    files = {
        'tools/verify-perk-manager.py',
        'tools/sf2_perk_manager_oracle.py',
        'engine/src/perk_manager.c',
        'engine/tests/test_perk_manager.c',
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

    stem = 'perk-manager-hardfp' if args.hard_float else 'perk-manager'
    report = dict(
        status='passed',
        result_sha256=digest.hexdigest(),
        arm_float_abi='hardfp' if args.hard_float else 'softfp',
        armv6k_elf_sha256=sha256(p.arm_path.read_bytes()),
        native_sanitizers='ASan + UBSan passed',
        manager_ctor_buckets=193,
        boundaries_hit=len(required_addrs),
        **s1,
        **s2,
        **s3,
        boundary_counts=counts,
        source_hashes={x.relative_to(ROOT).as_posix(): h for x, h in hashes.items()},
        implementation_sha256={x: sha256((ROOT / x).read_bytes()) for x in sorted(files)},
        original_execution=[
            'real PerkManager constructor 0x4a701660 (vtable 0x4a8ee280, 193-bucket hash table at +0x8..+0x18) and destructor 0x4a6fd5fc',
            'real actor/Perk registration and 13-bucket event trigger indexing over ALL 149 prepared perks.xml definitions (626 Triggers): 0x4a6fc1fc (addActor -> 0x4a6faf58 replace), 0x4a6fc05c (NULL skip + 13 codes in exact order), 0x4a6da8b4 (per-trigger single-index dedup), 0x4a6fb330 (codes 1..13, 0/14 NULL), 0x4a6faf58, 0x4a6fb000, 0x4a6fc3c4, 0x4a6fb3e4',
            'real Subject observer attach/dedup/detach/notify (0x4a2025c4/0x4a202508/0x4a202560) and real Fight ModExpires listener 0x4a407634 (ARM EABI adj 0xfffffdd8 >> 1 = -0x114) -> emitter+0x154 write -> 0x4a4863b8 -> 0x4a485d74 pool slot reuse (event_code=15, actor_id)',
            'real complete 0x4a700814 delivery: unconditional 0x4a6fd0a8 + Namespace lookup, all 13 event codes (RoundStageStart reading emitter+0x210, EveryFrame use_namespace 0/1, Hit, Animation, ModExpires, Area, Style, Combo, MagicCharged) + out-of-range 0/14, AND forced caller (param_5 != NULL: skips Events, honors first-assoc enabled, updates parent Perk+0xe8, dynamic PerkState even at 0 actions, synchronous 0x4a700298, skips 0x4a700238 flush)',
            'real manager lifecycle and query methods: 0x4a7011a0 update (0x4a6fb054 clear retired + 0x4a7010d8 tick), 0x4a6fd048 end-frame cleanup (0x4a6fcf84 clear old_names + null Fight["ModExpires"] only when states exist), 0x4a4076a4 -> 0x4a701208 disablePerks (empty perks tolerates unknown actor, active removal + ModExpires BEFORE disabling first matching assoc), 0x4a701338 resetAll (0x4a6fbef8 PerkStart cache clear + account reload + active removal without clearing enabled), 0x4a6fda74 active descriptions ({perk_name, action_name, action_tag}) and 0x4a6fc408 retired descriptions ({perk_name, action_name, action_name})',
        ],
        fixtures=[
            'all 149 prepared perks.xml definitions (626 Triggers) indexed through genuine 0x4a6fc1fc/0x4a6fc05c/0x4a6da8b4/0x4a6fb330; directed multi-actor/multi-perk timelines cover all 13 event codes, forced caller, real Fight observers, update, end_frame, disable_perks, reset_all and active/retired descriptions',
            'caller-owned monotonic pools for ActorEntry, PerkState, ModRecord, and FightQueueItem; Fight+0x140 combat queue and ModelInfo+0x160 perk lists are explicit non-graphical fixtures',
        ],
        limitations=[
            'PerkManager lifecycle, 13-bucket indexing, forced caller and Fight ModExpires observer are verified; Perk Rating (0x4a6d8638/0x4a6d9644), full C++ Trigger/Perk/Action runtime destructors in C, complete Fight constructor, Cocos2d HUD rendering and ModelObject/pose-loop remain',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    out_path = ROOT / f'build/recovery/{stem}-validation.json'
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2) + '\n')
    print('PASS PerkManager', args.hard_float and 'hardfp' or 'softfp', digest.hexdigest(), s1, s2, s3, flush=True)


if __name__ == '__main__':
    main()
