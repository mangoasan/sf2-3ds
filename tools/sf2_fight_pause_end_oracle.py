"""Unchanged scene Subject delivery and full Fight pause-end ARM closure.

Current fields and stable registrations are fixtures. Only OriginalLoader's
allocator services are adapted; no notification/getter/listener is replaced.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1
from sf2_recovery import INPUT, OriginalLoader

BOUNDARIES = {
    0x4a2024c4: 'subject_ctor', 0x4a2025c4: 'attach', 0x4a202508: 'detach',
    0x4a202560: 'notify', 0x4a202330: 'member_invoke',
    0x4a407684: 'fight_pause_end', 0x4a407664: 'fight_pause_start',
    0x4a3feb98: 'hud_getter', 0x4a405f9c: 'hud_route',
    0x4a40298c: 'bar_getter', 0x4a3f9228: 'bar_pause',
}


class OriginalFightPauseEnd(OriginalLoader):
    FIGHTS = (0x10020000, 0x10030000)
    BARS = tuple(0x10070000+i*0x1000 for i in range(4))
    MEMBER = 0x10012400

    def __init__(self):
        super().__init__(INPUT/'ShadowFight2.elf')
        self.counts = {n: 0 for n in BOUNDARIES.values()}
        self.members = [[[], []], [[], []]]  # scene / start,end
        self.recording = False
        for address in BOUNDARIES:
            self.uc.hook_add(UC_HOOK_CODE, self.observe, begin=address, end=address)
        for fight in self.FIGHTS:
            self.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
                begin=fight+0x286, end=fight+0x286)
            self.call(0x4a2024c4, fight+0x3a0)
        for bar in self.BARS:
            self.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
                begin=bar+0x218, end=bar+0x218)

    def put(self, address, value):
        self.uc.mem_write(address, struct.pack('<I', value & 0xffffffff))

    def observe(self, uc, address, size, context):
        self.counts[BOUNDARIES[address]] += 1
        if not self.recording:
            return
        self.trace.append(BOUNDARIES[address])
        if address in (0x4a407684, 0x4a407664):
            pointer = self.reg32_read(UC_ARM_REG_R0)
            if pointer not in self.FIGHTS:
                raise RuntimeError(f'Wrong ARM EABI this adjustment: {pointer:#x}')
            self.entered.append(self.FIGHTS.index(pointer))
        if address == 0x4a3f9228:
            if self.reg32_read(UC_ARM_REG_R1) != self.expected_pause:
                raise RuntimeError('Wrong argument to original bar setter')

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording:
            return
        if size != 1:
            raise RuntimeError('Pause-end output must be one byte')
        for i, bar in enumerate(self.BARS):
            if address == bar+0x218:
                self.writes.append([i, 'bar_paused', value])
                return
        i = self.FIGHTS.index(address-0x286)
        self.writes.append([i, 'simulation_enabled', value])

    def registration(self, action, scene, channel, target):
        self.uc.mem_write(self.MEMBER, struct.pack('<3I', self.FIGHTS[target]+0x114,
            0x4a407684 if channel else 0x4a407664, 0xfffffdd8))
        self.call(0x4a2025c4 if action == 'attach' else 0x4a202508,
            self.FIGHTS[scene]+0x3a0, channel, self.MEMBER)
        members = self.members[scene][channel]
        if action == 'attach' and target not in members:
            members.append(target)
        elif action == 'detach' and target in members:
            members.remove(target)

    def reset(self, sides, hud_ids, fill, simulations, bars):
        self.configuration = [sides, hud_ids, fill, simulations, bars]
        self.initial, self.inputs = [], []
        for i, fight in enumerate(self.FIGHTS):
            subject = bytes(self.uc.mem_read(fight+0x3a0, 8))
            raw = bytearray(bytes([fill])*0x900)
            raw[0x3a0:0x3a8] = subject
            root, hud = 0x10040000+i*0x1000, 0x10050000+i*0x1000
            struct.pack_into('<I', raw, 0x138, root)
            raw[0x286] = simulations[i]
            self.uc.mem_write(fight, bytes(raw))
            self.initial.append(raw)
            self.uc.mem_write(root, bytes([fill])*0x140)
            self.put(root+0x12c, 0x10050000+hud_ids[i]*0x1000)
            self.inputs.append((root, bytes(self.uc.mem_read(root, 0x140))))
            self.uc.mem_write(hud, bytes([fill])*0x160)
            for side in range(2):
                holder = 0x10060000+(i*2+side)*0x1000
                index = sides[i*2+side]
                self.put(hud+0x140+side*4, holder if index >= 0 else 0)
                self.uc.mem_write(holder, bytes([fill])*0x190)
                self.put(holder+0x170, self.BARS[index] if index >= 0 else 0)
                self.inputs.append((holder, bytes(self.uc.mem_read(holder, 0x190))))
            self.inputs.append((hud, bytes(self.uc.mem_read(hud, 0x160))))
        self.initial_bars = []
        for i, bar in enumerate(self.BARS):
            raw = bytearray(bytes([fill])*0x240)
            raw[0x218] = bars[i]
            self.uc.mem_write(bar, bytes(raw))
            self.initial_bars.append(raw)

    def run(self, scene=0, channel=1, direct=None, argument=0):
        self.writes, self.entered, self.trace = [], [], []
        self.expected_pause = 1 if channel == 0 else 0
        self.recording = True
        try:
            if direct is None:
                self.call(0x4a202560, self.FIGHTS[scene]+0x3a0, channel, argument)
            else:
                self.call(0x4a407664 if channel == 0 else 0x4a407684,
                    self.FIGHTS[direct], argument)
        finally:
            self.recording = False
        simulations, bars = [], []
        for fight, initial in zip(self.FIGHTS, self.initial):
            raw = bytearray(self.uc.mem_read(fight, 0x900))
            simulations.append(raw[0x286]); raw[0x286] = initial[0x286]
            if raw != initial:
                raise RuntimeError('Unrelated Fight/scene/Subject bytes changed')
        for bar, initial in zip(self.BARS, self.initial_bars):
            raw = bytearray(self.uc.mem_read(bar, 0x240))
            bars.append(raw[0x218]); raw[0x218] = initial[0x218]
            if raw != initial:
                raise RuntimeError('Unrelated bar bytes changed')
        for address, initial in self.inputs:
            if bytes(self.uc.mem_read(address, len(initial))) != initial:
                raise RuntimeError(f'Borrowed input changed: {address:#x}')
        return simulations, bars
