"""Genuine kind-11 ApplyModEffect parser (4a6e70ac), 4a6fed54/4a6fecc0 lookup, 4a494d84 -> 4a40b214 -> 4a401fb8 -> 4a3f681c HUD icon pulse, and 4a700c34 case 0xb removal.

Game/libc bodies execute unchanged ARM. Hooks observe parser defaults, 4a6fed54/
4a6fecc0/4a494d84 calls and exact 4a3f6870 pulse-counter stores; none supplies answers.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R4
from sf2_attack_assets import guest_string
from sf2_modhealthchange_oracle import OriginalModHealthChange

EFFECT_BASE = 0x103c0000


class OriginalApplyModEffect(OriginalModHealthChange):
    def build_actions(self, *args, **kwargs):
        defaults = []

        def observe(uc, pc, size, context):
            p = uc.reg_read(UC_ARM_REG_R0)
            s_begin = self.read32(p + 0x44)
            s_end = self.read32(p + 0x48)
            s_cap = self.read32(p + 0x4c)
            first_byte = self.uc.mem_read(s_begin, 1)[0] if s_begin else 0xff
            defaults.append([
                self.read32(p + 0x10),
                self.uc.mem_read(p + 0x34, 1)[0],
                self.read32(p + 0x18),
                int(s_begin != 0 and s_end == s_begin and s_cap - s_begin == 8 and first_byte == 0),
                self.read32(p + 0x50),
            ])

        hook = self.uc.hook_add(UC_HOOK_CODE, observe, begin=0x4a6e70ac, end=0x4a6e70ac)
        try:
            rows = super().build_actions(*args, **kwargs)
        finally:
            self.uc.hook_del(hook)
        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 11:
                vt = self.read32(p)
                if (
                    vt != 0x4a8edc18
                    or self.read32(vt) != 0x4a6e37b0
                    or self.read32(vt + 4) != 0x4a6e3b78
                    or self.read32(vt + 8) != 0x4a6e70ac
                ):
                    raise RuntimeError(f'Kind 11 vtable/dtors/parser changed: {vt:#x}')
                if self.uc.mem_read(p + 0x34, 1)[0] != 0:
                    raise RuntimeError('Kind 11 retained byte changed')
                eff_name = guest_string(self, p + 0x44)
                if eff_name != row['name']:
                    raise RuntimeError(f'Kind 11 +0x44 Name mismatch: {eff_name!r} != {row["name"]!r}')
                row['effect_type'] = self.read32(p + 0x50)
        count = sum(row['kind'] == 11 for row in rows)
        if len(defaults) != count:
            raise RuntimeError(f'Kind 11 parser entry count mismatch: {len(defaults)} != {count}')
        if defaults != [[0, 0, 0, 1, 0]] * count:
            raise RuntimeError(f'Kind 11 pre-parser defaults changed: {defaults}')
        return rows

    def setup_effects(
        self,
        player_icons,
        enemy_icons,
        player_holder=True,
        enemy_holder=True,
        player_panel=True,
        enemy_panel=True,
    ):
        """Wire Fight+0x138 -> +0x12c -> (+0x140 player / +0x144 enemy) -> +0x174 -> +0x134..+0x138.

        Each icon entry is (record_addr, initial_pulse_count). Preserves existing
        Fight+0x138 (stage=0x10035000) and stage+0x12c (hud/timer=0x10036000).
        """
        self.uc.mem_write(EFFECT_BASE, bytes(0x20000))
        fight = 0x10030000
        stage = self.read32(fight + 0x138)
        if not stage:
            stage = 0x10035000
            self.uc.mem_write(stage, bytes(0x200))
            self.put(fight + 0x138, stage)
        hud = self.read32(stage + 0x12c)
        if not hud:
            hud = 0x10036000
            self.uc.mem_write(hud, bytes(0x200))
            self.put(stage + 0x12c, hud)

        cursor = EFFECT_BASE
        self.effect_icon_addrs = [[], []]
        self.effect_icon_by_ptr = {}

        for side, (icons, has_holder, has_panel, hud_off) in enumerate((
            (player_icons, player_holder, player_panel, 0x140),
            (enemy_icons, enemy_holder, enemy_panel, 0x144),
        )):
            if not has_holder:
                self.put(hud + hud_off, 0)
                continue
            holder = self.read32(hud + hud_off)
            if not holder or EFFECT_BASE <= holder < EFFECT_BASE + 0x20000:
                holder = cursor
                cursor += 0x200
                self.put(hud + hud_off, holder)
            if not has_panel:
                self.put(holder + 0x174, 0)
                continue
            panel = cursor
            cursor += 0x200
            self.put(holder + 0x174, panel)
            vec = cursor
            cursor += max(len(icons), 1) * 4
            cursor = (cursor + 15) & ~15
            ptrs = []
            for idx, (rec_addr, pulse) in enumerate(icons):
                ic = cursor
                cursor += 0x180
                self.put(ic + 0x128, rec_addr & 0xffffffff)
                self.put(ic + 0x160, pulse & 0xffffffff)
                ptrs.append(ic)
                self.effect_icon_addrs[side].append(ic)
                self.effect_icon_by_ptr[ic] = [side, idx]
            for idx, ic in enumerate(ptrs):
                self.put(vec + 4 * idx, ic)
            self.put(panel + 0x134, vec)
            self.put(panel + 0x138, vec + 4 * len(ptrs))
            self.put(panel + 0x13c, vec + 4 * len(ptrs))

        if cursor >= EFFECT_BASE + 0x20000:
            raise RuntimeError('Effects fixture overflow')

    def effects_snapshot(self):
        return [
            [self.read32(ic + 0x160) for ic in self.effect_icon_addrs[0]],
            [self.read32(ic + 0x160) for ic in self.effect_icon_addrs[1]],
        ]

    def trace_applymodeffect(self):
        hooks = self.trace_modhealthchange()
        self.effect_body_calls = 0
        self.effect_ns_lookups = 0
        self.effect_apply_calls = 0
        self.effect_writes = []

        def on_body(uc, pc, size, context):
            self.effect_body_calls += 1

        def on_ns(uc, pc, size, context):
            self.effect_ns_lookups += 1

        def on_apply(uc, pc, size, context):
            self.effect_apply_calls += 1

        def on_pulse_store(uc, pc, size, context):
            # 0x4a3f6870: streq r0, [r2, #0x160] executes iff r4 == 1 (Type=="Pulse")
            if uc.reg_read(UC_ARM_REG_R4) == 1:
                ic = uc.reg_read(UC_ARM_REG_R2)
                key = self.effect_icon_by_ptr.get(ic)
                if key is not None:
                    self.effect_writes.append(key + [uc.reg_read(UC_ARM_REG_R0)])

        for pc, fn in (
            (0x4a6fed54, on_body),
            (0x4a6fecc0, on_ns),
            (0x4a494d84, on_apply),
            (0x4a3f6870, on_pulse_store),
        ):
            hooks.append(self.uc.hook_add(UC_HOOK_CODE, fn, begin=pc, end=pc))
        return hooks
