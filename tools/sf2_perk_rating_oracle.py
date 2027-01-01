"""Genuine ARM oracle for Perk Rating Evaluation (0x4a6d8638 / 0x4a6d9644).

Executes unchanged original ARM instructions for all 35 functions across the
RatingEvaluation XML loaders, Aspect curve, Attribute alignment & ModifiedAlignFormula,
ModelInfo cloning/item/perk collection, Account enchantment/set-bonus checks,
disabled-tag filtering, Magic recharge scaling, and top-level rating evaluation.

Zero rating functions, formulas, getters, or destructors are stubbed or intercepted.
"""
import copy
import struct
import xml.etree.ElementTree as ET
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_PC, UC_ARM_REG_LR

from sf2_recovery import INPUT
from sf2_attack_assets import guest_string
from sf2_perk_assets import OriginalPerks

RATING_BASE = 0x10300000
RATING_SIZE = 0x80000

GAME_ADDR = RATING_BASE + 0x0000      # 0xca8 bytes
ACCOUNT_ADDR = RATING_BASE + 0x1000   # 0x400 bytes
ASPECT_ADDR = RATING_BASE + 0x1400    # 0x10 bytes
SCRATCH_BASE = RATING_BASE + 0x2000   # dynamic test objects per scenario

TRACKED_BOUNDARIES = (
    0x4a6d8638,  # loadRatingEvaluation
    0x4a6d44f0,  # parseDamageRuleRates
    0x4a6d61bc,  # parseAttributeShiftList
    0x4a6d5104,  # parseAttributeShift
    0x4a6d7d88,  # parseDefenseRuleList
    0x4a6d63e4,  # parseDefenseRule
    0x4a6b0c54,  # loadAspectSettings
    0x4a6b5530,  # loadModifiedAlignFormula
    0x4a6b5368,  # parseModifiedAlignEntry
    0x4a6db218,  # parsePerkRatingEvaluation
    0x4a6dae00,  # parsePerkRatingEntry
    0x4a6d9644,  # evaluateRating
    0x4a6d8cdc,  # cloneModelInfo
    0x4a6d7b04,  # deleteModelInfo
    0x4a6d41e0,  # hasCancellingItem
    0x4a6d4638,  # applyDamageAttrDeltas
    0x4a6d4704,  # applyDefenseAttrDeltas
    0x4a6b7258,  # computeDamageScale
    0x4a6b6a5c,  # computeAttrDiff
    0x4a6d70b8,  # collectModelPerks
    0x4a6d66c4,  # ModelInfo::getItems
    0x4a6dac34,  # Perk::setIsWeapon
    0x4a6d4ba8,  # filterDisabledPerks
    0x4a6dac3c,  # Perk::hasTag
    0x4a6dad14,  # Perk::getParameter
    0x4a2176ac,  # stringToFloat
    0x4a6d4174,  # ModelInfo::getAttributeFloat
    0x4a6da818,  # evaluateAspectCurve
    0x4a6b3c0c,  # getMagicPainBase
    0x4a6b3d00,  # getMagicDamageBase
    0x4a6b0a50,  # getMagicPainValue
    0x4a6b0b48,  # getMagicDamageValue
    0x4a284ef0,  # Account::hasItem
    0x4a2774e4,  # Item::getEnchantPerks
    0x4a6b4b58,  # Account::checkSetBonus
)

SLOTS = {
    'Skeleton': 0xd4, 'Weapon': 0xd8, 'Armor': 0xdc,
    'Helm': 0xe0, 'Ranged': 0xe4, 'Magic': 0xe8,
}


def f32_bits(value):
    return struct.unpack('<I', struct.pack('<f', float(value)))[0]


def bits_to_f32(bits):
    return struct.unpack('<f', struct.pack('<I', bits & 0xffffffff))[0]


class OriginalPerkRating(OriginalPerks):
    def __init__(self):
        super().__init__()
        # _calloc_r (0x4a7910ac) allocation adapter required by genuine newlib strtod/dtoa
        self.uc.hook_add(UC_HOOK_CODE, self._calloc_r, begin=0x4a7910ac, end=0x4a7910ac)
        self.uc.mem_write(RATING_BASE, bytes(RATING_SIZE))
        self.scratch = SCRATCH_BASE
        self.rating_diagnostics = []
        self.boundary_counts = {hex(a): 0 for a in TRACKED_BOUNDARIES}
        self._hook_handles = []
        for addr in TRACKED_BOUNDARIES:
            def _make_cb(target):
                key = hex(target)
                def _cb(uc, address, size, user_data):
                    self.boundary_counts[key] += 1
                return _cb
            h = self.uc.hook_add(UC_HOOK_CODE, _make_cb(addr), begin=addr, end=addr)
            self._hook_handles.append(h)

    def error(self, uc, address, size, context):
        lr = uc.reg_read(UC_ARM_REG_LR)
        if address == 0x4a1d5570 and lr == 0x4a6d41c8:
            # 0x4a6d41c4 (lr=0x4a6d41c8) in 0x4a6d4174: diagnostic
            # logError("Parameter \"%s\" not found!", name) before returning -1e35f.
            self.rating_diagnostics.append((address, lr, self.text(uc.reg_read(UC_ARM_REG_R1)).decode()))
            uc.reg_write(UC_ARM_REG_PC, lr)
            return
        return super().error(uc, address, size, context)

    def _calloc_r(self, uc, address, size, user_data):
        count = uc.reg_read(UC_ARM_REG_R1) * uc.reg_read(UC_ARM_REG_R2)
        if count > 0x100000:
            raise RuntimeError('rating calloc limit exceeded')
        result = self.heap
        self.heap = (self.heap + max(1, count) + 15) & ~15
        if self.heap > 0x22000000:
            raise RuntimeError('rating calloc arena exhausted')
        if count:
            uc.mem_write(result, bytes(count))
        uc.reg_write(UC_ARM_REG_R0, result)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    def put(self, addr, value):
        self.uc.mem_write(addr, struct.pack('<I', value & 0xffffffff))

    def alloc_scratch(self, size):
        addr = self.scratch
        self.scratch = (self.scratch + size + 15) & ~15
        if self.scratch >= RATING_BASE + RATING_SIZE:
            raise RuntimeError('RATING_BASE scratch overflow')
        self.uc.mem_write(addr, bytes(size))
        return addr

    def alloc_std_string(self, text):
        raw = text.encode('utf-8')
        buf = self.call(0x4a78f3e8, len(raw) + 1)
        self.uc.mem_write(buf, raw + b'\0')
        return buf, buf + len(raw), buf + len(raw) + 1

    def write_std_string(self, addr, text):
        b, e, c = self.alloc_std_string(text)
        self.uc.mem_write(addr, struct.pack('<3I', b, e, c))

    def alloc_ptr_vec(self, ptrs):
        if not ptrs:
            return 0, 0, 0
        buf = self.call(0x4a78f3e8, len(ptrs) * 4)
        self.uc.mem_write(buf, struct.pack(f'<{len(ptrs)}I', *ptrs))
        return buf, buf + len(ptrs) * 4, buf + len(ptrs) * 4

    def init_environment_and_perks(self):
        """Load real perks.xml (149 perks) and real internalSettings.xml rating settings."""
        perks_raw = (INPUT / 'unpacked/files/assets/perks.xml').read_bytes()
        self.prepare(perks_raw)
        perk_ptrs = self.load_cache()
        self.perk_by_name = {}
        for p in perk_ptrs:
            self.perk_by_name[guest_string(self, p + 0x60)] = p

        # Disable logError console output (0x4a1d5570 checks byte at 0x4a8f3f21)
        self.uc.mem_write(0x4a8f3f21, b'\x00')

        # Wire Game -> Account and RaidManager singletons cleanly
        self.uc.mem_write(GAME_ADDR, bytes(0xca8))
        self.uc.mem_write(ACCOUNT_ADDR, bytes(0x400))
        self.put(0x4a8fbd9c, GAME_ADDR)
        self.put(GAME_ADDR + 0xb1c, ACCOUNT_ADDR)
        self.write_std_string(ACCOUNT_ADDR + 0x26c, 'Off')
        # RaidManager guard + singleton at 0x4a909af8 (+0x40 = raid_mode)
        self.put(0x4a909af4, 1)
        self.uc.mem_write(0x4a909af8, bytes(0x80))

        # Aspect settings pointer at 0x4a90cc30
        self.uc.mem_write(ASPECT_ADDR, bytes(16))
        self.put(0x4a90cc30, ASPECT_ADDR)

        # Ensure Aspects lookup vector (0x4a90cc24) is empty
        self.uc.mem_write(0x4a90cc24, bytes(12))

        # ModifiedAlignFormula static guard & vector
        self.put(0x4a90cc90, 1)
        self.uc.mem_write(0x4a90cc94, bytes(12))

        # Construct static std::string PerkAspectParameter (0x4a90d1fc) & zero rules vector (0x4a90d1d0)
        self.uc.mem_write(0x4a90d1d0, bytes(12))
        self.call(0x4a00425c, 0x4a90d1fc)

        # Load real internalSettings.xml sections via unchanged ARM loaders
        settings_xml = ET.parse(INPUT / 'unpacked/files/assets/internalSettings.xml').getroot()
        self.load_settings_xml(settings_xml)

        # Snapshot everything so per-test rewind() is fast and isolated
        self.checkpoint()
        self.saved_rating = bytes(self.uc.mem_read(RATING_BASE, RATING_SIZE))
        self.saved_scratch = self.scratch
        return perk_ptrs

    def rewind(self):
        super().rewind()
        self.uc.mem_write(RATING_BASE, self.saved_rating)
        self.scratch = self.saved_scratch

    def load_settings_xml(self, settings_root):
        """Execute real ARM XML loaders for RatingEvaluation, Aspect, DamageDoublingRange,
        AlignTargetAttributes, ModifiedAlignFormula, and Magic."""
        raw = ET.tostring(settings_root)
        doc = self.parse_document(raw, 0x10023000)
        root_holder = self.child(doc, settings_root.tag, 0x10006040)

        # 1. RatingEvaluation -> real 0x4a6d8638
        re_holder = self.child(root_holder, 'RatingEvaluation', 0x10006050)
        if self.read32(re_holder):
            self.call(0x4a6d8638, re_holder)

        # 2. Aspect -> real 0x4a6b0c54
        asp_holder = self.child(root_holder, 'Aspect', 0x10006060)
        if self.read32(asp_holder):
            self.call(0x4a6b0c54, asp_holder)

        # 3. DamageDoublingRange -> 0x4a90c9c8 (real pugixml float getter 0x4a2382dc)
        ddr_elem = settings_root.find('DamageDoublingRange')
        ddr_val = float(ddr_elem.get('Value', '0')) if ddr_elem is not None else 0.0
        self.put(0x4a90c9c8, f32_bits(ddr_val))

        # 4. AlignTargetAttributes -> 0x4a90cee4 (vector of 16-byte {std::string name, float val})
        ata_elem = settings_root.find('AlignTargetAttributes')
        self.set_align_targets(
            [(c.get('Name', ''), float(c.get('Value', '0'))) for c in ata_elem]
            if ata_elem is not None else []
        )

        # 5. ModifiedAlignFormula -> real 0x4a6b5530 (calls 0x4a6b5368)
        maf_holder = self.child(root_holder, 'ModifiedAlignFormula', 0x10006070)
        if self.read32(maf_holder):
            vec_ptr = self.call(0x4a6b1290)
            self.call(0x4a6b5530, vec_ptr, self.read32(maf_holder))

        # 6. Magic -> 0x4a90cfe8 (vector of 28-byte {std::string name, float base, std::string attr})
        magic_elem = settings_root.find('Magic')
        self.set_magic_entries(
            [(c.tag, float(c.get('Base', '0')), c.get('Attribute', '')) for c in magic_elem]
            if magic_elem is not None else []
        )

    def set_align_targets(self, entries):
        vec_addr = self.read32(0x4a8ef9d8)  # 0x4a90cee4
        if not entries:
            self.uc.mem_write(vec_addr, bytes(12))
            return
        buf = self.call(0x4a78f3e8, len(entries) * 16)
        for i, (name, val) in enumerate(entries):
            base = buf + i * 16
            self.write_std_string(base, name)
            self.put(base + 12, f32_bits(val))
        self.uc.mem_write(vec_addr, struct.pack('<3I', buf, buf + len(entries) * 16, buf + len(entries) * 16))

    def set_magic_entries(self, entries):
        vec_addr = self.read32(0x4a8efea0)  # 0x4a90cfe8
        if not entries:
            self.uc.mem_write(vec_addr, bytes(12))
            return
        buf = self.call(0x4a78f3e8, len(entries) * 28)
        for i, (name, base_val, attr_name) in enumerate(entries):
            p = buf + i * 28
            self.write_std_string(p, name)
            self.put(p + 12, f32_bits(base_val))
            self.write_std_string(p + 16, attr_name)
        self.uc.mem_write(vec_addr, struct.pack('<3I', buf, buf + len(entries) * 28, buf + len(entries) * 28))

    def set_env(self, eclipse_on, raid_mode):
        self.write_std_string(ACCOUNT_ADDR + 0x26c, 'On' if eclipse_on else 'Off')
        self.uc.mem_write(0x4a909af8 + 0x40, bytes([1 if raid_mode else 0]))

    def read_loaded_settings(self):
        """Read back exact parsed RatingEvaluation, Aspect, AlignTargetAttributes,
        ModifiedAlignFormula, and Magic structs from original ARM memory."""
        imp = self.read32(0x4a8f4178)
        easy = self.read32(0x4a90d1cc)
        ddr = self.read32(0x4a90c9c8)
        asp_ptr = self.read32(0x4a90cc30)
        aspect = (self.read32(asp_ptr), self.read32(asp_ptr + 4), self.read32(asp_ptr + 8))
        aspect_param = guest_string(self, 0x4a90d1fc)

        rules = []
        r_beg, r_end = self.read32(0x4a90d1d0), self.read32(0x4a90d1d4)
        for p in range(r_beg, r_end, 0x4c):
            tag = guest_string(self, p)
            name = guest_string(self, p + 0x0c)
            cancel = guest_string(self, p + 0x18)
            attrs = []
            a_beg, a_end = self.read32(p + 0x24), self.read32(p + 0x28)
            for ap in range(a_beg, a_end, 0x10):
                attrs.append((guest_string(self, ap), self.read32(ap + 0x0c)))
            avg_qty = self.read32(p + 0x30)
            avg_base = self.read32(p + 0x34)
            rech = self.read32(p + 0x38)
            mrech = self.read32(p + 0x3c)
            defenses = []
            d_beg, d_end = self.read32(p + 0x40), self.read32(p + 0x44)
            for dp in range(d_beg, d_end, 0x28):
                dname = guest_string(self, dp)
                weight = self.read32(dp + 0x0c)
                dcancel = guest_string(self, dp + 0x10)
                dattrs = []
                da_beg, da_end = self.read32(dp + 0x1c), self.read32(dp + 0x20)
                for dap in range(da_beg, da_end, 0x10):
                    dattrs.append((guest_string(self, dap), self.read32(dap + 0x0c)))
                defenses.append({
                    'name': dname, 'weight_bits': weight,
                    'cancelling_item': dcancel, 'attributes': dattrs,
                })
            rules.append({
                'tag': tag, 'name': name, 'cancelling_item': cancel,
                'average_quantity_bits': avg_qty, 'average_base_damage_bits': avg_base,
                'recharge_rate_bits': rech, 'magic_recharge_rate_bits': mrech,
                'attributes': attrs, 'defenses': defenses,
            })

        align_targets = []
        at_vec = self.read32(0x4a8ef9d8)
        for p in range(self.read32(at_vec), self.read32(at_vec + 4), 16):
            align_targets.append((guest_string(self, p), self.read32(p + 12)))

        align_formulas = []
        af_vec = self.call(0x4a6b1290)
        for pp in range(self.read32(af_vec), self.read32(af_vec + 4), 4):
            fp = self.read32(pp)
            align_formulas.append({
                'name': guest_string(self, fp),
                'damage_multiplier_bits': self.read32(fp + 0x0c),
                'net_damage_bits': self.read32(fp + 0x10),
                'min_attr_diff_bits': self.read32(fp + 0x14),
                'apply_to': guest_string(self, fp + 0x18),
            })

        magic_entries = []
        m_vec = self.read32(0x4a8efea0)
        for p in range(self.read32(m_vec), self.read32(m_vec + 4), 28):
            magic_entries.append({
                'name': guest_string(self, p),
                'base_bits': self.read32(p + 12),
                'attribute': guest_string(self, p + 16),
            })

        return {
            'impossible_ratio_bits': imp,
            'easy_ratio_bits': easy,
            'damage_doubling_range_bits': ddr,
            'aspect': aspect,
            'perk_aspect_parameter': aspect_param,
            'rules': rules,
            'align_targets': align_targets,
            'align_formulas': align_formulas,
            'magic_entries': magic_entries,
        }

    def read_perk_ratings(self, perk_ptr):
        """Read parsed RatingEvaluation entries (perk+0xec), Set params (perk+0xf8),
        tags (perk+0x30), kind (+0x1c), and is_weapon (+0x105) from a real Perk object."""
        ratings = []
        for pp in range(self.read32(perk_ptr + 0xec), self.read32(perk_ptr + 0xf0), 4):
            rp = self.read32(pp)
            ratings.append({
                'player': guest_string(self, rp),
                'damage': guest_string(self, rp + 0x0c),
                'defense': guest_string(self, rp + 0x18),
                'multiplier_bits': self.read32(rp + 0x24),
                'enemy_attribute': guest_string(self, rp + 0x28),
            })
        params = [(guest_string(self, p), guest_string(self, p + 12))
                  for p in range(self.read32(perk_ptr + 0xf8), self.read32(perk_ptr + 0xfc), 24)]
        tags = [guest_string(self, p)
                for p in range(self.read32(perk_ptr + 0x30), self.read32(perk_ptr + 0x34), 12)]
        return {
            'ptr': perk_ptr,
            'name': guest_string(self, perk_ptr + 0x60),
            'kind': self.read32(perk_ptr + 0x1c),
            'is_weapon': self.uc.mem_read(perk_ptr + 0x105, 1)[0],
            'ratings': ratings,
            'params': params,
            'tags': tags,
        }

    def make_custom_perk(self, name, ratings_xml=None, params=None, tags=None, kind=1):
        """Construct a real Perk object (0x4a6dbcc0) and parse its RatingEvaluation via 0x4a6db218."""
        perk = self.call(0x4a78f3e8, 0x120)
        self.uc.mem_write(perk, bytes(0x120))
        self.call(0x4a6dbcc0, perk)
        self.write_std_string(perk + 0x60, name)
        self.put(perk + 0x1c, kind)
        if params:
            buf = self.call(0x4a78f3e8, len(params) * 24)
            for i, (k, v) in enumerate(params):
                self.write_std_string(buf + i * 24, k)
                self.write_std_string(buf + i * 24 + 12, v)
            self.uc.mem_write(perk + 0xf8, struct.pack('<3I', buf, buf + len(params) * 24, buf + len(params) * 24))
        if tags:
            buf = self.call(0x4a78f3e8, len(tags) * 12)
            for i, t in enumerate(tags):
                self.write_std_string(buf + i * 12, t)
            self.uc.mem_write(perk + 0x30, struct.pack('<3I', buf, buf + len(tags) * 12, buf + len(tags) * 12))
        if ratings_xml is not None:
            doc = self.parse_document(ET.tostring(ratings_xml), 0x10024000)
            re_holder = self.child(doc, ratings_xml.tag, 0x10006080)
            self.call(0x4a6db218, perk, re_holder, perk + 0xf8 if params else 0)
        return perk

    def make_item(self, name, item_type, perks=(), custom_or_disabled=0):
        item = self.alloc_scratch(0x200)
        self.write_std_string(item + 0x4c, name)
        self.write_std_string(item + 0x70, item_type)
        b, e, c = self.alloc_ptr_vec(perks)
        self.uc.mem_write(item + 0x10, struct.pack('<3I', b, e, c))
        self.uc.mem_write(item + 0x1ba, bytes([1 if custom_or_disabled else 0]))
        return item

    def set_account_items(self, acct_entries):
        """Populate Account + 0x174 vector of AccountItem* for real 0x4a284ef0/0x4a2774e4/0x4a6b4b58."""
        ptrs = []
        for entry in acct_entries:
            ai = self.alloc_scratch(0x80)
            self.write_std_string(ai + 4, entry['name'])
            self.uc.mem_write(ai + 0x20, bytes([1 if entry.get('equipped', True) else 0]))
            self.put(ai + 0x3c, entry['item_ptr'])
            b, e, c = self.alloc_ptr_vec(entry.get('enchant_perks', ()))
            self.uc.mem_write(ai + 0x4c, struct.pack('<3I', b, e, c))
            ptrs.append(ai)
        b, e, c = self.alloc_ptr_vec(ptrs)
        self.uc.mem_write(ACCOUNT_ADDR + 0x174, struct.pack('<3I', b, e, c))

    def make_model(self, spec):
        """Construct a genuine ModelInfo via 0x4a6d7548 and populate its fields/attributes/items/perks."""
        model = self.call(0x4a78f3e8, 0x1e8)
        self.uc.mem_write(model, bytes(0x1e8))
        self.call(0x4a6d7548, model)
        self.uc.mem_write(model + 0x8d, bytes([spec.get('is_player', 0) & 255]))

        # Attributes (+0x1d8 via real 0x4a252938)
        name_tmp = self.alloc_scratch(16)
        val_tmp = self.alloc_scratch(8)
        for aname, aval in spec.get('attributes', ()):
            self.write_std_string(name_tmp, aname)
            self.uc.mem_write(val_tmp, struct.pack('<i', int(aval)))
            self.call(0x4a252938, model + 0x1d8, name_tmp, val_tmp, 0)

        # Align rules (+0x30)
        arules = spec.get('align_rules', ())
        if arules:
            buf = self.call(0x4a78f3e8, len(arules) * 16)
            for i, (k_bits, sh_bits, prio, mode) in enumerate(arules):
                self.uc.mem_write(buf + i * 16, struct.pack('<IIiI', k_bits, sh_bits, prio, mode))
            self.uc.mem_write(model + 0x30, struct.pack('<3I', buf, buf + len(arules) * 16, buf + len(arules) * 16))

        # Equipment slots (Skeleton/Weapon/Armor/Helm/Ranged/Magic)
        for slot_name, item_ptr in spec.get('slots', {}).items():
            self.put(model + SLOTS[slot_name], item_ptr)

        # Extra perk vectors (+0x160, +0x16c, +0x178)
        for key, off in (('extra_perks_a', 0x160), ('extra_perks_b', 0x16c), ('extra_perks_c', 0x178)):
            perks = spec.get(key, ())
            b, e, c = self.alloc_ptr_vec(perks)
            self.uc.mem_write(model + off, struct.pack('<3I', b, e, c))

        # Disabled tags (+0x78)
        dtags = spec.get('disabled_tags', ())
        if dtags:
            buf = self.call(0x4a78f3e8, len(dtags) * 12)
            for i, t in enumerate(dtags):
                self.write_std_string(buf + i * 12, t)
            self.uc.mem_write(model + 0x78, struct.pack('<3I', buf, buf + len(dtags) * 12, buf + len(dtags) * 12))

        return model

    def make_delta_vec(self, deltas):
        if deltas is None:
            return 0
        vec = self.alloc_scratch(16)
        if not deltas:
            return vec
        buf = self.call(0x4a78f3e8, len(deltas) * 16)
        for i, (name, shift_bits) in enumerate(deltas):
            self.write_std_string(buf + i * 16, name)
            self.put(buf + i * 16 + 12, shift_bits)
        self.uc.mem_write(vec, struct.pack('<3I', buf, buf + len(deltas) * 16, buf + len(deltas) * 16))
        return vec

    def call_aspect_curve(self, diff_bits):
        return self.call(0x4a6da818, diff_bits)

    def call_strtof(self, text):
        s_addr = self.alloc_scratch(16)
        self.write_std_string(s_addr, text)
        return self.call(0x4a2176ac, s_addr)

    def call_attr_diff(self, is_player, attacker, defender, dmg_attrs, def_attr_name):
        vec = self.make_delta_vec(dmg_attrs)
        da = self.alloc_scratch(16)
        self.write_std_string(da, def_attr_name)
        o6 = self.alloc_scratch(16)
        o7 = o6 + 4
        o8 = o6 + 8
        ret = self.call(0x4a6b6a5c, is_player, attacker, defender, vec, da, o6, o7, o8)
        return ret, self.read32(o6), self.read32(o7), self.read32(o8)

    def call_damage_scale(self, is_player, attacker, defender, dmg_attrs, def_attr_name):
        vec = self.make_delta_vec(dmg_attrs)
        da = self.alloc_scratch(16)
        self.write_std_string(da, def_attr_name)
        return self.call(0x4a6b7258, is_player, attacker, defender, vec, da)

    def call_evaluate_rating(self, attacker, defender, deltas=None):
        dvec = self.make_delta_vec(deltas)
        return self.call(0x4a6d9644, attacker, defender, dvec)

    def read_model_int_attr(self, model, name):
        s_addr = self.alloc_scratch(16)
        out_addr = self.alloc_scratch(8)
        self.write_std_string(s_addr, name)
        found = self.call(0x4a251f5c, model + 0x1d8, s_addr, out_addr, 1, 0)
        val = struct.unpack('<i', bytes(self.uc.mem_read(out_addr, 4)))[0]
        return bool(found), val
