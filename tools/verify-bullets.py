#!/usr/bin/env python3
"""Original AddBullets virtual method, model handlers and actual observers vs C/ARM11."""
import argparse
import ctypes as C
import hashlib
import itertools
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_R4,UC_ARM_REG_LR,UC_ARM_REG_PC
from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256
from sf2_action_assets import OriginalActions,action_base
from sf2_move_document import preprocess

def pack(rows):return b''.join(struct.pack('<7I',*r) for r in rows)
def unpack(raw):return [list(struct.unpack_from('<7I',raw,i)) for i in range(0,len(raw),28)]

def mutate(rows,tag,index,payload,mode,fired):
    if fired:return False
    if mode==1 and tag=='notify' and payload[0]==17:
        rows[index][4]=5
    elif mode==2 and tag=='notify':rows[index][1]=0
    elif mode==3 and tag=='notify' and payload[0]==16:
        rows[index][2]=0x3f800000;rows[index][3]=0
    elif mode==4 and tag=='notify':rows[0][0]=1 if rows[0][0]==0xffffffff else 0xffffffff
    elif mode==5 and tag=='diagnostic':
        rows[index][2]=0x40000000;rows[index][3]=0;rows[index][1]=1
    elif mode==6 and tag=='notify' and payload[0]==17 and payload[1]==0xbf800000:
        rows[index][4]=0
    else:return False
    return True


class OriginalBullets(OriginalActions):
    MODELS,INFO,STRIDE,CALLBACK,MEMBER,VECTOR=0x10300000,0x10310000,0x800,0x1007d000,0x10071000,0x10072000
    OFFSETS=(0x620,None,0x6ec,0x6f0,0x6f4,0x684,0x688)
    def __init__(self):
        super().__init__();self.allocation_fill=0xa5
        self.uc.hook_add(UC_HOOK_CODE,self.listener,begin=self.CALLBACK,end=self.CALLBACK)
        self.uc.hook_add(UC_HOOK_CODE,self.listener,begin=self.CALLBACK+4,end=self.CALLBACK+4)

    def address(self,index):return self.MODELS+index*self.STRIDE
    def text(self,pointer):
        data=bytearray()
        while True:
            b=self.uc.mem_read(pointer+len(data),1)[0]
            if not b:return bytes(data)
            data.append(b)

    def error(self,uc,address,size,context):
        if address!=0x4a1d5570 or not self.text(uc.reg_read(UC_ARM_REG_R0)).startswith(b'Wrong magic count'):
            raise RuntimeError(f'Unexpected original error {address:#x}')
        index=(uc.reg_read(UC_ARM_REG_R4)-self.MODELS)//self.STRIDE
        value=uc.reg_read(UC_ARM_REG_R1);rows=self.state()
        self.trace.append(['diagnostic',index,value,rows])
        updated=[r[:] for r in rows]
        if mutate(updated,'diagnostic',index,[value],self.mode,self.fired):
            self.set_state(updated);self.fired=True
        uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    def load(self,node):
        child=self.parse_action(node)
        self.uc.mem_write(0x4a9039c8,bytes(12));self.uc.mem_write(0x4a90ca34,b'\0')
        self.action=self.call(0x4a4582ac,child)
        self.uc.mem_write(self.VECTOR+0x40,struct.pack('<2I',self.action,0))
        self.uc.mem_write(self.VECTOR,struct.pack('<3I',self.VECTOR+0x40,self.VECTOR+0x44,self.VECTOR+0x44))
        for i in range(3):
            model=self.address(i);self.uc.mem_write(model,bytes([0xa5])*self.STRIDE)
            self.call(0x4a2024c4,model)
            self.uc.mem_write(model+0x1f4,struct.pack('<I',self.INFO+0x100*i))
            for event in (12,18):
                callback=self.CALLBACK if event==12 else self.CALLBACK+4
                self.uc.mem_write(self.MEMBER,struct.pack('<3I',model+0x114,callback,0xfffffdd8))
                self.call(0x4a2025c4,model,event,self.MEMBER)
        self.heap_mark=self.heap

    def state(self):
        rows=[]
        for i in range(3):
            address=self.address(i);parent=self.read32(address+0x620)
            row=[(parent-self.MODELS)//self.STRIDE if parent else 0xffffffff,
                 self.uc.mem_read(self.INFO+0x100*i+0x8d,1)[0]]
            row.extend(self.read32(address+offset) for offset in self.OFFSETS[2:])
            rows.append(row)
        return rows

    def set_state(self,rows):
        for i,row in enumerate(rows):
            self.uc.mem_write(self.address(i)+0x620,struct.pack('<I',0 if row[0]==0xffffffff else self.address(row[0])))
            self.uc.mem_write(self.INFO+0x100*i+0x8d,bytes([row[1]]))
            for offset,value in zip(self.OFFSETS[2:],row[2:]):self.uc.mem_write(self.address(i)+offset,struct.pack('<I',value))

    def listener(self,uc,address,size,context):
        index=(uc.reg_read(UC_ARM_REG_R0)-self.MODELS)//self.STRIDE
        payload=list(struct.unpack('<4I',uc.mem_read(uc.reg_read(UC_ARM_REG_R1),16)))
        event=12 if address==self.CALLBACK else 18
        rows=self.state();self.trace.append(['notify',index,event,payload,rows])
        updated=[r[:] for r in rows]
        if mutate(updated,'notify',index,payload,self.mode,self.fired):self.set_state(updated);self.fired=True
        uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    def execute(self,rows,mode):
        self.heap=self.heap_mark;self.set_state(rows);self.mode=mode;self.fired=False;self.trace=[]
        self.call(0x4a49446c,self.MODELS,self.VECTOR)
        return self.state(),self.trace


def states(parent,count,fraction,enabled):
    rows=[[0xffffffff,enabled,fraction,count,count,0xffffffff,0xffffffff],
          [0xffffffff,enabled,fraction,1,0,19,29],
          [0xffffffff,enabled,fraction,0,1,39,49]]
    if parent:rows[0][0]=1
    if parent==2:rows[1][0]=2
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args();suffix='-hardfp' if args.hard_float else '';output=ROOT/'build/recovery'
    module=ROOT/'engine/src/bullets.c'
    flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-fno-fast-math','-ffp-contract=off','-I',str(ROOT/'engine/include')]
    library=output/('libsf2-bullets'+suffix+'.so')
    subprocess.run(flags+['-O2','-shared','-fPIC',str(module),'-o',str(library)],check=True)
    native=C.CDLL(str(library))
    notify_type=C.CFUNCTYPE(None,C.c_void_p,C.c_uint32,C.c_uint32,C.POINTER(C.c_uint32))
    diagnostic_type=C.CFUNCTYPE(None,C.c_void_p,C.c_uint32,C.c_uint32)
    native.sf2_bullets_apply.argtypes=[C.c_void_p,C.c_uint32,C.c_uint32,C.c_void_p,notify_type,diagnostic_type,C.c_void_p]
    arm_path=output/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm=Arm11Reader(arm_path);original=OriginalBullets()
    arm_models,arm_action,arm_notify,arm_diagnostic=0x10400000,0x10500000,0x1007e000,0x1007f000
    native_trace=[];arm_trace=[];mode=0;native_fired=arm_fired=False
    native_models=C.create_string_buffer(84)

    def native_notify(ctx,index,event,payload):
        nonlocal native_fired
        data=list(payload[:4]);rows=unpack(native_models.raw)
        native_trace.append(['notify',index,event,data,rows]);updated=[r[:] for r in rows]
        if mutate(updated,'notify',index,data,mode,native_fired):C.memmove(native_models,pack(updated),84);native_fired=True
    def native_diagnostic(ctx,index,value):
        nonlocal native_fired
        rows=unpack(native_models.raw);native_trace.append(['diagnostic',index,value,rows]);updated=[r[:] for r in rows]
        if mutate(updated,'diagnostic',index,[value],mode,native_fired):C.memmove(native_models,pack(updated),84);native_fired=True
    native_notify_fn=notify_type(native_notify);native_diagnostic_fn=diagnostic_type(native_diagnostic)

    def arm_callback(uc,address,size,context):
        nonlocal arm_fired
        if uc.reg_read(UC_ARM_REG_R0)!=0x1234:raise RuntimeError('ARM bullet context differs')
        index=uc.reg_read(UC_ARM_REG_R1);rows=unpack(bytes(uc.mem_read(arm_models,84)));updated=[r[:] for r in rows]
        if address==arm_notify:
            event=uc.reg_read(UC_ARM_REG_R2);data=list(struct.unpack('<4I',uc.mem_read(uc.reg_read(UC_ARM_REG_R3),16)))
            arm_trace.append(['notify',index,event,data,rows]);tag='notify'
        else:
            data=[uc.reg_read(UC_ARM_REG_R2)];arm_trace.append(['diagnostic',index,data[0],rows]);tag='diagnostic'
        if mutate(updated,tag,index,data,mode,arm_fired):uc.mem_write(arm_models,pack(updated));arm_fired=True
        uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))
    for address in (arm_notify,arm_diagnostic):arm.uc.hook_add(UC_HOOK_CODE,arm_callback,begin=address,end=address)
    source=INPUT/'unpacked/files/assets/animations/moves.xml';before=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot())
    nodes=[n for m in root.find('Moves') for n in m.findall('Actions/AddBullets')];source_count=len(nodes)
    nodes += [ET.fromstring(f'<AddBullets Type="{tag}" Value="{v}"/>') for tag in ('MagicBullet','RaidChargeBullet') for v in (0,1,-1,-2147483648,2147483647)]
    cases=events=diagnostics=mutations=0;digest=hashlib.sha256()
    fractions=(0,0x80000000,0x3f000000,0x3f800000,0x40000000,0x7f800000,0xff800000,0x7fc12345,0x7f812345)
    for number,node in enumerate(nodes):
        original.load(node);base=action_base(node)
        action=struct.pack('<5I',base['player'],base['kind'],base['value'],{'MagicBullet':0,'RaidChargeBullet':1}[node.get('Type')],int(node.get('Value','0'))&0xffffffff)
        native_action=C.create_string_buffer(action);arm.uc.mem_write(arm_action,action)
        configurations=[(*cfg,0) for cfg in itertools.product((0,1,2),(0,1,2,0xffffffff,0x80000000),fractions,(0,1))]
        configurations += [(parent,1,0x3f800000,0xa5,mutation) for parent in (0,1,2) for mutation in range(1,7)]
        for parent,count,fraction,enabled,mode in configurations:
            initial=states(parent,count,fraction,enabled)
            wanted,trace=original.execute(initial,mode)
            C.memmove(native_models,pack(initial),84);native_trace.clear();native_fired=False
            if native.sf2_bullets_apply(native_models,3,0,native_action,native_notify_fn,native_diagnostic_fn,0x1234):raise RuntimeError('Native bullets failed')
            if native_models.raw!=pack(wanted) or native_trace!=trace:raise RuntimeError(f'Native bullets differ: {number}/{parent,count,hex(fraction),enabled,mode}: {native_trace} != {trace}')
            arm.uc.mem_write(arm_models,pack(initial));arm_trace.clear();arm_fired=False
            if arm.call(arm.symbols['sf2_bullets_apply'],arm_models,3,0,arm_action,arm_notify,arm_diagnostic,0x1234):raise RuntimeError('ARM bullets failed')
            if bytes(arm.uc.mem_read(arm_models,84))!=pack(wanted) or arm_trace!=trace:raise RuntimeError('ARM bullets differ')
            digest.update(json.dumps([number,initial,mode,wanted,trace],separators=(',',':')).encode())
            cases+=1;events+=sum(t[0]=='notify' for t in trace);diagnostics+=sum(t[0]=='diagnostic' for t in trace);mutations+=int(original.fired)
        if (number+1)%10==0:print(f'AddBullets model: {number+1}/{len(nodes)} actions / {cases} cases',flush=True)
    if sha256(source.read_bytes())!=before:raise RuntimeError('Source XML changed')
    executable=output/('test-bullets'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-fno-omit-frame-pointer','-g',str(module),str(ROOT/'engine/tests/test_bullets.c'),'-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
    report={'source_sha256':before,'source_files_unchanged':True,'source_actions':source_count,'extra_action_fixtures':len(nodes)-source_count,
        'model_execution_cases':cases,'notifications':events,'range_diagnostics':diagnostics,'listener_mutation_cases':mutations,
        'result_sha256':digest.hexdigest(),'armv6k_elf_sha256':sha256(arm_path.read_bytes()),'arm_float_abi':'hardfp' if args.hard_float else 'softfp',
        'native_sanitizers':'ASan + UBSan passed',
        'original_execution':['pugixml and real AddBullets factory/parser','0x4a49446c model Action listener','0x4a452090 virtual thunk',
            '0x4a4970fc AddBullets apply','0x4a496e1c magic refresh','0x4a497054 raid refresh',
            '0x4a2024c4/0x4a2025c4/0x4a202560/0x4a202330 real observers'],
        'fixtures':['three explicit Model field fixtures; not complete ModelObject constructors',
            'only final event listener bodies record/mutate defined state; observer dispatch is real',
            'original diagnostic logger records call-time state and returns; no Marmalade logging',
            'parent chains, uint32 wrap, signed/unsigned count branches, NaN/Inf/negative zero, mutation between raid refreshes'],
        'implementation_sha256':{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in [ROOT/'tools/verify-bullets.py',
            ROOT/'tools/sf2_action_assets.py',ROOT/'tools/sf2_move_document.py',ROOT/'tools/sf2_recovery.py',module,
            ROOT/'engine/include/sf2/bullets.h',ROOT/'engine/include/sf2/action_payload.h',ROOT/'engine/tests/test_bullets.c']},
        'limitations':['Defined counter/notification subset with fixed lifetime; not complete actor/model construction',
            'Callbacks must preserve valid acyclic parent indices and live model storage',
            'No regeneration clock, projectile/effects, Fight listener bodies, collision or damage',
            'GUI lab does not execute these model handlers']}
    (output/('bullets'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: original/native/ARM11 AddBullets: {cases} cases, {events} notifications, {mutations} listener mutations',flush=True)

if __name__=='__main__':main()
