#!/usr/bin/env python3
"""Complete ConditionKeys closure: original XML/ARM vs native/ARM11 C.

This verifies an input predicate, not the Move automaton or a complete fight.
"""
import argparse
import ctypes as C
import hashlib
import itertools
import json
import os
import random
import struct
import subprocess
import xml.etree.ElementTree as ET
from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_move_document import preprocess
from sf2_input_keys_assets import condition_keys, KEYS
from sf2_input_keys_oracle import OriginalInputKeys, BOUNDARIES

U, B, P = C.c_uint32, C.c_uint8, C.c_void_p


class List(C.Structure):
    _fields_ = [('values', P), ('count', U)]


class Info(C.Structure):
    _fields_ = [('tap', List), ('hold', List), ('release', List), ('disjoint', U)]


class Condition(C.Structure):
    _fields_ = [('direct', Info), ('mirrored', Info), ('negate', B), ('reserved', B*3)]


class Context(C.Structure):
    _fields_ = [('keys', P), ('direction', C.c_int32), ('orientation', B), ('enabled', B), ('reserved', B*2)]


class Portable:
    BASE = 0x10400000

    def __init__(self, hard):
        self.flags = [os.environ.get('CC', 'clang'), '-std=c11', '-Wall', '-Wextra', '-Werror',
                      '-Wconversion', '-I', str(ROOT/'engine/include')]
        self.source = ROOT/'engine/src/input_keys.c'
        so = temp_path('libsf2-input-keys'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2', '-shared', '-fPIC', str(self.source), '-o', str(so)], check=True)
        self.lib = C.CDLL(str(so))
        self.lib.sf2_condition_keys_eval.argtypes = [P, P, P, C.c_size_t, P]
        self.lib.sf2_keys_mirror.argtypes = [P, C.c_int32]
        self.lib.sf2_keys_finalize.argtypes = [P]
        self.elf = ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.elf)

    def info(self, rows, addr):
        arrays = [(U*len(row))(*row) for row in rows[:3]]
        native = Info(*(List(C.addressof(a), len(a)) for a in arrays), rows[3])
        packed = []
        for i, row in enumerate(rows[:3]):
            ptr = addr+0x100+i*0x100
            if row: self.arm.uc.mem_write(ptr, struct.pack('<'+'I'*len(row), *row))
            packed.extend((ptr, len(row)))
        self.arm.uc.mem_write(addr, struct.pack('<7I', *packed, rows[3]))
        return native, arrays

    def load(self, rows):
        self.direct, da = self.info(rows[0], self.BASE+0x1000)
        self.mirrored, ma = self.info(rows[1], self.BASE+0x2000)
        self.condition = Condition(self.direct, self.mirrored, 0, (B*3)(0x5a, 0xc3, 0x69))
        self.arrays = da+ma
        direct = bytes(self.arm.uc.mem_read(self.BASE+0x1000, 28))
        mirrored = bytes(self.arm.uc.mem_read(self.BASE+0x2000, 28))
        self.arm.uc.mem_write(self.BASE, direct+mirrored+b'\0\x5a\xc3\x69')

    def evaluate(self, rows, direction, orientation, enabled, negate):
        available, arrays = self.info(rows, self.BASE+0x3000)
        self.condition.negate = negate
        context = Context(C.addressof(available), direction, orientation, enabled, (B*2)(0x5a, 0xc3))
        scratch = (B*66)(*([0xa5]*66))
        output = U(0xa5a5a5a5)
        self.arm.uc.mem_write(self.BASE+56, bytes([negate]))
        self.arm.uc.mem_write(self.BASE+0x4000, struct.pack('<Ii4B', self.BASE+0x3000,
            direction, orientation, enabled, 0x5a, 0xc3))
        self.arm.uc.mem_write(self.BASE+0x5000, b'\xa5'*66)
        self.arm.uc.mem_write(self.BASE+0x6000, b'\xa5'*4)
        before = [bytes(x) for x in (self.condition, context, available, *self.arrays, *arrays)]
        arm_before = bytes(self.arm.uc.mem_read(self.BASE,0x5000))
        rc = self.lib.sf2_condition_keys_eval(C.byref(self.condition), C.byref(context),
            C.byref(scratch,1), 64, C.byref(output))
        arc = self.arm.call(self.arm.symbols['sf2_condition_keys_eval'], self.BASE,
            self.BASE+0x4000, self.BASE+0x5001, 64, self.BASE+0x6000)
        if rc or arc: raise RuntimeError(f'Portable key status {rc}/{arc}')
        if output.value != self.arm.read32(self.BASE+0x6000): raise RuntimeError('Native/ARM11 key result differs')
        if before != [bytes(x) for x in (self.condition, context, available, *self.arrays, *arrays)]:
            raise RuntimeError('Native key predicate mutated input')
        if bytes(self.arm.uc.mem_read(self.BASE,0x5000)) != arm_before:
            raise RuntimeError('ARM11 key predicate mutated input/canary')
        arm_scratch = bytes(self.arm.uc.mem_read(self.BASE+0x5000,66))
        if scratch[0]!=0xa5 or scratch[65]!=0xa5 or arm_scratch[0]!=0xa5 or arm_scratch[65]!=0xa5:
            raise RuntimeError('Key scratch canary changed')
        return output.value

    def mutate(self, rows, operation, direction=0, alias=False):
        native, arrays = self.info(rows, self.BASE+0x7000)
        if alias:
            native.hold = native.tap
            self.arm.uc.mem_write(self.BASE+0x7008, bytes(self.arm.uc.mem_read(self.BASE+0x7000,8)))
        if operation == 'mirror':
            rc = self.lib.sf2_keys_mirror(C.byref(native), direction)
            arc = self.arm.call(self.arm.symbols['sf2_keys_mirror'], self.BASE+0x7000, direction)
        else:
            rc = self.lib.sf2_keys_finalize(C.byref(native))
            arc = self.arm.call(self.arm.symbols['sf2_keys_finalize'], self.BASE+0x7000)
        if rc or arc: raise RuntimeError('Key mutation rejected')
        result = []
        for i, field in enumerate(('tap','hold','release')):
            row = getattr(native, field)
            actual = list((U*row.count).from_address(row.values))
            ptr = self.arm.read32(self.BASE+0x7000+i*8)
            count = self.arm.read32(self.BASE+0x7004+i*8)
            expected = list(struct.unpack('<'+'I'*count,self.arm.uc.mem_read(ptr,count*4))) if count else []
            if expected != actual: raise RuntimeError('Native/ARM11 key mutation differs')
            result.append(actual)
        if native.disjoint != self.arm.read32(self.BASE+0x7018): raise RuntimeError('Key finalize differs')
        return result+[native.disjoint]

    def sanitizers(self, hard):
        binary = temp_path('test-input-keys-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',
            str(self.source),str(ROOT/'engine/tests/test_input_keys.c'),'-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    original, portable = OriginalInputKeys(), Portable(args.hard_float)
    digest = hashlib.sha256()
    counts = dict(source_keys=0, source_children=0, xml_fixtures=0, predicate_cases=0,
                  generated_conditions=0, mirror_cases=0, finalize_cases=0, alias_cases=0)
    source = INPUT/'unpacked/files/assets/animations/moves.xml'
    source_before = sha256(source.read_bytes())
    root,_ = preprocess(ET.parse(source).getroot())
    nodes = root.findall('.//Keys')
    counts['source_keys'] = len(nodes)
    counts['source_children'] = sum(len(node) for node in nodes)
    fixtures = ['<Keys/>', '<Keys><Key Type="Kick"/></Keys>',
        '<Keys><Key Type="Punch" PressType="tap"/></Keys>',
        '<Keys><Key Type="Forward" PressType="Release"/><Key Type="Forward" PressType="Release"/></Keys>',
        '<Keys><Key Type="Forward" PressType="Tap"/><Key Type="Forward" PressType="Hold"/></Keys>',
        '<Keys><Other Type="Kick" PressType="Tap"/></Keys>']
    fixtures += [f'<Keys><Key Type="{key}" PressType="Tap"/></Keys>' for key in KEYS]
    nodes += [ET.fromstring(x) for x in fixtures]
    counts['xml_fixtures'] = len(fixtures)
    rng = random.Random(1938)
    for _ in range(256):
        node = ET.Element('Keys')
        for _ in range(rng.randrange(10)):
            ET.SubElement(node,'Key',Type=rng.choice(list(KEYS)),PressType=rng.choice(('Tap','Hold','Release','')))
        nodes.append(node)
        counts['generated_conditions'] += 1

    def evaluate(available, direction, orientation, enabled, negate):
        expected = original.evaluate(available, direction, orientation, enabled, negate)
        actual = portable.evaluate(available, direction, orientation, enabled, negate)
        if actual != expected:
            raise RuntimeError(f'Key predicate differs: {available}/{direction}/{orientation}/{enabled}/{negate}: {actual}/{expected}')
        counts['predicate_cases'] += 1
        digest.update(json.dumps([available,direction,orientation,enabled,negate,actual],separators=(',',':')).encode())

    for index,node in enumerate(nodes):
        expected = condition_keys(node)
        actual = original.load(node)
        if actual != expected: raise RuntimeError(f'Key XML constructor differs: {ET.tostring(node)}/{actual}/{expected}')
        portable.load(expected)
        digest.update(json.dumps(expected,separators=(',',':')).encode())
        available_cases = [expected[0], expected[1], [[],[],[],0],
            [expected[0][0]+[13],expected[0][1]+[3],expected[0][2]+[14],1],
            [expected[0][0][1:],expected[0][1],expected[0][2],0]]
        for available,(direction,orientation,enabled,negate) in itertools.product(available_cases,
                ((0,0,1,0),(1,0,1,0),(-1,0,1,0),(0,1,1,0),(0,0,0,0),(0,0,1,1),(0,0,0,255))):
            evaluate(available,direction,orientation,enabled,negate)
        if index < 4:
            # Exhaust all raw gate bytes and signed boundary context values.
            for gate in range(256):
                evaluate(expected[index%2],(-0x80000000,-1,0,1,0x7fffffff)[gate%5],gate,gate,gate)
        if (index+1)%200 == 0: print(f'Original key conditions: {index+1}/{len(nodes)}',flush=True)

    # Direct key mutations including raw enum values and same-array aliases.
    for i in range(512):
        rows = [[rng.choice((0,1,2,3,4,5,6,7,8,9,12,13,14,18,0xffffffff)) for _ in range(rng.randrange(12))]
                for _ in range(3)]+[rng.getrandbits(32)]
        alias = i%7 == 0
        for operation in ('mirror','finalize'):
            original.put_info(original.KEYS, rows)
            if alias:
                original.uc.mem_write(original.KEYS+12, bytes(original.uc.mem_read(original.KEYS,12)))
            direction = (-0x80000000,-1,0,1,0x7fffffff)[i%5]
            original.call(0x4a44c258 if operation=='mirror' else 0x4a44c448, original.KEYS, direction)
            expected = original.read_info(original.KEYS)
            actual = portable.mutate(rows,operation,direction,alias)
            if actual!=expected: raise RuntimeError(f'Key {operation} differs: {actual}/{expected}')
            counts[operation+'_cases'] += 1
            counts['alias_cases'] += int(alias)
            digest.update(json.dumps([operation,rows,direction,alias,actual],separators=(',',':')).encode())
    portable.sanitizers(args.hard_float)
    if not all(original.hits.values()) or source_before!=sha256(source.read_bytes()): raise RuntimeError('Missing boundary or source changed')
    paths = ['engine/src/input_keys.c','engine/include/sf2/input_keys.h','engine/tests/test_input_keys.c',
             'tools/verify-input-keys.py','tools/sf2_input_keys_assets.py','tools/sf2_input_keys_oracle.py',
             'tools/sf2_recovery.py','tools/sf2_move_document.py']
    report = dict(status='pass', hard_float=args.hard_float, **counts,
        result_sha256=digest.hexdigest(), original_arm_hit_counts=original.hits,
        arm_boundaries_verified=len(BOUNDARIES), original_functions_stubbed=False,
        source_files_unchanged=True, source_sha256=source_before,
        source_hashes={p.relative_to(ROOT).as_posix():sha256(p.read_bytes())
            for p in (source,INPUT/'ShadowFight2.elf')},
        native_sanitizers='ASan + UBSan passed', arm_elf_sha256=sha256(portable.elf.read_bytes()),
        portable_arm32_layouts=dict(list=8,info=28,condition=60,context=12),
        implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in paths},
        limitations=['Empty std::map headers are a fixture; original enum initializer/tree lookup execute',
            'C receives offline parsed key lists; original XML constructor is verified separately',
            'Input history/time windows, full Move selector/Conditions/Actions, combat and GUI remain open',
            'Not/context gates supplied as current typed fields; no full ModelConditions constructor',
            'Original bounded allocator has no reuse; not a device memory budget'])
    name = 'input-keys'+('-hardfp' if args.hard_float else '')+'-validation.json'
    (ROOT/'build/recovery'/name).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k in (*counts,'result_sha256','status')},indent=2),flush=True)


if __name__ == '__main__': main()
