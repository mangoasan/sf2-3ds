#!/usr/bin/env python3
"""Run real ItemInfo construction, compare its supported text subset on C/ARM11.

Also run CreatePlayer's original factory through every actual child ItemInfo,
without the opaque ItemInfo boundary used in the earlier factory report.
"""
import argparse
import ctypes as C
import hashlib
import itertools
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET

from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256
from sf2_move_document import preprocess
from sf2_action_assets import action_base
from sf2_attack_assets import guest_string
from sf2_item_assets import FIELDS,DEVICES,OriginalItems,item_input,item_base


class Text(C.Structure):_fields_=[('data',C.c_void_p),('length',C.c_size_t)]
class ItemInput(C.Structure):_fields_=[('fields',Text*11)]
class ItemBase(C.Structure):_fields_=[('fields',Text*7),('name_hash',C.c_uint32),('subtype_hash',C.c_uint32)]


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args();suffix='-hardfp' if args.hard_float else '';output=ROOT/'build/recovery'
    module=ROOT/'engine/src/item.c'
    flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-I',str(ROOT/'engine/include')]
    library=output/('libsf2-item'+suffix+'.so')
    subprocess.run(flags+['-O2','-shared','-fPIC',str(module),'-o',str(library)],check=True)
    native=C.CDLL(str(library));native.sf2_item_base_init.argtypes=[C.c_void_p,C.c_void_p,C.c_uint32,C.c_uint32]
    arm_path=output/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm=Arm11Reader(arm_path);original=OriginalItems();digest=hashlib.sha256()
    arm_input,arm_output,arm_strings=0x10400000,0x10401000,0x10500000

    def compare_portable(node,expected,device,china):
        values=[s.encode() for s in item_input(node)]
        strings=[C.create_string_buffer(s) for s in values]
        native_input=ItemInput((Text*11)(*(Text(C.addressof(s),len(v)) for s,v in zip(strings,values))))
        out=ItemBase()
        if native.sf2_item_base_init(C.byref(out),C.byref(native_input),DEVICES[device],china):raise RuntimeError('Native Item base failed')
        actual={'fields':[C.string_at(t.data,t.length).decode() if t.length else '' for t in out.fields],
                'name_hash':out.name_hash,'subtype_hash':out.subtype_hash}
        if actual!=expected:raise RuntimeError('Native Item base differs')
        pointer=arm_strings;refs=[]
        for value in values:
            arm.uc.mem_write(pointer,value+b'\0');refs.extend((pointer,len(value)));pointer+=len(value)+1
        arm.uc.mem_write(arm_input,struct.pack('<22I',*refs))
        if arm.call(arm.symbols['sf2_item_base_init'],arm_output,arm_input,DEVICES[device],china):raise RuntimeError('ARM Item base failed')
        refs=list(struct.unpack('<16I',arm.uc.mem_read(arm_output,64)))
        actual={'fields':[bytes(arm.uc.mem_read(refs[i],refs[i+1])).decode() if refs[i+1] else '' for i in range(0,14,2)],
                'name_hash':refs[14],'subtype_hash':refs[15]}
        if actual!=expected:raise RuntimeError('ARM Item base differs')

    source=INPUT/'unpacked/files/assets/animations/moves.xml';before=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot())
    creates=[n for m in root.find('Moves') for n in m.findall('Actions/CreatePlayer')]
    nodes=[n for a in creates for n in a];source_count=len(nodes)
    fixtures=['<Item/>','<Other Type="Weapon"/>',
        '<Item Name="Тест" Type="Weapon" SubType="Nunchaku" Model="m" CopyParentType="Magic" CopyParentSubtype="x" IphoneID="i" IpadHDID="p" AndroidID="a" WinPhoneID="w" ChineseID="c"/>',
        '<Item Name="" Type="" SubType="" Model="" CopyParentType="" AndroidID="" ChineseID=""/>',
        '<Item Name="abcdefghijabcdefghijabcdefghijabcdefghijabcdefghij" SubType="鏡" IphoneID="only-i"/>']
    nodes += [ET.fromstring(s) for s in fixtures]
    cases=real_creates=create_items=0
    # Initialized masked-number keys vary independently of the actual values.
    keys=[((0x13579bdf,0x2468ace0),0x10203040),((0xffffffff,0x80000000),0xfedcba98)]
    for index,node in enumerate(nodes):
        item_input(node)
        for device,china,(key64,key32) in itertools.product(DEVICES,(0,1),keys):
            expected=item_base(node,device,china)
            actual=original.load_item(node,device,china,key64,key32)
            if actual!=expected:raise RuntimeError(f'Original Item base differs: {index}/{device}/{china}: {actual} vs {expected}')
            compare_portable(node,expected,device,china)
            digest.update(json.dumps([index,device,china,expected],sort_keys=True,separators=(',',':')).encode());cases+=1
        if (index+1)%50==0:print(f'ItemInfo: {index+1}/{len(nodes)} children / {cases} cases',flush=True)
    # Every source CreatePlayer: retain the real ItemInfo constructor and order.
    for index,node in enumerate(creates):
        for china in (0,1):
            original.environment('android',china)
            child=original.parse_action(node);original.uc.mem_write(0x4a9039c8,bytes(12))
            start=dict(original.executed)
            result=original.call(0x4a4582ac,child)
            actual_base={'player':original.read32(result+4),'kind':original.read32(result+0x14),'value':original.read32(result+0x18)}
            if actual_base!=action_base(node) or guest_string(original,result+0x28)!=node.get('Name',''):
                raise RuntimeError('Real CreatePlayer header differs')
            begin,end=original.read32(result+0x1c),original.read32(result+0x20)
            addresses=[original.read32(p) for p in range(begin,end,4)]
            wanted=[item_base(n,'android',china) for n in node]
            actual=[original.base(p) for p in addresses]
            if actual!=wanted or any(original.executed[a]-start[a]!=len(node) for a in start):
                raise RuntimeError('Real CreatePlayer ItemInfo execution/order differs')
            original.observe_create_forwarding=True;original.create_forwarded=None
            execute=original.read32(original.read32(result)+8)
            returned=original.call(execute,result,0x10380000)
            if returned!=0x76543210 or original.create_forwarded!=(0x10380000,addresses,node.get('Name','')):
                raise RuntimeError('Real CreatePlayer execute thunk forwarded wrong item span/name/model')
            original.observe_create_forwarding=False
            for n,expected in zip(node,wanted):compare_portable(n,expected,'android',china)
            digest.update(json.dumps([index,china,actual],sort_keys=True,separators=(',',':')).encode())
            real_creates+=1;create_items+=len(node)
    for node in (ET.fromstring('<Item Price="7"/>'),ET.fromstring('<Item><Perks/></Item>')):
        try:item_input(node)
        except ValueError:pass
        else:raise RuntimeError('Unsupported Item input silently accepted')
    if sha256(source.read_bytes())!=before:raise RuntimeError('Source XML changed')
    executable=output/('test-item'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-fno-omit-frame-pointer','-g',str(module),str(ROOT/'engine/tests/test_item.c'),'-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
    report={'source_sha256':before,'source_files_unchanged':True,'source_create_player_children':source_count,
        'unique_source_child_xml':len({ET.tostring(n) for n in nodes[:source_count]}),'extra_item_fixtures':len(fixtures),
        'item_base_cases':cases,'real_create_player_factory_cases':real_creates,'real_factory_item_constructions':create_items,
        'create_player_execute_forwarding_checks':real_creates,
        'original_item_functions_executed':{hex(a):n for a,n in original.executed.items()},
        'result_sha256':digest.hexdigest(),'armv6k_elf_sha256':sha256(arm_path.read_bytes()),'arm_float_abi':'hardfp' if args.hard_float else 'softfp',
        'native_sanitizers':'ASan + UBSan passed',
        'original_execution':['pugixml','0x4a258770 ItemInfo derived constructor','0x4a2580d0 base ItemInfo constructor',
            '0x4a25718c XML ItemInfo load','0x4a4582ac CreatePlayer factory','0x4a45323c/0x4a452a68 CreatePlayer constructor/parser',
            '0x4a45281c/0x4a49a5b4 CreatePlayer execute forwarding'],
        'fixtures':['s3eConfigGetString(MYSETTINGS,Device) returns explicit platform string',
            'China and commercial-attribute singleton guards already initialized; dynamic commercial attributes empty',
            'masked-number static keys initialized with two fixed distinct key sets; actual numeric functions execute',
            'allocator fill 0xA5; no ItemInfo hook or replacement of constructors/parsers',
            'CreatePlayer execute observes/skips full model factory boundary 0x4a49a410; verifies original item span/name/model arguments'],
        'implementation_sha256':{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in
            [ROOT/'tools/verify-items.py',ROOT/'tools/sf2_item_assets.py',ROOT/'tools/sf2_action_assets.py',ROOT/'tools/sf2_attack_assets.py',
             ROOT/'tools/sf2_move_document.py',ROOT/'tools/sf2_recovery.py',module,ROOT/'engine/include/sf2/item.h',ROOT/'engine/tests/test_item.c']},
        'limitations':['C supports text/hash subset used by CreatePlayer; commercial fields/perks/upgrades are rejected by preparer',
            'Source children cover Type/Name/CopyParent selectors; extra fixtures cover platform ID selection and UTF-8 hashes',
            'Full ItemInfo constructor executes only in original oracle; C has borrowed spans, not full C++ ItemInfo',
            'Catalog lookup, resolved equipment, combined models, child runtime creation and ownership remain',
            'No full game or real hardware validation']}
    (output/('item'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: original/native/ARM11 Item subset: {cases} cases; {real_creates} real CreatePlayer loads / {create_items} real ItemInfo constructors',flush=True)

if __name__=='__main__':main()
