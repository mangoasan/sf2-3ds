#!/usr/bin/env python3
"""No-enemy Move candidate producer 0x4a4884f0 over model-owned contexts."""
import argparse
import ctypes as C
import hashlib
import importlib.util
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter

from sf2_recovery import ROOT, INPUT, sha256, temp_path
from sf2_move_document import preprocess
from sf2_move_candidate_producer_oracle import OriginalMoveCandidateProducer, BOUNDARIES

loader = importlib.util.spec_from_file_location('mgr', ROOT / 'tools/verify-move-context-manager.py')
M = importlib.util.module_from_spec(loader)
loader.loader.exec_module(M)
F = M.F
T = F.T
require = F.require
alloc = F.alloc


def layouts(ptr):
    ty = M.layouts(ptr)
    P = ty['P']
    U = C.c_uint32
    I = C.c_int32
    B = C.c_uint8
    ty['EventSpec'] = type('EventSpec', (C.Structure,), {'_fields_': [
        ('name', ty['Text']), ('type_name', ty['Text']),
        ('type', U), ('player', U), ('stage', I), ('negate', B), ('pad', B * 3),
    ]})
    ty['ProdEventSpec'] = type('ProdEventSpec', (C.Structure,), {'_fields_': [
        ('spec', ty['EventSpec']), ('id', U), ('linked_model', P),
    ]})
    ty['ProdMove'] = type('ProdMove', (C.Structure,), {'_fields_': [
        ('select', P), ('names', ty['List']), ('events', P), ('event_count', U),
        ('conditions', P), ('condition_count', U), ('word_80', U),
    ]})
    ty['ProdModel'] = type('ProdModel', (C.Structure,), {'_fields_': [
        ('owner', P), ('parent', P), ('last_child', P),
        ('event_link', U), ('move_word_80', U),
        ('critical', B), ('shock', B), ('block', B), ('reserved', B),
    ]})
    ty['BaseEvent'] = type('BaseEvent', (C.Structure,), {'_fields_': [
        ('interval', P), ('type', U), ('stage', I), ('chained', B), ('pad', B * 3),
    ]})
    ty['ProdEvent'] = type('ProdEvent', (C.Structure,), {'_fields_': [
        ('base', ty['BaseEvent']), ('source', P), ('target', P),
        ('hit', P), ('expired_name', ty['Text']),
    ]})
    ty['HitPart'] = type('HitPart', (C.Structure,), {'_fields_': [
        ('name', ty['Text']), ('first_frame', I), ('last_frame', I),
    ]})
    ty['HitInterval'] = type('HitInterval', (C.Structure,), {'_fields_': [
        ('parts', P), ('count', U), ('class_kind', U),
    ]})
    ty['HitCtx'] = type('HitCtx', (C.Structure,), {'_fields_': [
        ('interval', P), ('physics_frame', I), ('animation_start', I),
        ('animation_counter', U), ('animation_move', U),
        ('physics_active', B), ('critical', B), ('shock', B), ('reserved', B),
    ]})
    ty['Candidate'] = type('Candidate', (C.Structure,), {'_fields_': [
        ('move', P), ('sign', U), ('context', U), ('word_10', U), ('word_14', U),
        ('byte_8', B), ('chained', B), ('reserved', B * 2),
    ]})
    ty['CandBuf'] = type('CandBuf', (C.Structure,), {'_fields_': [
        ('items', P), ('count', U), ('capacity', U),
    ]})
    ty['Stats'] = type('Stats', (C.Structure,), {'_fields_': [
        ('dedup_skips', U), ('player_skips', U), ('event_matches', U),
        ('condition_evals', U), ('candidates_added', U), ('hit_type_writes', U),
        ('last_hit_type_kind', U), ('chained_key_resets', U),
    ]})
    if ptr == 4:
        require((
            C.sizeof(ty['ProdEventSpec']), C.sizeof(ty['ProdMove']),
            C.sizeof(ty['ProdModel']), C.sizeof(ty['ProdEvent']),
            C.sizeof(ty['CandBuf']), C.sizeof(ty['Stats']),
            C.sizeof(ty['Candidate']),
        ) == (40, 32, 24, 36, 12, 32, 24), 'producer ARM32 layouts')
    return ty


def encode_row(i, stage=2, check=1, sign=1, phys_active=0, phys_frame=0,
               anim_names=None, phys_names=None, intervals=None,
               bullets=(2, 1), player=1, over=0, won=0, end=0, hp_bits=0x42c80000):
    return {
        'words': [0x100 + i, 0x200 + i],
        'remaining_bits': 0x41200000,
        'stage': stage,
        'bullets': list(bullets),
        'check': check,
        'max_bits': 0x42c80000,
        'end': end,
        'won': won,
        'over': over,
        'player': player,
        'health_bits': hp_bits,
        'ranged': b'NoRanged' if i % 2 else b'Shuriken',
        'latch': 1,
        'sign': sign,
        'frame': 5 + i,
        'active': phys_active,
        'physics_frame': phys_frame,
        'physics_names': list(phys_names or []),
        'move_names': list(anim_names) if anim_names is not None else [b'StanceIdle'],
        'intervals': list(intervals or []),
    }


def setup_portable_state(machine, ty, key, order, rows, parents, children, encoded,
                         active, groups, retired, key_presses):
    m = machine
    m.reset()
    objects = []
    inputs = []
    for i in range(4):
        op = m.alloc(C.sizeof(ty['Owned']))
        ip = m.alloc(5512)
        m.write(op, bytes(C.sizeof(ty['Owned'])))
        m.write(ip, bytes(5512))
        m.call('sf2_input_history_init', 'p', ip)
        M.metadata(m, ip, i)
        for kcode in key_presses.get(i, ()):
            require(m.call('sf2_input_history_press', 'pup', ip, kcode, m.alloc(8)) == 0, 'input press')
        owned = ty['Owned']()
        owned.context.ctx.moves = F.names(m, ty, [b'InitMove'])
        owned.context.ctx.direction = -1
        owned.context.ctx.model_name = F.text(m, ty['Text'], f'Model{i}'.encode())
        owned.storage.active = m.alloc(C.sizeof(ty['Desc']) * 16)
        owned.storage.active_capacity = 16
        owned.storage.retired = m.alloc(C.sizeof(ty['Desc']) * 16)
        owned.storage.retired_capacity = 16
        owned.storage.mods = m.alloc(2 * C.sizeof(ty['Text']) * 16)
        owned.storage.mod_capacity = 16
        owned.actor = i
        m.write(op, bytes(owned))
        objects.append(op)
        inputs.append(ip)

    for i, op in enumerate(objects):
        r = rows[i]
        obj = ty['Model']()
        obj.names.physics = F.names(m, ty, r['physics_names'])
        obj.names.active = r['active']
        obj.names.move = alloc(m, F.names(m, ty, r['move_names'])) if r['move_names'] is not None else 0
        obj.names.reference = 0x32000000 + i * 0x4000 + 0x3f8
        obj.names.words[:] = r['words']
        raw_iv = b''.join(
            bytes(F.text(m, ty['Text'], t)) + struct.pack('<I', kind) + bytes(-(C.sizeof(ty['Text']) + 4) % m.ptr)
            for t, kind in r['intervals']
        )
        obj.intervals = alloc(m, raw_iv) if raw_iv else 0
        obj.count = len(r['intervals'])
        obj.input = inputs[i]
        obj.parent = objects[parents[i]] if parents[i] is not None else 0
        obj.children = alloc(m, b''.join(objects[j].to_bytes(m.ptr, 'little') for j in children[i])) if children[i] else 0
        obj.child_count = len(children[i])
        obj.storage = 0x32000000 + i * 0x4000 + 0x170
        obj.variables = 0x32000000 + i * 0x4000 + 0x1160
        obj.ranged = F.text(m, ty['Text'], r['ranged'] or b'')
        obj.present = r['ranged'] is not None
        obj.health[:] = struct.unpack('<2I', encoded[i])
        obj.key = key
        obj.initialized = 1
        obj.kind = 1
        for k, v in (
            ('sign', 'sign'), ('latch', 'latch'), ('frame', 'frame'),
            ('physics_frame', 'physics_frame'), ('stage', 'stage'), ('end', 'end'),
            ('max', 'max_bits'), ('remaining', 'remaining_bits'),
            ('player', 'player'), ('check', 'check'), ('over', 'over'), ('won', 'won'),
        ):
            setattr(obj, k, r[v])
        obj.bullets[:] = r['bullets']
        m.write(op, bytes(obj))

    man_p = m.alloc(C.sizeof(ty['Manager']))
    man = ty['Manager']()
    man.models = alloc(m, b''.join(objects[i].to_bytes(m.ptr, 'little') for i in order))
    man.model_count = len(order)
    man.contexts = m.alloc(m.ptr * max(4, len(order)))
    man.count = 0
    man.capacity = max(4, len(order))
    m.write(man_p, bytes(man))
    perks = F.put_manager(m, ty, groups, retired) if active else 0
    require(m.call('sf2_move_context_manager_prepare', 'pp', man_p, perks) == 0, 'manager prepare')

    pmodels = [m.alloc(C.sizeof(ty['ProdModel'])) for _ in range(4)]
    for i in range(4):
        pm = ty['ProdModel']()
        pm.owner = objects[i]
        pm.parent = pmodels[parents[i]] if parents[i] is not None else 0
        pm.last_child = pmodels[children[i][-1]] if children[i] else 0
        pm.event_link = 0
        pm.move_word_80 = 0
        m.write(pmodels[i], bytes(pm))

    return {'m': m, 'ty': ty, 'objects': objects, 'inputs': inputs, 'manager': man_p, 'pmodels': pmodels}


def write_portable_moves(st, move_specs):
    m, ty = st['m'], st['ty']
    sel_ptrs = []
    spec_arrays = []
    pmoves = []
    for mv in move_specs:
        sel_p = m.alloc(32)
        m.write(sel_p, struct.pack('<8I', 0, 0, 0, 0, 0, mv['word_5c'], 0, 0))
        sel_ptrs.append(sel_p)
        sp_arr = m.alloc(C.sizeof(ty['ProdEventSpec']) * len(mv['specs'])) if mv['specs'] else 0
        for j, sp in enumerate(mv['specs']):
            ps = ty['ProdEventSpec']()
            ps.spec.name = F.text(m, ty['Text'], sp['name'])
            ps.spec.type_name = F.text(m, ty['Text'], sp['type_name'])
            ps.spec.type = sp['type']
            ps.spec.player = sp['player']
            ps.spec.stage = sp['stage']
            ps.spec.negate = sp['negate']
            ps.id = sp['address']
            ps.linked_model = 0
            m.write(sp_arr + j * C.sizeof(ty['ProdEventSpec']), bytes(ps))
        spec_arrays.append(sp_arr)
        c_ptrs = [T.put_condition(m, co) for co in mv['conditions']]
        c_arr = alloc(m, b''.join(p.to_bytes(m.ptr, 'little') for p in c_ptrs)) if c_ptrs else 0
        pm = ty['ProdMove']()
        pm.select = sel_p
        pm.names = F.names(m, ty, mv['names'])
        pm.events = sp_arr
        pm.event_count = len(mv['specs'])
        pm.conditions = c_arr
        pm.condition_count = len(c_ptrs)
        pm.word_80 = mv['word_80']
        pmoves.append(pm)
    mv_arr = alloc(m, b''.join(bytes(x) for x in pmoves)) if pmoves else 0
    return mv_arr, sel_ptrs, spec_arrays


def write_portable_event(st, ev):
    m, ty = st['m'], st['ty']
    pe = ty['ProdEvent']()
    pe.base.type = ev['type']
    pe.base.stage = ev.get('stage', 0)
    pe.base.chained = ev.get('chained', 0)
    if ev['type'] in (11, 12) and ev.get('interval') is not None:
        iname, itype = ev['interval']
        raw_iv = bytes(F.text(m, ty['Text'], iname)) + struct.pack('<I', itype) + bytes(-(C.sizeof(ty['Text']) + 4) % m.ptr)
        pe.base.interval = alloc(m, raw_iv)
    pe.source = st['pmodels'][ev['source']] if ev['source'] is not None else 0
    pe.target = st['pmodels'][ev['target']] if ev['target'] is not None else 0
    if ev['type'] in (6, 7) and ev.get('hit') is not None:
        h = ev['hit']
        hi_p = 0
        if h['class_kind'] != 0:
            parts_p = 0
            if h['parts']:
                raw_parts = b''
                for pname, first, last in h['parts']:
                    hp = ty['HitPart']()
                    hp.name = F.text(m, ty['Text'], pname)
                    hp.first_frame = first
                    hp.last_frame = last
                    raw_parts += bytes(hp)
                parts_p = alloc(m, raw_parts)
            hi = ty['HitInterval']()
            hi.parts = parts_p
            hi.count = len(h['parts'])
            hi.class_kind = h['class_kind']
            hi_p = alloc(m, bytes(hi))
        hc = ty['HitCtx']()
        hc.interval = hi_p
        hc.physics_frame = h['physics_frame']
        hc.animation_start = h['animation_start']
        hc.animation_counter = h['animation_counter']
        hc.animation_move = h['animation_move']
        hc.physics_active = h['physics_active']
        hc.critical = h['critical']
        hc.shock = h['shock']
        pe.hit = alloc(m, bytes(hc))
    if ev['type'] == 15 and ev.get('expired_name') is not None:
        pe.expired_name = F.text(m, ty['Text'], ev['expired_name'])
    return alloc(m, bytes(pe))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hard-float', action='store_true')
    parser.add_argument('--report-name')
    args = parser.parse_args()
    suffix = '-hardfp' if args.hard_float else ''

    flags = [
        os.environ.get('CC', 'clang'), '-std=c11', '-O2', '-Wall', '-Wextra', '-Werror',
        '-Wconversion', '-ffp-contract=off', '-fno-fast-math', '-I', str(ROOT / 'engine/include'),
    ]
    sources = sorted((ROOT / 'engine/src').glob('*.c'))
    lib = temp_path('libsf2-move-candidate-producer' + suffix + '.so')
    subprocess.run(flags + ['-shared', '-fPIC'] + list(map(str, sources)) + ['-lm', '-o', str(lib)], check=True)
    arm = ROOT / 'build/recovery/armv6k' / ('sf2-engine-hardfp.elf' if args.hard_float else 'sf2-animation-armv6k.elf')
    machines = [T.NativeMachine(C.CDLL(str(lib))), T.ArmMachine(arm)]
    tys = [layouts(m.ptr) for m in machines]

    oracle = OriginalMoveCandidateProducer()
    moves_xml = INPUT / 'unpacked/files/assets/animations/moves.xml'
    source_sha = sha256(moves_xml.read_bytes())
    root, _ = preprocess(ET.parse(moves_xml).getroot())
    supported_conds = {
        'RoundStage', 'Keys', 'Player', 'Health', 'Operator', 'CurrentInterval',
        'CurrentAnimation', 'PhysicsFrameNumber', 'RoundResult', 'Bullets', 'Name', 'ModExists',
    }

    def cond_supported(elem):
        for c in elem:
            if c.tag not in supported_conds:
                return False
            if c.tag == 'Operator' and not cond_supported(c):
                return False
        return True

    # Collect genuine corpus moves across every event tag + key combat moves.
    wanted_names = {'StanceIdle', 'FrontKick', 'UpperCut', 'LowKick'}
    by_tag = {}
    corpus_moves = []
    for mv_el in root.find('Moves'):
        name = mv_el.get('Name', '')
        ev_el = mv_el.find('Events')
        co_el = mv_el.find('Conditions')
        if ev_el is None or len(ev_el) == 0:
            continue
        if co_el is not None and not cond_supported(co_el):
            continue
        tags = {e.tag for e in ev_el}
        take = name in wanted_names
        for tag in tags:
            if by_tag.get(tag, 0) < 4:
                take = True
        if take:
            for tag in tags:
                by_tag[tag] = by_tag.get(tag, 0) + 1
            corpus_moves.append((name, ev_el, co_el))

    # Add directed fixture moves for every producer edge case.
    def make_ev(specs_defs):
        el = ET.Element('Events')
        for tag, attrs in specs_defs:
            ET.SubElement(el, tag, **attrs)
        return el

    def make_co(cond_defs):
        el = ET.Element('Conditions')
        for tag, attrs, kids in cond_defs:
            sub = ET.SubElement(el, tag, **attrs)
            for ktag, kattrs in kids:
                ET.SubElement(sub, ktag, **kattrs)
        return el

    # Directed fixtures covering:
    # 0: Dedup multi-spec (2 EveryFrame specs on same move)
    # 1: Player 0/1/2/3/4/5/6 filtering
    # 2: $Move AnimationEnd (sees prior ctx+0x14 before copy)
    # 3: Failed Conditions move that still mutates ctx+0x14/ctx+0x84/ctx+0x88
    # 4: Chained KeyPressed with Keys condition (passes when ctx+0xa8=0, restores ctx+0xa8=1!)
    # 5: Hit Critical / Shock / Critical|Shock / Block + reset to ""
    # 6: Strike (type 7, shock forced 0) + Attack part frame match
    # 7: KeyReleased (type 3) + Player=2 no-parent / with-parent
    # 8: IntervalEnd (type 12) + IntervalStart (type 11 via +8=11 copy)
    # 9: ModExpires (type 15) + active-Fight ModExists condition
    # 10: Operator on caller model + Player=3 Parent + Player=4 last Child conditions
    # 11: Chained move with word_5c == 2 (0x4a488984 with no enemy)
    fixture_defs = [
        ('FixDedup', make_ev([('EveryFrame', {'Player': 'Me'}), ('EveryFrame', {'Player': 'Me'})]), None, [b'DedupName'], 0, 0x111),
        ('FixPlayerMe', make_ev([('EveryFrame', {'Player': 'Me'})]), None, [b'PMe'], 0, 0x101),
        ('FixPlayerEnemy', make_ev([('EveryFrame', {'Player': 'Enemy'})]), None, [b'PEnemy'], 0, 0x102),
        ('FixPlayerParent', make_ev([('EveryFrame', {'Player': 'Parent'})]), None, [b'PParent'], 0, 0x103),
        ('FixPlayerChild', make_ev([('EveryFrame', {'Player': 'Child'})]), None, [b'PChild'], 0, 0x104),
        ('FixPlayerBoth', make_ev([('EveryFrame', {'Player': 'Both'})]), None, [b'PBoth'], 0, 0x105),
        ('FixPlayerNull', make_ev([('EveryFrame', {'Player': 'Null'})]), None, [b'PNull'], 0, 0x106),
        ('FixFailMutate', make_ev([('EveryFrame', {'Player': 'Me'})]),
         make_co([('RoundStage', {'Name': 'EndStance'}, [])]), [b'LeakedMoveName'], 0, 0x222),
        ('FixDollarMove', make_ev([('AnimationEnd', {'Player': 'Me', 'Name': '$Move'})]), None, [b'AfterDollar'], 0, 0x223),
        ('FixChainedKey', make_ev([('KeyPressed', {'Player': 'Me'})]),
         make_co([('Keys', {'Player': 'Me'}, [('Key', {'Button': 'Punch', 'Type': 'Tap'})])]), [b'ChainedPunch'], 2, 0x333),
        ('FixHitCrit', make_ev([('Hit', {'Player': 'Both', 'Type': 'Critical', 'Name': 'Fist'})]),
         make_co([('RoundStage', {'Name': 'Fight'}, [])]), [b'HitCritMove'], 0, 0x401),
        ('FixHitAny', make_ev([('Hit', {'Player': 'Both', 'Name': 'Fist'})]),
         make_co([('RoundStage', {'Name': 'Fight'}, [])]), [b'HitAnyMove'], 0, 0x402),
        ('FixHitFailCond', make_ev([('Hit', {'Player': 'Both', 'Type': 'Shock'})]),
         make_co([('RoundStage', {'Name': 'EndStance'}, [])]), [b'HitFailMove'], 0, 0x403),
        ('FixStrike', make_ev([('Strike', {'Player': 'Both', 'Name': 'Fist'})]), None, [b'StrikeMove'], 0, 0x404),
        ('FixKeyRel', make_ev([('KeyReleased', {'Player': 'Enemy', 'Name': 'StanceIdle'})]), None, [b'KeyRelMove'], 0, 0x405),
        ('FixInterval', make_ev([('IntervalEnd', {'Player': 'Me', 'Type': 'Attack', 'Name': 'HitBox'})]), None, [b'IvMove'], 0, 0x406),
        ('FixModExp', make_ev([('ModExpires', {'Player': 'Both', 'Name': 'Bleed'})]),
         make_co([('ModExists', {'Player': 'Me', 'Perk': 'PerkA', 'Name': 'Buff'}, [])]), [b'ModExpMove'], 0, 0x407),
        ('FixRelConds', make_ev([('EveryFrame', {'Player': 'Me'})]),
         make_co([
             ('RoundStage', {'Player': 'Parent', 'Name': 'Fight'}, []),
             ('RoundStage', {'Player': 'Child', 'Name': 'Fight'}, []),
             ('Operator', {'Player': 'Parent', 'Type': 'Or'}, [
                 ('RoundStage', {'Name': 'EndStance'}),
                 ('RoundStage', {'Name': 'Fight'}),
             ]),
         ]), [b'RelCondMove'], 0, 0x408),
    ]

    # Parse all corpus + fixture Events and Conditions with genuine ARM parsers.
    all_ev_elems = [ev for _, ev, _ in corpus_moves] + [ev for _, ev, _, _, _, _ in fixture_defs]
    parsed_events = oracle.parse_events(all_ev_elems)

    cond_elems = []
    cond_map = {}
    for idx, (_, _, co) in enumerate(corpus_moves):
        if co is not None:
            tr_wrap = ET.Element('Transitions')
            tr = ET.SubElement(tr_wrap, 'Transition')
            tr.append(co)
            cond_map[('corpus', idx)] = len(cond_elems)
            cond_elems.append(tr_wrap)
    for idx, (_, _, co, _, _, _) in enumerate(fixture_defs):
        if co is not None:
            tr_wrap = ET.Element('Transitions')
            tr = ET.SubElement(tr_wrap, 'Transition')
            tr.append(co)
            cond_map[('fix', idx)] = len(cond_elems)
            cond_elems.append(tr_wrap)

    parsed_conds = oracle.parse_all(cond_elems)

    # Also parse 3 unsupported condition lists for refusal checks.
    unsup_wraps = []
    for tag, attrs in (
        ('Distance', {'Min': '0', 'Max': '100'}),
        ('Direction', {'Name': 'Forward'}),
        ('Hit', {'Name': 'Fist'}),
    ):
        w = ET.Element('Transitions')
        tr = ET.SubElement(w, 'Transition')
        c = ET.SubElement(tr, 'Conditions')
        ET.SubElement(c, tag, **attrs)
        unsup_wraps.append(w)
    parsed_unsup = oracle.parse_all(unsup_wraps)

    def read_cond_entry(key):
        if key not in cond_map:
            return None, []
        rec_ptr = parsed_conds[cond_map[key]][0][0]
        rec = oracle.read_record(rec_ptr)
        return rec_ptr, rec['conditions']

    corpus_parsed = []
    for idx, (name, _, _) in enumerate(corpus_moves):
        spec_ptrs = parsed_events[idx][0]
        specs = [oracle.read_spec(p) for p in spec_ptrs]
        rec_ptr, conds = read_cond_entry(('corpus', idx))
        corpus_parsed.append({
            'name': name,
            'specs': specs,
            'spec_ptrs': spec_ptrs,
            'cond_rec': rec_ptr,
            'conditions': conds,
            'names': [name.encode()],
            'word_5c': 2 if idx % 3 == 0 else 0,
            'word_80': 0x1000 + idx,
        })

    fix_parsed = {}
    base_ev_idx = len(corpus_moves)
    for idx, (name, _, _, mnames, w5c, w80) in enumerate(fixture_defs):
        spec_ptrs = parsed_events[base_ev_idx + idx][0]
        specs = [oracle.read_spec(p) for p in spec_ptrs]
        rec_ptr, conds = read_cond_entry(('fix', idx))
        fix_parsed[name] = {
            'name': name,
            'specs': specs,
            'spec_ptrs': spec_ptrs,
            'cond_rec': rec_ptr,
            'conditions': conds,
            'names': mnames,
            'word_5c': w5c,
            'word_80': w80,
        }

    # Build a synthetic IntervalStart spec (type 11) in persistent memory (outside PROD_ARENA).
    iv_src_ptr = fix_parsed['FixInterval']['spec_ptrs'][0]
    iv_start_ptr = 0x37000900
    oracle.uc.mem_write(iv_start_ptr, bytes(oracle.uc.mem_read(iv_src_ptr, 0x44)))
    oracle.put32(iv_start_ptr + 8, 11)
    iv_start_spec = oracle.read_spec(iv_start_ptr)
    fix_parsed['FixIntervalStart'] = {
        'name': 'FixIntervalStart',
        'specs': [iv_start_spec],
        'spec_ptrs': [iv_start_ptr],
        'cond_rec': None,
        'conditions': [],
        'names': [b'IvStartMove'],
        'word_5c': 0,
        'word_80': 0x409,
    }

    stats = Counter()
    coverage = set()
    digest = hashlib.sha256()
    initial = dict(
        intervals=[],
        moves=[b'InitMove'],
        animations=[[b'old-me'], [b'old-enemy'], [b'old-parent'], [b'old-child']],
        physics=[0, 0, 0],
    )

    def run_scenario(sc_name, active_fight, key, order, parents, children, rows,
                     groups, retired, key_presses, model_flags, target_anim,
                     move_list_names, event_sequence):
        oracle.initialize(initial, key, 4)
        for i in range(4):
            # Set model_name and initial direction=-1 to verify ctx+0x84=1 write
            oracle.CTX = oracle.obj(i) + 0x2a4
            oracle.put32(oracle.CTX + 0x7c, 0)
            oracle.put32(oracle.CTX + 0x84, 0xffffffff)
            oracle.put32(oracle.CTX + 0x88, 0)
            for kcode in key_presses.get(i, ()):
                oracle.call(0x4a48d354, oracle.obj(i) + 0x4fc, kcode)
        encoded = oracle.update_sources(rows, parents, children)
        if active_fight:
            oracle.update_manager(groups, retired)
        oracle.run_manager(order, active_fight)
        for i, fl in model_flags.items():
            oracle.set_model_hit_flags(i, fl['critical'], fl['shock'], fl['block'],
                                       fl.get('attr_8e', 0), fl.get('attr_109', 0))
        for i, ta in target_anim.items():
            oracle.set_model_hit_target_anim(i, ta['physics_active'], ta['physics_frame'],
                                             ta['animation_move'], ta['animation_start'], ta['animation_counter'])
        oracle.reset_producer_arena(len(order))

        # Snapshot original spec type_names so each scenario starts cleanly.
        orig_spec_types = {}
        move_objs = []
        move_ptrs = []
        for mv in move_list_names:
            for sp in mv['specs']:
                if sp['address'] not in orig_spec_types:
                    orig_spec_types[sp['address']] = sp['type_name']
                # Reset spec+0x1c in ARM to its parsed type_name
                oracle.uc.mem_write(sp['address'] + 0x1c, oracle.prod_string(sp['type_name']))
                oracle.put32(sp['address'] + 4, 0)
            mptr = oracle.build_move(mv['spec_ptrs'], mv['cond_rec'], mv['names'], mv['word_5c'], mv['word_80'])
            move_objs.append(mv)
            move_ptrs.append(mptr)

        states = []
        for m, ty in zip(machines, tys):
            st = setup_portable_state(m, ty, key, order, rows, parents, children, encoded,
                                      active_fight, groups, retired, key_presses)
            for i, fl in model_flags.items():
                pm = ty['ProdModel'].from_buffer_copy(m.read(st['pmodels'][i], C.sizeof(ty['ProdModel'])))
                pm.critical = fl['critical']
                pm.shock = fl['shock']
                pm.block = fl['block']
                m.write(st['pmodels'][i], bytes(pm))
            mv_arr, sel_ptrs, spec_arrays = write_portable_moves(st, move_objs)
            cbufs = []
            for _ in range(len(order)):
                items_p = m.alloc(C.sizeof(ty['Candidate']) * 64)
                cb = ty['CandBuf'](items_p, 0, 64)
                cbufs.append(alloc(m, bytes(cb)))
            st.update(mv_arr=mv_arr, sel_ptrs=sel_ptrs, spec_arrays=spec_arrays, cbufs=cbufs)
            states.append(st)

        arm_move_to_idx = {p: idx for idx, p in enumerate(move_ptrs)}
        arm_obj_to_idx = {oracle.obj(i): i for i in range(4)}

        for ev in event_sequence:
            midx = ev['model_index']
            obj_idx = order[midx]
            ev_addr = oracle.build_event(
                ev['type'], ev['source'], ev['target'],
                chained=ev.get('chained', 0), stage=ev.get('stage', 0),
                interval=ev.get('interval'), hit=ev.get('hit'),
                expired_name=ev.get('expired_name'),
            )
            guard = oracle.run_producer(midx, obj_idx, move_ptrs, ev_addr)
            require(not guard, f'unexpected static guard in {sc_name}')
            arm_cands = oracle.read_candidates(midx)
            arm_ctx = oracle.obj(obj_idx) + 0x2a4
            arm_dir = struct.unpack('<i', oracle.uc.mem_read(arm_ctx + 0x84, 4))[0]
            arm_w88 = oracle.read32(arm_ctx + 0x88)
            arm_kc = oracle.uc.mem_read(arm_ctx + 0xa8, 1)[0]
            oracle.CTX = arm_ctx
            arm_mnames = oracle.names_at(0x14) if hasattr(oracle, 'names_at') else [
                oracle.cpp_string(oracle.read32(p), oracle.read32(p + 4))
                for p in range(oracle.read32(arm_ctx + 0x14), oracle.read32(arm_ctx + 0x18), 12)
            ]
            arm_links = [oracle.read32(oracle.obj(i) + 0x2a4 + 0x7c) for i in range(4)]

            # Check observed temporary Hit Type and chained KeyPressed keys_check at 0x4a46a62c!
            for obs in oracle.cond_observations:
                if ev['type'] == 2 and ev.get('chained', 0):
                    require(obs['keys_check'] == 0, 'chained KeyPressed must zero ctx+0xa8 before 0x4a46a62c')
                    stats['chained_key_observations'] += 1
                if ev['type'] == 6:
                    src_fl = model_flags[ev['source']]
                    dst_fl = model_flags[ev['target']]
                    if src_fl['critical'] and src_fl['shock']:
                        require(obs['spec_type_name'] == b'Critical|Shock', 'expected Critical|Shock')
                        coverage.add('hit_type:Critical|Shock')
                    elif src_fl['critical']:
                        require(obs['spec_type_name'] == b'Critical', 'expected Critical')
                        coverage.add('hit_type:Critical')
                    elif src_fl['shock']:
                        require(obs['spec_type_name'] == b'Shock', 'expected Shock')
                        coverage.add('hit_type:Shock')
                    elif dst_fl['block']:
                        require(obs['spec_type_name'] == b'Block', 'expected Block')
                        coverage.add('hit_type:Block')
                    stats['hit_type_observations'] += 1

            for st in states:
                m, ty = st['m'], st['ty']
                ev_p = write_portable_event(st, ev)
                stats_p = m.alloc(C.sizeof(ty['Stats']))
                rc = m.call(
                    'sf2_move_candidates_produce', 'pupppupp',
                    st['manager'], midx, st['pmodels'][obj_idx],
                    ev_p, st['mv_arr'], len(move_objs), st['cbufs'][midx], stats_p,
                )
                require(rc == 0, f'sf2_move_candidates_produce failed rc={rc} in {sc_name}')
                cb = ty['CandBuf'].from_buffer_copy(m.read(st['cbufs'][midx], C.sizeof(ty['CandBuf'])))
                require(cb.count == len(arm_cands), f'candidate count mismatch {cb.count} != {len(arm_cands)} in {sc_name}')
                sel_to_idx = {p: idx for idx, p in enumerate(st['sel_ptrs'])}
                for k, ac in enumerate(arm_cands):
                    gc = ty['Candidate'].from_buffer_copy(m.read(cb.items + k * C.sizeof(ty['Candidate']), C.sizeof(ty['Candidate'])))
                    require(sel_to_idx[gc.move] == arm_move_to_idx[ac['move']], 'candidate move mismatch')
                    require(gc.sign == (ac['sign'] & 0xffffffff), 'candidate sign mismatch')
                    require(gc.byte_8 == ac['byte_8'], 'candidate byte_8 mismatch')
                    require(gc.chained == ac['chained'], 'candidate chained mismatch')
                    require(gc.context == ac['context'], 'candidate context mismatch')
                    require(gc.word_10 == ac['word_10'], 'candidate word_10 mismatch')
                    require(gc.word_14 == ac['word_14'], 'candidate word_14 mismatch')

                owned = ty['Owned'].from_buffer_copy(m.read(st['objects'][obj_idx], C.sizeof(ty['Owned'])))
                pm = ty['ProdModel'].from_buffer_copy(m.read(st['pmodels'][obj_idx], C.sizeof(ty['ProdModel'])))
                require(owned.context.ctx.direction == arm_dir, 'ctx+0x84 direction mismatch')
                require(pm.move_word_80 == arm_w88, 'ctx+0x88 word_80 mismatch')
                require(owned.context.ctx.check == arm_kc, 'ctx+0xa8 keys_check mismatch')
                require(F.read_names(m, ty, owned.context.ctx.moves) == arm_mnames, 'ctx+0x14 move names mismatch')
                for i in range(4):
                    pm_i = ty['ProdModel'].from_buffer_copy(m.read(st['pmodels'][i], C.sizeof(ty['ProdModel'])))
                    require(pm_i.event_link == arm_links[i], f'ctx+0x7c event_link mismatch model {i}')
                # Check spec+0x1c (Hit reset to "") and spec+4 (linked_model)
                for m_i, mv in enumerate(move_objs):
                    for s_i, sp in enumerate(mv['specs']):
                        ps = ty['ProdEventSpec'].from_buffer_copy(
                            m.read(st['spec_arrays'][m_i] + s_i * C.sizeof(ty['ProdEventSpec']), C.sizeof(ty['ProdEventSpec']))
                        )
                        arm_tn = oracle.cpp_string(oracle.read32(sp['address'] + 0x1c), oracle.read32(sp['address'] + 0x20))
                        got_tn = m.read(ps.spec.type_name.data, ps.spec.type_name.length) if ps.spec.type_name.length else b''
                        require(got_tn == arm_tn, f'spec+0x1c mismatch {got_tn!r} != {arm_tn!r}')
                        arm_back = oracle.read32(sp['address'] + 4)
                        want_lm = st['objects'][arm_obj_to_idx[arm_back - 0x2a4]] if arm_back else 0
                        require(ps.linked_model == want_lm, 'spec+4 linked_model mismatch')

            stats['producer_calls'] += 1
            stats['candidates_total'] += len(arm_cands)
            stats['condition_evals'] += len(oracle.cond_observations)
            coverage.add(f'event_type:{ev["type"]}')
            digest.update(struct.pack('<4Ii', len(arm_cands), arm_w88, arm_kc, len(oracle.cond_observations), arm_dir))
            for ac in arm_cands:
                digest.update(struct.pack('<IiBBII', arm_move_to_idx[ac['move']], ac['sign'], ac['byte_8'], ac['chained'], ac['context'], ac['word_10']))

    # Scenario 1: Dedup, Player 0..6, Failed-Conditions ctx+0x14 leak -> $Move AnimationEnd, Parent/Child Conditions + Operator.
    rows1 = [
        encode_row(0, stage=2, check=1, anim_names=[b'LeakedMoveName']),
        encode_row(1, stage=2, check=1, anim_names=[b'StanceIdle']),
        encode_row(2, stage=2, check=1, anim_names=[b'StanceIdle']),
        encode_row(3, stage=2, check=1, phys_active=1, phys_frame=4, phys_names=[b'FallPhys'], anim_names=[b'StanceIdle']),
    ]
    run_scenario(
        'player_dedup_dollar_rel', False, 0x12345678, [0, 1, 2, 3],
        [1, None, 0, 0], [[2, 3], [], [], []], rows1, [], [], {},
        {i: {'critical': 0, 'shock': 0, 'block': 0} for i in range(4)}, {},
        [
            fix_parsed['FixDedup'], fix_parsed['FixPlayerMe'], fix_parsed['FixPlayerEnemy'],
            fix_parsed['FixPlayerParent'], fix_parsed['FixPlayerChild'], fix_parsed['FixPlayerBoth'],
            fix_parsed['FixPlayerNull'], fix_parsed['FixFailMutate'], fix_parsed['FixDollarMove'],
            fix_parsed['FixRelConds'],
        ],
        [
            # source=0 (Me): matches Me, Both, Dedup (1st spec only, 2nd skipped!), FailMutate (leaks LeakedMoveName), RelConds
            {'model_index': 0, 'type': 13, 'source': 0, 'target': 1},
            # AnimationEnd with $Move sees LeakedMoveName left in ctx+0x14 by FixFailMutate!
            {'model_index': 0, 'type': 10, 'source': 0, 'target': 1},
            # source=1 (Parent): matches Enemy (source!=model) and Parent
            {'model_index': 0, 'type': 13, 'source': 1, 'target': 0},
            # source=2 (non-last child): does NOT match Child (last child is 3!)
            {'model_index': 0, 'type': 13, 'source': 2, 'target': 0},
            # source=3 (last child): matches Child via genuine 0x4a496700(model, 4)!
            {'model_index': 0, 'type': 13, 'source': 3, 'target': 0},
            # Repeat source=0: every move already in candidates is skipped by dedup!
            {'model_index': 0, 'type': 13, 'source': 0, 'target': 1},
        ],
    )

    # Scenario 2: Chained KeyPressed (ctx+0xa8 starts at 0 -> set to 0 -> Keys passes -> restored to 1!),
    # plus chained Move+0x5c==2 with attr_8e/attr_109 combinations, plus real KeyInfo press/publish.
    for attr_8e, attr_109, init_check in ((0, 0, 0), (1, 0, 0), (1, 1, 1)):
        rows2 = [encode_row(i, stage=2, check=init_check) for i in range(4)]
        run_scenario(
            f'chained_key_{attr_8e}_{attr_109}_{init_check}', False, 0xffffffff, [0, 1],
            [None, None, None, None], [[], [], [], []], rows2, [], [], {1: [13]},
            {0: {'critical': 0, 'shock': 0, 'block': 0, 'attr_8e': attr_8e, 'attr_109': attr_109},
             1: {'critical': 0, 'shock': 0, 'block': 0}},
            {},
            [fix_parsed['FixChainedKey']],
            [
                # Model 0 has NO Punch pressed, but chained KeyPressed forces ctx+0xa8=0 so Keys passes,
                # and then unconditionally restores ctx+0xa8=1 even when init_check was 0!
                {'model_index': 0, 'type': 2, 'source': 0, 'target': 1, 'chained': 1},
                # Model 1 HAS Punch (13) pressed via real controller -> non-chained KeyPressed passes!
                {'model_index': 1, 'type': 2, 'source': 1, 'target': 0, 'chained': 0},
            ],
        )

    # Scenario 3: Hit Critical / Shock / Critical|Shock / Block + unconditional reset to "" + Strike + KeyReleased.
    for crit, shock, blk in ((1, 0, 0), (0, 1, 0), (1, 1, 0), (0, 0, 1), (0, 0, 0)):
        rows3 = [encode_row(i, stage=2, check=1, anim_names=[b'StanceIdle']) for i in range(4)]
        hit_data = {
            'class_kind': 2,
            'parts': [(b'Fist', 0, 10)],
            'physics_active': 0,
            'physics_frame': 0,
            'animation_move': 1,
            'animation_start': 2,
            'animation_counter': 4,  # frame = 2 + (4 - 2) = 4 in [0, 10]
            'critical': crit,
            'shock': shock,
        }
        run_scenario(
            f'hit_strike_{crit}_{shock}_{blk}', False, 0, [0, 1],
            [None, None, None, None], [[], [], [], []], rows3, [], [], {},
            {0: {'critical': crit, 'shock': shock, 'block': 0},
             1: {'critical': 0, 'shock': 0, 'block': blk}},
            {1: hit_data},
            [fix_parsed['FixHitCrit'], fix_parsed['FixHitAny'], fix_parsed['FixHitFailCond'], fix_parsed['FixStrike'], fix_parsed['FixKeyRel']],
            [
                {'model_index': 0, 'type': 6, 'source': 0, 'target': 1, 'hit': hit_data},
                # Second Hit with crit=0, shock=0 on FixHitFailCond (whose Type was Shock and got reset to "" after failing Conditions!)
                {'model_index': 0, 'type': 6, 'source': 1, 'target': 1, 'hit': dict(hit_data, critical=0, shock=0)},
                {'model_index': 0, 'type': 7, 'source': 0, 'target': 1, 'hit': hit_data},
                {'model_index': 0, 'type': 3, 'source': 1, 'target': 0},
            ],
        )

    # Scenario 4: Active-Fight PerkManager -> ModExists + ModExpires + IntervalEnd + IntervalStart.
    rows4 = [encode_row(i, stage=2, check=1, anim_names=[b'StanceIdle']) for i in range(4)]
    groups4 = [[[(b'PerkA', b'Buff', b'ModFlag', 0)]]]
    retired4 = [(b'PerkA', b'Bleed', b'ModFlag', 0)]
    run_scenario(
        'active_fight_mod_interval', True, 0x12345678, [0, 1],
        [None, None, None, None], [[], [], [], []], rows4, groups4, retired4, {},
        {i: {'critical': 0, 'shock': 0, 'block': 0} for i in range(4)}, {},
        [fix_parsed['FixModExp'], fix_parsed['FixInterval'], fix_parsed['FixIntervalStart']],
        [
            {'model_index': 0, 'type': 15, 'source': 0, 'target': 1, 'expired_name': b'Bleed'},
            {'model_index': 0, 'type': 12, 'source': 0, 'target': 1, 'interval': (b'HitBox', 4)},
            {'model_index': 0, 'type': 11, 'source': 0, 'target': 1, 'interval': (b'HitBox', 4)},
        ],
    )

    # Scenario 5: Real corpus moves from moves.xml (StanceIdle, FrontKick, UpperCut, LowKick + all event tags)!
    rows5 = [
        encode_row(0, stage=2, check=1, anim_names=[b'StanceIdle', b'FrontKick'], intervals=[(b'Attack', 4)]),
        encode_row(1, stage=2, check=1, anim_names=[b'StanceIdle']),
        encode_row(2, stage=2, check=1, anim_names=[b'StanceIdle']),
        encode_row(3, stage=2, check=1, phys_active=1, phys_frame=4, phys_names=[b'FallPhys'], anim_names=[b'StanceIdle']),
    ]
    hit5 = {
        'class_kind': 1, 'parts': [], 'physics_active': 0, 'physics_frame': 0,
        'animation_move': 1, 'animation_start': 0, 'animation_counter': 0, 'critical': 0, 'shock': 0,
    }
    run_scenario(
        'corpus_moves', True, 0x12345678, [0, 1],
        [None, None, None, None], [[], [], [], []], rows5, groups4, [], {0: [13, 14]},
        {i: {'critical': 0, 'shock': 0, 'block': 0} for i in range(4)}, {1: hit5},
        corpus_parsed,
        [
            {'model_index': 0, 'type': 1, 'source': 0, 'target': 1, 'stage': 2},
            {'model_index': 0, 'type': 2, 'source': 0, 'target': 1, 'chained': 0},
            {'model_index': 0, 'type': 9, 'source': 0, 'target': 1},
            {'model_index': 0, 'type': 10, 'source': 0, 'target': 1},
            {'model_index': 0, 'type': 12, 'source': 0, 'target': 1, 'interval': (b'Attack', 4)},
            {'model_index': 0, 'type': 13, 'source': 0, 'target': 1},
            {'model_index': 0, 'type': 14, 'source': 0, 'target': 1},
            {'model_index': 0, 'type': 6, 'source': 0, 'target': 1, 'hit': hit5},
            {'model_index': 0, 'type': 15, 'source': 0, 'target': 1, 'expired_name': b''},
        ],
    )

    # Explicit Refusal Checks (native + ARM11) + ARM static guard check for missing Hit Attack part.
    rows_ref = [encode_row(i, stage=2, check=1) for i in range(4)]
    oracle.initialize(initial, 0x12345678, 4)
    encoded_ref = oracle.update_sources(rows_ref, [None] * 4, [[] for _ in range(4)])
    oracle.run_manager([0, 1], False)
    oracle.set_model_hit_flags(0, 0, 0, 0)
    oracle.set_model_hit_target_anim(1, 0, 0, 1, 0, 0)
    oracle.reset_producer_arena(2)
    # ARM static guard check: Hit with Attack class_kind=2 and empty parts -> stops at 0x4a470930!
    miss_hit = {
        'class_kind': 2, 'parts': [], 'physics_active': 0, 'physics_frame': 0,
        'animation_move': 1, 'animation_start': 0, 'animation_counter': 0, 'critical': 0, 'shock': 0,
    }
    oracle.uc.mem_write(fix_parsed['FixHitAny']['spec_ptrs'][0] + 0x1c, oracle.prod_string(b''))
    mv_miss_ptr = oracle.build_move(fix_parsed['FixHitAny']['spec_ptrs'], None, [b'MissHit'], 0, 0)
    ev_miss = oracle.build_event(6, 0, 1, hit=miss_hit)
    require(oracle.run_producer(0, 0, [mv_miss_ptr], ev_miss) is True, 'ARM must stop at missing-part static guard 0x4a470930')
    stats['arm_static_guard_stops'] += 1

    for m, ty in zip(machines, tys):
        st = setup_portable_state(m, ty, 0x12345678, [0, 1], rows_ref, [None] * 4, [[] for _ in range(4)],
                                  encoded_ref, False, [], [], {})
        mv_arr, _, _ = write_portable_moves(st, [fix_parsed['FixHitAny']])
        cb = alloc(m, bytes(ty['CandBuf'](m.alloc(C.sizeof(ty['Candidate']) * 4), 0, 4)))
        ev_p = write_portable_event(st, {'type': 6, 'source': 0, 'target': 1, 'hit': miss_hit})
        require(m.call('sf2_move_candidates_produce', 'pupppupp', st['manager'], 0, st['pmodels'][0], ev_p, mv_arr, 1, cb, 0) == 6,
                'missing Hit Attack part must return UNSUPPORTED')
        stats['missing_part_refusals'] += 1

        # Enemy != NULL refusal before writes
        own0 = ty['Owned'].from_buffer_copy(m.read(st['objects'][0], C.sizeof(ty['Owned'])))
        own0.model.enemy = st['objects'][1]
        m.write(st['objects'][0], bytes(own0))
        ev_ef = write_portable_event(st, {'type': 13, 'source': 0, 'target': 1})
        mv_ef, _, _ = write_portable_moves(st, [fix_parsed['FixPlayerMe']])
        snap_cb = m.read(cb, C.sizeof(ty['CandBuf']))
        require(m.call('sf2_move_candidates_produce', 'pupppupp', st['manager'], 0, st['pmodels'][0], ev_ef, mv_ef, 1, cb, 0) == 6,
                'enemy!=NULL must return UNSUPPORTED')
        require(m.read(cb, len(snap_cb)) == snap_cb, 'enemy!=NULL modified candidate buffer')
        own0.model.enemy = 0
        m.write(st['objects'][0], bytes(own0))
        stats['enemy_refusals'] += 1

        # Unsupported Condition kinds (Distance 2, Direction 0x16, Event 0x15)
        for u_idx in range(3):
            u_rec = oracle.read_record(parsed_unsup[u_idx][0][0])
            u_mv = dict(fix_parsed['FixPlayerMe'], conditions=u_rec['conditions'])
            mv_u, _, _ = write_portable_moves(st, [u_mv])
            require(m.call('sf2_move_candidates_produce', 'pupppupp', st['manager'], 0, st['pmodels'][0], ev_ef, mv_u, 1, cb, 0) == 6,
                    f'unsupported condition {u_idx} must return UNSUPPORTED')
            stats['unsupported_condition_refusals'] += 1

        # Candidate buffer capacity full -> SF2_ANIM_RANGE (5)
        tiny_cb = alloc(m, bytes(ty['CandBuf'](0, 0, 0)))
        require(m.call('sf2_move_candidates_produce', 'pupppupp', st['manager'], 0, st['pmodels'][0], ev_ef, mv_ef, 1, tiny_cb, 0) == 5,
                'full candidate buffer must return RANGE')
        stats['capacity_refusals'] += 1

        # Structural NULL / bad model_index -> SF2_ANIM_ARGUMENT (2)
        require(m.call('sf2_move_candidates_produce', 'pupppupp', 0, 0, st['pmodels'][0], ev_ef, mv_ef, 1, cb, 0) == 2, 'NULL manager')
        require(m.call('sf2_move_candidates_produce', 'pupppupp', st['manager'], 9, st['pmodels'][0], ev_ef, mv_ef, 1, cb, 0) == 2, 'bad model_index')
        stats['structural_refusals'] += 2

    missing = {k: v for k, v in oracle.prod_hits.items() if v == 0}
    require(not missing, f'missing ARM boundaries {missing}')
    require(sha256(moves_xml.read_bytes()) == source_sha, 'original source changed')

    test_bin = temp_path('test-move-candidate-producer' + suffix)
    subprocess.run(
        flags + ['-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-g']
        + list(map(str, sources)) + [str(ROOT / 'engine/tests/test_move_candidate_producer.c'), '-lm', '-o', str(test_bin)],
        check=True,
    )
    subprocess.run([str(test_bin)], check=True)

    paths = [
        'engine/include/sf2/move_candidate_producer.h',
        'engine/src/move_candidate_producer.c',
        'engine/tests/test_move_candidate_producer.c',
        'engine/Makefile',
        'tools/sf2_move_candidate_producer_oracle.py',
        'tools/verify-move-candidate-producer.py',
        'engine/include/sf2/move_context_manager.h',
        'engine/src/move_context_manager.c',
    ]
    report = dict(
        status='pass',
        hard_float=args.hard_float,
        arm_float_abi='hardfp' if args.hard_float else 'softfp',
        arm_elf_sha256=sha256(arm.read_bytes()),
        statistics=dict(sorted(stats.items())),
        coverage=sorted(coverage),
        corpus_moves_tested=len(corpus_parsed),
        fixture_moves_tested=len(fix_parsed),
        arm_boundaries_verified=len(BOUNDARIES),
        original_arm_boundaries={k: hex(v) for k, v in BOUNDARIES.items()},
        original_arm_hit_counts=oracle.prod_hits,
        portable_arm32_layouts=dict(
            event_spec=40, move=32, model=24, event=36,
            candidate=24, candidate_buffer=12, stats=32,
        ),
        original_functions_stubbed=False,
        result_sha256=digest.hexdigest(),
        native_sanitizers='ASan + UBSan passed',
        source_files_unchanged=True,
        source_sha256=source_sha,
        implementation_sha256={p: sha256((ROOT / p).read_bytes()) for p in paths},
        limitations=[
            'No Enemy: Enemy!=NULL (0x4a46b334 direction and 0x4a488984 enemy health ratio) is refused before writes',
            'Unsupported Condition kinds (Distance 2, Direction 0x16, Event 0x15) and missing Hit Attack part static guard (0x4a470930) are refused with SF2_ANIM_UNSUPPORTED',
            'Candidate buffer is bounded caller-owned storage (SF2_ANIM_RANGE on overflow); outer caller 0x4a489afc, Actions branch 0x4a488a00, MoveManager update 0x4a489fa0 and fighter/ integration remain open',
        ],
    )
    out_path = ROOT / 'build/recovery' / (args.report_name or f'move-candidate-producer{suffix}-validation.json')
    out_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f'PASS {dict(stats)}; {len(BOUNDARIES)} ARM boundaries; digest={digest.hexdigest()}', flush=True)


if __name__ == '__main__':
    main()
