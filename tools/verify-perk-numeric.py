#!/usr/bin/env python3
"""Differential executable numeric Perk stages: original ARM, C, ARM11."""
import argparse
import ctypes as C
import hashlib
import json
import math
import os
import random
import struct
import subprocess
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_numeric_assets import compile_numeric, pack_numeric
from sf2_numeric_oracle import OriginalNumeric
from sf2_perk_assets import preprocess, specialize
from verify_perk_runtime_native import Text, Parameter


class Instruction(C.Structure):
    _fields_ = [('op', C.c_uint32), ('input', C.c_uint32), ('literal', C.c_double)]


class Portable:
    def __init__(self, hard):
        self.out = ROOT / 'build/recovery'
        self.flags = [os.environ.get('CC', 'clang'), '-std=c11', '-Wall', '-Wextra', '-Werror',
                      '-Wconversion', '-fno-fast-math', '-ffp-contract=off', '-I', str(ROOT/'engine/include')]
        self.modules = [str(ROOT/'engine/src'/name) for name in ('perk_numeric.c', 'perk.c', 'perk_expression.c')]
        library = temp_path('libsf2-perk-numeric' + ('-hardfp' if hard else '') + '.so')
        subprocess.run(self.flags + ['-O2', '-shared', '-fPIC'] + self.modules + ['-o', str(library)], check=True)
        self.native = C.CDLL(str(library))
        self.native.sf2_perk_numeric_eval.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32,
            C.c_void_p, C.c_uint32, C.c_void_p, C.c_size_t]
        self.native.sf2_perk_numeric_compare.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32]
        self.native.sf2_perk_aspect_number.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p]
        self.native.sf2_perk_player_number.argtypes = [C.c_void_p, C.c_void_p, C.c_uint32,
            C.c_uint32, C.c_uint32, C.c_uint32]
        self.native.sf2_perk_expand_expression.argtypes = [Text, C.c_void_p, C.c_uint32,
            C.c_void_p, C.c_size_t, C.c_void_p, C.c_void_p, C.c_size_t]
        self.arm_path = self.out / ('armv6k/sf2-engine-hardfp.elf' if hard else 'armv6k/sf2-animation-armv6k.elf')
        self.arm = Arm11Reader(self.arm_path)
        self.libm_ulp_differences = []
        self.target_libm_ulp_differences = []

    def evaluate(self, code, inputs=()):
        program = (Instruction * len(code))(*(Instruction(*entry) for entry in code))
        numbers = (C.c_double * len(inputs))(*inputs)
        stack = (C.c_double * 1024)()
        output = C.c_double(123.0)
        status = self.native.sf2_perk_numeric_eval(C.byref(output), program, len(code), numbers,
            len(inputs), stack, 1024)
        self.arm.uc.mem_write(0x10400000, pack_numeric(code))
        if inputs: self.arm.uc.mem_write(0x10410000, struct.pack(f'<{len(inputs)}d', *inputs))
        self.arm.uc.mem_write(0x10420000, struct.pack('<d', 123.0))
        other = self.arm.call(self.arm.symbols['sf2_perk_numeric_eval'], 0x10420000, 0x10400000,
            len(code), 0x10410000, len(inputs), 0x10430000, 1024)
        actual = bytes(output)
        arm = bytes(self.arm.uc.mem_read(0x10420000, 8))
        self.last_arm = arm
        transcendental = any(op in (7, 9) for op, _, _ in code)
        if status != other or not same(actual, arm, transcendental):
            raise RuntimeError(f'native/ARM numeric differs: {status}/{other} {actual.hex()}/{arm.hex()}')
        if actual != arm and transcendental:
            self.libm_ulp_differences.append(ulp_distance(actual, arm))
        return status, actual

    def compare(self, left, right, comparison):
        a, b = C.c_double(left), C.c_double(right)
        result = self.native.sf2_perk_numeric_compare(C.byref(a), C.byref(b), comparison)
        self.arm.uc.mem_write(0x10420000, bytes(a) + bytes(b))
        other = self.arm.call(self.arm.symbols['sf2_perk_numeric_compare'], 0x10420000, 0x10420008, comparison)
        if result != other: raise RuntimeError('native/ARM comparison differs')
        return result

    def aspect(self, argument, settings):
        a = C.c_uint32(argument); s = (C.c_uint32 * 3)(*settings); result = C.c_uint32()
        status = self.native.sf2_perk_aspect_number(C.byref(result), C.byref(a), s)
        self.arm.uc.mem_write(0x10420000, struct.pack('<4I', argument, *settings))
        other = self.arm.call(self.arm.symbols['sf2_perk_aspect_number'], 0x10420020, 0x10420000, 0x10420004)
        if status or other != status or result.value != self.arm.read32(0x10420020):
            raise RuntimeError('native/ARM Aspect differs')
        return result.value

    def player(self, actors, me, enemy, prop):
        source = (C.c_uint32 * (len(actors)*13))(*(v for row in actors for v in row))
        output = (C.c_uint32 * 3)(0xa5a5a5a5, 0xa5a5a5a5, 0xa5a5a5a5)
        status = self.native.sf2_perk_player_number(output, source, len(actors), me, enemy, prop)
        self.arm.uc.mem_write(0x10400000, bytes(source))
        self.arm.uc.mem_write(0x10420000, bytes([0xa5])*12)
        other = self.arm.call(self.arm.symbols['sf2_perk_player_number'], 0x10420000, 0x10400000,
            len(actors), me, enemy, prop)
        if status != other or bytes(output) != bytes(self.arm.uc.mem_read(0x10420000,12)):
            raise RuntimeError('native/ARM player query differs')
        return status, list(output)

    def expand(self, value, pairs):
        keep = []
        def text(s):
            b = s.encode(); buf = C.create_string_buffer(b); keep.append(buf)
            return Text(C.addressof(buf), len(b))
        p = (Parameter * len(pairs))(*(Parameter(text(k), text(v)) for k,v in pairs))
        output = C.create_string_buffer(8192); scratch = C.create_string_buffer(16384); length = C.c_size_t()
        result = self.native.sf2_perk_expand_expression(text(value), p, len(pairs), output, len(output),
            C.byref(length), scratch, len(scratch))
        if result: raise RuntimeError('verified parameter expander failed')
        return output.raw[:length.value].decode()

    def sanitizers(self):
        path = temp_path('test-perk-numeric-sanitize')
        subprocess.run(self.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer'] +
            self.modules + [str(ROOT/'engine/tests/test_perk_numeric.c'), '-o', str(path)], check=True)
        subprocess.run([str(path)], check=True)


def ulp_distance(a, b):
    def ordered(data):
        value = int.from_bytes(data, 'little')
        return (~value & 0xffffffffffffffff) if value >> 63 else value | 0x8000000000000000
    return abs(ordered(a) - ordered(b))


def same(a, b, transcendental=False):
    # Payload/sign of arithmetic NaNs is outside the supported equality claim.
    return a == b or math.isnan(struct.unpack('<d', a)[0]) and math.isnan(struct.unpack('<d', b)[0]) or (
        transcendental and ulp_distance(a, b) <= 4)


def fbits(number): return struct.unpack('<I', struct.pack('<f', number))[0]
def fvalue(bits): return struct.unpack('<f', struct.pack('<I', bits))[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    suffix = '-hardfp' if args.hard_float else ''
    paths = [INPUT/'ShadowFight2.elf'] + [INPUT/'unpacked/files/assets'/s for s in
        ('perks.xml', 'list.xml', 'internalSettings.xml')]
    hashes = {p: sha256(p.read_bytes()) for p in paths}
    native = Portable(args.hard_float)
    original = OriginalNumeric()
    digest = hashlib.sha256()
    counts = dict(source_numeric_attribute_sites=0, source_numeric_expressions=0,
        rpn_fixtures=0, generated_rpn=0, rejected_rpn_fixtures=0, operator_cases=0,
        comparison_cases=0, aspect_cases=0, player_query_cases=0)
    definitions = list(preprocess(ET.parse(paths[1]).getroot()))
    by_name = {n.get('Name'): n for n in definitions}
    corpus = definitions[:]
    listing = ET.parse(paths[2]).getroot().find('Items')
    for item in listing:
        for group in item:
            if group.tag in ('Perks', 'Enchantments'):
                for request in group:
                    if request.get('Name') in by_name:
                        corpus.append(specialize(by_name[request.get('Name')], request)[0])
    expressions = {}
    for node in corpus:
        setting = node.find('Set')
        parameters = list(setting.attrib.items()) if setting is not None else []
        for trigger in node.findall('Trigger'):
            for child in trigger.iter():
                if child is trigger: continue
                for value in child.attrib.values():
                    expanded = native.expand(value, parameters)
                    try: code = compile_numeric(expanded)
                    except ValueError: continue
                    expressions[expanded] = code
                    counts['source_numeric_attribute_sites'] += 1

    def check(expression, code, category):
        original.rewind()
        expected = original.number(expression)
        signature = [(op, struct.pack('<d', literal) if op==0 else b'') for op,_,literal in code]
        if signature != original.rpn_signature():
            raise RuntimeError(f'original/compiler RPN order differs: {expression!r}')
        status, actual = native.evaluate(code)
        transcendental = any(op in (7,9) for op,_,_ in code)
        if status or not same(expected, actual, transcendental):
            raise RuntimeError(f'numeric differs {expression!r}: original={expected.hex()} C={actual.hex()} status={status}')
        if expected != actual and transcendental:
            native.libm_ulp_differences.append(ulp_distance(expected, actual))
        if not same(expected, native.last_arm):
            raise RuntimeError(f'original/ARM RPN differs: {expression!r}')
        if expected != native.last_arm and transcendental:
            native.target_libm_ulp_differences.append(ulp_distance(expected, native.last_arm))
        digest.update(expression.encode() + expected)
        counts[category] += 1

    for expression, code in expressions.items(): check(expression, code, 'source_numeric_expressions')
    fixtures = ['1+2*3', '(1+2)*3', '1/3', '0.1+0.2', '16777217+1', '-2^2', '(-2)^2',
        '2^3^2', '2^3|0', '1|2^3', '1+2|3', '1|2+3', '0|0', '3.9%2.1', '(0-3.9)%2',
        'max(1+2,3/2)', 'max((1+2),(3/2))', 'max(-1,2)', 'sin(-0.5)', 'sin(1+2)',
        '0.0000001', '1.', '1-2-3', '12/3*2', '0-0', '-0', ' 1 + 2 ', '(+2)']
    for expression in fixtures: check(expression, compile_numeric(expression), 'rpn_fixtures')
    for expression in ('.5', '-.5', '1e-7', '1E3', ' -2', '( -2)', '2^-2', '1+-2'):
        original.rewind()
        try: original.number(expression)
        except ValueError: pass
        else: raise RuntimeError(f'original unexpectedly accepted {expression!r}')
        try: compile_numeric(expression)
        except ValueError: pass
        else: raise RuntimeError(f'compiler accepted invalid expression {expression!r}')
        counts['rejected_rpn_fixtures'] += 1
    # Deterministic expressions exercise precedence, associativity and grouping.
    rng = random.Random(1938)
    for _ in range(600):
        a,b,c,d = [str(rng.randrange(1, 25)) for _ in range(4)]
        op1,op2 = rng.choice(['+','-','*','/','%','|']), rng.choice(['+','-','*','/','|'])
        expression = rng.choice([f'{a}{op1}{b}{op2}{c}', f'({a}{op1}{b}){op2}{c}',
            f'max({a}{op1}{b},{c}/{d})', f'sin(({a}-{b})/{c})'])
        check(expression, compile_numeric(expression), 'generated_rpn')

    addresses = {2:0x4a20f488, 3:0x4a20f4e0, 4:0x4a20f538, 5:0x4a20f758,
                 6:0x4a20f590, 7:0x4a20f6cc, 8:0x4a20f600, 9:0x4a20f714, 10:0x4a20f678}
    values = [-math.inf, -2147483649., -2147483648., -3.9, -1., -0., 0., .25, 1., 3.9,
              2147483647., 2147483648., math.inf, math.nan]
    for op,address in addresses.items():
        pairs = [(a,b) for a in values for b in values] if op not in (7,9) else (
            [(a,b) for a in (.125,.5,1.,2.,3.,4.) for b in (-3.,-1.,0.,.5,1.,2.,3.)] if op==7 else
            [(a,0.) for a in (-3.,-1.,-0.,0.,.5,1.,3.)])
        for a,b in pairs:
            if op==5 and b==0.: continue
            if op==6 and (not math.isfinite(b) or not -2147483648 <= b <= 2147483647 or int(b)==0): continue
            original.rewind()
            expected = original.operation(address, [a] if op==9 else [a,b])
            code = [(1,0,0.)] + ([] if op==9 else [(1,1,0.)]) + [(op,0,0.)]
            status,actual = native.evaluate(code, [a,b])
            if status or not same(expected,actual,op in (7,9)):
                raise RuntimeError(f'operator {op}({a},{b}) differs {expected.hex()} != {actual.hex()}')
            if expected != actual and op in (7,9):
                native.libm_ulp_differences.append(ulp_distance(expected,actual))
            if not same(expected,native.last_arm):
                raise RuntimeError('original/ARM numeric operation differs')
            if expected != native.last_arm and op in (7,9):
                native.target_libm_ulp_differences.append(ulp_distance(expected,native.last_arm))
            counts['operator_cases'] += 1; digest.update(struct.pack('<I',op)+expected)
    compare_values = values + [16777216., 16777217., 1.+2.**-25]
    for a in compare_values:
        for b in compare_values:
            for comparison in range(7):
                expected = original.comparison(a,b,comparison)
                actual = native.compare(a,b,comparison)
                if actual != expected: raise RuntimeError('original/C comparison differs')
                counts['comparison_cases'] += 1; digest.update(bytes([actual]))

    for settings in ((100.,2.,1.),(17.,3.25,-.5),(1.,1.,0.)):
        for a in (-300.,-100.,-1.5,-.001,-0.,0.,.001,1.5,100.,300.):
            original.rewind()
            bits,text = original.aspect(str(a), list(map(fbits,settings)))
            actual = native.aspect(fbits(a),list(map(fbits,settings)))
            if bits != actual or text != format(fvalue(actual),'.7f'):
                raise RuntimeError(f'Aspect {a}/{settings} differs {bits:08x}/{actual:08x} {text!r}')
            counts['aspect_cases'] += 1; digest.update(struct.pack('<I',bits)+text.encode())
    properties = ['Health','Pain','Shock','Disarm','StyleGain','Combo','MagicBullet','MagicCharge',
                  'DamageConverter','DefaultPerksAspect','isPlayer','RaidChargeBullet','Unknown']
    for case in range(12):
        actors = []
        for i in range(3):
            actors.append((0xffffffff if i==0 else i-1, 0xffffffff if case%3==0 else (i+1)%3,
                fbits((i+1)/3), fbits(-.25*i), fbits(.5+i), (0xffffffff-case-i)&0xffffffff,
                (case+i)&0xffffffff, fbits(.1*i), fbits(100.+case+i), fbits(2.+i),
                [0,1,0xa5][i], [0xa5,0,1][i], [1,0xa5,0][i]))
        for me in (0,1,2,0xffffffff):
            for enemy in (0,1):
                for prop,name in enumerate(properties,1):
                    original.rewind()
                    expected = original.player(actors,me,enemy,name)
                    status, result = native.player(actors,me,enemy,prop)
                    if status==1:
                        text = 'Enemy' if enemy else 'Me'
                        if result != [0xa5a5a5a5]*3: raise RuntimeError('missing query overwrote result')
                    elif not status:
                        kind,bits,precision = result
                        text = format(fvalue(bits), f'.{precision}f') if kind==2 else str(
                            bits - 0x100000000 if kind==1 and bits>=0x80000000 else bits)
                    else: raise RuntimeError('player query status')
                    if text != expected: raise RuntimeError(f'player {case}/{me}/{enemy}/{name}: {text!r} != {expected!r}')
                    counts['player_query_cases'] += 1; digest.update(text.encode())
    native.sanitizers()
    for p,h in hashes.items():
        if sha256(p.read_bytes()) != h: raise RuntimeError(f'source changed: {p}')
    implementation = ['tools/verify-perk-numeric.py','tools/sf2_numeric_assets.py','tools/sf2_numeric_oracle.py',
        'engine/src/perk_numeric.c','engine/include/sf2/perk_numeric.h','engine/tests/test_perk_numeric.c',
        'engine/src/perk.c','engine/src/perk_expression.c','engine/Makefile','engine/tests/arm_memory.c',
        'engine/include/sf2/perk.h','engine/include/sf2/perk_expression.h',
        'engine/include/sf2/item.h','engine/include/sf2/animation.h','engine/include/sf2/vector.h',
        'tools/verify_perk_runtime_native.py','tools/sf2_perk_assets.py','tools/sf2_recovery.py',
        'tools/sf2_move_document.py','tools/sf2_move_assets.py','tools/sf2_item_data_assets.py',
        'tools/sf2_item_assets.py','tools/sf2_action_assets.py','tools/sf2_attack_assets.py','tools/sf2_interval_assets.py']
    report = dict(status='passed', **counts, result_sha256=digest.hexdigest(),
        libm_comparison=dict(policy='original/ARM exact finite bits; host allows at most 4 binary64 ULP only for tested pow/sin expressions',
            host_observed_differences=len(native.libm_ulp_differences), host_max_observed_ulp=max(native.libm_ulp_differences,default=0),
            original_vs_arm_observed_differences=len(native.target_libm_ulp_differences),
            original_vs_arm_max_observed_ulp=max(native.target_libm_ulp_differences,default=0)),
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in implementation},
        source_files_unchanged=True, armv6k_elf_sha256=sha256(native.arm_path.read_bytes()),
        arm_float_abi='hardfp' if args.hard_float else 'softfp', native_sanitizers='ASan + UBSan passed',
        original_execution=['real RPN parser 4a214614 and evaluator 4a210508; real math functions',
          'numeric comparison primitive 4a209258; caller double->float narrowing reproduced',
          'Aspect 4a6dcae0 including original strtod, Settings getter, pow and fixed-7 formatter',
          'PlayerParameter dispatch 4a6e0360/4a6dd67c; genuine getters, masked health setter/getter and formatting'],
        fixtures=['bounded new/delete arena + zeroed _calloc_r 4a7910ac for genuine newlib dtoa; free does not reclaim memory',
          'Settings Aspect three floats supplied explicitly', 'actor graph/numeric fields explicitly initialized, not full ModelObject constructor',
          'INPUT operands are caller-resolved numeric values, not execution of text queries'],
        limitations=['C executes numeric RPN, raw Aspect arithmetic and typed numeric PlayerParameter reads only',
          'Full 4a20e7dc string/query evaluation and decimal rounding between nested query boundaries remain',
          'PlayerAttribute/Hit/Variable/Coord/CurrentFight/random queries, string comparisons and Trigger Events/Conditions remain',
          'Arithmetic NaNs compared by classification; payload/sign are not guaranteed',
          'Host libm is not bit-identical: host pow/sin expressions allow <=4 ULP; original/ARM target finite results require exact bits on this corpus',
          'C query returns bits/type/precision; original decimal text is compared using host rendering, C runtime formatter remains',
          'Modifiers/rating/full destructor bodies, ModelObject, pose-loop integration, GUI and complete game remain'])
    path = ROOT/'build/recovery'/('perk-numeric'+suffix+'-validation.json')
    path.write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: {counts}',flush=True)


if __name__=='__main__': main()
