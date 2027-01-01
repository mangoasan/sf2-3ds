#!/usr/bin/env python3
"""Differential current Hit, RoundParameter, shared PRNG and string membership."""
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
from sf2_context_oracle import OriginalContext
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


class Hit(C.Structure):
    _fields_=[(k,C.c_uint32) for k in ("present","player","enemy","block","critical","shock","damage","base_damage","block_attribute","critical_attribute","block_scale","critical_scale")]+[("defense_attribute",Text),("animations",C.c_void_p),("animation_count",C.c_uint32)]
class Context(C.Structure):
    _fields_=[("queries",Queries),("hit",Hit)]+[(k,C.c_uint32) for k in ("round_number","time_left","time_passed","round_time","random_state")]


class PortableContext:
    def __init__(self,hard):
        self.flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion',
            '-fno-fast-math','-ffp-contract=off','-I',str(ROOT/'engine/include')]
        self.modules=[str(ROOT/'engine/src'/n) for n in ('perk_context.c','perk_queries.c','perk_interpreter.c','perk_numeric.c')]
        library=temp_path('libsf2-perk-context'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC']+self.modules+['-o',str(library)],check=True)
        self.native=C.CDLL(str(library))
        self.native.sf2_perk_string_eval.argtypes=[Text,C.c_void_p,C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        self.native.sf2_perk_context_resolve.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        self.path=ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm=Arm11Reader(self.path)
        self.scratch=C.create_string_buffer(1024*1024)
        self.callback=C.CFUNCTYPE(C.c_int,C.c_void_p,C.POINTER(strings.Query),C.c_void_p,C.c_size_t,C.POINTER(C.c_size_t))

    def evaluate(self,expression,actors,extras,me=0,fight_present=1,fight_type=0x15,context=None):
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
        h=context['hit'];rounds=context['rounds']
        anims=(Text*len(h['animations']))(*(text(v) for v in h['animations']));keep.append(anims)
        hit=Hit(*(h[k]&0xffffffff for k in ('present','player','enemy','block','critical','shock','damage','base_damage','block_attribute','critical_attribute','block_scale','critical_scale')),
            text(h['defense_attribute']),C.addressof(anims),len(anims))
        duration=(rounds[2]*60)&0xffffffff
        state=Context(state,hit,rounds[0],rounds[1],(duration-rounds[1])&0xffffffff,duration,context['seed'])
        self.current_hit=hit
        a.uc.mem_write(0x1040102c,struct.pack('<12I',*(h[k]&0xffffffff for k in ('present','player','enemy','block','critical','shock','damage','base_damage','block_attribute','critical_attribute','block_scale','critical_scale'))))
        if anims:a.uc.mem_write(0x10409000,b''.join(struct.pack('<2I',*arm_text(v)) for v in h['animations']))
        a.uc.mem_write(0x1040105c,struct.pack('<9I',*arm_text(h['defense_attribute']),0x10409000,len(anims),rounds[0],rounds[1],(duration-rounds[1])&0xffffffff,duration,context['seed']))
        trace=[]
        def decoded(t):return C.string_at(t.data,t.length).decode() if t.length else ''
        def callback(context,q,buffer,capacity,length):
            v=q.contents
            trace.append([decoded(v.name),decoded(v.property),[decoded(v.arguments[i]) for i in range(v.count)],decoded(v.value)])
            return self.native.sf2_perk_context_resolve(C.byref(state),q,buffer,capacity,length)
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
        handle=a.uc.hook_add(UC_HOOK_CODE,observe,begin=a.symbols['sf2_perk_context_resolve'],end=a.symbols['sf2_perk_context_resolve'])
        try:other=a.call(a.symbols['sf2_perk_string_eval'],0x10403000,len(expression),a.symbols['sf2_perk_context_resolve'],
            0x10401000,0x10402000,0x10404000,8192,0x10407000)
        finally:a.uc.hook_del(handle)
        result=out.raw[:length.value].decode()
        arm_result=bytes(a.uc.mem_read(0x10404000,a.read32(0x10407000))).decode() if not other else None
        if status or other or result!=arm_result or trace!=other_trace:
            raise RuntimeError(f'C/ARM query mismatch {expression!r}: {status}/{other}, {result!r}/{arm_result!r}, {trace}/{other_trace}')
        if state.random_state!=a.read32(0x1040107c):raise RuntimeError('C/ARM random state mismatch')
        return result,trace,state.random_state

    def sanitizers(self):
        path=temp_path('test-perk-context-sanitize')
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+
            self.modules+[str(ROOT/'engine/tests/test_perk_context.c'),'-o',str(path)],check=True)
        subprocess.run([str(path)],check=True)


def main():
    import random
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true');parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args();native=PortableContext(args.hard_float);original=OriginalContext();digest=hashlib.sha256()
    bits=strings.fbits
    actors=[(0xffffffff,1,bits(1/3),0,0,0,0,0,0,0,0,0,1),(0,0,bits(2/3),0,0,0,0,0,0,0,0,0,0)]
    h=dict(present=1,player=0,enemy=1,block=1,critical=1,shock=0xa5,damage=bits(1/3),base_damage=bits(123.456),
        block_attribute=12345,critical_attribute=-5432,block_scale=bits(.0001),critical_scale=bits(.0001),
        defense_attribute='HeadDefense',animations=['UpperCut','FrontKick','UpperCut'])
    context=dict(hit=h,rounds=[3,1234,99],seed=0x12345678)
    counts=dict(hit_cases=0,round_parameter_cases=0,round_cases=0,uniform_query_cases=0,membership_cases=0,query_boundaries=0,prng_primitive_cases=0,base_damage_bit_cases=0,round_bit_cases=0)
    paths=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/internalSettings.xml']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    def check(expression,category,**kw):
        extras=[dict(attributes=[('BlockDamageFactor',h['block_attribute']&0xffffffff)],variables=[],info_present=1),
                dict(attributes=[('CriticalDamage',h['critical_attribute']&0xffffffff)],variables=[],info_present=1)]
        expected=original.query_context(expression,actors,extras,context,**kw)
        actual=native.evaluate(expression,actors,extras,context=context,**kw)
        if expected!=actual:raise RuntimeError(f'original/C context mismatch {expression!r}: {expected!r}/{actual!r}, context={context}')
        if '.BaseDamage' in expression and original.float_formats:
            out=C.c_uint32()
            native.native.sf2_perk_hit_base.argtypes=[C.c_void_p,C.c_void_p]
            status=native.native.sf2_perk_hit_base(C.byref(native.current_hit),C.byref(out))
            a=native.arm
            other=a.call(a.symbols['sf2_perk_hit_base'],0x1040102c,0x10408000)
            if status or other or original.float_formats!=[out.value] or out.value!=a.read32(0x10408000):
                raise RuntimeError(f'BaseDamage raw bits differ: {original.float_formats}/{out.value}/{a.read32(0x10408000)}')
            counts['base_damage_bit_cases']+=1
        counts[category]+=1;counts['query_boundaries']+=len(expected[1]);digest.update(json.dumps([expression,expected]).encode())
    for e,c in [('?Hit[Me].BaseDamage','hit_cases'),('?Hit[Enemy].Player','hit_cases'),('?Hit[Me].Animations','hit_cases'),
        ('?RoundParameter[].TimePassed','round_parameter_cases'),('?UniformFloatRandom[]+?UniformFloatRandom[]','uniform_query_cases'),
        ('?StringInArray[A|B|A,B]','membership_cases'),('?Round[-1.2345,2,inf]','round_cases')]:check(e,c)
    if args.smoke:print('PASS context smoke',counts,flush=True);return
    for present in (0,1):
        h['present']=present
        for fight in (0,1):
            for me in (0,1,0xffffffff):
                for target in ('Me','Enemy','enemy',''):
                    for prop in ('Player','Block','Critical','Shock','Damage','BaseDamage','DefenseAttribute','Animations','Unknown','block',''):
                        check(f'?Hit[{target}].{prop}','hit_cases',me=me,fight_present=fight)
    h['present']=1
    # Real pow and attribute getter path, not arbitrary precomputed damage.
    for attribute in (-16777217,-12345,-1,0,1,12345,16777217):
        h['block_attribute']=attribute;h['critical_attribute']=-attribute
        h['block_scale']=h['critical_scale']=bits(.000001)
        for block,crit in ((0,0),(1,0),(0,1),(0xa5,0xff)):
            h['block']=block;h['critical']=crit
            for base in (0,0x80000000,bits(1/3),bits(-.7),bits(123456.789)):
                h['base_damage']=base;h['damage']=base
                check('?F[?Hit[Me].BaseDamage/3]*3','hit_cases')
                check('?Hit[Me].Damage','hit_cases')
    h['enemy']=0xffffffff
    check('?Hit[Me].BaseDamage','hit_cases') # critical is ignored with null enemy
    h['enemy']=1;h['block']=h['critical']=0
    for animations in ([],[''],['','A',''],['A|B','A'],['A','A']):
        h['animations']=animations;check('?Hit[Me].Animations','hit_cases')
    for defense in ('','HeadDefense','UnarmedDamage','A|B'):
        h['defense_attribute']=defense;check('?Hit[Me].DefenseAttribute','hit_cases')
    for number in (0,1,2147483647,2147483648,0xffffffff):
        for left,duration in ((0,0),(1,99),(6000,99),(0xffffffff,99),(0x80000000,0x7fffffff)):
            context['rounds']=[number,left,duration]
            for fight in (0,1):
                for prop in ('Number','TimeLeft','TimePassed','RoundTime','number',''):
                    check(f'?RoundParameter[Enemy].{prop}','round_parameter_cases',fight_present=fight)
    rng=random.Random(0x1938)
    for seed in [0,1,0x7fffffff,0x80000000,0xffffffff]+[rng.getrandbits(32) for _ in range(100)]:
        context['seed']=seed
        for expr in ('?UniformFloatRandom[]','?F[?UniformFloatRandom[]/3]*3',
            '?UniformFloatRandom[Enemy].Unknown+?UniformFloatRandom[]'):
            check(expr,'uniform_query_cases')
    for expression in ('','A','A,B','A|B|A,B','||A||B||,B','||,A','A,','A,,B','A,B,C','-1|-2,-2','a|A,A','A|B,C','1|2,1'):
        check('?StringInArray['+expression+']','membership_cases')
    for arg in ('-1.2345','-0.1','-0','0','0.1','1.2345','1/3','abc','1e-7'):
        for digits in (-3,-1,0,1,3,7):
            for mode in ('floor','ceil','trunc','inf','round','unknown'):
                check(f'?Round[{arg},{digits},{mode}]','round_cases')
    for arg in ('','1','1,2','1,2,3,4','1,2,Floor','1,2junk,trunc'):
        check('?Round['+arg+']','round_cases')
    native.native.sf2_perk_round.argtypes=[C.c_void_p,C.c_void_p,C.c_int32,C.c_uint32]
    for input_bits in [0,0x80000000,bits(-1.2345),bits(1.2345),bits(1/3),0x7f800000,0xff800000,0x7fc00001,0x00800000,1,0x7f7fffff]:
        for digits in (-45,-10,-3,0,3,10,45):
            for mode in range(4):
                expected=original.rounding(input_bits,digits,mode)
                value=C.c_uint32(input_bits);out=C.c_uint32()
                status=native.native.sf2_perk_round(C.byref(out),C.byref(value),digits,mode)
                a=native.arm;a.uc.mem_write(0x10408000,struct.pack('<2I',0,input_bits))
                other=a.call(a.symbols['sf2_perk_round'],0x10408000,0x10408004,digits & 0xffffffff,mode)
                results=(expected,out.value,a.read32(0x10408000))
                def canonical(v):return 0x7fc00000 if v&0x7f800000==0x7f800000 and v&0x7fffff else v
                if status or other or len(set(map(canonical,results)))!=1:raise RuntimeError(f'Round bits differ: {input_bits:x}/{digits}/{mode}: {results}')
                counts['round_bit_cases']+=1;digest.update(struct.pack('<3I',input_bits,digits&0xffffffff,expected))
    # Primitive exact binary32 and post-state checks; outer string rounding
    # alone can mask arithmetic differences.
    native.native.sf2_perk_uniform.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p]
    for seed in [0,1,0x7fffffff,0x80000000,0xffffffff]+[rng.getrandbits(32) for _ in range(200)]:
        for scale in (bits(1),bits(-.7),bits(1/3),0,0x80000000,0x00800000):
            expected=original.uniform(seed,scale)
            state=C.c_uint32(seed);factor=C.c_uint32(scale);out=C.c_uint32()
            status=native.native.sf2_perk_uniform(C.byref(state),C.byref(factor),C.byref(out))
            a=native.arm;a.uc.mem_write(0x10408000,struct.pack('<3I',seed,scale,0))
            arm_status=a.call(a.symbols['sf2_perk_uniform'],0x10408000,0x10408004,0x10408008)
            actual=(out.value,state.value);other=(a.read32(0x10408008),a.read32(0x10408000))
            if status or arm_status or expected!=actual or expected!=other:raise RuntimeError(f'PRNG mismatch {seed:x}/{scale:x}: {expected}/{actual}/{other}')
            counts['prng_primitive_cases']+=1;digest.update(struct.pack('<4I',seed,scale,*expected))
    native.sanitizers()
    for p,hsh in hashes.items():
        if sha256(p.read_bytes())!=hsh:raise RuntimeError(f'Source changed: {p}')
    files=['tools/verify-perk-context.py','tools/sf2_context_oracle.py','tools/sf2_query_oracle.py','tools/sf2_string_oracle.py','tools/sf2_numeric_oracle.py',
        'tools/verify-perk-string.py','tools/verify_perk_runtime_native.py','tools/sf2_recovery.py','tools/sf2_perk_assets.py','tools/sf2_item_data_assets.py',
        'tools/sf2_item_assets.py','tools/sf2_action_assets.py','tools/sf2_attack_assets.py','tools/sf2_move_document.py','tools/sf2_move_assets.py','tools/sf2_interval_assets.py',
        'engine/src/perk_context.c','engine/include/sf2/perk_context.h','engine/tests/test_perk_context.c','engine/Makefile','engine/tests/arm_text_runtime.c','engine/tests/arm_memory.c']
    files += ['engine/'+p for p in ('src/perk_queries.c','src/perk_interpreter.c','src/perk_numeric.c','include/sf2/perk_queries.h','include/sf2/perk_interpreter.h','include/sf2/perk_numeric.h','include/sf2/item.h','include/sf2/animation.h','include/sf2/vector.h')]
    report=dict(status='passed',**counts,result_sha256=digest.hexdigest(),source_files_unchanged=True,
        source_hashes={p.relative_to(ROOT).as_posix():hsh for p,hsh in hashes.items()},implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in files},
        armv6k_elf_sha256=sha256(native.path.read_bytes()),arm_float_abi='hardfp' if args.hard_float else 'softfp',native_sanitizers='ASan + UBSan passed',
        original_execution=['real string parser/evaluator, dispatcher and all Hit branches including actual attribute lookup/pow/formatters',
            'real Fight RoundParameter getters and masked int read; frame duration is settings seconds * 60',
            'real two-step LCG and float PRNG wrapper; exact primitive bits and shared state checked',
            'real StringInArray split and exact matching',
            'real Round handler 4a6df8e8 including actual mode map, float conversion, all four numeric primitives and formatters'],
        fixtures=['explicit current Hit/actor/Fight fields, real interned attribute buckets',
            'explicit block/critical settings and current round timer; full constructors are not executed'],
        limitations=['C consumes decoded Hit attribute/Fight getter snapshots; no complete actor, modifiers or damage application',
            'Coord, RandomAspect and other handlers remain; persistent interpreter is covered by a separate report',
            'Overflowing Round precision text safely refused; arbitrary malformed text is not claimed; arithmetic NaN payload not guaranteed',
            'Trigger Events/Conditions, modifier payloads/application, rating, full destructors and ModelObject remain',
            'No new GUI run; new modules are not connected to lab'])
    suffix='-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/('perk-context'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS context handlers:',counts,flush=True)


if __name__=='__main__':main()
