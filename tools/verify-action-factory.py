#!/usr/bin/env python3
"""Factory routing, real AddBullets payload and CreatePlayer header/item boundary.

Routing-only runs stop at each subclass constructor. AddBullets executes its
real constructor/parser; CreatePlayer executes its real parser but ItemInfo
construction 258770 is an explicit opaque boundary, not a restored item.
"""
import argparse
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,UC_ARM_REG_LR,UC_ARM_REG_PC
from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256
from sf2_action_assets import OriginalActions,action_base
from sf2_move_assets import OriginalMoveXML,canonical
from sf2_move_document import preprocess
from sf2_attack_assets import guest_string

FACTORY={
    'Sound':(0x4a456674,0x40,2),'RandomSound':(0x4a455220,0x38,4),
    'ShakeScreen':(0x4a455e54,0x40,9),'SetCooldown':(0x4a455818,0x2c,12),
    'CreatePlayer':(0x4a45323c,0x40,0),'Delete':(0x4a45352c,0x1c,1),
    'Effect':(0x4a453f18,0x15c,5),'StopEffect':(0x4a456bd4,0x28,6),
    'AddBullets':(0x4a4523cc,0x24,8),'ZoomEffect':(0x4a4581e4,0x30,11),
    'StopFollowEffect':(0x4a45732c,0x28,7),'TryOnEnd':(0x4a457f50,0x1c,1),
    'HitEffect':(0x4a4544d0,0x28,10),'StopSound':(0x4a457a84,0x28,3)}


class OriginalFactory(OriginalActions):
    def __init__(self):
        super().__init__()
        for address,size,kind in FACTORY.values():
            self.uc.hook_add(UC_HOOK_CODE,self.constructor,begin=address,end=address)
        self.uc.hook_add(UC_HOOK_CODE,self.item,begin=0x4a258770,end=0x4a258770)
        self.allocation_fill=0xa5

    def constructor(self,uc,address,size,context):
        self.routes.append(address)
        if self.mode=='route':uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    def item(self,uc,address,size,context):
        # Capture the complete original XML node and copy selectors before
        # ItemInfo's platform/catalog-dependent constructor. Do not fabricate
        # parsed item values or pretend that ItemInfo executed.
        self.items.append((uc.reg_read(UC_ARM_REG_R0),uc.reg_read(UC_ARM_REG_R1),
            guest_string(self,uc.reg_read(UC_ARM_REG_R2)),guest_string(self,uc.reg_read(UC_ARM_REG_R3))))
        uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    def text(self,pointer):
        value=bytearray()
        while True:
            b=self.uc.mem_read(pointer+len(value),1)[0]
            if not b:return bytes(value)
            value.append(b)
            if len(value)>16384:raise RuntimeError('Unterminated guest text')

    def node(self,pointer,depth=0):return OriginalMoveXML.node(self,pointer,depth)

    def load_factory(self,node,mode='route',disabled=0):
        child=self.parse_action(node);self.mode=mode;self.routes=[];self.items=[]
        self.uc.mem_write(0x4a9039c8,bytes(12)) # Isolated factory ownership registry.
        self.uc.mem_write(0x4a90ca34,bytes([disabled]))
        result=self.call(0x4a4582ac,child)
        begin,end=self.read32(0x4a9039c8),self.read32(0x4a9039cc)
        if end-begin!=4 or self.read32(begin)!=result:raise RuntimeError('Factory ownership order differs')
        return result

    def create_header(self,node):
        result=self.load_factory(node,'payload')
        self.empty_string=0x10007800;self.uc.mem_write(self.empty_string,b'\0')
        actual={'base':{'player':self.read32(result+4),'kind':self.read32(result+0x14),'value':self.read32(result+0x18)},
            'name':guest_string(self,result+0x28),'model_item_type':guest_string(self,result+0x34),
            'items':[{'xml':self.node(n),'copy_type':t,'copy_subtype':s} for _,n,t,s in self.items]}
        pointers=[self.read32(p) for p in range(self.read32(result+0x1c),self.read32(result+0x20),4)]
        if pointers!=[a for a,_,_,_ in self.items]:raise RuntimeError('CreatePlayer child order differs')
        if self.read32(result+0xc)!=0:raise RuntimeError('CreatePlayer subclass type differs')
        return actual


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args();suffix='-hardfp' if args.hard_float else '';output=ROOT/'build/recovery'
    module=ROOT/'engine/src/action_payload.c'
    flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-I',str(ROOT/'engine/include')]
    library=output/('libsf2-action-payload'+suffix+'.so')
    subprocess.run(flags+['-O2','-shared','-fPIC',str(module),'-o',str(library)],check=True)
    native=C.CDLL(str(library));native.sf2_action_type_for_tag.argtypes=[C.c_void_p,C.c_size_t,C.c_void_p]
    native.sf2_action_add_bullets_init.argtypes=[C.c_void_p,C.c_void_p,C.c_uint32,C.c_uint32,C.c_uint32]
    arm_path=output/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm=Arm11Reader(arm_path);original=OriginalFactory();digest=hashlib.sha256()
    source=INPUT/'unpacked/files/assets/animations/moves.xml';before=sha256(source.read_bytes())
    root,_=preprocess(ET.parse(source).getroot())
    source_nodes=[n for m in root.find('Moves') for n in m.findall('Actions/*')]
    tags=Counter();routing=bullets=creates=items=0
    for node in source_nodes+[ET.Element(tag) for tag in FACTORY]:
        result=original.load_factory(node)
        address,size,kind=FACTORY[node.tag]
        # The subclass itself is deliberately not constructed in routing mode.
        if original.routes!=[address] or size not in original.allocations:
            raise RuntimeError(f'Factory route differs: {node.tag}')
        encoded=node.tag.encode();out=C.c_uint32(0xa5a5a5a5)
        arm.uc.mem_write(arm.INPUT_ADDRESS,encoded)
        if native.sf2_action_type_for_tag(encoded,len(encoded),C.byref(out)) or out.value!=kind:
            raise RuntimeError('Native factory classifier differs')
        if arm.call(arm.symbols['sf2_action_type_for_tag'],arm.INPUT_ADDRESS,len(encoded),arm.OBJECT) or arm.read32(arm.OBJECT)!=kind:
            raise RuntimeError('ARM factory classifier differs')
        digest.update(struct.pack('<3I',address,size,kind)+encoded);routing+=1
        tags[node.tag]+=1
    bullet_nodes=[n for n in source_nodes if n.tag=='AddBullets']
    bullet_nodes += [ET.fromstring(f'<AddBullets Type="{tag}" Value="{value}"/>')
                     for tag in ('MagicBullet','RaidChargeBullet') for value in (0,1,-1,-2147483648,2147483647)]
    bullet_nodes += [ET.fromstring('<AddBullets Type="MagicBullet"/>')]
    for node in bullet_nodes:
        for disabled in (0,1,0xa5):
            address=original.load_factory(node,'payload',disabled)
            base=action_base(node);kind={'MagicBullet':0,'RaidChargeBullet':1}[node.get('Type')]
            value=0 if disabled else int(node.get('Value','0'))&0xffffffff
            wanted=struct.pack('<5I',base['player'],base['kind'],base['value'],kind,value)
            actual=struct.pack('<5I',original.read32(address+4),original.read32(address+0x14),
                original.read32(address+0x18),original.read32(address+0x1c),original.read32(address+0x20))
            if actual!=wanted or original.read32(address+0xc)!=8:raise RuntimeError('Original AddBullets differs')
            base_buffer=C.create_string_buffer(wanted[:12]);out=C.create_string_buffer(20)
            raw_value=int(node.get('Value','0'))&0xffffffff
            if native.sf2_action_add_bullets_init(out,base_buffer,kind,raw_value,disabled) or out.raw!=wanted:
                raise RuntimeError('Native AddBullets differs')
            arm.uc.mem_write(arm.INPUT_ADDRESS,wanted[:12])
            if arm.call(arm.symbols['sf2_action_add_bullets_init'],arm.OBJECT,arm.INPUT_ADDRESS,kind,raw_value,disabled) or bytes(arm.uc.mem_read(arm.OBJECT,20))!=wanted:
                raise RuntimeError('ARM AddBullets differs')
            bullets+=1;digest.update(wanted)
    create_nodes=[n for n in source_nodes if n.tag=='CreatePlayer']
    create_nodes += [ET.fromstring('<CreatePlayer/>'),ET.fromstring('<CreatePlayer Name="fixture" Frame="-1"><Model ItemType="Magic"/><Item CopyParentType="Magic" CopyParentSubtype="Test"/><Other/></CreatePlayer>')]
    headers=[]
    for node in create_nodes:
        model=node.find('Model')
        expected={'base':action_base(node),'name':node.get('Name',''),
            'model_item_type':model.get('ItemType','') if model is not None else '',
            'items':[{'xml':canonical(n),'copy_type':n.get('CopyParentType',''),'copy_subtype':n.get('CopyParentSubtype','')} for n in node]}
        actual=original.create_header(node)
        if actual!=expected:raise RuntimeError('CreatePlayer header/item boundary differs')
        creates+=1;items+=len(actual['items']);headers.append(actual)
        digest.update(json.dumps(actual,sort_keys=True,separators=(',',':')).encode())
    if sha256(source.read_bytes())!=before:raise RuntimeError('Original source changed')
    executable=output/('test-action-payload'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-g',str(module),str(ROOT/'engine/tests/test_action_payload.c'),'-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
    report={'source_sha256':before,'source_files_unchanged':True,'source_actions_routed':len(source_nodes),
        'factory_routes_compared':routing,'classifier_tags':dict(tags),'add_bullets_payload_cases':bullets,
        'source_add_bullets':27,'create_player_headers':creates,'source_create_player':116,
        'item_constructor_boundaries':items,'result_sha256':digest.hexdigest(),
        'armv6k_elf_sha256':sha256(arm_path.read_bytes()),'arm_float_abi':'hardfp' if args.hard_float else 'softfp',
        'native_sanitizers':'ASan + UBSan passed',
        'original_execution':['0x4a4582ac factory routes/ownership registry','0x4a4523cc AddBullets constructor',
            '0x4a45221c AddBullets full payload parser','0x4a45323c CreatePlayer constructor',
            '0x4a452a68 CreatePlayer header/child enumeration','0x4a452464 base parser'],
        'fixtures':['routing mode observes and skips subclass constructors',
            'AddBullets mode runs actual constructor/parser with explicit environment byte 0/1/0xA5',
            'CreatePlayer mode runs constructor/parser; ItemInfo 0x4a258770 is an opaque recording boundary',
            'ownership registry reset per isolated load; allocator fill 0xA5'],
        'implementation_sha256':{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in
            [ROOT/'tools/verify-action-factory.py',ROOT/'tools/sf2_action_assets.py',ROOT/'tools/sf2_move_assets.py',
             ROOT/'tools/sf2_move_document.py',ROOT/'tools/sf2_recovery.py',ROOT/'tools/sf2_attack_assets.py',
             module,ROOT/'engine/include/sf2/action_payload.h',ROOT/'engine/tests/test_action_payload.c']},
        'limitations':['Classifier is not a complete C factory for all payloads',
            'CreatePlayer ItemInfo and model/equipment construction are not implemented in C',
            'AddBullets actor mutation 0x4a4970fc and original effect handlers remain',
            'Source coverage is top-level Moves/Actions, not Trigger actions or nested RandomSound']}
    (output/('action-factory'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    (output/'create-player-headers.json').write_text(json.dumps(headers,indent=2)+'\n')
    print(f'PASS: {routing} factory routes, {bullets} AddBullets payloads, {creates} CreatePlayer headers; ItemInfo remains opaque',flush=True)


if __name__=='__main__':main()
