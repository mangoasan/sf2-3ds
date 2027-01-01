#!/usr/bin/env python3
"""Execute original CreatePlayer ModelInfo builder, compare ordered asset planning.

Real source candidate XML, attributes, ItemInfo clones and ModelInfo constructor
execute. Perk definitions and the later full child ModelObject remain outside.
"""
import argparse
import copy
import ctypes as C
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256
from sf2_item_data_assets import OriginalItemData,expected
from sf2_move_document import preprocess
from sf2_attack_assets import guest_string

SLOTS={'Skeleton':0xd4,'Weapon':0xd8,'Armor':0xdc,'Helm':0xe0,'Ranged':0xe4,'Magic':0xe8,'RaidCharge':0x1e8,'RaidPotion':0x1ec}

class Text(C.Structure):_fields_=[('data',C.c_void_p),('length',C.c_size_t)]
class Resolved(C.Structure):_fields_=[('fields',Text*5),('name_hash',C.c_uint32),('subtype_hash',C.c_uint32)]

class OriginalModelAssets(OriginalItemData):
    CATALOG,POINTERS,PARENT,MODEL=0x10300000,0x10302000,0x10304000,0x10306000
    def elements(self,pointer):
        self.uc.mem_write(0x10008000,struct.pack('<I',pointer))
        child=self.call(0x4a238970,0x10008000);out=[]
        while child:
            out.append(child);self.uc.mem_write(0x10008004,struct.pack('<I',child));child=self.call(0x4a2388b8,0x10008004)
        return out
    def build(self,candidates,action,equipment,china):
        wrapper=ET.Element('Research');wrapper.append(copy.deepcopy(self.definitions))
        pool=ET.SubElement(wrapper,'Catalog');pool.extend(copy.deepcopy(candidates));wrapper.append(copy.deepcopy(action))
        root=self.parse_action(wrapper);self.environment('android',china)
        attributes,catalog,action_pointer=self.elements(self.read32(root))
        self.setup_metadata(attributes)
        for guard in (0x4a8fbe38,0x4a90ce44,0x4a90d1dc,0x4a90d1ec):self.uc.mem_write(guard,struct.pack('<I',1))
        self.uc.mem_write(0x4a8fbe30,struct.pack('<2I',0x234,0))
        for address,data in ((0x4a90ce48,b''),(0x4a90d1e0,b'assets/models/'),(0x4a90d1f0,b'.xml')):
            p=self.call(0x4a78f3e8,len(data)+1);self.uc.mem_write(p,data+b'\0')
            self.uc.mem_write(address,struct.pack('<3I',p,p+len(data),p+len(data)+1))
        addresses=[]
        for pointer in self.elements(catalog):
            address=self.call(0x4a78f3e8,600)
            self.call(0x4a258770,address,pointer,0x10009080,0x10009080);addresses.append(address)
        self.uc.mem_write(self.CATALOG,bytes(0xca8));self.uc.mem_write(0x4a8fbd9c,struct.pack('<I',self.CATALOG))
        self.uc.mem_write(self.POINTERS,struct.pack(f'<{len(addresses)+1}I',*addresses,0))
        self.uc.mem_write(self.CATALOG+0x1c4,struct.pack('<3I',self.POINTERS,self.POINTERS+4*len(addresses),self.POINTERS+4*len(addresses)))
        self.uc.mem_write(self.PARENT,bytes(0x1f0));self.uc.mem_write(self.PARENT,struct.pack('<I',0x4a8ee2a0))
        for offset,index in zip(SLOTS.values(),equipment):self.uc.mem_write(self.PARENT+offset,struct.pack('<I',0 if index==0xffffffff else addresses[index]))
        self.uc.mem_write(self.MODEL,bytes(0x200));self.uc.mem_write(self.MODEL+0x1f4,struct.pack('<I',self.PARENT))
        self.uc.mem_write(0x4a9039c8,bytes(12));self.uc.mem_write(0x10008100,struct.pack('<I',action_pointer))
        loaded=self.call(0x4a4582ac,0x10008100)
        info=self.call(0x4a4989a0,self.MODEL,loaded+0x1c)
        slots=[self.read32(info+offset)for offset in SLOTS.values()]
        paths=[guest_string(self,p)for p in range(self.read32(info+0x3c),self.read32(info+0x40),12)]
        if self.uc.mem_read(info+0x8d,3)!=bytes(3):raise RuntimeError('Original ModelInfo flags differ')
        return info,slots,paths

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args();suffix='-hardfp'if args.hard_float else '';output=ROOT/'build/recovery'
    module=ROOT/'engine/src/model_assets.c'
    flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-I',str(ROOT/'engine/include')]
    library=output/('libsf2-model-assets'+suffix+'.so')
    subprocess.run(flags+['-O2','-shared','-fPIC',str(module),'-o',str(library)],check=True)
    native=C.CDLL(str(library));native.sf2_model_assets_plan.argtypes=[C.c_void_p,C.c_uint32,C.c_void_p,C.c_void_p,C.c_uint32,C.c_void_p,C.c_size_t,C.c_void_p]
    native.sf2_model_asset_path.argtypes=[Text,C.c_void_p,C.c_size_t,C.c_void_p]
    arm_path=output/('armv6k/sf2-engine-hardfp.elf'if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm=Arm11Reader(arm_path);original=OriginalModelAssets();digest=hashlib.sha256()
    moves=INPUT/'unpacked/files/assets/animations/moves.xml';listing=INPUT/'unpacked/files/assets/list.xml';settings=INPUT/'unpacked/files/assets/internalSettings.xml'
    hashes={p:sha256(p.read_bytes())for p in (moves,listing,settings)}
    root,_=preprocess(ET.parse(moves).getroot());actions=[n for m in root.find('Moves')for n in m.findall('Actions/CreatePlayer')]
    names={n.get('Name')for action in actions for n in action if n.get('Name')}
    candidates=[n for n in ET.parse(listing).getroot().find('Items')if n.get('Name')in names]
    candidates += [ET.fromstring(f'<Item Name="fixture-{sub}" Type="RaidConsumable" SubType="{sub}" Model="raid_fixture"/>')for sub in ('RaidCharge','RaidPotion')]
    filled=[]
    for slot in SLOTS:
        filled.append(next(i for i,n in enumerate(candidates)if(n.get('SubType')==slot if slot in ('RaidCharge','RaidPotion')else n.get('Type')==slot)))
    cases=slot_checks=paths_compared=flat_values=0
    for index,action in enumerate(actions):
        for china in (0,1):
            source=[expected(n,original.definitions,'android',china)for n in candidates]
            for equipment in (filled,[0xffffffff]*8):
                info,slots,paths=original.build(candidates,action,equipment,china)
                resolved=[];sources=[];expected_slots=[0xffffffff]*8
                for request in action:
                    if request.get('Name'):
                        selected=next(i for i,n in enumerate(candidates)if n.get('Name')==request.get('Name'))
                    elif request.get('CopyParentType'):
                        which=request.get('CopyParentSubtype')if request.get('CopyParentType')=='RaidConsumable'else request.get('CopyParentType')
                        selected=equipment[list(SLOTS).index(which)]
                        if selected==0xffffffff:continue
                    else:continue
                    wanted=copy.deepcopy(source[selected])
                    for attr,pos in (('Type',1),('SubType',2)):
                        if request.get(attr):wanted['base']['fields'][pos]=request.get(attr)
                    data=wanted['base'];fields=data['fields'][:4]+data['fields'][6:]
                    resolved.append({'fields':fields,'name_hash':data['name_hash'],'subtype_hash':data['subtype_hash']})
                    sources.append(selected)
                    which=fields[2]if fields[1]=='RaidConsumable'else fields[1]
                    expected_slots[list(SLOTS).index(which)]=len(resolved)-1
                for j,pointer in enumerate(slots):
                    selected=expected_slots[j]
                    if selected==0xffffffff:
                        if pointer:raise RuntimeError('Unexpected original ModelInfo slot')
                    else:
                        source_index=sources[selected];wanted=copy.deepcopy(source[source_index])
                        wanted['base']['fields']=resolved[selected]['fields'][:4]+['','']+resolved[selected]['fields'][4:]
                        if original.read_data(pointer,candidates[source_index],True)!=wanted:raise RuntimeError('ModelInfo lost ItemInfo flat fields/attributes')
                        flat_values+=len(wanted['attributes'])+len(wanted['numbers'])+len(wanted['longs'])
                    slot_checks+=1
                wanted_indices=[i for i in expected_slots[:4]if i!=0xffffffff and resolved[i]['fields'][3]]
                wanted_paths=['assets/models/'+resolved[i]['fields'][3]+'.xml'for i in wanted_indices]
                if paths!=wanted_paths:raise RuntimeError('Original ModelInfo asset list differs')
                buffers=[]
                def text(t):
                    b=C.create_string_buffer(t.encode());buffers.append(b);return Text(C.addressof(b),len(t.encode()))
                rows=(Resolved*len(resolved))(*(Resolved((Text*5)(*(text(t)for t in r['fields'])),r['name_hash'],r['subtype_hash'])for r in resolved))
                eq=(C.c_uint32*8)(*expected_slots);indices=(C.c_uint32*8)();count=C.c_size_t()
                if native.sf2_model_assets_plan(rows,len(resolved),eq,None,0,indices,8,C.byref(count))or list(indices[:count.value])!=wanted_indices:
                    raise RuntimeError('Native asset plan differs')
                string=0x10500000;packed=b''
                for row in resolved:
                    refs=[]
                    for t in row['fields']:
                        data=t.encode();arm.uc.mem_write(string,data+b'\0');refs.extend((string,len(data)));string+=len(data)+1
                    packed+=struct.pack('<12I',*refs,row['name_hash'],row['subtype_hash'])
                if packed:arm.uc.mem_write(0x10400000,packed)
                arm.uc.mem_write(0x10410000,struct.pack('<8I',*expected_slots))
                if arm.call(arm.symbols['sf2_model_assets_plan'],0x10400000,len(resolved),0x10410000,0,0,0x10420000,8,0x10430000):raise RuntimeError('ARM asset plan failed')
                n=arm.read32(0x10430000)
                got=list(struct.unpack(f'<{n}I',arm.uc.mem_read(0x10420000,n*4)))if n else []
                if got!=wanted_indices:raise RuntimeError('ARM asset plan differs')
                for i,path in zip(wanted_indices,paths):
                    name=resolved[i]['fields'][3].encode();buf=C.create_string_buffer(512);length=C.c_size_t()
                    if native.sf2_model_asset_path(text(name.decode()),buf,len(buf),C.byref(length))or buf.value.decode()!=path or length.value!=len(path.encode()):raise RuntimeError('Native model path differs')
                    arm.uc.mem_write(0x10510000,name+b'\0')
                    if arm.call(arm.symbols['sf2_model_asset_path'],0x10510000,len(name),0x10520000,512,0x10430000):raise RuntimeError('ARM model path failed')
                    length=arm.read32(0x10430000)
                    if bytes(arm.uc.mem_read(0x10520000,length+1))!=path.encode()+b'\0':raise RuntimeError('ARM model path differs')
                    paths_compared+=1
                digest.update(json.dumps([index,china,equipment,expected_slots,paths],separators=(',',':')).encode());cases+=1
        if(index+1)%25==0:print(f'CreatePlayer ModelInfo: {index+1}/{len(actions)} / {cases} cases',flush=True)
    # Original finalizer's extras path includes empty Model and duplicates.
    original.uc.mem_write(info+0x48,struct.pack('<3I',0x10310000,0x10310008,0x10310008))
    for offset in SLOTS.values():original.uc.mem_write(info+offset,bytes(4))
    original.uc.mem_write(0x10311000,bytes(0x4c));original.uc.mem_write(0x10311000+0x40,struct.pack('<3I',0x10009000,0x10009000,0x10009001))
    original.uc.mem_write(0x10310000,struct.pack('<3I',0x10311000,0x10311000,0))
    original.call(0x4a6d8310,info)
    extra_paths=[guest_string(original,p)for p in range(original.read32(info+0x3c),original.read32(info+0x40),12)]
    if extra_paths!=['assets/models/.xml']*2:raise RuntimeError('Original extra asset empty/duplicate behavior differs')
    empty_rows=(Resolved*1)();empty_eq=(C.c_uint32*8)(*([0xffffffff]*8));extras=(C.c_uint32*2)(0,0)
    indices=(C.c_uint32*2)();count=C.c_size_t()
    if native.sf2_model_assets_plan(empty_rows,1,empty_eq,extras,2,indices,2,C.byref(count))or count.value!=2 or list(indices)!=[0,0]:
        raise RuntimeError('Native empty/duplicate extra plan differs')
    arm.uc.mem_write(0x10400000,bytes(48));arm.uc.mem_write(0x10410000,struct.pack('<8I',*([0xffffffff]*8)))
    arm.uc.mem_write(0x10411000,bytes(8))
    if arm.call(arm.symbols['sf2_model_assets_plan'],0x10400000,1,0x10410000,0x10411000,2,0x10420000,2,0x10430000)or arm.read32(0x10430000)!=2 or bytes(arm.uc.mem_read(0x10420000,8))!=bytes(8):
        raise RuntimeError('ARM empty/duplicate extra plan differs')
    buf=C.create_string_buffer(64);length=C.c_size_t()
    if native.sf2_model_asset_path(Text(None,0),buf,64,C.byref(length))or buf.value.decode()!=extra_paths[0]:raise RuntimeError('Native empty path differs')
    if arm.call(arm.symbols['sf2_model_asset_path'],0,0,0x10520000,64,0x10430000)or bytes(arm.uc.mem_read(0x10520000,19))!=extra_paths[0].encode()+b'\0':
        raise RuntimeError('ARM empty path differs')
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Source resource changed')
    executable=output/('test-model-assets'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-g',str(module),str(ROOT/'engine/tests/test_model_assets.c'),'-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
    report={'source_files_unchanged':True,'source_hashes':{p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        'source_create_player_actions':len(actions),'source_candidate_items_full_xml':len(candidates)-2,'model_info_builder_cases':cases,
        'equipment_slot_checks':slot_checks,'flat_numeric_values_retained':flat_values,'asset_paths_compared':paths_compared,
        'extra_empty_duplicate_original_fixture':extra_paths,'result_sha256':digest.hexdigest(),
        'armv6k_elf_sha256':sha256(arm_path.read_bytes()),'arm_float_abi':'hardfp'if args.hard_float else 'softfp','native_sanitizers':'ASan + UBSan passed',
        'original_execution':['0x4a4989a0 complete ModelInfo builder','0x4a702be8/0x4a6d7548 ModelInfo constructors',
            '0x4a495e28 item resolve','0x4a25acd8 real item clone','0x4a6d8310 asset list','0x4a6d80e4 path construction',
            'actual ItemInfo/settings parsers and attribute maps'],
        'fixtures':['all 116 source CreatePlayer actions, China 0/1 and full/empty equipped parent slots',
            'candidate fixtures use complete original Item XML, not text projections; actual numeric fields and Attributes retained',
            'account-only constructor branch starts with original default ModelInfo+8d=0; full account state not run',
            'explicit initialized mask/default string globals; original constructors and builder run without sinks',
            'Perk definition cache still explicitly empty; effects not claimed recovered',
            'C module covers asset order/path only; complete ModelInfo creation remains original-oracle execution'],
        'implementation_sha256':{p.relative_to(ROOT).as_posix():sha256(p.read_bytes())for p in [ROOT/'tools/verify-model-assets.py',ROOT/'tools/sf2_item_data_assets.py',
            ROOT/'tools/sf2_item_assets.py',ROOT/'tools/sf2_action_assets.py',ROOT/'tools/sf2_attack_assets.py',ROOT/'tools/sf2_move_document.py',ROOT/'tools/sf2_recovery.py',
            module,ROOT/'engine/include/sf2/model_assets.h',ROOT/'engine/tests/test_model_assets.c']},
        'limitations':['C asset planning is not a C port of complete ModelInfo or full child ModelObject creation',
            '4a49a410/4a4a0f98, equipment Perk definitions, ownership and combined scene/model runtime remain',
            'All checks are original isolated ARM and ARM11 fixtures; GUI lab unchanged']}
    (output/('model-assets'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: original ModelInfo + native/ARM11 asset plan: {cases} cases / {paths_compared} paths / {slot_checks} slots',flush=True)

if __name__=='__main__':main()
