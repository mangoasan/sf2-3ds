#!/usr/bin/env python3
"""Differential PlayerAttribute, Variable and CurrentFight handlers."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import struct
import subprocess

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1
from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_query_oracle import OriginalQueries
from verify_perk_runtime_native import Text

spec=importlib.util.spec_from_file_location('perk_string_verify',ROOT/'tools/verify-perk-string.py')
strings=importlib.util.module_from_spec(spec);spec.loader.exec_module(strings)


class Named(C.Structure):
    _fields_=[('name',Text),('bits',C.c_uint32)]
class Actor(C.Structure):
    _fields_=[('attributes',C.c_void_p),('attribute_count',C.c_uint32),('info_present',C.c_uint32),
        ('variables',C.c_void_p),('variable_count',C.c_uint32)]
class Queries(C.Structure):
    _fields_=[('numbers',strings.Numbers),('actors',C.c_void_p),('count',C.c_uint32),
        ('fight_present',C.c_uint32),('fight_type',C.c_uint32)]


class PortableQueries:
    def __init__(self,hard):
        self.flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion',
            '-fno-fast-math','-ffp-contract=off','-I',str(ROOT/'engine/include')]
        self.modules=[str(ROOT/'engine/src'/n) for n in ('perk_queries.c','perk_interpreter.c','perk_numeric.c')]
        library=temp_path('libsf2-perk-queries'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC']+self.modules+['-o',str(library)],check=True)
        self.native=C.CDLL(str(library))
        self.native.sf2_perk_string_eval.argtypes=[Text,C.c_void_p,C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        self.native.sf2_perk_queries_resolve.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        self.path=ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm=Arm11Reader(self.path)
        self.scratch=C.create_string_buffer(1024*1024)
        self.callback=C.CFUNCTYPE(C.c_int,C.c_void_p,C.POINTER(strings.Query),C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t))

    def evaluate(self,expression,actors,extras,me=0,fight_present=1,fight_type=0x15):
        a=self.arm;keep=[];string_pointer=0x10600000
        def text(s):
            raw=s.encode();p=C.create_string_buffer(raw);keep.append(p)
            return Text(C.addressof(p),len(raw))
        def arm_text(s):
            nonlocal string_pointer
            raw=s.encode();p=string_pointer;string_pointer+=len(raw)+1
            a.uc.mem_write(p,raw+b'\0');return p,len(raw)
        def pairs(values,offset):
            source=(Named*len(values))(*(Named(text(k),v) for k,v in values));keep.append(source)
            if values:a.uc.mem_write(offset,b''.join(struct.pack('<3I',*arm_text(k),v) for k,v in values))
            return C.addressof(source),len(values),offset
        extra=(Actor*len(extras))()
        for i,row in enumerate(extras):
            ptr,n,arm_ptr=pairs(row['attributes'],0x10420000+i*0x1000)
            vp,vn,arm_vp=pairs(row['variables'],0x10420800+i*0x1000)
            extra[i]=Actor(ptr,n,row['info_present'],vp,vn)
            a.uc.mem_write(0x10410000+i*20,struct.pack('<5I',arm_ptr,n,row['info_present'],arm_vp,vn))
        numbers=(C.c_uint32*(len(actors)*13))(*(v for row in actors for v in row))
        a.uc.mem_write(0x10400000,bytes(numbers))
        settings=[0x3f800000,0x40000000,0]
        state=Queries(strings.Numbers(C.addressof(numbers),len(actors),me,(C.c_uint32*3)(*settings),1),
            C.addressof(extra),len(extras),fight_present,fight_type)
        a.uc.mem_write(0x10401000,struct.pack('<11I',0x10400000,len(actors),me,*settings,1,
            0x10410000,len(extras),fight_present,fight_type))
        trace=[]
        def decoded(t):return C.string_at(t.data,t.length).decode() if t.length else ''
        def callback(context,q,buffer,capacity,length):
            v=q.contents
            trace.append([decoded(v.name),decoded(v.property),[decoded(v.arguments[i]) for i in range(v.count)],decoded(v.value)])
            return self.native.sf2_perk_queries_resolve(C.byref(state),q,buffer,capacity,length)
        cb=self.callback(callback)
        work=strings.Workspace(C.addressof(self.scratch),len(self.scratch),2048,32)
        source=text(expression);out=C.create_string_buffer(8192);length=C.c_size_t()
        status=self.native.sf2_perk_string_eval(source,cb,None,C.byref(work),out,len(out),C.byref(length))
        other_trace=[]
        def guest_text(p):
            data,n=struct.unpack('<2I',a.uc.mem_read(p,8))
            return bytes(a.uc.mem_read(data,n)).decode() if n else ''
        def observe(uc,address,size,context):
            q=uc.reg_read(UC_ARM_REG_R1);p=a.read32(q+20)
            other_trace.append([guest_text(q+4),guest_text(q+12),[guest_text(p+8*i) for i in range(a.read32(q+24))],guest_text(q+28)])
        a.uc.mem_write(0x10403000,expression.encode()+b'\0')
        a.uc.mem_write(0x10402000,struct.pack('<4I',0x10500000,0x100000,2048,32))
        handle=a.uc.hook_add(UC_HOOK_CODE,observe,begin=a.symbols['sf2_perk_queries_resolve'],end=a.symbols['sf2_perk_queries_resolve'])
        try:other=a.call(a.symbols['sf2_perk_string_eval'],0x10403000,len(expression),a.symbols['sf2_perk_queries_resolve'],
            0x10401000,0x10402000,0x10404000,8192,0x10407000)
        finally:a.uc.hook_del(handle)
        result=out.raw[:length.value].decode()
        arm_result=bytes(a.uc.mem_read(0x10404000,a.read32(0x10407000))).decode() if not other else None
        if status or other or result!=arm_result or trace!=other_trace:
            raise RuntimeError(f'C/ARM query mismatch {expression!r}: {status}/{other}, {result!r}/{arm_result!r}, {trace}/{other_trace}')
        return result,trace

    def sanitizers(self):
        path=temp_path('test-perk-queries-sanitize')
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+
            self.modules+[str(ROOT/'engine/tests/test_perk_queries.c'),'-o',str(path)],check=True)
        subprocess.run([str(path)],check=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true');parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args();native=PortableQueries(args.hard_float);original=OriginalQueries();digest=hashlib.sha256()
    names=original.names
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    bits=strings.fbits
    actors=[(0xffffffff,1,bits(1/3),bits(-.25),bits(.5),0xffffffff,1,bits(.1),bits(100),bits(2),0,1,1),
        (0,0,bits(2/3),bits(.25),bits(1.5),5,0,bits(.7),bits(101),bits(3),0xa5,0,0)]
    extras=[dict(attributes=[(name,(i*123456789-1700000000)&0xffffffff) for i,name in enumerate(names)]+[('HeadDefense',7)],
        info_present=1,variables=[('z',bits(1/3)),('a',bits(-.7)),('Enemy',bits(.125)),('1',bits(-0.)),('zero',0)]),
        dict(attributes=[(name,(2147483647-i*7345667)&0xffffffff) for i,name in enumerate(reversed(names))],
        info_present=1,variables=[('a',bits(.25)),('z',bits(2/3)),('Enemy',bits(-1)),('zero',bits(0))])]
    counts=dict(player_attribute_cases=0,variable_cases=0,current_fight_cases=0,query_boundaries=0,real_variable_map_builds=0)
    def check(expression,category,**kw):
        expected,trace=original.query(expression,actors,extras,**kw)
        actual,other=native.evaluate(expression,actors,extras,**kw)
        if expected!=actual or trace!=other:
            raise RuntimeError(f'original/C query mismatch {expression!r}: {expected!r}/{actual!r}, {trace}/{other}')
        counts[category]+=1;counts['query_boundaries']+=len(trace);counts['real_variable_map_builds']+=len(extras)
        digest.update(json.dumps([expression,expected,trace],ensure_ascii=True).encode())
    for expression,category in [('?PlayerAttribute[Me].HeadDefense','player_attribute_cases'),
        ('?Variable[z]','variable_cases'),('?Variable[missing]','variable_cases'),
        ('?CurrentFight[].isRaid','current_fight_cases')]:check(expression,category)
    if args.smoke:print('PASS query smoke',counts,flush=True);return
    for me in (0,1,0xffffffff):
        for target in ('Me','Enemy','enemy',''):
            for prop in names+['missing','headdefense','']:
                for form in ('?PlayerAttribute[ARG].PROP','?F[?PlayerAttribute[ARG].PROP/3]*3'):
                    check(form.replace('ARG',target).replace('PROP',prop),'player_attribute_cases',me=me)
    extras[0]['info_present']=0
    check('?PlayerAttribute[Me].HeadDefense','player_attribute_cases')
    extras[0]['info_present']=1
    for me in (0,1):
        for key in ('z','a','Enemy','enemy','missing','zero','1','1+0','z,ignored'):
            for form in ('?Variable[KEY]','?F[?Variable[KEY]/3]*3','?Variable[KEY]+?Variable[missing]'):
                check(form.replace('KEY',key),'variable_cases',me=me)
    # Missing actor is defined for PlayerAttribute; Variable's original path
    # dereferences it and is tested only as a safe C refusal in sanitizers.
    for fight in (0,1,0xa5):
        for kind in (0,1,20,21,22,0xffffffff):
            for prop in ('isRaid','israid','unknown',''):
                check('?CurrentFight[Enemy].'+prop,'current_fight_cases',fight_present=fight,fight_type=kind)
    native.sanitizers()
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError(f'Source changed: {p}')
    files=['tools/verify-perk-queries.py','tools/sf2_query_oracle.py','tools/verify-perk-string.py','tools/sf2_string_oracle.py',
        'tools/sf2_numeric_oracle.py','engine/src/perk_queries.c','engine/include/sf2/perk_queries.h',
        'engine/tests/test_perk_queries.c','engine/src/perk_interpreter.c','engine/include/sf2/perk_interpreter.h',
        'engine/src/perk_numeric.c','engine/include/sf2/perk_numeric.h','engine/Makefile','engine/tests/arm_text_runtime.c',
        'engine/tests/arm_memory.c','engine/include/sf2/item.h','engine/include/sf2/animation.h','engine/include/sf2/vector.h',
        'tools/verify_perk_runtime_native.py','tools/sf2_recovery.py','tools/sf2_perk_assets.py','tools/sf2_item_data_assets.py',
        'tools/sf2_item_assets.py','tools/sf2_action_assets.py','tools/sf2_attack_assets.py','tools/sf2_move_document.py',
        'tools/sf2_move_assets.py','tools/sf2_interval_assets.py']
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),source_files_unchanged=True,
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in files},
        armv6k_elf_sha256=sha256(native.path.read_bytes()),arm_float_abi='hardfp' if args.hard_float else 'softfp',native_sanitizers='ASan + UBSan passed',
        original_execution=['real string parser/evaluator and 4a6e0360 dispatcher',
            'real PlayerAttribute 4a6dd40c/4a251d8c including intern matching and signed formatter',
            'real Variable 4a6e0068, actual std::map<string,float> insertion/rebalance 4a3fb0d0 and lookup; map counts unchanged by misses',
            'real CurrentFight 4a6dede0 and Fight/Quest getters 4a40b268/4a40a440/4a2a1734'],
        fixtures=['explicit actor/ModelInfo fields and 16-entry attribute buckets populated from actual interned names',
            'variables stored by genuine original map insert; full actor constructor is not executed',
            'Fight/Quest type explicitly initialized; no full fight or account runtime'],
        limitations=['C reads current decoded attribute/variable snapshots; it does not recompute modifiers',
            'Coord/Hit/random/other queries, Trigger Events/Conditions, modifiers/rating and full destructors remain',
            'Missing Variable actor/argument safely refused in C; unsafe original path is not executed',
            'Full ModelObject/scene ownership, pose-loop integration, GUI and game remain'])
    suffix='-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/('perk-queries'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS query handlers:',counts,flush=True)


if __name__=='__main__':main()
