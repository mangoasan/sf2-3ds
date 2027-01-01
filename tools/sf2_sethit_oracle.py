"""Genuine kind-9 SetHit parser, source Hit mutation, statistics and Hit delivery.

Game/libc bodies execute unchanged ARM. Hooks observe parser defaults, pugixml
as_int(-1) calls, Damage expression/double conversion, source Hit writes and
4a40ed54/4a700814 delivery; none supplies game answers.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1
from sf2_disableinterval_oracle import OriginalDisableInterval
from sf2_attack_assets import guest_string

HIT_OFFSETS = {
    0x1c3: ('critical', 1),
    0x1c4: ('shock', 1),
    0x1c5: ('disarm', 1),
    0x1c2: ('block', 1),
    0x1a8: ('raw_damage', 4),
    0x1a4: ('damage', 4),
}


class OriginalSetHit(OriginalDisableInterval):
    def trace_program_runs(self):
        self.program_runs = []
        programs = {}
        for index, p in enumerate(self.actions):
            base = self.read32(p + 24)
            kind = self.read32(p + 16)
            if base:
                programs[base] = [index, 'Frames']
            if kind == 9:
                damage = self.read32(p + 0x54)
                if damage:
                    programs[damage] = [index, 'Damage']
            if kind == 10:
                programs[p + 0x50] = [index, 'SetFrames']
            if kind in (17, 18):
                programs[p + 0x44] = [index, 'Value']
            if kind == 18:
                programs[p + 0xf8] = [index, 'MinValue']
                programs[p + 0x1ac] = [index, 'MaxValue']

        def observe(uc, pc, size, context):
            role = programs.get(uc.reg_read(UC_ARM_REG_R0))
            if role is not None:
                self.program_runs.append(role)

        return self.uc.hook_add(UC_HOOK_CODE, observe, begin=0x4a20e7dc, end=0x4a20e7dc)

    def build_actions(self, *args, **kwargs):
        defaults = []
        int_calls = []

        def observe(uc, pc, size, context):
            if pc == 0x4a6e8f94:
                p = uc.reg_read(UC_ARM_REG_R0)
                defaults.append([
                    self.read32(p + 0x44),
                    self.read32(p + 0x48),
                    self.read32(p + 0x4c),
                    self.read32(p + 0x50),
                    self.read32(p + 0x54),
                    self.uc.mem_read(p + 0x34, 1)[0],
                ])
            elif 0x4a6e8f94 <= uc.reg_read(UC_ARM_REG_LR) < 0x4a6e9180:
                int_calls.append(uc.reg_read(UC_ARM_REG_R1))

        hooks = [self.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc)
                 for pc in (0x4a6e8f94, 0x4a238160)]
        try:
            rows = super().build_actions(*args, **kwargs)
        finally:
            for h in hooks:
                self.uc.hook_del(h)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 9:
                if self.read32(p) != 0x4a8edcc0 or self.read32(self.read32(p) + 8) != 0x4a6e8f94:
                    raise RuntimeError('Kind 9 vtable/parser changed')
                row['hit_flags'] = [self.read32(p + 0x44 + 4 * i) for i in range(4)]
                damage = self.read32(p + 0x54)
                if damage:
                    row['attributes'] = [['Damage', self.program_sources[damage]]]
        count = sum(row['kind'] == 9 for row in rows)
        if defaults != [[0, 0, 0, 0, 0, 0]] * count:
            raise RuntimeError(f'Kind 9 pre-parser defaults changed: {defaults}')
        if int_calls != [0xffffffff] * (4 * count):
            raise RuntimeError(f'Kind 9 as_int(-1) calls changed: {int_calls}')
        self.sethit_parser_getters = len(int_calls)
        return rows

    def setup_fight(self, blocks, actors, fields, initial=None):
        super().setup_fight(blocks, actors, fields, initial)
        # Index HitPreCrit=5 (+0x40), HitPostCrit=6 (+0x4c), PostHit=7 (+0x58)
        # in the real 4a6fb330 actor_entry candidate vectors.
        for owner, actor in zip(dict.fromkeys(b[1] for b in blocks), self.actor_entries):
            for code, offset in ((5, 0x40), (6, 0x4c), (7, 0x58)):
                values = [self.triggers[i] for i, b in enumerate(blocks)
                          if b[1] == owner and (b[4] & (1 << code))]
                data = self.call(0x4a78f3e8, 4 * (len(values) + 1))
                for i, v in enumerate(values):
                    self.put(data + 4 * i, v)
                for i, v in enumerate((data, data + 4 * len(values), data + 4 * (len(values) + 1))):
                    self.put(actor + offset + 4 * i, v)

    def setup_hits(self, rows, hit_actor, hit_meta=None, anim_name='Slash'):
        """Populate actor+0x170 embedded Hit structs and point Fight+0x1f4."""
        self.hit_anim_name = anim_name
        # Ensure Move* at 0x10032000 has a valid Move name at +0x7c for 4a46bc84.
        self.string(0x10032000 + 0x7c, anim_name)
        for actor, row in enumerate(rows):
            hit = 0x10040000 + actor * 0x1000 + 0x170
            self.uc.mem_write(hit, bytes(0x60))
            if hit_meta is not None:
                self.put(hit + 0x2c, 0x10032000)
                self.put(hit + 0x30, hit_meta['base_damage'])
                self.string(hit + 0x3c, hit_meta['defense_attribute'])
                self.put(hit + 0x58, 0 if hit_meta['player'] == 0xffffffff else 0x10040000 + hit_meta['player'] * 0x1000)
                self.put(hit + 0x5c, 0 if hit_meta['enemy'] == 0xffffffff else 0x10040000 + hit_meta['enemy'] * 0x1000)
            self.put(hit + 0x34, row[0])
            self.put(hit + 0x38, row[1])
            self.uc.mem_write(hit + 0x52, bytes(x & 255 for x in row[2:6]))
        self.put(0x100301f4, (0x10040000 + hit_actor * 0x1000 + 0x170) if hit_actor in (0, 1) else 0)

    def hit_snapshot(self):
        result = []
        for actor in range(2):
            base = 0x10040000 + actor * 0x1000
            result.append([
                self.read32(base + 0x1a4),
                self.read32(base + 0x1a8),
                *self.uc.mem_read(base + 0x1c2, 4),
            ])
        return result

    def trace_hits(self):
        self.hit_writes = []

        def write(uc, access, address, size, value, context):
            for actor in range(2):
                off = address - (0x10040000 + actor * 0x1000)
                info = HIT_OFFSETS.get(off)
                if info is not None:
                    name, expected_size = info
                    if size != expected_size:
                        raise RuntimeError(f'Original SetHit write width {name}: {size} != {expected_size}')
                    self.hit_writes.append([actor, name, value & (0xff if size == 1 else 0xffffffff)])
                    return

        return [
            self.uc.hook_add(UC_HOOK_MEM_WRITE, write, begin=0x100401a4 + a * 0x1000, end=0x100401c5 + a * 0x1000)
            for a in range(2)
        ]

    def event_snapshot(self):
        ns = self.manager + 8
        rows = []
        for bucket in range(self.read32(ns + 4), self.read32(ns + 8), 4):
            node = self.read32(bucket)
            while node:
                key = guest_string(self, node + 4)
                value = self.read32(node + 16)
                if not value:
                    v = ['none']
                elif key == 'ParentPerk':
                    v = ['perk', (value - 0x10070000) // 0x2000 + 1 if value in self.parents else 0]
                elif key in ('Critical', 'Shock', 'Block'):
                    v = ['byte', self.uc.mem_read(value, 1)[0]]
                elif key == 'Damage':
                    v = ['float', self.read32(value)]
                elif key == 'Animation':
                    v = ['anim', guest_string(self, value + 0x7c)]
                else:
                    v = ['text', guest_string(self, value)]
                rows.append([key, v])
                node = self.read32(node)
        return sorted(rows)

    def deliver_hit(self, emitter, code):
        """Execute real 4a40ed54(Fight, actor, actor+0x170, code) -> 4a700814."""
        hooks = self.observe_delivery()
        h = self.trace_queries()
        self.delivery_trace = []
        try:
            actor = 0x10040000 + emitter * 0x1000
            self.call(0x4a40ed54, 0x10030000, actor, actor + 0x170, code)
            self.identify_records()
        finally:
            self.uc.hook_del(h)
            for hook in hooks:
                self.uc.hook_del(hook)
        return self.snapshot_fight()
