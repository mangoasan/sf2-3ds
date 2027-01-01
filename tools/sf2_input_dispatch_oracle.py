"""Real Fight key dispatch -> ModelObject filters -> ModelController producer.

Executes 4a408088 / 4a416d8c (Fight key down/up), 4a495860 / 4a495994
(ModelObject gates with tail branches into 48d354 / 48c9d4), 4a495138
(enable + reset), real getters 4a495ab0 / 4a67ab68 / 4a6ae0f0 / 4a1c7510 and
the developer tail 4a416ba0. Each ModelController is built by the genuine
constructor 48dcc0 at ModelObject+0x4fc; its Subject keeps its real empty
observer list. Fight/ModelObject fields and the three global bytes are
explicit state fixtures written before a call, never return-value stubs.
Code hooks only observe. Missing-object paths are executed and must fault.
A player/roster entry of None is written as a genuine NULL model pointer.
"""
import struct
from unicorn import UC_HOOK_CODE, UcError
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2
from sf2_input_history_oracle import OriginalInputHistory

BOUNDARIES = {
    0x4a408088: 'fight_key_down', 0x4a416d8c: 'fight_key_up',
    0x4a495ab0: 'object_accepts_input', 0x4a67ab68: 'big_buttons_flag',
    0x4a6ae0f0: 'magic_global_flag', 0x4a416ba0: 'developer_key_tail',
    0x4a1c7510: 'developer_flag', 0x4a495860: 'object_press',
    0x4a495994: 'object_release', 0x4a495138: 'object_set_enabled',
}
PRODUCER = {0x4a48d354: 'press', 0x4a48c9d4: 'release', 0x4a48c91c: 'reset',
            0x4a48d124: 'tick', 0x4a48cda0: 'publish', 0x4a202560: 'subject_notify',
            0x4a48dcc0: 'controller_constructor', 0x4a48cc28: 'collect_held',
            0x4a40c818: 'copy_list', 0x4a44c234: 'clear_keys'}
GATES = ((0x722, 0x740), (0x723, 0x74c), (0x721, 0x734), (0x724, 0x758))  # punch kick ranged raid
BIG_BUTTONS, MAGIC_GLOBAL, DEVELOPER = 0x4a8f4072, 0x4a90ca34, 0x4a8fa441


class OriginalInputDispatch(OriginalInputHistory):
    FIGHT = 0x10050000
    OBJECTS = 0x10060000
    HOLDERS = 0x1006c000
    ROSTER = 0x1006d000
    ARGS = 0x1006e000
    STRIDE = 0x1000
    MAX_OBJECTS = 4

    def __init__(self):
        super().__init__()
        self.dispatch_hits = dict.fromkeys(BOUNDARIES.values(), 0)
        self.trace = []
        for address, name in BOUNDARIES.items():
            self.uc.hook_add(UC_HOOK_CODE, self.observe_dispatch, user_data=name, begin=address, end=address)
        for address, name in PRODUCER.items():
            self.uc.hook_add(UC_HOOK_CODE, self.observe_producer, user_data=name, begin=address, end=address)
        self.object_count = 0

    # The parent observer records only its fixed CONTROL; ours tracks every object.
    def observe_history(self, uc, address, size, name):
        self.history_hits[name] += 1

    def object_index(self, controller):
        index, rem = divmod(controller-0x4fc-self.OBJECTS, self.STRIDE)
        return index if rem == 0 and 0 <= index < self.object_count else None

    def observe_producer(self, uc, address, size, name):
        r0 = uc.reg_read(UC_ARM_REG_R0)
        if name in ('press', 'release'):
            index = self.object_index(r0)
            if index is not None: self.trace.append(['produce', name, index, uc.reg_read(UC_ARM_REG_R1)])
        elif name == 'subject_notify':
            index = self.object_index(r0)
            if index is not None:
                if uc.reg_read(UC_ARM_REG_R2) != r0+0x24: raise RuntimeError('Unexpected notification payload')
                self.trace.append(['notify', index, uc.reg_read(UC_ARM_REG_R1)])

    def observe_dispatch(self, uc, address, size, name):
        self.dispatch_hits[name] += 1
        if name in ('object_press', 'object_release'):
            obj = uc.reg_read(UC_ARM_REG_R0)
            index, rem = divmod(obj-self.OBJECTS, self.STRIDE)
            key = self.read32(uc.reg_read(UC_ARM_REG_R1))
            self.trace.append(['forward', name, index if rem == 0 else None, key])

    def address(self, index):
        return self.OBJECTS+index*self.STRIDE

    def pointer(self, index):
        return 0 if index is None else self.address(index)

    def build(self, objects, fight, globals_):
        """objects: list of dicts with filter fields; fight: dict; globals_: (big, magic, developer)."""
        self.heap = getattr(self, 'runtime_heap', self.base_heap)
        self.object_count = len(objects)
        for i, o in enumerate(objects):
            base = self.address(i)
            self.uc.mem_write(base, b'\xa5'*0x800)
            self.call(0x4a48dcc0, base+0x4fc)
            self.configure_object(i, o)
        self.configure_fight(fight)
        self.uc.mem_write(BIG_BUTTONS, bytes([globals_[0]]))
        self.uc.mem_write(MAGIC_GLOBAL, bytes([globals_[1]]))
        self.uc.mem_write(DEVELOPER, bytes([globals_[2]]))
        self.trace = []

    def configure_object(self, i, o):
        base, holder = self.address(i), self.HOLDERS+i*0x100
        self.uc.mem_write(holder, b'\x5a'*0x100)
        self.uc.mem_write(holder+0x8f, bytes([o['accepts']]))
        self.uc.mem_write(base+0x1f4, struct.pack('<I', holder))
        self.uc.mem_write(base+0x20c, bytes([o['enabled']]))
        self.uc.mem_write(base+0x25c, struct.pack('<i', o['pending']))
        self.uc.mem_write(base+0x664, struct.pack('<I', o['opaque_664']))
        self.uc.mem_write(base+0x6f0, struct.pack('<I', o['magic_word']))
        for (flag, pair), enabled, words in zip(GATES, o['gate_flag'], o['gate_pair']):
            self.uc.mem_write(base+flag, bytes([enabled]))
            self.uc.mem_write(base+pair, struct.pack('<2I', *words))

    def configure_fight(self, f):
        self.uc.mem_write(self.FIGHT, b'\xa5'*0x900)
        self.uc.mem_write(self.FIGHT+0x838, bytes([f['active']]))
        self.uc.mem_write(self.FIGHT+0x80e, bytes([f['swap_keys']]))
        self.uc.mem_write(self.FIGHT+0x134, struct.pack('<i', f['mode']))
        self.uc.mem_write(self.FIGHT+0x6f8, struct.pack('<2I', *(self.pointer(p) for p in f['player'])))
        roster = [self.pointer(r) for r in f['roster'][:f['roster_count']]]
        if roster: self.uc.mem_write(self.ROSTER, struct.pack('<'+'I'*len(roster), *roster))
        self.uc.mem_write(self.FIGHT+0x234, struct.pack('<2I', self.ROSTER, self.ROSTER+4*len(roster)))

    def object_state(self, i):
        base = self.address(i)
        saved, self.CONTROL = self.CONTROL, base+0x4fc
        try: controller = self.snapshot()
        finally: self.CONTROL = saved
        return dict(controller=controller, enabled=self.uc.mem_read(base+0x20c, 1)[0],
                    pending=struct.unpack('<i', self.uc.mem_read(base+0x25c, 4))[0],
                    opaque_664=self.read32(base+0x664))

    def state(self):
        return [self.object_state(i) for i in range(self.object_count)]

    def run(self, entry, *args):
        self.trace = []
        try:
            self.call(entry, *args)
        except UcError as error:
            return 'fault', str(error)
        return 'ok', self.trace

    def fight(self, operation, key, index):
        self.uc.mem_write(self.ARGS, struct.pack('<iI', key, index & 0xffffffff))
        entry = 0x4a408088 if operation == 'press' else 0x4a416d8c
        return self.run(entry, self.FIGHT, self.ARGS)

    def object_call(self, operation, i, key):
        self.uc.mem_write(self.ARGS, struct.pack('<I', key & 0xffffffff))
        entry = 0x4a495860 if operation == 'press' else 0x4a495994
        return self.run(entry, self.address(i), self.ARGS)

    def set_enabled(self, i, value):
        return self.run(0x4a495138, self.address(i), value & 0xffffffff)

    def controller_call(self, operation, i):
        entry = 0x4a48d124 if operation == 'tick' else 0x4a48cda0
        return self.run(entry, self.address(i)+0x4fc)

    def evaluate(self, i, published, direction, enabled, negate):
        saved, self.CONTROL = self.CONTROL, self.address(i)+0x4fc
        try: return self.evaluate_current(published, direction, enabled, negate)
        finally: self.CONTROL = saved
