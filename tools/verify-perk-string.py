#!/usr/bin/env python3
"""String Perk interpreter: real original ARM, native C, ARM11, query traces."""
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

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_PC, UC_ARM_REG_LR
from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_string_oracle import OriginalStrings
from sf2_perk_assets import preprocess, specialize
from verify_perk_runtime_native import Text, Parameter


class Query(C.Structure):
    _fields_=[('kind',C.c_uint32),('name',Text),('property',Text),('arguments',C.POINTER(Text)),
              ('count',C.c_uint32),('value',Text)]
class Workspace(C.Structure):
    _fields_=[('scratch',C.c_void_p),('size',C.c_size_t),('query_capacity',C.c_size_t),('depth',C.c_uint32)]
class Numbers(C.Structure):
    _fields_=[('actors',C.c_void_p),('count',C.c_uint32),('me',C.c_uint32),
              ('settings',C.c_uint32*3),('defined',C.c_uint32)]


class PortableStrings:
    def __init__(self,hard):
        self.flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion',
            '-fno-fast-math','-ffp-contract=off','-I',str(ROOT/'engine/include')]
        self.modules=[str(ROOT/'engine/src'/n) for n in ('perk_interpreter.c','perk_numeric.c','perk.c','perk_expression.c')]
        library=temp_path('libsf2-perk-string'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC']+self.modules+['-o',str(library)],check=True)
        self.native=C.CDLL(str(library))
        self.native.sf2_perk_string_eval.argtypes=[Text,C.c_void_p,C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        self.native.sf2_perk_string_numbers.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        self.native.sf2_perk_format_number.argtypes=[C.c_void_p,C.c_int32,C.c_void_p,C.c_size_t,C.c_void_p]
        self.native.sf2_perk_expand_expression.argtypes=[Text,C.c_void_p,C.c_uint32,C.c_void_p,C.c_size_t,C.c_void_p,C.c_void_p,C.c_size_t]
        self.path=ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm=Arm11Reader(self.path)
        self.scratch=C.create_string_buffer(1024*1024)
        self.callback=C.CFUNCTYPE(C.c_int,C.c_void_p,C.POINTER(Query),C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t))

    def expand(self,value,pairs):
        keep=[]
        def text(s):
            b=s.encode();p=C.create_string_buffer(b);keep.append(p);return Text(C.addressof(p),len(b))
        params=(Parameter*len(pairs))(*(Parameter(text(k),text(v)) for k,v in pairs))
        out=C.create_string_buffer(8192);scratch=C.create_string_buffer(16384);length=C.c_size_t()
        status=self.native.sf2_perk_expand_expression(text(value),params,len(pairs),out,len(out),C.byref(length),scratch,len(scratch))
        if status:raise RuntimeError(f'parameter expansion failed: {value!r}/{status}')
        return out.raw[:length.value].decode()

    def evaluate(self,expression,actors=(),me=0xffffffff,settings=(0x3f800000,0x40000000,0),real_handlers=False,variables=()):
        data=expression.encode();source=C.create_string_buffer(data)
        rows=(C.c_uint32*(len(actors)*13))(*(v for row in actors for v in row))
        numbers=Numbers(C.addressof(rows),len(actors),me,(C.c_uint32*3)(*settings),1)
        work=Workspace(C.addressof(self.scratch),len(self.scratch),2048,32)
        out=C.create_string_buffer(8192);length=C.c_size_t()
        trace=[];lookup=dict(variables)
        def text(t):return C.string_at(t.data,t.length).decode() if t.length else ''
        def callback(context,q,buffer,capacity,result_length):
            query=q.contents
            if query.kind==2:
                value=lookup.get(text(query.name))
                if value is None:return 1
                raw=value.encode()
                if len(raw)>=capacity:return 5
                C.memmove(buffer,raw+b'\0',len(raw)+1);result_length[0]=len(raw);return 0
            trace.append([text(query.name),text(query.property),[text(query.arguments[i]) for i in range(query.count)],text(query.value)])
            return self.native.sf2_perk_string_numbers(C.byref(numbers),q,buffer,capacity,result_length) if real_handlers else 1
        cb=self.callback(callback)
        status=self.native.sf2_perk_string_eval(Text(C.addressof(source),len(data)),cb,None,C.byref(work),out,len(out),C.byref(length))
        a=self.arm
        a.uc.mem_write(0x10400000,data+b'\0')
        a.uc.mem_write(0x10401000,struct.pack('<4I',0x10500000,0x100000,2048,32))
        if actors:a.uc.mem_write(0x10410000,bytes(rows))
        a.uc.mem_write(0x10402000,struct.pack('<7I',0x10410000,len(actors),me,*settings,1))
        other_trace=[]
        def guest_text(p):
            start,n=struct.unpack('<2I',a.uc.mem_read(p,8))
            return bytes(a.uc.mem_read(start,n)).decode() if n else ''
        def hook(uc,address,size,context):
            q=uc.reg_read(UC_ARM_REG_R1)
            name=guest_text(q+4)
            if a.read32(q)==2:
                value=lookup.get(name)
                if value is None:result=1
                else:
                    raw=value.encode();out_ptr=uc.reg_read(UC_ARM_REG_R2)
                    a.uc.mem_write(out_ptr,raw+b'\0')
                    result_ptr=a.read32(uc.reg_read(UC_ARM_REG_SP))
                    a.uc.mem_write(result_ptr,struct.pack('<I',len(raw)));result=0
                uc.reg_write(UC_ARM_REG_R0,result);uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR));return
            args=a.read32(q+20);count=a.read32(q+24)
            other_trace.append([name,guest_text(q+12),[guest_text(args+8*i) for i in range(count)],guest_text(q+28)])
            if real_handlers:uc.reg_write(UC_ARM_REG_PC,a.symbols['sf2_perk_string_numbers'])
            else:uc.reg_write(UC_ARM_REG_R0,1);uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        handle=a.uc.hook_add(UC_HOOK_CODE,hook,begin=0x10003000,end=0x10003000)
        try:
            other=a.call(a.symbols['sf2_perk_string_eval'],0x10400000,len(data),0x10003000,0x10402000,
                0x10401000,0x10403000,8192,0x10406000)
        finally:a.uc.hook_del(handle)
        actual=out.raw[:length.value].decode()
        arm_length=a.read32(0x10406000)
        arm_value=bytes(a.uc.mem_read(0x10403000,arm_length)).decode() if not other else None
        if status or other or actual!=arm_value or trace!=other_trace:
            raise RuntimeError(f'C/ARM string differs: {expression!r}: status {status}/{other}; {actual!r}/{arm_value!r}; traces {trace}/{other_trace}')
        return actual,trace

    def format(self,value,precision):
        v=C.c_double(value);out=C.create_string_buffer(512);length=C.c_size_t()
        status=self.native.sf2_perk_format_number(C.byref(v),precision,out,len(out),C.byref(length))
        self.arm.uc.mem_write(0x10400000,bytes(v))
        other=self.arm.call(self.arm.symbols['sf2_perk_format_number'],0x10400000,precision,0x10403000,512,0x10406000)
        a=out.raw[:length.value].decode()
        b=bytes(self.arm.uc.mem_read(0x10403000,self.arm.read32(0x10406000))).decode()
        if status or other or a!=b:raise RuntimeError(f'formatter C/ARM differs: {value}/{precision}: {a!r}/{b!r}')
        return a

    def sanitizers(self):
        path=temp_path('test-perk-string-sanitize')
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+
            self.modules+[str(ROOT/'engine/tests/test_perk_interpreter.c'),'-o',str(path)],check=True)
        subprocess.run([str(path)],check=True)


def fbits(n):return struct.unpack('<I',struct.pack('<f',n))[0]


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true')
    parser.add_argument('--smoke',action='store_true');args=parser.parse_args()
    paths=[INPUT/'ShadowFight2.elf']+[INPUT/'unpacked/files/assets'/s for s in ('perks.xml','list.xml','internalSettings.xml')]
    hashes={p:sha256(p.read_bytes()) for p in paths}
    native=PortableStrings(args.hard_float);original=OriginalStrings();digest=hashlib.sha256()
    counts=dict(source_attribute_sites=0,source_expressions=0,string_fixtures=0,generated=0,real_query_cases=0,query_boundaries=0,formatter_cases=0)
    def check(expression,category,**kwargs):
        expected,trace=original.evaluate(expression,**kwargs)
        actual,other=native.evaluate(expression,**kwargs)
        if actual!=expected or trace!=other:
            raise RuntimeError(f'original/C string differs: {expression!r}: {expected!r}/{actual!r}; traces {trace}/{other}')
        counts[category]+=1;counts['query_boundaries']+=len(trace)
        digest.update(json.dumps([expression,expected,trace],ensure_ascii=True).encode())
    fixtures=['','A,',',A,',',',',,,','A,,B','A,,',',A','1,,2','?F[A,]','?F[,]','1/3','-1/3','1+2','max(1+2,3/2)','max((1+2),(3/2))','sin(-0.5)',
        '"a b"','.5','1e-7','0.000000123456789','1000000','100000','?Foo[1/3].X',
        '?Foo[1+2,3/2].X','?Foo[?Bar[1/3]*3].X','?Foo[1/3]*3','"X"+"Y"','1,2','1,,2',',1,',
        'Me',' -2','A+B','?No[4].x+1','_A+_B','"_A"','?F[].P','?F["a,b"].P','?F[1].P_1+2',
        '?F[1].P<2','2%3','?F[1%3].p','?F[1].P==2','?F[?G[0.0000001]]','?F[1/3]+?F[1/3]']
    for value in fixtures:check(value,'string_fixtures')
    for value in ['_A+_B','_A*2','_A+_A','?_A[_A].P','_A']:
        check(value,'string_fixtures',variables=[('_A','_B'),('_B','2')])
    if args.smoke:print('PASS smoke:',counts);return
    definitions=list(preprocess(ET.parse(paths[1]).getroot()));by_name={n.get('Name'):n for n in definitions}
    corpus=definitions[:]
    for item in ET.parse(paths[2]).getroot().find('Items'):
        for group in item:
            if group.tag in ('Perks','Enchantments'):
                for request in group:
                    if request.get('Name') in by_name:corpus.append(specialize(by_name[request.get('Name')],request)[0])
    expressions=set()
    for node in corpus:
        setting=node.find('Set');params=list(setting.attrib.items()) if setting is not None else []
        for trigger in node.findall('Trigger'):
            for child in trigger.iter():
                if child is trigger:continue
                for value in child.attrib.values():
                    expressions.add(native.expand(value,params));counts['source_attribute_sites']+=1
    for expression in sorted(expressions):check(expression,'source_expressions')
    print('Source strings matched:',counts['source_expressions'],'from',counts['source_attribute_sites'],'sites',flush=True)
    rng=random.Random(1938)
    for _ in range(250):
        a,b,c=[rng.randrange(1,25) for _ in range(3)]
        value=rng.choice([f'?F[{a}/{b}]*{c}',f'?F[?G[{a}/{b}]*{c}]',
            f'?F[{a}+{b},{c}/3].P+?G[{a}-{c}]',f'sin(?F[{a}/{b}])+{c}',
            f'?F[?G[?H[{a}/{b}]]]+{c}',f'?F[{a}/3],?G[{b}/7]'])
        check(value,'generated')
    actors=[(0xffffffff,1,fbits(1/3),fbits(-.25),fbits(.5),0xffffffff,1,fbits(.1),fbits(100),fbits(2),0,1,1),
            (0,0,fbits(2/3),fbits(.25),fbits(1.5),5,0,fbits(.7),fbits(101),fbits(3),0xa5,0,0)]
    properties=['Health','Pain','Shock','Disarm','StyleGain','Combo','MagicBullet','MagicCharge',
        'DamageConverter','DefaultPerksAspect','isPlayer','RaidChargeBullet','Unknown']
    for me in (0,1,0xffffffff):
        for target in ('Me','Enemy','enemy',''):
            for prop in properties:
                for form in ('?PlayerParameter[ARG].PROP','?F[?PlayerParameter[ARG].PROP/3]*3'):
                    check(form.replace('ARG',target).replace('PROP',prop),'real_query_cases',actors=actors,me=me,real_handlers=True)
    for settings in [(fbits(2),fbits(3),fbits(-1)),(fbits(.5),fbits(1.5),fbits(-2))]:
        for value in ['-3','-0.25','0','0.3333333333333333','1/3','?Aspect[1/3]','?F[1/3]*3']:
            for form in ('?Aspect[ARG]','?F[?Aspect[ARG]]','?Aspect[?Aspect[ARG]]','?Aspect[ARG]*3'):
                check(form.replace('ARG',value),'real_query_cases',settings=settings,real_handlers=True)
    values=[0.,-0.,1/3,-1/3,math.inf,-math.inf,math.nan,1e-7,1e-4,1e5,1e6,999999.5,
        1.234565,1.234575,16777217.,2.**-149,1.7976931348623157e308,5e-324]
    values += [struct.unpack('<d',rng.getrandbits(64).to_bytes(8,'little'))[0] for _ in range(100)]
    for value in values:
        for precision in (-1,7,16):
            if precision>=0:
                try:value32=struct.unpack('<f',struct.pack('<f',value))[0]
                except OverflowError:value32=math.copysign(math.inf,value)
            else:value32=value
            expected=original.format(value32,precision);actual=native.format(value32,precision)
            if expected!=actual:raise RuntimeError(f'original formatter differs: {value32}/{precision}: {expected!r}/{actual!r}')
            counts['formatter_cases']+=1;digest.update(expected.encode())
    print('Query/formatter comparisons matched:',counts,flush=True)
    native.sanitizers()
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError(f'source changed: {p}')
    implementation=['tools/verify-perk-string.py','tools/sf2_string_oracle.py','tools/sf2_numeric_oracle.py',
        'engine/src/perk_interpreter.c','engine/include/sf2/perk_interpreter.h','engine/tests/test_perk_interpreter.c',
        'engine/tests/arm_text_runtime.c','engine/src/perk_numeric.c','engine/include/sf2/perk_numeric.h',
        'engine/src/perk.c','engine/src/perk_expression.c','engine/Makefile','engine/tests/arm_memory.c',
        'engine/include/sf2/perk.h','engine/include/sf2/perk_expression.h','engine/include/sf2/item.h',
        'engine/include/sf2/animation.h','engine/include/sf2/vector.h','tools/verify_perk_runtime_native.py',
        'tools/sf2_perk_assets.py','tools/sf2_recovery.py','tools/sf2_move_document.py','tools/sf2_move_assets.py',
        'tools/sf2_item_data_assets.py','tools/sf2_item_assets.py','tools/sf2_action_assets.py','tools/sf2_attack_assets.py',
        'tools/sf2_interval_assets.py']
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),source_files_unchanged=True,
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in implementation},
        armv6k_elf_sha256=sha256(native.path.read_bytes()),arm_float_abi='hardfp' if args.hard_float else 'softfp',
        native_sanitizers='ASan + UBSan passed',
        original_execution=['real 4a208c78/4a20c18c parser and 4a20e7dc/4a20e508 evaluator',
            'real RPN parser/evaluator, strtod, default-6 formatter and intermediate comma/rounding boundaries',
            'real Aspect and numeric PlayerParameter dispatcher/getters/formatters in dedicated real-handler cases'],
        fixtures=['bounded original new/delete arena and zeroed _calloc_r; free does not reclaim',
            'source corpus and generated core cases use a pass-through query sink; query bodies are not claimed by these cases',
            'real-handler cases explicitly initialize actor snapshots, masked health and Aspect settings',
            'target ELF uses genuine SDK libc strtod/snprintf with bounded 1 MiB test heap and single-thread reent/locks; I/O traps'],
        limitations=['ASCII checked grammar; malformed queries, backslashes/non-ASCII, depth/capacity failures are rejected',
            'not persistent C++ interpreter objects or runtime destructors; resolver side effects cannot be rolled back',
            'PlayerAttribute/Hit/Variable/Coord/CurrentFight/random and other handlers remain',
            'Events/Conditions, modifiers, rating, full ModelObject and pose-loop event integration remain',
            'GUI lab does not link this module; stage 2 and full game remain open'])
    suffix='-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/('perk-string'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS:',counts,flush=True)


if __name__=='__main__':main()
