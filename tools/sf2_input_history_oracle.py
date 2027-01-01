"""Real ModelController constructor, press/release, clocks and snapshot.

Subject runs with its genuinely constructed empty observer list. Code hooks
observe notifications, never replace them. Missing Ghidra entry points were
identified and disassembled directly in the original ELF.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from sf2_input_keys_oracle import OriginalInputKeys

BOUNDARIES = {
    0x4a48dcc0: 'controller_constructor', 0x4a48d954: 'button_storage',
    0x4a48d354: 'press', 0x4a48c9d4: 'release',
    0x4a48d124: 'tick', 0x4a48cda0: 'publish',
    0x4a48c91c: 'reset', 0x4a44c234: 'clear_keys',
    0x4a48cc28: 'collect_held', 0x4a40c818: 'copy_list',
    0x4a2024c4: 'subject_constructor', 0x4a202560: 'subject_notify',
}


class OriginalInputHistory(OriginalInputKeys):
    CONTROL = 0x10040000

    def __init__(self):
        super().__init__()
        self.history_hits = dict.fromkeys(BOUNDARIES.values(), 0)
        self.notifications = []
        for address, name in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self.observe_history, user_data=name, begin=address, end=address)

    def observe_history(self, uc, address, size, name):
        self.history_hits[name] += 1
        if name == 'subject_notify' and uc.reg_read(UC_ARM_REG_R0) == self.CONTROL:
            if uc.reg_read(UC_ARM_REG_R2) != self.CONTROL+0x24:
                raise RuntimeError('Unexpected input notification payload')
            self.notifications.append([uc.reg_read(UC_ARM_REG_R1), self.frame(0x24)])

    def initialize(self):
        self.uc.mem_write(self.CONTROL, b'\xa5'*0xbc)
        self.call(0x4a48dcc0, self.CONTROL)
        self.notifications = []

    def frame(self, offset):
        p = self.CONTROL+offset
        return self.read_info(p)+[list(struct.unpack('<6I', self.uc.mem_read(p+0x24,24))),
                                  self.uc.mem_read(p+0x40,1)[0]]

    def snapshot(self):
        first, last = self.read32(self.CONTROL+0xc), self.read32(self.CONTROL+0x10)
        buttons = [list(struct.unpack('<2I',self.uc.mem_read(p,8)))+[self.uc.mem_read(p+8,1)[0]]
                   for p in range(first,last,12)]
        first, last = self.read32(self.CONTROL+0xb0), self.read32(self.CONTROL+0xb4)
        recent = list(struct.unpack('<'+'I'*((last-first)//4),self.uc.mem_read(first,last-first))) if last!=first else []
        return dict(buttons=buttons,current=self.frame(0x24),published=self.frame(0x68),recent=recent,
                    frame_ticks=self.read32(self.CONTROL+0x20),recent_ticks=self.read32(self.CONTROL+0xac))

    def configure(self, buttons=None, clocks=(0,0), metadata=None):
        if buttons is not None:
            first = self.read32(self.CONTROL+0xc)
            self.uc.mem_write(self.CONTROL+0x10, struct.pack('<I',first+len(buttons)*12))
            for i,(physical,logical,held) in enumerate(buttons):
                self.uc.mem_write(first+i*12,struct.pack('<2I4B',physical,logical,held,0xa5,0xa5,0xa5))
        self.uc.mem_write(self.CONTROL+0x20,struct.pack('<I',clocks[0]))
        self.uc.mem_write(self.CONTROL+0xac,struct.pack('<I',clocks[1]))
        if metadata:
            for off, (words,orientation) in zip((0x24,0x68),metadata):
                self.uc.mem_write(self.CONTROL+off+0x24,struct.pack('<6I',*words))
                self.uc.mem_write(self.CONTROL+off+0x40,bytes([orientation]))

    def step(self, operation, key=0):
        self.notifications = []
        entry = dict(press=0x4a48d354,release=0x4a48c9d4,tick=0x4a48d124,
                     publish=0x4a48cda0,reset=0x4a48c91c)[operation]
        self.call(entry,self.CONTROL,key)
        return self.snapshot(), self.notifications

    def evaluate_current(self, published, direction, enabled, negate):
        self.uc.mem_write(self.CONTEXT,struct.pack('<I',self.CONTROL+(0x68 if published else 0x24)))
        self.uc.mem_write(self.CONTEXT+0x84,struct.pack('<I',direction&0xffffffff))
        self.uc.mem_write(self.CONTEXT+0xa8,bytes([enabled]))
        self.uc.mem_write(self.CONDITION+0xc,bytes([negate]))
        return self.call(0x4a45c438,self.CONDITION,self.CONTEXT)
