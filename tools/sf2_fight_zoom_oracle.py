"""Unchanged notification-17 member and complete zoom getter closure.

Live model/settings/endpoints and registrations are explicit fixtures. No
getters, math, Subject methods or listener bodies are intercepted. Only the
existing OriginalLoader allocator services are adapted. C++ constructors,
camera rendering/update and the generic C Subject registry are out of scope.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0
from sf2_recovery import INPUT, OriginalLoader
from sf2_action_assets import OriginalActions

BOUNDARIES = {
    0x4a2024c4: 'subject_ctor', 0x4a2025c4: 'attach', 0x4a202508: 'detach',
    0x4a202560: 'notify', 0x4a202330: 'member_invoke',
    0x4a40775c: 'fight_listener', 0x4a458000: 'payload_getter',
    0x4a3f06c0: 'scene_zoom', 0x4a4a9708: 'model_scale',
    0x4a6b1abc: 'settings_getter', 0x4a4a968c: 'model_ratio',
    0x4a4a6f14: 'renderer_getter', 0x4a4a8bd0: 'endpoint_distance',
    0x4a49c694: 'position_getter', 0x4a48c3b4: 'position_view',
    0x4a21bd78: 'distance_math',
    0x4a79f050: 'sqrtf_nan_fallback',
}
FIELDS = {0x3e0: 'word0', 0x3e4: 'word1', 0x3e8: 'word2',
    0x3ec: 'word3', 0x3f0: 'word4', 0x4b0: 'active', 0x4b4: 'initial_time'}


class OriginalZoomActions(OriginalActions):
    """Independent XML/parser instance: its arena resets cannot affect Subject."""
    def load(self, node):
        child = self.parse_action(node)
        self.uc.mem_write(self.OBJECT, b'\xa5' * 0x30)
        self.call(0x4a4581e4, self.OBJECT, child)
        if self.read32(self.OBJECT) != 0x4a8d0d28 or self.read32(self.OBJECT+0xc) != 11:
            raise RuntimeError('Wrong original ZoomEffect constructor')
        return list(struct.unpack('<5I', self.uc.mem_read(self.OBJECT+0x1c, 20)))


class OriginalFightZoom(OriginalLoader):
    SUBJECT = 0x10010000
    ACTION = 0x10012000
    MEMBER = 0x10012100
    FIGHTS = (0x10020000, 0x10030000)
    MODELS = (0x10040000, 0x10050000)

    def __init__(self):
        super().__init__(INPUT / 'ShadowFight2.elf')
        self.counts = {name: 0 for name in BOUNDARIES.values()}
        self.members = []
        self.recording = False
        self.entered = []
        self.writes = []
        self.trace = []
        for address in BOUNDARIES:
            self.uc.hook_add(UC_HOOK_CODE, self.observe, begin=address, end=address)
        for fight in self.FIGHTS:
            for start, end in ((0x3e0, 0x3f3), (0x4b0, 0x4b7)):
                self.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
                    begin=fight+start, end=fight+end)
        self.call(0x4a2024c4, self.SUBJECT)
        self.put(0x4a90cd40, 1)  # Already initialized global settings fixture.

    def put(self, address, value):
        self.uc.mem_write(address, struct.pack('<I', value & 0xffffffff))

    def observe(self, uc, address, size, context):
        self.counts[BOUNDARIES[address]] += 1
        if self.recording:
            self.trace.append(BOUNDARIES[address])
            if address == 0x4a40775c:
                pointer = self.reg32_read(UC_ARM_REG_R0)
                if pointer not in self.FIGHTS:
                    raise RuntimeError(f'Wrong EABI this adjustment: {pointer:#x}')
                self.entered.append(self.FIGHTS.index(pointer))

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording:
            return
        listener = next(i for i, fight in enumerate(self.FIGHTS) if fight <= address < fight+0x900)
        offset = address-self.FIGHTS[listener]
        if offset not in FIELDS or size != (1 if offset == 0x4b0 else 4):
            raise RuntimeError(f'Unexpected Fight write {address:#x}/{size}')
        self.writes.append([listener, FIELDS[offset], value])

    def registration(self, action, listener):
        self.uc.mem_write(self.MEMBER, struct.pack('<3I',
            self.FIGHTS[listener]+0x114, 0x4a40775c, 0xfffffdd8))
        self.call(0x4a2025c4 if action == 'attach' else 0x4a202508,
            self.SUBJECT, 17, self.MEMBER)
        if action == 'attach' and listener not in self.members:
            self.members.append(listener)
        elif action == 'detach' and listener in self.members:
            self.members.remove(listener)

    def reset(self, payload, models, width):
        self.put(0x4a90cd64, width)
        self.initial = []
        self.inputs = []
        self.uc.mem_write(self.ACTION, b'\xa5'*0x1c + struct.pack('<5I', *payload))
        self.inputs.append((self.ACTION, bytes(self.uc.mem_read(self.ACTION, 0x30))))
        for i, (fight, model, fields) in enumerate(zip(self.FIGHTS, self.MODELS, models)):
            locked, scale, zoom_width, info_scale, endpoints, *coords = fields
            raw = bytearray(b'\xa5'*0x900)
            struct.pack_into('<I', raw, 0x3d8, model)
            self.uc.mem_write(fight, bytes(raw))
            self.initial.append(raw)
            info, first, second = model+0x1000, model+0x2000, model+0x3000
            self.uc.mem_write(model, b'\xa5'*0x900)
            self.put(model+0x128, info)
            self.put(model+0x7a4, locked)
            self.put(model+0x7b8, scale)
            self.put(model+0x7b4, zoom_width)
            self.put(info+0x38, info_scale)
            self.put(model+0x3b0, first if endpoints & 1 else 0)
            self.put(model+0x3b4, second if endpoints & 2 else 0)
            self.uc.mem_write(first+0xa0, struct.pack('<2I', *coords[:2]))
            self.uc.mem_write(second+0xa0, struct.pack('<2I', *coords[2:]))
            for address, length in ((model, 0x900), (info+0x38, 4), (first+0xa0, 8), (second+0xa0, 8)):
                self.inputs.append((address, bytes(self.uc.mem_read(address, length))))
        self.inputs.append((0x4a90cd64, struct.pack('<I', width)))

    def run(self, direct=None, channel=17, null_payload=False):
        self.writes, self.entered, self.trace = [], [], []
        self.recording = True
        # payload_getter adds 0x1c without dereferencing the Action pointer.
        action = 0xffffffe4 if null_payload else self.ACTION
        try:
            if direct is None:
                self.call(0x4a202560, self.SUBJECT, channel, action)
            else:
                self.call(0x4a40775c, self.FIGHTS[direct], action)
        finally:
            self.recording = False
        rows = []
        for fight, initial in zip(self.FIGHTS, self.initial):
            raw = bytearray(self.uc.mem_read(fight, 0x900))
            rows.append([self.read32(fight+off) if off != 0x4b0 else raw[off] for off in FIELDS])
            for off in FIELDS:
                n = 1 if off == 0x4b0 else 4
                raw[off:off+n] = initial[off:off+n]
            if raw != initial:
                raise RuntimeError('Unrelated Fight bytes changed')
        for address, initial in self.inputs:
            if bytes(self.uc.mem_read(address, len(initial))) != initial:
                raise RuntimeError(f'Borrowed input changed at {address:#x}')
        return rows, self.writes, self.entered, self.trace
