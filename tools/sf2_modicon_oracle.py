"""Genuine kind-1 ModIcon parser (4a6e74a4), 4a6fd790 (PerkStart 4a6fd408 + path/stack/show/ver + 4a494d50 -> 4a40b1b4 -> 4a401fa8/4a401fc8), explicit Cocos2d add boundary (4a3f7a20) and real 4a3f6888 removal.

Game/libc bodies execute unchanged ARM through 4a3f8048 (add) and all the way
through 4a3f6888 (remove). Only the Cocos2d PNG/font widget constructor 4a3f7a20
is intercepted as an explicit graphical handoff boundary.
"""
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
)
from sf2_attack_assets import guest_string
from sf2_applymodeffect_oracle import OriginalApplyModEffect, EFFECT_BASE


class OriginalModIcon(OriginalApplyModEffect):
    def build_actions(self, *args, **kwargs):
        defaults = []
        bool_calls = []
        int_calls = []

        def observe(uc, pc, size, context):
            if pc == 0x4a6e74a4:
                p = uc.reg_read(UC_ARM_REG_R0)
                img_b, img_e, img_c = self.read32(p + 0x44), self.read32(p + 0x48), self.read32(p + 0x4c)
                stk_b, stk_e, stk_c = self.read32(p + 0x50), self.read32(p + 0x54), self.read32(p + 0x58)
                img_ok = int(img_b != 0 and img_e == img_b and img_c - img_b == 8 and self.uc.mem_read(img_b, 1)[0] == 0)
                stk_ok = int(stk_b != 0 and stk_e == stk_b and stk_c - stk_b == 8 and self.uc.mem_read(stk_b, 1)[0] == 0)
                defaults.append([
                    self.read32(p + 0x10),
                    self.uc.mem_read(p + 0x34, 1)[0],
                    self.read32(p + 0x18),
                    img_ok,
                    stk_ok,
                    self.uc.mem_read(p + 0x5c, 1)[0],
                    self.read32(p + 0x60),
                ])
            elif pc == 0x4a23831c and 0x4a6e74a4 <= uc.reg_read(UC_ARM_REG_LR) < 0x4a6e7608:
                bool_calls.append(uc.reg_read(UC_ARM_REG_R1))
            elif pc == 0x4a238160 and 0x4a6e74a4 <= uc.reg_read(UC_ARM_REG_LR) < 0x4a6e7608:
                int_calls.append(uc.reg_read(UC_ARM_REG_R1))

        hooks = [
            self.uc.hook_add(UC_HOOK_CODE, observe, begin=pc, end=pc)
            for pc in (0x4a6e74a4, 0x4a23831c, 0x4a238160)
        ]
        try:
            rows = super().build_actions(*args, **kwargs)
        finally:
            for h in hooks:
                self.uc.hook_del(h)

        for row, p in zip(rows, self.actions[-len(rows):] if rows else []):
            if row['kind'] == 1:
                vt = self.read32(p)
                if (
                    vt != 0x4a8edcd8
                    or self.read32(vt) != 0x4a6e3cb8
                    or self.read32(vt + 4) != 0x4a6e3eb8
                    or self.read32(vt + 8) != 0x4a6e74a4
                ):
                    raise RuntimeError(f'Kind 1 vtable/dtors/parser changed: {vt:#x}')
                if self.uc.mem_read(p + 0x34, 1)[0] != 1:
                    raise RuntimeError('Kind 1 retained byte changed')
                row.update(
                    icon_image=guest_string(self, p + 0x44),
                    icon_stack=guest_string(self, p + 0x50),
                    icon_show_expiration=self.uc.mem_read(p + 0x5c, 1)[0],
                    icon_expiration_ver=self.read32(p + 0x60),
                )
        count = sum(row['kind'] == 1 for row in rows)
        if len(defaults) != count:
            raise RuntimeError(f'Kind 1 parser entry count mismatch: {len(defaults)} != {count}')
        if defaults != [[0, 1, 0, 1, 1, 0, 0]] * count:
            raise RuntimeError(f'Kind 1 pre-parser defaults changed: {defaults}')
        if bool_calls != [0] * count or int_calls != [0] * count:
            raise RuntimeError(f'Kind 1 getter calls changed: bool={bool_calls} int={int_calls}')
        self.modicon_bool_getters = len(bool_calls)
        self.modicon_int_getters = len(int_calls)
        return rows

    def set_perk_icon_paths(self, icon_dir, default_icon):
        """Populate real parent Perk +0x3c (icon_dir) and +0x48 (default_icon) std::strings."""
        parents = list(dict.fromkeys(getattr(self, 'parents', [0x10070000])))
        for parent in parents:
            self.string(parent + 0x3c, icon_dir)
            self.string(parent + 0x48, default_icon)

    def setup_icon_panels(
        self,
        player_icons,
        enemy_icons,
        player_holder=True,
        enemy_holder=True,
        player_panel=True,
        enemy_panel=True,
    ):
        """Wire Fight+0x138->+0x12c->(+0x140/+0x144)->+0x174->+0x134..+0x138 with full icon state.

        Each icon entry is (record_addr, pulse_count, active_byte, fading_byte).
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
        self.icon_panel_side = {}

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
            self.icon_panel_side[panel] = side
            vec = cursor
            cursor += max(len(icons), 1) * 4
            cursor = (cursor + 15) & ~15
            ptrs = []
            for idx, (rec_addr, pulse, active, fading) in enumerate(icons):
                ic = cursor
                cursor += 0x180
                self.put(ic + 0x128, rec_addr & 0xffffffff)
                self.uc.mem_write(ic + 0x140, bytes([active & 255, fading & 255]))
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
            raise RuntimeError('ModIcon panel fixture overflow')

    def icon_state_snapshot(self):
        out = [[], []]
        for side in (0, 1):
            for ic in self.effect_icon_addrs[side]:
                b = self.uc.mem_read(ic + 0x140, 2)
                out[side].append([self.read32(ic + 0x160), b[0], b[1]])
        return out

    def trace_modicon(self):
        hooks = self.trace_applymodeffect()
        self.modicon_apply_calls = 0
        self.modicon_remove_calls = 0
        self.modicon_hud_calls = 0
        self.modicon_adds = []
        self.modicon_remove_writes = []

        def on_body(uc, pc, size, context):
            if uc.reg_read(UC_ARM_REG_R2) == 0:
                self.modicon_apply_calls += 1
            else:
                self.modicon_remove_calls += 1

        def on_hud(uc, pc, size, context):
            self.modicon_hud_calls += 1

        def on_add_boundary(uc, pc, size, context):
            # Explicit documented Cocos2d graphics boundary 0x4a3f7a20 (PerkIcon::PerkIcon
            # PNG texture load + PerkIconStack CCLabelTTF font creation).
            panel = uc.reg_read(UC_ARM_REG_R0)
            rec = uc.reg_read(UC_ARM_REG_R1)
            side = self.icon_panel_side[panel]
            self.modicon_adds.append([
                side,
                rec,
                guest_string(self, rec + 0x18),
                guest_string(self, rec + 0x24),
                self.uc.mem_read(rec + 0x30, 1)[0],
                self.read32(rec + 0x34),
            ])
            uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

        def on_rm_active(uc, pc, size, context):
            ic = uc.reg_read(UC_ARM_REG_R2)
            key = self.effect_icon_by_ptr.get(ic)
            if key is not None:
                self.modicon_remove_writes.append(key + ['active', uc.reg_read(UC_ARM_REG_R1) & 255])

        def on_rm_fading(uc, pc, size, context):
            ic = uc.reg_read(UC_ARM_REG_R2)
            key = self.effect_icon_by_ptr.get(ic)
            if key is not None:
                self.modicon_remove_writes.append(key + ['fading', uc.reg_read(UC_ARM_REG_R3) & 255])

        for pc, fn in (
            (0x4a6fd790, on_body),
            (0x4a494d50, on_hud),
            (0x4a3f7a20, on_add_boundary),
            (0x4a3f68d4, on_rm_active),
            (0x4a3f68d8, on_rm_fading),
        ):
            hooks.append(self.uc.hook_add(UC_HOOK_CODE, fn, begin=pc, end=pc))
        return hooks
