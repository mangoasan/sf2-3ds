#!/usr/bin/env python3
"""Complete camera-follow helper and integrator vs original ARM/native/ARM11."""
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
from sf2_camera_follow_oracle import OriginalCameraFollow, BOUNDARIES

U, B, VP = C.c_uint32, C.c_uint8, C.c_void_p


class Motion(C.Structure):
    _fields_ = [('current',U*3),('previous',U*3),('damping',U),('damped',B),('reserved',B*3)]


class Follow(C.Structure):
    _fields_ = [('target',VP),('camera',VP),('enabled',B),('reserved',B*3)]


assert C.sizeof(Motion) == 32
assert (Motion.current.offset,Motion.previous.offset,Motion.damping.offset,
    Motion.damped.offset,Motion.reserved.offset) == (0,12,24,28,29)
assert (Follow.target.offset,Follow.camera.offset,Follow.enabled.offset) == (0,C.sizeof(VP),2*C.sizeof(VP))


def bits(value):
    return struct.unpack('<I',struct.pack('<f',value))[0]


class Portable:
    MOTIONS, FOLLOW = 0x10400000, 0x10401000

    def __init__(self, hard):
        self.flags = [os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror',
            '-Wconversion','-fno-fast-math','-ffp-contract=off','-I',str(ROOT/'engine/include')]
        self.source = str(ROOT/'engine/src/camera_follow.c')
        so = temp_path('libsf2-camera-follow'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC',self.source,'-lm','-o',str(so)],check=True)
        self.lib = C.CDLL(str(so))
        self.follow, self.integrate = self.lib.sf2_camera_follow_step, self.lib.sf2_camera_integrate
        self.follow.argtypes, self.follow.restype = [C.POINTER(Follow)], C.c_int
        self.integrate.argtypes, self.integrate.restype = [C.POINTER(Motion),U], C.c_int
        self.elf = ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.elf)
        self.native = C.create_string_buffer(96)
        self.recording = False
        self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,self.observe_write,
            begin=self.MOTIONS,end=self.MOTIONS+95)

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording: return
        offset = address-self.MOTIONS-56
        if size != 4 or offset not in range(0,24,4):
            raise RuntimeError('Portable motion input/canary store')
        self.writes.append([offset//4,value])

    def reset(self, target, camera, enabled):
        raw = bytearray(b'\xa5'*96)
        for i,row in enumerate((target,camera)):
            struct.pack_into('<7I4B',raw,48*i+8,*row[:7],row[7],0x5a,0xc3,0x69)
        self.initial = raw
        C.memmove(C.addressof(self.native),bytes(raw),96)
        self.arm.uc.mem_write(self.MOTIONS,bytes(raw))
        self.context = Follow(C.addressof(self.native)+8,C.addressof(self.native)+56,
            enabled,(B*3)(0x5a,0xc3,0x69))
        self.context_initial = bytes(self.context)
        self.arm_context = b'\xa5'*8+struct.pack('<2I4B',self.MOTIONS+8,self.MOTIONS+56,
            enabled,0x5a,0xc3,0x69)+b'\xa5'*8
        self.arm.uc.mem_write(self.FOLLOW,self.arm_context)

    def step(self, direct=False, acceleration=0):
        self.writes, self.recording = [], True
        try:
            if direct:
                rc = self.integrate(C.cast(C.addressof(self.native)+56,C.POINTER(Motion)),acceleration)
                arc = self.arm.call(self.arm.symbols['sf2_camera_integrate'],self.MOTIONS+56,acceleration)
            else:
                rc = self.follow(C.byref(self.context))
                arc = self.arm.call(self.arm.symbols['sf2_camera_follow_step'],self.FOLLOW+8)
        finally:
            self.recording = False
        if rc or arc: raise RuntimeError(f'Portable status {rc}/{arc}')
        raw = bytearray(self.arm.uc.mem_read(self.MOTIONS,96))
        if raw != self.native.raw[:96]: raise RuntimeError('Native/ARM11 motion bits differ')
        result = list(struct.unpack_from('<6I',raw,56))
        raw[56:80] = self.initial[56:80]
        if raw != self.initial: raise RuntimeError('Portable target/damping/gate/canaries changed')
        if bytes(self.context) != self.context_initial or bytes(self.arm.uc.mem_read(
            self.FOLLOW,len(self.arm_context))) != self.arm_context:
            raise RuntimeError('Portable context/pointers/reserved changed')
        return result

    def sanitizers(self, hard):
        binary = temp_path('test-camera-follow-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
            self.source,str(ROOT/'engine/tests/test_camera_follow.c'),'-lm','-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float',action='store_true')
    args = parser.parse_args()
    original, portable = OriginalCameraFollow(), Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(scenarios=0,steps=0,direct_steps=0,follow_steps=0,disabled_steps=0,
        ordered_writes=0,generated_scenarios=0,sequence_steps=0,threshold_scenarios=0)

    def scenario(target, camera, enabled=1, direct=False, accelerations=(0,), threshold=False):
        original.reset(target,camera,enabled); portable.reset(target,camera,enabled)
        counts['scenarios'] += 1
        counts['threshold_scenarios'] += threshold
        for acceleration in accelerations:
            expected = original.step(direct,acceleration)
            actual = portable.step(direct,acceleration)
            if actual != expected or portable.writes != original.writes:
                raise RuntimeError(f'Camera mismatch scenario {counts["scenarios"]}, step {counts["steps"]}: '
                    f'target={target}, camera={camera}, enabled={enabled}, direct={direct}, acceleration={acceleration:#x}, '
                    f'actual={actual}, expected={expected}, stores={portable.writes}/{original.writes}')
            if not direct and not enabled and original.writes:
                raise RuntimeError('Disabled follow wrote motion')
            counts['steps'] += 1
            counts['direct_steps' if direct else 'follow_steps'] += 1
            counts['disabled_steps'] += not direct and not enabled
            counts['sequence_steps'] += len(accelerations)>1
            counts['ordered_writes'] += len(original.writes)
            digest.update(json.dumps([target,camera,enabled,direct,acceleration,expected,
                original.writes],separators=(',',':')).encode())

    zero = [0]*8
    floats = [bits(x) for x in (0.,-0.,.15,-.15,.5,1.,-1.,2.,50.,200.,1000.)]
    floats += [1,0x80000001,0x007fffff,0x00800000,0x7f7fffff,0xff7fffff,
        0x7f800000,0xff800000,0x7fc12345,0xffc54321,0x7f800001,0xff800123]
    # Every raw damping byte, independent signed/NaN/Inf damping and Y input.
    for gate,damping in itertools.product(range(256),floats):
        camera = [bits(1.25),bits(-2.5),bits(3.75),bits(-.5),bits(1.),bits(-2.),damping,gate]
        scenario(zero,camera,direct=True,accelerations=(0,bits(-.75)))
    for value,slot in itertools.product(floats,range(7)):
        camera = [bits(1.25),bits(-2.5),bits(3.75),bits(-.5),bits(1.),bits(-2.),bits(.1),255]
        camera[slot] = value
        scenario(zero,camera,direct=True,accelerations=(value,0,0))
    # Raw scene low-byte gate and damping low byte, including repeated steps.
    for enabled,damped in itertools.product(range(256),(0,1,2,255)):
        camera = [bits(-10.),bits(30.),0xff800001,bits(2.),bits(-1.),0x7f800001,bits(.25),damped]
        target = [bits(100.),bits(-100.),0x7f800001,bits(90.),bits(-120.),0xff800123,0xdeadbeef,0xa5]
        scenario(target,camera,enabled,accelerations=(0,0,0))
    # Full source-coordinate/damping raw-bit coverage with live getter fields.
    for value,slot,damped in itertools.product(floats,range(13),(0,255)):
        target = [bits(1.),bits(2.),bits(3.),bits(-1.),bits(-2.),bits(-3.),0x12345678,0xa5]
        camera = [bits(4.),bits(5.),bits(6.),bits(2.),bits(3.),bits(4.),bits(.15),damped]
        (target if slot<6 else camera)[slot if slot<6 else slot-6] = value
        scenario(target,camera,accelerations=(0,0))
    # Strict length comparisons around exactly 50 and 200; diagonal norms too.
    for edge in (bits(50.),bits(200.)):
        for neighbour,axis,sign in itertools.product(range(edge-4,edge+5),(0,1),(0,0x80000000)):
            target = zero[:]; target[axis+3] = neighbour ^ sign ^ 0x80000000
            scenario(target,zero,accelerations=(0,0),threshold=True)
    for x,y in ((30.,40.),(120.,160.),(-30.,40.),(120.,-160.),(300.,400.),(0.,0.)):
        target = zero[:]; target[3:5] = [bits(-x),bits(-y)]
        scenario(target,zero,accelerations=(0,)*16,threshold=True)
    # Mixed NaN operands distinguish VFP payload priority, not just classification.
    for a,b in itertools.product((0x7fc12345,0xffc54321,0x7f800001,0xff800123),repeat=2):
        target = [a,b,a,b,a,b,0,0]
        camera = [b,a,b,a,b,a,a,255]
        scenario(target,camera,accelerations=(0,0))
    rng = random.Random(0x4a3f0730)
    for index in range(2048):
        make = lambda: [rng.getrandbits(32) if index%2 else bits(rng.uniform(-5000,5000))
            for _ in range(7)]+[rng.randrange(256)]
        target,camera = make(),make()
        direct = index%4 == 0
        scenario(target,camera,rng.randrange(256),direct,
            (rng.getrandbits(32) if direct else 0,)*4)
        counts['generated_scenarios'] += 1
    if not all(original.counts.values()) or not all(original.branches.values()):
        raise RuntimeError(f'Unexecuted ARM closure: {original.counts}, {original.branches}')
    portable.sanitizers(args.hard_float)
    files = ['engine/include/sf2/camera_follow.h','engine/src/camera_follow.c',
        'engine/tests/test_camera_follow.c','engine/Makefile','tools/sf2_camera_follow_oracle.py',
        'tools/verify-camera-follow.py','tools/sf2_recovery.py']
    report = dict(status='pass',hard_float=args.hard_float,**counts,
        arm_boundaries_verified=len(BOUNDARIES),arm_boundary_counts=original.counts,
        arm_branch_counts=original.branches,result_sha256=digest.hexdigest(),
        native_and_arm_ordered_bits_exact=True,asan_ubsan=True,max_arm_ulp=0,max_host_ulp=0,
        portable_arm32_layouts=dict(motion=32,follow=12),original_entry='0x4a3f0730',
        original_integrator_entry='0x4a48c510',full_4a3f0938_runtime_pass=False,
        complete_follow_helper=True,live_motion_fields=True,rendering=False,constructors=False,
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={'input/marmalade-1.9.38/ShadowFight2.elf':sha256((INPUT/'ShadowFight2.elf').read_bytes())},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),
        scope=['Complete unchanged camera follow helper and Verlet integrator, real vector/getter/math closure',
            'Borrowed distinct stable target/camera motion fields; no allocation or ownership transfer',
            'RNE binary32 DN=0/FZ=0, exact raw NaN/Inf/zero/subnormal and ordered object stores',
            'Target advancement, caller camera phase, blood/effect observers, zoom/shake/rendering and constructors remain open',
            'No new GUI run or GUI lab integration; real consoles, stage 2 and full game incomplete'])
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/f'camera-follow{suffix}-validation.json').write_text(
        json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(f'CAMERA FOLLOW PASS ({"hardfp" if args.hard_float else "softfp"}): '
        f'{counts["scenarios"]} scenarios, {counts["steps"]} steps, {counts["ordered_writes"]} ordered stores, '
        f'{len(BOUNDARIES)} ARM boundaries, digest={report["result_sha256"]}')


if __name__ == '__main__':
    main()
