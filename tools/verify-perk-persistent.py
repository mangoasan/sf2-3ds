#!/usr/bin/env python3
"""Persistent Perk tree, variable disappearance, repeated decimal boundaries."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import random
import re
import struct
import subprocess
import xml.etree.ElementTree as ET
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_SP, UC_ARM_REG_PC, UC_ARM_REG_LR
from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_persistent_oracle import OriginalPersistent
from verify_perk_runtime_native import Text

spec=importlib.util.spec_from_file_location('string_verify',ROOT/'tools/verify-perk-string.py')
strings=importlib.util.module_from_spec(spec);spec.loader.exec_module(strings)


class Program(C.Structure):
    _fields_=[('root',C.c_void_p),('capacity',C.c_size_t),('depth',C.c_uint32)]


class PortablePersistent(strings.PortableStrings):
    def __init__(self,hard):
        super().__init__(hard)
        self.storage=C.create_string_buffer(1024*1024)
        self.native.sf2_perk_string_compile.argtypes=[C.c_void_p,Text,C.c_void_p]
        self.native.sf2_perk_string_run.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        self.native.sf2_perk_string_release.argtypes=[C.c_void_p]

    def begin(self,expression):
        self.program=Program();source=C.create_string_buffer(expression.encode())
        work=strings.Workspace(C.addressof(self.storage),len(self.storage),2048,32)
        status=self.native.sf2_perk_string_compile(C.byref(self.program),Text(C.addressof(source),len(expression)),C.byref(work))
        a=self.arm;a.uc.mem_write(0x10402000,expression.encode()+b'\0')
        a.uc.mem_write(0x10401100,struct.pack('<4I',0x10700000,0x100000,2048,32))
        other=a.call(a.symbols['sf2_perk_string_compile'],0x10400000,0x10402000,len(expression),0x10401100)
        if status or other:raise RuntimeError(f'compile failed {expression!r}: {status}/{other}')
        # Source is no longer alive. Both compile functions must have copied it.
        C.memset(source,0xa5,len(source));a.uc.mem_write(0x10402000,b'X'*len(expression)+b'\0')

    def step(self,variables):
        lookup=dict(variables);trace=[]
        def text(t):return C.string_at(t.data,t.length).decode() if t.length else ''
        def callback(context,q,buffer,capacity,length):
            v=q.contents
            if v.kind==2:
                result=lookup.get(text(v.name))
                if result is None:return 1
                raw=result.encode();C.memmove(buffer,raw+b'\0',len(raw)+1);length[0]=len(raw);return 0
            trace.append([text(v.name),text(v.property),[text(v.arguments[i]) for i in range(v.count)],text(v.value)])
            return 1
        cb=self.callback(callback);out=C.create_string_buffer(8192);n=C.c_size_t()
        work=strings.Workspace(C.addressof(self.scratch),len(self.scratch),2048,32)
        # Scratch must be reusable and may contain arbitrary old bytes.
        C.memset(self.scratch,0xa5,len(self.scratch))
        status=self.native.sf2_perk_string_run(C.byref(self.program),cb,None,C.byref(work),out,len(out),C.byref(n))
        a=self.arm;other_trace=[]
        def guest_text(p):
            start,length=struct.unpack('<2I',a.uc.mem_read(p,8))
            return bytes(a.uc.mem_read(start,length)).decode() if length else ''
        def hook(uc,address,size,context):
            q=uc.reg_read(UC_ARM_REG_R1);name=guest_text(q+4)
            if a.read32(q)==2:
                result=lookup.get(name)
                if result is None:status=1
                else:
                    raw=result.encode();a.uc.mem_write(uc.reg_read(UC_ARM_REG_R2),raw+b'\0')
                    a.uc.mem_write(a.read32(uc.reg_read(UC_ARM_REG_SP)),struct.pack('<I',len(raw)));status=0
            else:
                p=a.read32(q+20);count=a.read32(q+24)
                other_trace.append([name,guest_text(q+12),[guest_text(p+8*i) for i in range(count)],guest_text(q+28)])
                status=1
            uc.reg_write(UC_ARM_REG_R0,status);uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        a.uc.mem_write(0x10401000,struct.pack('<4I',0x10500000,0x100000,2048,32))
        a.uc.mem_write(0x10500000,b'\xa5'*0x100000)
        handle=a.uc.hook_add(UC_HOOK_CODE,hook,begin=0x10003000,end=0x10003000)
        try:other=a.call(a.symbols['sf2_perk_string_run'],0x10400000,0x10003000,0,0x10401000,0x10403000,8192,0x10406000)
        finally:a.uc.hook_del(handle)
        result=out.raw[:n.value].decode()
        arm_result=bytes(a.uc.mem_read(0x10403000,a.read32(0x10406000))).decode() if not other else None
        if status or other or result!=arm_result or trace!=other_trace:raise RuntimeError(f'persistent C/ARM mismatch: {status}/{other}: {result!r}/{arm_result!r}; {trace}/{other_trace}')
        return result,trace

    def release(self):
        self.native.sf2_perk_string_release(C.byref(self.program))
        self.arm.call(self.arm.symbols['sf2_perk_string_release'],0x10400000)
        if self.program.root or self.program.capacity or self.program.depth or bytes(self.arm.uc.mem_read(0x10400000,12))!=bytes(12):
            raise RuntimeError('release did not invalidate program')

    def sanitizers(self):
        path=temp_path('test-perk-persistent-sanitize')
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+
            self.modules+[str(ROOT/'engine/tests/test_perk_persistent.c'),'-o',str(path)],check=True)
        subprocess.run([str(path)],check=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true');parser.add_argument('--smoke',action='store_true');args=parser.parse_args()
    original=OriginalPersistent();native=PortablePersistent(args.hard_float);digest=hashlib.sha256()
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/perks.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    counts=dict(programs=0,evaluations=0,query_boundaries=0,source_expressions=0,generated_programs=0)
    def check(expression,sequence,category=None):
        original.begin(expression);native.begin(expression)
        for variables in sequence:
            expected=original.step(variables);actual=native.step(variables)
            if expected!=actual:raise RuntimeError(f'Persistent original/C mismatch {expression!r} {variables}: {expected}/{actual}')
            counts['evaluations']+=1;counts['query_boundaries']+=len(expected[1]);digest.update(json.dumps([expression,variables,expected]).encode())
        native.release();counts['programs']+=1
        if category:counts[category]+=1
    steps=[[],[('_A','1/3'),('_B','2')],[],[('_B','7')],[('_A','')],[],[('_A','_B'),('_B','2')],[],[('_A','-0.123456789'),('_B','3')],[]]
    for expr in ('_A','_A+_B','?F[_A]*3','?F[?G[_A]*_B]','_A+_A','?_A[_A].P','"_A"','?F[_A,].P','_A%3'):
        check(expr,steps)
    if args.smoke:print('PASS persistent smoke',counts,flush=True);return
    source=sorted({v for n in ET.parse(paths[1]).getroot().iter() for v in n.attrib.values() if '_' in v and ('?' in v or v.startswith('_'))})
    for expr in source:
        names=sorted(set(re.findall(r'_[A-Za-z][A-Za-z0-9_]*',expr)))
        if not names:continue
        check(expr,[[],[(k,str(i+1)) for i,k in enumerate(names)],[],[(k,'0.125') for k in names[::2]],[],[(k,'') for k in names],[]],'source_expressions')
    rng=random.Random(1938)
    for i in range(100):
        expr=rng.choice(['?F[_A/3]*_B','?F[?G[_A]*_B]+_A','_A+_B+_A','?F[_A,_B].P','max(_A,_B)'])
        sequence=[]
        for j in range(8):
            sequence.append([(name,str(rng.randrange(1,50))) for name in ('_A','_B') if rng.randrange(3)])
        check(expr,sequence,'generated_programs')
    native.sanitizers()
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError(f'Source changed {p}')
    files=['tools/verify-perk-persistent.py','tools/sf2_persistent_oracle.py','tools/verify-perk-string.py','tools/sf2_string_oracle.py','tools/sf2_numeric_oracle.py',
        'tools/sf2_perk_assets.py','tools/sf2_item_assets.py','tools/sf2_item_data_assets.py','tools/sf2_action_assets.py','tools/sf2_attack_assets.py',
        'tools/sf2_move_assets.py','tools/sf2_move_document.py','tools/sf2_interval_assets.py','tools/sf2_recovery.py','tools/verify_perk_runtime_native.py',
        'engine/src/perk_interpreter.c','engine/include/sf2/perk_interpreter.h','engine/src/perk_numeric.c','engine/include/sf2/perk_numeric.h',
        'engine/src/perk.c','engine/src/perk_expression.c','engine/include/sf2/perk.h','engine/include/sf2/perk_expression.h',
        'engine/include/sf2/item.h','engine/include/sf2/animation.h','engine/include/sf2/vector.h','engine/tests/test_perk_persistent.c',
        'engine/tests/arm_text_runtime.c','engine/tests/arm_memory.c','engine/Makefile']
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),native_sanitizers='ASan + UBSan passed',source_files_unchanged=True,
        source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in files},
        armv6k_elf_sha256=sha256(native.path.read_bytes()),arm_float_abi='hardfp' if args.hard_float else 'softfp',
        original_execution=['same genuine parsed interpreter reused, real variable lookup 4a209544 and repeated 4a20e7dc/4a20e508',
            'real RPN and formatters; query callbacks are pass-through sinks in this report'],
        fixtures=['variable table replaced with explicit current full-key/value snapshots between evaluations',
            'no original parser/variable getter/math/formatter interception; query bodies are not claimed'],
        limitations=['ASCII subset; no _$ external variable provider lifecycle or concurrent/reentrant evaluation',
            'caller-owned C tree storage is explicitly released, not full C++ Perk/Trigger destructor bodies',
            'Coord/RandomAspect and other handlers, Trigger Events/Conditions, modifiers, rating and ModelObject remain',
            'No new GUI run; new APIs not connected to lab'])
    suffix='-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/('perk-persistent'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS persistent interpreter:',counts,flush=True)


if __name__=='__main__':main()
