#!/usr/bin/env python3
"""Real named lookup, slot getters, ItemInfo clone/overlay vs portable text resolution.

Source list.xml is used only as a text projection for candidate fixtures, not
as a claim that commercial ItemInfo attributes or the catalog loader ran.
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
from unicorn.arm_const import UC_ARM_REG_R0
from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256
from sf2_move_document import preprocess
from sf2_item_assets import OriginalItems,FIELDS,item_base
from sf2_attack_assets import guest_string

SLOTS={'Skeleton':0xd4,'Weapon':0xd8,'Armor':0xdc,'Helm':0xe0,'Ranged':0xe4,'Magic':0xe8,
       'RaidCharge':0x1e8,'RaidPotion':0x1ec}

class Text(C.Structure):_fields_=[('data',C.c_void_p),('length',C.c_size_t)]
class ItemBase(C.Structure):_fields_=[('fields',Text*7),('name_hash',C.c_uint32),('subtype_hash',C.c_uint32)]
class Resolved(C.Structure):_fields_=[('fields',Text*5),('name_hash',C.c_uint32),('subtype_hash',C.c_uint32)]
class Resolution(C.Structure):_fields_=[('from_parent',C.c_uint32),('source_index',C.c_uint32),('item',Resolved)]

def resolved(base):return {'fields':base['fields'][:4]+base['fields'][6:], 'name_hash':base['name_hash'],'subtype_hash':base['subtype_hash']}

class OriginalResolution(OriginalItems):
    CATALOG,POINTERS,PARENT,DESTINATION,MODEL=0x10300000,0x10302000,0x10304000,0x10305000,0x10306000
    def __init__(self):
        super().__init__();self.clones=[]
        self.uc.hook_add(UC_HOOK_CODE,self.clone,begin=0x4a25acd8,end=0x4a25acd8)
    def clone(self,uc,address,size,context):self.clones.append(self.addresses.index(uc.reg_read(UC_ARM_REG_R0)))
    def elements(self,holder):
        pointer=self.call(0x4a238970,holder);result=[]
        while pointer:
            result.append(pointer);self.uc.mem_write(holder+4,struct.pack('<I',pointer))
            pointer=self.call(0x4a2388b8,holder+4)
        return result
    def prepare(self,catalog,requests):
        self.environment();wrapper=ET.Element('Research')
        a=ET.SubElement(wrapper,'Catalog');a.extend(catalog)
        b=ET.SubElement(wrapper,'Requests');b.extend(requests)
        root=self.parse_action(wrapper)
        roots=self.elements(root);self.addresses=[];self.requests=[]
        self.uc.mem_write(0x10009000,b'\0');self.uc.mem_write(0x10009080,struct.pack('<3I',0x10009000,0x10009000,0x10009001))
        for pointers,output in ((roots[0],self.addresses),(roots[1],self.requests)):
            self.uc.mem_write(0x10008000,struct.pack('<I',pointers))
            for pointer in self.elements(0x10008000):
                # Explicit fixed copy-selector strings from original XML attrs.
                self.uc.mem_write(0x10008100,struct.pack('<I',pointer))
                refs=[]
                for i,name in enumerate(('CopyParentType','CopyParentSubtype')):
                    text=0x10009200+i*0x100;self.uc.mem_write(text,name.encode()+b'\0')
                    attribute=self.call(0x4a238800,0x10008100,text)
                    self.uc.mem_write(text+0x40,struct.pack('<I',attribute))
                    value=self.call(0x4a238138,text+0x40,0x10009000);size=len(self.text(value))
                    self.uc.mem_write(text+0x80,struct.pack('<3I',value,value+size,value+size+1));refs.append(text+0x80)
                address=self.call(0x4a78f3e8,600)
                self.call(0x4a258770,address,pointer,*refs);output.append(address)
        self.uc.mem_write(self.CATALOG,bytes(0xca8));self.uc.mem_write(0x4a8fbd9c,struct.pack('<I',self.CATALOG))
        self.uc.mem_write(self.POINTERS,struct.pack(f'<{len(self.addresses)+1}I',*self.addresses,0))
        self.uc.mem_write(self.CATALOG+0x1c4,struct.pack('<3I',self.POINTERS,self.POINTERS+4*len(self.addresses),self.POINTERS+4*len(self.addresses)))
        self.uc.mem_write(self.MODEL,bytes(0x200));self.uc.mem_write(self.MODEL+0x1f4,struct.pack('<I',self.PARENT))
        self.heap_mark=self.heap
    def run(self,index,equipment):
        self.heap=self.heap_mark;self.clones=[]
        self.uc.mem_write(self.PARENT,bytes(0x1f0));self.uc.mem_write(self.DESTINATION,bytes(0x1f0))
        for address in (self.PARENT,self.DESTINATION):self.uc.mem_write(address,struct.pack('<I',0x4a8ee2a0))
        for offset,item in zip(SLOTS.values(),equipment):
            self.uc.mem_write(self.PARENT+offset,struct.pack('<I',0 if item==0xffffffff else self.addresses[item]))
        self.uc.mem_write(self.CATALOG+0x230,bytes(12))
        self.call(0x4a495e28,self.MODEL,self.requests[index],self.DESTINATION)
        if not self.clones:
            if self.read32(self.CATALOG+0x234):raise RuntimeError('Unexpected transient item registration')
            return None
        if len(self.clones)!=1:raise RuntimeError('Multiple original Item clones')
        first,end=self.read32(self.CATALOG+0x230),self.read32(self.CATALOG+0x234)
        if end-first!=4:raise RuntimeError('Original clone registry differs')
        address=self.read32(first)
        data={'fields':[guest_string(self,address+o) for o in (0x4c,0x70,0x7c,0x40,0x88)],
              'name_hash':self.read32(address+0x1dc),'subtype_hash':self.read32(address+0x1e0)}
        offsets={**SLOTS}
        which=data['fields'][1] if data['fields'][1]!='RaidConsumable' else data['fields'][2]
        if self.read32(self.DESTINATION+offsets[which])!=address:raise RuntimeError('Resolved item inserted into wrong model slot')
        return self.clones[0],data

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args();suffix='-hardfp' if args.hard_float else '';output=ROOT/'build/recovery'
    module=ROOT/'engine/src/item_resolve.c'
    flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion','-I',str(ROOT/'engine/include')]
    library=output/('libsf2-item-resolve'+suffix+'.so')
    subprocess.run(flags+['-O2','-shared','-fPIC',str(module),'-o',str(library)],check=True)
    native=C.CDLL(str(library));native.sf2_item_resolve.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,C.c_uint32,C.c_void_p]
    arm_path=output/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm=Arm11Reader(arm_path);original=OriginalResolution();digest=hashlib.sha256()
    moves=INPUT/'unpacked/files/assets/animations/moves.xml';listing=INPUT/'unpacked/files/assets/list.xml'
    hashes={p:sha256(p.read_bytes()) for p in (moves,listing)}
    root,_=preprocess(ET.parse(moves).getroot())
    requests=[n for m in root.find('Moves') for cp in m.findall('Actions/CreatePlayer') for n in cp];source_count=len(requests)
    names={n.get('Name') for n in requests if n.get('Name')}
    catalog=[ET.Element(n.tag,{k:v for k,v in n.attrib.items() if k in FIELDS})
             for n in ET.parse(listing).getroot().find('Items') if n.get('Name') in names]
    catalog += [ET.fromstring(f'<Item Name="fixture-{sub}" Type="{typ}" SubType="{sub}" Model="{typ}"/>')
                for typ,sub in [('RaidConsumable','RaidCharge'),('RaidConsumable','RaidPotion')]]
    requests += [ET.fromstring(xml) for xml in ('<Item/>','<Item CopyParentType="Weapon" CopyParentSubtype="ignored"/>',
        '<Item Name="GlaivebowArrow" CopyParentType="Magic" Type="Weapon" SubType="overridden"/>',
        '<Item CopyParentType="RaidConsumable" CopyParentSubtype="RaidPotion" Type="Weapon" SubType="Custom"/>')]
    sources=[resolved(item_base(n,'android',0)) for n in catalog]
    original.prepare(catalog,requests)
    equipment=[]
    for name in SLOTS:
        wanted=next(i for i,s in enumerate(sources) if (s['fields'][1]==name if name not in ('RaidCharge','RaidPotion') else s['fields'][2]==name))
        equipment.append(wanted)
    # Native/ARM spans keep exact bytes; same immutable candidate pool.
    keep=[];arm_string=0x10500000
    def native_text(text):
        buf=C.create_string_buffer(text.encode());keep.append(buf);return Text(C.addressof(buf),len(text.encode()))
    def arm_texts(strings):
        nonlocal arm_string
        refs=[]
        for text in strings:
            data=text.encode();arm.uc.mem_write(arm_string,data+b'\0');refs.extend((arm_string,len(data)));arm_string+=len(data)+1
        return refs
    native_sources=(Resolved*len(sources))(*(Resolved((Text*5)(*(native_text(t) for t in s['fields'])),s['name_hash'],s['subtype_hash']) for s in sources))
    packed_sources=b''.join(struct.pack('<12I',*arm_texts(s['fields']),s['name_hash'],s['subtype_hash']) for s in sources)
    arm.uc.mem_write(0x10400000,packed_sources)
    cases=clones=parent_routes=missing=0
    for i,node in enumerate(requests):
        request=item_base(node,'android',0)
        native_request=ItemBase((Text*7)(*(native_text(t) for t in request['fields'])),request['name_hash'],request['subtype_hash'])
        arm_request=struct.pack('<16I',*arm_texts(request['fields']),request['name_hash'],request['subtype_hash'])
        arm.uc.mem_write(0x10410000,arm_request)
        for equip in (equipment,[0xffffffff]*8):
            actual=original.run(i,equip)
            expected=None
            if request['fields'][0]:selected=next(j for j,s in enumerate(sources) if s['fields'][0]==request['fields'][0]);from_parent=0
            elif request['fields'][4]:
                which=request['fields'][4] if request['fields'][4]!='RaidConsumable' else request['fields'][5]
                selected=equip[list(SLOTS).index(which)];from_parent=1
            else:selected=0xffffffff;from_parent=0
            if selected!=0xffffffff:
                source=sources[selected];fields=source['fields'][:]
                if request['fields'][1]:fields[1]=request['fields'][1]
                if request['fields'][2]:fields[2]=request['fields'][2]
                expected=selected,{'fields':fields,'name_hash':source['name_hash'],'subtype_hash':source['subtype_hash']}
            if actual!=expected:raise RuntimeError(f'Original Item resolution differs {i}: {actual} vs {expected}')
            native_equip=(C.c_uint32*8)(*equip);out=Resolution()
            code=native.sf2_item_resolve(C.byref(out),C.byref(native_request),native_sources,len(sources),native_equip)
            if code!=(0 if expected else 1):raise RuntimeError('Native Item selection result differs')
            arm.uc.mem_write(0x10420000,struct.pack('<8I',*equip))
            code=arm.call(arm.symbols['sf2_item_resolve'],0x10430000,0x10410000,0x10400000,len(sources),0x10420000)
            if code!=(0 if expected else 1):raise RuntimeError('ARM Item selection result differs')
            if expected:
                data={'fields':[C.string_at(t.data,t.length).decode() if t.length else '' for t in out.item.fields],
                      'name_hash':out.item.name_hash,'subtype_hash':out.item.subtype_hash}
                if out.from_parent!=from_parent or out.source_index!=selected or data!=expected[1]:raise RuntimeError('Native Item overlay differs')
                raw=list(struct.unpack('<14I',arm.uc.mem_read(0x10430000,56)))
                data={'fields':[bytes(arm.uc.mem_read(raw[j],raw[j+1])).decode() if raw[j+1] else '' for j in range(2,12,2)],'name_hash':raw[12],'subtype_hash':raw[13]}
                if raw[:2]!=[from_parent,selected] or data!=expected[1]:raise RuntimeError('ARM Item overlay differs')
                clones+=1;parent_routes+=from_parent
            else:missing+=1
            digest.update(json.dumps([i,equip,actual],sort_keys=True,separators=(',',':')).encode());cases+=1
    for p,digest_before in hashes.items():
        if sha256(p.read_bytes())!=digest_before:raise RuntimeError('Source XML changed')
    executable=output/('test-item-resolve'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-g',str(module),str(ROOT/'engine/tests/test_item_resolve.c'),'-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
    report={'source_files_unchanged':True,'source_hashes':{p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        'source_child_requests':source_count,'extra_request_fixtures':len(requests)-source_count,'source_candidate_text_projections':len(catalog)-2,
        'extra_parent_candidates':2,'resolution_cases':cases,'real_clones':clones,'parent_routes':parent_routes,'absent_parent_selections':missing,
        'result_sha256':digest.hexdigest(),'armv6k_elf_sha256':sha256(arm_path.read_bytes()),'arm_float_abi':'hardfp' if args.hard_float else 'softfp',
        'native_sanitizers':'ASan + UBSan passed',
        'original_execution':['0x4a495e28 item request resolve','0x4a267390 first named catalog lookup',
            '0x4a701d24/0x4a6d3a98 real equipment slot getters','0x4a25acd8 real ItemInfo base clone',
            '0x4a258eac Type/SubType overlay','0x4a263e00 transient clone registration'],
        'fixtures':['candidate ItemInfo objects constructed from text-only projections of referenced list.xml records, in original order',
            'commercial fields/perks deliberately outside projected candidate fixtures; not complete catalog loading',
            'initialized catalog singleton points at fixture candidate vector; equipped parent slots explicitly populated',
            'real clone and slot methods run without replacement; clone entry is observed only',
            'all source child requests, duplicate GlaivebowArrow names, absent parent slots, Name precedence and stale subtype hash'],
        'implementation_sha256':{p.relative_to(ROOT).as_posix():sha256(p.read_bytes()) for p in
            [ROOT/'tools/verify-item-resolution.py',ROOT/'tools/sf2_item_assets.py',ROOT/'tools/sf2_action_assets.py',ROOT/'tools/sf2_attack_assets.py',
             ROOT/'tools/sf2_move_document.py',ROOT/'tools/sf2_recovery.py',module,ROOT/'engine/include/sf2/item_resolve.h',ROOT/'engine/include/sf2/item.h',ROOT/'engine/tests/test_item_resolve.c']},
        'limitations':['C returns borrowed text/hash subset and source identity; full attributes/clone/registry/lifetime not ported',
            'Source pool also represents equipped fixture candidates; live modified equipment requires separate full ItemInfo support',
            'Missing named item or unsupported equipment type can crash original; C returns END safely',
            'CreatePlayer model construction, constraints, rendering and ownership remain']}
    (output/('item-resolve'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: original/native/ARM11 Item resolution: {cases} cases / {clones} real clones / {parent_routes} parent routes',flush=True)

if __name__=='__main__':main()
