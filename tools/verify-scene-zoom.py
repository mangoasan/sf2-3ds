#!/usr/bin/env python3
"""Standalone original ARM zoom tail vs native C and both ARM11 ABIs."""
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
from sf2_scene_zoom_oracle import OriginalSceneZoom, BOUNDARIES, ENTRY, TERMINALS

U,B,VP = C.c_uint32,C.c_uint8,C.c_void_p


class State(C.Structure):
    _fields_ = [('model',VP),('words',U*5),('active',B),('reserved',B*3),('initial_time',U)]


assert (State.model.offset,State.words.offset,State.active.offset,
    State.reserved.offset,State.initial_time.offset)==(0,C.sizeof(VP),
        C.sizeof(VP)+20,C.sizeof(VP)+21,C.sizeof(VP)+24)


def bits(x): return struct.unpack('<I',struct.pack('<f',x))[0]


class Portable:
    ADDRESS = 0x10400000

    def __init__(self, hard):
        self.flags = [os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror',
            '-Wconversion','-fno-fast-math','-ffp-contract=off','-I',str(ROOT/'engine/include')]
        self.source = str(ROOT/'engine/src/scene_zoom.c')
        so = temp_path('libsf2-scene-zoom'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC',self.source,'-o',str(so)],check=True)
        self.lib = C.CDLL(str(so));self.call = self.lib.sf2_scene_zoom_progress
        self.call.argtypes,self.call.restype = [C.POINTER(State)],C.c_int
        self.elf = ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.elf)
        self.native = C.create_string_buffer(C.sizeof(State)+16)
        self.state = State.from_buffer(self.native,8)
        self.recording = False
        self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,self.observe_write,
            begin=self.ADDRESS,end=self.ADDRESS+47)

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording: return
        offset = address-self.ADDRESS-12
        if size!=4 or offset not in (4,12): raise RuntimeError('Unexpected ARM11 state/canary store')
        self.writes.append([offset//4,value])

    def reset(self, words, active):
        C.memset(C.addressof(self.native),0xa5,C.sizeof(self.native))
        self.state.model = 0xf0000000
        self.state.words[:] = words
        self.state.active = active
        self.state.reserved[:] = (0x5a,0xc3,0x69)
        self.state.initial_time = 0x80000001
        raw = b'\xa5'*8+struct.pack('<I5I4BI',0xf0000000,*words,
            active,0x5a,0xc3,0x69,0x80000001)+b'\xa5'*8
        self.arm.uc.mem_write(self.ADDRESS,raw)

    def update(self, changes):
        for slot,value in changes.items():
            if slot==5:
                self.state.active = value
                self.arm.uc.mem_write(self.ADDRESS+32,bytes([value]))
            else:
                self.state.words[slot] = value
                self.arm.uc.mem_write(self.ADDRESS+12+slot*4,struct.pack('<I',value))

    def step(self):
        native_initial = self.native.raw
        arm_initial = bytes(self.arm.uc.mem_read(self.ADDRESS,48))
        self.writes,self.recording = [],True
        try:
            rc = self.call(C.byref(self.state))
            arc = self.arm.call(self.arm.symbols['sf2_scene_zoom_progress'],self.ADDRESS+8)
        finally: self.recording = False
        if rc or arc: raise RuntimeError(f'Portable zoom status {rc}/{arc}')
        raw = bytearray(self.arm.uc.mem_read(self.ADDRESS,48))
        expected = list(struct.unpack_from('<5I',raw,12))+[raw[32]]
        actual = list(self.state.words)+[self.state.active]
        if actual!=expected: raise RuntimeError(f'Native/ARM11 zoom bits differ: {actual}/{expected}')
        nr = bytearray(self.native.raw)
        for slot in (1,3):
            off = 12+slot*4;raw[off:off+4] = arm_initial[off:off+4]
            off = 8+State.words.offset+slot*4;nr[off:off+4] = native_initial[off:off+4]
        if raw!=arm_initial or nr!=native_initial:
            raise RuntimeError('Portable pointer/input/gate/countdown/reserved/canary changed')
        return actual

    def sanitizers(self, hard):
        binary = temp_path('test-scene-zoom-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined',
            '-fno-omit-frame-pointer',self.source,str(ROOT/'engine/tests/test_scene_zoom.c'),
            '-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float',action='store_true');args = parser.parse_args()
    original,portable = OriginalSceneZoom(),Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(scenarios=0,steps=0,inactive_steps=0,rising_steps=0,falling_steps=0,
        ordered_writes=0,live_field_updates=0,generated_scenarios=0,
        raw_pair_scenarios=0,mixed_nan_scenarios=0,integer_scenarios=0)

    def scenario(words, active=1, steps=3, updates=None, category=None):
        original.reset(words,active);portable.reset(words,active)
        counts['scenarios'] += 1
        if category: counts[category+'_scenarios'] += 1
        for step in range(steps):
            changes = updates[step-1] if updates and step else {}
            if changes:
                original.update(changes);portable.update(changes)
                counts['live_field_updates'] += len(changes)
            expected,actual = original.step(),portable.step()
            if expected!=actual or original.writes!=portable.writes:
                raise RuntimeError(f'Zoom mismatch scenario {counts["scenarios"]}, step {step}: '
                    f'words={words}, active={active}, changes={changes}, result={actual}/{expected}, '
                    f'stores={portable.writes}/{original.writes}')
            for branch in ('rising','falling'):
                counts[branch+'_steps'] += branch in original.trace
            counts['steps'] += 1
            counts['inactive_steps'] += not expected[5]
            counts['ordered_writes'] += len(original.writes)
            digest.update(json.dumps([words,active,step,changes,expected,original.writes],
                separators=(',',':')).encode())

    # Every raw active byte, both signed paths, zero and negative duration.
    for active,words in itertools.product(range(256),(
            [3,0,bits(1.),bits(1.),0], [3,2,bits(1.),0,0],
            [0,0,0,0,0], [0xffffffff,0,bits(1.),bits(.5),bits(.25)])):
        scenario(words,active)
    # Signed truncation vs fixed-point conversion, wrapping elapsed, odd
    # durations and int->float rounding boundaries on both sides of 2^24.
    durations = [-2147483648,-2147483647,-33554433,-16777219,-16777217,-16777216,
        -91,-90,-5,-3,-2,-1,0,1,2,3,5,89,90,91,16777215,16777216,
        16777217,16777218,16777219,33554431,33554433,2147483646,2147483647]
    for duration in durations:
        half = (abs(duration)//2)*(-1 if duration<0 else 1)
        elapsed_values = sorted(set([-2147483648,-2147483647,-1,0,1,2147483646,
            2147483647]+[half+n for n in (-2,-1,0,1,2)]))
        for elapsed in elapsed_values:
            scenario([duration&0xffffffff,elapsed&0xffffffff,bits(1.),bits(.75),bits(.2)],
                steps=5,category='integer')
    floats = [bits(x) for x in (0.,-0.,.2,.5,1.,-1.,2.,90.,-90.)]
    floats += [1,0x80000001,0x007fffff,0x00800000,0x7f7fffff,0xff7fffff,
        0x7f800000,0xff800000,0x7fc12345,0xffc54321,0x7f800001,0xff800123]
    for a,b,pair,elapsed in itertools.product(floats,floats,((2,3),(2,4),(3,4)),(0,3)):
        words = [5,elapsed,bits(1.),bits(.75),bits(.2)]
        words[pair[0]],words[pair[1]] = a,b
        scenario(words,category='raw_pair')
    # All triples of distinct signed quiet/signaling NaN payload classes plus
    # finite values: operand priority is observed without result normalization.
    nan_mix = [0x7fc12345,0xffc54321,0x7f800001,0xff800123,0,bits(1.)]
    for upper,current,lower,elapsed in itertools.product(nan_mix,nan_mix,nan_mix,(0,3)):
        scenario([5,elapsed,upper,current,lower],category='mixed_nan')
    # Directed full curves and adjacent raw scale thresholds. The tail alone
    # never decrements initial_time or clears active, even beyond duration.
    for duration in (1,2,3,5,89,90,91):
        scenario([duration,0,bits(1.),bits(1.),bits(.2)],steps=duration+5)
    for edge,neighbour,elapsed in itertools.product((bits(.2),bits(1.)),range(-3,4),(0,3)):
        scenario([5,elapsed,bits(1.),edge+neighbour,bits(.2)],steps=4)
    rng = random.Random(ENTRY)
    for index in range(2048):
        def word(): return rng.getrandbits(32) if index%2 else bits(rng.uniform(-1000,1000))
        words = [rng.getrandbits(32),rng.getrandbits(32),word(),word(),word()]
        updates = [{slot:(rng.randrange(256) if slot==5 else
            (rng.getrandbits(32) if slot<2 else word()))
            for slot in rng.sample(range(6),rng.randrange(1,7))} for _ in range(3)]
        scenario(words,rng.randrange(256),steps=4,updates=updates,category='generated')
    if not all(original.counts.values()) or not all(original.branches.values()):
        raise RuntimeError(f'Unexecuted zoom ARM closure: {original.counts}/{original.branches}')
    portable.sanitizers(args.hard_float)
    files = ['engine/include/sf2/scene_zoom.h','engine/src/scene_zoom.c',
        'engine/tests/test_scene_zoom.c','engine/include/sf2/fight_zoom.h',
        'engine/Makefile','tools/sf2_scene_zoom_oracle.py','tools/verify-scene-zoom.py','tools/sf2_recovery.py']
    report = dict(status='pass',hard_float=args.hard_float,**counts,
        result_sha256=digest.hexdigest(),arm_boundaries_verified=len(BOUNDARIES),
        arm_boundary_counts=original.counts,arm_branch_counts=original.branches,
        native_and_arm_ordered_bits_exact=True,asan_ubsan=True,max_arm_ulp=0,max_host_ulp=0,
        portable_arm32_layouts=dict(zoom_state=32),original_block_entry=hex(ENTRY),
        original_terminal_boundaries=[hex(x) for x in TERMINALS],
        standalone_tail=True,sole_live_in_r4=True,unrelated_registers_poisoned=True,
        signed_fixed_point_conversion=True,signed_half_time_branch=True,
        wrapping_elapsed_after_scale=True,live_borrowed_zoom_fields=True,
        full_4a3f0938_runtime_pass=False,scene_entry_executed=False,timer_countdown=False,
        camera_application=False,shake_progression=False,rendering=False,constructors=False,
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={'input/marmalade-1.9.38/ShadowFight2.elf':sha256((INPUT/'ShadowFight2.elf').read_bytes())},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),scope=[
            'Internal block entry 4a3f0b88, stop before inactive 4a3f09a8 or active 4a3f0be4 epilogue',
            'Unchanged original instructions, no adapters, patches, fake returns or computed getter/math answers',
            'Only r4 scene is live in; other general registers, SP and LR poisoned; no synthetic call frame',
            'Existing ZoomState layout and borrowed live words; model pointer never read; scale then wrapping elapsed stores',
            'RNE DN=0/FZ=0, exact raw binary32/NaN operands; FPSCR exceptions outside projection',
            'Standalone progression only: preceding scene/timers/camera/shake blocks and full scene update not executed',
            'No new GUI run or lab integration; real consoles, stage 2 and full game incomplete'])
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/f'scene-zoom{suffix}-validation.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(f'SCENE ZOOM PASS ({"hardfp" if args.hard_float else "softfp"}): '
        f'{counts["scenarios"]} scenarios, {counts["steps"]} steps, {counts["ordered_writes"]} ordered stores, '
        f'{len(BOUNDARIES)} ARM sites, digest={report["result_sha256"]}')


if __name__=='__main__': main()
