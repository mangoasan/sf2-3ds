#!/usr/bin/env python3
"""Complete Fight ZoomEffect observer vs unchanged ARM, native C and ARM11."""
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
from sf2_fight_zoom_oracle import OriginalFightZoom, OriginalZoomActions, BOUNDARIES
from sf2_move_document import preprocess

U = C.c_uint32
VP = C.c_void_p


class Point(C.Structure):
    _fields_ = [('x', U), ('y', U)]


class Model(C.Structure):
    _fields_ = [('locked', U), ('scale', U), ('width', U),
        ('info', VP), ('first', VP), ('second', VP)]


class Payload(C.Structure):
    _fields_ = [('words', U*5)]


class State(C.Structure):
    _fields_ = [('model', VP), ('words', U*5), ('active', C.c_uint8),
        ('reserved', C.c_uint8*3), ('initial_time', U)]


class Guarded(C.Structure):
    _fields_ = [('before', U*2), ('value', State), ('after', U*2)]


def bits(value):
    return struct.unpack('<I', struct.pack('<f', value))[0]


class Portable:
    ROWS = 0x10400000
    MODELS = 0x10401000
    PAYLOAD = 0x10402000
    SETTINGS = 0x10402100
    POINTS = 0x10403000

    def __init__(self, hard):
        self.flags = [os.environ.get('CC', 'clang'), '-std=c11', '-Wall', '-Wextra',
            '-Werror', '-Wconversion', '-fno-fast-math', '-ffp-contract=off',
            '-I', str(ROOT/'engine/include')]
        self.source = str(ROOT/'engine/src/fight_zoom.c')
        suffix = '-hardfp' if hard else ''
        so = temp_path('libsf2-fight-zoom'+suffix+'.so')
        subprocess.run(self.flags+['-O2', '-shared', '-fPIC', self.source, '-lm', '-o', str(so)], check=True)
        self.lib = C.CDLL(str(so))
        self.notify = self.lib.sf2_fight_zoom_notify
        self.notify.argtypes = [C.POINTER(State), C.POINTER(Payload), C.POINTER(U)]
        self.notify.restype = C.c_int
        self.elf = ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.elf)
        self.rows = (Guarded*2)()
        self.models = (Model*2)()
        self.infos = (U*2)()
        self.points = (Point*4)()
        self.recording = False
        self.writes = []
        self.arm.uc.hook_add(UC_HOOK_MEM_WRITE, self.observe_write,
            begin=self.ROWS, end=self.ROWS+2*48-1)

    def observe_write(self, uc, access, address, size, value, context):
        if not self.recording:
            return
        row, off = divmod(address-self.ROWS, 48)
        names = {12:'word0', 16:'word1', 20:'word2', 24:'word3',
            28:'word4', 32:'active', 36:'initial_time'}
        if off not in names or size != (1 if off == 32 else 4):
            raise RuntimeError(f'Unexpected portable write {address:#x}/{size}')
        self.writes.append([row, names[off], value])

    def reset(self, payload, models, width):
        self.payload = Payload((U*5)(*payload))
        self.settings = U(width)
        self.arm.uc.mem_write(self.PAYLOAD, struct.pack('<5I', *payload))
        self.arm.uc.mem_write(self.SETTINGS, struct.pack('<I', width))
        for i, fields in enumerate(models):
            locked, scale, zoom_width, info, endpoints, *coords = fields
            self.infos[i] = info
            self.points[i*2] = Point(*coords[:2])
            self.points[i*2+1] = Point(*coords[2:])
            self.models[i] = Model(locked, scale, zoom_width, C.addressof(self.infos)+i*4,
                C.addressof(self.points[i*2]) if endpoints & 1 else None,
                C.addressof(self.points[i*2+1]) if endpoints & 2 else None)
            C.memset(C.addressof(self.rows[i]), 0xa5, C.sizeof(Guarded))
            self.rows[i].value.model = C.addressof(self.models[i])
            model_address, point_address = self.MODELS+i*32, self.POINTS+i*16
            self.arm.uc.mem_write(model_address, struct.pack('<7I', locked, scale, zoom_width,
                model_address+24, point_address if endpoints & 1 else 0,
                point_address+8 if endpoints & 2 else 0, info))
            self.arm.uc.mem_write(point_address, struct.pack('<4I', *coords))
            row = bytearray(b'\xa5'*48)
            struct.pack_into('<I', row, 8, model_address)
            self.arm.uc.mem_write(self.ROWS+i*48, bytes(row))
        self.initial_native = bytes(self.rows)
        self.initial_arm = bytes(self.arm.uc.mem_read(self.ROWS, 96))
        self.inputs = [(self.MODELS, bytes(self.arm.uc.mem_read(self.MODELS, 60))),
            (self.POINTS, bytes(self.arm.uc.mem_read(self.POINTS, 32))),
            (self.PAYLOAD, bytes(self.payload)), (self.SETTINGS, bytes(self.settings))]
        self.native_inputs = [bytes(self.models), bytes(self.infos), bytes(self.points),
            bytes(self.payload), bytes(self.settings)]

    def run(self, listeners, null_payload=False):
        self.writes = []
        self.recording = True
        try:
            for listener in listeners:
                rc = self.notify(C.byref(self.rows[listener].value),
                    None if null_payload else C.byref(self.payload), C.byref(self.settings))
                arm_rc = self.arm.call(self.arm.symbols['sf2_fight_zoom_notify'],
                    self.ROWS+listener*48+8, 0 if null_payload else self.PAYLOAD, self.SETTINGS)
                if rc != 0 or arm_rc != 0:
                    raise RuntimeError(f'Portable status {rc}/{arm_rc}')
        finally:
            self.recording = False
        arm = bytearray(self.arm.uc.mem_read(self.ROWS, 96))
        native = bytearray(bytes(self.rows))
        rows = []
        for i in range(2):
            values = list(self.rows[i].value.words)+[self.rows[i].value.active, self.rows[i].value.initial_time]
            arm_values = list(struct.unpack_from('<5I', arm, i*48+12))+[arm[i*48+32], struct.unpack_from('<I', arm, i*48+36)[0]]
            if values != arm_values:
                raise RuntimeError(f'Native/ARM bits differ: {values}/{arm_values}')
            rows.append(values)
            for off, size in ((12, 20), (32, 1), (36, 4)):
                arm[i*48+off:i*48+off+size] = self.initial_arm[i*48+off:i*48+off+size]
            off = i*C.sizeof(Guarded)+Guarded.value.offset+State.words.offset
            native[off:off+20] = self.initial_native[off:off+20]
            off = i*C.sizeof(Guarded)+Guarded.value.offset+State.active.offset
            native[off] = self.initial_native[off]
            off = i*C.sizeof(Guarded)+Guarded.value.offset+State.initial_time.offset
            native[off:off+4] = self.initial_native[off:off+4]
        if bytes(arm) != self.initial_arm or bytes(native) != self.initial_native:
            raise RuntimeError('Portable pointer/reserved/canary changed')
        for address, initial in self.inputs:
            if bytes(self.arm.uc.mem_read(address, len(initial))) != initial:
                raise RuntimeError('ARM borrowed input changed')
        if self.native_inputs != [bytes(self.models), bytes(self.infos), bytes(self.points), bytes(self.payload), bytes(self.settings)]:
            raise RuntimeError('Native borrowed input changed')
        return rows, self.writes

    def sanitizers(self, hard):
        binary = temp_path('test-fight-zoom-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1', '-g', '-fsanitize=address,undefined',
            '-fno-omit-frame-pointer', self.source, str(ROOT/'engine/tests/test_fight_zoom.c'),
            '-lm', '-o', str(binary)], check=True)
        subprocess.run([str(binary)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    original, source_loader = OriginalFightZoom(), OriginalZoomActions()
    portable = Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(cases=0, subject_cases=0, direct_cases=0, listener_calls=0,
        ordered_writes=0, source_action_records=0, source_cases=0,
        generated_cases=0, registration_steps=0, null_payload_cases=0,
        scale_clamp_writes=0, ratio_second_distance_calls=0, threshold_cases=0,
        mixed_nan_cases=0)
    default = [0, bits(1), bits(600), bits(1000), 3, bits(0), bits(0), bits(300), bits(400)]
    alternate = [1, bits(0.75), bits(150), bits(500), 3, bits(-40), bits(10), bits(30), bits(50)]
    payload = [15, 0x12345678, 0xdeadbeef, 0x76543210, bits(0.5)]

    def case(fields=default, words=payload, width=bits(500), direct=None, channel=17, null_payload=False):
        models = [list(fields), list(alternate)]
        original.reset(words, models, width)
        portable.reset(words, models, width)
        expected_members = ([direct] if direct is not None else original.members[:]) if channel == 17 else []
        expected, writes, entered, trace = original.run(direct, channel, null_payload)
        actual, arm_writes = portable.run(expected_members, null_payload)
        if actual != expected or writes != arm_writes or entered != expected_members:
            raise RuntimeError(f'Zoom mismatch case {counts["cases"]}: '
                f'{fields}/{words}/{width:#x}; rows {actual}/{expected}; writes {arm_writes}/{writes}')
        counts['cases'] += 1
        counts['subject_cases' if direct is None else 'direct_cases'] += 1
        counts['listener_calls'] += len(entered)
        counts['ordered_writes'] += len(writes)
        counts['null_payload_cases'] += int(null_payload)
        counts['scale_clamp_writes'] += sum(w[1] == 'word4' for w in writes)- (0 if null_payload else len(entered))
        counts['ratio_second_distance_calls'] += trace.count('endpoint_distance')-trace.count('model_ratio')
        digest.update(json.dumps([models, words, width, entered, null_payload, actual, writes, trace], separators=(',', ':')).encode())

    case()  # empty Subject
    for action, listener in [('attach', 0), ('attach', 0), ('attach', 1),
        ('detach', 0), ('detach', 0), ('attach', 0), ('detach', 1), ('attach', 1)]:
        original.registration(action, listener)
        counts['registration_steps'] += 1
        case()
    case(channel=16)
    for direct in (None, 0, 1):
        case(direct=direct, null_payload=True)
    # Complete original XML nodes; genuine subclass constructor and pugixml.
    source = INPUT/'unpacked/files/assets/animations/moves.xml'
    root, _ = preprocess(ET.parse(source).getroot())
    nodes = [n for move in root.find('Moves') for n in move.findall('Actions/ZoomEffect')]
    counts['source_action_records'] = len(nodes)
    for node in nodes:
        words = source_loader.load(node)
        for locked in (0, 1):
            for endpoints in (0, 1, 2, 3):
                fields = default[:]
                fields[0], fields[4] = locked, endpoints
                case(fields, words)
                counts['source_cases'] += 1
    # All branch combinations, ordered bounds, NaN/Inf/negative zero/subnormal.
    values = [bits(v) for v in (0, -0.0, -2, 0.5, 1, 2, 300, 500, 800, 1000)]
    values += [1, 0x80000001, 0x7f7fffff, 0xff7fffff, 0x7f800000,
        0xff800000, 0x7fc12345, 0xffc12345, 0x7f800001, 0xff800001]
    for locked in (0, 1, 0x100, 0x101, 255):
        for endpoints in (0, 1, 2, 3):
            for index in (1, 2, 3):
                for v in values:
                    fields = default[:]
                    fields[0], fields[4], fields[index] = locked, endpoints, v
                    case(fields)
    for v in values:
        case(width=v)
        words = payload[:]; words[4] = v
        case(words=words)
        for coordinate in range(5, 9):
            fields = default[:]; fields[coordinate] = v
            case(fields)
    for time in (0, 1, 0xffffffff, 0x80000000, 0x7fffffff):
        words = payload[:]; words[0] = time
        case(words=words)
    for edge in (bits(300), bits(800)):
        for step in range(-4, 5):
            fields = default[:]
            fields[2] = edge+step
            case(fields)
            counts['threshold_cases'] += 1
    # Multiple NaN operands exercise propagation priority, not just isnan.
    nan_values = [0x7fc12345, 0xffc54321, 0x7f800001, 0xff800002]
    for a in nan_values:
        for b in nan_values:
            fields = default[:]
            fields[5:9] = [a, b, b, a]
            case(fields)
            fields[1], fields[3] = a, b
            case(fields, width=a)
            counts['mixed_nan_cases'] += 2
    rng = random.Random(0x4a40775c)
    for _ in range(512):
        fields = [rng.randrange(2), bits(rng.uniform(-4, 4)),
            bits(rng.uniform(-200, 2000)), bits(rng.uniform(0.01, 2000)), 3]
        fields += [bits(rng.uniform(-2000, 2000)) for _ in range(4)]
        case(fields, width=bits(rng.uniform(0.01, 2000)))
        counts['generated_cases'] += 1
    for i in range(1024):
        fields = [rng.choice((0, 1, 0x100, 0x101)), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.randrange(4)]
        fields += [rng.getrandbits(32) for _ in range(4)]
        case(fields, [rng.getrandbits(32) for _ in range(5)], rng.getrandbits(32), direct=i%2)
        counts['generated_cases'] += 1
    if not nodes or not all(original.counts.values()):
        raise RuntimeError(f'Missing source or ARM boundary: {original.counts}')
    portable.sanitizers(args.hard_float)
    files = ['engine/include/sf2/fight_zoom.h', 'engine/src/fight_zoom.c',
        'engine/tests/test_fight_zoom.c', 'engine/tests/perk_modifier_bridge.c', 'engine/Makefile',
        'tools/sf2_fight_zoom_oracle.py', 'tools/verify-fight-zoom.py', 'tools/sf2_recovery.py',
        'tools/sf2_action_assets.py', 'tools/sf2_move_document.py']
    report = dict(status='pass', hard_float=args.hard_float, **counts,
        arm_boundaries_verified=len(BOUNDARIES), arm_boundary_counts=original.counts,
        result_sha256=digest.hexdigest(), max_arm_ulp=0, max_host_ulp=0,
        native_and_arm_ordered_bits_exact=True, asan_ubsan=True,
        portable_arm32_layouts=dict(point=8, info=4, settings=4, model=24, payload=20, state=32),
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        source_hashes={str(p.relative_to(ROOT)):sha256(p.read_bytes()) for p in (source, INPUT/'ShadowFight2.elf')},
        arm_elf_sha256=sha256(portable.elf.read_bytes()),
        scope=['Complete 4a40775c -> 4a458000 -> 4a3f06c0 observer; real scale and endpoint distance getter closure',
            'Real Subject ctor/attach/dedup/detach/notify and EABI member invocation with -0x114 this adjustment',
            'Source ZoomEffect XML constructor executes only in original; portable observer receives borrowed parsed payload',
            'Model/settings/endpoint fields and C registrations are fixtures; no constructors, generic C registry, rendering or camera update',
            'All borrowed inputs/canaries preserved; bounded write hooks only; no GUI run; stage 2 and full game incomplete'])
    suffix = '-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/f'fight-zoom{suffix}-validation.json').write_text(json.dumps(report, indent=2, sort_keys=True)+'\n')
    print(f'FIGHT ZOOM PASS ({"hardfp" if args.hard_float else "softfp"}): {counts["cases"]} cases, '
        f'{counts["ordered_writes"]} ordered writes, {len(BOUNDARIES)} ARM boundaries, digest={report["result_sha256"]}')


if __name__ == '__main__':
    main()
