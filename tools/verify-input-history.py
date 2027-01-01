#!/usr/bin/env python3
"""Original input events -> history -> live ConditionKeys, native and ARM11."""
import argparse
import ctypes as C
import hashlib
import json
import os
import random
import struct
import subprocess
import xml.etree.ElementTree as ET
from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_move_document import preprocess
from sf2_input_keys_assets import condition_keys
from sf2_input_history_oracle import OriginalInputHistory, BOUNDARIES

U,B,P = C.c_uint32,C.c_uint8,C.c_void_p
N=150
class Button(C.Structure):
    _fields_=[('physical',U),('logical',U),('held',B),('reserved',B*3)]
class Frame(C.Structure):
    _fields_=[('tap',U*N),('hold',U*N),('release',U*N),('tap_count',U),('hold_count',U),
              ('release_count',U),('disjoint',U),('opaque',U*6),('orientation',B),('reserved',B*3)]
class State(C.Structure):
    _fields_=[('buttons',Button*N),('button_count',U),('current',Frame),('published',Frame),
              ('recent',U*2),('recent_count',U),('frame_ticks',U),('recent_ticks',U)]
class Notification(C.Structure):
    _fields_=[('emitted',U),('channel',U)]
class KeyList(C.Structure):
    _fields_=[('values',P),('count',U)]
class Info(C.Structure):
    _fields_=[('tap',KeyList),('hold',KeyList),('release',KeyList),('disjoint',U)]
class Condition(C.Structure):
    _fields_=[('direct',Info),('mirrored',Info),('negate',B),('reserved',B*3)]
class Context(C.Structure):
    _fields_=[('keys',P),('direction',C.c_int32),('orientation',B),('enabled',B),('reserved',B*2)]
assert (C.sizeof(Button),C.sizeof(Frame),C.sizeof(State),State.current.offset,State.published.offset,State.frame_ticks.offset)==(12,1844,5512,1804,3648,5504)


def frame_value(f):
    return [list(getattr(f,k)[:getattr(f,k+'_count')]) for k in ('tap','hold','release')]+[f.disjoint,list(f.opaque),f.orientation]


def state_value(s):
    return dict(buttons=[[b.physical,b.logical,b.held] for b in s.buttons[:s.button_count]],
        current=frame_value(s.current),published=frame_value(s.published),recent=list(s.recent[:s.recent_count]),
        frame_ticks=s.frame_ticks,recent_ticks=s.recent_ticks)


def pack_state(s):
    # Independent ARM serialization: never memcpy a ctypes host struct.
    data=bytearray()
    for b in s.buttons:data.extend(struct.pack('<2I4B',b.physical,b.logical,b.held,*b.reserved))
    data.extend(struct.pack('<I',s.button_count))
    for f in (s.current,s.published):
        for k in ('tap','hold','release'):data.extend(struct.pack('<150I',*getattr(f,k)))
        data.extend(struct.pack('<10I4B',f.tap_count,f.hold_count,f.release_count,f.disjoint,*f.opaque,f.orientation,*f.reserved))
    data.extend(struct.pack('<5I',*s.recent,s.recent_count,s.frame_ticks,s.recent_ticks))
    assert len(data)==5512
    return bytes(data)


def unpack_state(data):
    def frame(off):
        rows=[]
        counts=struct.unpack_from('<4I',data,off+1800)
        for i,count in enumerate(counts[:3]):rows.append(list(struct.unpack_from('<'+'I'*count,data,off+i*600)))
        return rows+[counts[3],list(struct.unpack_from('<6I',data,off+1816)),data[off+1840]]
    count=struct.unpack_from('<I',data,1800)[0]
    recent_count,ft,rt=struct.unpack_from('<3I',data,5500)
    return dict(buttons=[list(struct.unpack_from('<2I',data,i*12))+[data[i*12+8]] for i in range(count)],
        current=frame(1804),published=frame(3648),recent=list(struct.unpack_from('<'+'I'*recent_count,data,5492)),
        frame_ticks=ft,recent_ticks=rt)


class Portable:
    BASE=0x10400004
    NOTIFY=0x10402000
    COND=0x10403000
    def __init__(self,hard,elf=None):
        self.flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-I',str(ROOT/'engine/include')]
        self.sources=[str(ROOT/'engine/src'/n) for n in ('input_history.c','input_keys.c')]
        so=temp_path('libsf2-input-history'+('-hardfp' if hard else '')+'.so')
        subprocess.run(self.flags+['-O2','-shared','-fPIC',*self.sources,'-o',str(so)],check=True)
        self.lib=C.CDLL(str(so))
        for name in ('press','release'):
            getattr(self.lib,'sf2_input_history_'+name).argtypes=[P,U,P]
        for name in ('init','reset','tick','publish'):getattr(self.lib,'sf2_input_history_'+name).argtypes=[P]
        self.lib.sf2_input_frame_view.argtypes=[P,P]
        self.lib.sf2_condition_keys_eval.argtypes=[P,P,P,C.c_size_t,P]
        self.elf=elf or ROOT/'build/recovery/armv6k'/('sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf')
        self.arm=Arm11Reader(self.elf)
        self.state=State()

    def initialize(self):
        self.lib.sf2_input_history_init(C.byref(self.state))
        self.arm.uc.mem_write(self.BASE-4,b'\x5a'*5520)
        self.arm.call(self.arm.symbols['sf2_input_history_init'],self.BASE)
        self.compare()

    def configure(self,buttons=None,clocks=(0,0),metadata=None):
        s=self.state
        if buttons is not None:
            s.button_count=len(buttons)
            for i,(physical,logical,held) in enumerate(buttons):
                s.buttons[i].physical,s.buttons[i].logical,s.buttons[i].held=physical,logical,held
        s.frame_ticks,s.recent_ticks=clocks
        if metadata:
            for f,(words,orientation) in zip((s.current,s.published),metadata):
                f.opaque[:]=words;f.orientation=orientation
        self.arm.uc.mem_write(self.BASE,pack_state(s))

    def compare(self):
        actual=state_value(self.state)
        arm=unpack_state(bytes(self.arm.uc.mem_read(self.BASE,5512)))
        if actual!=arm:raise RuntimeError(f'Native/ARM history mismatch: {actual}/{arm}')
        if bytes(self.arm.uc.mem_read(self.BASE-4,4))+bytes(self.arm.uc.mem_read(self.BASE+5512,4))!=b'\x5a'*8:
            raise RuntimeError('ARM history canary modified')
        return actual

    def step(self,operation,key=0):
        fn='sf2_input_history_'+operation
        if operation in ('press','release'):
            n=Notification(0xa5a5a5a5,0xa5a5a5a5)
            self.arm.uc.mem_write(self.NOTIFY,b'\xa5'*8)
            rc=getattr(self.lib,fn)(C.byref(self.state),key,C.byref(n))
            arc=self.arm.call(self.arm.symbols[fn],self.BASE,key,self.NOTIFY)
            if list(struct.unpack('<2I',self.arm.uc.mem_read(self.NOTIFY,8)))!=[n.emitted,n.channel]:
                raise RuntimeError('Native/ARM input notification differs')
            events=[[n.channel,frame_value(self.state.current)]] if n.emitted else []
        else:
            rc=getattr(self.lib,fn)(C.byref(self.state));arc=self.arm.call(self.arm.symbols[fn],self.BASE)
            events=[]
        if rc or arc:raise RuntimeError(f'Input operation failed: {operation}/{rc}/{arc}')
        return self.compare(),events

    def load_condition(self,rows):
        infos=[];arrays=[];armdata=bytearray()
        for side,row in enumerate(rows):
            lists=[]
            for index,values in enumerate(row[:3]):
                a=(U*len(values))(*values);arrays.append(a)
                lists.append(KeyList(C.addressof(a),len(a)))
                ptr=self.COND+0x100+side*0x1000+index*0x400
                if values:self.arm.uc.mem_write(ptr,struct.pack('<'+'I'*len(values),*values))
                armdata.extend(struct.pack('<2I',ptr,len(values)))
            infos.append(Info(*lists,row[3]));armdata.extend(struct.pack('<I',row[3]))
        self.arrays=arrays;self.condition=Condition(*infos,0,(B*3)(0x5a,0x5a,0x5a))
        self.arm.uc.mem_write(self.COND,bytes(armdata)+b'\0\x5a\x5a\x5a')

    def evaluate(self,published,direction,enabled,negate):
        f=self.state.published if published else self.state.current
        view=Info();rc=self.lib.sf2_input_frame_view(C.byref(f),C.byref(view))
        af=self.BASE+(3648 if published else 1804)
        av=self.COND+0x2200;ctx=av+0x100;scratch=ctx+0x100;out=scratch+0x100
        arc=self.arm.call(self.arm.symbols['sf2_input_frame_view'],af,av)
        if rc or arc:raise RuntimeError('Input frame view rejected')
        context=Context(C.addressof(view),direction,f.orientation,enabled,(B*2)(0x5a,0x5a))
        self.condition.negate=negate
        self.arm.uc.mem_write(self.COND+56,bytes([negate]))
        self.arm.uc.mem_write(ctx,struct.pack('<Ii4B',av,direction,f.orientation,enabled,0x5a,0x5a))
        used=(B*150)();output=U(0xa5a5a5a5)
        rc=self.lib.sf2_condition_keys_eval(C.byref(self.condition),C.byref(context),used,150,C.byref(output))
        arc=self.arm.call(self.arm.symbols['sf2_condition_keys_eval'],self.COND,ctx,scratch,150,out)
        if rc or arc or output.value!=self.arm.read32(out):raise RuntimeError('Native/ARM live key predicate differs')
        self.compare()
        return output.value

    def sanitizers(self,hard):
        binary=temp_path('test-input-history-sanitize'+('-hardfp' if hard else ''))
        subprocess.run(self.flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',*self.sources,
            str(ROOT/'engine/tests/test_input_history.c'),'-o',str(binary)],check=True)
        subprocess.run([str(binary)],check=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args()
    original,portable=OriginalInputHistory(),Portable(args.hard_float)
    digest=hashlib.sha256();counts=dict(scenarios=0,operations=0,press_notifications=0,release_notifications=0,
        source_keys=0,live_predicate_cases=0,live_predicate_true=0,live_predicate_false=0,clock_scenarios=0,generated_scenarios=0)
    def record(value):digest.update(json.dumps(value,separators=(',',':')).encode())
    def start(buttons=None,clocks=(0,0),metadata=None):
        original.heap=original.runtime_heap if hasattr(original,'runtime_heap') else original.base_heap
        original.initialize();portable.initialize()
        original.configure(buttons,clocks,metadata);portable.configure(buttons,clocks,metadata)
        expected=original.snapshot()
        if portable.compare()!=expected:raise RuntimeError('Input constructor/configuration differs')
        counts['scenarios']+=1;record(expected)
    def step(op,key=0):
        expected,events=original.step(op,key);actual,cevents=portable.step(op,key)
        if (expected,events)!=(actual,cevents):
            raise RuntimeError(f'Input producer mismatch {op}/{key}: {expected}/{events} vs {actual}/{cevents}')
        counts['operations']+=1
        for channel,_ in events:counts['press_notifications' if channel==0 else 'release_notifications']+=1
        record([op,key,actual,events])
    metadata=[([0,1,0x7fffffff,0x80000000,0xffffffff,0xa5a5a5a5],255),([9,8,7,6,5,4],0)]
    start(metadata=metadata)
    for op,key in [('press',13),('press',13),('release',13),('press',13),('press',14),('press',1),
                   ('release',13),('tick',0),('publish',0),('release',14),('release',1),('reset',0)]:step(op,key)
    for _ in range(65):step('tick');step('publish')
    # signed clock boundaries, exact equality at 30, wrap, reset preserving timers.
    for ft in (0,29,30,31,0x7fffffff,0x80000000,0xffffffff):
        for rt in (0,14,15,16,0x7fffffff,0x80000000,0xffffffff):
            start(clocks=(ft,rt),metadata=metadata);counts['clock_scenarios']+=1
            for op,key in [('press',13),('release',13),('publish',0)]:step(op,key)
            original.configure(clocks=(ft,rt));portable.configure(clocks=(ft,rt))
            for _ in range(3):step('tick');step('publish')
            step('reset');step('publish')
    rng=random.Random(19381000109)
    for index in range(64):
        buttons=[[rng.randrange(20),rng.choice((0,1,3,5,7,13,14,0xffffffff)),rng.choice((0,0,1,255))] for _ in range(index%21)]
        start(buttons=buttons,metadata=metadata);counts['generated_scenarios']+=1
        for _ in range(96):
            step(rng.choice(('press','press','release','tick','tick','publish','reset')),rng.randrange(23))
    # Full original map and aliased logical mappings exercise release ordering,
    # duplicate Hold/Release entries and repeated transitions without resets.
    for buttons in (None,[[i+1,13,0] for i in range(150)]):
        start(buttons=buttons,metadata=metadata)
        for key in range(1,151):step('press',key)
        for _ in range(31):step('tick')
        for key in range(150,0,-1):step('release',key);step('publish')
        for key in range(1,151):step('release',key)
        step('reset');step('publish')
    source=INPUT/'unpacked/files/assets/animations/moves.xml';before=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot());nodes=root.findall('.//Keys');counts['source_keys']=len(nodes)
    for index,node in enumerate(nodes):
        rows=original.load(node)
        if rows!=condition_keys(node):raise RuntimeError('Original source Keys differ')
        portable.load_condition(rows)
        # Feed real source keys through events; no manufactured available lists.
        # Tap presses stay in the history; Release keys wait for the real 30 gate.
        start()
        steps=[('press',v) for v in rows[0][2]]+[('tick',0)]*31+[('release',v) for v in rows[0][2]]
        steps += [('press',v) for v in rows[0][1]]+[('press',v) for v in rows[0][0]]
        steps += [('publish',0),('release',13),('tick',0),('publish',0)]
        for op,key in steps:
            step(op,key)
            if op=='publish' or op=='press':
                for published,direction,enabled,negate in ((False,1,1,0),(True,-1,1,0),(False,0,1,1),(True,1,0,255)):
                    expected=original.evaluate_current(published,direction,enabled,negate)
                    actual=portable.evaluate(published,direction,enabled,negate)
                    if actual!=expected:raise RuntimeError(f'Live history -> ConditionKeys differs {index}/{op}')
                    counts['live_predicate_cases']+=1;counts['live_predicate_true' if actual else 'live_predicate_false']+=1;record([published,direction,enabled,negate,actual])
        step('reset');step('publish')
    portable.sanitizers(args.hard_float)
    if not all(original.history_hits.values()) or before!=sha256(source.read_bytes()):raise RuntimeError('Missing ARM boundary/source mutated')
    paths=['engine/include/sf2/input_history.h','engine/src/input_history.c','engine/tests/test_input_history.c',
        'engine/src/input_keys.c','engine/include/sf2/input_keys.h','tools/verify-input-history.py',
        'tools/sf2_input_history_oracle.py','tools/sf2_input_keys_oracle.py','tools/sf2_input_keys_assets.py',
        'tools/sf2_move_document.py','tools/sf2_recovery.py']
    report=dict(status='pass',hard_float=args.hard_float,**counts,result_sha256=digest.hexdigest(),
        original_arm_hit_counts=original.history_hits,arm_boundaries_verified=len(BOUNDARIES),
        key_predicate_arm_hit_counts=original.hits,original_functions_stubbed=False,source_files_unchanged=True,
        native_sanitizers='ASan + UBSan passed',arm_elf_sha256=sha256(portable.elf.read_bytes()),
        portable_arm32_layouts=dict(button=12,frame=1844,history=5512,notification=8),
        source_hashes={p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in (source,INPUT/'ShadowFight2.elf')},
        implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in paths},
        limitations=['Bounded 150-button storage; configure mappings before calls; no concurrent mutation/reentry',
            'Real original Subject has an empty observer list; notifications observed, no selector/listener stubs',
            'Typed C notification is consumed synchronously by caller; no general C Subject registry',
            'Source Keys predicates only, not the full Move Conditions/priorities/Actions or fight',
            'Raw key events after ModelObject cooldown/round filters; those filters and physical 3DS mapping remain open',
            'C++ allocator arena has no reuse, not a device memory budget; no full ModelObject constructor'])
    name='input-history'+('-hardfp' if args.hard_float else '')+'-validation.json'
    (ROOT/'build/recovery'/name).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:report[k] for k in ('status',*counts,'result_sha256')},indent=2),flush=True)

if __name__=='__main__':main()
