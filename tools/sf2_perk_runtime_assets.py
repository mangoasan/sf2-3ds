"""Evidence helpers for Perk map specialization, parameters and lifetime.

Original instructions run; only allocation/free use the inherited bounded arena.
"""
import struct
import xml.etree.ElementTree as ET

from sf2_perk_assets import OriginalPerks
from sf2_attack_assets import guest_string


class OriginalPerkRuntime(OriginalPerks):
    def map_request(self, source, parameters, rating=None):
        if len({k for k, _ in parameters}) != len(parameters):
            raise ValueError('map keys must be unique')
        header = self.call(0x4a78f3e8, 0x28)
        self.uc.mem_write(header, struct.pack('<4I', 0, 0, header, header))
        holder, hint, pair = 0x10030000, 0x10030008, 0x10030100
        self.uc.mem_write(holder, struct.pack('<3I', header, 0, header))
        for key, value in parameters:
            self.uc.mem_write(0x10031000, key.encode() + b'\0')
            self.uc.mem_write(0x10032000, value.encode() + b'\0')
            self.call(0x4a003a98, pair, 0x10031000, 0)
            self.call(0x4a003a98, pair + 12, 0x10032000, 0)
            # Genuine std::map insert/rebalance; genuine iterator in 4a6e1a84.
            self.call(0x4a19debc, 0x10030200, holder, hint, pair)
        if self.read32(holder + 4) != len(parameters):
            raise RuntimeError('original map insertion count differs')
        pointer = 0
        if rating is not None:
            doc = self.parse_document(ET.tostring(rating), 0x10023000)
            pointer = self.read32(self.child(doc, 'RatingEvaluation', 0x10006040))
        return self.call(0x4a6e1a84, source, holder, pointer)

    def ratings(self, obj):
        result = []
        for q in range(self.read32(obj + 0xec), self.read32(obj + 0xf0), 4):
            p = self.read32(q)
            result.append([guest_string(self, p), guest_string(self, p + 12),
                           guest_string(self, p + 24), self.read32(p + 36), guest_string(self, p + 40)])
        return result

    def registry(self):
        return [self.read32(p) for p in range(self.read32(0x4a90d294), self.read32(0x4a90d298), 4)]
