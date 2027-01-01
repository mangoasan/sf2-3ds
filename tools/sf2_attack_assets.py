"""Original Attack XML loading and a portable immutable SFA1 data image."""
import copy
import struct
import xml.etree.ElementTree as ET

from sf2_interval_assets import OriginalIntervals, definitions
from sf2_move_assets import truth


def float_bits(value):
    return struct.unpack("<I",struct.pack("<f",float(value)))[0]


def attack_definition(node, owner=""):
    base = definitions(ET.fromstring("<Intervals>"+ET.tostring(node,encoding="unicode")+"</Intervals>"))[0]
    damage, impulse, combo = node.find("Damage"), node.find("Impulse"), node.find("Combo")
    get = lambda element,key,default: element.get(key,default) if element is not None else default
    block, invulnerable, parts = node.find("IgnoresBlock"),node.find("IgnoresInvulnerable"),node.find("AttackingParts")
    names = lambda element: [child.get("Name","") for child in element] if element is not None else []
    # ElementTree stores PCDATA as text/tail; the original loops over every
    # child, including MagicSawStart's stray backtick (an empty Name).
    part_names=[]
    if parts is not None:
        if parts.text and parts.text.strip():part_names.append("")
        for child in parts:
            part_names.append(child.get("Name",""))
            if child.tail and child.tail.strip():part_names.append("")
    split = lambda element: [part for part in get(element,"Name","").split("|") if part]
    flags = int(not truth(node.get("NoEffect",""))) | (int(bool(part_names))<<1)
    flags |= int(block is not None)<<2 | int(invulnerable is not None)<<3 | int(truth(get(damage,"NoCritical","")))<<4
    hits=[{"name":child.get("Name",""),"start":int(child.get("Start",str(base["start"]))),
           "end":int(child.get("End",str(base["end"])))} for child in node if child.tag=="Hit"]
    factors, defenses = [],[]
    if damage is not None:
        for child in damage:
            if child.tag=="Damage":factors.append({"name":child.get("Type",""),"shift_bits":float_bits(child.get("Shift","0"))})
            elif child.tag=="Defense":defenses.append(child.get("Type",""))
            else:raise ValueError("unsupported Damage child "+child.tag)
    return {**base,"owner":owner,"damage_bits":float_bits(get(damage,"Value","0")),
        "body_part":get(damage,"BodyPart",""),"impulse_bits":[float_bits(get(impulse,k,"0"))for k in ("X","Y","Z")],
        "combo_time":int(get(combo,"Time","0"))&0xffffffff,"flags":flags,"parts":part_names,"hits":hits,
        "ignore_block_names":split(block),"ignore_invulnerable_names":split(invulnerable),
        "damage_factors":factors,"defense_names":defenses}


def guest_string(machine, address):
    first,last=machine.read32(address),machine.read32(address+4)
    return bytes(machine.uc.mem_read(first,last-first)).decode() if first!=last else ""


def guest_strings(machine,address,stride=12):
    return [guest_string(machine,p) for p in range(machine.read32(address),machine.read32(address+4),stride)]


def original_attack(machine,node,owner="",reset=True):
    if reset:
        machine.heap=0x20000000;machine.allocations=[]
    wrapper=ET.Element("Intervals");wrapper.append(copy.deepcopy(node))
    data=ET.tostring(wrapper,encoding="utf-8")
    document,parsed,holder,child,name=0x10003000,0x10004000,0x10005000,0x10005100,0x10007000
    machine.uc.mem_write(machine.INPUT_ADDRESS,data)
    machine.call(0x4a239ad8,document)
    machine.call(0x4a23a0cc,parsed,document,machine.INPUT_ADDRESS,len(data),0x74,0)
    if machine.read32(parsed):raise RuntimeError("original Attack XML parse failed")
    machine.uc.mem_write(name,b"Intervals\0")
    root=machine.call(0x4a2387a4,document,name)
    machine.uc.mem_write(holder,struct.pack("<I",root))
    pointer=machine.call(0x4a238970,holder)
    machine.uc.mem_write(child,struct.pack("<I",pointer))
    machine.uc.mem_write(machine.OBJECT,bytes([machine.allocation_fill])*0xd4)
    machine.call(0x4a47042c,machine.OBJECT)
    machine.call(0x4a46fc3c,machine.OBJECT,child)
    # Base parsing dispatches to real Attack virtual parser +0x10=471420.
    machine.call(0x4a46fc80,machine.OBJECT)
    obj=machine.OBJECT
    hits=[]
    for p in range(machine.read32(obj+0x6c),machine.read32(obj+0x70),4):
        hit=machine.read32(p)
        hits.append({"name":guest_string(machine,hit),"start":struct.unpack("<i",machine.uc.mem_read(hit+12,4))[0],
            "end":struct.unpack("<i",machine.uc.mem_read(hit+16,4))[0]})
    factors=[]
    for p in range(machine.read32(obj+0xbc),machine.read32(obj+0xc0),16):
        factors.append({"name":guest_string(machine,p),"shift_bits":machine.read32(p+12)})
    flags=sum((machine.uc.mem_read(obj+offset,1)[0]!=0)<<bit for offset,bit in ((0x78,0),(0x40,1),(0x79,2),(0x88,3),(0x4c,4)))
    start,end=struct.unpack("<2i",machine.uc.mem_read(obj+4,8))
    return {"start":start,"end":end,"type":machine.read32(obj+24),"id":machine.read32(obj+36),
        "name":guest_string(machine,obj+12),"owner":owner,"damage_bits":machine.read32(obj+0x48),
        "body_part":guest_string(machine,obj+0x50),"impulse_bits":[machine.read32(obj+x)for x in (0x5c,0x60,0x64)],
        "combo_time":machine.read32(obj+0x68),"flags":flags,"parts":guest_strings(machine,obj+0xb0),"hits":hits,
        "ignore_block_names":guest_strings(machine,obj+0x7c),"ignore_invulnerable_names":guest_strings(machine,obj+0x8c),
        "damage_factors":factors,"defense_names":guest_strings(machine,obj+0xc8)}


class OriginalAttacks(OriginalIntervals):
    def load_attack(self,node,owner=""):
        return original_attack(self,node,owner)


def compile_attacks(rows):
    """New portable SFA1; not an original game resource format."""
    strings=bytearray();interned={};names=[];hits=[];factors=[];records=[]
    def text(value):
        if value not in interned:
            data=value.encode("utf-8")
            if b"\0" in data:raise ValueError("embedded null in Attack identifier")
            interned[value]=(len(strings),len(data));strings.extend(data+b"\0")
        return interned[value]
    def name_list(values):
        first=len(names);names.extend(text(value)for value in values)
        return first,len(values)
    for row in rows:
        ranges=[name_list(row["parts"])]
        first=len(hits)
        hits.extend((*text(h["name"]),h["start"],h["end"])for h in row["hits"])
        ranges.append((first,len(row["hits"])))
        ranges += [name_list(row["ignore_block_names"]),name_list(row["ignore_invulnerable_names"])]
        first=len(factors)
        factors.extend((*text(f["name"]),f["shift_bits"])for f in row["damage_factors"])
        ranges.append((first,len(row["damage_factors"])))
        ranges.append(name_list(row["defense_names"]))
        words=[*text(row["name"]),*text(row["owner"]),*text(row["body_part"]),row["damage_bits"],
            *row["impulse_bits"],row["combo_time"],row["flags"],*(x for r in ranges for x in r)]
        records.append(struct.pack("<2i2I24I",row["start"],row["end"],row["type"],row["id"],*words))
    records_offset=44;names_offset=records_offset+len(records)*112
    hits_offset=names_offset+len(names)*8;factors_offset=hits_offset+len(hits)*16
    strings_offset=factors_offset+len(factors)*12
    header=b"SFA1"+struct.pack("<10I",len(records),len(names),len(hits),len(factors),
        records_offset,names_offset,hits_offset,factors_offset,strings_offset,len(strings))
    return header+b"".join(records)+b"".join(struct.pack("<2I",*r)for r in names)+\
        b"".join(struct.pack("<2I2i",*r)for r in hits)+b"".join(struct.pack("<3I",*r)for r in factors)+strings
