#!/usr/bin/env python3
"""Recursive arrow children vs unchanged ARM RTTI, native C and ARM11."""
import argparse
import copy
import ctypes as C
import hashlib
import itertools
import json
import os
import random
import struct
import subprocess
from unicorn import UC_HOOK_MEM_WRITE,UC_HOOK_MEM_READ
from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256,temp_path
from sf2_sprite_dirty_oracle import OriginalSpriteDirty,BOUNDARIES,VTABLES
from importlib.util import spec_from_file_location,module_from_spec

# Reuse the unchanged ctypes definitions of the older visibility fixture.
spec=spec_from_file_location('visibility_check',ROOT/'tools/verify-scene-visibility.py')
vis=module_from_spec(spec);spec.loader.exec_module(vis)
U,B,VP=vis.U,vis.B,vis.VP
class Node(C.Structure):
    _fields_=[('state',vis.Sprite),('children',VP),('count',U),('has',B),('kind',B),('reserved',B*2)]
LAYOUTS={**vis.LAYOUTS,'dirty_node':20}


class Portable:
    BASE=0x10400000
    def __init__(self,hard):
        self.flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror',
            '-Wconversion','-I',str(ROOT/'engine/include')]
        self.sources=[str(ROOT/f'engine/src/{n}.c') for n in ('sprite_dirty','scene_visibility')]
        suffix='-hardfp' if hard else ''
        so=temp_path('libsf2-sprite-dirty'+suffix+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC',*self.sources,'-o',str(so)],check=True)
        self.lib=C.CDLL(str(so));self.step=self.lib.sf2_scene_visibility_children_step
        self.step.argtypes,self.step.restype=[C.POINTER(vis.Scene),C.POINTER(Node)],C.c_int
        self.direct=self.lib.sf2_sprite_dirty_recursive
        self.direct.argtypes,self.direct.restype=[C.POINTER(Node),B],C.c_int
        self.elf=ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm=Arm11Reader(self.elf);self.recording=False
        for a,z in [(0,16),(0x80,8)]+[(0x200+i*0x40,8) for i in range(16)]:
            self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,self.store,begin=self.BASE+a,end=self.BASE+a+z-1)
        for i in range(4):
            a=self.BASE+0x2014+i*0x80
            self.arm.uc.hook_add(UC_HOOK_MEM_READ,self.getter,begin=a,end=a)

    def getter(self,uc,access,address,size,value,context):
        if self.recording:self.getters.append((address-self.BASE-0x2014)//0x80)

    def store(self,uc,access,address,size,value,context):
        if not self.recording:return
        off=address-self.BASE
        if size!=1:raise RuntimeError('Unexpected portable store size')
        if off==12:self.writes.append(['pending',value]);return
        if off==0x84:self.writes.append(['view_visible',value]);return
        i=(off-0x200)//0x40;field={4:'visible',5:'recursive',6:'dirty'}.get((off-0x200)%0x40)
        if i<0 or i>=self.node_count or field is None:raise RuntimeError('Unexpected portable store')
        self.writes.append([i,field,value])

    def run(self,nodes,rows,indices,pending,view,fill,direct=None):
        self.node_count=len(nodes)
        ns=(Node*len(nodes))();lists=[]
        for i,n in enumerate(nodes):
            children=(VP*len(n['children']))(*[C.addressof(ns[c]) if c is not None else None for c in n['children']])
            lists.append(children)
            ns[i]=Node(vis.Sprite(*(n[k] for k in ('batch','visible','recursive','dirty')),fill),
                C.addressof(children) if n['container'] else None,len(n['children']),n['has'],n['kind'],(B*2)(fill,fill))
        poses=(vis.Pose*4)();moves=(vis.Move*4)();plays=(vis.Playback*4)();models=(vis.Model*4)()
        for i,(active,frame,has_move,physics,first,working) in enumerate(rows):
            poses[i]=vis.Pose(frame,active,(B*3)(fill,fill,fill));moves[i]=vis.Move(physics)
            plays[i]=vis.Playback(C.addressof(moves[i]) if has_move else None,first,working)
            models[i]=vis.Model(C.addressof(poses[i]),C.addressof(plays[i]))
        pointers=(VP*len(indices))(*[C.addressof(models[i]) for i in indices])
        vw=vis.View(C.addressof(ns[0].state),view,(B*3)(fill,fill,fill))
        sc=vis.Scene(C.addressof(pointers),len(indices),C.addressof(vw),pending,(B*3)(fill,fill,fill))
        objects=[*lists,poses,moves,plays,models,pointers,vw,sc,ns]
        before=[bytes(o) for o in objects]
        raw=bytearray(bytes([fill])*0x3000)
        struct.pack_into('<3I',raw,0,self.BASE+0x2800,len(indices),self.BASE+0x80);raw[12]=pending
        struct.pack_into('<I',raw,0x80,self.BASE+0x200);raw[0x84]=view
        for i,n in enumerate(nodes):
            off=0x200+i*0x40;lst=0x1000+i*0x80
            struct.pack_into('<I4B2I4B',raw,off,n['batch'],n['visible'],n['recursive'],n['dirty'],fill,
                self.BASE+lst if n['container'] else 0,len(n['children']),n['has'],n['kind'],fill,fill)
            for j,c in enumerate(n['children']):struct.pack_into('<I',raw,lst+j*4,self.BASE+0x200+c*0x40 if c is not None else 0)
        for i,(active,frame,has_move,physics,first,working) in enumerate(rows):
            off=0x2000+i*0x80
            struct.pack_into('<2I',raw,off,self.BASE+off+0x10,self.BASE+off+0x30)
            struct.pack_into('<IB',raw,off+0x10,frame,active)
            struct.pack_into('<3I',raw,off+0x30,self.BASE+off+0x50 if has_move else 0,first,working)
            raw[off+0x50]=physics
        for j,i in enumerate(indices):struct.pack_into('<I',raw,0x2800+j*4,self.BASE+0x2000+i*0x80)
        self.arm.uc.mem_write(self.BASE,bytes(raw));self.writes=[];self.getters=[];self.recording=True
        try:
            if direct is None:
                rc=self.step(C.byref(sc),C.byref(ns[0]))
                arc=self.arm.call(self.arm.symbols['sf2_scene_visibility_children_step'],self.BASE,self.BASE+0x200)
            else:
                rc=self.direct(C.byref(ns[0]),direct)
                arc=self.arm.call(self.arm.symbols['sf2_sprite_dirty_recursive'],self.BASE+0x200,direct)
        finally:self.recording=False
        if rc or arc:raise RuntimeError(f'Portable status {rc}/{arc}')
        result=[sc.pending,vw.visible,[[n.state.visible,n.state.recursive,n.state.dirty] for n in ns]]
        arm_result=[self.arm.uc.mem_read(self.BASE+12,1)[0],self.arm.uc.mem_read(self.BASE+0x84,1)[0],
            [[self.arm.uc.mem_read(self.BASE+0x200+i*0x40+o,1)[0] for o in (4,5,6)] for i in range(len(nodes))]]
        if result!=arm_result:raise RuntimeError('Native/ARM tree bits mismatch')
        after=bytearray(self.arm.uc.mem_read(self.BASE,len(raw)))
        for off in [12,0x84]+[0x200+i*0x40+o for i in range(len(nodes)) for o in (4,5,6)]:after[off]=raw[off]
        if after!=raw:raise RuntimeError('Portable tree input/canary changed')
        for o,initial in zip(objects,before):
            b=bytearray(bytes(o))
            offsets=([vis.View.visible.offset] if o is vw else [vis.Scene.pending.offset] if o is sc else
                [i*C.sizeof(Node)+j for i in range(len(nodes)) for j in (4,5,6)] if o is ns else [])
            for off in offsets:b[off]=initial[off]
            if b!=initial:raise RuntimeError('Native tree input/canary changed')
        return result

    def sanitizers(self,hard):
        exe=temp_path('test-sprite-dirty-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
            *self.sources,str(ROOT/'engine/tests/test_sprite_dirty.c'),'-o',str(exe)],check=True)
        subprocess.run([str(exe)],check=True)


def node(kind=2,children=(),**kw):
    n=dict(kind=kind,children=list(children),container=1,has=1,batch=1,visible=255,recursive=0,dirty=255)
    n.update(kw);return n


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--hard-float',action='store_true');args=ap.parse_args()
    original=OriginalSpriteDirty();portable=Portable(args.hard_float);digest=hashlib.sha256()
    counts=dict(scenarios=0,steps=0,direct_steps=0,visibility_steps=0,ordered_writes=0,
        model_getter_calls=0,recursive_calls=0,rtti_calls=0,rtti_matches=0,rtti_misses=0,generated_scenarios=0)
    base=[0,0,1,0,0,0]
    def scenario(nodes,direct=None,rows=None,indices=(),pending=1,view=255,fill=0xa5,repeat=1):
        nodes=copy.deepcopy(nodes);rows=rows or [base]*4
        counts['scenarios']+=1
        for _ in range(repeat):
            initial=[nodes,rows,list(indices),pending,view,fill,direct]
            original.reset_tree(nodes,rows,indices,pending,view,fill)
            expected=original.run_tree(direct);actual=portable.run(nodes,rows,indices,pending,view,fill,direct)
            if actual!=expected or portable.writes!=original.writes or portable.getters!=original.getters:
                raise RuntimeError(f'Tree mismatch {initial}: {actual}/{expected}, '
                    f'writes {portable.writes}/{original.writes}, getters {portable.getters}/{original.getters}')
            wanted=list(indices) if direct is None and pending else []
            if original.getters!=wanted:raise RuntimeError('Model scan short-circuited')
            counts['steps']+=1;counts['direct_steps']+=direct is not None;counts['visibility_steps']+=direct is None
            counts['ordered_writes']+=len(original.writes);counts['model_getter_calls']+=len(original.getters)
            counts['recursive_calls']+=len(original.recursions);counts['rtti_calls']+=len(original.casts)
            counts['rtti_matches']+=sum(c[1] is not None for c in original.casts)
            counts['rtti_misses']+=sum(c[1] is None for c in original.casts)
            digest.update(json.dumps([initial,expected,original.writes,original.getters,original.recursions,original.casts],
                separators=(',',':')).encode())
            pending,view=expected[:2]
            for n,out in zip(nodes,expected[2]):n.update(zip(('visible','recursive','dirty'),out))
    mixed=[node(children=[1,2,3,2]),node(0,[4]),node(1,[4]),node(2,[4,4]),node(1)]
    # Every raw root byte; direct descendants always receive 1, even root=0.
    for value,kind in itertools.product(range(256),(1,2)):
        nodes=copy.deepcopy(mixed);nodes[0]['kind']=kind
        scenario(nodes,direct=value,repeat=2)
    for has,batch,recursive,dirty,container in itertools.product((0,1,255),
        (0,1,0x80000000,0xffffffff),(0,1,255),(0,255),(0,1)):
        nodes=copy.deepcopy(mixed);nodes[0].update(has=has,batch=batch,recursive=recursive,dirty=dirty,container=container)
        if not container:nodes[0]['children']=[]
        scenario(nodes,repeat=2)
    # Empty/absent lists, first/interior NULL stop, and shared DAG children.
    for children in ([],[None],[None,1],[1,None,2],[1,2,None,1],[1,1,2,2]):
        scenario([node(children=children),node(1,[3]),node(0,[3]),node(2)],repeat=3)
        scenario([node(children=children),node(1,[3]),node(0,[3]),node(2)],direct=0,repeat=2)
    for length in range(1,17):
        chain=[node(2 if i%2 else 1,[i+1] if i+1<length else []) for i in range(length)]
        chain[0]['kind']=2
        scenario(chain,repeat=2);scenario(chain,direct=255)
    for pending in range(256):scenario(mixed,pending=pending,repeat=2)
    variants=[base,[0,0,0,0,0,0],[1,0xffffffff,1,0,0,0],
        [255,0x80000000,0,255,0xffffffff,0xffffffff],[0,0,1,0,0xffffffff,2],
        [0,0,1,0,0xffffffff,3],[0,0,1,255,123,0xffffffff]]
    for a,b,c in itertools.product(variants,repeat=3):scenario(mixed,rows=[a,b,c,base],indices=[0,1,2,0],repeat=2)
    rng=random.Random(0x4a103658)
    for _ in range(1024):
        size=rng.randrange(1,17);nodes=[]
        for i in range(size):
            children=[rng.choice([None,*range(i+1,size)]) for _ in range(rng.randrange(6))] if i+1<size else []
            container=rng.randrange(2)
            nodes.append(node(2 if i==0 else rng.randrange(3),children if container else [],container=container,
                has=rng.choice((0,1,255)),batch=rng.getrandbits(32),visible=rng.randrange(256),
                recursive=rng.choice((0,0,255)),dirty=rng.randrange(256)))
        rows=[rng.choice(variants) for _ in range(4)]
        scenario(nodes,direct=None if rng.randrange(2) else rng.randrange(256),rows=rows,
            indices=[rng.randrange(4) for _ in range(rng.randrange(5))],pending=rng.randrange(256),
            view=rng.randrange(256),fill=rng.randrange(256),repeat=2)
        counts['generated_scenarios']+=1
    if not all(original.counts.values()):raise RuntimeError(f'Missing ARM boundaries {original.counts}')
    portable.sanitizers(args.hard_float)
    files=['engine/include/sf2/sprite_dirty.h','engine/src/sprite_dirty.c','engine/tests/test_sprite_dirty.c',
        'tools/sf2_sprite_dirty_oracle.py','tools/verify-sprite-dirty.py','tools/sf2_scene_visibility_oracle.py',
        'tools/verify-scene-visibility.py','engine/src/scene_visibility.c','engine/include/sf2/scene_visibility.h',
        'tools/sf2_recovery.py','engine/Makefile']
    sources=['4a103658','4a10335c','4a3f0938','4a494b78','4a4a9ba4','4a791850']
    report=dict(status='pass',hard_float=args.hard_float,**counts,result_sha256=digest.hexdigest(),
        arm_boundaries_verified=len(BOUNDARIES),arm_boundary_counts=original.counts,asan_ubsan=True,
        native_and_arm_ordered_bits_exact=True,portable_arm32_layouts=LAYOUTS,
        original_entry='0x4a3f0938',original_recursive_entry='0x4a103658',
        original_terminal_boundaries=['0x4a3f099c','0x4a3f09c8'],original_vtables=list(VTABLES),
        full_4a3f0938_runtime_pass=False,real_rtti_and_virtual_methods=True,
        stable_acyclic_children_fixture=True,closed_classes=['CCNode','CCSprite','Picture'],
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={str(p.relative_to(ROOT)):sha256(p.read_bytes()) for p in [INPUT/'ShadowFight2.elf']+
            [INPUT/f'decompiled/functions/{a}-FUN_{a}.c' for a in sources]},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),scope=[
            'Separate bounded pending visibility entry including recursive arrow children before timer gate',
            'Real CCObject-to-CCSprite dynamic_cast for exact CCNode, CCSprite and Picture objects',
            'Unconditional raw root flags; child value=1, depth-first order, repeated pointers and first NULL stop',
            'Stable borrowed acyclic DAGs, original vtables; no custom subclasses, mutation or ownership transfer',
            'Prior visibility/timer fixtures and digests unchanged; no full scene, blood, camera, rendering or GUI PASS'])
    suffix='-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/f'sprite-dirty{suffix}-validation.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(f'SPRITE DIRTY PASS: {counts}, digest={report["result_sha256"]}')
if __name__=='__main__':main()
