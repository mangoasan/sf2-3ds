#!/usr/bin/env python3
"""Verify Perk Rating Evaluation (0x4a6d8638 / 0x4a6d9644 / 0x4a6da818 / 0x4a6b6a5c / 0x4a6b7258)
against unchanged original ARM across Native C, ARM11 softfp/hardfp, and ASan/UBSan."""
import argparse
import ctypes as C
import hashlib
import json
import math
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

from sf2_recovery import ROOT, INPUT, Arm11Reader, sha256, temp_path
from sf2_perk_rating_oracle import (
    OriginalPerkRating, TRACKED_BOUNDARIES, f32_bits, bits_to_f32,
)

U = C.c_uint32
I32 = C.c_int32
SZ = C.c_size_t
VP = C.c_void_p


class Text(C.Structure):
    _fields_ = [('data', VP), ('length', SZ)]


class AttrShift(C.Structure):
    _fields_ = [('name', Text), ('shift_bits', U)]


class DefenseRule(C.Structure):
    _fields_ = [
        ('name', Text), ('weight_bits', U), ('cancelling_item', Text),
        ('attributes', VP), ('attribute_count', SZ),
    ]


class DamageRule(C.Structure):
    _fields_ = [
        ('tag', Text), ('name', Text), ('cancelling_item', Text),
        ('average_quantity_bits', U), ('average_base_damage_bits', U),
        ('recharge_rate_bits', U), ('magic_recharge_rate_bits', U),
        ('attributes', VP), ('attribute_count', SZ),
        ('defenses', VP), ('defense_count', SZ),
    ]


class AspectCurve(C.Structure):
    _fields_ = [('doubling_range_bits', U), ('limit_bits', U), ('antilimit_bits', U)]


class AlignFormula(C.Structure):
    _fields_ = [
        ('name', Text), ('damage_multiplier_bits', U), ('net_damage_bits', U),
        ('min_attr_diff_bits', U), ('apply_to', Text),
    ]


class MagicEntry(C.Structure):
    _fields_ = [('name', Text), ('base_bits', U), ('attribute', Text)]


class Settings(C.Structure):
    _fields_ = [
        ('impossible_ratio_bits', U), ('easy_ratio_bits', U),
        ('damage_doubling_range_bits', U), ('aspect', AspectCurve),
        ('perk_aspect_parameter', Text),
        ('rules', VP), ('rule_count', SZ),
        ('align_targets', VP), ('align_target_count', SZ),
        ('align_formulas', VP), ('align_formula_count', SZ),
        ('magic_entries', VP), ('magic_entry_count', SZ),
    ]


class RatingEntry(C.Structure):
    _fields_ = [
        ('player', Text), ('damage', Text), ('defense', Text),
        ('multiplier_bits', U), ('enemy_attribute', Text),
    ]


class RatingParam(C.Structure):
    _fields_ = [('key', Text), ('value', Text)]


class RatingPerk(C.Structure):
    _fields_ = [
        ('id', U), ('kind', U), ('is_weapon', U),
        ('ratings', VP), ('rating_count', SZ),
        ('params', VP), ('param_count', SZ),
        ('tags', VP), ('tag_count', SZ),
    ]


class RatingItem(C.Structure):
    _fields_ = [
        ('name', Text), ('type', Text),
        ('is_custom_or_disabled', U), ('account_has_item', U),
        ('perks', VP), ('perk_count', SZ),
        ('enchant_perks', VP), ('enchant_perk_count', SZ),
        ('enchant_set_active', VP),
    ]


class AlignRule(C.Structure):
    _fields_ = [('k_bits', U), ('shift_bits', U), ('priority', I32), ('mode', U)]


class IntAttr(C.Structure):
    _fields_ = [('name', Text), ('value', I32)]


class RatingModel(C.Structure):
    _fields_ = [
        ('is_player', U),
        ('attributes', VP), ('attribute_count', SZ),
        ('align_rules', VP), ('align_rule_count', SZ),
        ('items', VP), ('item_count', SZ),
        ('extra_perks_a', VP), ('extra_perk_a_count', SZ),
        ('extra_perks_b', VP), ('extra_perk_b_count', SZ),
        ('extra_perks_c', VP), ('extra_perk_c_count', SZ),
        ('disabled_tags', VP), ('disabled_tag_count', SZ),
    ]


class RatingEnv(C.Structure):
    _fields_ = [('eclipse_on', U), ('raid_mode', U)]


class Workspace(C.Structure):
    _fields_ = [
        ('damage_attrs', VP), ('damage_attr_capacity', SZ),
        ('defender_attrs', VP), ('defender_attr_capacity', SZ),
        ('perks_a', VP), ('perks_a_capacity', SZ),
        ('perks_b', VP), ('perks_b_capacity', SZ),
        ('numeric_scratch', VP), ('numeric_scratch_size', SZ),
    ]


class AlignOutput(C.Structure):
    _fields_ = [('diff_bits', U), ('target_diff_bits', U), ('k_bits', U), ('shift_bits', U)]


def ulp_f32(a_bits, b_bits):
    a_bits &= 0xffffffff
    b_bits &= 0xffffffff
    if a_bits == b_bits:
        return 0
    fa, fb = bits_to_f32(a_bits), bits_to_f32(b_bits)
    if math.isnan(fa) and math.isnan(fb):
        return 0
    if math.isnan(fa) or math.isnan(fb):
        return 0xffffffff
    def ordered(u):
        return (~u & 0xffffffff) if (u >> 31) else (u | 0x80000000)
    return abs(ordered(a_bits) - ordered(b_bits))


def compare_bits(label, orig_bits, arm_bits, nat_bits, transcendental=False, powf_path=False, stats=None):
    orig_bits &= 0xffffffff
    arm_bits &= 0xffffffff
    nat_bits &= 0xffffffff
    fo, fa, fn = bits_to_f32(orig_bits), bits_to_f32(arm_bits), bits_to_f32(nat_bits)
    if math.isnan(fo):
        if not (math.isnan(fa) and math.isnan(fn)):
            raise RuntimeError(f'{label}: NaN mismatch orig={orig_bits:#x} arm={arm_bits:#x} nat={nat_bits:#x}')
        return
    arm_ulp = ulp_f32(orig_bits, arm_bits)
    nat_ulp = ulp_f32(orig_bits, nat_bits)
    if stats is not None:
        if arm_ulp > stats['max_arm_ulp']:
            stats['max_arm_ulp'] = arm_ulp
        if nat_ulp > stats['max_host_ulp']:
            stats['max_host_ulp'] = nat_ulp
        if not powf_path and arm_ulp > stats['max_non_powf_arm_ulp']:
            stats['max_non_powf_arm_ulp'] = arm_ulp
    max_arm = 2 if powf_path else 0
    if arm_ulp > max_arm:
        raise RuntimeError(
            f'{label}: ARM11 mismatch orig={orig_bits:#x} ({fo!r}) vs arm={arm_bits:#x} ({fa!r}) ulp={arm_ulp}'
        )
    max_nat = 4 if (transcendental or powf_path) else 0
    if nat_ulp > max_nat:
        raise RuntimeError(
            f'{label}: Native mismatch orig={orig_bits:#x} ({fo!r}) vs nat={nat_bits:#x} ({fn!r}) ulp={nat_ulp}'
        )


class PortableRating:
    ARENA_BASE = 0x10400000
    ARENA_SIZE = 0x200000

    def __init__(self, hard):
        self.hard = hard
        self.flags = [
            os.environ.get('CC', 'clang'), '-std=c11', '-Wall', '-Wextra',
            '-Werror', '-Wconversion', '-fno-fast-math', '-ffp-contract=off',
            '-I', str(ROOT / 'engine/include'),
        ]
        self.modules = [str(ROOT / 'engine/src' / name) for name in ('perk_rating.c', 'pow2.c')]
        so = temp_path('libsf2-perk-rating' + ('-hardfp' if hard else '') + '.so')
        subprocess.run(
            self.flags + ['-O2', '-shared', '-fPIC'] + self.modules + ['-lm', '-o', str(so)],
            check=True,
        )
        self.native = C.CDLL(str(so))
        for name, args in (
            ('sf2_perk_rating_strtof', [Text, VP, SZ, VP]),
            ('sf2_perk_rating_aspect_curve', [U, VP, VP]),
            ('sf2_perk_rating_has_item', [VP, Text, VP]),
            ('sf2_perk_rating_collect_perks', [VP, VP, SZ, VP]),
            ('sf2_perk_rating_attr_diff', [U, VP, VP, VP, SZ, Text, VP, VP, VP]),
            ('sf2_perk_rating_damage_scale', [U, VP, VP, VP, SZ, Text, VP, VP, VP]),
            ('sf2_perk_rating_evaluate', [VP, VP, VP, VP, VP, SZ, VP, VP]),
        ):
            fn = getattr(self.native, name)
            fn.argtypes = args
            fn.restype = U

        elf = ROOT / 'build/recovery/armv6k' / (
            'sf2-engine-hardfp.elf' if hard else 'sf2-animation-armv6k.elf'
        )
        self.arm = Arm11Reader(elf)
        self.reset_arena()

    def reset_arena(self):
        self.keep = []
        self.arm_cursor = self.ARENA_BASE

    def hold(self, obj):
        self.keep.append(obj)
        return obj

    def arm_alloc(self, raw_bytes):
        addr = self.arm_cursor
        n = len(raw_bytes)
        self.arm_cursor = (self.arm_cursor + max(n, 4) + 7) & ~7
        if self.arm_cursor >= self.ARENA_BASE + self.ARENA_SIZE:
            raise RuntimeError('ARM rating test arena overflow')
        if n:
            self.arm.uc.mem_write(addr, raw_bytes)
        return addr

    def pack_text(self, s):
        raw = s.encode('utf-8')
        if raw:
            buf = self.hold(C.create_string_buffer(raw, len(raw)))
            nat_t = Text(C.addressof(buf), len(raw))
            arm_ptr = self.arm_alloc(raw)
        else:
            nat_t = Text(0, 0)
            arm_ptr = 0
        return nat_t, struct.pack('<II', arm_ptr, len(raw)), (arm_ptr, len(raw))

    def pack_attr_shifts(self, pairs):
        if not pairs:
            return 0, 0
        arr = self.hold((AttrShift * len(pairs))())
        arm_raw = bytearray()
        for i, (name, bits) in enumerate(pairs):
            nt, at, _ = self.pack_text(name)
            arr[i] = AttrShift(nt, bits & 0xffffffff)
            arm_raw += at + struct.pack('<I', bits & 0xffffffff)
        return C.addressof(arr), self.arm_alloc(bytes(arm_raw))

    def pack_settings(self, s):
        # Rules
        rule_arr = self.hold((DamageRule * max(len(s['rules']), 1))())
        rule_arm_raw = bytearray()
        for i, r in enumerate(s['rules']):
            tag_n, tag_a, _ = self.pack_text(r['tag'])
            name_n, name_a, _ = self.pack_text(r['name'])
            can_n, can_a, _ = self.pack_text(r['cancelling_item'])
            an_ptr, aa_ptr = self.pack_attr_shifts(r['attributes'])
            # Defenses
            defs = r['defenses']
            if defs:
                def_arr = self.hold((DefenseRule * len(defs))())
                def_arm_raw = bytearray()
                for j, d in enumerate(defs):
                    dn_n, dn_a, _ = self.pack_text(d['name'])
                    dc_n, dc_a, _ = self.pack_text(d['cancelling_item'])
                    dan_ptr, daa_ptr = self.pack_attr_shifts(d['attributes'])
                    def_arr[j] = DefenseRule(
                        dn_n, d['weight_bits'], dc_n, dan_ptr, len(d['attributes']),
                    )
                    def_arm_raw += (
                        dn_a + struct.pack('<I', d['weight_bits']) + dc_a +
                        struct.pack('<II', daa_ptr, len(d['attributes']))
                    )
                dn_ptr = C.addressof(def_arr)
                da_ptr = self.arm_alloc(bytes(def_arm_raw))
            else:
                dn_ptr = da_ptr = 0
            rule_arr[i] = DamageRule(
                tag_n, name_n, can_n,
                r['average_quantity_bits'], r['average_base_damage_bits'],
                r['recharge_rate_bits'], r['magic_recharge_rate_bits'],
                an_ptr, len(r['attributes']), dn_ptr, len(defs),
            )
            rule_arm_raw += (
                tag_a + name_a + can_a +
                struct.pack(
                    '<IIIIIIII',
                    r['average_quantity_bits'], r['average_base_damage_bits'],
                    r['recharge_rate_bits'], r['magic_recharge_rate_bits'],
                    aa_ptr, len(r['attributes']), da_ptr, len(defs),
                )
            )
        rules_n = C.addressof(rule_arr) if s['rules'] else 0
        rules_a = self.arm_alloc(bytes(rule_arm_raw)) if s['rules'] else 0

        at_n, at_a = self.pack_attr_shifts(s['align_targets'])

        # Align formulas
        afs = s['align_formulas']
        if afs:
            af_arr = self.hold((AlignFormula * len(afs))())
            af_arm_raw = bytearray()
            for i, f in enumerate(afs):
                fn_n, fn_a, _ = self.pack_text(f['name'])
                fa_n, fa_a, _ = self.pack_text(f['apply_to'])
                af_arr[i] = AlignFormula(
                    fn_n, f['damage_multiplier_bits'], f['net_damage_bits'],
                    f['min_attr_diff_bits'], fa_n,
                )
                af_arm_raw += fn_a + struct.pack(
                    '<III', f['damage_multiplier_bits'], f['net_damage_bits'],
                    f['min_attr_diff_bits'],
                ) + fa_a
            af_n = C.addressof(af_arr)
            af_a = self.arm_alloc(bytes(af_arm_raw))
        else:
            af_n = af_a = 0

        # Magic entries
        mags = s['magic_entries']
        if mags:
            mg_arr = self.hold((MagicEntry * len(mags))())
            mg_arm_raw = bytearray()
            for i, m in enumerate(mags):
                mn_n, mn_a, _ = self.pack_text(m['name'])
                ma_n, ma_a, _ = self.pack_text(m['attribute'])
                mg_arr[i] = MagicEntry(mn_n, m['base_bits'], ma_n)
                mg_arm_raw += mn_a + struct.pack('<I', m['base_bits']) + ma_a
            mg_n = C.addressof(mg_arr)
            mg_a = self.arm_alloc(bytes(mg_arm_raw))
        else:
            mg_n = mg_a = 0

        pap_n, pap_a, _ = self.pack_text(s['perk_aspect_parameter'])
        asp = s['aspect']
        nat = self.hold(Settings(
            s['impossible_ratio_bits'], s['easy_ratio_bits'],
            s['damage_doubling_range_bits'],
            AspectCurve(asp[0], asp[1], asp[2]),
            pap_n,
            rules_n, len(s['rules']),
            at_n, len(s['align_targets']),
            af_n, len(afs),
            mg_n, len(mags),
        ))
        arm_bytes = (
            struct.pack(
                '<IIIIII',
                s['impossible_ratio_bits'], s['easy_ratio_bits'],
                s['damage_doubling_range_bits'], asp[0], asp[1], asp[2],
            ) + pap_a +
            struct.pack(
                '<IIIIIIII',
                rules_a, len(s['rules']),
                at_a, len(s['align_targets']),
                af_a, len(afs),
                mg_a, len(mags),
            )
        )
        assert len(arm_bytes) == 64
        return C.addressof(nat), self.arm_alloc(arm_bytes)

    def pack_perk(self, pinfo, cache):
        key = pinfo['ptr']
        if key in cache:
            return cache[key]
        # Ratings
        rts = pinfo['ratings']
        if rts:
            r_arr = self.hold((RatingEntry * len(rts))())
            r_arm = bytearray()
            for i, re in enumerate(rts):
                pl_n, pl_a, _ = self.pack_text(re['player'])
                dm_n, dm_a, _ = self.pack_text(re['damage'])
                df_n, df_a, _ = self.pack_text(re['defense'])
                ea_n, ea_a, _ = self.pack_text(re['enemy_attribute'])
                r_arr[i] = RatingEntry(pl_n, dm_n, df_n, re['multiplier_bits'], ea_n)
                r_arm += pl_a + dm_a + df_a + struct.pack('<I', re['multiplier_bits']) + ea_a
            r_n, r_a = C.addressof(r_arr), self.arm_alloc(bytes(r_arm))
        else:
            r_n = r_a = 0
        # Params
        prs = pinfo['params']
        if prs:
            p_arr = self.hold((RatingParam * len(prs))())
            p_arm = bytearray()
            for i, (k, v) in enumerate(prs):
                kn, ka, _ = self.pack_text(k)
                vn, va, _ = self.pack_text(v)
                p_arr[i] = RatingParam(kn, vn)
                p_arm += ka + va
            p_n, p_a = C.addressof(p_arr), self.arm_alloc(bytes(p_arm))
        else:
            p_n = p_a = 0
        # Tags
        tgs = pinfo['tags']
        if tgs:
            t_arr = self.hold((Text * len(tgs))())
            t_arm = bytearray()
            for i, t in enumerate(tgs):
                tn, ta, _ = self.pack_text(t)
                t_arr[i] = tn
                t_arm += ta
            t_n, t_a = C.addressof(t_arr), self.arm_alloc(bytes(t_arm))
        else:
            t_n = t_a = 0

        obj = self.hold(RatingPerk(
            pinfo.get('id', 0), pinfo['kind'], pinfo['is_weapon'],
            r_n, len(rts), p_n, len(prs), t_n, len(tgs),
        ))
        arm_bytes = struct.pack(
            '<IIIIIIIII',
            pinfo.get('id', 0), pinfo['kind'], pinfo['is_weapon'],
            r_a, len(rts), p_a, len(prs), t_a, len(tgs),
        )
        assert len(arm_bytes) == 36
        pair = (obj, C.addressof(obj), self.arm_alloc(arm_bytes))
        cache[key] = pair
        return pair

    def pack_perk_ptr_array(self, perk_infos, cache):
        if not perk_infos:
            return 0, 0
        nat_ptrs = self.hold((VP * len(perk_infos))())
        arm_ptrs = []
        for i, pi in enumerate(perk_infos):
            _, np_, ap_ = self.pack_perk(pi, cache)
            nat_ptrs[i] = np_
            arm_ptrs.append(ap_)
        return C.addressof(nat_ptrs), self.arm_alloc(struct.pack(f'<{len(arm_ptrs)}I', *arm_ptrs))

    def pack_model(self, mspec, perk_cache):
        # Int attrs
        attrs = mspec.get('attributes', ())
        if attrs:
            a_arr = self.hold((IntAttr * len(attrs))())
            a_arm = bytearray()
            for i, (k, v) in enumerate(attrs):
                kn, ka, _ = self.pack_text(k)
                a_arr[i] = IntAttr(kn, int(v))
                a_arm += ka + struct.pack('<i', int(v))
            a_n, a_a = C.addressof(a_arr), self.arm_alloc(bytes(a_arm))
        else:
            a_n = a_a = 0

        # Align rules
        arules = mspec.get('align_rules', ())
        if arules:
            ar_arr = self.hold((AlignRule * len(arules))())
            ar_arm = bytearray()
            for i, (kb, sb, pr, md) in enumerate(arules):
                ar_arr[i] = AlignRule(kb, sb, pr, md)
                ar_arm += struct.pack('<IIiI', kb, sb, pr, md)
            ar_n, ar_a = C.addressof(ar_arr), self.arm_alloc(bytes(ar_arm))
        else:
            ar_n = ar_a = 0

        # Items
        items = mspec.get('items', ())
        if items:
            it_arr = self.hold((RatingItem * len(items))())
            it_arm = bytearray()
            for i, it in enumerate(items):
                nn, na, _ = self.pack_text(it['name'])
                tn, ta, _ = self.pack_text(it['type'])
                pn, pa = self.pack_perk_ptr_array(it.get('perks', ()), perk_cache)
                epn, epa = self.pack_perk_ptr_array(it.get('enchant_perks', ()), perk_cache)
                sa = it.get('enchant_set_active', ())
                if sa:
                    sa_arr = self.hold((U * len(sa))(*sa))
                    san, saa = C.addressof(sa_arr), self.arm_alloc(struct.pack(f'<{len(sa)}I', *sa))
                else:
                    san = saa = 0
                it_arr[i] = RatingItem(
                    nn, tn, it.get('custom_or_disabled', 0), it.get('account_has_item', 0),
                    pn, len(it.get('perks', ())),
                    epn, len(it.get('enchant_perks', ())), san,
                )
                it_arm += na + ta + struct.pack(
                    '<IIIIIII',
                    it.get('custom_or_disabled', 0), it.get('account_has_item', 0),
                    pa, len(it.get('perks', ())),
                    epa, len(it.get('enchant_perks', ())), saa,
                )
            it_n, it_a = C.addressof(it_arr), self.arm_alloc(bytes(it_arm))
        else:
            it_n = it_a = 0

        epa_n, epa_a = self.pack_perk_ptr_array(mspec.get('extra_perks_a', ()), perk_cache)
        epb_n, epb_a = self.pack_perk_ptr_array(mspec.get('extra_perks_b', ()), perk_cache)
        epc_n, epc_a = self.pack_perk_ptr_array(mspec.get('extra_perks_c', ()), perk_cache)

        dtags = mspec.get('disabled_tags', ())
        if dtags:
            dt_arr = self.hold((Text * len(dtags))())
            dt_arm = bytearray()
            for i, t in enumerate(dtags):
                tn, ta, _ = self.pack_text(t)
                dt_arr[i] = tn
                dt_arm += ta
            dt_n, dt_a = C.addressof(dt_arr), self.arm_alloc(bytes(dt_arm))
        else:
            dt_n = dt_a = 0

        nat = self.hold(RatingModel(
            mspec.get('is_player', 0),
            a_n, len(attrs), ar_n, len(arules), it_n, len(items),
            epa_n, len(mspec.get('extra_perks_a', ())),
            epb_n, len(mspec.get('extra_perks_b', ())),
            epc_n, len(mspec.get('extra_perks_c', ())),
            dt_n, len(dtags),
        ))
        arm_bytes = struct.pack(
            '<IIIIIIIIIIIIIII',
            mspec.get('is_player', 0),
            a_a, len(attrs), ar_a, len(arules), it_a, len(items),
            epa_a, len(mspec.get('extra_perks_a', ())),
            epb_a, len(mspec.get('extra_perks_b', ())),
            epc_a, len(mspec.get('extra_perks_c', ())),
            dt_a, len(dtags),
        )
        assert len(arm_bytes) == 60
        return C.addressof(nat), self.arm_alloc(arm_bytes)

    def pack_workspace(self):
        da_n = self.hold((AttrShift * 32)())
        df_n = self.hold((IntAttr * 64)())
        pa_n = self.hold((VP * 64)())
        pb_n = self.hold((VP * 64)())
        ns_n = self.hold((C.c_char * 128)())
        nat = self.hold(Workspace(
            C.addressof(da_n), 32, C.addressof(df_n), 64,
            C.addressof(pa_n), 64, C.addressof(pb_n), 64,
            C.addressof(ns_n), 128,
        ))
        da_a = self.arm_alloc(bytes(12 * 32))
        df_a = self.arm_alloc(bytes(12 * 64))
        pa_a = self.arm_alloc(bytes(4 * 64))
        pb_a = self.arm_alloc(bytes(4 * 64))
        ns_a = self.arm_alloc(bytes(128))
        arm_bytes = struct.pack('<IIIIIIIIII', da_a, 32, df_a, 64, pa_a, 64, pb_a, 64, ns_a, 128)
        assert len(arm_bytes) == 40
        return C.addressof(nat), self.arm_alloc(arm_bytes)

    def run_strtof(self, text):
        self.reset_arena()
        nt, _, (ap, al) = self.pack_text(text)
        ns_n = self.hold((C.c_char * 128)())
        out_n = U(0)
        rc_n = self.native.sf2_perk_rating_strtof(nt, C.addressof(ns_n), 128, C.byref(out_n))
        ns_a = self.arm_alloc(bytes(128))
        out_a = self.arm_alloc(bytes(4))
        # AAPCS: Text is 2-word struct passed in r0, r1; scratch in r2, size in r3, out_bits on stack
        rc_a = self.arm.call(self.arm.symbols['sf2_perk_rating_strtof'], ap, al, ns_a, 128, out_a)
        if rc_n != 0 or rc_a != 0:
            raise RuntimeError(f'sf2_perk_rating_strtof failed: {rc_n}/{rc_a}')
        return self.arm.read32(out_a), out_n.value

    def run_aspect_curve(self, diff_bits, curve):
        self.reset_arena()
        cn = self.hold(AspectCurve(curve[0], curve[1], curve[2]))
        out_n = U(0)
        rc_n = self.native.sf2_perk_rating_aspect_curve(diff_bits, C.byref(cn), C.byref(out_n))
        ca = self.arm_alloc(struct.pack('<III', curve[0], curve[1], curve[2]))
        out_a = self.arm_alloc(bytes(4))
        rc_a = self.arm.call(self.arm.symbols['sf2_perk_rating_aspect_curve'], diff_bits, ca, out_a)
        if rc_n != 0 or rc_a != 0:
            raise RuntimeError(f'sf2_perk_rating_aspect_curve failed: {rc_n}/{rc_a}')
        return self.arm.read32(out_a), out_n.value

    def run_attr_diff(self, is_player, atk_spec, def_spec, dmg_attrs, def_attr_name, settings, env):
        self.reset_arena()
        pc = {}
        sn, sa = self.pack_settings(settings)
        an, aa = self.pack_model(atk_spec, pc)
        dn, da = self.pack_model(def_spec, pc)
        dan, daa = self.pack_attr_shifts(dmg_attrs)
        defn_n, _, (defn_ap, defn_al) = self.pack_text(def_attr_name)
        en = self.hold(RatingEnv(env[0], env[1]))
        ea = self.arm_alloc(struct.pack('<II', env[0], env[1]))
        out_n = AlignOutput()
        rc_n = self.native.sf2_perk_rating_attr_diff(
            is_player, an, dn, dan, len(dmg_attrs), defn_n, sn, C.byref(en), C.byref(out_n),
        )
        out_a = self.arm_alloc(bytes(16))
        # AAPCS args: r0=is_player, r1=atk, r2=def, r3=dmg_attrs;
        # stack: damage_attr_count, def_name.data, def_name.length, settings, env, out
        rc_a = self.arm.call(
            self.arm.symbols['sf2_perk_rating_attr_diff'],
            is_player, aa, da, daa, len(dmg_attrs), defn_ap, defn_al, sa, ea, out_a,
        )
        if rc_n != 0 or rc_a != 0:
            raise RuntimeError(f'sf2_perk_rating_attr_diff failed: {rc_n}/{rc_a}')
        arm_vals = tuple(self.arm.read32(out_a + 4 * k) for k in range(4))
        nat_vals = (out_n.diff_bits, out_n.target_diff_bits, out_n.k_bits, out_n.shift_bits)
        return arm_vals, nat_vals

    def run_damage_scale(self, is_player, atk_spec, def_spec, dmg_attrs, def_attr_name, settings, env):
        self.reset_arena()
        pc = {}
        sn, sa = self.pack_settings(settings)
        an, aa = self.pack_model(atk_spec, pc)
        dn, da = self.pack_model(def_spec, pc)
        dan, daa = self.pack_attr_shifts(dmg_attrs)
        defn_n, _, (defn_ap, defn_al) = self.pack_text(def_attr_name)
        en = self.hold(RatingEnv(env[0], env[1]))
        ea = self.arm_alloc(struct.pack('<II', env[0], env[1]))
        out_n = U(0)
        rc_n = self.native.sf2_perk_rating_damage_scale(
            is_player, an, dn, dan, len(dmg_attrs), defn_n, sn, C.byref(en), C.byref(out_n),
        )
        out_a = self.arm_alloc(bytes(4))
        rc_a = self.arm.call(
            self.arm.symbols['sf2_perk_rating_damage_scale'],
            is_player, aa, da, daa, len(dmg_attrs), defn_ap, defn_al, sa, ea, out_a,
        )
        if rc_n != 0 or rc_a != 0:
            raise RuntimeError(f'sf2_perk_rating_damage_scale failed: {rc_n}/{rc_a}')
        return self.arm.read32(out_a), out_n.value

    def run_evaluate(self, settings, env, atk_spec, def_spec, deltas=()):
        self.reset_arena()
        pc = {}
        sn, sa = self.pack_settings(settings)
        en = self.hold(RatingEnv(env[0], env[1]))
        ea = self.arm_alloc(struct.pack('<II', env[0], env[1]))
        an, aa = self.pack_model(atk_spec, pc)
        dn, da = self.pack_model(def_spec, pc)
        dln, dla = self.pack_attr_shifts(deltas or ())
        wn, wa = self.pack_workspace()
        out_n = U(0)
        rc_n = self.native.sf2_perk_rating_evaluate(
            sn, C.byref(en), an, dn, dln, len(deltas or ()), wn, C.byref(out_n),
        )
        out_a = self.arm_alloc(bytes(4))
        rc_a = self.arm.call(
            self.arm.symbols['sf2_perk_rating_evaluate'],
            sa, ea, aa, da, dla, len(deltas or ()), wa, out_a,
        )
        if rc_n != 0 or rc_a != 0:
            raise RuntimeError(f'sf2_perk_rating_evaluate failed: {rc_n}/{rc_a}')
        # Return perk is_weapon states too for verification
        arm_is_w = {k: self.arm.read32(v[2] + 8) for k, v in pc.items()}
        nat_is_w = {k: v[0].is_weapon for k, v in pc.items()}
        return self.arm.read32(out_a), out_n.value, arm_is_w, nat_is_w

    def run_sanitizers(self):
        bin_path = temp_path('test-perk-rating-sanitize' + ('-hardfp' if self.hard else ''))
        subprocess.run(
            self.flags + ['-O1', '-g', '-fsanitize=address,undefined', '-fno-omit-frame-pointer'] +
            self.modules + [str(ROOT / 'engine/tests/test_perk_rating.c'), '-lm', '-o', str(bin_path)],
            check=True,
        )
        subprocess.run([str(bin_path)], check=True)


def build_c_model_spec(oracle, raw_spec, acct_map=None):
    """Build portable C model spec matching an original ARM model spec (slots ordered per 0x4a6d66c4)."""
    acct_map = acct_map or {}
    slot_order = ('Skeleton', 'Weapon', 'Ranged', 'Magic', 'Armor', 'Helm')
    items = []
    for sname in slot_order:
        it = raw_spec.get('slot_defs', {}).get(sname)
        if it is None:
            continue
        acct_info = acct_map.get(it['name'])
        items.append({
            'name': it['name'],
            'type': it['type'],
            'custom_or_disabled': it.get('custom_or_disabled', 0),
            'account_has_item': 1 if acct_info is not None else 0,
            'perks': [oracle.read_perk_ratings(p) for p in it.get('perks', ())],
            'enchant_perks': [oracle.read_perk_ratings(p) for p in acct_info['enchant_perks']] if acct_info else [],
            'enchant_set_active': list(acct_info['enchant_set_active']) if acct_info else [],
        })
    return {
        'is_player': raw_spec.get('is_player', 0),
        'attributes': list(raw_spec.get('attributes', ())),
        'align_rules': list(raw_spec.get('align_rules', ())),
        'items': items,
        'extra_perks_a': [oracle.read_perk_ratings(p) for p in raw_spec.get('extra_perks_a', ())],
        'extra_perks_b': [oracle.read_perk_ratings(p) for p in raw_spec.get('extra_perks_b', ())],
        'extra_perks_c': [oracle.read_perk_ratings(p) for p in raw_spec.get('extra_perks_c', ())],
        'disabled_tags': list(raw_spec.get('disabled_tags', ())),
    }


def make_arm_model_from_spec(oracle, raw_spec):
    slots = {}
    slot_item_ptrs = {}
    for sname, it in raw_spec.get('slot_defs', {}).items():
        ptr = oracle.make_item(it['name'], it['type'], it.get('perks', ()), it.get('custom_or_disabled', 0))
        slots[sname] = ptr
        slot_item_ptrs[it['name']] = ptr
    m = oracle.make_model({
        'is_player': raw_spec.get('is_player', 0),
        'attributes': raw_spec.get('attributes', ()),
        'align_rules': raw_spec.get('align_rules', ()),
        'slots': slots,
        'extra_perks_a': raw_spec.get('extra_perks_a', ()),
        'extra_perks_b': raw_spec.get('extra_perks_b', ()),
        'extra_perks_c': raw_spec.get('extra_perks_c', ()),
        'disabled_tags': raw_spec.get('disabled_tags', ()),
    })
    return m, slot_item_ptrs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    args = parser.parse_args()
    suffix = '-hardfp' if args.hard_float else ''

    oracle = OriginalPerkRating()
    perk_ptrs = oracle.init_environment_and_perks()
    base_settings = oracle.read_loaded_settings()
    portable = PortableRating(args.hard_float)

    stats = {'max_arm_ulp': 0, 'max_host_ulp': 0, 'max_non_powf_arm_ulp': 0}
    digest = hashlib.sha256()

    # ------------------------------------------------------------------
    # Suite 1: Verify real internalSettings.xml loader + directed XML reload
    # ------------------------------------------------------------------
    if [r['name'] for r in base_settings['rules']] != ['Weapon', 'Unarmed', 'Ranged', 'Magic']:
        raise RuntimeError(f"Unexpected real RatingEvaluation rules: {base_settings['rules']}")
    if base_settings['perk_aspect_parameter'] != 'Aspect':
        raise RuntimeError('Unexpected real PerkAspectParameter')
    if [bits_to_f32(b) for b in base_settings['aspect']] != [108.0, bits_to_f32(f32_bits(1.2)), 0.0]:
        raise RuntimeError('Unexpected real Aspect settings')
    if len(base_settings['align_targets']) != 7 or len(base_settings['align_formulas']) != 1:
        raise RuntimeError('Unexpected real AlignTargetAttributes / ModifiedAlignFormula')
    digest.update(json.dumps(base_settings, sort_keys=True).encode())

    # Directed XML settings reload check (non-Damage tag, ImpossibleRatio, EasyRatio,
    # MagicRechargeRate, Defense CancellingItem, ModifiedAlignFormula ApplyTo normalization)
    oracle.rewind()
    directed_xml = ET.fromstring('''
    <Settings>
      <RatingEvaluation ImpossibleRatio="5.5" EasyRatio="0.75" PerkAspectParameter="">
        <IgnoredRule Name="SkipMe" AverageBaseDamage="0.9">
          <Attribute Name="WeaponDamage"/>
          <Defense Name="BodyDefense" Weight="1.0"><Attribute Name="BodyDefense"/></Defense>
        </IgnoredRule>
        <Damage Name="Magic" AverageQuantity="2.5" AverageBaseDamage="0.45" RechargeRate="0.2" MagicRechargeRate="12.5" CancellingItem="NoMagic">
          <Attribute Name="MagicDamage" Shift="3.5"/>
          <Attribute Name="UnarmedDamage" Shift="-15"/>
          <Defense Name="BodyDefense" Weight="0.4" CancellingItem="CancelBody">
            <Attribute Name="BodyDefense"/>
          </Defense>
          <Defense Name="HeadDefense" Weight="0.6">
            <Attribute Name="HeadDefense"/>
          </Defense>
        </Damage>
      </RatingEvaluation>
      <Aspect DoublingRange="50" Limit="2.5" Antilimit="0.25"/>
      <DamageDoublingRange Value="10"/>
      <AlignTargetAttributes>
        <Attribute Name="MagicDamage" Value="12"/>
        <Attribute Name="BodyDefense" Value="10"/>
        <Attribute Name="HeadDefense" Value="5"/>
      </AlignTargetAttributes>
      <ModifiedAlignFormula>
        <DamageAttribute Name="MagicDamage" DamageMultiplier="1.6" NetDamage="0.25" MinAttributeDifference="-2" ApplyTo="Enemy"/>
        <DamageAttribute Name="WeaponDamage" DamageMultiplier="1.2" NetDamage="0.5" MinAttributeDifference="1" ApplyTo="BogusFallback"/>
      </ModifiedAlignFormula>
      <Magic>
        <PainRecharge Base="0.002" Attribute="MagicPainRecharge"/>
        <DamageRecharge Base="0.003" Attribute="MagicDamageRecharge"/>
      </Magic>
    </Settings>
    ''')
    oracle.load_settings_xml(directed_xml)
    dir_settings = oracle.read_loaded_settings()
    if dir_settings['impossible_ratio_bits'] != f32_bits(5.5) or dir_settings['easy_ratio_bits'] != f32_bits(0.75):
        raise RuntimeError('Directed ImpossibleRatio/EasyRatio mismatch')
    if dir_settings['align_formulas'][0]['apply_to'] != 'Enemy' or dir_settings['align_formulas'][1]['apply_to'] != 'Player':
        raise RuntimeError('ModifiedAlignFormula ApplyTo normalization mismatch')
    digest.update(json.dumps(dir_settings, sort_keys=True).encode())
    settings_loader_cases = 2

    # ------------------------------------------------------------------
    # Suite 2: strtof (0x4a2176ac) and aspect curve (0x4a6da818)
    # ------------------------------------------------------------------
    strtof_inputs = [
        '0', '100', '-42.5', '0.05', '-0.0', 'Aspect', '', 'abc', '12.5xyz',
        'nan', '-nan', 'inf', '-inf', '1e-30', '1e38', '1e40', '  +3.25',
        '0x10', '1000', '-1000',
    ]
    oracle.rewind()
    for text in strtof_inputs:
        orig_b = oracle.call_strtof(text)
        arm_b, nat_b = portable.run_strtof(text)
        compare_bits(f'strtof({text!r})', orig_b, arm_b, nat_b, transcendental=False, stats=stats)
        digest.update(struct.pack('<I', arm_b))

    aspect_curves = [
        base_settings['aspect'],
        (f32_bits(50.0), f32_bits(2.5), f32_bits(0.25)),
        (f32_bits(10.0), f32_bits(0.8), f32_bits(-0.5)),
    ]
    curve_diffs = [
        f32_bits(0.0), 0x80000000, f32_bits(1.0), f32_bits(-1.0),
        f32_bits(10.0), f32_bits(-10.0), f32_bits(54.0), f32_bits(-54.0),
        f32_bits(108.0), f32_bits(-108.0), f32_bits(216.0), f32_bits(-216.0),
        f32_bits(1000.0), f32_bits(-1000.0), f32_bits(1e-6), f32_bits(-1e-6),
        0xf99a130c, 0x799a130c, 0x7fc00000, 0x7f800000, 0xff800000,
    ]
    aspect_curve_cases = 0
    for ci, curve in enumerate(aspect_curves):
        oracle.rewind()
        oracle.uc.mem_write(oracle.read32(0x4a90cc30), struct.pack('<III', *curve))
        for db in curve_diffs:
            orig_b = oracle.call_aspect_curve(db)
            arm_b, nat_b = portable.run_aspect_curve(db, curve)
            compare_bits(f'aspect[{ci}]({db:#x})', orig_b, arm_b, nat_b, transcendental=True, stats=stats)
            digest.update(struct.pack('<I', arm_b))
            aspect_curve_cases += 1

    # ------------------------------------------------------------------
    # Suite 3: attr_diff (0x4a6b6a5c) & damage_scale (0x4a6b7258)
    # ------------------------------------------------------------------
    attr_diff_cases = 0
    align_variants = [
        # Single universal rule (k=0, shift=0)
        [(f32_bits(0.0), f32_bits(0.0), 0, 2)],
        # Mixed priorities + modes (eclipse=0, normal=1, always=2)
        [
            (f32_bits(0.25), f32_bits(2.0), 1, 2),
            (f32_bits(0.5), f32_bits(-3.0), 5, 0),
            (f32_bits(0.75), f32_bits(4.0), 5, 1),
            (f32_bits(0.4), f32_bits(1.5), 5, 2),
        ],
        # Mode 0 only (triggers empty/unmatched when eclipse=0 & raid=0 -> +-1e35)
        [(f32_bits(0.3), f32_bits(1.0), 2, 0)],
        # Empty align rules -> +-1e35
        [],
    ]
    dmg_attr_sets = [
        [('WeaponDamage', f32_bits(0.0)), ('UnarmedDamage', f32_bits(-10.0))],
        [('RangedDamage', f32_bits(0.0)), ('UnarmedDamage', f32_bits(-10.0))],
        [('RangedDamage', f32_bits(-15.0))],  # below MinAttributeDifference=0
        [('UnknownAttr', f32_bits(2.5))],
    ]
    base_attrs_a = [
        ('WeaponDamage', 30), ('UnarmedDamage', 18), ('RangedDamage', 28),
        ('MagicDamage', 25), ('BodyDefense', 22), ('HeadDefense', 16),
    ]
    base_attrs_d = [
        ('WeaponDamage', 24), ('UnarmedDamage', 20), ('RangedDamage', 19),
        ('MagicDamage', 21), ('BodyDefense', 20), ('HeadDefense', 14),
    ]
    for av_i, arules in enumerate(align_variants):
        for eclipse in (0, 1):
            for raid in (0, 1):
                for is_player in (0, 1, 2):
                    if is_player == 2 and (av_i != 0 or eclipse or raid):
                        continue
                    oracle.rewind()
                    oracle.set_env(eclipse, raid)
                    atk_raw = {'is_player': is_player, 'attributes': base_attrs_a, 'align_rules': arules}
                    def_raw = {'is_player': 0 if is_player else 1, 'attributes': base_attrs_d, 'align_rules': arules}
                    atk_m, _ = make_arm_model_from_spec(oracle, atk_raw)
                    def_m, _ = make_arm_model_from_spec(oracle, def_raw)
                    atk_c = build_c_model_spec(oracle, atk_raw)
                    def_c = build_c_model_spec(oracle, def_raw)
                    for ds_i, dset in enumerate(dmg_attr_sets):
                        if av_i >= 2 and ds_i >= 2:
                            continue
                        orig_ad = oracle.call_attr_diff(is_player, atk_m, def_m, dset, 'BodyDefense')
                        arm_ad, nat_ad = portable.run_attr_diff(
                            is_player, atk_c, def_c, dset, 'BodyDefense', base_settings, (eclipse, raid),
                        )
                        for fi, fname in enumerate(('diff', 'target_diff', 'k', 'shift')):
                            compare_bits(
                                f'attr_diff[av={av_i},ec={eclipse},rd={raid},pl={is_player},ds={ds_i}].{fname}',
                                orig_ad[fi], arm_ad[fi], nat_ad[fi],
                                transcendental=(fi == 0), powf_path=(fi == 0), stats=stats,
                            )
                            digest.update(struct.pack('<I', arm_ad[fi]))
                        orig_sc = oracle.call_damage_scale(is_player, atk_m, def_m, dset, 'BodyDefense')
                        arm_sc, nat_sc = portable.run_damage_scale(
                            is_player, atk_c, def_c, dset, 'BodyDefense', base_settings, (eclipse, raid),
                        )
                        compare_bits(
                            f'damage_scale[av={av_i},ec={eclipse},rd={raid},pl={is_player},ds={ds_i}]',
                            orig_sc, arm_sc, nat_sc, transcendental=True, powf_path=True, stats=stats,
                        )
                        digest.update(struct.pack('<I', arm_sc))
                        attr_diff_cases += 1

    # ------------------------------------------------------------------
    # Suite 4: ALL 23 real perks.xml RatingEvaluation definitions + specialized overrides
    # ------------------------------------------------------------------
    real_rating_perks = []
    for p in perk_ptrs:
        info = oracle.read_perk_ratings(p)
        if info['ratings']:
            real_rating_perks.append(info)
    total_real_rating_entries = sum(len(x['ratings']) for x in real_rating_perks)
    if len(real_rating_perks) != 23 or total_real_rating_entries != 41:
        raise RuntimeError(
            f'Expected 23 real RatingEvaluation perks / 41 entries, got {len(real_rating_perks)} / {total_real_rating_entries}'
        )

    source_perk_eval_cases = 0
    std_align = [(f32_bits(0.2), f32_bits(1.5), 0, 2)]
    std_atk_attrs = [
        ('WeaponDamage', 32), ('UnarmedDamage', 24), ('RangedDamage', 26),
        ('MagicDamage', 30), ('BodyDefense', 25), ('HeadDefense', 20),
        ('EnchantmentResistance', 120),
    ]
    std_def_attrs = [
        ('WeaponDamage', 28), ('UnarmedDamage', 22), ('RangedDamage', 22),
        ('MagicDamage', 25), ('BodyDefense', 24), ('HeadDefense', 18),
        ('EnchantmentResistance', 90),
    ]
    for info in real_rating_perks:
        for role in ('attacker', 'defender'):
            oracle.rewind()
            oracle.set_env(0, 0)
            atk_raw = {
                'is_player': 1, 'attributes': std_atk_attrs, 'align_rules': std_align,
                'extra_perks_a': [info['ptr']] if role == 'attacker' else [],
            }
            def_raw = {
                'is_player': 0, 'attributes': std_def_attrs, 'align_rules': std_align,
                'extra_perks_a': [info['ptr']] if role == 'defender' else [],
            }
            atk_m, _ = make_arm_model_from_spec(oracle, atk_raw)
            def_m, _ = make_arm_model_from_spec(oracle, def_raw)
            atk_c = build_c_model_spec(oracle, atk_raw)
            def_c = build_c_model_spec(oracle, def_raw)
            orig_r = oracle.call_evaluate_rating(atk_m, def_m, None)
            arm_r, nat_r, _, _ = portable.run_evaluate(base_settings, (0, 0), atk_c, def_c, ())
            compare_bits(
                f"real_perk[{info['name']}:{role}]",
                orig_r, arm_r, nat_r, transcendental=True, powf_path=True, stats=stats,
            )
            digest.update(struct.pack('<I', arm_r))
            source_perk_eval_cases += 1

    # Specialized real perks via 0x4a256af0 (Set Aspect/DamageRating/DefenseRating/MultiplierRating)
    specialized_cases = 0
    for req_xml in (
        '<Perk Name="PERK_ITEM_SPECIAL_LIFESTEAL"><Set Aspect="250" DamageRating="Ranged" MultiplierRating="2.5"/></Perk>',
        '<Perk Name="PERK_ITEM_SPECIAL_REGENERATION"><Set Aspect="180" DefenseRating="HeadDefense"/></Perk>',
        '<Perk Name="PERK_ITEM_SPECIAL_TIME_BOMB"><Set Aspect="320" MultiplierRating="1.75"/></Perk>',
    ):
        oracle.rewind()
        sp_ptr = oracle.request(ET.fromstring(req_xml))
        if not sp_ptr:
            raise RuntimeError(f'Specialization failed for {req_xml}')
        for role in ('attacker', 'defender'):
            atk_raw = {
                'is_player': 1, 'attributes': std_atk_attrs, 'align_rules': std_align,
                'extra_perks_a': [sp_ptr] if role == 'attacker' else [],
            }
            def_raw = {
                'is_player': 0, 'attributes': std_def_attrs, 'align_rules': std_align,
                'extra_perks_a': [sp_ptr] if role == 'defender' else [],
            }
            atk_m, _ = make_arm_model_from_spec(oracle, atk_raw)
            def_m, _ = make_arm_model_from_spec(oracle, def_raw)
            atk_c = build_c_model_spec(oracle, atk_raw)
            def_c = build_c_model_spec(oracle, def_raw)
            orig_r = oracle.call_evaluate_rating(atk_m, def_m, None)
            arm_r, nat_r, _, _ = portable.run_evaluate(base_settings, (0, 0), atk_c, def_c, ())
            compare_bits(f'specialized[{specialized_cases}:{role}]', orig_r, arm_r, nat_r, transcendental=True, powf_path=True, stats=stats)
            digest.update(struct.pack('<I', arm_r))
            specialized_cases += 1

    # ------------------------------------------------------------------
    # Suite 5: Directed full 0x4a6d9644 edge cases covering every branch
    # ------------------------------------------------------------------
    directed_eval_cases = 0

    # 5a. CancellingItem on Damage (NoRanged, NoMagic), deltas (first-match damage +
    #     all-match defender clone truncation + inserting missing attr + original defender untouched)
    oracle.rewind()
    deltas_5a = [
        ('WeaponDamage', f32_bits(4.5)),
        ('BodyDefense', f32_bits(-3.75)),
        ('HeadDefense', f32_bits(5.25)),
        ('UnarmedDamage', f32_bits(2.0)),
    ]
    atk_raw = {
        'is_player': 1,
        'attributes': std_atk_attrs,
        'align_rules': std_align,
        'slot_defs': {
            'Weapon': {'name': 'Sword_A', 'type': 'Weapon', 'perks': [oracle.perk_by_name['PERK_ITEM_SPECIAL_BLEEDING']]},
            'Ranged': {'name': 'NoRanged', 'type': 'Ranged', 'perks': []},
            'Magic': {'name': 'NoMagic', 'type': 'Magic', 'perks': []},
        },
        'extra_perks_b': [oracle.perk_by_name['PERK_ITEM_SPECIAL_PRECISION']],
        'extra_perks_c': [oracle.perk_by_name['PERK_ITEM_SPECIAL_FRENZY']],
    }
    def_raw = {
        'is_player': 0,
        # Omit HeadDefense so 0x4a6d4704 inserts it into defender_clone!
        'attributes': [a for a in std_def_attrs if a[0] != 'HeadDefense'],
        'align_rules': std_align,
        'extra_perks_a': [oracle.perk_by_name['PERK_ITEM_SPECIAL_SHIELDING']],
        'extra_perks_b': [oracle.perk_by_name['PERK_ITEM_SPECIAL_DAMAGE_RETURN']],
    }
    atk_m, _ = make_arm_model_from_spec(oracle, atk_raw)
    def_m, _ = make_arm_model_from_spec(oracle, def_raw)
    atk_c = build_c_model_spec(oracle, atk_raw)
    def_c = build_c_model_spec(oracle, def_raw)
    orig_r = oracle.call_evaluate_rating(atk_m, def_m, deltas_5a)
    # Verify defender original attributes were NOT mutated by 0x4a6d4704 (clone worked!)
    found_hd, _ = oracle.read_model_int_attr(def_m, 'HeadDefense')
    found_bd, val_bd = oracle.read_model_int_attr(def_m, 'BodyDefense')
    if found_hd or not found_bd or val_bd != 24:
        raise RuntimeError('Original defender mutated by evaluateRating!')
    arm_r, nat_r, arm_w, nat_w = portable.run_evaluate(base_settings, (0, 0), atk_c, def_c, deltas_5a)
    compare_bits('directed_5a_cancel_deltas_clone', orig_r, arm_r, nat_r, transcendental=True, powf_path=True, stats=stats)
    # Verify Weapon perk got is_weapon=1 via 0x4a6dac34
    bleed_ptr = oracle.perk_by_name['PERK_ITEM_SPECIAL_BLEEDING']
    if oracle.uc.mem_read(bleed_ptr + 0x105, 1)[0] != 1 or arm_w[bleed_ptr] != 1 or nat_w[bleed_ptr] != 1:
        raise RuntimeError('Weapon perk is_weapon flag mismatch')
    digest.update(struct.pack('<I', arm_r))
    directed_eval_cases += 1

    # 5b. High-damage >= 1.0f clamp + Enemy attacking Player (isPlayer=0) + Eclipse=1
    for is_pl, ec in ((1, 0), (0, 1)):
        oracle.rewind()
        oracle.set_env(ec, 0)
        atk_raw = {
            'is_player': is_pl,
            'attributes': [('WeaponDamage', 200), ('UnarmedDamage', 180), ('RangedDamage', 190), ('MagicDamage', 195), ('EnchantmentResistance', 50)],
            'align_rules': [(f32_bits(0.1), f32_bits(0.0), 1, 0), (f32_bits(0.1), f32_bits(0.0), 1, 1)],
            'extra_perks_a': [oracle.perk_by_name['PERK_ITEM_SPECIAL_LIFESTEAL']],
        }
        def_raw = {
            'is_player': 1 - is_pl,
            'attributes': [('BodyDefense', 10), ('HeadDefense', 10), ('EnchantmentResistance', 5)],
            'align_rules': [(f32_bits(0.1), f32_bits(0.0), 1, 0), (f32_bits(0.1), f32_bits(0.0), 1, 1)],
            'extra_perks_a': [oracle.perk_by_name['PERK_ITEM_SPECIAL_DAMAGE_ABSORPTION_BODY']],
        }
        atk_m, _ = make_arm_model_from_spec(oracle, atk_raw)
        def_m, _ = make_arm_model_from_spec(oracle, def_raw)
        atk_c = build_c_model_spec(oracle, atk_raw)
        def_c = build_c_model_spec(oracle, def_raw)
        orig_r = oracle.call_evaluate_rating(atk_m, def_m, None)
        arm_r, nat_r, _, _ = portable.run_evaluate(base_settings, (ec, 0), atk_c, def_c, ())
        compare_bits(f'directed_5b_clamp[pl={is_pl},ec={ec}]', orig_r, arm_r, nat_r, transcendental=True, powf_path=True, stats=stats)
        digest.update(struct.pack('<I', arm_r))
        directed_eval_cases += 1

    # 5c. Account enchantment & Set-Bonus checks (0x4a284ef0, 0x4a2774e4, 0x4a6b4b58):
    #     both complete set (all equipped items carry set perk) and incomplete set,
    #     plus custom_or_disabled=1 skipping Account enchants!
    for complete_set in (True, False):
        for custom_flag in (0, 1):
            oracle.rewind()
            oracle.set_env(0, 0)
            set_perk = oracle.make_custom_perk(
                'SET_MONK_TEST',
                ratings_xml=ET.fromstring('<RatingEvaluation><Rating Player="Me" Damage="Weapon" Multiplier="1.8" EnemyAttribute="EnchantmentResistance"/></RatingEvaluation>'),
                params=[('Aspect', '200')],
                tags=['SetBonus'],
                kind=0,
            )
            ench_perk = oracle.make_custom_perk(
                'ENCH_NORMAL_TEST',
                ratings_xml=ET.fromstring('<RatingEvaluation><Rating Player="Me" Damage="Weapon" Defense="BodyDefense" Multiplier="1.35" EnemyAttribute="EnchantmentResistance"/></RatingEvaluation>'),
                params=[('Aspect', '150')],
                tags=['NormalEnch'],
                kind=1,
            )
            atk_raw = {
                'is_player': 1,
                'attributes': std_atk_attrs,
                'align_rules': std_align,
                'slot_defs': {
                    'Weapon': {'name': 'MonkKatar', 'type': 'Weapon', 'perks': [], 'custom_or_disabled': custom_flag},
                    'Armor': {'name': 'MonkRobe', 'type': 'Armor', 'perks': [], 'custom_or_disabled': 0},
                    'Helm': {'name': 'MonkHelm', 'type': 'Helm', 'perks': [], 'custom_or_disabled': 0},
                },
            }
            def_raw = {'is_player': 0, 'attributes': std_def_attrs, 'align_rules': std_align}
            atk_m, item_ptrs = make_arm_model_from_spec(oracle, atk_raw)
            def_m, _ = make_arm_model_from_spec(oracle, def_raw)
            armor_ench = [set_perk] if complete_set else []
            oracle.set_account_items([
                {'name': 'MonkKatar', 'item_ptr': item_ptrs['MonkKatar'], 'equipped': True, 'enchant_perks': [set_perk, ench_perk]},
                {'name': 'MonkRobe', 'item_ptr': item_ptrs['MonkRobe'], 'equipped': True, 'enchant_perks': armor_ench},
                {'name': 'MonkHelm', 'item_ptr': item_ptrs['MonkHelm'], 'equipped': True, 'enchant_perks': [set_perk]},
            ])
            acct_map = {
                'MonkKatar': {'enchant_perks': [set_perk, ench_perk], 'enchant_set_active': [1 if complete_set else 0, 0]},
                'MonkRobe': {'enchant_perks': armor_ench, 'enchant_set_active': [1 if complete_set else 0] if armor_ench else []},
                'MonkHelm': {'enchant_perks': [set_perk], 'enchant_set_active': [1 if complete_set else 0]},
            }
            atk_c = build_c_model_spec(oracle, atk_raw, acct_map=acct_map)
            def_c = build_c_model_spec(oracle, def_raw)
            orig_r = oracle.call_evaluate_rating(atk_m, def_m, None)
            arm_r, nat_r, _, _ = portable.run_evaluate(base_settings, (0, 0), atk_c, def_c, ())
            compare_bits(
                f'directed_5c_account[set={complete_set},custom={custom_flag}]',
                orig_r, arm_r, nat_r, transcendental=True, powf_path=True, stats=stats,
            )
            digest.update(struct.pack('<I', arm_r))
            directed_eval_cases += 1

    # 5d. Disabled tags filter (0x4a6d4ba8 + 0x4a6dac3c): matching tag removes multiple perks,
    #     non-matching tag preserves, empty tag "" wipes all perks!
    for dtags in (['NoTag'], ['Fire'], ['Fire', 'Ice'], ['']):
        oracle.rewind()
        p_fire1 = oracle.make_custom_perk(
            'FIRE_1',
            ratings_xml=ET.fromstring('<RatingEvaluation><Rating Player="Me" Damage="Weapon" Multiplier="1.6" EnemyAttribute="EnchantmentResistance"/></RatingEvaluation>'),
            params=[('Aspect', '140')], tags=['Fire'], kind=1,
        )
        p_fire2 = oracle.make_custom_perk(
            'FIRE_2',
            ratings_xml=ET.fromstring('<RatingEvaluation><Rating Player="Me" Damage="Weapon" Multiplier="1.4" EnemyAttribute="EnchantmentResistance"/></RatingEvaluation>'),
            params=[('Aspect', '110')], tags=['Fire', 'Other'], kind=1,
        )
        p_ice = oracle.make_custom_perk(
            'ICE_1',
            ratings_xml=ET.fromstring('<RatingEvaluation><Rating Player="Me" Damage="Unarmed" Multiplier="1.7" EnemyAttribute="EnchantmentResistance"/></RatingEvaluation>'),
            params=[('Aspect', '130')], tags=['Ice'], kind=1,
        )
        atk_raw = {
            'is_player': 1, 'attributes': std_atk_attrs, 'align_rules': std_align,
            'extra_perks_a': [p_fire1, p_ice, p_fire2],
            'disabled_tags': dtags,
        }
        def_raw = {'is_player': 0, 'attributes': std_def_attrs, 'align_rules': std_align}
        atk_m, _ = make_arm_model_from_spec(oracle, atk_raw)
        def_m, _ = make_arm_model_from_spec(oracle, def_raw)
        atk_c = build_c_model_spec(oracle, atk_raw)
        def_c = build_c_model_spec(oracle, def_raw)
        orig_r = oracle.call_evaluate_rating(atk_m, def_m, None)
        arm_r, nat_r, _, _ = portable.run_evaluate(base_settings, (0, 0), atk_c, def_c, ())
        compare_bits(f'directed_5d_disabled_tags[{dtags}]', orig_r, arm_r, nat_r, transcendental=True, powf_path=True, stats=stats)
        digest.update(struct.pack('<I', arm_r))
        directed_eval_cases += 1

    # 5e. Directed settings with MagicRechargeRate > 0 (0x4a6b3c0c/0x4a6b3d00/0x4a6b0a50/0x4a6b0b48),
    #     Defense CancellingItem checked on ATTACKER (not defender!), empty PerkAspectParameter="",
    #     and missing EnemyAttribute (-1e35f from 0x4a6d4174) + Enemy loop reading defender_clone attr!
    for has_cancel_on_atk, has_magic_attrs, omit_enemy_res in (
        (False, True, False),
        (True, True, False),
        (False, False, True),
    ):
        oracle.rewind()
        oracle.load_settings_xml(directed_xml)
        oracle.set_env(0, 0)
        cur_settings = oracle.read_loaded_settings()
        p_def_enemy = oracle.make_custom_perk(
            'DEF_ENEMY_QUIRK',
            ratings_xml=ET.fromstring('<RatingEvaluation><Rating Player="Enemy" Damage="Magic" Multiplier="2.0" EnemyAttribute="EnchantmentResistance"/></RatingEvaluation>'),
            params=[('Aspect', '50')], kind=1,
        )
        p_atk_me = oracle.make_custom_perk(
            'ATK_ME_QUIRK',
            ratings_xml=ET.fromstring('<RatingEvaluation><Rating Player="Me" Damage="Magic" Multiplier="1.5" EnemyAttribute="EnchantmentResistance"/></RatingEvaluation>'),
            params=[('Aspect', '80')], kind=1,
        )
        atk_attrs = [('MagicDamage', 24), ('UnarmedDamage', 20), ('EnchantmentResistance', 500)]
        if has_magic_attrs:
            atk_attrs += [('MagicPainRecharge', 40), ('MagicDamageRecharge', 60)]
        def_attrs = [('BodyDefense', 18), ('HeadDefense', 14)]
        if not omit_enemy_res:
            def_attrs.append(('EnchantmentResistance', 25))
        atk_raw = {
            'is_player': 0,  # exercises ModifiedAlignFormula ApplyTo="Enemy" too!
            'attributes': atk_attrs,
            'align_rules': std_align,
            'slot_defs': {'Armor': {'name': 'CancelBody', 'type': 'Armor', 'perks': []}} if has_cancel_on_atk else {},
            'extra_perks_a': [p_atk_me],
        }
        def_raw = {
            'is_player': 1,
            'attributes': def_attrs,
            'align_rules': std_align,
            # Put CancelBody on defender when not on attacker to prove 0x4a6d9884 checks ATTACKER!
            'slot_defs': {} if has_cancel_on_atk else {'Armor': {'name': 'CancelBody', 'type': 'Armor', 'perks': []}},
            'extra_perks_a': [p_def_enemy],
        }
        atk_m, _ = make_arm_model_from_spec(oracle, atk_raw)
        def_m, _ = make_arm_model_from_spec(oracle, def_raw)
        atk_c = build_c_model_spec(oracle, atk_raw)
        def_c = build_c_model_spec(oracle, def_raw)
        orig_r = oracle.call_evaluate_rating(atk_m, def_m, None)
        arm_r, nat_r, _, _ = portable.run_evaluate(cur_settings, (0, 0), atk_c, def_c, ())
        compare_bits(
            f'directed_5e_magic_cancel_missing[atk_c={has_cancel_on_atk},mag={has_magic_attrs},miss={omit_enemy_res}]',
            orig_r, arm_r, nat_r, transcendental=True, powf_path=True, stats=stats,
        )
        digest.update(struct.pack('<I', arm_r))
        directed_eval_cases += 1

    # Verify all 35/35 genuine ARM boundaries were actually executed!
    missing_boundaries = [k for k, v in oracle.boundary_counts.items() if v == 0]
    if missing_boundaries:
        raise RuntimeError(f'Unexercised original ARM boundaries: {missing_boundaries}')
    if len(oracle.rating_diagnostics) == 0:
        raise RuntimeError('Expected missing-parameter diagnostic at 0x4a6d41c8 did not fire')

    # Run ASan/UBSan test binary
    portable.run_sanitizers()

    # Build report
    impl_files = [
        'engine/include/sf2/perk_rating.h',
        'engine/src/perk_rating.c',
        'engine/tests/test_perk_rating.c',
        'engine/tests/perk_modifier_bridge.c',
        'tools/sf2_perk_rating_oracle.py',
        'tools/verify-perk-rating.py',
    ]
    src_files = [
        'input/marmalade-1.9.38/ShadowFight2.elf',
        'input/marmalade-1.9.38/unpacked/files/assets/perks.xml',
        'input/marmalade-1.9.38/unpacked/files/assets/internalSettings.xml',
    ]
    report = {
        'status': 'pass',
        'hard_float': args.hard_float,
        'settings_loader_cases': settings_loader_cases,
        'strtof_cases': len(strtof_inputs),
        'aspect_curve_cases': aspect_curve_cases,
        'attr_diff_cases': attr_diff_cases,
        'source_rating_perks': len(real_rating_perks),
        'source_rating_entries': total_real_rating_entries,
        'source_perk_eval_cases': source_perk_eval_cases,
        'specialized_eval_cases': specialized_cases,
        'directed_eval_cases': directed_eval_cases,
        'missing_attr_diagnostics': len(oracle.rating_diagnostics),
        'arm_boundaries_verified': len(TRACKED_BOUNDARIES),
        'arm_boundary_counts': oracle.boundary_counts,
        'max_arm_ulp': stats['max_arm_ulp'],
        'max_non_powf_arm_ulp': stats['max_non_powf_arm_ulp'],
        'max_host_ulp': stats['max_host_ulp'],
        'result_sha256': digest.hexdigest(),
        'implementation_sha256': {p: sha256((ROOT / p).read_bytes()) for p in impl_files},
        'source_hashes': {p: sha256((ROOT / p).read_bytes()) for p in src_files},
    }
    out_path = ROOT / 'build/recovery' / f'perk-rating{suffix}-validation.json'
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, sort_keys=True) + '\n')
    print(
        f"PERK RATING PASS ({'hardfp' if args.hard_float else 'softfp'}): "
        f"{len(TRACKED_BOUNDARIES)}/35 ARM boundaries, "
        f"strtof={len(strtof_inputs)}, aspect={aspect_curve_cases}, attr_diff={attr_diff_cases}, "
        f"source_perks={len(real_rating_perks)} ({total_real_rating_entries} entries, {source_perk_eval_cases} evals), "
        f"specialized={specialized_cases}, directed={directed_eval_cases}, "
        f"max_arm_ulp={stats['max_arm_ulp']}, max_host_ulp={stats['max_host_ulp']}, "
        f"digest={report['result_sha256']}"
    )


if __name__ == '__main__':
    main()
