#!/usr/bin/env python3
"""External _$ binding transport on the same persistent interpreter tree."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import random
import struct
import subprocess
import sys
from pathlib import Path
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_PC,UC_ARM_REG_LR,UC_ARM_REG_SP
from sf2_recovery import ROOT,INPUT,sha256, temp_path
from sf2_persistent_oracle import OriginalPersistent
from sf2_attack_assets import guest_string
spec=importlib.util.spec_from_file_location('persistent_verify',ROOT/'tools/verify-perk-persistent.py')
persistent=importlib.util.module_from_spec(spec);spec.loader.exec_module(persistent)
strings=persistent.strings
class Bindings(C.Structure):
    _fields_=[(k,C.c_void_p) for k in ('query','ordinary','external','query_context','ordinary_context','external_context')]

class OriginalProvider(OriginalPersistent):
    def __init__(self):
        super().__init__()
        self.call(0x4a6dbcc0,0x10070000)
        binding=self.read32(0x100700e4)
        if (self.read32(binding),self.read32(binding+4),self.read32(binding+8))!=(0x10070000,0x4a6da380,0):
            raise RuntimeError('Actual Perk constructor external binding changed')
        if bytes(self.uc.mem_read(0x4a6da380,4))!=struct.pack('<I',0xe12fff1e):
            raise RuntimeError('Perk default provider is not the original BX LR')
    def step_bound(self,variables,external,mode):
        # Modes cover the actual nonvirtual/virtual member invocation and
        # negative this adjustment; absent target/function never calls sink.
        self.uc.mem_write(0x10009008,struct.pack('<I',0xa1b2c3d4))
        record=0x10009300;target=0x10009800;adjust=-8 if mode==4 else 8 if mode==5 else 0
        obj=target-adjust;method=12 if mode==5 else 0x10009500
        if mode==1:obj=0
        if mode==2:method=0
        if mode==6:method=0x4a6da380
        encoded=((adjust<<1)&0xffffffff)|(mode==5)
        self.uc.mem_write(record,struct.pack('<3I',obj,method,encoded))
        self.call(0x4a209004,0x10009000,0 if mode==0 else record)
        self.uc.mem_write(target,struct.pack('<I',0x10009900))
        self.uc.mem_write(0x1000990c,struct.pack('<I',0x10009500))
        calls=[]
        def provider(uc,address,size,context):
            p=uc.reg_read(UC_ARM_REG_R1)
            if uc.reg_read(UC_ARM_REG_R0)!=target or self.read32(p)!=0xa1b2c3d4:
                raise RuntimeError('Original external provider this/context corrupted')
            name=guest_string(self,self.read32(p+4));out=self.read32(p+8)
            calls.append([name,guest_string(self,out)])
            if name in external:
                raw=external[name].encode();location=self.heap;self.heap=(self.heap+len(raw)+16)&~15
                uc.mem_write(location,raw+b'\0');uc.mem_write(out,struct.pack('<3I',location,location+len(raw),location+len(raw)+1))
            uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        hook=self.uc.hook_add(UC_HOOK_CODE,provider,begin=0x10009500,end=0x10009500)
        try:result=super().step(variables)
        finally:self.uc.hook_del(hook)
        return (*result,calls)

class PortableProvider(persistent.PortablePersistent):
    def __init__(self,hard):
        super().__init__(hard)
        self.native.sf2_perk_string_bound_resolve.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
    def step_bound(self,variables,external,mode):
        lookup=dict(variables);trace=[];calls=[];a=self.arm
        def txt(t):return C.string_at(t.data,t.length).decode() if t.length else ''
        def resolve(context,q,buffer,cap,length):
            v=q.contents;name=txt(v.name)
            if v.kind==2:
                ext=context==2
                if ext:calls.append([name,txt(v.value)])
                value=(external if ext else lookup).get(name)
                if value is None:return 1
                raw=value.encode()
                if len(raw)>=cap:return 5
                C.memmove(buffer,raw+b'\0',len(raw)+1);length[0]=len(raw);return 0
            trace.append([name,txt(v.property),[txt(v.arguments[i]) for i in range(v.count)],txt(v.value)]);return 1
        cb=self.callback(resolve);ptr=C.cast(cb,C.c_void_p);active=mode in (3,4,5)
        bindings=Bindings(ptr,ptr,ptr if active else None,None,1,2)
        out=C.create_string_buffer(8192);n=C.c_size_t();work=strings.Workspace(C.addressof(self.scratch),len(self.scratch),2048,32)
        C.memset(self.scratch,0xa5,len(self.scratch))
        status=self.native.sf2_perk_string_run(C.byref(self.program),self.native.sf2_perk_string_bound_resolve,C.byref(bindings),C.byref(work),out,len(out),C.byref(n))
        other_trace=[];other_calls=[]
        def guest_txt(p):
            start,size=struct.unpack('<2I',a.uc.mem_read(p,8));return bytes(a.uc.mem_read(start,size)).decode() if size else ''
        def hook(uc,address,size,context):
            q=uc.reg_read(UC_ARM_REG_R1);name=guest_txt(q+4)
            if a.read32(q)==2:
                ext=uc.reg_read(UC_ARM_REG_R0)==2
                if ext:other_calls.append([name,guest_txt(q+28)])
                value=(external if ext else lookup).get(name)
                result=1
                if value is not None:
                    raw=value.encode();a.uc.mem_write(uc.reg_read(UC_ARM_REG_R2),raw+b'\0')
                    a.uc.mem_write(a.read32(uc.reg_read(UC_ARM_REG_SP)),struct.pack('<I',len(raw)));result=0
            else:
                p=a.read32(q+20);count=a.read32(q+24)
                other_trace.append([name,guest_txt(q+12),[guest_txt(p+8*i) for i in range(count)],guest_txt(q+28)]);result=1
            uc.reg_write(UC_ARM_REG_R0,result);uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
        a.uc.mem_write(0x10407000,struct.pack('<6I',0x10003000,0x10003000,0x10003000 if active else 0,0,1,2))
        a.uc.mem_write(0x10401000,struct.pack('<4I',0x10500000,0x100000,2048,32));a.uc.mem_write(0x10500000,b'\xa5'*0x100000)
        h=a.uc.hook_add(UC_HOOK_CODE,hook,begin=0x10003000,end=0x10003000)
        try:other=a.call(a.symbols['sf2_perk_string_run'],0x10400000,a.symbols['sf2_perk_string_bound_resolve'],0x10407000,0x10401000,0x10403000,8192,0x10406000)
        finally:a.uc.hook_del(h)
        result=out.raw[:n.value].decode();arm=bytes(a.uc.mem_read(0x10403000,a.read32(0x10406000))).decode() if not other else None
        if status or other or result!=arm or trace!=other_trace or calls!=other_calls:
            raise RuntimeError(f'Provider C/ARM differs {status}/{other}: {result}/{arm} {trace}/{other_trace} {calls}/{other_calls}')
        return result,trace,calls
    def sanitizers(self):
        path=temp_path('test-perk-provider-sanitize')
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+self.modules+
            [str(ROOT/'engine/tests/test_perk_provider.c'),'-o',str(path)],check=True)
        subprocess.run([str(path)],check=True)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hard-float',action='store_true');args=p.parse_args()
    source_hash=sha256((INPUT/'ShadowFight2.elf').read_bytes())
    original=OriginalProvider();portable=PortableProvider(args.hard_float);counts=dict(programs=0,evaluations=0,external_calls=0,query_boundaries=0)
    digest=hashlib.sha256()
    rng=random.Random(1938)
    programs=['_$A','_$A+_A','_$A+_$A','?F[_$A/3]*3','?F[?G[_$A]+_$B]','_$','_$$','_A$','"_$A"','?F[_$A,_A].P']
    programs += [rng.choice(['_$A+_$B+_A','?F[_$A/_B]','?F[_$A]*_$B','_$A+_$A+_$B']) for _ in range(100)]
    for expression in programs:
        original.begin(expression);portable.begin(expression)
        for mode,values in [(0,{}),(3,{'_$A':'1/3','_$B':'2','_$':'3','_$$':'4'}),(0,{}),(1,{'_$A':'99'}),(2,{'_$A':'98'}),
            (4,{'_$A':'-7','_$B':'3'}),(6,{'_$A':'123'}),(5,{}),(5,{'_$A':'','_$B':'5'}),(3,{}),(3,{'_$A':'_A','_$B':'2'})]:
            ordinary=[('_A','11'),('_B','3'),('_$A','777'),('_$B','888'),('_$','999'),('_$$','1000'),('_A$','12')]
            expected=original.step_bound(ordinary,values,mode);actual=portable.step_bound(ordinary,values,mode)
            if expected!=actual:raise RuntimeError(f'Provider mismatch {expression!r}/{mode}: {expected}/{actual}')
            counts['evaluations']+=1;counts['external_calls']+=len(expected[2]);counts['query_boundaries']+=len(expected[1])
            digest.update(json.dumps([expression,mode,values,expected]).encode())
        portable.release();counts['programs']+=1
    portable.sanitizers()
    if sha256((INPUT/'ShadowFight2.elf').read_bytes())!=source_hash:raise RuntimeError('Original ELF changed')
    files=['tools/verify-perk-provider.py','tools/verify-perk-persistent.py','tools/sf2_persistent_oracle.py','tools/verify-perk-string.py','tools/sf2_string_oracle.py',
        'tools/sf2_numeric_oracle.py','tools/sf2_perk_assets.py','tools/sf2_recovery.py','engine/src/perk_interpreter.c','engine/include/sf2/perk_interpreter.h',
        'engine/src/perk_numeric.c','engine/include/sf2/perk_numeric.h','engine/tests/test_perk_provider.c','engine/tests/arm_memory.c','engine/tests/arm_text_runtime.c','engine/Makefile']
    files += [p.relative_to(ROOT).as_posix() for p in (ROOT/'engine/include/sf2').glob('*.h')]
    files += [Path(m.__file__).relative_to(ROOT).as_posix() for m in list(sys.modules.values())
        if getattr(m,'__file__',None) and Path(m.__file__).parent==ROOT/'tools']
    files += ['tools/audit-engine-checkpoint.py']
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),arm_float_abi='hardfp' if args.hard_float else 'softfp',
        armv6k_elf_sha256=sha256(portable.path.read_bytes()),native_sanitizers='ASan + UBSan passed',
        source_hashes={'input/marmalade-1.9.38/ShadowFight2.elf':source_hash},
        implementation_sha256={f:sha256((ROOT/f).read_bytes()) for f in files},
        original_execution=['real Perk constructor 4a6dbcc0 selects external callback 4a6da380; actual default body BX LR executes',
            'real persistent parser/evaluator, 4a209544 provider routing and ARM C++ direct/virtual invocation including this adjustment',
            'real ordinary full-key lookup, real RPN/formatting; provider payload name/previous value and interpreter context checked'],
        fixtures=['terminal external providers return explicit name/value maps; query callbacks are pass-through sinks',
            'provider binding absent, null target, null member, direct, adjusted direct, adjusted virtual; table includes conflicting _$ keys'],
        limitations=['default Perk no-op and provider transport/binding lifetime; no ownership or full C++ destructors',
            'callbacks/contexts borrowed, replacement only between runs; no concurrent/reentrant same-tree evaluation',
            'Trigger Events/Conditions, modifier application/rating and ModelObject remain; GUI unchanged'])
    suffix='-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/('perk-provider'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS external provider:',counts,flush=True)
if __name__=='__main__':main()
