"""Unchanged 4a3f0938 entry through pending visibility, before timer gate.

Real pose/playback getters, view setter and arrow CCSprite vtable. Sprite+112=0
is an explicit fixture. No instructions/results/getters are substituted.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_LR
from sf2_recovery import OriginalLoader, INPUT

BOUNDARIES = {
    0x4a3f0938:'scene_entry',0x4a494b78:'model_frame',
    0x4a49f934:'pose_active',0x4a49f91c:'pose_frame',
    0x4a44efd8:'playback_move',0x4a44ef64:'playback_frame',
    0x4a4a9ba4:'view_visible',0x4a027954:'node_visible',
    0x4a10335c:'sprite_visible',0x4a042b30:'sprite_dirty',
    0x4a3f099c:'pending_retained_stop',0x4a3f09c8:'pending_cleared_stop',
}


class OriginalSceneVisibility(OriginalLoader):
    SCENE,VIEW,ARROW,LIST = 0x10020000,0x10030000,0x10040000,0x10050000
    MODELS = tuple(0x10100000+i*0x1000 for i in range(4))

    def __init__(self):
        super().__init__(INPUT/'ShadowFight2.elf')
        self.counts={n:0 for n in BOUNDARIES.values()}
        self.recording=False
        for a in BOUNDARIES:
            self.uc.hook_add(UC_HOOK_CODE,self.observe,begin=a,end=a)
        for a,z in ((self.SCENE,self.SCENE+0x240), (self.VIEW,self.VIEW+0x800),
            (self.ARROW,self.ARROW+0x300)):
            self.uc.hook_add(UC_HOOK_MEM_WRITE,self.observe_write,begin=a,end=z-1)

    def observe(self,uc,address,size,context):
        self.counts[BOUNDARIES[address]]+=1
        if self.recording:
            self.trace.append(BOUNDARIES[address])
            if address==0x4a494b78:
                self.getters.append(self.MODELS.index(self.reg32_read(UC_ARM_REG_R0)))
            if address in (0x4a3f099c,0x4a3f09c8): uc.emu_stop()

    def observe_write(self,uc,access,address,size,value,context):
        if not self.recording:return
        fields={self.SCENE+0x20c:'pending',self.VIEW+0x208:'view_visible',
            self.ARROW+0xdc:'arrow_visible',self.ARROW+0x111:'recursive_dirty',
            self.ARROW+0x110:'dirty'}
        if address not in fields or size!=1:raise RuntimeError('Unexpected original write')
        self.writes.append([fields[address],value])

    def reset(self,rows,indices,pending,view,sprite,fill):
        self.inputs=[];self.initial={}
        def obj(address,size,words=(),bytes_=()):
            raw=bytearray(bytes([fill])*size)
            for off,value in words:struct.pack_into('<I',raw,off,value)
            for off,value in bytes_:raw[off]=value
            self.uc.mem_write(address,bytes(raw));self.inputs.append((address,bytes(raw)))
        for i,(active,frame,has_move,physics,first,working) in enumerate(rows):
            m=self.MODELS[i];pose=m+0x800;play=m+0x900;move=m+0xa00
            obj(m,0x700,((0x628,pose),(0x630,play)))
            obj(pose,0x40,((0x34,frame),),((0x24,active),))
            obj(play,0x90,((0x20,move if has_move else 0),(0x60,first),(0x6c,working)))
            obj(move,0xa0,bytes_=((0x99,physics),))
        # Original loop reads one spare slot beyond logical end. It is valid
        # storage, never a fifth model/getter; the sentinel is inaccessible.
        obj(self.LIST,20,tuple((i*4,self.MODELS[n]) for i,n in enumerate(indices))+
            ((len(indices)*4,0xdeadbeef),))
        obj(self.SCENE,0x240,((0x168,self.LIST),(0x16c,self.LIST+len(indices)*4),
            (0x14c,self.VIEW)),((0x20c,pending),))
        obj(self.VIEW,0x800,((0x640,self.ARROW),),((0x208,view),))
        batch,visible,recursive,dirty=sprite
        obj(self.ARROW,0x300,((0,0x4a8b2af0),(0x10c,batch)),
            ((0xdc,visible),(0x111,recursive),(0x110,dirty),(0x112,0)))

    def run(self):
        self.writes=[];self.getters=[];self.trace=[];self.recording=True
        self.reg32_write(UC_ARM_REG_R0,self.SCENE)
        self.reg32_write(UC_ARM_REG_SP,self.STACK)
        self.reg32_write(UC_ARM_REG_LR,self.STOP)
        try:self.uc.emu_start(0x4a3f0938,self.STOP,count=200000)
        finally:self.recording=False
        if self.reg32_read(UC_ARM_REG_PC) not in (0x4a3f099c,0x4a3f09c8):
            raise RuntimeError('Pending visibility terminal boundary not reached')
        allowed={self.SCENE:(0x20c,),self.VIEW:(0x208,),self.ARROW:(0xdc,0x111,0x110)}
        for a,initial in self.inputs:
            raw=bytearray(self.uc.mem_read(a,len(initial)))
            for off in allowed.get(a,()):raw[off]=initial[off]
            if raw!=initial:raise RuntimeError('Original borrowed input/canary changed')
        return [self.uc.mem_read(a,1)[0] for a in (self.SCENE+0x20c,self.VIEW+0x208,
            self.ARROW+0xdc,self.ARROW+0x111,self.ARROW+0x110)]
