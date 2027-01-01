"""Unchanged Picture/CCSprite visibility and recursive dirty methods with RTTI.

Stable acyclic CCNode/CCSprite/Picture children; no patched instructions,
getters, virtual calls, dynamic_cast results or notification substitutes.
"""
import struct
from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_PC
from sf2_scene_visibility_oracle import OriginalSceneVisibility, BOUNDARIES as VISIBILITY

BOUNDARIES={**VISIBILITY,0x4a103658:'recursive_dirty',0x4a791850:'dynamic_cast',
    0x4a1036e8:'cast_return'}
VTABLES=(0x4a8a2370,0x4a8a8ab8,0x4a8b2af0)


class OriginalSpriteDirty(OriginalSceneVisibility):
    NODES=(OriginalSceneVisibility.ARROW,)+tuple(0x10200000+i*0x1000 for i in range(15))

    def __init__(self):
        super().__init__()
        self.counts.update({n:0 for a,n in BOUNDARIES.items() if a not in VISIBILITY})
        for a in BOUNDARIES:
            if a not in VISIBILITY:self.uc.hook_add(UC_HOOK_CODE,self.observe,begin=a,end=a)
        for a in self.NODES[1:]:
            self.uc.hook_add(UC_HOOK_MEM_WRITE,self.observe_write,begin=a,end=a+0x2ff)

    def observe(self,uc,address,size,context):
        if address in VISIBILITY:
            super().observe(uc,address,size,context)
            return
        self.counts[BOUNDARIES[address]]+=1
        if not self.recording:return
        self.trace.append(BOUNDARIES[address])
        ptr=self.reg32_read(UC_ARM_REG_R0)
        if address==0x4a103658:
            self.recursions.append([self.NODES.index(ptr),self.reg32_read(UC_ARM_REG_R1)&255])
        elif address==0x4a791850:
            self.cast_input=self.NODES.index(ptr)
            self.casts.append([self.cast_input])
        else:
            i=self.cast_input
            expected=self.NODES[i] if self.nodes[i]['kind'] else 0
            if ptr!=expected:raise RuntimeError(f'Real RTTI result {ptr:#x} != {expected:#x}')
            self.casts[-1].append(i if ptr else None)

    def observe_write(self,uc,access,address,size,value,context):
        if not self.recording:return
        if size!=1:raise RuntimeError('Unexpected original store size')
        if address==self.SCENE+0x20c:self.writes.append(['pending',value]);return
        if address==self.VIEW+0x208:self.writes.append(['view_visible',value]);return
        for i,a in enumerate(self.NODES[:len(self.nodes)]):
            field={0xdc:'visible',0x111:'recursive',0x110:'dirty'}.get(address-a)
            if field:self.writes.append([i,field,value]);return
        raise RuntimeError(f'Unexpected original store {address:#x}')

    def reset_tree(self,nodes,rows,indices,pending,view,fill):
        super().reset(rows,indices,pending,view,
            tuple(nodes[0][k] for k in ('batch','visible','recursive','dirty')),fill)
        self.nodes=nodes
        self.inputs=[(a,b) for a,b in self.inputs if a!=self.ARROW]
        for i,n in enumerate(nodes):
            a=self.NODES[i];raw=bytearray(bytes([fill])*0x300)
            struct.pack_into('<I',raw,0,VTABLES[n['kind']])
            struct.pack_into('<I',raw,0x10c,n['batch'])
            struct.pack_into('<I',raw,0xa4,a+0x400 if n['container'] else 0)
            for off,k in ((0xdc,'visible'),(0x111,'recursive'),(0x110,'dirty'),(0x112,'has')):
                raw[off]=n[k]
            self.uc.mem_write(a,bytes(raw));self.inputs.append((a,bytes(raw)))
            container=bytearray(bytes([fill])*0x100)
            struct.pack_into('<I',container,0x14,a+0x440)
            struct.pack_into('<3I',container,0x40,len(n['children']),len(n['children']),a+0x480)
            for j,c in enumerate(n['children']):
                struct.pack_into('<I',container,0x80+j*4,self.NODES[c] if c is not None else 0)
            self.uc.mem_write(a+0x400,bytes(container));self.inputs.append((a+0x400,bytes(container)))

    def run_tree(self,direct=None):
        self.writes=[];self.getters=[];self.trace=[];self.casts=[];self.recursions=[]
        self.recording=True
        try:
            self.call(0x4a103658,self.ARROW,direct) if direct is not None else self.call_entry()
        finally:self.recording=False
        allowed={self.SCENE:(0x20c,),self.VIEW:(0x208,)}
        allowed.update({a:(0xdc,0x111,0x110) for a in self.NODES[:len(self.nodes)]})
        for a,initial in self.inputs:
            raw=bytearray(self.uc.mem_read(a,len(initial)))
            for off in allowed.get(a,()):raw[off]=initial[off]
            if raw!=initial:raise RuntimeError(f'Original tree input/canary changed {a:#x}')
        return [self.uc.mem_read(self.SCENE+0x20c,1)[0],self.uc.mem_read(self.VIEW+0x208,1)[0],
            [[self.uc.mem_read(a+o,1)[0] for o in (0xdc,0x111,0x110)] for a in self.NODES[:len(self.nodes)]]]

    def call_entry(self):
        # Parent run's terminal hooks stop BEFORE timer gate; no return is faked.
        from unicorn.arm_const import UC_ARM_REG_SP,UC_ARM_REG_LR
        self.reg32_write(UC_ARM_REG_R0,self.SCENE)
        self.reg32_write(UC_ARM_REG_SP,self.STACK)
        self.reg32_write(UC_ARM_REG_LR,self.STOP)
        self.uc.emu_start(0x4a3f0938,self.STOP,count=2000000)
        if self.reg32_read(UC_ARM_REG_PC) not in (0x4a3f099c,0x4a3f09c8):
            raise RuntimeError('Visibility terminal boundary not reached')
