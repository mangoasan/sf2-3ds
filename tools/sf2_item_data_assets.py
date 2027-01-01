"""Flat ItemInfo data and original settings-driven attribute oracle.

Perk/Enchantment XML remains intact in the prepared record. Runtime perk
definition resolution is deliberately not inferred from an empty cache.
"""
import copy
import math
import struct
import xml.etree.ElementTree as ET
from sf2_recovery import INPUT
from sf2_item_assets import OriginalItems,FIELDS,item_base
from sf2_attack_assets import guest_string

EXTRA_INPUTS=('Image','PackLabel','GroupID','Text','TextButton','Icon','PaidItem',
              'Upgrades','ChineseName','RealPrice','RealPriceChina','CurrencyName')
NUMBER_INPUTS=('PriceDigits','isPaid','LotteryPrice','SilentRecieve','CurrencyValue','ShopHide',
               'Hidden','Level','UpgradeLevel','SpendAfterUse','DeliveryTime','DeliveryDescription','Milestone','AddPercent')
LONG_INPUTS=('Price','BonusPrice','RecieveGold','RecieveBonus','BonusDeliveryPrice')
EXTRA_OFFSETS=(0x58,0x64,0xb8,0xc4,0xd0,0xec,0xe0,0x94,0x120,0x12c,0x144,0x170)
NUMBER_OFFSETS=(0x1b4,0x210,0x1c8,0x1b0,0x17c,0x1d4,0x1d8,0x1f4,0x1e4,0x1f1,0x1e8,0xdc,0x184,0x1b8,0x1ac,0x1a8)
LONG_OFFSETS=(0x100,0x110,0x150,0x160,0x188)

def attribute_definitions():
    return ET.parse(INPUT/'unpacked/files/assets/internalSettings.xml').getroot().find('Attributes')

def normalized(node,definitions):
    names=[n.get('Name') for n in definitions]
    allowed=set(FIELDS)|set(EXTRA_INPUTS)|set(NUMBER_INPUTS)|set(LONG_INPUTS)|set(names)
    unknown=set(node.attrib)-allowed
    if unknown:raise ValueError(f'Unsupported Item attributes: {sorted(unknown)}')
    if any(n.tag not in ('Perks','Enchantments','Upgrades') for n in node):raise ValueError('Unsupported Item child')
    def integer(name):return int(node.get(name) or '0')
    def boolean(name):
        value=node.get(name,'');return int(bool(value) and value[0] in '1tTyY')
    base=[node.get(n,'') for n in FIELDS]
    extra=[node.get(n,'') for n in EXTRA_INPUTS]
    upgrades=node.find('Upgrades')
    extra[7]=upgrades.get('Template','') if upgrades is not None else ''
    extra_mask=sum(1<<i for i,n in enumerate(EXTRA_INPUTS) if n in node.attrib or (i==7 and upgrades is not None))
    numbers=[(boolean(n) if i in (9,11) else integer(n))&0xffffffff for i,n in enumerate(NUMBER_INPUTS)]
    number_mask=sum(1<<i for i,n in enumerate(NUMBER_INPUTS) if n in node.attrib)
    longs=[integer(n)&0xffffffffffffffff for n in LONG_INPUTS]
    attributes=[(i,integer(name)&0xffffffff) for i,name in enumerate(names) if name in node.attrib]
    return {'base':base,'extra':extra,'extra_present':extra_mask,'number_present':number_mask,
            'numbers':numbers,'longs':longs,'attributes':attributes,
            'source_xml':ET.tostring(node,encoding='unicode')}

def expected(node,definitions,device,china):
    data=normalized(node,definitions)
    projection=ET.Element(node.tag,{k:v for k,v in node.attrib.items() if k in FIELDS})
    base=item_base(projection,device,china)
    extra=[node.get(n,'') for n in ('Image','PackLabel','Text','TextButton','Icon','PaidItem')]
    extra[1]=node.get('GroupID',extra[1]);extra[5]=node.get('PaidItem','None')
    extra += [data['extra'][7],node.get('ChineseName','') if china else '','','','',node.get('CurrencyName','')]
    price_key='RealPriceChina' if china else 'RealPrice'
    if price_key in node.attrib:
        value=node.get(price_key).encode();prefix=2 if china else 1
        if len(value)<prefix:raise ValueError('Short RealPrice is unsafe in original')
        extra[8:11]=[value.decode(),value[prefix:].decode(),'CNY' if china else 'USD']
    nums=data['numbers'];hide=nums[5]
    visible=(1-hide if hide<2 else 0) if 'ShopHide' in node.attrib else 1
    numbers=[*nums[:5],visible,visible if 'ShopHide' in node.attrib else 0,nums[6],nums[7],int('Level' in node.attrib),*nums[8:]]
    longs=data['longs'][:];digits=nums[0]
    if 0<digits<=0x7fffffff:
        if digits>18:raise ValueError('Unsupported positive PriceDigits')
        factor=int(struct.unpack('<f',struct.pack('<f',math.pow(10.0,digits)))[0])
        longs[0]=(longs[0]*factor)&0xffffffffffffffff
    defined=0xffff if 'ShopHide' in node.attrib else 0xffbf
    return {'base':base,'extra':extra,'numbers':numbers,'longs':longs,'attributes':[list(a) for a in data['attributes']], 'numbers_defined':defined}


class OriginalItemData(OriginalItems):
    def __init__(self):
        super().__init__()
        self.definitions=attribute_definitions();self.names=[n.get('Name') for n in self.definitions]
        self.perk_lookups=self.enchantment_records=0
        from unicorn import UC_HOOK_CODE
        self.uc.hook_add(UC_HOOK_CODE,self.perk,begin=0x4a256af0,end=0x4a256af0)
        self.uc.hook_add(UC_HOOK_CODE,self.enchantment,begin=0x4a70a24c,end=0x4a70a24c)
    def perk(self,uc,address,size,context):self.perk_lookups+=1
    def enchantment(self,uc,address,size,context):self.enchantment_records+=1
    def load(self,node,china=0,device='android',key64=(0x13579bdf,0x2468ace0),key32=0x10203040):
        wrapper=ET.Element('Research');wrapper.append(copy.deepcopy(self.definitions));wrapper.append(copy.deepcopy(node))
        root=self.parse_action(wrapper)
        self.environment(device,china,key64,key32)
        attributes=self.call(0x4a238970,root);self.uc.mem_write(0x10008200,struct.pack('<I',attributes))
        self.setup_metadata(attributes)
        pointer=self.call(0x4a2388b8,0x10008200)
        self.uc.mem_write(self.OBJECT,bytes([0xa5])*600)
        self.call(0x4a258770,self.OBJECT,pointer,0x10009080,0x10009080)
        return self.read_data(self.OBJECT,node)

    def setup_metadata(self,attributes):
        self.uc.mem_write(0x4a8fbaa4,bytes(12));self.uc.mem_write(0x10009000,b'\0')
        empty=self.call(0x4a1f57d8,0x4a8fbaa4,0x10009000)
        self.uc.mem_write(0x4a8efe94,struct.pack('<I',empty))
        self.uc.mem_write(0x4a90cef4,struct.pack('<7I',0,0,0,0x4a8fbaa4,0,0,0))
        self.call(0x4a6bc870,0x4a90cef4,attributes)
        if (self.read32(0x4a90cef8)-self.read32(0x4a90cef4))//4!=len(self.names):raise RuntimeError('Original Attribute definitions count differs')
        # Actual Perk lookup executes against an explicit empty initialized
        # definition cache. Never count missing definitions as restored effects.
        self.uc.mem_write(0x4a8fbbfc,struct.pack('<I',1));self.uc.mem_write(0x4a8fbbc8,bytes(36))
        self.uc.mem_write(0x10009080,struct.pack('<3I',0x10009000,0x10009000,0x10009001))

    def read_data(self,address,node,cloned=False):
        base={'fields':[guest_string(self,address+o) for o in (0x4c,0x70,0x7c,0x40)]+['','',guest_string(self,address+0x88)],
              'name_hash':self.read32(address+0x1dc),'subtype_hash':self.read32(address+0x1e0)}
        numbers=[]
        for offset in NUMBER_OFFSETS:
            if offset in (0x1c8,0x17c):value=self.call(0x4a2547c0,address+offset)
            elif offset in (0x1f1,0xdc,0x1b8):value=self.uc.mem_read(address+offset,1)[0]
            else:value=self.read32(address+offset)
            numbers.append(value)
        defined=0xffff if 'ShopHide' in node.attrib else 0xffbf
        if not defined & (1<<6):numbers[6]=0 # Unwritten original field; do not infer a constant from allocator fill.
        from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1
        longs=[]
        for offset in LONG_OFFSETS:
            self.call(0x4a24dd60,address+offset)
            longs.append(self.uc.reg_read(UC_ARM_REG_R0)|(self.uc.reg_read(UC_ARM_REG_R1)<<32))
        values={}
        empty=self.read32(0x4a8efe94)
        for pointer in range(self.read32(address+0x218),self.read32(address+0x21c),4):
            block=self.read32(pointer)
            for p in range(block,block+128,8):
                key=self.read32(p)
                if key!=empty:values[self.names.index(guest_string(self,key))]=self.read32(p+4)
        return {'base':base,'extra':[guest_string(self,address+o) for o in EXTRA_OFFSETS],
                'numbers':numbers,'longs':longs,'attributes':[[i,v]for i,v in sorted(values.items())], 'numbers_defined':defined}
