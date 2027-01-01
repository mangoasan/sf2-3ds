#!/usr/bin/env python3
"""Fight ShakeScreen and nested pause observer vs original ARM/native/ARM11."""
import argparse
import ctypes as C
import hashlib
import json
import os
import random
import struct
import subprocess
import xml.etree.ElementTree as ET
from unicorn import UC_HOOK_MEM_WRITE
from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_fight_shake_oracle import OriginalFightShake, OriginalShakeActions, BOUNDARIES, PARSER_BOUNDARIES
from sf2_move_document import preprocess

U, VP, B = C.c_uint32, C.c_void_p, C.c_uint8


class Payload(C.Structure):
    _fields_ = [('pause_time', C.c_int32), ('effect_time', C.c_int32),
        ('amplitude_x', U), ('amplitude_y', U), ('frequency_x', U), ('frequency_y', U)]


class Hud(C.Structure):
    _fields_ = [('player', VP), ('enemy', VP)]


class Target(C.Structure):
    _fields_ = [('hud', VP), ('simulation_enabled', B), ('reserved', B*3)]


class State(C.Structure):
    _fields_ = [('payload', VP), ('pause_active', U), ('pause_remaining', U),
        ('effect_active', U), ('effect_remaining', U), ('effect_total', U),
        ('listeners', VP), ('listener_count', U)]


class GuardedState(C.Structure):
    _fields_ = [('before', U*2), ('value', State), ('after', U*2)]


class GuardedTarget(C.Structure):
    _fields_ = [('before', U*2), ('value', Target), ('after', U*2)]


class Portable:
    ROWS, TARGETS, HUDS, BARS, PAYLOADS, LISTS = (0x10400000+i*0x1000 for i in range(6))

    def __init__(self, hard):
        self.flags = [os.environ.get('CC', 'clang'), '-std=c11', '-Wall', '-Wextra',
            '-Werror', '-Wconversion', '-fno-fast-math', '-ffp-contract=off',
            '-I', str(ROOT/'engine/include')]
        self.source = str(ROOT/'engine/src/fight_shake.c')
        suffix = '-hardfp' if hard else ''
        so = temp_path('libsf2-fight-shake'+suffix+'.so')
        subprocess.run(self.flags+['-O2', '-shared', '-fPIC', self.source, '-o', str(so)], check=True)
        self.lib = C.CDLL(str(so))
        self.notify = self.lib.sf2_fight_shake_notify
        self.notify.argtypes, self.notify.restype = [C.POINTER(State), C.POINTER(Payload)], C.c_int
        self.elf = ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.elf)
        self.rows, self.targets, self.huds = (GuardedState*2)(), (GuardedTarget*2)(), (Hud*2)()
        self.bars, self.payloads = (B*64)(), (Payload*2)()
        self.lists = [(VP*2)(), (VP*2)()]
        self.recording = False
        for start, length in ((self.ROWS, 96), (self.TARGETS, 48), (self.BARS, 64)):
            self.arm.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write, begin=start, end=start+length-1)

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording:
            return
        if self.ROWS <= address < self.ROWS+96:
            i, off = divmod(address-self.ROWS, 48)
            fields = {8:'payload', 12:'pause_active', 16:'pause_remaining',
                20:'effect_active', 24:'effect_remaining', 28:'effect_total'}
            name = fields.get(off)
            if name == 'payload':
                value = (value-self.PAYLOADS)//24
            expected_size = 4
        elif self.TARGETS <= address < self.TARGETS+48:
            i, off = divmod(address-self.TARGETS, 24)
            name, expected_size = ('simulation_enabled' if off == 12 else None), 1
        else:
            i, off = divmod(address-self.BARS, 16)
            name, expected_size = ('bar_paused' if off == 8 else None), 1
        if name is None or size != expected_size:
            raise RuntimeError(f'Unexpected portable write {address:#x}/{size}')
        self.writes.append([i, name, value])

    def reset(self, words, sides, registrations):
        for i, values in enumerate(words):
            self.payloads[i] = Payload(*values[3:])
            self.arm.uc.mem_write(self.PAYLOADS+i*24, struct.pack('<6I', *values[3:]))
        C.memset(C.addressof(self.bars), 0xa5, 64)
        self.arm.uc.mem_write(self.BARS, b'\xa5'*64)
        for i in range(2):
            native_sides, arm_sides = [], []
            for side in range(2):
                index = sides[i*2+side]
                native_sides.append(C.addressof(self.bars)+index*16+8 if index >= 0 else None)
                arm_sides.append(self.BARS+index*16+8 if index >= 0 else 0)
            self.huds[i] = Hud(*native_sides)
            self.arm.uc.mem_write(self.HUDS+i*8, struct.pack('<2I', *arm_sides))
            C.memset(C.addressof(self.targets[i]), 0xa5, C.sizeof(GuardedTarget))
            self.targets[i].value.hud = C.addressof(self.huds[i])
            raw = bytearray(b'\xa5'*24)
            struct.pack_into('<I', raw, 8, self.HUDS+i*8)
            self.arm.uc.mem_write(self.TARGETS+i*24, bytes(raw))
            members = registrations[i]
            self.lists[i] = (VP*2)(*[C.addressof(self.targets[j].value) for j in members])
            self.arm.uc.mem_write(self.LISTS+i*8, struct.pack('<2I',
                *([self.TARGETS+j*24+8 for j in members]+[0]*(2-len(members)))))
            C.memset(C.addressof(self.rows[i]), 0xa5, C.sizeof(GuardedState))
            self.rows[i].value.payload = 0xa5a5a5a5
            self.rows[i].value.listeners = C.addressof(self.lists[i])
            self.rows[i].value.listener_count = len(members)
            raw = bytearray(b'\xa5'*48)
            struct.pack_into('<I', raw, 32, self.LISTS+i*8)
            struct.pack_into('<I', raw, 36, len(members))
            self.arm.uc.mem_write(self.ROWS+i*48, bytes(raw))
        self.initial_native = [bytes(self.rows), bytes(self.targets), bytes(self.bars)]
        self.initial_arm = [bytes(self.arm.uc.mem_read(a,n)) for a,n in
            ((self.ROWS,96),(self.TARGETS,48),(self.BARS,64))]
        self.input_native = [bytes(self.huds), bytes(self.payloads), *[bytes(a) for a in self.lists]]
        self.input_arm = [(a,bytes(self.arm.uc.mem_read(a,n))) for a,n in
            ((self.HUDS,16),(self.PAYLOADS,48),(self.LISTS,16))]

    def run(self, listeners, null_payload=False, payload_index=0):
        self.writes, self.recording = [], True
        try:
            for listener in listeners:
                rc = self.notify(C.byref(self.rows[listener].value),
                    None if null_payload else C.byref(self.payloads[payload_index]))
                arm_rc = self.arm.call(self.arm.symbols['sf2_fight_shake_notify'],
                    self.ROWS+listener*48+8, 0 if null_payload else self.PAYLOADS+payload_index*24)
                if rc != 0 or arm_rc != 0:
                    raise RuntimeError(f'Portable status {rc}/{arm_rc}')
        finally:
            self.recording = False
        rows, bars = [], list(self.bars[8::16])
        native = [bytearray(bytes(a)) for a in (self.rows,self.targets,self.bars)]
        arm = [bytearray(self.arm.uc.mem_read(a,n)) for a,n in
            ((self.ROWS,96),(self.TARGETS,48),(self.BARS,64))]
        for i in range(2):
            state = self.rows[i].value
            pointer = state.payload
            pid = 0xa5a5a5a5 if pointer == 0xa5a5a5a5 else next(j for j in range(2)
                if pointer == C.addressof(self.payloads[j]))
            values = [pid,state.pause_active,state.pause_remaining,state.effect_active,
                state.effect_remaining,state.effect_total,self.targets[i].value.simulation_enabled]
            expected = list(struct.unpack_from('<6I', arm[0], i*48+8))+[arm[1][i*24+12]]
            if expected[0] != 0xa5a5a5a5:
                expected[0] = (expected[0]-self.PAYLOADS)//24
            if values != expected or bars[i*2:i*2+2] != list(arm[2][i*32+8:i*32+32:16]):
                raise RuntimeError(f'Native/ARM fields differ: {values}/{expected}')
            rows.append(values)
            # Restore only the permitted output fields; pointers to payload
            # are outputs too. Every other pointer/reserved/canary must survive.
            for off,n in ((8,24),):
                arm[0][i*48+off:i*48+off+n] = self.initial_arm[0][i*48+off:i*48+off+n]
            off = i*C.sizeof(GuardedState)+8
            n = State.effect_total.offset+4
            native[0][off:off+n] = self.initial_native[0][off:off+n]
            arm[1][i*24+12] = self.initial_arm[1][i*24+12]
            off = i*C.sizeof(GuardedTarget)+8+Target.simulation_enabled.offset
            native[1][off] = self.initial_native[1][off]
        for i in range(4):
            native[2][i*16+8] = arm[2][i*16+8] = 0xa5
        if native != self.initial_native or arm != self.initial_arm:
            raise RuntimeError('Portable pointer/reserved/canary changed')
        for address,initial in self.input_arm:
            if bytes(self.arm.uc.mem_read(address,len(initial))) != initial:
                raise RuntimeError('ARM borrowed input changed')
        if self.input_native != [bytes(self.huds),bytes(self.payloads),*[bytes(a) for a in self.lists]]:
            raise RuntimeError('Native borrowed input changed')
        return rows,bars

    def sanitizers(self, hard):
        binary = temp_path('test-fight-shake-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined',
            '-fno-omit-frame-pointer',self.source,str(ROOT/'engine/tests/test_fight_shake.c'),
            '-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float',action='store_true')
    args = parser.parse_args()
    original, loader, portable = OriginalFightShake(), OriginalShakeActions(), Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(cases=0,subject_cases=0,direct_cases=0,listener_calls=0,
        pause_listener_calls=0,scene_notifications=0,ordered_writes=0,
        registration_steps=0,source_action_records=0,source_cases=0,
        generated_cases=0,null_payload_cases=0,integer_boundary_cases=0,
        aliased_bar_cases=0,lifetime_checks=0)
    default = [0xdeadbeef,0x7f800001,0x80000000,1,30,0x7f800001,0x80000000,0x7fc12345,0xffffffff]
    alternate = [0xa5a5a5a5]*3+[0xffffffff,0x80000000,0,1,2,3]

    def case(words=default,sides=(0,1,2,3),direct=None,channel=15,
             null_payload=False,payload_index=0,keep=False):
        if not keep:
            original.reset([words,alternate],sides)
            portable.reset([words,alternate],sides,original.scene_members)
        listeners = [direct] if direct is not None else original.members[:] if channel == 15 else []
        expected = original.run(direct,channel,null_payload,payload_index)
        actual = portable.run(listeners,null_payload,payload_index)
        paused = [] if null_payload else [j for i in listeners for j in original.scene_members[i]]
        notifications = [] if null_payload else listeners
        if (actual != expected or portable.writes != original.writes or
            original.entered != listeners or original.paused != paused or
            original.notifications != notifications):
            raise RuntimeError(f'Shake mismatch case {counts["cases"]}: {words}/{sides}; '
                f'rows {actual}/{expected}; writes {portable.writes}/{original.writes}')
        counts['cases'] += 1
        counts['subject_cases' if direct is None else 'direct_cases'] += 1
        counts['listener_calls'] += len(listeners)
        counts['pause_listener_calls'] += len(paused)
        counts['scene_notifications'] += len(notifications)
        counts['ordered_writes'] += len(original.writes)
        counts['null_payload_cases'] += int(null_payload)
        counts['aliased_bar_cases'] += int(len([x for x in sides if x >= 0]) != len(set(x for x in sides if x >= 0)))
        digest.update(json.dumps([words,sides,payload_index,null_payload,original.scene_members,
            listeners,paused,actual,original.writes,original.trace],separators=(',',':')).encode())

    case()  # Empty outer Subject.
    steps = [('attach',0),('attach',0),('attach',1),('detach',0),
        ('detach',0),('attach',0),('detach',1),('attach',1)]
    for action,target in steps:
        original.registration(action,target); counts['registration_steps'] += 1; case()
    for scene in (0,1):
        for action,target in steps:
            original.registration(action,target,scene); counts['registration_steps'] += 1; case()
    case(channel=14)
    for direct in (None,0,1):
        case(direct=direct,null_payload=True)
    source = INPUT/'unpacked/files/assets/animations/moves.xml'
    root,_ = preprocess(ET.parse(source).getroot())
    nodes = [n for m in root.find('Moves') for n in m.findall('Actions/ShakeScreen')]
    counts['source_action_records'] = len(nodes)
    for node in nodes:
        words = loader.load(node)
        for mask in range(16):
            case(words,tuple(i if mask & (1<<i) else -1 for i in range(4)))
            counts['source_cases'] += 1
    values = {0,1,2,30,60,0x7fffffff,0x80000000,0xfffffffe,0xffffffff}
    for power in range(24,32):
        for delta in range(-4,5):
            for sign in (-1,1):
                n = sign*((1<<power)+delta)
                if -(1<<31) <= n < (1<<31):
                    values.add(n & 0xffffffff)
    for n in sorted(values):
        for index in (3,4):
            words = default[:]; words[index] = n
            case(words); counts['integer_boundary_cases'] += 1
    # Unread payload bits and named-string metadata must not be interpreted.
    for n in (0,1,0x80000000,0x7f800000,0xff800000,0x7fc12345,0x7f800001,0xffffffff):
        for index in (0,1,2,5,6,7,8):
            words = default[:]; words[index] = n; case(words)
    for sides in ((0,0,0,0),(3,3,3,3),(0,1,1,0),(-1,0,-1,0),(2,-1,2,-1)):
        case(sides=sides)
    rng = random.Random(0x4a40773c)
    for i in range(1024):
        case([rng.getrandbits(32) for _ in range(9)],
            tuple(rng.randrange(-1,4) for _ in range(4)),
            direct=(None if i%3 == 0 else i%2),payload_index=i%2)
        counts['generated_cases'] += 1
    # Retained pointer lifetime: caller mutates borrowed payload after delivery.
    case()
    address = original.ACTIONS[0]+0x2c
    original.put(address,7)
    original.inputs[0] = (original.ACTIONS[0],bytes(original.uc.mem_read(original.ACTIONS[0],64)))
    portable.payloads[0].effect_time = 7
    portable.arm.uc.mem_write(portable.PAYLOADS+4,struct.pack('<I',7))
    portable.input_native[1] = bytes(portable.payloads)
    portable.input_arm[1] = (portable.PAYLOADS,bytes(portable.arm.uc.mem_read(portable.PAYLOADS,48)))
    for i in range(2):
        p = original.read32(original.FIGHTS[i]+0x3dc)
        arm_p = portable.arm.read32(portable.ROWS+i*48+8)
        if (original.read32(p+0x10) != 7 or C.cast(portable.rows[i].value.payload,C.POINTER(Payload)).contents.effect_time != 7
            or portable.arm.read32(arm_p+4) != 7 or portable.rows[i].value.effect_total != 0x41f00000):
            raise RuntimeError('Payload was copied or old converted time changed')
        counts['lifetime_checks'] += 1
    for pid in (0,1,0):
        case(keep=True,payload_index=pid)
        counts['lifetime_checks'] += 1
    case(keep=True,null_payload=True); counts['lifetime_checks'] += 1
    if len(nodes) != 16 or not all(original.counts.values()) or not all(loader.counts.values()):
        raise RuntimeError(f'Missing source/ARM boundary: {original.counts}/{loader.counts}')
    portable.sanitizers(args.hard_float)
    files = ['engine/include/sf2/fight_shake.h','engine/src/fight_shake.c',
        'engine/tests/test_fight_shake.c','engine/tests/perk_modifier_bridge.c','engine/Makefile',
        'tools/sf2_fight_shake_oracle.py','tools/verify-fight-shake.py','tools/sf2_recovery.py',
        'tools/sf2_action_assets.py','tools/sf2_move_document.py']
    report = dict(status='pass',hard_float=args.hard_float,**counts,
        arm_boundaries_verified=len(BOUNDARIES),arm_boundary_counts=original.counts,
        parser_boundaries_verified=len(PARSER_BOUNDARIES),parser_boundary_counts=loader.counts,
        result_sha256=digest.hexdigest(),max_arm_ulp=0,max_host_ulp=0,
        native_and_arm_ordered_bits_exact=True,asan_ubsan=True,
        portable_arm32_layouts=dict(payload=24,bar=1,hud=8,target=8,state=32),
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={str(p.relative_to(ROOT)):sha256(p.read_bytes()) for p in (source,INPUT/'ShadowFight2.elf')},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),
        scope=['Complete channel-15 member and nested scene channel-0 delivery to genuine Fight pause listener',
            'Original Subject ctor/attach/dedup/detach/notify and EABI -0x114 member invocation execute unchanged',
            'All 16 source ShakeScreen nodes through original XML/subclass parser; C receives borrowed parsed fields',
            'Stable C registration lists and current Fight/HUD/bar views are fixtures; typed C listeners execute real bodies',
            'No full Fight/scene/ModelObject constructor, generic C Subject registry, C XML parser, camera update/render or GUI run',
            'No allocator reuse or 3DS memory claim; stage 2/full game remain incomplete'])
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/f'fight-shake{suffix}-validation.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
    print(f'FIGHT SHAKE PASS ({"hardfp" if args.hard_float else "softfp"}): '
        f'{counts["cases"]} cases, {counts["ordered_writes"]} ordered writes, '
        f'{len(BOUNDARIES)} ARM boundaries, digest={report["result_sha256"]}')


if __name__ == '__main__':
    main()
