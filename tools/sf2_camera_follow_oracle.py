"""Execute complete unchanged 4a3f0730 / 4a48c510 and vector/math closure.

Live embedded motion fields are fixtures; no getters, math or instructions
are patched. No rendering, scene-update producer or constructors are claimed.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from sf2_recovery import INPUT, OriginalLoader

BOUNDARIES = {
    0x4a3f0730: 'follow', 0x4a48c510: 'integrate',
    0x4a48c3c4: 'history_getter', 0x4a48c3b4: 'position_getter',
    0x4a48c478: 'position_setter', 0x4a21ca40: 'vec_ctor',
    0x4a21bd20: 'xy_ctor', 0x4a21bd3c: 'xy_value_ctor',
    0x4a21cae0: 'copy_xyz', 0x4a21cabc: 'assign_yzx',
    0x4a21cc6c: 'add', 0x4a21ccb8: 'subtract', 0x4a21cd50: 'add_inplace',
    0x4a21cdb8: 'scale', 0x4a21bffc: 'length_xy',
    0x4a21cde4: 'normalize_xyz', 0x4a79f050: 'sqrtf_nan_fallback',
}
BRANCHES = {0x4a3f074c:'disabled', 0x4a3f08e4:'limit_200',
    0x4a3f08fc:'limit_50', 0x4a48c54c:'damping'}


class OriginalCameraFollow(OriginalLoader):
    SCENE = 0x10020000
    TARGET = SCENE + 0x174
    CAMERA = SCENE + 0x1b8

    def __init__(self):
        super().__init__(INPUT/'ShadowFight2.elf')
        self.counts = {n:0 for n in BOUNDARIES.values()}
        self.branches = {n:0 for n in BRANCHES.values()}
        self.recording = False
        for address in BOUNDARIES | BRANCHES:
            self.uc.hook_add(UC_HOOK_CODE, self.observe, begin=address, end=address)
        self.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
            begin=self.CAMERA+0xc, end=self.CAMERA+0x23)

    def observe(self, uc, address, size, context):
        if address in BOUNDARIES: self.counts[BOUNDARIES[address]] += 1
        else: self.branches[BRANCHES[address]] += 1

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording: return
        offset = address-self.CAMERA-0xc
        if size != 4 or offset % 4: raise RuntimeError('Unexpected camera store')
        self.writes.append([offset//4, value])

    def reset(self, target, camera, enabled):
        raw = bytearray(b'\xa5'*0x260)
        for offset, row in ((0x174,target),(0x1b8,camera)):
            struct.pack_into('<6I',raw,offset+0xc,*row[:6])
            struct.pack_into('<I',raw,offset+0x34,row[6])
            raw[offset+0x3b] = row[7]
        raw[0x22c] = enabled
        self.uc.mem_write(self.SCENE,bytes(raw))
        self.initial = raw

    def step(self, direct=False, acceleration=0):
        self.writes, self.recording = [], True
        try:
            if direct: self.call(0x4a48c510,self.CAMERA,acceleration)
            else: self.call(0x4a3f0730,self.SCENE)
        finally:
            self.recording = False
        raw = bytearray(self.uc.mem_read(self.SCENE,len(self.initial)))
        result = list(struct.unpack_from('<6I',raw,0x1c4))
        raw[0x1c4:0x1dc] = self.initial[0x1c4:0x1dc]
        if raw != self.initial: raise RuntimeError('Unrelated scene/target/motion bytes changed')
        return result
