#!/usr/bin/env python3
"""Original Perk registry, Item applied references and actual destructor order."""
import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_perk_runtime_assets import OriginalPerkRuntime
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1


class Registry(C.Structure):
    _fields_=[('objects',C.POINTER(C.c_uint32)),('count',C.c_uint32)]
class Reference(C.Structure):
    _fields_=[('object',C.c_uint32),('specialized',C.c_uint32)]
class Item(C.Structure):
    _fields_=[('perks',C.POINTER(Reference)),('perk_count',C.c_uint32),
              ('applied',C.POINTER(Reference)),('applied_count',C.c_uint32)]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args();suffix='-hardfp' if args.hard_float else ''
    out=ROOT/'build/recovery'
    paths=[INPUT/'unpacked/files/assets'/n for n in ('perks.xml','list.xml','internalSettings.xml')]+[INPUT/'ShadowFight2.elf']
    hashes={p:sha256(p.read_bytes()) for p in paths}
    original=OriginalPerkRuntime();original.prepare(paths[0].read_bytes());objects=original.load_cache();original.checkpoint()
    trace=[];destroy_entries=[];recording=False;observed_item=None
    def observe_destroy(uc,address,size,context):
        if recording:destroy_entries.append(uc.reg_read(UC_ARM_REG_R0))
    def observe_removed(uc,address,size,context):
        if not recording:return
        obj=uc.reg_read(UC_ARM_REG_R0)
        state=[obj,original.registry()]
        if observed_item:
            state += [(original.read32(observed_item+0x14)-original.read32(observed_item+0x10))//4,
                      (original.read32(observed_item+0x2c)-original.read32(observed_item+0x28))//4]
        trace.append(state)
    original.uc.hook_add(UC_HOOK_CODE,observe_destroy,begin=0x4a6dc038,end=0x4a6dc038)
    original.uc.hook_add(UC_HOOK_CODE,observe_removed,begin=0x4a6daaac,end=0x4a6daaac)
    flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-I',str(ROOT/'engine/include')]
    module=ROOT/'engine/src/perk_lifetime.c';library=temp_path('libsf2-perk-ownership'+suffix+'.so')
    subprocess.run(flags+['-O2','-shared','-fPIC',str(module),'-o',str(library)],check=True)
    native=C.CDLL(str(library));callback_type=C.CFUNCTYPE(None,C.c_void_p,C.c_uint32)
    native.sf2_perk_registry_remove.argtypes=[C.c_void_p,C.c_uint32]
    native.sf2_perk_registry_clear.argtypes=[C.c_void_p,callback_type,C.c_void_p]
    native.sf2_perk_item_release_applied.argtypes=[C.c_void_p,C.c_void_p,callback_type,C.c_void_p]
    arm_path=out/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm=Arm11Reader(arm_path);arm.uc.mem_write(0x10008000,bytes.fromhex('1eff2fe1')) # bx lr, real callback boundary
    arm_trace=[];arm_item=False
    def arm_callback(uc,address,size,context):
        reg=arm.read32(0x10400000);count=arm.read32(0x10400004)
        state=[uc.reg_read(UC_ARM_REG_R1),[arm.read32(reg+i*4) for i in range(count)]]
        if arm_item:state += [arm.read32(0x10420004),arm.read32(0x1042000c)]
        arm_trace.append(state)
    arm.uc.hook_add(UC_HOOK_CODE,arm_callback,begin=0x10008000,end=0x10008000)
    digest=hashlib.sha256();catalog_aliases=0
    listing=ET.parse(paths[1]).getroot().find('Items')
    def vector(m,address):
        return [m.read32(p) for p in range(m.read32(address),m.read32(address+4),4)]
    # Actual full Item + clone destruction: ordinary reference vectors never own all their Perks.
    for i,node in enumerate(listing):
        original.rewind();doc=original.parse_document(ET.tostring(node),0x10022000)
        pointer=original.read32(original.child(doc,'Item',0x10006030));item=original.OBJECT
        original.uc.mem_write(item,bytes([0xa5])*600)
        original.call(0x4a258770,item,pointer,0x10009080,0x10009080)
        clone=original.call(0x4a25acd8,item)
        if vector(original,item+0x28) or vector(original,clone+0x28):
            raise RuntimeError('source catalog unexpectedly has applied owned Perks')
        refs=vector(original,item+0x10)+vector(original,item+0x1c)
        before=original.registry();trace.clear();destroy_entries.clear();recording=True
        original.call(original.read32(original.read32(clone)+4),clone)
        original.call(original.read32(original.read32(item)+4),item)
        recording=False
        if trace or destroy_entries or original.registry()!=before:
            raise RuntimeError('Item destruction deleted ordinary shared/private Perk references')
        if any(original.read32(p)!=0x4a8edaa8 for p in refs):raise RuntimeError('Item destroyed referenced Perk')
        catalog_aliases+=len(refs)
        digest.update(json.dumps([i,len(refs),len(before)],separators=(',',':')).encode())
        if (i+1)%100==0:print(f'Perk ownership Item/clone destructors: {i+1}/{len(listing)}',flush=True)

    applied_cases=0;applied_destroyed=0;cloned_applied=0
    for main_slots,applied_slots in [([],[]),([0,1],[]),([0,1],[0]),([0,1],[1]),
          ([0,1,2,3],[1,0,3]),([0,1,2,3],[3,2,1,0]),([0,0,1],[0,0]),
          ([0],[1]),([1,1,0],[1]),([],[1,3]),([0,2],[0,2]),([3,1],[0,2])]:
        original.rewind()
        private=[]
        for name in ('PERK_HELM_BREAKER','PERK_DOUBLE_SWEEP'):
            request=ET.Element('Perk',Name=name);ET.SubElement(request,'Set')
            private.append(original.request(request))
        pool=[objects[0],private[0],objects[2],private[1]]
        main=[pool[i] for i in main_slots];applied=[pool[i] for i in applied_slots]
        doc=original.parse_document(b'<Item Name="ownership-fixture"/>',0x10022000)
        pointer=original.read32(original.child(doc,'Item',0x10006030));item=original.OBJECT
        original.call(0x4a258770,item,pointer,0x10009080,0x10009080)
        for offset,values in ((0x10,main),(0x28,applied)):
            memory=original.call(0x4a78f3e8,max(4,len(values)*4))
            if values:original.uc.mem_write(memory,struct.pack('<%dI'%len(values),*values))
            original.uc.mem_write(item+offset,struct.pack('<3I',memory,memory+len(values)*4,memory+len(values)*4))
        clone=original.call(0x4a25acd8,item)
        if vector(original,clone+0x28)!=applied:raise RuntimeError('clone changed applied pointer identity')
        cloned_applied+=len(applied)
        initial_registry=original.registry()
        refs=[(p,int(original.uc.mem_read(p+0xdc,1)[0]!=0)) for p in main]
        owned=[(p,int(original.uc.mem_read(p+0xdc,1)[0]!=0)) for p in applied]
        trace.clear();destroy_entries.clear();observed_item=item;recording=True
        original.call(0x4a2539a0,item)
        recording=False;observed_item=None
        expected_trace=list(trace);expected_perks=vector(original,item+0x10);expected_registry=original.registry()
        if vector(original,item+0x28):raise RuntimeError('applied vector not cleared')
        if destroy_entries!=[p for p,flag in owned if flag]:raise RuntimeError('applied private destructor order differs')
        # C typed destructor callback observes registry removal and Item state at the original boundary.
        nr=(C.c_uint32*len(initial_registry))(*initial_registry);registry=Registry(nr,len(nr))
        nm=(Reference*len(refs))(*(Reference(*v) for v in refs));na=(Reference*len(owned))(*(Reference(*v) for v in owned))
        ni=Item(nm,len(nm),na,len(na));native_trace=[]
        @callback_type
        def cb(context,obj):native_trace.append([obj,list(nr[:registry.count]),ni.perk_count,ni.applied_count])
        if native.sf2_perk_item_release_applied(C.byref(ni),C.byref(registry),cb,None):raise RuntimeError('C applied release failed')
        arm.uc.mem_write(0x10400000,struct.pack('<2I',0x10401000,len(initial_registry)))
        arm.uc.mem_write(0x10401000,struct.pack('<%dI'%len(initial_registry),*initial_registry))
        for address,values in ((0x10421000,refs),(0x10422000,owned)):
            if values:arm.uc.mem_write(address,b''.join(struct.pack('<2I',*v) for v in values))
        arm.uc.mem_write(0x10420000,struct.pack('<4I',0x10421000,len(refs),0x10422000,len(owned)))
        arm_trace.clear();arm_item=True
        ar=arm.call(arm.symbols['sf2_perk_item_release_applied'],0x10420000,0x10400000,0x10008000,0)
        arm_item=False
        ac=arm.read32(0x10420004);rc=arm.read32(0x10400004)
        if ar or native_trace!=expected_trace or arm_trace!=expected_trace:
            raise RuntimeError('applied destruction trace differs original/C/ARM')
        if [r.object for r in nm[:ni.perk_count]]!=expected_perks or [arm.read32(0x10421000+j*8) for j in range(ac)]!=expected_perks:
            raise RuntimeError('applied Perks removal differs')
        if list(nr[:registry.count])!=expected_registry or [arm.read32(0x10401000+j*4) for j in range(rc)]!=expected_registry:
            raise RuntimeError('applied registry removal differs')
        if ni.applied_count or arm.read32(0x1042000c):raise RuntimeError('C/ARM applied count not cleared')
        digest.update(json.dumps([main_slots,applied_slots,expected_perks,expected_trace],separators=(',',':')).encode())
        applied_cases+=1;applied_destroyed+=len(destroy_entries)

    # Genuine global reverse sweeps; nulls remain visible until the final reset.
    sweep_total=0;sweep_cases=0
    for with_nulls in (False,True):
        original.rewind()
        for index in (3,2,148):
            request=ET.Element('Perk',Name=dict(original.loaded_xml[objects[index]][1])['Name'])
            ET.SubElement(request,'Set');private=original.request(request)
        initial=original.registry()
        if with_nulls:
            initial=[objects[0],0,private,0,objects[2],0]
            original.uc.mem_write(0x10040000,struct.pack('<6I',*initial))
            original.uc.mem_write(0x4a90d294,struct.pack('<3I',0x10040000,0x10040018,0x10040018))
        trace.clear();destroy_entries.clear();recording=True
        original.call(0x4a6dab00)
        recording=False
        if original.registry() or destroy_entries!=[p for p in reversed(initial) if p] or [s[0] for s in trace]!=destroy_entries:
            raise RuntimeError('original global teardown is not reverse registry order')
        nr=(C.c_uint32*len(initial))(*initial);registry=Registry(nr,len(nr));native_trace=[]
        @callback_type
        def cb(context,obj):native_trace.append([obj,list(nr[:registry.count])])
        if native.sf2_perk_registry_clear(C.byref(registry),cb,None):raise RuntimeError('C sweep failed')
        arm.uc.mem_write(0x10400000,struct.pack('<2I',0x10401000,len(initial)))
        arm.uc.mem_write(0x10401000,struct.pack('<%dI'%len(initial),*initial));arm_trace.clear()
        ar=arm.call(arm.symbols['sf2_perk_registry_clear'],0x10400000,0x10008000,0)
        if ar or registry.count or arm.read32(0x10400004) or native_trace!=trace or arm_trace!=trace:
            raise RuntimeError('global sweep differs original/C/ARM')
        digest.update(json.dumps(trace,separators=(',',':')).encode())
        sweep_total+=len(destroy_entries);sweep_cases+=1
    # First-occurrence stable unregister includes duplicates and absent IDs.
    remove_cases=0
    for values,target in [([],1),([1],1),([1],2),([1,2,3],1),([1,2,3],2),([1,2,3],3),([1,2,1],1)]:
        original.rewind();original.uc.mem_write(0x10040000,struct.pack('<%dI'%len(values),*values))
        original.uc.mem_write(0x4a90d294,struct.pack('<3I',0x10040000,0x10040000+len(values)*4,0x10040100))
        original.call(0x4a6dab78,target);expected=original.registry()
        nr=(C.c_uint32*len(values))(*values);registry=Registry(nr,len(nr))
        result=native.sf2_perk_registry_remove(C.byref(registry),target)
        arm.uc.mem_write(0x10400000,struct.pack('<2I',0x10401000,len(values)))
        if values:arm.uc.mem_write(0x10401000,struct.pack('<%dI'%len(values),*values))
        ar=arm.call(arm.symbols['sf2_perk_registry_remove'],0x10400000,target)
        if result!=int(target not in values) or ar!=result or list(nr[:registry.count])!=expected or [arm.read32(0x10401000+j*4) for j in range(arm.read32(0x10400004))]!=expected:
            raise RuntimeError('registry unregister differs')
        remove_cases+=1
    test=ROOT/'engine/tests/test_perk_lifetime.c';exe=temp_path('test-perk-lifetime-sanitize')
    subprocess.run(flags+['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer',str(module),str(test),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('source changed')
    implementation=['tools/verify-perk-ownership.py','tools/sf2_perk_runtime_assets.py','tools/sf2_perk_assets.py',
                    'engine/src/perk_lifetime.c','engine/include/sf2/perk_lifetime.h','engine/tests/test_perk_lifetime.c','engine/Makefile']
    implementation += ['tools/'+p for p in ('sf2_recovery.py','sf2_move_assets.py','sf2_move_document.py',
        'sf2_item_data_assets.py','sf2_item_assets.py','sf2_action_assets.py','sf2_attack_assets.py','sf2_interval_assets.py')]
    implementation += ['engine/tests/arm_memory.c']
    report=dict(status='passed',catalog_items_and_clones_destroyed=len(listing),ordinary_perk_aliases_preserved=catalog_aliases,
        applied_release_cases=applied_cases,applied_private_destructors=applied_destroyed,
        cloned_applied_pointer_identities=cloned_applied,global_sweep_real_perk_destructors=sweep_total,global_sweep_cases=sweep_cases,
        registry_remove_cases=remove_cases,result_sha256=digest.hexdigest(),native_sanitizers='ASan + UBSan passed',
        source_files_unchanged=True,source_hashes={p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        implementation_sha256={p:sha256((ROOT/p).read_bytes()) for p in implementation},
        armv6k_elf_sha256=sha256(arm_path.read_bytes()),arm_float_abi='hardfp' if args.hard_float else 'softfp',
        original_execution=['full real Item/base clone deleting destructors','Item applied cleanup 0x4a2539a0',
            'global unregister 0x4a6dab78','global reverse clear 0x4a6dab00','real Perk 0x4a6dc038/0x4a6dc250 and nested Trigger destructors'],
        fixtures=['real nonempty Perk cache and locale/Settings from Perk oracle','new/delete bounded arena; memory is not actually reclaimed',
            'explicit applied vector fixtures, stable callbacks; duplicate private deletion rejected in C'],
        limitations=['C implements registry and applied-reference destruction order, not full object/Trigger/modifier destructor bodies',
            'No reference counting: ordinary Item aliases may dangle after an applied private owner is destroyed',
            'Clone also shares populated applied vector pointers; destroying both owners requires caller lifetime discipline',
            'No full modified equipment, ModelObject/pose-loop integration, graphics, combat or real hardware'])
    (out/('perk-ownership'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: {len(listing)} Item/clone destructor pairs, {applied_cases} applied cases, {sweep_total} real Perk sweep destructors',flush=True)


if __name__=='__main__':main()
