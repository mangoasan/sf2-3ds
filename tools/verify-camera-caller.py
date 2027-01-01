#!/usr/bin/env python3
"""Bounded camera target preparation + follow vs original ARM/native/ARM11."""
import argparse
import ctypes as C
import hashlib
import itertools
import json
import os
import random
import struct
import subprocess
from unicorn import UC_HOOK_MEM_WRITE
from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_camera_caller_oracle import OriginalCameraCaller, BOUNDARIES

U, B, VP = C.c_uint32, C.c_uint8, C.c_void_p


class Motion(C.Structure):
    _fields_ = [('current',U*3),('previous',U*3),('damping',U),('damped',B),('reserved',B*3)]


class Model(C.Structure):
    _fields_ = [('motion',Motion)]


class Renderer(C.Structure):
    _fields_ = [('first',VP),('second',VP)]


class View(C.Structure):
    _fields_ = [('renderer',VP)]


class Caller(C.Structure):
    _fields_ = [('target',VP),('camera',VP),('view',VP),('enabled',B),('reserved',B*3)]


assert C.sizeof(Motion)==C.sizeof(Model)==32
assert (Motion.current.offset,Motion.previous.offset,Motion.damping.offset,
    Motion.damped.offset,Motion.reserved.offset)==(0,12,24,28,29)
assert (Model.motion.offset,Renderer.first.offset,Renderer.second.offset,
    View.renderer.offset)==(0,0,C.sizeof(VP),0)
assert (Caller.target.offset,Caller.camera.offset,Caller.view.offset,
    Caller.enabled.offset,Caller.reserved.offset)==(0,C.sizeof(VP),2*C.sizeof(VP),3*C.sizeof(VP),3*C.sizeof(VP)+1)
LAYOUTS = dict(motion=32,model=32,renderer=8,view=4,caller=16)


def bits(value): return struct.unpack('<I',struct.pack('<f',value))[0]


class Portable:
    MOTIONS, RENDERER, VIEW, CALLER = 0x10400000,0x10401000,0x10401100,0x10401200

    def __init__(self, hard):
        self.flags = [os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror',
            '-Wconversion','-fno-fast-math','-ffp-contract=off','-I',str(ROOT/'engine/include')]
        self.sources = [str(ROOT/'engine/src'/f'{name}.c') for name in ('camera_caller','camera_follow')]
        so = temp_path('libsf2-camera-caller'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC',*self.sources,'-lm','-o',str(so)],check=True)
        self.lib = C.CDLL(str(so));self.call = self.lib.sf2_camera_caller_step
        self.call.argtypes,self.call.restype = [C.POINTER(Caller)],C.c_int
        self.elf = ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.elf)
        self.native = C.create_string_buffer(192)
        self.recording = False
        self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,self.observe_write,
            begin=self.MOTIONS,end=self.MOTIONS+191)

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording: return
        offset = address-self.MOTIONS
        index,slot = divmod(offset,48);slot -= 8
        if size!=4 or index not in (0,1) or slot not in range(0,24,4):
            raise RuntimeError('Portable model/input/canary store')
        self.writes.append([index,slot//4,value])

    def reset(self, target, camera, models, pair, enabled):
        raw = bytearray(b'\xa5'*192)
        for i,row in enumerate((target,camera,*models)):
            struct.pack_into('<7I4B',raw,48*i+8,*row[:7],row[7],0x5a,0xc3,0x69)
        self.initial = raw
        C.memmove(C.addressof(self.native),bytes(raw),192)
        self.arm.uc.mem_write(self.MOTIONS,bytes(raw))
        np = [C.addressof(self.native)+48*(i+2)+8 if i>=0 else 0 for i in pair]
        ap = [self.MOTIONS+48*(i+2)+8 if i>=0 else 0 for i in pair]
        self.renderer = Renderer(*np);self.view = View(C.addressof(self.renderer))
        self.context = Caller(C.addressof(self.native)+8,C.addressof(self.native)+56,
            C.addressof(self.view) if enabled else None,enabled,(B*3)(0x5a,0xc3,0x69))
        self.immutable_native = [bytes(x) for x in (self.renderer,self.view,self.context)]
        self.immutable_arm = [b'\xa5'*8+data+b'\xa5'*8 for data in (
            struct.pack('<2I',*ap),struct.pack('<I',self.RENDERER+8),
            struct.pack('<3I4B',self.MOTIONS+8,self.MOTIONS+56,self.VIEW+8 if enabled else 0,
                enabled,0x5a,0xc3,0x69))]
        for address,raw in zip((self.RENDERER,self.VIEW,self.CALLER),self.immutable_arm):
            self.arm.uc.mem_write(address,raw)

    def update_models(self, models):
        for i,row in enumerate(models):
            data = struct.pack('<7I4B',*row[:7],row[7],0x5a,0xc3,0x69)
            offset = 48*(i+2)+8
            self.initial[offset:offset+32] = data
            C.memmove(C.addressof(self.native)+offset,data,32)
            self.arm.uc.mem_write(self.MOTIONS+offset,data)

    def step(self):
        self.writes,self.recording = [],True
        try:
            rc = self.call(C.byref(self.context))
            arc = self.arm.call(self.arm.symbols['sf2_camera_caller_step'],self.CALLER+8)
        finally: self.recording = False
        if rc or arc: raise RuntimeError(f'Portable status {rc}/{arc}')
        raw = bytearray(self.arm.uc.mem_read(self.MOTIONS,192))
        if raw!=self.native.raw[:192]: raise RuntimeError('Native/ARM11 motion bits differ')
        result = []
        for offset in (8,56):
            result += list(struct.unpack_from('<6I',raw,offset))
            raw[offset:offset+24] = self.initial[offset:offset+24]
        if raw!=self.initial: raise RuntimeError('Portable model/damping/gate/canaries changed')
        if [bytes(x) for x in (self.renderer,self.view,self.context)]!=self.immutable_native:
            raise RuntimeError('Native context/input pointers changed')
        for address,raw in zip((self.RENDERER,self.VIEW,self.CALLER),self.immutable_arm):
            if self.arm.uc.mem_read(address,len(raw))!=raw: raise RuntimeError('ARM context/input pointers changed')
        return result

    def sanitizers(self, hard):
        binary = temp_path('test-camera-caller-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
            *self.sources,str(ROOT/'engine/tests/test_camera_caller.c'),'-lm','-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float',action='store_true');args = parser.parse_args()
    original,portable = OriginalCameraCaller(),Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(scenarios=0,steps=0,disabled_steps=0,midpoint_steps=0,missing_model_steps=0,
        shared_model_steps=0,ordered_writes=0,live_model_updates=0,generated_scenarios=0,
        raw_midpoint_scenarios=0,threshold_scenarios=0)

    def scenario(target, camera, models, pair=(0,1), enabled=1, steps=2, updates=None,
            raw=False,threshold=False):
        original.reset(target,camera,models,pair,enabled)
        portable.reset(target,camera,models,pair,enabled)
        counts['scenarios']+=1;counts['raw_midpoint_scenarios']+=raw
        counts['threshold_scenarios']+=threshold
        for index in range(steps):
            if updates and index:
                models = updates[index-1]
                original.update_models(models);portable.update_models(models)
                counts['live_model_updates']+=1
            expected,actual = original.step(),portable.step()
            if expected!=actual or original.writes!=portable.writes:
                raise RuntimeError(f'Caller mismatch scenario {counts["scenarios"]}, step {index}: '
                    f'target={target}, camera={camera}, models={models}, pair={pair}, enabled={enabled}, '
                    f'result={actual}/{expected}, stores={portable.writes}/{original.writes}')
            n = 15 if all(i>=0 for i in pair) else 12
            if len(original.writes)!=(n if enabled else 0): raise RuntimeError('Wrong caller store count')
            counts['steps']+=1;counts['disabled_steps']+=not enabled
            counts['midpoint_steps']+=bool(enabled and all(i>=0 for i in pair))
            counts['missing_model_steps']+=bool(enabled and any(i<0 for i in pair))
            counts['shared_model_steps']+=bool(enabled and pair[0]>=0 and pair[0]==pair[1])
            counts['ordered_writes']+=len(original.writes)
            digest.update(json.dumps([target,camera,models,pair,enabled,index,expected,original.writes],
                separators=(',',':')).encode())

    zero=[0]*8
    base=[bits(x) for x in (1.25,-2.5,3.75,-.5,1.,-2.,.15)]+[255]
    floats=[bits(x) for x in (0.,-0.,.5,1.,-1.,2.,50.,200.,1000.)]
    floats += [1,0x80000001,0x007fffff,0x00800000,0x7f7fffff,0xff7fffff,
        0x7f800000,0xff800000,0x7fc12345,0xffc54321,0x7f800001,0xff800123]
    # Each gate byte, all missing/present/shared model routes. Disabled original
    # view points to inaccessible memory; C uses NULL. Neither may read them.
    pairs=list(itertools.product((-1,0,1),repeat=2))
    for gate,pair in itertools.product(range(256),pairs):
        scenario(base,base,[base,zero],pair,gate)
    # Exhaustive raw operand pairs on every axis, including overflow and NaN
    # payload priority. Equal model identities still perform (a-a)*.5+a.
    for a,b,axis in itertools.product(floats,floats,range(3)):
        models=[base[:],base[:]];models[0][axis]=a;models[1][axis]=b
        scenario(base,base,models,raw=True)
    for value,slot,side in itertools.product(floats,range(7),(0,1)):
        target,camera=base[:],base[:]
        (target if side==0 else camera)[slot]=value
        scenario(target,camera,[base,zero],steps=3)
    for damped in range(256):
        camera=base[:];camera[7]=damped
        scenario(base,camera,[base,zero],steps=3)
    # Missing-model history must preserve raw sNaN bits; all current/previous
    # fields and damping are independent of their uncomputed initial values.
    for value,axis,pair in itertools.product(floats,range(3),((-1,0),(0,-1),(0,0),(1,1))):
        target=base[:];target[axis]=value
        models=[base[:],base[:]];models[0][axis]=value;models[1][axis]=value
        scenario(target,base,models,pair,steps=3)
    # Drive both established follow thresholds through this real caller.
    for edge,neighbour,axis,sign in itertools.product((bits(50.),bits(200.)),range(-4,5),(0,1),(0,0x80000000)):
        target=zero[:];target[axis]=(edge+neighbour)^sign^0x80000000
        scenario(target,zero,[zero,zero],steps=4,threshold=True)
    rng=random.Random(0x4a3f0a2c)
    for index in range(2048):
        def make():
            return [rng.getrandbits(32) if index%2 else bits(rng.uniform(-5000,5000))
                for _ in range(7)]+[rng.randrange(256)]
        target,camera=make(),make();models=[make(),make()]
        updates=[[make(),make()] for _ in range(3)]
        scenario(target,camera,models,pairs[index%len(pairs)],rng.randrange(256),4,updates)
        counts['generated_scenarios']+=1
    # Scene gate returns before calling follow, so follow's own disabled path
    # is unreachable in this caller (covered separately by camera-follow).
    if (not all(original.counts.values()) or original.branches['disabled']!=0 or
            not all(v for k,v in original.branches.items() if k!='disabled')):
        raise RuntimeError(f'Unexecuted ARM closure: {original.counts}/{original.branches}')
    portable.sanitizers(args.hard_float)
    files=['engine/include/sf2/camera_caller.h','engine/src/camera_caller.c',
        'engine/tests/test_camera_caller.c','engine/include/sf2/camera_follow.h','engine/src/camera_follow.c',
        'engine/Makefile','tools/sf2_camera_caller_oracle.py','tools/verify-camera-caller.py',
        'tools/sf2_camera_follow_oracle.py','tools/sf2_recovery.py']
    report=dict(status='pass',hard_float=args.hard_float,**counts,result_sha256=digest.hexdigest(),
        arm_boundaries_verified=len(BOUNDARIES),arm_boundary_counts=original.counts,
        arm_branch_counts=original.branches,native_and_arm_ordered_bits_exact=True,asan_ubsan=True,
        max_arm_ulp=0,max_host_ulp=0,portable_arm32_layouts=LAYOUTS,original_entry='0x4a3f0938',
        original_camera_begin='0x4a3f0a2c',original_terminal_boundary='0x4a3f0a8c',
        real_view_model_getters=True,live_model_motion_fields=True,target_history_xyz=True,
        nonfused_midpoint_then_complete_follow=True,pending_visibility_and_blood_zero=True,
        inactive_timer_fixture=True,full_4a3f0938_runtime_pass=False,rendering=False,
        constructors=False,camera_application=False,shake_zoom_progression=False,
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={'input/marmalade-1.9.38/ShadowFight2.elf':sha256((INPUT/'ShadowFight2.elf').read_bytes())},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),scope=[
            'Unchanged scene entry, zero pending visibility/blood and inactive pause/effect/zoom timers',
            'Terminal stop BEFORE 4a3f0a8c; target history XYZ, live view/renderer/model getters, midpoint then complete follow',
            'Borrowed distinct target/camera and stable immutable view/renderer/model fields; shared model identities supported',
            'RNE DN=0/FZ=0; raw binary32 and ordered stores, no patches, computed getter answers or fake renderer returns',
            'Camera application, shake/zoom progression, rendering, constructors and full scene update remain open',
            'No new GUI run or lab integration; real consoles, stage 2 and full game incomplete'])
    suffix='-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/f'camera-caller{suffix}-validation.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(f'CAMERA CALLER PASS ({"hardfp" if args.hard_float else "softfp"}): '
        f'{counts["scenarios"]} scenarios, {counts["steps"]} steps, {counts["ordered_writes"]} ordered stores, '
        f'{len(BOUNDARIES)} ARM boundaries, digest={report["result_sha256"]}')


if __name__=='__main__': main()
