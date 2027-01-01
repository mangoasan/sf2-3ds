"""Supported ItemInfo text fields and full original constructor oracle.

The oracle executes ItemInfo; only s3eConfigGetString and explicit initialized
static environment are supplied. Commercial attributes/perks are not a portable
ItemInfo implementation. Source CreatePlayer children use only this text subset.
"""
import struct
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_LR,UC_ARM_REG_PC
from sf2_action_assets import OriginalActions
from sf2_attack_assets import guest_string

FIELDS=('Name','Type','SubType','Model','CopyParentType','CopyParentSubtype',
        'IphoneID','IpadHDID','AndroidID','WinPhoneID','ChineseID')
DEVICES={'other':0,'iphone':1,'ipadhd':2,'android':3,'winmobile':4}
OFFSETS=(0x4c,0x70,0x7c,0x40,0x23c,0x248,0x88)

def item_input(node):
    unknown=set(node.attrib)-set(FIELDS)
    if unknown or len(node):raise ValueError(f'Unsupported ItemInfo fields/children: {sorted(unknown)}')
    return [node.get(name,'') for name in FIELDS]

def item_base(node,device,china):
    fields=item_input(node)
    def hash_text(text):
        value=0
        for b in text.encode():value=(5*value+b)&0xffffffff
        return value
    platform=fields[10] if china else fields[5+DEVICES[device]] if DEVICES[device] else ''
    return {'fields':fields[:6]+[platform],'name_hash':hash_text(fields[0]),'subtype_hash':hash_text(fields[2])}


class OriginalItems(OriginalActions):
    def __init__(self):
        super().__init__();self.allocation_fill=0xa5
        self.uc.hook_add(UC_HOOK_CODE,self.config,begin=0x4a000614,end=0x4a000614)
        self.executed={address:0 for address in (0x4a258770,0x4a2580d0,0x4a25718c)}
        for address in self.executed:self.uc.hook_add(UC_HOOK_CODE,self.observe,begin=address,end=address)
        self.uc.hook_add(UC_HOOK_CODE,self.create_boundary,begin=0x4a49a410,end=0x4a49a410)

    def create_boundary(self,uc,address,size,context):
        # Complete child-model construction is outside this subset oracle.
        if not getattr(self,'observe_create_forwarding',False):raise RuntimeError('Unexpected full CreatePlayer model construction')
        model=uc.reg_read(UC_ARM_REG_R0);items=uc.reg_read(UC_ARM_REG_R1);name=uc.reg_read(UC_ARM_REG_R2)
        first,last=self.read32(items),self.read32(items+4)
        self.create_forwarded=(model,[self.read32(p) for p in range(first,last,4)],guest_string(self,name))
        uc.reg_write(UC_ARM_REG_R0,0x76543210);uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    def observe(self,uc,address,size,context):self.executed[address]+=1
    def text(self,pointer):
        data=bytearray()
        while True:
            b=self.uc.mem_read(pointer+len(data),1)[0]
            if not b:return bytes(data)
            data.append(b)
            if len(data)>16384:raise RuntimeError('Unterminated guest Item text')

    def config(self,uc,address,size,context):
        if self.text(uc.reg_read(UC_ARM_REG_R0))!=b'MYSETTINGS' or self.text(uc.reg_read(UC_ARM_REG_R1))!=b'Device':
            raise RuntimeError('Unexpected ItemInfo platform config request')
        uc.mem_write(uc.reg_read(UC_ARM_REG_R2),self.device.encode()+b'\0')
        uc.reg_write(UC_ARM_REG_R0,0);uc.reg_write(UC_ARM_REG_PC,uc.reg_read(UC_ARM_REG_LR))

    def environment(self,device='android',china=0,key64=(0x13579bdf,0x2468ace0),key32=0x10203040):
        self.device=device
        # Explicit already-initialized singleton guards, not replacements of
        # Item parsing. Dynamic commercial-attribute catalog is empty here;
        # supported source children contain no such attributes.
        for guard in (0x4a90bd8c,0x4a90cef0,0x4a8fa840,0x4a8fbbf8):self.uc.mem_write(guard,struct.pack('<I',1))
        self.uc.mem_write(0x4a90bd90,struct.pack('<2I',china,0))
        self.uc.mem_write(0x4a90cef4,bytes(12))
        self.uc.mem_write(0x4a8fa838,struct.pack('<2I',*key64))
        self.uc.mem_write(0x4a8fbbf0,struct.pack('<2I',key32,0))

    def base(self,address):
        return {'fields':[guest_string(self,address+offset) for offset in OFFSETS],
                'name_hash':self.read32(address+0x1dc),'subtype_hash':self.read32(address+0x1e0)}

    def load_item(self,node,device='android',china=0,key64=(0x13579bdf,0x2468ace0),key32=0x10203040):
        self.environment(device,china,key64,key32)
        child=self.parse_action(node)
        for i,name in enumerate(('CopyParentType','CopyParentSubtype')):
            data=node.get(name,'').encode();pointer=0x10009000+i*0x100
            self.uc.mem_write(pointer,data+b'\0')
            self.uc.mem_write(pointer+0x80,struct.pack('<3I',pointer,pointer+len(data),pointer+len(data)+1))
        self.uc.mem_write(self.OBJECT,bytes([self.allocation_fill])*600)
        self.call(0x4a258770,self.OBJECT,self.read32(child),0x10009080,0x10009180)
        return self.base(self.OBJECT)
