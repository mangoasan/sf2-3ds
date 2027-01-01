"""Unchanged scene entry through target preparation/follow, stop BEFORE 4a3f0a8c.

Zero pending visibility/blood and inactive timers are explicit entry fixtures.
All view/model/vector getters and arithmetic execute; no instruction patches,
fake renderer returns, computed getter answers or notification interception.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC
from sf2_recovery import INPUT, OriginalLoader
from sf2_camera_follow_oracle import BOUNDARIES as FOLLOW_BOUNDARIES, BRANCHES

BOUNDARIES = FOLLOW_BOUNDARIES | {
    0x4a3f0938: 'scene_entry', 0x4a3f0a2c: 'camera_begin',
    0x4a48c488: 'target_history', 0x4a4ab314: 'view_getter',
    0x4a4a6f14: 'renderer_getter', 0x4a4a8c20: 'first_model',
    0x4a4a8c18: 'second_model', 0x4a4959c8: 'target_midpoint',
    0x4a49c6a4: 'model_motion', 0x4a49c3b8: 'motion_midpoint',
    0x4a21cb68: 'midpoint_math', 0x4a3f0a80: 'before_follow',
    0x4a3f0a8c: 'terminal',
}
FORBIDDEN = (0x4a4a9ba4, 0x4a4aa2e8, 0x4a202560, 0x4a4a9868,
    0x4a4aa840, 0x4a79dc2c)


class OriginalCameraCaller(OriginalLoader):
    SCENE, VIEW = 0x10020000, 0x10030000
    MODELS = (0x10040000, 0x10041000)
    TARGET, CAMERA = SCENE+0x174, SCENE+0x1b8

    def __init__(self):
        super().__init__(INPUT/'ShadowFight2.elf')
        self.counts = {n:0 for n in BOUNDARIES.values()}
        self.branches = {n:0 for n in BRANCHES.values()}
        self.recording = False
        for address in BOUNDARIES | BRANCHES | dict.fromkeys(FORBIDDEN):
            self.uc.hook_add(UC_HOOK_CODE,self.observe,begin=address,end=address)
        for motion in (self.TARGET,self.CAMERA):
            self.uc.hook_add(UC_HOOK_MEM_WRITE,self.observe_write,
                begin=motion+0xc,end=motion+0x23)

    def observe(self, uc, address, size, context):
        if address in FORBIDDEN: raise RuntimeError(f'Outside camera caller fixture: {address:#x}')
        if address in BOUNDARIES:
            name = BOUNDARIES[address]
            self.counts[name] += 1
            self.trace.append(name)
            if name == 'before_follow': self.pre_follow = self.trace[:]
            if name == 'terminal': uc.emu_stop()
        else: self.branches[BRANCHES[address]] += 1

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording: return
        index = 0 if address < self.CAMERA else 1
        offset = address-(self.TARGET if index==0 else self.CAMERA)-0xc
        if size != 4 or offset not in range(0,24,4): raise RuntimeError('Unexpected motion store')
        self.writes.append([index,offset//4,value])

    @staticmethod
    def motion(raw, offset, row):
        struct.pack_into('<6I',raw,offset+0xc,*row[:6])
        struct.pack_into('<I',raw,offset+0x34,row[6]);raw[offset+0x3b] = row[7]

    def reset(self, target, camera, models, pair, enabled):
        scene = bytearray(b'\xa5'*0x260)
        for offset,row in ((0x174,target),(0x1b8,camera)): self.motion(scene,offset,row)
        scene[0x20c] = scene[0x148] = scene[0x224] = 0
        for offset in (0x210,0x218): struct.pack_into('<I',scene,offset,0)
        struct.pack_into('<I',scene,0x14c,self.VIEW if enabled else 0xf0000000)
        scene[0x22c] = enabled
        self.uc.mem_write(self.SCENE,bytes(scene));self.initial = scene
        view = bytearray(b'\x69'*0x500)
        for offset,index in zip((0x3b0,0x3b4),pair):
            struct.pack_into('<I',view,offset,self.MODELS[index] if index>=0 else 0)
        self.uc.mem_write(self.VIEW,bytes(view));self.view_initial = view
        self.update_models(models)
        self.both = all(i>=0 for i in pair)
        self.enabled = enabled

    def update_models(self, models):
        self.model_initial = []
        for address,row in zip(self.MODELS,models):
            raw = bytearray(b'\xc3'*0x200);self.motion(raw,0x94,row)
            self.uc.mem_write(address,bytes(raw));self.model_initial.append(raw)

    def step(self):
        self.writes,self.trace,self.pre_follow,self.recording = [],[],None,True
        try:
            self.reg32_write(UC_ARM_REG_R0,self.SCENE)
            self.reg32_write(UC_ARM_REG_SP,self.STACK)
            self.reg32_write(UC_ARM_REG_LR,self.STOP)
            self.uc.emu_start(0x4a3f0938,self.STOP,count=200000)
        finally: self.recording = False
        expected_pc = 0x4a3f0a8c if self.enabled else self.STOP
        if self.reg32_read(UC_ARM_REG_PC)!=expected_pc: raise RuntimeError('Wrong terminal boundary')
        if self.enabled:
            expected = ['scene_entry','camera_begin','target_history','copy_xyz',
                'view_getter','renderer_getter','first_model','view_getter','renderer_getter','second_model']
            if self.both:
                expected += ['target_midpoint','model_motion','model_motion','motion_midpoint',
                    'position_getter','position_getter','midpoint_math','xy_value_ctor','position_setter','copy_xyz']
            expected += ['before_follow']
            if self.pre_follow != expected: raise RuntimeError(f'Caller getter order: {self.pre_follow}/{expected}')
        elif self.trace != ['scene_entry']: raise RuntimeError('Disabled scene read camera inputs')
        raw = bytearray(self.uc.mem_read(self.SCENE,len(self.initial)))
        result=[]
        for offset in (0x180,0x1c4):
            result += list(struct.unpack_from('<6I',raw,offset))
            raw[offset:offset+24] = self.initial[offset:offset+24]
        if raw!=self.initial: raise RuntimeError('Unrelated scene bytes changed')
        if self.uc.mem_read(self.VIEW,len(self.view_initial))!=self.view_initial:
            raise RuntimeError('View/renderer changed')
        for address,raw in zip(self.MODELS,self.model_initial):
            if self.uc.mem_read(address,len(raw))!=raw: raise RuntimeError('Model fields changed')
        return result
