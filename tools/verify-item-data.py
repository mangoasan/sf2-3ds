#!/usr/bin/env python3
"""Original catalog ItemInfo flat fields + dynamic Attributes vs native C/ARM11."""
import argparse
import ctypes as C
import hashlib
import itertools
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter
from sf2_recovery import ROOT,INPUT,Arm11Reader,sha256
from sf2_item_assets import DEVICES
from sf2_item_data_assets import OriginalItemData,normalized,expected

class Text(C.Structure):_fields_=[('data',C.c_void_p),('length',C.c_size_t)]
class ItemInput(C.Structure):_fields_=[('fields',Text*11)]
class ItemBase(C.Structure):_fields_=[('fields',Text*7),('name_hash',C.c_uint32),('subtype_hash',C.c_uint32)]
class DataInput(C.Structure):
    _fields_=[('base',ItemInput),('extra',Text*12),('extra_present',C.c_uint32),('number_present',C.c_uint32),
              ('numbers',C.c_uint32*14),('longs',C.c_uint64*5)]
class Data(C.Structure):
    _fields_=[('base',ItemBase),('extra',Text*12),('numbers',C.c_uint32*16),('longs',C.c_uint64*5),
              ('attribute_count',C.c_uint32),('numbers_defined',C.c_uint32)]

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--hard-float',action='store_true')
    args=parser.parse_args();suffix='-hardfp' if args.hard_float else '';output=ROOT/'build/recovery'
    modules=[ROOT/'engine/src/item.c',ROOT/'engine/src/item_data.c']
    flags=[os.environ.get('CC','clang'),'-std=c11','-Wall','-Wextra','-Werror','-Wconversion',
           '-fno-fast-math','-ffp-contract=off','-I',str(ROOT/'engine/include')]
    library=output/('libsf2-item-data'+suffix+'.so')
    subprocess.run(flags+['-O2','-shared','-fPIC',*[str(p)for p in modules],'-lm','-o',str(library)],check=True)
    native=C.CDLL(str(library));native.sf2_item_data_init.argtypes=[C.c_void_p,C.c_void_p,C.c_uint32,C.c_uint32,
        C.c_void_p,C.c_uint32,C.c_uint32,C.c_void_p,C.c_size_t]
    arm_path=output/('armv6k/sf2-engine-hardfp.elf' if args.hard_float else 'armv6k/sf2-animation-armv6k.elf')
    arm=Arm11Reader(arm_path);original=OriginalItemData();digest=hashlib.sha256()
    listing=INPUT/'unpacked/files/assets/list.xml';settings=INPUT/'unpacked/files/assets/internalSettings.xml'
    hashes={p:sha256(p.read_bytes())for p in (listing,settings)}
    catalog=list(ET.parse(listing).getroot().find('Items'));source_count=len(catalog)
    fixtures=['<Item/>','<Item PackLabel="first" GroupID="" ShopHide="0" Level="" PaidItem=""/>',
        '<Item ShopHide="-1" Price="-9223372036854775808" BonusPrice="9223372036854775807" LotteryPrice="-1" CurrencyValue="-2147483648" DeliveryTime="4294967297"/>',
        '<Item ShopHide="2" SpendAfterUse="true" DeliveryDescription="yes" Milestone="-1" AddPercent="7" PriceDigits="-1"/>',
        '<Item RealPrice="$0.50" RealPriceChina="¥8.80" ChineseName="宝" IphoneID="i" IpadHDID="p" AndroidID="a" WinPhoneID="w" ChineseID="c"/>']
    fixtures += [f'<Item Price="7" PriceDigits="{n}"/>'for n in (1,2,8,10,11,12,15,18)]
    fixtures += ['<Item '+ ' '.join(f'{n.get("Name")}="{i-10}"'for i,n in enumerate(original.definitions))+'/>']
    catalog += [ET.fromstring(s)for s in fixtures]
    keys=[((0x13579bdf,0x2468ace0),0x10203040),((0xffffffff,0x80000000),0xfedcba98)]
    prepared=[normalized(n,original.definitions)for n in catalog[:source_count]]
    cases=clones=attributes=undefined_secondary=0

    def native_text(t):return C.string_at(t.data,t.length).decode() if t.length else ''
    def native_result(result,attr):
        return {'base':{'fields':[native_text(t)for t in result.base.fields],
            'name_hash':result.base.name_hash,'subtype_hash':result.base.subtype_hash},
            'extra':[native_text(t)for t in result.extra],'numbers':list(result.numbers),'longs':list(result.longs),
            'attributes':[list(attr[2*i:2*i+2])for i in range(result.attribute_count)],'numbers_defined':result.numbers_defined}
    def arm_result():
        raw=bytes(arm.uc.mem_read(0x10410000,272));base=list(struct.unpack_from('<16I',raw))
        def text_pairs(refs):return [bytes(arm.uc.mem_read(refs[i],refs[i+1])).decode() if refs[i+1] else ''for i in range(0,len(refs),2)]
        count,defined=struct.unpack_from('<2I',raw,264)
        return {'base':{'fields':text_pairs(base[:14]),'name_hash':base[14],'subtype_hash':base[15]},
            'extra':text_pairs(list(struct.unpack_from('<24I',raw,64))),
            'numbers':list(struct.unpack_from('<16I',raw,160)), 'longs':list(struct.unpack_from('<5Q',raw,224)),
            'attributes':[list(struct.unpack('<2I',arm.uc.mem_read(0x10430000+8*i,8)))for i in range(count)],'numbers_defined':defined}
    for i,node in enumerate(catalog):
        parsed=normalized(node,original.definitions)
        buffers=[C.create_string_buffer(s.encode())for s in parsed['base']+parsed['extra']]
        refs=[Text(C.addressof(b),len(s.encode()))for b,s in zip(buffers,parsed['base']+parsed['extra'])]
        ninput=DataInput(ItemInput((Text*11)(*refs[:11])),(Text*12)(*refs[11:]),parsed['extra_present'],parsed['number_present'],
                         (C.c_uint32*14)(*parsed['numbers']),(C.c_uint64*5)(*parsed['longs']))
        srcattrs=(C.c_uint32*(2*len(parsed['attributes'])))(*(v for a in parsed['attributes']for v in a))
        attrs=(C.c_uint32*(2*len(original.names)))()
        arm_string=0x10500000;arm_refs=[]
        for text in parsed['base']+parsed['extra']:
            data=text.encode();arm.uc.mem_write(arm_string,data+b'\0');arm_refs.extend((arm_string,len(data)));arm_string+=len(data)+1
        packed=struct.pack('<46I2I14I5Q',*arm_refs,parsed['extra_present'],parsed['number_present'],*parsed['numbers'],*parsed['longs'])
        if len(packed)!=288:raise RuntimeError('ARM Item data input layout differs')
        arm.uc.mem_write(0x10400000,packed)
        if parsed['attributes']:arm.uc.mem_write(0x10420000,b''.join(struct.pack('<2I',*a)for a in parsed['attributes']))
        devices=('android',) if i<source_count else DEVICES
        for device,china,(key64,key32) in itertools.product(devices,(0,1),keys):
            wanted=expected(node,original.definitions,device,china)
            actual=original.load(node,china,device,key64,key32)
            if actual!=wanted:raise RuntimeError(f'Original Item data differs {i}/{node.get("Name")}/{device}/{china}: {actual} vs {wanted}')
            clone=original.call(0x4a25acd8,original.OBJECT)
            if original.read_data(clone,node,True)!=wanted:raise RuntimeError('Original cloned Item flat data differs')
            result=Data()
            code=native.sf2_item_data_init(C.byref(result),C.byref(ninput),DEVICES[device],china,srcattrs,len(parsed['attributes']),len(original.names),attrs,len(original.names))
            if code or native_result(result,attrs)!=wanted:raise RuntimeError(f'Native Item data differs {i}: {native_result(result,attrs)} vs {wanted}')
            code=arm.call(arm.symbols['sf2_item_data_init'],0x10410000,0x10400000,DEVICES[device],china,
                          0x10420000,len(parsed['attributes']),len(original.names),0x10430000,len(original.names))
            if code or arm_result()!=wanted:raise RuntimeError(f'ARM Item data differs {i}: {arm_result()} vs {wanted}')
            digest.update(json.dumps([i,device,china,wanted],sort_keys=True,separators=(',',':')).encode())
            cases+=1;clones+=1;attributes+=len(parsed['attributes']);undefined_secondary+=int(wanted['numbers_defined']!=0xffff)
        if (i+1)%100==0:print(f'Catalog Item data: {i+1}/{len(catalog)} / {cases} cases',flush=True)
    for p,h in hashes.items():
        if sha256(p.read_bytes())!=h:raise RuntimeError('Original XML changed')
    executable=output/('test-item-data'+suffix)
    subprocess.run(flags+['-fsanitize=address,undefined','-fno-omit-frame-pointer','-g',*[str(p)for p in modules],
                         str(ROOT/'engine/tests/test_item_data.c'),'-lm','-o',str(executable)],check=True)
    subprocess.run([str(executable)],check=True)
    (output/'items-prepared.json').write_text(json.dumps({'format':'flat Item data inputs; runtime Perks remain unresolved',
        'source_sha256':hashes[listing],'settings_sha256':hashes[settings],'attribute_names':original.names,'items':prepared},ensure_ascii=False,indent=2)+'\n')
    report={'source_files_unchanged':True,'source_hashes':{p.relative_to(ROOT).as_posix():h for p,h in hashes.items()},
        'catalog_items':source_count,'extra_fixtures':len(fixtures),'dynamic_attribute_definitions':len(original.names),
        'flat_data_cases':cases,'original_full_base_clones':clones,'attribute_values_compared':attributes,
        'cases_with_undefined_shop_secondary':undefined_secondary,'original_perk_cache_lookups':original.perk_lookups,
        'original_enchantment_descriptor_constructions':original.enchantment_records,
        'result_sha256':digest.hexdigest(),'armv6k_elf_sha256':sha256(arm_path.read_bytes()),'arm_float_abi':'hardfp'if args.hard_float else 'softfp',
        'native_sanitizers':'ASan + UBSan passed','prepared_data_sha256':sha256((output/'items-prepared.json').read_bytes()),
        'original_execution':['pugixml','0x4a6bc870 Settings/Attributes loader','actual string interning and attribute maps',
            '0x4a258770/0x4a2580d0/0x4a25718c full XML ItemInfo load','0x4a2544e4 PriceDigits conversion',
            'masked number setters + real getters 0x4a24dd60/0x4a2547c0','0x4a25acd8 full base clone',
            '0x4a256af0 perk lookup against initialized empty definition cache','0x4a70a24c enchantment descriptor load'],
        'fixtures':['actual complete source Item XML is parsed; no stripping price/stats/enchantment subtrees',
            'actual 21 Attribute definitions from internalSettings.xml loaded in original order',
            'Device/China supplied explicitly, allocator fill 0xA5, two masked-number key sets',
            'Perk definition cache explicitly empty: missing live perk objects are NOT treated as restored effects',
            'ItemInfo +0x1d8 is undefined without ShopHide and excluded by numbers_defined mask',
            'prepared JSON retains complete serialized Item XML and duplicate names in source order'],
        'implementation_sha256':{p.relative_to(ROOT).as_posix():sha256(p.read_bytes())for p in [ROOT/'tools/verify-item-data.py',
            ROOT/'tools/sf2_item_data_assets.py',ROOT/'tools/sf2_item_assets.py',ROOT/'tools/sf2_action_assets.py',ROOT/'tools/sf2_attack_assets.py',
            ROOT/'tools/sf2_recovery.py',*modules,ROOT/'engine/include/sf2/item_data.h',ROOT/'engine/include/sf2/item.h',
            ROOT/'engine/tests/test_item_data.c',ROOT/'engine/tests/arm_memory.c']},
        'limitations':['C flat fields and attribute values only; live Perk/Enchantment definitions/effects and modified equipment runtime remain',
            'PriceDigits >18 positive rejected; malformed numeric XML outside source/fixtures not claimed compatible',
            'Native JSON preparer is not a C XML parser or ready game catalog; complete source subtree retained for remaining work',
            'Child-model creation/ownership and combined geometry not implemented; GUI lab unchanged']}
    (output/('item-data'+suffix+'-validation.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(f'PASS: original/native/ARM11 catalog flat data: {source_count} items / {cases} cases / {attributes} Attribute values',flush=True)

if __name__=='__main__':main()
