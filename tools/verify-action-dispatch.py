#!/usr/bin/env python3
"""Compare 4a44eff8 with native/ARM11 C, executing the real observer dispatcher.

Only final listener bodies are recording thunks. 4a202560, 4a202330,
4a2025c4, Action predicate, temporary vector allocation/copy and gate run.
"""
import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR, UC_ARM_REG_PC
from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256
from sf2_action_assets import OriginalActions, action_base
from sf2_move_document import preprocess


class OriginalActionDispatch(OriginalActions):
    PB, MOVE, INFO, ROWS, POINTERS = 0x10050000,0x10051000,0x10052000,0x10053000,0x10058000
    CALLBACK, CONTEXT, MEMBER, VTABLE = 0x1007c000,0x10070000,0x10071000,0x1005c000

    def __init__(self):
        super().__init__()
        self.uc.hook_add(UC_HOOK_CODE,self.listener,begin=0x4a49446c,end=0x4a49446c)
        self.uc.hook_add(UC_HOOK_CODE,self.execute,begin=self.CALLBACK,end=self.CALLBACK)
        self.uc.hook_add(UC_HOOK_CODE,self.predicate,begin=0x4a452640,end=0x4a452640)
        self.uc.hook_add(UC_HOOK_CODE,self.interval_boundary,begin=0x4a44e40c,end=0x4a44e40c)

    def interval_boundary(self,uc,address,size,context):
        # Caller-order fixture only. Interval internals have their own
        # differential test; here observe the boundary before +52 is armed.
        self.sequence.append(['interval',self.read32(self.PB+0x78),uc.mem_read(self.PB+0x52,1)[0]])
        uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    def prepare(self,rows):
        self.heap=0x20000000;self.allocations=[];self.allocation_fill=0xa5
        self.uc.mem_write(self.PB,bytes(0x130))
        self.call(0x4a2024c4,self.PB)
        # The actual registration API and ARM C++ member pointer adjustment.
        self.uc.mem_write(self.MEMBER,struct.pack('<3I',self.CONTEXT+0x114,0x4a49446c,0xfffffdd8))
        self.call(0x4a2025c4,self.PB,4,self.MEMBER)
        self.uc.mem_write(self.PB+0x20,struct.pack('<I',self.MOVE))
        self.uc.mem_write(self.MOVE+0x94,struct.pack('<I',self.INFO))
        self.rows=rows
        for i,row in enumerate(rows):
            self.uc.mem_write(self.ROWS+i*0x20,struct.pack('<7I',self.VTABLE,row['player'],0,0,0,row['kind'],row['value']))
        self.uc.mem_write(self.VTABLE,struct.pack('<3I',0,0,self.CALLBACK))
        self.uc.mem_write(self.POINTERS,struct.pack(f'<{len(rows)+1}I',
            *[self.ROWS+i*0x20 for i in range(len(rows))],0))
        self.uc.mem_write(self.INFO+0x4c,struct.pack('<3I',self.POINTERS,self.POINTERS+4*len(rows),self.POINTERS+4*len(rows)))
        self.heap_mark=self.heap

    def predicate(self,uc,address,size,context):
        self.predicates.append(((uc.reg_read(UC_ARM_REG_R0)-self.ROWS)//0x20,
                                uc.reg_read(UC_ARM_REG_R1),uc.mem_read(self.PB+0x52,1)[0]))

    def listener(self,uc,address,size,context):
        if uc.reg_read(UC_ARM_REG_R0)!=self.CONTEXT:raise RuntimeError('ARM member this-adjustment differs')
        pointer=uc.reg_read(UC_ARM_REG_R1)
        begin,end,capacity=struct.unpack('<3I',uc.mem_read(pointer,12))
        if not begin<=end<=capacity:raise RuntimeError('Invalid temporary Action vector')
        selected=[(self.read32(p)-self.ROWS)//0x20 for p in range(begin,end,4)]
        self.notifications.append([4,selected,uc.mem_read(self.PB+0x52,1)[0]])
        self.sequence.append(['event',4,selected,uc.mem_read(self.PB+0x52,1)[0]])
        if self.rearm:uc.mem_write(self.PB+0x52,b'\x01')

    def execute(self,uc,address,size,context):
        if uc.reg_read(UC_ARM_REG_R1)!=self.CONTEXT:raise RuntimeError('Original Action received wrong model')
        self.executions.append((uc.reg_read(UC_ARM_REG_R0)-self.ROWS)//0x20)
        uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    def dispatch(self,state,rearm=False):
        first,working,physics,changed,boundary=state
        self.heap=self.heap_mark;self.notifications=[];self.predicates=[];self.executions=[];self.sequence=[];self.rearm=rearm
        self.uc.mem_write(self.PB+0x60,struct.pack('<I',first))
        self.uc.mem_write(self.PB+0x6c,struct.pack('<I',working))
        self.uc.mem_write(self.MOVE+0x99,bytes([physics]))
        self.uc.mem_write(self.PB+0x52,bytes([changed,boundary]))
        self.call(0x4a44eff8,self.PB)
        return self.notifications,self.uc.mem_read(self.PB+0x52,1)[0],self.predicates

    def verify_caller(self):
        rows=[{'player':1,'kind':0,'value':n} for n in (0,1,5,6,0xffffffff)]
        self.prepare(rows);checked=0;digest=hashlib.sha256()
        for first in (0,5,0xffffffff):
            for working in (0,1,2,3,4,0xfffffffe,0xffffffff):
                for physics in (0,1):
                    advanced=(working+1)&0xffffffff
                    frame=advanced if physics else (first+max(advanced-2,0))&0xffffffff
                    for previous in (frame,frame^0xffffffff):
                        for changed,boundary in ((0,0),(1,0),(0,1),(1,1)):
                            self.heap=self.heap_mark;self.notifications=[];self.predicates=[];self.executions=[];self.sequence=[];self.rearm=False
                            self.uc.mem_write(self.PB+0x60,struct.pack('<I',first))
                            self.uc.mem_write(self.PB+0x68,struct.pack('<2I',0xffffffff,working))
                            self.uc.mem_write(self.PB+0x78,struct.pack('<I',previous))
                            self.uc.mem_write(self.MOVE+0x99,bytes([physics]))
                            self.uc.mem_write(self.PB+0x52,bytes([changed,boundary]))
                            self.call(0x4a44f1cc,self.PB)
                            frame_changed=frame!=previous
                            gate=1 if frame_changed else changed
                            selected=[i for i,r in enumerate(rows) if r['value']==frame] if gate and boundary else []
                            expected=[['interval',frame,changed]] if frame_changed else []
                            if selected:expected.append(['event',4,selected,0])
                            after=0 if gate and boundary else gate
                            if self.sequence!=expected or self.read32(self.PB+0x68)!=0 or self.read32(self.PB+0x6c)!=advanced or self.read32(self.PB+0x78)!=frame or self.uc.mem_read(self.PB+0x52,1)[0]!=after:
                                raise RuntimeError('Original f1cc caller interval/Action gate order differs')
                            digest.update(json.dumps([first,working,physics,previous,changed,boundary,expected,after],separators=(',',':')).encode())
                            checked+=1
        return checked,digest.hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args()
    output=ROOT/'build/recovery';suffix='-hardfp' if args.hard_float else ''
    module=ROOT/'engine/src/action.c'
    flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-I',str(ROOT/'engine/include')]
    library=output/('libsf2-action-dispatch'+suffix+'.so')
    subprocess.run(flags+['-O2','-shared','-fPIC',str(module),'-o',str(library)],check=True)
    native=C.CDLL(str(library))
    callback_type=C.CFUNCTYPE(None,C.c_void_p,C.c_uint32,C.POINTER(C.c_uint32),C.c_uint32)
    execute_type=C.CFUNCTYPE(None,C.c_void_p,C.c_void_p)
    class Executor(C.Structure):
        _fields_=[('action',C.c_void_p),('execute',execute_type)]
    native.sf2_actions_dispatch.argtypes=[C.c_void_p,C.c_void_p,C.c_uint32,C.c_void_p,C.c_size_t,C.c_void_p,callback_type,C.c_void_p]
    native.sf2_actions_execute.argtypes=[C.c_void_p,C.c_uint32,C.c_void_p,C.c_uint32,C.c_void_p]
    arm_path=output/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm=Arm11Reader(arm_path)
    arm_state,arm_rows,arm_scratch,arm_count,arm_callback=0x10004000,0x10400000,0x10500000,0x10005000,0x1007c000
    arm_trace=[];rearm=False;arm_executions=[];native_executions=[]
    arm_executors,arm_execute=0x10600000,0x1007d000

    def native_execute(action,model):
        if model!=0x1234:raise RuntimeError('Native Action model differs')
        native_executions.append(action-1)
    execution_callback=execute_type(native_execute)

    def arm_execution(uc,address,size,context):
        if uc.reg_read(UC_ARM_REG_R1)!=0x1234:raise RuntimeError('ARM Action model differs')
        arm_executions.append(uc.reg_read(UC_ARM_REG_R0)-1)
        uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
    arm.uc.hook_add(UC_HOOK_CODE,arm_execution,begin=arm_execute,end=arm_execute)

    def arm_listener(uc,address,size,context):
        # C signature: context, event, index pointer, count.
        from unicorn.arm_const import UC_ARM_REG_R2, UC_ARM_REG_R3
        if uc.reg_read(UC_ARM_REG_R0)!=0x1234:raise RuntimeError('ARM callback context differs')
        count=uc.reg_read(UC_ARM_REG_R3)
        indices=list(struct.unpack(f'<{count}I',uc.mem_read(uc.reg_read(UC_ARM_REG_R2),count*4)))
        arm_trace.append([uc.reg_read(UC_ARM_REG_R1),indices,arm.read32(arm_state+12)])
        if rearm:uc.mem_write(arm_state+12,struct.pack('<I',1))
        uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    arm.uc.hook_add(UC_HOOK_CODE,arm_listener,begin=arm_callback,end=arm_callback)
    source=INPUT/'unpacked/files/assets/animations/moves.xml';before=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot())
    original=OriginalActionDispatch();digest=hashlib.sha256()
    cases=owners=notifications=selected_total=predicate_calls=rearms=0
    fixtures=[('empty',[],[0,3,0xffffffff]),
        ('wrap',[{'player':1,'kind':0,'value':x} for x in (0,0xffffffff,0xfffffffc,0x80000000,0)],
         [0,1,2,3,4,0x7fffffff,0x80000000,0xffffffff])]
    entries=[(m.get('Name'),[action_base(n) for n in m.findall('Actions/*')],None,int(m.get('FirstFrame','0')))
             for m in root.find('Moves') if m.find('Actions') is not None]
    entries += [(name,rows,working,0xffffffff) for name,rows,working in fixtures]
    for owner,rows,indices,first in entries:
        original.prepare(rows)
        packed=b''.join(struct.pack('<3I',r['player'],r['kind'],r['value']) for r in rows)
        native_rows=C.create_string_buffer(packed);scratch=(C.c_uint32*max(1,len(rows)))()
        executors=(Executor*len(rows))(*(Executor(i+1,execution_callback) for i in range(len(rows))))
        if rows:arm.uc.mem_write(arm_executors,b''.join(struct.pack('<2I',i+1,arm_execute) for i in range(len(rows))))
        if packed:arm.uc.mem_write(arm_rows,packed)
        if indices is None:
            indices={0,1,2,3,0xffffffff}
            for row in rows:
                if row['kind']==0:
                    for d in (-1,0,1):
                        frame=(row['value']+d)&0xffffffff
                        indices.add(frame)
                        indices.add((frame-first+2)&0xffffffff)
        for physics in (0,1):
            for working in sorted(indices):
                for changed,boundary in ((0,0),(1,0),(0,1),(1,1),(0xa5,0x80)):
                    state=[first,working,physics,changed,boundary]
                    frame=working if physics else (first+max(working-2,0))&0xffffffff
                    wanted=[i for i,r in enumerate(rows) if r['kind']==0 and r['value']==frame] if changed and boundary else []
                    # Include listener rearming only with matching actions; it
                    # proves the original does not clear +52 after notification.
                    rearm=bool(owner=='wrap' and wanted and changed==1 and boundary==1)
                    trace,after,predicates=original.dispatch(state,rearm)
                    expected=[[4,wanted,0]] if wanted else []
                    expected_after=(1 if rearm else 0) if changed and boundary else changed
                    expected_predicates=[(i,frame,0) for i in range(len(rows))] if changed and boundary else []
                    if trace!=expected or after!=expected_after or predicates!=expected_predicates:
                        raise RuntimeError(f'Original Action dispatch differs: {owner}/{state}: {trace,after,predicates}')
                    if original.executions!=wanted:raise RuntimeError('Real model listener Action order differs')
                    native_state=(C.c_uint32*5)(*state);count=C.c_uint32(0xdeadbeef);native_trace=[]
                    def listener(ctx,event,values,n):
                        native_trace.append([event,list(values[:n]),native_state[3]])
                        if rearm:native_state[3]=1
                    callback=callback_type(listener)
                    result=native.sf2_actions_dispatch(native_state,native_rows,len(rows),scratch,len(rows),C.byref(count),callback,0x1234)
                    if result or count.value!=len(wanted) or native_trace!=trace or list(native_state)!=[first,working,physics,after,boundary]:
                        raise RuntimeError('Native Action dispatch differs')
                    arm.uc.mem_write(arm_state,struct.pack('<5I',*state));arm_trace.clear()
                    result=arm.call(arm.symbols['sf2_actions_dispatch'],arm_state,arm_rows,len(rows),arm_scratch,len(rows),arm_count,arm_callback,0x1234)
                    if result or arm.read32(arm_count)!=len(wanted) or arm_trace!=trace or bytes(arm.uc.mem_read(arm_state,20))!=struct.pack('<5I',first,working,physics,after,boundary):
                        raise RuntimeError('ARM11 Action dispatch differs')
                    native_executions.clear();arm_executions.clear()
                    if native.sf2_actions_execute(executors,len(rows),scratch,len(wanted),0x1234):
                        raise RuntimeError('Native model listener failed')
                    if arm.call(arm.symbols['sf2_actions_execute'],arm_executors,len(rows),arm_scratch,len(wanted),0x1234):
                        raise RuntimeError('ARM model listener failed')
                    if native_executions!=original.executions or arm_executions!=original.executions:
                        raise RuntimeError('Portable real model listener execution order differs')
                    digest.update(json.dumps([owner,state,trace,after,predicates],separators=(',',':')).encode())
                    cases+=1;notifications+=len(trace);selected_total+=len(wanted);predicate_calls+=len(predicates);rearms+=int(rearm)
        owners+=1
        if owners%100==0:print(f'Action gate: {owners} lists / {cases} calls',flush=True)
    caller_cases,caller_digest=original.verify_caller()
    if sha256(source.read_bytes())!=before:raise RuntimeError('Source moves.xml changed')
    report={'source_sha256':before,'source_files_unchanged':True,'action_lists_compared':owners,
        'dispatch_calls':cases,'notifications':notifications,'selected_action_indices':selected_total,
        'predicate_calls':predicate_calls,'listener_rearm_cases':rearms,'result_sha256':digest.hexdigest(),
        'original_caller_gate_checks':caller_cases,'original_caller_result_sha256':caller_digest,
        'armv6k_elf_sha256':sha256(arm_path.read_bytes()),'arm_float_abi':'hardfp' if args.hard_float else 'softfp',
        'original_execution':['0x4a44eff8 gate/selection/vector','0x4a452640 frame predicate',
            '0x4a2024c4 observer constructor','0x4a2025c4 listener registration',
            '0x4a202560 event dispatch','0x4a202330 ARM C++ member invocation','0x4a49446c real model listener'],
        'fixtures':['base Action fields populated from separately verified prepared XML',
            'only final Action vtable+8 bodies are recording thunks; model listener and observer execute',
            'allocator fill 0xA5; original member pointer adjusts this by -0x114',
            'empty list, uint32 wrap, noncanonical true bytes and rearm during notification'],
        'implementation_sha256':{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in
            [ROOT/'tools/verify-action-dispatch.py',ROOT/'tools/sf2_action_assets.py',ROOT/'tools/sf2_move_document.py',
             ROOT/'tools/sf2_recovery.py',module,ROOT/'engine/include/sf2/action.h']},
        'limitations':['C callback has typed borrowed indices instead of guest Action pointers',
            'Action payload execution is not covered; model listener forwarding is exercised',
            'f1cc caller-order fixtures observe/skip interval boundary; full pose-loop integration remains',
            'No pose-loop/interval integration, collisions, damage or complete game']}
    (output/('action-dispatch'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: original/native/ARM11 Action gate: {cases} calls, {notifications} real observer notifications',flush=True)


if __name__=='__main__':main()
