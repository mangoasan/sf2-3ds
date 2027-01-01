#!/usr/bin/env python3
"""Remaining Perk queries against real dispatcher/Position/PRNG bodies."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import random
import struct
import subprocess
import sys
from pathlib import Path
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R1
from sf2_recovery import ROOT,INPUT,sha256, temp_path
from sf2_handler_oracle import OriginalHandlers
from sf2_recovery import read_skeleton
from verify_perk_runtime_native import Text

spec=importlib.util.spec_from_file_location('context_verify',ROOT/'tools/verify-perk-context.py')
ctx=importlib.util.module_from_spec(spec);spec.loader.exec_module(ctx)
strings=ctx.strings
U=C.c_uint32
class Node(C.Structure):_fields_=[('name',Text),('position',U*3)]
class Scene(C.Structure):_fields_=[('nodes',C.c_void_p),('count',U),('cached_node',U),('cached_name',Text),('center',U*3)]
class Record(C.Structure):_fields_=[('wall',U*4),('scene_actor',U),('pivot_actor',U),('pivot_node',U)]
class Actor(C.Structure):_fields_=[('scene',Scene),('positions',Record*3),('facing',C.c_int32*3),('wall_offset_facing',C.c_int32),('style',Text),('child_position',U)]
class Entry(C.Structure):_fields_=[('level',C.c_int32),('maximum',C.c_int32),('minimum',C.c_int32),('value',C.c_int32),('exact',U)]
class Misses(C.Structure):_fields_=[('names',C.c_void_p),('count',U),('capacity',U),('storage',C.c_void_p),('used',C.c_size_t),('size',C.c_size_t)]
class Handlers(C.Structure):
    _fields_=[('base',C.c_void_p),('actors',C.c_void_p),('count',U),('override',U),('info_present',U),
        ('override_level',C.c_int32),('info_level',C.c_int32),('entries',C.c_void_p),('entry_count',U),
        ('utc',C.c_void_p),('utc_context',C.c_void_p),('scratch',C.c_void_p),('scratch_size',C.c_size_t),('misses',C.c_void_p)]

class PortableHandlers(ctx.PortableContext):
    def __init__(self,hard):
        super().__init__(hard)
        self.modules.append(str(ROOT/'engine/src/perk_handlers.c'))
        library=temp_path('libsf2-perk-handlers'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC']+self.modules+['-o',str(library)],check=True)
        self.library=C.CDLL(str(library))
        self.library.sf2_perk_handlers_resolve.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p]
        self.library.sf2_perk_string_eval.argtypes=self.native.sf2_perk_string_eval.argtypes
        self.scratch_numeric=C.create_string_buffer(65536)
        self.utc_type=C.CFUNCTYPE(C.c_uint64,C.c_void_p)

    def evaluate(self,expression,actors,extras,fields,**kw):
        a=self.arm;keep=[];cursor=0x10700000
        def txt(s):
            nonlocal cursor
            b=s.encode();buf=C.create_string_buffer(b);keep.append(buf)
            p=cursor;cursor+=len(b)+1;a.uc.mem_write(p,b+b'\0')
            return Text(C.addressof(buf),len(b)),(p,len(b))
        rows=(Actor*len(fields['actors']))()
        for i,row in enumerate(fields['actors']):
            nodes=(Node*len(row['nodes']))();raw=bytearray()
            for j,(name,bits) in enumerate(row['nodes']):
                t,arm=txt(name);nodes[j]=Node(t,(U*3)(*bits));raw.extend(struct.pack('<5I',*arm,*bits))
            keep.append(nodes);np=0x10460000+i*0x10000;a.uc.mem_write(np,bytes(raw))
            cache,arm_cache=txt(row['cached_name']);style,arm_style=txt(row['style'])
            sc=Scene(C.addressof(nodes),len(nodes),row['cached_node'],cache,(U*3)(*row['center']))
            positions=(Record*3)(*(Record((U*4)(*r['wall']),r['scene_actor'],r['pivot_actor'],r['pivot_node']) for r in row['positions']))
            rows[i]=Actor(sc,positions,(C.c_int32*3)(*row['facing']),row['wall_offset_facing'],style,row.get('child_position',0))
            arm_row=struct.pack('<10I',np,len(nodes),row['cached_node'],*arm_cache,*row['center'],0,0)[:32]
            arm_row+=b''.join(struct.pack('<7I',*r['wall'],r['scene_actor'],r['pivot_actor'],r['pivot_node']) for r in row['positions'])
            arm_row+=struct.pack('<4i2I',*row['facing'],row['wall_offset_facing'],*arm_style)
            arm_row+=struct.pack('<I',row.get('child_position',0))
            if len(arm_row)!=144:raise RuntimeError('Handler actor layout')
            a.uc.mem_write(0x10451000+144*i,arm_row)
        entries=(Entry*len(fields['entries']))(*(Entry(*e) for e in fields['entries']));keep.extend([rows,entries])
        if entries:a.uc.mem_write(0x10452000,bytes(entries))
        calls=[0]
        def utc(context):calls[0]+=1;return fields['utc']
        cb=self.utc_type(utc)
        a.uc.mem_write(0x10453000,struct.pack('<5I',0xe59f0004,0xe59f1004,0xe12fff1e,fields['utc']&0xffffffff,fields['utc']>>32))
        names=(Text*32)();storage=C.create_string_buffer(2048)
        misses=Misses(C.addressof(names),0,32,C.addressof(storage),0,len(storage))
        a.uc.mem_write(0x10454000,struct.pack('<6I',0x10454100,0,32,0x10455000,0,2048))
        state=Handlers(None,C.addressof(rows),len(rows),fields['override'],fields['info_present'],fields['override_level'],fields['info_level'],
            C.addressof(entries),len(entries),C.cast(cb,C.c_void_p),None,C.addressof(self.scratch_numeric),len(self.scratch_numeric),C.addressof(misses))
        a.uc.mem_write(0x10450000,struct.pack('<14I',0x10401000,0x10451000,len(rows),fields['override'],fields['info_present'],fields['override_level']&0xffffffff,
            fields['info_level']&0xffffffff,0x10452000,len(entries),0x10453000,0,0x10480000,65536,0x10454000))
        # Test adapter binds a different context to the existing shared harness.
        # All real C handlers execute. The trampoline only replaces r0/context.
        target=a.symbols['sf2_perk_handlers_resolve']
        a.uc.mem_write(0x10453100,struct.pack('<4I',0xe59f0000,0xe59ff000,0x10450000,target))
        library=self.library
        class Adapter:
            def __getattr__(self,name):return getattr(library,name)
            def sf2_perk_context_resolve(self,base,q,out,cap,n):
                state.base=C.cast(base,C.c_void_p)
                return library.sf2_perk_handlers_resolve(C.byref(state),q,out,cap,n)
        old_native=self.native;old_symbol=a.symbols['sf2_perk_context_resolve']
        self.native=Adapter();a.symbols['sf2_perk_context_resolve']=0x10453100
        arm_calls=[]
        hook=a.uc.hook_add(UC_HOOK_CODE,lambda uc,p,n,c:arm_calls.append(1),begin=0x10453000,end=0x10453000)
        try:result=super().evaluate(expression,actors,extras,**kw)
        finally:
            a.uc.hook_del(hook);self.native=old_native;a.symbols['sf2_perk_context_resolve']=old_symbol
        if len(arm_calls)!=calls[0]:raise RuntimeError('C/ARM UTC call count differs')
        if misses.count!=a.read32(0x10454004):raise RuntimeError('MovesMaps insertion count differs')
        return (*result,calls[0],misses.count)

    def sanitizers(self):
        path=temp_path('test-perk-handlers-sanitize')
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']+self.modules+
            [str(ROOT/'engine/tests/test_perk_handlers.c'),'-o',str(path)],check=True)
        subprocess.run([str(path)],check=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true');parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args();portable=PortableHandlers(args.hard_float);original=OriginalHandlers();bits=strings.fbits
    actors=[(0xffffffff,1,bits(1),0,0,0,0,0,0,0,0,0,1),(0,0,bits(2),0,0,0,0,0,0,0,0,0,0)]
    extras=[dict(attributes=[],variables=[],info_present=1) for _ in actors]
    hit=dict(present=0,player=0,enemy=1,block=0,critical=0,shock=0,damage=0,base_damage=0,block_attribute=0,critical_attribute=0,
        block_scale=0,critical_scale=0,defense_attribute='',animations=[])
    context=dict(hit=hit,rounds=[1,60,99],seed=12345)
    fields=dict(actors=[],utc=0x123456789abcdef0,override=1,info_present=1,override_level=19,info_level=27,
        entries=[(19,0,0,123,1),(0,30,10,-4,0),(19,0,0,999,1)])
    for i in range(2):
        fields['actors'].append(dict(nodes=[('A',[bits(1.25+i),bits(-2.5-i),bits(3.75+i)]),('B',[bits(7+i),bits(8+i),bits(9+i)])],
            cached_node=0xffffffff,cached_name='',center=[bits(11+i),bits(12+i),bits(13+i)],style=['A|B','Kick'][i],
            positions=[dict(wall=[bits(-100-i-j),bits(2+j),bits(200+i+j),bits(4+j)],scene_actor=j%2,pivot_actor=j%2,pivot_node=1) for j in range(3)],
            facing=[1,-1,1],wall_offset_facing=-1))
    counts=dict(coord_cases=0,random_aspect_cases=0,abs_cases=0,compare_cases=0,player_level_cases=0,style_cases=0,query_boundaries=0,random_integer_cases=0,utc_reseeds=0,object_insertions=0)
    digest=hashlib.sha256();sources=[INPUT/'ShadowFight2.elf',INPUT/'unpacked/files/assets/internalSettings.xml',INPUT/'unpacked/files/assets/perks.xml']
    hashes={p:sha256(p.read_bytes()) for p in sources}
    def check(e,category,**kw):
        try:expected=original.handlers(e,actors,extras,context,fields,**kw)
        except Exception as error:raise RuntimeError(f'Original handler failed for {e!r}') from error
        actual=portable.evaluate(e,actors,extras,fields,context=context,**kw)
        if expected!=actual:raise RuntimeError(f'Handlers mismatch {e!r}: {expected!r}/{actual!r}, fields={fields}')
        counts[category]+=1;counts['query_boundaries']+=len(expected[1]);counts['utc_reseeds']+=expected[3];counts['object_insertions']+=expected[4]
        digest.update(json.dumps([e,expected]).encode())
    for e,k in [('?CoordY[Me,Nodes,A]','coord_cases'),('?CoordX[Enemy,Pivot,A]','coord_cases'),('?CoordZ[Parent,COM,A]','coord_cases'),
        ('?RandomAspect[-3,7]+?UniformFloatRandom[]','random_aspect_cases'),('?Abs[-1/3]','abs_cases'),('?Compare[A,A,Greater]','compare_cases'),
        ('?Player[].Level','player_level_cases'),('?PlayerParameter[Enemy].Style','style_cases')]:check(e,k)
    if args.smoke:print('PASS handlers smoke',counts,flush=True);return
    for face in (-1,0,1,17):
        fields['actors'][0]['facing']=[face,-face,face]
        for model in ('Me','Enemy','Parent','Null'):
            for obj in ('Pivot','Wall','Floor','COM','unknown','wall'):
                fields['actors'][0]['child_position']=int(model=='Parent' and obj=='Pivot')
                for name in ('Back','Front','B'):
                    for axis in ('X','Y','Z'):check(f'?Coord{axis}[{model},{obj},{name}]','coord_cases')
    fields['actors'][0]['child_position']=0
    check('?CoordX[Me,unknown]+?CoordZ[Me,other]+?CoordY[Me,unknown]','coord_cases')
    for axis in ('X','Y','Z'):
        for arg in ('','Me','Me,','Me,Nodes,A,ignored'):
            check(f'?Coord{axis}[{arg}]','coord_cases')
    # Current named source nodes: all seven original skeletons, both models.
    for path in sorted(INPUT.glob('unpacked/**/skeleton*.xml')):
        data=read_skeleton(path);sources.append(path);hashes[path]=sha256(path.read_bytes())
        fields['actors'][0]['nodes']=[(n['name'],[bits(v) for v in n['reader_position']]) for n in data['nodes']]
        fields['actors'][1]['nodes']=list(reversed(fields['actors'][0]['nodes']))
        for target in ('Me','Enemy'):
            for name,_ in fields['actors'][0]['nodes']:
                for axis in ('X','Y','Z'):check(f'?Coord{axis}[{target},Nodes,{name}]','coord_cases')
    # Cache returns its stored node even if that node's name differs.
    for target in ('Me','Enemy'):
        for i in range(2):fields['actors'][i].update(cached_node=0,cached_name='Alias')
        for axis in ('X','Y','Z'):check(f'?Coord{axis}[{target},Nodes,Alias]','coord_cases')
    for i in range(2):fields['actors'][i].update(cached_node=0xffffffff,cached_name='')
    for target in ('Parent','Null','Child','Both'):
        for axis in ('X','Y','Z'):check(f'?Coord{axis}[{target},Nodes,Missing]','coord_cases')
    for i in range(2):
        old=fields['actors'][i]['nodes']
        fields['actors'][i]['nodes']=[('Duplicate',[bits(1),bits(2),bits(3)]),('Duplicate',[bits(4),bits(5),bits(6)])]
        fields['actors'][i].update(cached_node=1,cached_name='Stale')
        for axis in ('X','Y','Z'):check(f'?Coord{axis}[{"Me" if i==0 else "Enemy"},Nodes,Duplicate]','coord_cases')
        fields['actors'][i]['nodes']=old;fields['actors'][i].update(cached_node=0xffffffff,cached_name='')
    old=fields['actors'][0]['nodes']
    for v in (0,0x80000000,1,0x80000001,0x7f7fffff,0x7f800000,0xff800000,0x7fc12345):
        fields['actors'][0]['nodes']=[('Bits',[v,v,v]),('Keep',[0,0,0])]
        for axis in ('X','Y','Z'):check(f'?Coord{axis}[Me,Nodes,Bits]','coord_cases')
    fields['actors'][0]['nodes']=old
    for lo,hi in ((0,0),(-3,7),(7,-3),(-2147483648,2147483647),(2147483647,2147483647),(0,2147483647)):
        for utc in (0,1,0x7fffffff,0x80000000,0xffffffffffffffff,0x123456789abcdef0):
            fields['utc']=utc
            check(f'?RandomAspect[{lo},{hi}]+?UniformFloatRandom[]','random_aspect_cases')
            check(f'?RandomAspect[{lo},{hi}]+?RandomAspect[{lo},{hi}]','random_aspect_cases')
    for override in (0,1,0xa5):
        fields['override']=override
        for present in (0,1):
            fields['info_present']=present
            for lv in (-2147483648,-1,0,9,10,19,30,31,2147483647):
                fields['override_level']=fields['info_level']=lv
                check('?Player[Enemy].Level','player_level_cases')
                check('?RandomAspect[-5,5]','random_aspect_cases')
    for e in ('?RandomAspect[]','?RandomAspect[1]','?RandomAspect[abc,7]','?RandomAspect[1.9,3.1,ignored]',
        '?RandomAspect[1,2]+?RandomAspect[2]','?Player[1].level','?Player[99].Unknown'):
        check(e,'random_aspect_cases' if 'RandomAspect' in e else 'player_level_cases')
    for e in ('-1/3','-0','1/3','1e-7','abc','.5','max(1+2,3/2)','', '16777217','0.0000001'):
        check('?Abs['+e+']','abs_cases')
    rng=random.Random(0x1938)
    for _ in range(100):check(f'?Abs[({rng.randrange(-9999,9999)})/7]','abs_cases')
    for a,b in (('A','A'),('A','B'),('1','1'),('16777216','16777217'),('1/3','0.333333'),('abc','0'),('1e-7','1e-7')):
        for op in ('Equal','Greater','GreaterEqual','Less','LessEqual','Unknown'):
            check(f'?Compare[{a},{b},{op}]','compare_cases')
            if op!='Unknown':check(f'?{op}[{a},{b}]','compare_cases')
    for e in ('?Compare[]','?Compare[A]','?Compare[A,A]','?Compare[A,A,Greater,ignored]','?Greater[A,A,Less]','?Compare[,,A,,A,,Less,]'):
        check(e,'compare_cases')
    for style in ('','Punch','A|B','A,A','1/3','123456789','-7'):
        fields['actors'][0]['style']=style
        for me in (0,1,0xffffffff):
            for target in ('Me','Enemy','enemy'):check(f'?PlayerParameter[{target}].Style','style_cases',me=me)
    # Raw uint32 range wrapper, including width overflow and saturation.
    fn=portable.library.sf2_perk_random_integer;fn.argtypes=[C.c_void_p,U,U,C.c_void_p]
    for seed in [0,1,0x7fffffff,0x80000000,0xffffffff]+[rng.getrandbits(32) for _ in range(100)]:
        for lo,hi in ((0,1),(0,0xffffffff),(0xffffffff,0),(0x80000000,0x7fffffff),(9,3),(5,5)):
            expected=original.random_integer(seed,lo,hi);state=U(seed);out=U()
            status=fn(C.byref(state),lo,hi,C.byref(out));a=portable.arm
            a.uc.mem_write(0x10408000,struct.pack('<I',seed))
            other=a.call(a.symbols['sf2_perk_random_integer'],0x10408000,lo,hi,0x10408004)
            actual=(out.value,state.value);arm=(a.read32(0x10408004),a.read32(0x10408000))
            if status or other or expected!=actual or expected!=arm:raise RuntimeError(f'Random integer bits {seed}/{lo}/{hi}: {expected}/{actual}/{arm}')
            counts['random_integer_cases']+=1;digest.update(struct.pack('<5I',seed,lo,hi,*expected))
    portable.sanitizers()
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError(f'Input changed {p}')
    implementation=[ROOT/'tools/verify-perk-handlers.py',ROOT/'tools/sf2_handler_oracle.py',ROOT/'tools/verify-perk-context.py',ROOT/'tools/sf2_context_oracle.py',
        ROOT/'tools/sf2_query_oracle.py',ROOT/'tools/sf2_string_oracle.py',ROOT/'tools/sf2_numeric_oracle.py',ROOT/'tools/sf2_recovery.py',ROOT/'tools/sf2_scene_assets.py',
        ROOT/'engine/Makefile',ROOT/'engine/tests/test_perk_handlers.c',ROOT/'engine/include/sf2/perk_handlers.h',ROOT/'engine/include/sf2/perk_interpreter.h']
    implementation += [Path(p) for p in portable.modules]
    implementation += [ROOT/'engine/tests/arm_memory.c',ROOT/'engine/tests/arm_text_runtime.c',ROOT/'tools/audit-engine-checkpoint.py']
    implementation += list((ROOT/'engine/include/sf2').glob('*.h'))
    implementation += [Path(m.__file__) for m in list(sys.modules.values())
        if getattr(m,'__file__',None) and Path(m.__file__).parent==ROOT/'tools']
    implementation += [ROOT/'tools/verify-perk-string.py',ROOT/'tools/verify_perk_runtime_native.py']
    report=dict(status='passed',**counts,corpus_sha256=digest.hexdigest(),source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        implementation_sha256={p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in implementation},
        armv6k_elf_sha256=sha256(portable.path.read_bytes()),arm_float_abi='hardfp' if args.hard_float else 'softfp',native_sanitizers='ASan + UBSan passed',
        original_execution=['real parser/evaluator and all remaining named dispatcher bodies, including comparison aliases',
            'real MovesMaps initializer/insertion, Player enum parser, Position constructor/parser/virtual +0x10, node cache/vector/intern lookup',
            'real UTC reseed wrapper and two-step integer PRNG; UTC import returns an explicit uint64 fixture',
            'real account accessor/override or masked level getter and ordered Settings lookup'],
        fixtures=['named node current fields from seven source skeletons plus directed cache/pose fixtures; full ModelObject not constructed',
            'explicit ModelState wall endpoints, pivot nodes, scene COM, account/Settings records; allocator arena does not reclaim'],
        limitations=['Coord is the fresh query Position path, not full bound DistancePoint/actor physics',
            'unknown Object names are copied into caller-owned persistent miss storage with enum 0; known enum names are fixed',
            'missing node/actor and overflowing integer argument text safely refused; arbitrary malformed inputs are not claimed',
            'External dollar provider, Trigger Events/Conditions, modifiers/rating, full C++ destructors and ModelObject remain',
            'No new GUI run; module is not connected to lab'])
    suffix='-hardfp' if args.hard_float else ''
    (ROOT/'build/recovery'/('perk-handlers'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('PASS remaining handlers:',counts,flush=True)

if __name__=='__main__':main()
