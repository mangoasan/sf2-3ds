#!/usr/bin/env python3
"""Bounded scene timer phase vs original ARM, native C and ARM11 C."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import itertools
import json
import random
import struct
import subprocess
from unicorn import UC_HOOK_MEM_WRITE
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_scene_timers_oracle import OriginalSceneTimers, BOUNDARIES

# Reuse the checkpoint-119 independent borrowed HUD/bar serializers and their
# whole-object/canary checks. Do not alter that verifier or its result digest.
spec = importlib.util.spec_from_file_location('pause_end_verify', ROOT/'tools/verify-fight-pause-end.py')
pause = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pause)
U, B, VP = C.c_uint32, C.c_uint8, C.c_void_p


class Timers(C.Structure):
    _fields_ = [('shake',VP),('listeners',VP),('listener_count',U),
        ('enabled',B),('zoom_active',B),('reserved',B*2),('zoom_remaining',U)]


class Events(C.Structure):
    _fields_ = [('count',U),('channels',U*2)]


class GuardedState(C.Structure):
    _fields_ = [('before',U*2),('value',pause.State),('after',U*2)]


class Portable(pause.Portable):
    TIMERS, EVENTS = 0x10406000, 0x10407000
    FIELD_NAMES = ('pause_active','pause_remaining','effect_active','effect_remaining','effect_total')

    def __init__(self, hard):
        super().__init__(hard)
        self.sources = [str(ROOT/'engine/src'/n) for n in ('scene_timers.c','fight_pause_end.c')]
        so = temp_path('libsf2-scene-timers'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC',*self.sources,'-o',str(so)],check=True)
        self.timer_lib = C.CDLL(str(so))
        self.step = self.timer_lib.sf2_scene_timers_step
        self.step.argtypes, self.step.restype = [C.POINTER(Timers),C.POINTER(Events)], C.c_int
        self.states, self.timers = (GuardedState*2)(), (Timers*2)()
        for start,length in ((self.STATE,96),(self.TIMERS,64),(self.EVENTS,28)):
            self.arm.uc.hook_add(UC_HOOK_MEM_WRITE,self.observe_write,begin=start,end=start+length-1)

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording: return
        if self.STATE <= address < self.STATE+96:
            scene,off = divmod(address-self.STATE,48)
            if off not in range(12,32,4) or size != 4:
                raise RuntimeError('Unexpected portable shake state write')
            self.writes.append([scene,self.FIELD_NAMES[(off-12)//4],value])
        elif self.TIMERS <= address < self.TIMERS+64:
            scene,off = divmod(address-self.TIMERS,32)
            if (off,size) not in ((21,1),(24,4)):
                raise RuntimeError(f'Unexpected portable timer context write {off}/{size}')
            self.writes.append([scene,'zoom_active' if off == 21 else 'zoom_remaining',value])
        elif self.EVENTS <= address < self.EVENTS+28:
            off = address-self.EVENTS
            if off not in (8,12,16) or size != 4: raise RuntimeError('Journal canary changed')
            if off != 8: self.writes.append([self.scene,'notify',value])
        else:
            super().observe_write(uc,access,address,size,value,context)

    def reset_timers(self, rows, **configuration):
        super().reset(**configuration)
        self.context_raw = []
        for i,row in enumerate(rows):
            C.memset(C.addressof(self.states[i]),0xa5,C.sizeof(GuardedState))
            s = self.states[i].value
            s.payload, s.listeners, s.listener_count = 0x12340000,0x56780000,0xffffffff
            for name,value in zip(('pause_active','pause_remaining','effect_active','effect_remaining','effect_total'),row[:5]):
                setattr(s,name,value)
            raw = struct.pack('<12I',0xa5a5a5a5,0xa5a5a5a5,0x12340000,*row[:5],
                0x56780000,0xffffffff,0xa5a5a5a5,0xa5a5a5a5)
            self.arm.uc.mem_write(self.STATE+i*48,raw)
            self.timers[i] = Timers(C.addressof(s),0,0,row[5],row[6],(B*2)(0x5a,0xc3),row[7])
        self.state_native_initial = bytes(self.states)
        self.state_arm_initial = bytes(self.arm.uc.mem_read(self.STATE,96))

    def run_step(self, scene, listeners):
        self.scene = scene
        native_list = (VP*2)(*[C.addressof(self.targets[i].value) for i in listeners])
        arm_list = struct.pack('<2I',*([self.TARGETS+i*24+8 for i in listeners]+[0]*(2-len(listeners))))
        self.arm.uc.mem_write(self.LISTS,arm_list)
        t = self.timers[scene]
        t.listeners, t.listener_count = C.addressof(native_list),len(listeners)
        raw_context = bytearray(b'\xa5'*32)
        struct.pack_into('<3I4BI',raw_context,8,self.STATE+scene*48+8,self.LISTS,len(listeners),
            t.enabled,t.zoom_active,0x5a,0xc3,t.zoom_remaining)
        self.arm.uc.mem_write(self.TIMERS+scene*32,bytes(raw_context))
        native_before = bytes(t)
        events = Events(0xaaaaaaaa,(U*2)(0xbbbbbbbb,0xcccccccc))
        raw_events = struct.pack('<7I',0xa5a5a5a5,0xa5a5a5a5,0xaaaaaaaa,
            0xbbbbbbbb,0xcccccccc,0xa5a5a5a5,0xa5a5a5a5)
        self.arm.uc.mem_write(self.EVENTS,raw_events)
        self.writes, self.recording = [],True
        try:
            rc = self.step(C.byref(t),C.byref(events))
            arm_rc = self.arm.call(self.arm.symbols['sf2_scene_timers_step'],
                self.TIMERS+scene*32+8,self.EVENTS+8)
        finally:
            self.recording = False
        if rc or arm_rc: raise RuntimeError(f'Timer C status {rc}/{arm_rc}')
        arm_context = bytearray(self.arm.uc.mem_read(self.TIMERS+scene*32,32))
        if (arm_context[20],arm_context[21],struct.unpack_from('<I',arm_context,24)[0]) != (
            t.enabled,t.zoom_active,t.zoom_remaining): raise RuntimeError('Native/ARM timer context differs')
        native_context = bytearray(bytes(t))
        for off,size in ((Timers.zoom_active.offset,1),(Timers.zoom_remaining.offset,4)):
            native_context[off:off+size] = native_before[off:off+size]
        arm_context[21] = raw_context[21]; arm_context[24:28] = raw_context[24:28]
        if bytes(native_context) != native_before or arm_context != raw_context:
            raise RuntimeError('Timer pointer/reserved/canary changed')
        arm_events = bytes(self.arm.uc.mem_read(self.EVENTS,28))
        if arm_events[:8] != raw_events[:8] or arm_events[20:] != raw_events[20:] or arm_events[8:20] != bytes(events):
            raise RuntimeError('Journal native/ARM/canary mismatch')
        if events.count > 2 or list(events.channels)[events.count:] != [0xbbbbbbbb,0xcccccccc][events.count:]:
            raise RuntimeError('Unused journal slot changed')
        self.context_raw.append([scene,t.zoom_active,t.zoom_remaining])
        rows = []
        raw_states = bytearray(self.arm.uc.mem_read(self.STATE,96))
        native_states = bytearray(bytes(self.states))
        for i in range(2):
            values = list(struct.unpack_from('<5I',raw_states,i*48+12))
            s = self.states[i].value
            if values != [getattr(s,n) for n in self.FIELD_NAMES]:
                raise RuntimeError('Native/ARM timer fields differ')
            rows.append(values+[self.timers[i].enabled,self.timers[i].zoom_active,self.timers[i].zoom_remaining])
            raw_states[i*48+12:i*48+32] = self.state_arm_initial[i*48+12:i*48+32]
            for n in self.FIELD_NAMES:
                off = i*C.sizeof(GuardedState)+8+getattr(pause.State,n).offset
                native_states[off:off+4] = self.state_native_initial[off:off+4]
        if raw_states != self.state_arm_initial or native_states != self.state_native_initial:
            raise RuntimeError('Shake pointer/list/count/canary changed')
        if bytes(native_list) != bytes((VP*2)(*[C.addressof(self.targets[i].value) for i in listeners])) or bytes(
            self.arm.uc.mem_read(self.LISTS,8)) != arm_list: raise RuntimeError('Registration list changed')
        # Reuse checkpoint-119 whole-target/HUD/bar validation with an empty C
        # delivery; it performs no stores. Preserve this phase's write trace.
        writes = self.writes[:]
        simulations,bars = super().run([],1,None)
        self.writes = writes
        return rows,simulations,bars

    def sanitizers(self, hard):
        binary = temp_path('test-scene-timers-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
            *self.sources,str(ROOT/'engine/tests/test_scene_timers.c'),'-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float',action='store_true')
    args = parser.parse_args()
    original,portable = OriginalSceneTimers(),Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(scenarios=0,steps=0,notifications=0,pause_end_notifications=0,
        effect_end_notifications=0,pause_end_listener_calls=0,ordered_records=0,
        disabled_steps=0,registration_steps=0,generated_scenarios=0,sequence_steps=0)
    configuration = dict(sides=(0,1,2,3),hud_ids=(0,1),fill=0xa5,
        simulations=(0,255),bars=(1,2,3,255))

    def scenario(rows, scenes=(0,), **changes):
        config = configuration | changes
        original.reset_timers(rows,**config); portable.reset_timers(rows,**config)
        counts['scenarios'] += 1
        for scene in scenes:
            before = original.rows()
            expected = original.step(scene)
            actual = portable.run_step(scene,original.members[scene][1])
            if actual != expected or portable.writes != original.writes:
                raise RuntimeError(f'Timer mismatch scenario {counts["scenarios"]} step {counts["steps"]}: '
                    f'{before}, scene={scene}, actual={actual}, expected={expected}, '
                    f'writes={portable.writes}/{original.writes}')
            channels = [w[2] for w in original.writes if w[1]=='notify']
            expected_members = original.members[scene][1] if 1 in channels else []
            if original.entered != expected_members: raise RuntimeError('Subject/EABI member order differs')
            if channels not in ([],[1],[2],[1,2]): raise RuntimeError('Timer notification order differs')
            counts['steps'] += 1
            counts['disabled_steps'] += not before[scene][5]
            counts['sequence_steps'] += len(scenes)>1
            counts['notifications'] += len(channels)
            counts['pause_end_notifications'] += channels.count(1)
            counts['effect_end_notifications'] += channels.count(2)
            counts['pause_end_listener_calls'] += len(original.entered)
            counts['ordered_records'] += len(original.writes)
            digest.update(json.dumps([rows,config,scene,before,expected,original.writes,
                original.entered,channels],separators=(',',':')).encode())

    base = [1,0,1,0,0x42b40000,1,1,0]
    scenario([base,base])  # genuine empty channel-1 and channel-2 delivery
    for scene in (0,1):
        for action,target in [('attach',0),('attach',0),('attach',1),('detach',0),
            ('detach',0),('attach',0),('detach',1),('attach',1)]:
            original.registration(action,scene,1,target)
            counts['registration_steps'] += 1
            scenario([base,base],scenes=(scene,))
    floats = [0,0x80000000,1,0x80000001,0x007fffff,0x00800000,0x3f000000,
        0x3f7fffff,0x3f800000,0x3f800001,0x40000000,0xbf000000,0xbf800000,
        0x4b800000,0x4b800001,0x7f7fffff,0xff7fffff,0x7f800000,0xff800000,
        0x7fc12345,0xffc12345,0x7f800001,0xff800001]
    for p,e,pa,ea in itertools.product(floats,floats,(0,1,0xffffffff),(0,2)):
        row = [pa,p,ea,e,0xff800001,1,1,0x80000000]
        scenario([row,base],scenes=(0,0))
    for gate,zoom,counter in itertools.product((0,1,2,255),(0,1,2,255),
        (0,1,2,0x7fffffff,0x80000000,0xffffffff)):
        scenario([[1,0,1,0,0xdeadbeef,gate,zoom,counter],base],scenes=(0,0,0))
    for sides in itertools.product(range(-1,4),repeat=4):
        scenario([base,base],scenes=(0,1),sides=sides,hud_ids=(0,0))
    # All 256 raw low-byte gate values and delayed expiry after crossing zero.
    for byte in range(256):
        row = [1,0x40000000,1,0x3f800000,0x12345678,byte,byte,1]
        scenario([row,base],scenes=(0,0,0,0,0))
    rng = random.Random(0x4a3f0938)
    for i in range(1024):
        rows = [[rng.getrandbits(32),rng.getrandbits(32),rng.getrandbits(32),rng.getrandbits(32),
            rng.getrandbits(32),rng.randrange(256),rng.randrange(256),rng.getrandbits(32)] for _ in range(2)]
        scenario(rows,scenes=(i%2,1-i%2,i%2),
            sides=tuple(rng.randrange(-1,4) for _ in range(4)),
            hud_ids=tuple(rng.randrange(2) for _ in range(2)),fill=rng.randrange(256),
            simulations=tuple(rng.randrange(256) for _ in range(2)),bars=tuple(rng.randrange(256) for _ in range(4)))
        counts['generated_scenarios'] += 1
    boundary_counts = {n:original.counts[n] for n in BOUNDARIES.values()}
    if not all(boundary_counts.values()): raise RuntimeError(f'Missing ARM boundary {boundary_counts}')
    portable.sanitizers(args.hard_float)
    files = ['engine/include/sf2/scene_timers.h','engine/src/scene_timers.c',
        'engine/tests/test_scene_timers.c','tools/sf2_scene_timers_oracle.py','tools/verify-scene-timers.py',
        'tools/sf2_fight_pause_end_oracle.py','tools/verify-fight-pause-end.py',
        'engine/include/sf2/fight_pause_end.h','engine/src/fight_pause_end.c',
        'engine/include/sf2/fight_shake.h','engine/src/fight_shake.c','tools/sf2_recovery.py','engine/Makefile']
    report = dict(status='pass',hard_float=args.hard_float,**counts,result_sha256=digest.hexdigest(),
        arm_boundaries_verified=len(BOUNDARIES),arm_boundary_counts=boundary_counts,
        asan_ubsan=True,native_and_arm_ordered_bits_exact=True,
        portable_arm32_layouts=dict(timers=20,events=12,shake=32,bar=1,hud=8,target=8),
        original_entry='0x4a3f0938',original_terminal_camera_boundary='0x4a3f0a2c',
        full_4a3f0938_runtime_pass=False,pending_visibility_and_blood_zero=True,
        effect_end_registrations_empty=True,
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={str(p.relative_to(ROOT)):sha256(p.read_bytes()) for p in (
            INPUT/'ShadowFight2.elf',INPUT/'decompiled/functions/4a3f0938-FUN_4a3f0938.c',
            INPUT/'decompiled/functions/4a41509c-FUN_4a41509c.c')},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),
        scope=['Unchanged ARM entry through timer phase; terminal stop before camera, no patched instructions or fake return',
            'Zero pending visibility/blood flags and empty effect-end channel are explicit original fixtures',
            'Genuine Subject notifications 1/2, synchronous complete pause-end listener and ARM EABI -0x114',
            'C produces ordered notification journal, delivers channel 1 with typed borrowed bodies, channel 2 has no listeners',
            'No full scene update, graphical pending operations, constructors, generic C Subject registry, GUI or hardware PASS',
            'No allocations or wall-clock/port-rule changes; stage 2 and full game remain incomplete'])
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/f'scene-timers{suffix}-validation.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(f'SCENE TIMERS PASS ({"hardfp" if args.hard_float else "softfp"}): '
        f'{counts["scenarios"]} scenarios, {counts["steps"]} steps, {counts["ordered_records"]} ordered records, '
        f'digest={report["result_sha256"]}')


if __name__ == '__main__':
    main()
