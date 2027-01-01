"""Unchanged ShakeScreen member, nested scene Subject and real pause listener.

Only OriginalLoader allocator services are adapted. Current Fight/HUD/bar
fields and stable registrations are fixtures; no renderer/constructor claims.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from sf2_recovery import INPUT, OriginalLoader
from sf2_action_assets import OriginalActions

BOUNDARIES = {
    0x4a2024c4: 'subject_ctor', 0x4a2025c4: 'attach', 0x4a202508: 'detach',
    0x4a202560: 'notify', 0x4a202330: 'member_invoke',
    0x4a40773c: 'fight_listener', 0x4a455bcc: 'payload_getter',
    0x4a3f0660: 'scene_shake', 0x4a407664: 'fight_pause_listener',
    0x4a3feb98: 'hud_getter', 0x4a405f9c: 'hud_route',
    0x4a40298c: 'bar_getter', 0x4a3f9228: 'bar_pause',
}
PARSER_BOUNDARIES = {
    0x4a455e54: 'shake_ctor', 0x4a455d40: 'shake_parser',
    0x4a452608: 'base_ctor', 0x4a452464: 'base_parser',
    0x4a238800: 'attribute_lookup', 0x4a238160: 'integer_getter',
    0x4a2382dc: 'float_getter',
}
FIELDS = {0x3dc: 'payload', 0x49c: 'pause_active', 0x4a0: 'pause_remaining',
    0x4a4: 'effect_active', 0x4a8: 'effect_remaining', 0x4ac: 'effect_total',
    0x286: 'simulation_enabled'}


class OriginalShakeActions(OriginalActions):
    def __init__(self):
        super().__init__()
        self.counts = {n: 0 for n in PARSER_BOUNDARIES.values()}
        for address in PARSER_BOUNDARIES:
            self.uc.hook_add(UC_HOOK_CODE, self.observe, begin=address, end=address)

    def observe(self, uc, address, size, context):
        self.counts[PARSER_BOUNDARIES[address]] += 1

    def load(self, node):
        child = self.parse_action(node)
        self.uc.mem_write(self.OBJECT, b'\xa5'*0x40)
        self.call(0x4a455e54, self.OBJECT, child)
        if self.read32(self.OBJECT) != 0x4a8d0c38 or self.read32(self.OBJECT+0xc) != 9:
            raise RuntimeError('Wrong original ShakeScreen constructor')
        return list(struct.unpack('<9I', self.uc.mem_read(self.OBJECT+0x1c, 36)))


class OriginalFightShake(OriginalLoader):
    SUBJECT = 0x10010000
    ACTIONS = (0x10012000, 0x10012200)
    MEMBER = 0x10012400
    FIGHTS = (0x10020000, 0x10030000)
    BARS = tuple(0x10070000+i*0x1000 for i in range(4))

    def __init__(self):
        super().__init__(INPUT/'ShadowFight2.elf')
        self.counts = {n: 0 for n in BOUNDARIES.values()}
        self.members, self.scene_members = [], [[], []]
        self.recording = False
        for address in BOUNDARIES:
            self.uc.hook_add(UC_HOOK_CODE, self.observe, begin=address, end=address)
        for fight in self.FIGHTS:
            for start, end in ((0x286, 0x286), (0x3dc, 0x3df), (0x49c, 0x4af)):
                self.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
                    begin=fight+start, end=fight+end)
        for bar in self.BARS:
            self.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
                begin=bar+0x218, end=bar+0x218)
        self.call(0x4a2024c4, self.SUBJECT)
        for fight in self.FIGHTS:
            self.uc.mem_write(fight, b'\xa5'*0x900)
            self.call(0x4a2024c4, fight+0x3a0)

    def put(self, address, value):
        self.uc.mem_write(address, struct.pack('<I', value & 0xffffffff))

    def observe(self, uc, address, size, context):
        self.counts[BOUNDARIES[address]] += 1
        if not self.recording:
            return
        self.trace.append(BOUNDARIES[address])
        if address in (0x4a40773c, 0x4a407664):
            pointer = self.reg32_read(UC_ARM_REG_R0)
            if pointer not in self.FIGHTS:
                raise RuntimeError(f'Wrong EABI this adjustment: {pointer:#x}')
            (self.entered if address == 0x4a40773c else self.paused).append(self.FIGHTS.index(pointer))
        if address == 0x4a202560:
            subject = self.reg32_read(UC_ARM_REG_R0)
            if subject != self.SUBJECT:
                scene = self.FIGHTS.index(subject-0x3a0)
                if self.reg32_read(UC_ARM_REG_R1) != 0 or self.reg32_read(UC_ARM_REG_R2) != 0:
                    raise RuntimeError('Scene notification must carry channel 0 and NULL argument')
                self.notifications.append(scene)
                # The genuine dispatch must observe all six completed writes.
                if len(self.writes) < 6 or self.writes[-1][:2] != [scene, 'effect_total']:
                    raise RuntimeError('Scene notified before effect_total write')

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording:
            return
        for i, bar in enumerate(self.BARS):
            if address == bar+0x218:
                if size != 1:
                    raise RuntimeError('Bar pause must be a byte')
                self.writes.append([i, 'bar_paused', value])
                return
        i = next(i for i, f in enumerate(self.FIGHTS) if f <= address < f+0x900)
        off = address-self.FIGHTS[i]
        if off not in FIELDS or size != (1 if off == 0x286 else 4):
            raise RuntimeError(f'Unexpected Fight write {address:#x}/{size}')
        if off == 0x3dc:
            value = self.ACTIONS.index(value-0x1c)
        self.writes.append([i, FIELDS[off], value])

    def registration(self, action, listener, scene=None):
        subject = self.SUBJECT if scene is None else self.FIGHTS[scene]+0x3a0
        members = self.members if scene is None else self.scene_members[scene]
        self.uc.mem_write(self.MEMBER, struct.pack('<3I', self.FIGHTS[listener]+0x114,
            0x4a40773c if scene is None else 0x4a407664, 0xfffffdd8))
        self.call(0x4a2025c4 if action == 'attach' else 0x4a202508,
            subject, 15 if scene is None else 0, self.MEMBER)
        if action == 'attach' and listener not in members:
            members.append(listener)
        elif action == 'detach' and listener in members:
            members.remove(listener)

    def reset(self, words, sides):
        self.initial, self.inputs = [], []
        for action, payload in zip(self.ACTIONS, words):
            self.uc.mem_write(action, b'\xa5'*0x1c+struct.pack('<9I', *payload))
            self.inputs.append((action, bytes(self.uc.mem_read(action, 64))))
        for i, fight in enumerate(self.FIGHTS):
            subject = bytes(self.uc.mem_read(fight+0x3a0, 8))
            raw = bytearray(b'\xa5'*0x900)
            raw[0x3a0:0x3a8] = subject
            root, hud = 0x10040000+i*0x1000, 0x10050000+i*0x1000
            struct.pack_into('<I', raw, 0x138, root)
            self.uc.mem_write(fight, bytes(raw))
            self.initial.append(raw)
            self.put(root+0x12c, hud)
            for side in range(2):
                holder = 0x10060000+(i*2+side)*0x1000
                index = sides[i*2+side]
                self.put(hud+0x140+side*4, holder if index >= 0 else 0)
                self.put(holder+0x170, self.BARS[index] if index >= 0 else 0)
                self.inputs.append((holder+0x170, bytes(self.uc.mem_read(holder+0x170, 4))))
            self.inputs.extend([(root+0x12c, struct.pack('<I', hud)),
                (hud+0x140, bytes(self.uc.mem_read(hud+0x140, 8)))])
        for bar in self.BARS:
            self.uc.mem_write(bar, b'\xa5'*0x240)

    def run(self, direct=None, channel=15, null_payload=False, payload_index=0):
        self.writes, self.entered, self.paused, self.trace, self.notifications = [], [], [], [], []
        action = 0xffffffe4 if null_payload else self.ACTIONS[payload_index]
        self.recording = True
        try:
            if direct is None:
                self.call(0x4a202560, self.SUBJECT, channel, action)
            else:
                self.call(0x4a40773c, self.FIGHTS[direct], action)
        finally:
            self.recording = False
        rows = []
        for fight, initial in zip(self.FIGHTS, self.initial):
            raw = bytearray(self.uc.mem_read(fight, 0x900))
            vals = [self.read32(fight+off) if off != 0x286 else raw[off] for off in FIELDS]
            if vals[0] != 0xa5a5a5a5:
                vals[0] = self.ACTIONS.index(vals[0]-0x1c)
            rows.append(vals)
            for off in FIELDS:
                n = 1 if off == 0x286 else 4
                raw[off:off+n] = initial[off:off+n]
            if raw != initial:
                raise RuntimeError('Unrelated Fight/Subject bytes changed')
        bars = []
        for bar in self.BARS:
            raw = bytearray(self.uc.mem_read(bar, 0x240))
            bars.append(raw[0x218]); raw[0x218] = 0xa5
            if raw != b'\xa5'*0x240:
                raise RuntimeError('Unrelated bar bytes changed')
        for address, initial in self.inputs:
            if bytes(self.uc.mem_read(address, len(initial))) != initial:
                raise RuntimeError(f'Borrowed input changed at {address:#x}')
        return rows, bars
