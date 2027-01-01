#!/usr/bin/env python3
"""Real SetHit kind-9 parser, source Hit mutation, statistics and Hit delivery."""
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
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_sethit_oracle import OriginalSetHit

spec = importlib.util.spec_from_file_location('sethit_disable', ROOT / 'tools/verify-perk-disableinterval.py')
v = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v)
m = v.m
c = v.c
e = v.e
s = v.s
U = v.U
Text = v.Text

HIT_FIELDS = ('damage', 'raw_damage', 'block', 'critical', 'shock', 'disarm')


class HitFields(C.Structure):
    _fields_ = [(k, U) for k in ('damage_bits', 'raw_damage_bits', 'block', 'critical', 'shock', 'disarm')]


class Portable(v.Portable):
    def __init__(self, hard):
        super().__init__(hard)
        self.native.sf2_perk_mod_deliver.argtypes = [C.c_void_p, U, U]
        self.native.sf2_perk_mod_sweep.argtypes = [C.c_void_p, C.c_void_p]

    def trace_program_runs(self):
        self.program_runs = []
        programs = {}
        for index, (data, p) in enumerate(zip(self.data, self.data_arm)):
            if data.payload.frames.length:
                programs[p + 176] = [index, 'Frames']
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

    def setup_hits(self, rows, hit_actor, hit_meta=None, anim_name='Slash'):
        fields = self.hold((HitFields * len(rows))(*(HitFields(*(x & 0xffffffff for x in r)) for r in rows)))
        words = [x & 0xffffffff for r in rows for x in r]
        ptr = self.words(words)
        self.hit_rows = fields
        self.hits_arm = ptr
        self.runtime.hits = C.addressof(fields)
        self.runtime.hit_actor = hit_actor & 0xffffffff
        self.arm.uc.mem_write(self.runtime_arm + 72, struct.pack('<2I', ptr, hit_actor & 0xffffffff))
        ctx = C.cast(self.handlers.base, C.POINTER(m.bind.c.Context)).contents
        cp = self.arm.read32(self.hp)
        present = 1 if hit_actor in (0, 1) else 0
        ctx.hit.present = present
        self.arm.uc.mem_write(cp + 44, struct.pack('<I', present))
        if present:
            row = rows[hit_actor]
            ctx.hit.damage = row[0]
            ctx.hit.block = row[2] & 255
            ctx.hit.critical = row[3] & 255
            ctx.hit.shock = row[4] & 255
            self.arm.uc.mem_write(cp + 56, struct.pack('<4I', row[2] & 255, row[3] & 255, row[4] & 255, row[0]))
        self.hit_anim_name = anim_name
        self.hit_defense = hit_meta['defense_attribute'] if hit_meta is not None else ''
        self.hit_templates = list(hit_meta['animations']) if hit_meta is not None else []

    def hit_snapshot(self, arm=False):
        result = []
        for actor in range(2):
            if arm:
                vals = list(struct.unpack('<6I', self.arm.uc.mem_read(self.hits_arm + 24 * actor, 24)))
            else:
                r = self.hit_rows[actor]
                vals = [r.damage_bits, r.raw_damage_bits, r.block, r.critical, r.shock, r.disarm]
            result.append(vals)
        return result

    def trace_hits(self):
        self.hit_writes = []

        def write(uc, access, address, size, value, context):
            off = address - self.hits_arm
            if size != 4 or off % 4:
                raise RuntimeError(f'Unexpected C HitFields write size={size} off={off}')
            actor = off // 24
            field = HIT_FIELDS[(off % 24) // 4]
            self.hit_writes.append([actor, field, value & (0xff if (off % 24) >= 8 else 0xffffffff)])

        return self.arm.uc.hook_add(UC_HOOK_MEM_WRITE, write, begin=self.hits_arm, end=self.hits_arm + 47)

    def event_snapshot(self, arm=False):
        rows = []
        a = self.arm
        for i in range(a.read32(self.ensp + 4) if arm else self.ens.count):
            if arm:
                p = a.read32(self.ensp) + 28 * i

                def at(addr):
                    return bytes(a.uc.mem_read(a.read32(addr), a.read32(addr + 4))).decode() if a.read32(addr + 4) else ''

                key = at(p)
                kind = a.read32(p + 8)
                word = a.read32(p + 12)
                value = at(p + 16)
                anim_ptr = a.read32(p + 24)
                anim = at(anim_ptr) if (kind == 5 and anim_ptr) else ''
            else:
                ent = self.ens.entries[i]
                key = C.string_at(ent.key.data, ent.key.length).decode() if ent.key.length else ''
                kind = ent.kind
                word = ent.word
                value = C.string_at(ent.text.data, ent.text.length).decode() if ent.text.length else ''
                if kind == 5 and ent.animation:
                    ap = C.cast(ent.animation, C.POINTER(e.s.Animation)).contents
                    anim = C.string_at(ap.name.data, ap.name.length).decode() if ap.name.length else ''
                else:
                    anim = ''
            if kind == 6:
                vrow = ['perk', word]
            elif kind == 5:
                vrow = ['anim', anim]
            elif kind == 4:
                vrow = ['float', word]
            elif kind == 3:
                vrow = ['byte', word]
            elif kind == 2:
                vrow = ['text', value]
            else:
                vrow = ['none']
            rows.append([key, vrow])
        return sorted(rows)

    def _set_event_ns_entry(self, key, kind, word=0, text_val='', anim_obj=None, anim_arm=0):
        # Update existing slot or append in both native self.ens and ARM self.ensp.
        def nt(t):
            return C.string_at(t.data, t.length).decode() if t.length else ''

        idx = None
        for i in range(self.ens.count):
            if nt(self.ens.entries[i].key) == key:
                idx = i
                break
        if idx is None:
            idx = self.ens.count
            self.ens.count = idx + 1
            self.arm.uc.mem_write(self.ensp + 4, struct.pack('<I', idx + 1))
        kt, kw = self.text(key)
        vt, vw = self.text(text_val) if kind == 2 else (Text(None, 0), [0, 0])
        self.ens.entries[idx] = e.s.Entry(kt, kind, word & 0xffffffff, vt, anim_obj)
        base = self.arm.read32(self.ensp) + 28 * idx
        self.arm.uc.mem_write(base, struct.pack('<7I', kw[0], kw[1], kind, word & 0xffffffff, vw[0], vw[1], anim_arm))

    def deliver_hit(self, emitter, code):
        """Mirror 4a40ed54 Fight.Namespace bindings and execute real sf2_perk_mod_deliver."""
        row = self.hit_snapshot(False)[emitter]
        # Build Sf2PerkEventAnimation matching Move* at 0x10032000 (+0x7c name, +0xa8 templates).
        nt, nw = self.text(self.hit_anim_name)
        tarr = self.hold((Text * len(self.hit_templates))())
        tw = []
        for i, name in enumerate(self.hit_templates):
            tarr[i], w = self.text(name)
            tw += w
        tp = self.words(tw) if tw else 0
        anim = self.hold(e.s.Animation(nt, C.cast(tarr, C.POINTER(Text)) if self.hit_templates else None, len(self.hit_templates)))
        anim_arm = self.words(nw + [tp, len(self.hit_templates)])
        self._set_event_ns_entry('Defense', 2, text_val=self.hit_defense)
        self._set_event_ns_entry('Animation', 5, anim_obj=C.pointer(anim), anim_arm=anim_arm)
        self._set_event_ns_entry('Critical', 3, word=row[3] & 255)
        self._set_event_ns_entry('Shock', 3, word=row[4] & 255)
        self._set_event_ns_entry('Block', 3, word=row[2] & 255)
        self._set_event_ns_entry('Damage', 4, word=row[0])

        self.query_trace = []
        other_trace = []
        other_deliv = []
        a = self.arm

        def at(p):
            return bytes(a.uc.mem_read(a.read32(p), a.read32(p + 4))).decode() if a.read32(p + 4) else ''

        def obs_q(uc, p, n, ctx):
            q = uc.reg_read(UC_ARM_REG_R2)
            args = a.read32(q + 20)
            other_trace.append([at(q + 4), at(q + 12), [at(args + i * 8) for i in range(a.read32(q + 24))], at(q + 28)])

        def obs_d(uc, p, n, ctx):
            other_deliv.append([uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R2), self.event_snapshot(True)])

        hq = a.uc.hook_add(UC_HOOK_CODE, obs_q, begin=a.symbols['sf2_test_modifier_resolve'], end=a.symbols['sf2_test_modifier_resolve'])
        hd = a.uc.hook_add(UC_HOOK_CODE, obs_d, begin=a.symbols['sf2_perk_mod_deliver'], end=a.symbols['sf2_perk_mod_deliver'])
        try:
            st = self.native.sf2_perk_mod_deliver(C.byref(self.runtime), emitter, code)
            ot = a.call(a.symbols['sf2_perk_mod_deliver'], self.runtime_arm, emitter, code)
            if st or ot:
                raise RuntimeError(f'C deliver_hit failed: {st}/{ot}')
        finally:
            a.uc.hook_del(hq)
            a.uc.hook_del(hd)
        if self.query_trace != other_trace:
            raise RuntimeError(f'deliver_hit native/ARM query mismatch: {self.query_trace}/{other_trace}')
        if self.random.value != a.read32(self.random_arm):
            raise RuntimeError('deliver_hit native/ARM PRNG mismatch')
        n = self.snapshot_fight(False)
        b = self.snapshot_fight(True)
        if n != b:
            raise RuntimeError(f'deliver_hit native/ARM state differs\n{n}\n{b}')
        self.delivery_trace = other_deliv
        return n


def parser_nodes():
    # Absent vs empty vs negative/zero/positive/hex/saturation across all 4 flags + Damage + Frames.
    for crit, blk, dmg, fr in itertools.product(
        (None, '', '0', '1', '-1'),
        (None, '', '0', '1'),
        (None, '', '0.5', '?Hit[].Damage+1'),
        (None, '', '1'),
    ):
        node = ET.Element('SetHit', Name='H', Namespace='NS')
        for k, val in (('Critical', crit), ('Block', blk), ('Damage', dmg), ('Frames', fr)):
            if val is not None:
                node.set(k, val)
        yield node
    for text in ('0', '1', '-1', '-5', '+1', '-0', '0x10', '-0x10', '+0x10', ' 0x1a', ' -0x1a', '010', '1.9', '1e2',
                 '   ', 'abc', '(1)', '2147483647', '2147483648', '-2147483648', '-2147483649', '999999999999', '-999999999999'):
        yield ET.Element('SetHit', Critical=text, Block=text, Shock=text, Disarm=text)
    yield ET.Element('SetHit', critical='1', block='1', shock='1', disarm='1', damage='5', Value='7', Player='Both')
    yield ET.Element('SetHit', Shock='2', Disarm='0', Player='Enemy')


def parser_only_unsafe_nodes():
    # Non-empty Damage texts whose strtof == 0 triggers unsafe/invalid original RPN.
    for text in (' ', 'abc', '1e-50', '(1/)'):
        yield ET.Element('SetHit', Critical='1', Damage=text)


def double_conversion_cases(o, p, counts, digest):
    """Verify single 4a20e7dc run, double 4a2176ac conversion and double RPN fallback on zero."""
    texts = ['0', '-0', '+0', '1', '-1.25', '0.1', '0+3', '1+2', '0x1.8p2',
             'nan', '-nan', 'nan(1234)', 'inf', '-inf', '1e39', '-1e39', '1e-45',
             '(0.75)', '(-0.75)', '(1/3)', '(-1/3)', '(-0)', '(0)', '?UniformFloatRandom[]']
    for idx, text in enumerate(texts):
        node = ET.Element('SetHit', Critical='1', Block='0', Shock='2', Disarm='0', Damage=text)
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got:
            raise RuntimeError(f'Conversion parser {text!r}: {want}/{got}')
        actors, f = m.fields(idx % 8)
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        init_hits = [[0x3f000000, 0x3f400000, 0xa5, 0x5a, 0xff, 0x11], [0x40000000, 0x40400000, 0x01, 0x00, 0x02, 0x03]]
        o.setup_hits(init_hits, idx % 2, f['queries']['context']['hit'])
        p.setup_hits(init_hits, idx % 2, f['queries']['context']['hit'])
        oh = o.trace_hits()
        ph = p.trace_hits()
        orh = o.trace_program_runs()
        prh = p.trace_program_runs()
        conv = []

        def obs(uc, pc, sz, ctx):
            conv.append(pc)

        ch = [o.uc.hook_add(UC_HOOK_CODE, obs, begin=pc, end=pc) for pc in (0x4a20e7dc, 0x4a2176ac, 0x4a210508)]
        try:
            expected = o.execute('apply', [0], idx % 2, 1 - (idx % 2))
            actual = p.execute('apply', [0], idx % 2, 1 - (idx % 2))
        finally:
            for h in oh + [orh] + ch:
                o.uc.hook_del(h)
            for h in (ph, prh):
                p.arm.uc.hook_del(h)
        if conv.count(0x4a20e7dc) != 1 or conv.count(0x4a2176ac) != 2:
            raise RuntimeError(f'Damage eval/strtof count wrong for {text!r}: {conv}')
        # After 4a2176ac, 4a210508 runs twice iff the string's strtof prefix is 0.0.
        after_first = conv[conv.index(0x4a2176ac):]
        rpn_fallbacks = after_first.count(0x4a210508)
        if rpn_fallbacks not in (0, 2):
            raise RuntimeError(f'Asymmetric double RPN fallback for {text!r}: {after_first}')
        if expected != actual or o.hit_snapshot() != p.hit_snapshot() or p.hit_snapshot() != p.hit_snapshot(True) or o.hit_writes != p.hit_writes or o.program_runs != p.program_runs or o.query_trace != p.query_trace:
            raise RuntimeError(f'Conversion {text!r} mismatch: hits {o.hit_snapshot()}/{p.hit_snapshot()}/{p.hit_snapshot(True)} writes {o.hit_writes}/{p.hit_writes}')
        if [w[1] for w in o.hit_writes] != ['critical', 'shock', 'disarm', 'block', 'raw_damage', 'damage']:
            raise RuntimeError(f'Unexpected write order for {text!r}: {o.hit_writes}')
        counts['conversion_cases'] += 1
        counts['double_rpn_cases'] += int(rpn_fallbacks == 2)
        counts['conversion_writes'] += len(o.hit_writes)
        digest.update(json.dumps(['conv', text, o.hit_snapshot(), o.hit_writes, conv.count(0x4a2176ac), rpn_fallbacks, actual]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1


def statistics_cases(o, p, counts, digest):
    """Exhaustive owner/incoming/source x raw isPlayer x Critical (absent/-5/INT_MIN/""/0/1/2/INT_MAX)."""
    crit_values = (None, '-5', '-2147483648', '', '0', '1', '2', '2147483647')
    actions_xml = []
    for cv in crit_values:
        node = ET.Element('SetHit', Block='0')
        if cv is not None:
            node.set('Critical', cv)
        actions_xml.append(ET.tostring(node, encoding='unicode'))
    blocks = [
        e.block(''.join(actions_xml)),
        e.block('<SetHit Critical="1"/>', owner=1, identity=2, mask=0),
    ]
    want = o.build_fight(blocks)
    got = p.begin_fight(blocks, o.names)
    if want != got:
        raise RuntimeError('Statistics suite parser mismatch')
    for case in range(80):
        owner = case % 2
        incoming = (case // 2) % 2
        source = (case // 4) % 2
        raw = (0, 1, 165, 255, 256)[(case // 8) % 5]
        fight = case // 40
        actors, f = m.fields(case % 8)
        f['actors'][owner]['is_player'] = raw
        f['actors'][1 - owner]['is_player'] = int(not (raw & 255))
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
        second_id = 77 if case % 2 else 91
        o.put(o.parents[1] + 0x20, second_id)
        p.data[8].perk_id = second_id
        p.arm.uc.mem_write(p.data_arm[8] + 172, struct.pack('<I', second_id))
        stats = [[], [101, 77]] if (case // 2) % 2 else [[101, 77], []]
        expected_stats = [list(row) for row in stats]
        o.setup_statistics(stats)
        p.setup_statistics(stats)
        init_hits = [[0x3f800000, 0x3f800000, 1, 0, 0, 0], [0x40000000, 0x40000000, 1, 0, 0, 0]]
        o.setup_hits(init_hits, source, f['queries']['context']['hit'])
        p.setup_hits(init_hits, source, f['queries']['context']['hit'])
        # Run one zero-Critical step (should NEVER append), one non-zero/negative Critical step, and private identity step.
        zero_idx = 3 + (case % 2)  # "" or "0"
        nonzero_idx = (0, 1, 2, 5, 6, 7)[case % 6]  # absent, -5, INT_MIN, 1, 2, INT_MAX
        for step, (indices, state_index, perk_id, expect_stat) in enumerate((
            ([zero_idx], 0, 77, False),
            ([nonzero_idx], 0, 77, True),
            ([nonzero_idx], 0, 77, True),
            ([8], 1, second_id, True),
        )):
            old = o.state
            o.state = o.states[state_index]
            p.state = p.perk_states[state_index].active
            p.state_arm = p.ps_arm[state_index] + 12
            oh = o.trace_hits()
            ph = p.trace_hits()
            try:
                expected = o.execute('apply', indices, incoming, source)
                actual = p.execute('apply', indices, incoming, source)
            finally:
                for h in oh:
                    o.uc.hook_del(h)
                p.arm.uc.hook_del(ph)
            if expect_stat and (raw & 255) and perk_id not in expected_stats[source]:
                expected_stats[source].append(perk_id)
            if expected != actual or actual[0][4] != expected_stats or o.hit_snapshot() != p.hit_snapshot() or p.hit_snapshot() != p.hit_snapshot(True) or o.hit_writes != p.hit_writes:
                raise RuntimeError(f'SetHit stats {case}/{step}: {expected}/{actual}, want IDs {expected_stats}, writes {o.hit_writes}/{p.hit_writes}')
            counts['statistics_phases'] += 1
            counts['statistics_writes'] += len(o.hit_writes)
            digest.update(json.dumps(['stats', case, step, raw, fight, actual, o.hit_snapshot(), o.hit_writes]).encode())
            o.state = old
        counts['statistics_cases'] += 1
    for trigger in o.triggers:
        o.call(0x4a6f8e18, trigger)
        counts['destructors'] += 1


def hit_delivery_cases(o, p, counts, digest):
    """Real 4a40ed54 HitPreCrit(5)/HitPostCrit(6)/PostHit(7) + live Hit query + Fight.Namespace + nested ModExpires."""
    # Trigger 0 (owner 0): HitPreCrit (Player=Me or Enemy) with Block=1 -> SetHit Critical=1, Block=0, Damage="?Hit[].BaseDamage+?Hit[].Damage", plus ClearMods Anchor.
    # Trigger 1 (owner 1): HitPreCrit -> queued SetHit reading updated ?Hit[].Damage & ?Hit[].Critical & ?Hit[].BaseDamage during flush!
    # Trigger 2 (owner 0): ModExpires Anchor (nested inside HitPreCrit flush!) -> SetVariable reading updated ?Hit[].Damage & ?Hit[].BaseDamage!
    # Trigger 3 (owner 1): HitPostCrit filtering on updated Fight.Namespace (Critical=1, Block=0, DamageMin=1) -> SetHit Shock=1, Disarm=1!
    # Trigger 4 (owner 0): PostHit filtering on updated Fight.Namespace (Shock=1, Critical=1) -> ModVariable capturing final ?Hit[].Damage!
    blocks = [
        e.block(
            '<SetHit Critical="1" Block="0" Damage="?Root[?Hit[].Damage+?Hit[].Critical]" Frames="?Variable[EffectStep]+1"/>'
            '<ClearMods Name="Anchor"/>'
            '<ModFlag Name="Anchor" Namespace="HitNS" Frames="1"/>',
            events='<HitPreCrit Player="Me" Block="1"/><HitPreCrit Player="Enemy" Block="1"/>',
            conditions='<GreaterEqual Value1="?Hit[].Damage" Value2="0"/>',
            owner=0, identity=1, mask=(1 << 5),
        ),
        e.block(
            '<SetHit Damage="?Root[?Hit[].Damage*2+?Hit[].BaseDamage]"/>'
            '<SetVariable Name="SeenPre" Value="?Hit[].Damage"/>',
            events='<HitPreCrit Player="Me"/><HitPreCrit Player="Enemy"/>',
            owner=1, identity=2, mask=(1 << 5),
        ),
        e.block(
            '<SetVariable Name="NestedHitDmg" Value="?Hit[].Damage"/>'
            '<SetVariable Name="NestedHitBase" Value="?Hit[].BaseDamage"/>'
            '<SetHit Disarm="1"/>',
            events='<ModExpires Name="Anchor"/>',
            owner=0, identity=1, mask=(1 << 11),
        ),
        e.block(
            '<SetHit Shock="1" Damage="?Root[?Hit[].Damage+5]"/>',
            events='<HitPostCrit Player="Me" Critical="1" Block="0" DamageMin="1"/><HitPostCrit Player="Enemy" Critical="1" Block="0" DamageMin="1"/>',
            owner=1, identity=2, mask=(1 << 6),
        ),
        e.block(
            '<ModVariable Name="FinalHit" Value="?Hit[].Damage" Frames="1"/>',
            events='<PostHit Player="Me" Shock="1" Critical="1"/><PostHit Player="Enemy" Shock="1" Critical="1"/>',
            owner=0, identity=1, mask=(1 << 7),
        ),
    ]
    want = o.build_fight(blocks)
    got = p.begin_fight(blocks, o.names)
    for row in want:
        row.pop('clear_name', None)
        row.pop('clear_namespace', None)
    if want != got:
        raise RuntimeError(f'Hit delivery parser mismatch: {want}/{got}')
    for case in range(8):
        emitter = case % 2
        actors, f = m.fields(case)
        for actor, extra in enumerate(f['queries']['extras']):
            extra['attributes'] = [(key, 13 + actor) for key in o.names]
        f['queries']['context']['hit']['present'] = 1
        f['queries']['context']['hit']['player'] = emitter
        f['queries']['context']['hit']['enemy'] = 1 - emitter
        f['queries']['context']['hit']['block_attribute'] = 13 + emitter
        f['queries']['context']['hit']['critical_attribute'] = 13 + (1 - emitter)
        o.setup_fight(blocks, actors, f, 'Earlier')
        p.setup_fight(blocks, actors, f, 'Earlier')
        init_hits = [
            [c.bits(4.0 + case), c.bits(4.5 + case), 1, 0, 0, 0],
            [c.bits(6.0 + case), c.bits(6.5 + case), 1, 0, 0, 0],
        ]
        o.setup_hits(init_hits, emitter, f['queries']['context']['hit'], anim_name='Slash')
        p.setup_hits(init_hits, emitter, f['queries']['context']['hit'], anim_name='Slash')
        # Pre-apply Anchor ModFlag on state 0 so ClearMods inside HitPreCrit triggers nested ModExpires!
        if o.execute('apply', [2], 0, emitter) != p.execute('apply', [2], 0, emitter):
            raise RuntimeError('Hit delivery Anchor setup mismatch')
        for code in (5, 6, 7):
            oh = o.trace_hits()
            ph = p.trace_hits()
            orh = o.trace_program_runs()
            prh = p.trace_program_runs()
            peak = [0]

            def depth(uc, access, address, size, value, context):
                peak[0] = max(peak[0], value)

            dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
            try:
                expected = o.deliver_hit(emitter, code)
                actual = p.deliver_hit(emitter, code)
            finally:
                for h in oh + [orh]:
                    o.uc.hook_del(h)
                for h in (ph, prh, dh):
                    p.arm.uc.hook_del(h)
            if expected != actual or o.hit_snapshot() != p.hit_snapshot() or p.hit_snapshot() != p.hit_snapshot(True) or o.hit_writes != p.hit_writes or o.program_runs != p.program_runs or o.query_trace != p.query_trace or o.delivery_trace != p.delivery_trace or o.read32(o.random_address()) != p.random.value:
                raise RuntimeError(f'Hit delivery case={case} code={code}: {expected}/{actual}; hits {o.hit_snapshot()}/{p.hit_snapshot()}; writes {o.hit_writes}/{p.hit_writes}; ns {o.event_snapshot()}/{p.event_snapshot()}')
            counts['hit_delivery_phases'] += 1
            counts['hit_delivery_writes'] += len(o.hit_writes)
            counts['hit_delivery_nested_phases'] += int(peak[0] > 1)
            counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
            digest.update(json.dumps(['hit_delivery', case, code, actual, o.hit_snapshot(), o.hit_writes, o.program_runs, o.query_trace, o.delivery_trace]).encode())
        counts['hit_delivery_cases'] += 1
    for trigger in o.triggers:
        o.call(0x4a6f8e18, trigger)
        counts['destructors'] += 1


def explicit_removal_cases(o, p, counts, digest):
    """Explicit 700c34 sweep of a forced indexed SetHit record: reevaluates Frames, NO Hit/stat undo, NO ModExpires."""
    for frames in (None, '', '2', '?Variable[EffectStep]+?UniformFloatRandom[]+1'):
        node = ET.Element('SetHit', Name='ForcedHit', Namespace='NS', Critical='1', Block='0', Damage='5')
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
            init_hits = [[0x40800000, 0x40a00000, 1, 1, 0, 1], [0x3f800000, 0x3f800000, 0, 0, 1, 0]]
            o.setup_hits(init_hits, 0, f['queries']['context']['hit'])
            p.setup_hits(init_hits, 0, f['queries']['context']['hit'])
            # Inject an indexed expired record directly without altering parsed retained byte (0).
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
            p.arm.uc.mem_write(p.state_arm + 4, struct.pack('<I', 1))
            oh = o.trace_hits()
            ph = p.trace_hits()
            try:
                expected = o.execute('sweep')
                actual = p.execute('sweep')
            finally:
                for h in oh:
                    o.uc.hook_del(h)
                p.arm.uc.hook_del(ph)
            if expected != actual or o.hit_writes or p.hit_writes or o.hit_snapshot() != init_hits or p.hit_snapshot() != init_hits or o.delivery_trace:
                raise RuntimeError(f'Explicit removal {frames}/{j}: unexpected mutation/delivery')
            if o.read32(rec_o + 20) != rec_n.frames or rec_n.frames != p.arm.read32(rec_a + 20):
                raise RuntimeError('Explicit removal Frames reevaluation differs')
            counts['explicit_removal_cases'] += 1
            digest.update(json.dumps(['removal', frames, j, actual, rec_n.frames, o.query_trace]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1


def directed_nodes():
    rows = [
        {},
        dict(Critical='', Block='', Shock='', Disarm='', Damage=''),
        dict(Critical='1', Block='0', Shock='2', Disarm='0', Damage='?Hit[].Damage+?Hit[].Critical'),
        dict(Critical='0', Block='1', Shock='0', Disarm='1', Damage='?Hit[].BaseDamage'),
        dict(Critical='-5', Block='-1', Shock='-2147483648', Disarm='2147483647', Damage='0'),
        dict(Critical='0x10', Block='-0x10', Shock='+0x10', Disarm='010', Damage='-0'),
        dict(Critical='1', Damage='nan'),
        dict(Critical='0', Damage='-nan'),
        dict(Critical='1', Damage='?Variable[EffectStep]+?UniformFloatRandom[]'),
        dict(Block='0', Damage='?PlayerParameter[Me].Health*0.5'),
        dict(Shock='1', Disarm='1', Player='Enemy'),
        dict(Critical='1', Block='0', Damage='2.5', Player='Both'),
        dict(Critical='1', Damage='0+3', Frames='?Variable[EffectStep]+1'),
        dict(Critical='0', Block='0', Frames='2', Name='SetHitName', Namespace='NS'),
    ]
    return [ET.Element('SetHit', row) for row in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hard-float', action='store_true')
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()
    o = OriginalSetHit()
    p = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(
        parser_cases=0, parser_only_unsafe_cases=0, parser_int_getters=0,
        conversion_cases=0, double_rpn_cases=0, conversion_writes=0,
        statistics_cases=0, statistics_phases=0, statistics_writes=0,
        hit_delivery_cases=0, hit_delivery_phases=0, hit_delivery_writes=0, hit_delivery_nested_phases=0,
        explicit_removal_cases=0,
        source_action_records=0, directed_cases=0, cases=0, phases=0,
        ordered_writes=0, body_calls=0, primary_body_calls=0, source_body_calls=0,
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

    # 1. Parser suite + parser-only unsafe Damage RPN cases.
    for node in parser_nodes():
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got or 0x58 not in o.allocations:
            raise RuntimeError(f'SetHit parser {ET.tostring(node)}: {want}/{got}')
        counts['parser_cases'] += 1
        counts['parser_int_getters'] += o.sethit_parser_getters
        digest.update(json.dumps(['parser', ET.tostring(node, encoding='unicode'), want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1
    for node in parser_only_unsafe_nodes():
        blocks = [e.block(ET.tostring(node, encoding='unicode'))]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        if want != got or 0x58 not in o.allocations:
            raise RuntimeError(f'SetHit parser-only unsafe {ET.tostring(node)}: {want}/{got}')
        counts['parser_only_unsafe_cases'] += 1
        counts['parser_int_getters'] += o.sethit_parser_getters
        digest.update(json.dumps(['parser-only-unsafe', ET.tostring(node, encoding='unicode'), want]).encode())
        o.call(0x4a6f8e18, o.trigger)
        counts['destructors'] += 1

    # 2. Dedicated double conversion, statistics, Hit delivery, and explicit removal suites.
    double_conversion_cases(o, p, counts, digest)
    statistics_cases(o, p, counts, digest)
    hit_delivery_cases(o, p, counts, digest)
    explicit_removal_cases(o, p, counts, digest)

    # 3. Fresh oracle instance for real cache/Set loader (isolating lazy globals from earlier runs).
    o = OriginalSetHit()
    corpus = []
    if not args.smoke:
        o.prepare(paths[1].read_bytes())
        o.load_cache()
        corpus = [n for ts in o.loaded_triggers.values() for t in ts for n in s.element(t).findall('Actions/SetHit')]
        if len(corpus) != 30:
            raise RuntimeError(f'Source SetHit record count changed: {len(corpus)}')
    directed = directed_nodes()
    counts['source_action_records'] = len(corpus)
    counts['directed_cases'] = len(directed)
    print('Source SetHit records:', len(corpus), flush=True)

    # 4. Composed suite across all 30 source SetHit + directed records.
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
            + '<SetVariable Name="SeenHit" Value="?Hit[].Damage"/>'
        )
        response = e.block(
            '<SetHit Shock="1" Disarm="1" Damage="?Hit[].BaseDamage"/>'
            + '<SetVariable Name="Seen" Value="?Hit[].Damage"/>'
            + '<ClearMods Name="NestedAnchor"/>',
            '<ModExpires Name="A"/>',
            '<GreaterEqual Value1="?Variable[EffectStep]" Value2="0"/>',
        )
        inner = e.block(
            '<SetHit Critical="0" Block="1" Damage="0"/>'
            + '<SetCooldown Button="Ranged" Frames="2"/>',
            '<ModExpires Name="NestedAnchor" Namespace="Nested"/>',
        )
        remote = e.block('<ModFlag Name="Remote" Namespace="NS" Frames="1"/>', owner=1, identity=2, mask=0)
        blocks = [primary, response, inner, remote]
        want = o.build_fight(blocks)
        got = p.begin_fight(blocks, o.names)
        for row in want:
            row.pop('clear_name', None)
            row.pop('clear_namespace', None)
        if want != got:
            raise RuntimeError(f'SetHit composed payload {index}: {want}/{got}')
        primary_calls = 0
        uses_hit = 'Hit[' in node.get('Damage', '')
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
            rows, views, listeners = v.v.v.v.v.state_fields(j)
            o.setup_cooldown(rows, views, listeners)
            p.setup_cooldown(rows, views, listeners, [name for name, val in o.button_map() if val == 0])
            o.setup_damage([0x7fc12345, 0x80000000])
            p.setup_damage([0x7fc12345, 0x80000000])
            o.setup_scale([0x80000000, 0x7fc12345])
            p.setup_scale([0x80000000, 0x7fc12345])
            impulse = [[c.bits(j + 0.125), 0x7fc12345, 0x80000000], [0xff800000, c.bits(-j - 0.75), 0xffffffff]]
            o.setup_impulse(impulse)
            p.setup_impulse(impulse)
            items = [('Alpha', 'Attack'), ('Beta', 'Block'), ('Alpha', 'Attack')]
            p.setup_intervals(o.setup_intervals([v.interval_block(items), v.interval_block(list(reversed(items)))]))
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
                oh = o.trace_hits()
                ph = p.trace_hits()
                orh = o.trace_program_runs()
                prh = p.trace_program_runs()
                calls = []
                peak = [0]
                notifications = []

                def observe(uc, pc, size, context):
                    nonlocal primary_calls
                    if pc == 0x4a202560:
                        notifications.append(uc.reg_read(UC_ARM_REG_R1))
                    else:
                        calls.append(pc)
                    if pc == 0x4a6fca30 and o.read32(uc.reg_read(UC_ARM_REG_R1) + 12) == o.actions[0]:
                        primary_calls += 1

                ch = [o.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc) for pc in (0x4a6fca30, 0x4a6fd408, 0x4a6fefe4, 0x4a202560)]

                def depth(uc, access, address, size, value, context):
                    peak[0] = max(peak[0], value)

                dh = p.arm.uc.hook_add(UC_HOOK_MEM_WRITE, depth, begin=p.fight_arm + 72, end=p.fight_arm + 75)
                before = [o.damage_snapshot(), o.scale_snapshot(), o.impulse_snapshot(), o.cooldown_snapshot(), o.interval_snapshot()]
                try:
                    expected = o.execute(op, indices, j % 2, (j // 2) % 2)
                    actual = p.execute(op, indices, j % 2, (j // 2) % 2)
                except Exception as error:
                    raise RuntimeError(f'SetHit case={index} j={j} op={op} node={ET.tostring(node)}') from error
                finally:
                    for h in oh + [orh] + ch:
                        o.uc.hook_del(h)
                    for h in (ph, prh, dh):
                        p.arm.uc.hook_del(h)
                random = o.read32(o.random_address())
                usage = o.usage_snapshot()
                if expected != actual or o.hit_snapshot() != p.hit_snapshot() or p.hit_snapshot() != p.hit_snapshot(True) or o.hit_writes != p.hit_writes or o.program_runs != p.program_runs or o.query_trace != p.query_trace or o.delivery_trace != p.delivery_trace or random != p.random.value or usage != p.usage_snapshot(False) or usage != p.usage_snapshot(True):
                    raise RuntimeError(f'SetHit state {index}/{j}/{op}: hits {o.hit_snapshot()}/{p.hit_snapshot()}; writes {o.hit_writes}/{p.hit_writes}; runs {o.program_runs}/{p.program_runs}; queries {o.query_trace}/{p.query_trace}')
                after = [o.damage_snapshot(), o.scale_snapshot(), o.impulse_snapshot(), o.cooldown_snapshot(), o.interval_snapshot()]
                for fn in ('damage_snapshot', 'scale_snapshot', 'impulse_snapshot', 'cooldown_snapshot', 'interval_snapshot'):
                    if getattr(o, fn)() != getattr(p, fn)() or getattr(p, fn)() != getattr(p, fn)(True):
                        raise RuntimeError('Composed model differs: ' + fn)
                if indices == [0] and (before != after or o.delivery_trace or notifications or 0x4a6fd408 in calls or o.read32(o.state + 16) != o.read32(o.state + 20)):
                    raise RuntimeError('Standalone SetHit retained/notified/changed unrelated fields')
                if calls.count(0x4a6fd408) != calls.count(0x4a6fefe4):
                    raise RuntimeError('PerkStart called outside SetModFrames control')
                counts['setmodframes_calls'] += calls.count(0x4a6fefe4)
                counts['phases'] += 1
                counts['query_boundaries'] += len(o.query_trace)
                counts['program_runs'] += len(o.program_runs)
                counts['body_calls'] += calls.count(0x4a6fca30)
                counts['start_calls'] += calls.count(0x4a6fd408)
                counts['ordered_writes'] += len(o.hit_writes)
                counts['deliveries'] += len(o.delivery_trace)
                counts['nested_phases'] += int(peak[0] > 1)
                counts['peak_delivery_depth'] = max(counts['peak_delivery_depth'], peak[0])
                counts['no_fight_phases'] += int(not p.runtime.fight_present)
                digest.update(json.dumps([index, j, op, state_index, actual, o.hit_snapshot(), o.hit_writes, random, usage, o.query_trace, o.program_runs, o.delivery_trace, after]).encode())
                o.state = old

            check('apply', [0])
            check('apply', [18], 1)
            check('apply', [0, 1, 2, 3, 4, 12, 6, 7, 8, 9, 10])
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
            check('apply', [1] if uses_hit else [0, 1])
            check('apply', [3, 5])
            check('tick')

        expected_primary = (16 if uses_hit else 20) if args.smoke else (32 if uses_hit else 40)
        if primary_calls != expected_primary:
            raise RuntimeError(f'Primary SetHit calls: {primary_calls} != {expected_primary}')
        counts['primary_body_calls'] += primary_calls
        if index < len(corpus):
            counts['source_body_calls'] += primary_calls
        counts['cases'] += 1
        for trigger in o.triggers:
            o.call(0x4a6f8e18, trigger)
            counts['destructors'] += 1
        if index % 10 == 0:
            print(f'SetHit composed {index + 1}/{len(corpus) + len(directed)}', flush=True)

    if not counts['nested_phases'] or not counts['hit_delivery_nested_phases'] or counts['start_calls'] != counts['setmodframes_calls']:
        raise RuntimeError('Missing nested delivery path or unexpected PerkStart')
    if args.smoke:
        print('PASS SetHit smoke', counts, digest.hexdigest(), flush=True)
        return

    sanitizer = temp_path('test-perk-sethit-sanitize')
    subprocess.run(
        p.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer']
        + p.modules + [str(ROOT / 'engine/tests/test_perk_sethit.c'), '-lm', '-o', str(sanitizer)],
        check=True,
    )
    subprocess.run([str(sanitizer)], check=True)

    files = {
        'tools/verify-perk-sethit.py',
        'tools/sf2_sethit_oracle.py',
        'engine/tests/test_perk_sethit.c',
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
            'real Perk factory 6e49d8, 0x58 allocation, 4a8edcc0 vtable, parser 6e8f94, four 4a238160(-1) integer getters and optional Damage interpreter +0x54',
            'real 6fca30 body on source (record+4): Critical(+1c3)->Shock(+1c4)->Disarm(+1c5)->Block(+1c2), single 4a20e7dc eval, double 4a2176ac/RPN conversion into source+1a8 then +1a4',
            'real owner isPlayer 4a495b88 & Critical!=0 statistics unique append 4a6fc970 on source+1d0, real 4a40ed54 HitPreCrit/HitPostCrit/PostHit delivery, live Fight+1f4 Hit queries, nested ModExpires and Trigger destructors 4a6f8e18/4a6e3d60',
        ],
        fixtures=[
            'indexed Fight registrations (including 4a6fb330 HitPreCrit/HitPostCrit/PostHit vectors) and current actor/model/indicator/Hit fields; no full constructors',
            'embedded actor+0x170 Hit fields bound to Fight+0x1f4 and Fight.Namespace; 4a40ed54 executes directly in original ARM',
            'stable capacity 128 active/name vectors and monotonic record pool; all 30 source SetHit Actions kept whole after real cache/Set substitution; synthetic compositions are not full source Triggers',
        ],
        limitations=[
            '9 other Action kinds, rating, full runtime destructors, constructors, forced caller and other observers remain',
            'unsafe non-numeric zero-fallback RPN Damage texts are parser-only and refused in C with SF2_ANIM_FORMAT; later combat HP/stun/disarm consumption in 4a40fab0 is not activated',
            'GUI unchanged, no new GUI run; stage 2 and full game incomplete',
        ],
    )
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT / 'build/recovery' / ('perk-sethit' + suffix + '-validation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('PASS SetHit', counts, digest.hexdigest(), flush=True)


if __name__ == '__main__':
    main()
