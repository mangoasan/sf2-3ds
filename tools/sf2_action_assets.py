"""Offline base Action scheduling; guest oracle keeps original ARM pointers."""
import copy
import struct
import xml.etree.ElementTree as ET

from sf2_recovery import INPUT, OriginalLoader

PLAYERS = {"Null":0,"Me":1,"Enemy":2,"Parent":3,"Child":4,"Both":5}
EVENTS = {"":0,"None":0,"RoundStage":1,"KeyPressed":2,"KeyReleased":3,"RoundStart":4,
          "RoundEnd":5,"Hit":6,"Strike":7,"WallHit":8,"AnimationStart":9,"AnimationEnd":10,
          "IntervalStart":11,"IntervalEnd":12,"EveryFrame":13,"Birth":14,"ModExpires":15}


def action_base(node):
    # Source numeric attributes are decimal. This helper does not claim
    # compatibility with every malformed integer accepted by pugixml.
    is_frame = "Frame" in node.attrib
    return {"player":PLAYERS[node.get("Player","Me")],"kind":0 if is_frame else 1,
            "value":(int(node.get("Frame") or "0")&0xffffffff) if is_frame else EVENTS[node.get("Event","")]}


class OriginalActions(OriginalLoader):
    def __init__(self):
        super().__init__(INPUT/"ShadowFight2.elf")

    def parse_action(self,node):
        self.heap=0x20000000;self.allocations=[]
        wrapper=ET.Element("Actions");wrapper.append(copy.deepcopy(node))
        data=ET.tostring(wrapper,encoding="utf-8")
        document,parsed,holder,child,name=0x10003000,0x10004000,0x10005000,0x10005100,0x10007000
        self.uc.mem_write(self.INPUT_ADDRESS,data)
        self.call(0x4a239ad8,document)
        self.call(0x4a23a0cc,parsed,document,self.INPUT_ADDRESS,len(data),0x74,0)
        if self.read32(parsed):raise RuntimeError("original Action XML parse failed")
        self.uc.mem_write(name,b"Actions\0")
        root=self.call(0x4a2387a4,document,name)
        self.uc.mem_write(holder,struct.pack("<I",root))
        self.uc.mem_write(child,struct.pack("<I",self.call(0x4a238970,holder)))
        return child

    def load_base(self,node):
        child=self.parse_action(node)
        self.uc.mem_write(self.OBJECT,bytes([self.allocation_fill])*0x60)
        self.call(0x4a452608,self.OBJECT,0)  # Base class type is an explicit fixture.
        self.call(0x4a452464,self.OBJECT,child)
        return {"player":self.read32(self.OBJECT+4),"kind":self.read32(self.OBJECT+0x14),
                "value":self.read32(self.OBJECT+0x18)}

    def matches_frame(self,frame):
        return self.call(0x4a452640,self.OBJECT,frame)
