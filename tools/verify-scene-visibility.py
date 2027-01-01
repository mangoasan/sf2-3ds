#!/usr/bin/env python3
"""Pending scene visibility vs genuine ARM, native C and ARM11, both ABIs."""
import argparse
import ctypes as C
import hashlib
import itertools
import json
import os
import random
import struct
import subprocess
from unicorn import UC_HOOK_MEM_WRITE, UC_HOOK_MEM_READ
from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256,temp_path
from sf2_scene_visibility_oracle import OriginalSceneVisibility,BOUNDARIES

U,B,VP=C.c_uint32,C.c_uint8,C.c_void_p
class Pose(C.Structure):_fields_=[('frame',U),('active',B),('reserved',B*3)]
class Move(C.Structure):_fields_=[('physics',B)]
class Playback(C.Structure):_fields_=[('move',VP),('first',U),('working',U)]
class Model(C.Structure):_fields_=[('pose',VP),('playback',VP)]
class Sprite(C.Structure):_fields_=[('batch',U),('visible',B),('recursive',B),('dirty',B),('reserved',B)]
class View(C.Structure):_fields_=[('arrow',VP),('visible',B),('reserved',B*3)]
class Scene(C.Structure):_fields_=[('models',VP),('count',U),('view',VP),('pending',B),('reserved',B*3)]
LAYOUTS=dict(pose=8,move=1,playback=12,model=8,sprite=8,view=8,scene=16)


class Portable:
    BASE=0x10400000
    def __init__(self,hard):
        self.flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror',
            '-Wconversion','-I',str(ROOT/'engine/include')]
        self.source=str(ROOT/'engine/src/scene_visibility.c')
        suffix='-hardfp' if hard else ''
        so=temp_path('libsf2-scene-visibility'+suffix+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC',self.source,'-o',str(so)],check=True)
        self.lib=C.CDLL(str(so));self.step=self.lib.sf2_scene_visibility_step
        self.step.argtypes,self.step.restype=[C.POINTER(Scene)],C.c_int
        self.frame=self.lib.sf2_scene_visibility_frame
        self.frame.argtypes,self.frame.restype=[C.POINTER(Model),C.POINTER(U)],C.c_int
        self.elf=ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm=Arm11Reader(self.elf);self.recording=False
        self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,self.observe_write,begin=self.BASE,end=self.BASE+0xfff)
        # Observe the live pose gate load even when GCC inlines the getter.
        for i in range(4):
            a=self.BASE+0x114+i*0x80
            self.arm.uc.hook_add(UC_HOOK_MEM_READ,self.observe_frame,begin=a,end=a)

    def observe_frame(self,uc,access,address,size,value,context):
        if self.recording:self.getters.append((address-self.BASE-0x114)//0x80)

    def observe_write(self,uc,access,address,size,value,context):
        if not self.recording:return
        off=address-self.BASE
        if off==0x880 and size==4:return # explicit frame getter output
        fields={12:'pending',0x804:'view_visible',0x844:'arrow_visible',0x845:'recursive_dirty',0x846:'dirty'}
        if off not in fields or size!=1:raise RuntimeError(f'Unexpected portable store {off:#x}/{size}')
        self.writes.append([fields[off],value])

    def run(self,rows,indices,pending,view,sprite,fill,direct=False):
        poses=(Pose*4)();moves=(Move*4)();plays=(Playback*4)();models=(Model*4)()
        for i,(active,frame,has_move,physics,first,working) in enumerate(rows):
            poses[i]=Pose(frame,active,(B*3)(fill,fill,fill));moves[i]=Move(physics)
            plays[i]=Playback(C.addressof(moves[i]) if has_move else None,first,working)
            models[i]=Model(C.addressof(poses[i]),C.addressof(plays[i]))
        pointers=(VP*len(indices))(*[C.addressof(models[i]) for i in indices])
        sp=Sprite(*sprite,fill);vw=View(C.addressof(sp),view,(B*3)(fill,fill,fill))
        sc=Scene(C.addressof(pointers),len(indices),C.addressof(vw),pending,(B*3)(fill,fill,fill))
        objects=[poses,moves,plays,models,pointers,sp,vw,sc]
        before=[bytes(o) for o in objects]
        raw=bytearray(bytes([fill])*0x1000)
        struct.pack_into('<3I',raw,0,self.BASE+0x700,len(indices),self.BASE+0x800);raw[12]=pending
        struct.pack_into('<I',raw,0x800,self.BASE+0x840);raw[0x804]=view
        struct.pack_into('<I4B',raw,0x840,*sprite,fill)
        for i,(active,frame,has_move,physics,first,working) in enumerate(rows):
            off=0x100+i*0x80
            struct.pack_into('<2I',raw,off,self.BASE+off+0x10,self.BASE+off+0x30)
            struct.pack_into('<IB',raw,off+0x10,frame,active)
            struct.pack_into('<3I',raw,off+0x30,self.BASE+off+0x50 if has_move else 0,first,working)
            raw[off+0x50]=physics
        for j,i in enumerate(indices):struct.pack_into('<I',raw,0x700+j*4,self.BASE+0x100+i*0x80)
        self.arm.uc.mem_write(self.BASE,bytes(raw));self.writes=[];self.getters=[];self.recording=True
        try:
            if direct:
                out=U(0xa5a5a5a5)
                rc=self.frame(C.byref(models[0]),C.byref(out))
                arc=self.arm.call(self.arm.symbols['sf2_scene_visibility_frame'],self.BASE+0x100,self.BASE+0x880)
                result=out.value
                if result!=self.arm.read32(self.BASE+0x880):raise RuntimeError('Frame native/ARM mismatch')
            else:
                rc=self.step(C.byref(sc));arc=self.arm.call(self.arm.symbols['sf2_scene_visibility_step'],self.BASE)
                result=[sc.pending,vw.visible,sp.visible,sp.recursive,sp.dirty]
                if result!=[self.arm.uc.mem_read(self.BASE+o,1)[0] for o in (12,0x804,0x844,0x845,0x846)]:
                    raise RuntimeError('Visibility native/ARM mismatch')
        finally:self.recording=False
        if rc or arc:raise RuntimeError(f'Portable status {rc}/{arc}')
        after=bytearray(self.arm.uc.mem_read(self.BASE,len(raw)))
        for off in (() if direct else (12,0x804,0x844,0x845,0x846)):after[off]=raw[off]
        after[0x880:0x884]=raw[0x880:0x884]
        if after!=raw:raise RuntimeError('Portable input/canary changed')
        for o,initial in zip(objects,before):
            b=bytearray(bytes(o))
            offsets=([Sprite.visible.offset,Sprite.recursive.offset,Sprite.dirty.offset] if o is sp else
                [View.visible.offset] if o is vw else [Scene.pending.offset] if o is sc else [])
            for off in ([] if direct else offsets):b[off]=initial[off]
            if b!=initial:raise RuntimeError('Native borrowed input/reserved changed')
        if direct and (self.writes or self.getters!=[0]):raise RuntimeError('Direct getter side effect/order')
        return result

    def sanitizers(self,hard):
        exe=temp_path('test-scene-visibility-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
            self.source,str(ROOT/'engine/tests/test_scene_visibility.c'),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--hard-float',action='store_true');args=ap.parse_args()
    original=OriginalSceneVisibility();portable=Portable(args.hard_float);digest=hashlib.sha256()
    counts=dict(scenarios=0,steps=0,frame_cases=0,model_getter_calls=0,ordered_writes=0,
        pending_zero_steps=0,ready_steps=0,blocked_steps=0,generated_scenarios=0)
    base=[0,0,1,0,0,0]
    def scenario(rows,indices,pending=1,view=255,sprite=(1,255,0,255),fill=0xa5,repeat=1):
        initial=[rows,indices,pending,view,sprite,fill,repeat]
        counts['scenarios']+=1
        for _ in range(repeat):
            original.reset(rows,indices,pending,view,sprite,fill)
            expected=original.run();actual=portable.run(rows,indices,pending,view,sprite,fill)
            if actual!=expected or portable.writes!=original.writes or portable.getters!=original.getters:
                raise RuntimeError(f'Visibility mismatch {initial}: {actual}/{expected}, '
                    f'{portable.writes}/{original.writes}, getters={portable.getters}/{original.getters}')
            if original.getters!=(list(indices) if pending else []):raise RuntimeError('Not a complete ordered scan')
            counts['steps']+=1;counts['model_getter_calls']+=len(original.getters)
            counts['ordered_writes']+=len(original.writes)
            counts['pending_zero_steps']+=pending==0
            counts['ready_steps']+=pending!=0 and expected[0]==0
            counts['blocked_steps']+=pending!=0 and expected[0]!=0
            digest.update(json.dumps([initial,expected,original.writes,original.getters],separators=(',',':')).encode())
            pending,view=expected[:2];sprite=(sprite[0],*expected[2:])
    values=(0,1,2,3,0x7fffffff,0x80000000,0xfffffffe,0xffffffff)
    for active,frame,has_move,physics,first,working in itertools.product((0,1,255),
        (0,0xffffffff),(0,1),(0,1,255),values,values):
        row=[active,frame,has_move,physics,first,working]
        original.reset([row,base,base,base],[],1,0,(0,0,0,0),0xa5)
        expected=original.call(0x4a494b78,original.MODELS[0])
        actual=portable.run([row,base,base,base],[],1,0,(0,0,0,0),0xa5,direct=True)
        if actual!=expected:raise RuntimeError(f'Frame getter mismatch {row}: {actual}/{expected}')
        digest.update(struct.pack('<7I',*row,expected));counts['frame_cases']+=1
    variants=[base,[0,0,0,0,0,0],[1,0xffffffff,1,0,0,0],
        [255,0x80000000,0,255,0xffffffff,0xffffffff],[0,0,1,0,0xffffffff,2],
        [0,0,1,0,0xffffffff,3],[0,0,1,255,123,0xffffffff]]
    for a,b,c in itertools.product(variants,repeat=3):
        scenario([a,b,c,base],[0,1,2],repeat=2)
    for pending in range(256):
        scenario([base]*4,[3,1,3,0],pending=pending,repeat=2)
    for batch,recursive,dirty,visible in itertools.product((0,1,0x80000000,0xffffffff),(0,1,255),(0,255),(0,255)):
        scenario([base]*4,[],sprite=(batch,visible,recursive,dirty),repeat=2)
    # Blockers do not short-circuit; duplicate models retain duplicate getter calls.
    for indices in ([],[0],[1,0],[0,0,1],[3,2,1,0]):scenario([base,variants[1],base,base],indices,repeat=3)
    rng=random.Random(0x4a3f0954)
    for _ in range(1024):
        rows=[[rng.randrange(256),rng.getrandbits(32),rng.randrange(2),rng.randrange(256),
            rng.getrandbits(32),rng.getrandbits(32)] for _ in range(4)]
        scenario(rows,[rng.randrange(4) for _ in range(rng.randrange(5))],pending=rng.randrange(256),
            view=rng.randrange(256),sprite=(rng.getrandbits(32),rng.randrange(256),rng.choice((0,255)),rng.randrange(256)),
            fill=rng.randrange(256),repeat=2)
        counts['generated_scenarios']+=1
    if not all(original.counts.values()):raise RuntimeError(f'Missing ARM boundaries {original.counts}')
    portable.sanitizers(args.hard_float)
    files=['engine/include/sf2/scene_visibility.h','engine/src/scene_visibility.c',
        'engine/tests/test_scene_visibility.c','tools/sf2_scene_visibility_oracle.py',
        'tools/verify-scene-visibility.py','tools/sf2_recovery.py','engine/Makefile']
    sources=['4a3f0938','4a494b78','4a49f934','4a49f91c','4a44efd8','4a44ef64',
        '4a4a9ba4','4a4ac208','4a10335c']
    report=dict(status='pass',hard_float=args.hard_float,**counts,result_sha256=digest.hexdigest(),
        arm_boundaries_verified=len(BOUNDARIES),arm_boundary_counts=original.counts,asan_ubsan=True,
        native_and_arm_ordered_bits_exact=True,portable_arm32_layouts=LAYOUTS,
        original_entry='0x4a3f0938',original_terminal_boundaries=['0x4a3f099c','0x4a3f09c8'],
        full_4a3f0938_runtime_pass=False,arrow_recursive_children_zero=True,
        real_model_getters_and_ccsprite_vtable=True,
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={str(p.relative_to(ROOT)):sha256(p.read_bytes()) for p in [INPUT/'ShadowFight2.elf']+
            [INPUT/f'decompiled/functions/{a}-FUN_{a}.c' for a in sources]},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),scope=[
            'Unchanged entry through pending visibility, terminal stop before timer gate on both paths',
            'All current model pose/playback/Move getters execute, including uint32 wrapping source frame',
            'Real view and CCSprite arrow setVisible, batch dirty updates; arrow+0x112=0 fixture',
            'Stable borrowed model list with original readable one-past spare slot; no constructors or ownership transfer',
            'No full scene update, timers, blood, nonempty effect-end observers, rendering, GUI or hardware PASS'])
    suffix='-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/f'scene-visibility{suffix}-validation.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(f'SCENE VISIBILITY PASS: {counts}, digest={report["result_sha256"]}')
if __name__=='__main__':main()
